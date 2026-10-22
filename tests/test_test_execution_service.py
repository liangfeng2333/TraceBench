"""测试步骤调度服务及项目 YAML 预检。"""

import unittest
from pathlib import Path
from unittest.mock import Mock

from autotesting.application.config_service import ConfigService
from autotesting.application.test_execution_service import TestExecutionService
from autotesting.application.rf_test_steps import TestExecutionCancelled, TestStepRegistry
from autotesting.domain.test_results import TestResult, TestStatus
from autotesting.infrastructure.yaml_config_repository import YamlConfigRepository


PROJECT_CONFIG = Path(__file__).parents[1] / "configs" / "products" / "config.yaml"


class UnusedInstrumentProvider:
    def signal_source(self):
        raise AssertionError("配置预检不应访问仪器")

    def spectrum_analyzer(self):
        raise AssertionError("配置预检不应访问仪器")


class TestExecutionServiceTest(unittest.TestCase):
    def setUp(self) -> None:
        config_service = ConfigService(YamlConfigRepository())
        config_service.load(PROJECT_CONFIG)
        self.service = TestExecutionService(config_service, UnusedInstrumentProvider())

    def test_product_yaml_has_all_parameters_required_by_registered_steps(self) -> None:
        self.assertEqual({}, self.service.validate_configuration())

    def test_lists_callable_yaml_steps(self) -> None:
        self.assertTrue(
            {
                "testGainSteps",
                "testDeltSteps",
                "testPNSteps",
                "testPowerSteps",
                "testIMDSteps",
            }.issubset(set(self.service.available_steps)),
        )

    def test_validates_runtime_analyzer_attenuation_compensation(self) -> None:
        self.service.set_analyzer_amplitude_offset_db(20.5)
        self.assertEqual(20.5, self.service.analyzer_amplitude_offset_db)

        with self.assertRaisesRegex(ValueError, "-200～200"):
            self.service.set_analyzer_amplitude_offset_db(float("inf"))

    def test_measurement_delay_is_added_only_to_settle_waits(self) -> None:
        waits = []

        class WaitingStep:
            def validate(self, item):
                pass

            def execute(self, item, context):
                context.sleep(0.8)
                context.settle(0.4)
                return TestResult(item.item_id, item.name, item.step, TestStatus.PASSED)

        registry = TestStepRegistry()
        registry.register("testGainSteps", WaitingStep())
        runner = TestExecutionService(
            self.service._config_service, UnusedInstrumentProvider(), registry, sleep=waits.append,
        )
        runner.set_measurement_delay_seconds(1.25)
        runner.execute_item("Gain1")
        self.assertEqual([0.8, 1.65], waits)
        self.assertEqual(1.25, runner.measurement_delay_seconds)
        for invalid in (-0.01, 5.01, 1.234, float("nan")):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                runner.set_measurement_delay_seconds(invalid)

    def test_preserves_requested_order_and_rejects_missing_or_late_dependencies(self) -> None:
        selected = self.service._select_configured_items(["Gain3", "Gain1"])
        self.assertEqual(["Gain3", "Gain1"], [item.item_id for item in selected])
        self.assertIn("Delt", self.service.validate_execution_plan(["Delt"]))
        self.assertIn("Delt", self.service.validate_execution_plan(["Delt", "Gain1", "Gain2", "Gain3"]))
        self.assertEqual({}, self.service.validate_execution_plan(["Gain1", "Gain2", "Gain3", "Delt"]))

    def test_failed_retest_replaces_cached_pass_with_error(self) -> None:
        class FlakyStep:
            failing = False

            def validate(self, item):
                pass

            def execute(self, item, context):
                if self.failing:
                    raise RuntimeError("measurement failed")
                return TestResult(item.item_id, item.name, item.step, TestStatus.PASSED, 65.0, "dB")

        step = FlakyStep()
        registry = TestStepRegistry()
        registry.register("testGainSteps", step)
        runner = TestExecutionService(self.service._config_service, UnusedInstrumentProvider(), registry)
        runner.execute_item("Gain1")
        runner._results["Delt"] = TestResult("Delt", "Delt", "testDeltSteps", TestStatus.PASSED, 2.0, "dB")
        step.failing = True
        with self.assertRaisesRegex(RuntimeError, "measurement failed"):
            runner.execute_item("Gain1")
        self.assertEqual(TestStatus.ERROR, runner.result("Gain1").status)
        self.assertIsNone(runner.result("Gain1").value)
        self.assertNotIn("Delt", runner.results)

    def test_cancel_interrupts_long_wait(self) -> None:
        import threading

        class WaitingStep:
            def validate(self, item):
                pass

            def execute(self, item, context):
                started.set()
                context.sleep(18)

        started = threading.Event()
        registry = TestStepRegistry()
        registry.register("testGainSteps", WaitingStep())
        runner = TestExecutionService(self.service._config_service, UnusedInstrumentProvider(), registry)
        errors = []
        thread = threading.Thread(target=lambda: errors.append(self._capture_cancel(runner)))
        thread.start()
        self.assertTrue(started.wait(1))
        runner.request_cancel()
        thread.join(1)
        self.assertFalse(thread.is_alive())
        self.assertIsInstance(errors[0], TestExecutionCancelled)
        self.assertEqual(TestStatus.ERROR, runner.result("Gain1").status)

    def _power_runner(self, *, power_on=True, power_off=True, outcome=TestStatus.PASSED):
        self.events = []
        supply = Mock()
        supply.set_voltage.side_effect = lambda ch, volts: self.events.append(("voltage", ch, volts))
        supply.set_output.side_effect = lambda ch, enabled: self.events.append(("output", ch, enabled))
        provider = Mock()
        provider.power_supply.return_value = supply

        def measure(item, context):
            self.events.append(("measure", item.item_id))
            if isinstance(outcome, Exception):
                raise outcome
            return TestResult(item.item_id, item.name, item.step, outcome, 65.0, "dB")

        step = Mock()
        step.execute.side_effect = measure
        registry = TestStepRegistry()
        registry.register("testGainSteps", step)
        config_service = self.service._config_service
        for item_id in ("Gain1", "Gain2"):
            config_service.update_test_item(item_id, {
                "PowerOn": {"Enabled": power_on, "Channel": 2, "Voltage": 12.5},
                "PowerOff": {"Enabled": power_off, "Channel": 3, "Voltage": 4.0},
            })
        runner = TestExecutionService(config_service, provider, registry)
        return runner, provider, supply

    def test_power_actions_surround_measurement_with_independent_channels(self) -> None:
        runner, _provider, _supply = self._power_runner()
        result = runner.execute_item("Gain1")
        self.assertEqual(TestStatus.PASSED, result.status)
        self.assertIs(result, runner.result("Gain1"))
        self.assertEqual([
            ("voltage", 2, 12.5), ("output", 2, True),
            ("measure", "Gain1"), ("output", 3, False),
        ], self.events)

    def test_power_actions_can_be_enabled_independently(self) -> None:
        for power_on, power_off in ((False, False), (True, False), (False, True)):
            with self.subTest(power_on=power_on, power_off=power_off):
                runner, provider, _supply = self._power_runner(power_on=power_on, power_off=power_off)
                runner.execute_item("Gain1")
                expected = [("measure", "Gain1")]
                if power_on:
                    expected[0:0] = [("voltage", 2, 12.5), ("output", 2, True)]
                if power_off:
                    expected.append(("output", 3, False))
                self.assertEqual(expected, self.events)
                if not power_on and not power_off:
                    provider.power_supply.assert_not_called()

    def test_power_failures_do_not_interrupt_measurements_or_change_results(self) -> None:
        for failure in ("connection", "voltage", "enable", "disable"):
            with self.subTest(failure=failure):
                runner, provider, supply = self._power_runner()
                if failure == "connection":
                    provider.power_supply.side_effect = ConnectionError("电源未连接")
                elif failure == "voltage":
                    supply.set_voltage.side_effect = RuntimeError("电压设置失败")
                else:
                    def output(channel, enabled):
                        if enabled == (failure == "enable"):
                            raise RuntimeError("输出控制失败")
                        self.events.append(("output", channel, enabled))
                    supply.set_output.side_effect = output
                with self.assertLogs("autotesting.application.test_execution_service", level="WARNING"):
                    results = runner.execute_items(["Gain1", "Gain2"])
                self.assertEqual([TestStatus.PASSED, TestStatus.PASSED], [r.status for r in results])
                self.assertEqual([("measure", "Gain1"), ("measure", "Gain2")],
                                 [event for event in self.events if event[0] == "measure"])
                if failure == "voltage":
                    # 电压未设置成功时不打开输出，完成测量后仍独立尝试关断。
                    self.assertEqual([((3, False),), ((3, False),)], supply.set_output.call_args_list)

    def test_measurement_errors_and_cancellation_keep_power_output_unchanged(self) -> None:
        for error in (RuntimeError("测量报错"), TestExecutionCancelled("测试已取消")):
            with self.subTest(error=type(error).__name__):
                runner, _provider, _supply = self._power_runner(outcome=error)
                with self.assertRaises(type(error)) as raised:
                    runner.execute_item("Gain1")
                self.assertIs(error, raised.exception)
                self.assertEqual(TestStatus.ERROR, runner.result("Gain1").status)
                self.assertEqual([
                    ("voltage", 2, 12.5), ("output", 2, True), ("measure", "Gain1"),
                ], self.events)

    def test_normal_failed_result_still_closes_power(self) -> None:
        runner, _provider, _supply = self._power_runner(outcome=TestStatus.FAILED)
        self.assertEqual(TestStatus.FAILED, runner.execute_item("Gain1").status)
        self.assertEqual(("output", 3, False), self.events[-1])

    def _serial_runner(self, **kwargs):
        runner, _provider, _supply = self._power_runner(**kwargs)
        sender = Mock()
        sender.send_commands.side_effect = lambda commands, **_kwargs: self.events.append(("serial", commands))
        runner.set_serial_command_sender(sender)
        runner._config_service.update_test_item("Gain1", {
            "BeforeTestCommands": "AA 03 01 EE\nAA 03 02 EE",
            "AfterTestCommands": ["AA 03 00 EE", "00 FF"],
        })
        return runner, sender

    def test_serial_commands_surround_measurement_inside_power_actions(self) -> None:
        runner, sender = self._serial_runner()
        result = runner.execute_item("Gain1")
        self.assertEqual(TestStatus.PASSED, result.status)
        self.assertEqual([
            ("voltage", 2, 12.5), ("output", 2, True),
            ("serial", (bytes.fromhex("AA 03 01 EE"), bytes.fromhex("AA 03 02 EE"))),
            ("measure", "Gain1"),
            ("serial", (bytes.fromhex("AA 03 00 EE"), bytes.fromhex("00 FF"))),
            ("output", 3, False),
        ], self.events)
        self.assertEqual(2, sender.send_commands.call_count)

    def test_serial_failure_preserves_power_and_stops_current_item(self) -> None:
        for fail_on in (1, 2):
            with self.subTest(fail_on=fail_on):
                runner, sender = self._serial_runner()
                sender.send_commands.side_effect = (
                    [RuntimeError("写入失败")] if fail_on == 1 else [None, RuntimeError("写入失败")]
                )
                with self.assertRaisesRegex(RuntimeError, "写入失败"):
                    runner.execute_item("Gain1")
                self.assertEqual(TestStatus.ERROR, runner.result("Gain1").status)
                self.assertNotIn(("output", 3, False), self.events)
                self.assertEqual(fail_on == 2, ("measure", "Gain1") in self.events)

    def test_measurement_error_skips_after_commands_and_keeps_power_on(self) -> None:
        runner, sender = self._serial_runner(outcome=RuntimeError("测量失败"))
        with self.assertRaisesRegex(RuntimeError, "测量失败"):
            runner.execute_item("Gain1")
        self.assertEqual(1, sender.send_commands.call_count)
        self.assertNotIn(("output", 3, False), self.events)

    def test_cancellation_during_serial_send_skips_test_and_power_off(self) -> None:
        runner, sender = self._serial_runner()
        sender.send_commands.side_effect = lambda *_args, **_kwargs: runner.request_cancel()
        with self.assertRaises(TestExecutionCancelled):
            runner.execute_item("Gain1")
        self.assertNotIn(("measure", "Gain1"), self.events)
        self.assertNotIn(("output", 3, False), self.events)

    @staticmethod
    def _capture_cancel(runner):
        try:
            runner.execute_item("Gain1")
        except TestExecutionCancelled as exc:
            return exc
        raise AssertionError("取消请求未中断等待")


if __name__ == "__main__":
    unittest.main()
