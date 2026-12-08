"""文件名变量模板与可跨记录复用的只读运行字段。"""

import os
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from autotesting.application.rf_test_steps import TestExecutionContext
from autotesting.application.test_execution_service import TestExecutionService
from autotesting.application.workflow_editing import clone_steps
from autotesting.application.workflow_expressions import ValueType
from autotesting.application.workflow_test_step import WorkflowTestStep, validate_workflow
from autotesting.application.workflow_text import render_filename_prefix, validate_filename_template
from autotesting.domain.models import ConfigurationError
from drivers.instrument_screenshot import ScreenshotImage
from tests.test_screenshot_protocols import GIF
from tests.test_workflow_test_step import action, flow, item


STARTED = datetime(2026, 10, 28, 14, 30, 9, 123456)


class FilenameTemplateTest(unittest.TestCase):
    def test_formats_numbers_option_labels_and_sanitizes_variable_text(self):
        values = {"PN": "PN/1", "freq": 1400.1254, "mode": 0}
        inputs = [{"name": "mode", "choices": [{"value": 0, "label": "低本振/通道1"}]}]
        text = render_filename_prefix("{PN}_{freq:.3f}_{mode:label}", values, inputs)
        self.assertEqual("PN_1_1400.125_低本振_通道1", text)
        self.assertEqual("0004", render_filename_prefix("{index:04d}", {"index": 4}))

    def test_invalid_templates_and_missing_or_list_variables_are_rejected(self):
        known = {"x": ValueType("number"), "values": ValueType("list"), "timestamp": ValueType("text")}
        for template in ("{missing}", "{x.__class__}", "{x[0]}", "{x!r}", "{x:.100f}",
                         "{x:{timestamp}}", "../outside", "{values}", "{timestamp:.3f}", "{x", "name."):
            with self.subTest(template=template), self.assertRaises(ConfigurationError):
                validate_filename_template(template, known)
        with self.assertRaises(ConfigurationError):
            render_filename_prefix("{x}", {"x": "a" * 81})

    def test_copy_reconnects_filename_variable_references(self):
        workflow = flow([action("set", target="freq", expression="1400"),
            action("analyzer_screenshot", prefix="{freq:.3f}_{timestamp}"), action("result")])
        copied, _initial = clone_steps(workflow["steps"], workflow, {})
        self.assertIn("{" + copied[0]["target"] + ":.3f}", copied[1]["prefix"])
        self.assertIn("{timestamp}", copied[1]["prefix"])


class RuntimeFieldsTest(unittest.TestCase):
    def test_same_start_time_is_available_in_filename_measurement_and_result_metadata(self):
        with tempfile.TemporaryDirectory() as directory:
            analyzer = Mock()
            analyzer.screenshot.return_value = ScreenshotImage(GIF, "gif")
            workflow = flow([
                action("analyzer_screenshot", directory=directory, prefix="{SN}_{item_name}_{timestamp}_{freq:.3f}"),
                action("sample", expression="freq", label="{date}_{time}_{SN}", metadata={"captured_at": "${timestamp}"}),
                action("result", expression="freq", metadata={"captured_at": "${timestamp}", "serial_number": "${SN}"}),
            ], {"freq": 1400.1254}, cleanup=[])
            context = TestExecutionContext(SimpleNamespace(spectrum_analyzer=lambda: analyzer), pn="PN/1", run_started_at=STARTED)
            result = WorkflowTestStep().execute(item(workflow, name="增益"), context)
            variables = result.metadata["workflow_variables"]
            timestamp = "20261028_143009_123456"
            self.assertEqual(timestamp, variables["timestamp"])
            self.assertEqual("PN/1", result.metadata["serial_number"])
            self.assertEqual(variables["SN"], variables["PN"])
            self.assertEqual(timestamp, result.metadata["captured_at"])
            self.assertEqual(timestamp, result.measurements[0].metadata["captured_at"])
            self.assertEqual("20261028_143009_PN/1", result.measurements[0].name)
            path = Path(result.metadata["artifacts"][0]["path"])
            self.assertTrue(path.name.startswith(f"PN_1_增益_{timestamp}_1400.125_"))
            self.assertEqual(GIF, path.read_bytes())

    def test_runtime_fields_are_read_only_and_numeric_calculations_stay_numeric(self):
        for name in ("timestamp", "date", "time", "PN", "item_id", "item_name"):
            with self.subTest(name=name), self.assertRaises(ConfigurationError):
                validate_workflow(flow([action("set", target=name, expression="1"), action("result")]))
        with self.assertRaises(ConfigurationError):
            validate_workflow(flow([action("result", expression="timestamp + 1")]))

    def test_reusing_context_starts_each_new_test_with_a_new_time(self):
        context = TestExecutionContext(None)
        workflow = flow([action("result")], cleanup=[])
        with patch("autotesting.application.workflow_test_step.datetime") as clock:
            clock.now.side_effect = [STARTED, datetime(2026, 10, 28, 14, 31, 0)]
            first = WorkflowTestStep().execute(item(workflow), context)
            second = WorkflowTestStep().execute(item(workflow), context)
        self.assertNotEqual(first.metadata["workflow_variables"]["timestamp"], second.metadata["workflow_variables"]["timestamp"])
        self.assertIsNone(context.run_started_at)

    def test_execution_service_passes_current_pn_to_workflow_context(self):
        workflow = flow([action("result", metadata={"pipe": "${PN}"})], cleanup=[])
        config = Mock()
        config.get_test_item.return_value = item(workflow)
        config.list_test_items.return_value = []
        result = TestExecutionService(config, Mock(), sleep=lambda _seconds: None).execute_item("Custom", pn="PN88")
        self.assertEqual("PN88", result.metadata["pipe"])

    def test_existing_workflows_keep_their_custom_sn_input_or_result(self):
        result_step = action("result", metadata={"own": "${SN}", "legacy_serial": "${PN}"})
        custom_input = flow([result_step], cleanup=[])
        custom_input["inputs"] = [{"name": "SN", "type": "text", "default": "own serial field"}]
        custom_result = flow([action("set", target="SN", expression="17"), result_step], cleanup=[])
        context = TestExecutionContext(None, pn="SER001")
        for workflow, expected in ((custom_input, "own serial field"), (custom_result, 17.0)):
            with self.subTest(expected=expected):
                result = WorkflowTestStep().execute(item(workflow), context)
                self.assertEqual(expected, result.metadata["own"])
                self.assertEqual("SER001", result.metadata["legacy_serial"])


class FilenameEditorTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication
        cls.app = QApplication.instance() or QApplication([])

    def test_builtin_variable_can_be_inserted_and_saved(self):
        from autotesting.presentation.windows.workflow_editor_window import WorkflowEditorDialog
        dialog = WorkflowEditorDialog(flow([action("analyzer_screenshot"), action("result")]))
        self.addCleanup(dialog.close)
        editor = dialog._fields["prefix"]
        editor.setText("")
        editor.variables.setCurrentIndex(editor.variables.findData("timestamp"))
        editor.insert_button.click()
        self.assertEqual("{timestamp}", editor.text())
        self.assertEqual("{timestamp}", dialog.build_workflow()["steps"][0]["prefix"])
        self.assertTrue(dialog.validate_flow())


if __name__ == "__main__":
    unittest.main()
