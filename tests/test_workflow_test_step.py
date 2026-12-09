"""自定义流程的数据流校验、仪器执行、表达式边界和取消清理。"""

import threading
import unittest
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from autotesting.application.config_service import ConfigService
from autotesting.application.rf_test_steps import TestExecutionCancelled, TestExecutionContext, TestExecutionError
from autotesting.application.test_execution_service import TestExecutionService
from autotesting.application.workflow_expressions import Expression
from autotesting.application.workflow_schema import empty_workflow, new_action
from autotesting.application.workflow_test_step import WorkflowTestStep, validate_workflow
from autotesting.domain.models import ConfigurationError, TestItem
from autotesting.domain.test_results import TestStatus
from autotesting.infrastructure.yaml_config_repository import YamlConfigRepository


def action(kind, **parameters):
    return {**new_action(kind), **parameters}


def flow(steps, variables=None, **parameters):
    return {**empty_workflow(), "name": "测试流程", "variables": variables or {}, "steps": steps, **parameters}


def item(workflow, **parameters):
    return TestItem("Custom", {"name": "自定义测试", "steps": "testWorkflowSteps", "Workflow": workflow, **parameters})


class WorkflowTest(unittest.TestCase):
    def test_front_attenuation_runtime_value_is_read_only(self):
        workflow = flow([action("output", expression="frontAttenuation + analyzerOffset")])
        result = WorkflowTestStep().execute(item(workflow), TestExecutionContext(
            None, front_attenuation_db=10, analyzer_amplitude_offset_db=20))
        self.assertEqual(30, result.value)
        with self.assertRaises(ConfigurationError):
            validate_workflow(flow([action("output")], {"frontAttenuation": 5}))
        with self.assertRaises(ConfigurationError):
            validate_workflow(flow([action("set", target="frontAttenuation", expression="5"), action("output")]))

    def setUp(self):
        self.provider = Mock()
        self.context = TestExecutionContext(self.provider, sleep=lambda _seconds: None)
        self.step = WorkflowTestStep()

    def test_frequency_sweep_capture_calculate_branch_break_and_failed_output(self):
        self.provider.spectrum_analyzer.return_value.peak_marker.side_effect = [
            SimpleNamespace(amplitude_dbm=value,frequency_hz=29000000000) for value in (-10., -11., -20.)
        ]
        workflow = flow([
            action("source_output"),
            action("for_range", variable="freq", start="1000", stop="1500", step="100", body=[
                action("source_frequency", value="freq"),
                action("analyzer_peak", target="power"),
                action("sample", expression="power", unit="dBm", metadata={"frequency_hz":"${freq * 1000000}"}),
                action("set", target="gain", expression="power - input_power"),
                action("append", target="gains", expression="gain"),
                action("if", condition="gain < 25", then=[action("fail", message="增益不足"), action("break")]),
            ]),
            action("statistic", target="average_gain", source="gains", mode="average"),
            action("output", expression="average_gain", unit="dB"),
        ], {"gains": [], "input_power": -40})
        result = self.step.execute(item(workflow), self.context)
        self.assertAlmostEqual(79 / 3, result.value)
        self.assertEqual(TestStatus.FAILED, result.status)
        self.assertEqual("dB", result.unit)
        self.assertEqual([30., 29., 20.], result.metadata["workflow_variables"]["gains"])
        self.assertNotIn("freq", result.metadata["workflow_variables"])
        self.assertEqual([1000e6, 1100e6, 1200e6],
                         [call.args[0] for call in self.provider.signal_source.return_value.set_frequency_hz.call_args_list])
        self.assertEqual([((True,),), ((False,),)], self.provider.signal_source.return_value.set_output.call_args_list)
        self.assertEqual(3, len(result.measurements))
        self.assertEqual(1200000000, result.measurements[-1].metadata["frequency_hz"])
        self.assertTrue(any(entry["status"] == "break" for entry in result.metadata["workflow_trace"]))
        self.assertIn("增益不足", result.message)

    def test_nested_loops_break_only_innermost_and_per_run_variables_reset(self):
        workflow = flow([
            action("repeat", variable="i", count="2", body=[
                action("for_each", variable="v", values="[1, 2, 3]", body=[
                    action("append", target="values", expression="v + i"),
                    action("if", condition="v == 2", then=[action("break")]),
                ]),
            ]), action("output", expression="sum(values)", unit="W"),
        ], {"values": []})
        for _ in range(2):
            result = self.step.execute(item(workflow), self.context)
            self.assertEqual(8, result.value)
            self.assertEqual([1, 2, 2, 3], result.metadata["workflow_variables"]["values"])
            self.assertEqual(TestStatus.MEASURED, result.status)
        self.assertEqual([], workflow["variables"]["values"])

    def test_if_branches_define_shared_output_and_numeric_limits_apply(self):
        for condition, expected in (("True", 3), ("False", 7)):
            workflow = flow([
                action("if", condition=condition, then=[action("set", target="v", expression="3")],
                       **{"else": [action("set", target="v", expression="7")]}),
                action("output", expression="v", unit="V"),
            ])
            result = self.step.execute(item(workflow, idealValue=[2, 4], LimitMode="inside"), self.context)
            self.assertEqual(expected, result.value)
            self.assertEqual(TestStatus.PASSED if expected == 3 else TestStatus.FAILED, result.status)

    def test_statistics_and_scpi_numeric_variable_substitution(self):
        self.provider.spectrum_analyzer.return_value.query.return_value = "12.5\n"
        workflow = flow([
            action("scpi_write", command="FREQ:CENT {freq}"),
            action("scpi_query", command="CALC:MARK1:Y?", target="power", unit="dBm"),
            action("output", expression="round(power * 2, 2)", unit="dB"),
        ], {"freq": 1e9})
        result = self.step.execute(item(workflow), self.context)
        self.assertEqual(25., result.value)
        self.provider.spectrum_analyzer.return_value.write.assert_called_once_with("FREQ:CENT 1000000000")
        self.assertEqual("dBm", result.measurements[0].unit)

    def test_serial_actions_use_existing_sender_in_order_and_allow_missing_sender(self):
        sender = Mock()
        workflow = flow([action("serial", commands="AA 03 01 EE\n00 FF"), action("output")])
        self.context.serial_command_sender = sender
        self.step.execute(item(workflow), self.context)
        self.assertEqual((b"\xaa\x03\x01\xee", b"\x00\xff"), sender.send_commands.call_args.args[0])
        self.context.serial_command_sender = None
        self.assertEqual(0, self.step.execute(item(workflow), self.context).value)

    def test_power_actions_and_measurements(self):
        self.provider.power_supply.return_value.measure_current.return_value = .8
        workflow = flow([
            action("power_voltage", channel=2, value="12"), action("power_output", channel=2),
            action("power_measure", channel=2, measurement="current", target="current"),
            action("output", expression="12 * current", unit="W"),
        ])
        result = self.step.execute(item(workflow), self.context)
        self.assertAlmostEqual(9.6, result.value)
        self.provider.power_supply.return_value.set_voltage.assert_called_once_with(2, 12)
        self.assertEqual("A", result.measurements[0].unit)

    def test_power_mode_and_limit_work_with_para_and_tracking_workflow_sampling(self):
        supply = self.provider.power_supply.return_value
        supply.measure_voltage.return_value = 28.0
        supply.measure_power.side_effect = lambda channel: {5: 14.0, 6: 12.0}[channel]
        workflow = flow([
            action("power_mode", mode="parallel"),
            action("power_voltage", channel=5, value="28"),
            action("power_current", channel=5, value="0.75"),
            action("power_output", channel=5),
            action("power_measure", channel=5, measurement="voltage", target="parallel_voltage"),
            action("power_sample", channels=[5], point="并联", count="1", skip_disabled=False),
            action("power_output", channel=5, enabled=False),
            action("power_mode", mode="track"),
            action("power_measure", channel=6, measurement="power", target="tracked_watts"),
            action("output", expression="tracked_watts", unit="W"),
        ])
        result = self.step.execute(item(workflow), self.context)
        self.assertEqual(12.0, result.value)
        self.assertEqual(28.0, result.metadata["workflow_variables"]["parallel_voltage"])
        self.assertEqual({"5": 14.0}, result.metadata["power_point_samples"]["并联"][0]["channels"])
        self.assertEqual([("parallel",), ("track",)], [call.args for call in supply.set_power_mode.call_args_list])
        supply.set_current.assert_called_once_with(5, 0.75)
        workflow["steps"][-2]["measurement"] = "voltage"
        with self.assertRaisesRegex(ConfigurationError, "总功耗"):
            validate_workflow(workflow)

    def test_legacy_series_mode_is_normalized_in_fixed_and_bound_workflow_steps(self):
        workflow = flow([action("power_mode", mode="series"),
                         action("power_mode", mode="${legacy_mode}"),
                         action("output")],
                        inputs=[{"name": "legacy_mode", "type": "text", "default": "series"}])
        result = self.step.execute(item(workflow), self.context)
        supply = self.provider.power_supply.return_value
        self.assertEqual([("parallel",), ("parallel",)], [call.args for call in supply.set_power_mode.call_args_list])
        self.assertIn("PARA", result.metadata["workflow_trace"][0]["detail"])

    def test_power_control_fault_is_warning_but_missing_measurement_is_error(self):
        self.provider.power_supply.side_effect = RuntimeError("未连接")
        workflow = flow([action("power_output"), action("output", expression="1")])
        with self.assertLogs("autotesting.application.workflow_test_step", level="WARNING"):
            result = self.step.execute(item(workflow), self.context)
        self.assertEqual(1, result.value)
        self.assertEqual("warning", result.metadata["workflow_trace"][0]["status"])
        workflow["steps"].insert(1, action("power_measure"))
        with self.assertLogs("autotesting.application.workflow_test_step", level="WARNING"):
            with self.assertRaisesRegex(TestExecutionError, "未连接"):
                self.step.execute(item(workflow), self.context)

    def test_disconnected_power_scpi_write_is_skipped_and_flow_continues(self):
        self.provider.power_supply.side_effect = RuntimeError("未连接")
        workflow = flow([action("scpi_write", instrument="power_supply", command="OUTP ON"),
                         action("output", expression="7")])
        with self.assertLogs("autotesting.application.workflow_test_step", level="WARNING"):
            result = self.step.execute(item(workflow), self.context)
        self.assertEqual(7, result.value)
        self.assertEqual("warning", result.metadata["workflow_trace"][0]["status"])

    def test_only_unavailable_power_readings_are_marked_to_continue_next_item(self):
        for node in (action("power_measure"),
                     action("scpi_query", instrument="power_supply", command="MEAS:POW?")):
            with self.subTest(action=node["action"]):
                self.provider.power_supply.side_effect = RuntimeError("未连接")
                workflow = flow([node, action("output", expression=node["target"])])
                with self.assertRaises(TestExecutionError) as raised:
                    self.step.execute(item(workflow), self.context)
                self.assertEqual("power_supply", raised.exception.workflow_metadata["unavailable_instrument"])
                self.assertEqual((), raised.exception.workflow_measurements)
                self.provider.power_supply.side_effect = None
                supply = self.provider.power_supply.return_value
                supply.measure_power.side_effect = RuntimeError("读取失败")
                supply.query.side_effect = RuntimeError("读取失败")
                with self.assertRaises(TestExecutionError) as raised:
                    self.step.execute(item(workflow), self.context)
                self.assertIsNone(raised.exception.workflow_metadata["unavailable_instrument"])

    def test_runtime_error_preserves_partial_trace_and_closes_only_owned_rf(self):
        workflow = flow([action("source_output"), action("set", target="v", expression="1 / zero"),
                         action("output", expression="v")], {"zero": 0})
        with self.assertRaisesRegex(TestExecutionError, "流程步骤 2") as raised:
            self.step.execute(item(workflow), self.context)
        trace = raised.exception.workflow_metadata["workflow_trace"]
        self.assertEqual("error", trace[-1]["status"])
        self.provider.signal_source.return_value.set_output.assert_called_with(False)
        self.provider.power_supply.assert_not_called()

    def test_global_step_budget_prevents_excessive_nested_execution(self):
        workflow = flow([action("repeat", count="3", variable="i", body=[action("set")]), action("output")], max_steps=3)
        with self.assertRaisesRegex(TestExecutionError, "最大执行步数") as raised:
            self.step.execute(item(workflow), self.context)
        self.assertLessEqual(len(raised.exception.workflow_metadata["workflow_trace"]), 3)

    def test_invalid_runtime_loop_parameters_and_empty_statistics_fail(self):
        steps = [action("for_range", start="0", stop="1", step="0", body=[action("set")]),
                 action("for_range", start="1", stop="0", step="1", body=[action("set")]),
                 action("repeat", count="1.5", body=[action("set")]),
                 action("for_each", values="[]", body=[action("set")]),
                 action("statistic", source="[]")]
        for node in steps:
            with self.subTest(action=node["action"]), self.assertRaises(TestExecutionError):
                self.step.execute(item(flow([node, action("output")])), self.context)

    def test_descending_decimal_range_includes_endpoint(self):
        result = self.step.execute(item(flow([
            action("for_range", variable="v", start="0.3", stop="0", step="-0.1", body=[
                action("append", target="values", expression="v")]),
            action("output", expression="len(values)"),
        ], {"values": []})), self.context)
        self.assertEqual(4, result.value)

    def test_cancellation_interrupts_wait_and_keeps_partial_trace(self):
        config = ConfigService(YamlConfigRepository())
        config.load(Path(__file__).parent / "../configs/examples/project.example.yaml")
        workflow = flow([action("source_output"), action("wait", seconds="30"), action("output")])
        config.create_test_item("Custom", item(workflow).parameters)
        started = threading.Event()
        self.provider.signal_source.return_value.set_output.side_effect = lambda enabled: started.set() if enabled else None
        runner = TestExecutionService(config, self.provider)
        errors = []

        def execute():
            try:
                runner.execute_item("Custom")
            except Exception as exc:
                errors.append(exc)

        thread = threading.Thread(target=execute, daemon=True)
        thread.start()
        self.assertTrue(started.wait(1))
        runner.request_cancel()
        thread.join(1)
        self.assertFalse(thread.is_alive())
        self.assertIsInstance(errors[0], TestExecutionCancelled)
        self.assertIn("workflow_trace", runner.result("Custom").metadata)
        self.provider.signal_source.return_value.set_output.assert_called_with(False)

    def test_timeout_cannot_be_bypassed_by_a_long_wait(self):
        workflow = flow([action("wait", seconds="100"), action("output")], timeout_seconds=1)
        with self.assertRaisesRegex(TestExecutionError, "剩余时长"):
            self.step.execute(item(workflow), self.context)

    def test_service_keeps_before_flow_after_serial_commands_inside_power_actions(self):
        events = []
        config = ConfigService(YamlConfigRepository())
        config.load(Path(__file__).parent / "../configs/examples/project.example.yaml")
        workflow = flow([action("serial", commands="CC"), action("output", expression="1")])
        config.create_test_item("Custom", item(workflow,
            PowerOn={"Enabled": True, "Channel": 1, "Voltage": 12},
            PowerOff={"Enabled": True, "Channel": 1},
            BeforeTestCommands=["AA"], AfterTestCommands=["EE"],
        ).parameters)
        supply = self.provider.power_supply.return_value
        supply.set_voltage.side_effect = lambda ch, value: events.append(("voltage", ch, value))
        supply.set_output.side_effect = lambda ch, enabled: events.append(("output", ch, enabled))
        sender = Mock()
        sender.send_commands.side_effect = lambda commands, **_kwargs: events.append(("serial", commands))
        runner = TestExecutionService(config, self.provider, serial_command_sender=sender)
        runner.execute_item("Custom")
        self.assertEqual([("voltage", 1, 12.), ("output", 1, True), ("serial", (b"\xaa",)),
                          ("serial", (b"\xcc",)), ("serial", (b"\xee",)), ("output", 1, False)], events)

    def test_failed_rf_enable_still_attempts_cleanup_and_preserves_original_error(self):
        source = self.provider.signal_source.return_value
        source.set_output.side_effect = [RuntimeError("开启 RF 失败"), None]
        with self.assertRaisesRegex(TestExecutionError, "开启 RF 失败"):
            self.step.execute(item(flow([action("source_output"), action("output")])), self.context)
        self.assertEqual([((True,),), ((False,),)], source.set_output.call_args_list)

    def test_excessive_nesting_and_invalid_power_expression_are_rejected(self):
        nested = action("set")
        for i in range(6):
            nested = action("repeat", variable=f"i{i}", body=[nested])
        with self.assertRaisesRegex(ConfigurationError, "嵌套"):
            validate_workflow(flow([nested, action("output")]))
        with self.assertRaises(TestExecutionError):
            self.step.execute(item(flow([action("power_voltage", value="1 / zero"), action("output")], {"zero": 0})), self.context)
        self.provider.power_supply.assert_not_called()

    def test_undefined_or_conditionally_defined_variables_and_invalid_structures_fail_preflight(self):
        bad = [
            flow([action("output", expression="missing")]),
            flow([action("if", condition="True", then=[action("set", target="v")]), action("output", expression="v")]),
            flow([action("repeat", body=[action("set", target="v")]), action("output", expression="v")]),
            flow([action("break"), action("output")]),
            flow([action("output"), action("set")]),
            flow([action("repeat", body=[action("output")]), action("output")]),
            flow([action("repeat", variable="v", body=[action("set")]), action("output")], {"v": 1}),
            flow([action("append", target="missing"), action("output")]),
            flow([action("scpi_write", command="FREQ {missing}"), action("output")]),
            flow([action("source_output", enabled="true"), action("output")]),
            flow([action("power_measure", channel=True), action("output")]),
            flow([action("serial", commands="AA 0 EE"), action("output")]),
            flow([action("output")], max_steps=100001),
            flow([action("output")], timeout_seconds=float("nan")),
            flow([action("output")], {"sum": 1}),
            flow([action("output")], {"and": 1}),
            flow([action("output")], {"v": float("inf")}),
            flow([action("output")], {"v": [[1]]}),
        ]
        for workflow in bad:
            with self.subTest(workflow=workflow), self.assertRaises(ConfigurationError):
                validate_workflow(workflow)
        self.provider.assert_not_called()

    def test_expressions_reject_python_execution_and_unbounded_values(self):
        for source in ("__import__('os')", "value.__class__", "[v for v in values]", "2 ** 1000000",
                       "value[0]", "open('x')", "'string'", "1e999"):
            with self.subTest(source=source), self.assertRaises(ConfigurationError):
                Expression(source, {"value", "values"})
        self.assertEqual(6, Expression("sum(values) + abs(v)", {"values", "v"}).evaluate({"values": [1, 2], "v": -3}))
        with self.assertRaises(ConfigurationError):
            Expression("values * 1000000", {"values"}).evaluate({"values": [1]})


if __name__ == "__main__":
    unittest.main()
