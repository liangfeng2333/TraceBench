"""输入参数、保存前类型检查、变量选择和实时快照。"""

import os
import unittest
from copy import deepcopy
from unittest.mock import Mock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QThread
from PySide6.QtWidgets import QApplication, QLabel

from autotesting.application.rf_test_steps import TestExecutionCancelled, TestExecutionContext, TestStepConfigurationError
from autotesting.application.workflow_expressions import Expression, ValueType
from autotesting.application.workflow_inputs import parse_input_form, resolve_inputs
from autotesting.application.workflow_test_step import WorkflowTestStep, validate_workflow, workflow_scope
from autotesting.application.test_execution_service import TestExecutionService
from autotesting.domain.models import ConfigurationError
from autotesting.presentation.background_task import BackgroundTask
from autotesting.presentation.windows.workflow_editor_window import WorkflowEditorDialog
from autotesting.presentation.windows.workflow_inputs_widget import WorkflowInputsWidget
from tests.test_workflow_test_step import action, flow, item


def definition(name="offset", kind="number", default=-40, **extra):
    return {"name": name, "label": name, "type": kind, "default": default, "unit": "", **extra}


class WorkflowOptimizationTest(unittest.TestCase):
    def test_input_overrides_affect_result_without_changing_flow_or_defaults(self):
        workflow = flow([action("for_each", variable="v", values="points", body=[
            action("append", target="results", expression="v + offset")]),
            action("output", expression="mean(results)", unit="dB")], {"results": []},
            inputs=[definition(), definition("points", "list", [1, 2])])
        original = deepcopy(workflow)
        step = WorkflowTestStep()
        first = step.execute(item(workflow), TestExecutionContext(None))
        second = step.execute(item(workflow, WorkflowInputs={"offset": -20, "points": [3, 4]}), TestExecutionContext(None))
        self.assertEqual(-38.5, first.value)
        self.assertEqual(-16.5, second.value)
        self.assertEqual({"offset": -20, "points": [3, 4]}, second.metadata["workflow_inputs"])
        self.assertEqual(original, workflow)

    def test_input_types_bounds_collisions_and_readonly_rules(self):
        base = flow([action("output", expression="channel")], inputs=[definition("channel", "integer", 1, minimum=1, maximum=3)])
        for values in ({"channel": True}, {"channel": 1.0}, {"channel": 0}, {"channel": 4}, {"channel": "2"}, {"missing": 1}):
            with self.subTest(values=values), self.assertRaises(ConfigurationError):
                validate_workflow(base, values)
        for node in (action("set", target="channel", expression="2"), action("power_measure", target="channel")):
            bad = deepcopy(base)
            bad["steps"].insert(0, node)
            with self.assertRaisesRegex(ConfigurationError, "只读"):
                validate_workflow(bad)
        bad = deepcopy(base)
        bad["variables"] = {"channel": 1}
        with self.assertRaisesRegex(ConfigurationError, "重名"):
            validate_workflow(bad)
        bad = deepcopy(base)
        bad["inputs"].append(deepcopy(bad["inputs"][0]))
        with self.assertRaisesRegex(ConfigurationError, "重复"):
            validate_workflow(bad)

    def test_boolean_and_list_inputs_are_strict_and_default_lists_are_copied(self):
        workflow = flow([action("output")], inputs=[definition("enabled", "boolean", True), definition("points", "list", [1, 2])])
        self.assertEqual({"enabled": False, "points": [3]}, resolve_inputs(workflow, {"enabled": False, "points": [3]}))
        first = resolve_inputs(workflow)
        first["points"].append(9)
        self.assertEqual([1, 2], resolve_inputs(workflow)["points"])
        for values in ({"enabled": 1}, {"points": [True]}, {"points": [[1]]}):
            with self.assertRaises(ConfigurationError):
                resolve_inputs(workflow, values)

    def test_form_parsing_accepts_scientific_numbers_and_validates_integer_ranges(self):
        workflow = flow([action("output")], inputs=[definition("freq", default=1000), definition("channel", "integer", 1, minimum=1, maximum=3)])
        self.assertEqual({"freq": 2000., "channel": 2}, parse_input_form(workflow, {"freq": "2e3", "channel": "2"}))
        self.assertEqual({}, parse_input_form(workflow, {}))
        for values in ({"channel": "2.2"}, {"channel": "4"}, {"freq": "nan"}):
            with self.assertRaises(ConfigurationError):
                parse_input_form(workflow, values)

    def test_static_types_catch_invalid_arithmetic_logic_lists_and_function_signatures(self):
        bad = [
            flow([action("output", expression="values + 1")], {"values": [1]}),
            flow([action("power_voltage", value="enabled"), action("output")], {"enabled": True}),
            flow([action("append", target="value"), action("output")], {"value": 1}),
            flow([action("statistic", source="values"), action("output")], {"values": []}),
            flow([action("if", condition="1", then=[action("fail")]), action("output")]),
            flow([action("output", expression="min(1)")]),
            flow([action("output", expression="mean(1)")]),
            flow([action("output", expression="round(1, 0.5)")]),
            flow([action("output", expression="abs(1, 2)")]),
            flow([action("scpi_write", command="VOLT {enabled}"), action("output")], {"enabled": False}),
            flow([action("if", condition="True", then=[action("set", target="v", expression="1")],
                         **{"else": [action("set", target="v", expression="[]")]}), action("output")]),
        ]
        for workflow in bad:
            with self.subTest(workflow=workflow), self.assertRaises(ConfigurationError):
                validate_workflow(workflow)

    def test_static_range_and_literal_arithmetic_fail_before_instrument_access(self):
        provider = Mock()
        for node in (action("repeat", count="1.5", body=[action("set")]),
                     action("for_range", step="0", body=[action("set")]),
                     action("wait", seconds="-1"), action("set", expression="1 / 0")):
            with self.assertRaises(TestStepConfigurationError):
                WorkflowTestStep().execute(item(flow([action("source_output"), node, action("output")])), TestExecutionContext(provider))
        provider.signal_source.assert_not_called()

    def test_types_flow_through_loops_and_conditional_branches(self):
        workflow = flow([action("for_each", variable="v", values="[1, 2]", body=[
            action("append", target="values", expression="v")]), action("output", expression="mean(values)")], {"values": []})
        validate_workflow(workflow)
        self.assertEqual(1.5, WorkflowTestStep().execute(item(workflow), TestExecutionContext(None)).value)
        workflow = flow([action("if", condition="True", then=[action("set", target="values", expression="[1]")],
                                   **{"else": [action("set", target="values", expression="[2]")]}),
                         action("output", expression="mean(values)")])
        validate_workflow(workflow)

    def test_variable_choices_follow_step_scope_and_exclude_future_values(self):
        workflow = flow([action("for_range", variable="freq", body=[action("set", target="gain", expression="freq / 100"),
            action("append", target="values", expression="gain")]),
            action("set", target="average", expression="mean(values)"), action("output", expression="average")], {"values": []},
            inputs=[definition()])
        inside = workflow_scope(workflow, "1.body.2")
        self.assertEqual({"values", "offset", "freq", "gain", "analyzerOffset", "frontAttenuation", "measurementDelay",
                          "timestamp", "date", "time", "SN", "PN", "item_id", "item_name"}, set(inside))
        self.assertEqual("number", inside["gain"].kind)
        outside = workflow_scope(workflow, "2")
        self.assertNotIn("freq", outside)
        self.assertNotIn("gain", outside)
        self.assertNotIn("average", outside)

    def test_progress_reports_blocking_step_current_loop_and_bounded_lists(self):
        events = []
        workflow = flow([action("repeat", count="2", variable="i", body=[action("wait", seconds="0")]),
                         action("output", expression="len(values)")], {"values": list(range(30))})
        result = WorkflowTestStep().execute(item(workflow), TestExecutionContext(None, sleep=lambda _: None, on_workflow_event=events.append))
        waits = [event for event in events if event["path"] == "1.body.1" and event["state"] == "running"]
        self.assertEqual([1, 2], [event["loops"]["i"]["index"] for event in waits])
        self.assertEqual(2, waits[0]["loops"]["i"]["count"])
        self.assertEqual(20, len(waits[0]["variables"]["values"]))
        self.assertEqual(30, waits[0]["list_lengths"]["values"])
        self.assertEqual("completed", events[-1]["state"])
        self.assertEqual(30, len(result.metadata["workflow_variables"]["values"]))

    def test_cancelled_loop_keeps_partial_measurements_and_interruption_position(self):
        provider = Mock()
        provider.power_supply.return_value.measure_power.return_value = 2.5
        workflow = flow([action("repeat", count="3", variable="i", body=[
            action("power_measure", target="power"), action("wait", seconds="1")]), action("output")])
        events = []
        context = TestExecutionContext(provider, sleep=Mock(side_effect=TestExecutionCancelled("停止")),
                                       on_workflow_event=events.append)
        with self.assertRaises(TestExecutionCancelled) as raised:
            WorkflowTestStep().execute(item(workflow), context)
        metadata = raised.exception.workflow_metadata
        self.assertEqual("1.body.2", metadata["workflow_current_step"])
        self.assertEqual({"i": {"index": 1, "count": 3, "value": 0}}, metadata["workflow_loop_frames"])
        self.assertEqual(2.5, raised.exception.workflow_measurements[0].value)
        self.assertEqual("cancelled", metadata["workflow_trace"][-1]["status"])
        self.assertEqual("cancelled", events[-1]["state"])
        self.assertEqual(metadata["workflow_loop_frames"], events[-1]["loops"])

    def test_cancel_at_workflow_completion_retains_collected_values(self):
        test_item = item(flow([action("power_measure", target="power"), action("output", expression="power")]))
        config, provider = Mock(), Mock()
        config.list_test_items.return_value = [test_item]
        provider.power_supply.return_value.measure_power.return_value = 2.5
        service = TestExecutionService(config, provider)

        def progress(event):
            if event["state"] == "completed":
                service.request_cancel()

        with self.assertRaises(TestExecutionCancelled):
            service.execute_test_item(test_item, on_workflow_event=progress)
        result = service.result(test_item.item_id)
        self.assertEqual(2.5, result.measurements[0].value)
        self.assertEqual(2.5, result.metadata["workflow_variables"]["power"])

    def test_post_command_error_retains_finished_workflow_log(self):
        test_item = item(flow([action("output", expression="offset")], inputs=[definition()]), AfterTestCommands="AA")
        config = Mock()
        config.list_test_items.return_value = [test_item]
        sender = Mock()
        sender.send_commands.side_effect = RuntimeError("串口写失败")
        service = TestExecutionService(config, Mock(), serial_command_sender=sender)
        with self.assertRaisesRegex(RuntimeError, "串口写失败"):
            service.execute_test_item(test_item)
        result = service.result(test_item.item_id)
        self.assertEqual({"offset": -40}, result.metadata["workflow_inputs"])
        self.assertEqual("completed", result.metadata["workflow_trace"][-1]["status"])


class WorkflowOptimizationWidgetTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_input_form_preserves_invalid_drafts_and_defaults_update(self):
        workflow = flow([action("output")], inputs=[definition("freq", default=1000), definition("channel", "integer", 1, minimum=1, maximum=3)])
        widget = WorkflowInputsWidget()
        self.addCleanup(widget.close)
        widget.set_workflow(workflow)
        self.assertEqual({}, widget.raw_overrides())
        widget.editors["freq"].setText("2000")
        widget.editors["channel"].setText("bad")
        values = widget.raw_overrides()
        self.assertEqual("bad", values["channel"])
        widget.set_workflow(workflow)
        self.assertEqual("bad", widget.editors["channel"].text())
        widget.editors["channel"].setText("1")
        changed = deepcopy(workflow)
        changed["inputs"][1]["default"] = 2
        widget.set_workflow(changed)
        self.assertEqual("2", widget.editors["channel"].text())
        self.assertEqual("2000.0", widget.editors["freq"].text())

    def test_expression_completion_preserves_surrounding_expression(self):
        workflow = flow([action("output", expression="1 + power")], {"power": 5})
        dialog = WorkflowEditorDialog(workflow)
        self.addCleanup(dialog.close)
        edit = dialog._fields["expression"]
        edit.setText("1 + pow")
        edit.setCursorPosition(len(edit.text()))
        edit.insert_completion("power")
        self.assertEqual("1 + power", edit.text())
        edit.setText("2 * me")
        edit.insert_completion("mean()")
        self.assertEqual("2 * mean()", edit.text())
        self.assertEqual(len("2 * mean("), edit.cursorPosition())

    def test_input_declarations_and_initial_variables_are_separate_tabs(self):
        dialog = WorkflowEditorDialog(flow([action("output", expression="offset")]))
        self.addCleanup(dialog.close)
        dialog.add_input(definition())
        self.assertTrue(dialog.validate_flow())
        saved = dialog.build_workflow()
        self.assertEqual(-40, saved["inputs"][0]["default"])
        self.assertEqual({}, saved["variables"])

    def test_append_picker_excludes_inputs_scalars_and_future_variables(self):
        workflow = flow([action("append", target="values", expression="scalar"),
            action("set", target="future", expression="[]"), action("output")], {"values": [], "scalar": 1},
            inputs=[definition("points", "list", [1])])
        dialog = WorkflowEditorDialog(workflow)
        self.addCleanup(dialog.close)
        target = dialog._fields["target"]
        self.assertEqual(["values"], [target.itemData(i) for i in range(target.count())])
        edit = dialog._fields["expression"]
        edit.setText("points + scalar")
        self.assertTrue(any("数值" in label.text() and "#bd2525" in label.styleSheet()
                            for label in dialog.properties.findChildren(QLabel)))

    def test_background_progress_is_coalesced_and_delivered_on_ui_thread(self):
        received = []
        task = BackgroundTask(lambda: [task.report_progress({"value": i}) for i in range(1000)])
        task.progress.connect(lambda event: received.append((event, QThread.currentThread())))
        task.start()
        self.assertTrue(task.wait(1000))
        task.flush_progress()
        self.app.processEvents()
        self.assertEqual([({"value": 999}, self.app.thread())], received)
        task.deleteLater()
