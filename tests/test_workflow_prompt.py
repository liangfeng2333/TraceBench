"""提示模板、编辑器以及跨线程弹窗的确认、停止和超时。"""

import os
import threading
import unittest
from unittest.mock import Mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt
from PySide6.QtGui import QTextCursor
from PySide6.QtWidgets import QApplication, QMessageBox, QWidget

from autotesting.application.rf_test_steps import TestExecutionCancelled, TestExecutionContext, TestExecutionError
from autotesting.application.test_execution_service import TestExecutionService
from autotesting.application.workflow_editing import clone_steps
from autotesting.application.workflow_schema import search_actions
from autotesting.application.workflow_test_step import WorkflowTestStep, validate_workflow
from autotesting.application.workflow_text import render_message_template
from autotesting.domain.models import ConfigurationError
from autotesting.presentation.background_task import BackgroundTask
from autotesting.presentation.workflow_prompt import WorkflowPromptController
from autotesting.presentation.windows.workflow_editor_window import WorkflowEditorDialog
from tests.qt_helpers import wait_until
from tests.test_workflow_test_step import action, flow, item


class PromptWorkflowTest(unittest.TestCase):
    def test_prompt_renders_current_loop_values_and_service_passes_presenter(self):
        workflow = flow([
            action("repeat", variable="index", count="2", body=[
                action("set", target="power", expression="index + 1.25"),
                action("prompt", dialog_title="提示 {PN}", message="{item_name}\n功率 {power:.2f} dBm"),
            ]), action("result", expression="2"),
        ], cleanup=[])
        prompt, config = Mock(), Mock()
        config.get_test_item.return_value = item(workflow)
        config.list_test_items.return_value = []
        service = TestExecutionService(config, Mock(), sleep=lambda _seconds: None)
        service.set_workflow_prompt(prompt)
        result = service.execute_item("Custom", pn="001")
        self.assertEqual(2, result.value)
        self.assertEqual([
            ("提示 001", "自定义测试\n功率 1.25 dBm"),
            ("提示 001", "自定义测试\n功率 2.25 dBm"),
        ], [call.args for call in prompt.show_prompt.call_args_list])
        records = [entry for entry in result.metadata["workflow_trace"] if entry["action"] == "prompt"]
        self.assertTrue(all("已确认" in entry["detail"] for entry in records))

    def test_preflight_rejects_missing_out_of_scope_and_invalid_templates(self):
        for template in ("", " ", "{missing}", "{PN:.3f}", "{PN.__class__}", "{PN[0]}",
                         "{PN!r}", "{value:.100f}", "{value:{PN}}", "{value", "{values}", "x" * 4097):
            with self.subTest(template=template), self.assertRaises(ConfigurationError):
                validate_workflow(flow([action("prompt", message=template), action("result")],
                    {"value": 1, "values": []}))
        with self.assertRaises(ConfigurationError):
            validate_workflow(flow([action("prompt", message="{later}"),
                action("set", target="later", expression="1"), action("result")]))
        with self.assertRaises(ConfigurationError):
            validate_workflow(flow([action("prompt", dialog_title="{missing}"), action("result")]))

    def test_message_preserves_paths_braces_multiline_and_option_labels(self):
        text = render_message_template("{{检查}} <连接> C:\\test\n{PN}: {value:.2f} / {mode:label}",
            {"PN": "A/B", "value": 1.234, "mode": 0},
            [{"name": "mode", "choices": [{"value": 0, "label": "低频"}]}])
        self.assertEqual("{检查} <连接> C:\\test\nA/B: 1.23 / 低频", text)
        for template, values in (("{v}", {}), ("{v}", {"v": []}),
                                 ("{v:d}", {"v": 1.5}), ("{v}", {"v": "x" * 16385})):
            with self.subTest(template=template, value_type=type(values.get("v"))), self.assertRaises(ConfigurationError):
                render_message_template(template, values)

    def test_copy_reconnects_prompt_references(self):
        workflow = flow([action("set", target="power", expression="2"),
            action("prompt", dialog_title="{power}", message="功率 {power:.2f} {PN}"), action("result")])
        copied, _ = clone_steps(workflow["steps"], workflow, {})
        self.assertEqual("{" + copied[0]["target"] + "}", copied[1]["dialog_title"])
        self.assertEqual("功率 {" + copied[0]["target"] + ":.2f} {PN}", copied[1]["message"])
        validate_workflow({**workflow, "steps": copied})

    def test_missing_presenter_errors_and_cancellation_cleans_up_rf(self):
        with self.assertRaisesRegex(TestExecutionError, "未配置弹窗"):
            WorkflowTestStep().execute(item(flow([action("prompt"), action("result")])), TestExecutionContext(None))
        provider, prompt = Mock(), Mock()
        prompt.show_prompt.side_effect = TestExecutionCancelled("停止")
        context = TestExecutionContext(provider, workflow_prompt=prompt)
        with self.assertRaises(TestExecutionCancelled):
            WorkflowTestStep().execute(item(flow([
                action("source_output"), action("prompt"), action("result"),
            ])), context)
        self.assertEqual([True, False], [call.args[0] for call in provider.signal_source.return_value.set_output.call_args_list])


class PromptQtTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.parent = QWidget()
        self.prompt = WorkflowPromptController(self.parent)
        self.cancelled = threading.Event()
        self.workers = []

    def tearDown(self):
        self.cancelled.set()
        for worker in self.workers:
            wait_until(lambda: not worker.isRunning())
            worker.wait()
        self.app.processEvents()
        self.parent.close()
        self.parent.deleteLater()

    def check_cancelled(self):
        if self.cancelled.is_set():
            raise TestExecutionCancelled("停止测试")

    def start(self, operation=None):
        worker = BackgroundTask(operation or (lambda: self.prompt.show_prompt(
            "操作提示", "<b>连接设备</b>\nPN 001", check_cancelled=self.check_cancelled)))
        self.workers.append(worker)
        worker.start()
        wait_until(lambda: bool(self.prompt._dialogs) or not worker.isRunning())
        self.assertTrue(self.prompt._dialogs)
        return worker, next(iter(self.prompt._dialogs.values()))

    def test_dialog_waits_for_confirmation_and_uses_plain_text(self):
        worker, box = self.start()
        self.assertTrue(worker.isRunning())
        self.assertEqual(self.app.thread(), box.thread())
        self.assertEqual(Qt.TextFormat.PlainText, box.textFormat())
        self.assertEqual("<b>连接设备</b>\nPN 001", box.text())
        box.button(QMessageBox.StandardButton.Ok).click()
        wait_until(lambda: not worker.isRunning())
        self.assertIsNone(worker.error)
        self.assertFalse(self.prompt._dialogs)

    def test_stop_button_and_close_cancel_wait(self):
        for close in (False, True):
            with self.subTest(close=close):
                worker, box = self.start()
                if close:
                    box.close()
                else:
                    box.button(QMessageBox.StandardButton.Cancel).click()
                wait_until(lambda: not worker.isRunning())
                self.assertIsInstance(worker.error, TestExecutionCancelled)
                self.assertFalse(self.prompt._dialogs)

    def test_external_cancel_dismisses_dialog(self):
        worker, box = self.start()
        self.cancelled.set()
        wait_until(lambda: not worker.isRunning() and not self.prompt._dialogs)
        self.assertIsInstance(worker.error, TestExecutionCancelled)

    def test_workflow_timeout_dismisses_dialog(self):
        workflow = flow([action("prompt"), action("result")], timeout_seconds=1, cleanup=[])
        worker, box = self.start(lambda: WorkflowTestStep().execute(item(workflow), TestExecutionContext(
            None, workflow_prompt=self.prompt, is_cancelled=self.cancelled.is_set)))
        wait_until(lambda: not worker.isRunning() and not self.prompt._dialogs)
        self.assertIsInstance(worker.error, TestExecutionError)
        self.assertIn("流程执行超时", str(worker.error))

    def test_cancel_before_queued_show_does_not_leave_stale_dialog(self):
        request_done = threading.Event()
        def operation():
            calls = 0
            def check():
                nonlocal calls
                calls += 1
                if calls > 1:
                    raise TestExecutionCancelled("立即停止")
            try:
                self.prompt.show_prompt("提示", "内容", check_cancelled=check)
            finally:
                request_done.set()
        worker = BackgroundTask(operation)
        self.workers.append(worker)
        worker.start()
        self.assertTrue(request_done.wait(2))
        wait_until(lambda: not worker.isRunning())
        self.assertIsInstance(worker.error, TestExecutionCancelled)
        self.assertFalse(self.prompt._dialogs)

    def test_editor_inserts_available_variables_and_round_trips_templates(self):
        workflow = flow([action("set", target="power", expression="1.25"),
            action("prompt"), action("set", target="later", expression="0"), action("result")])
        dialog = WorkflowEditorDialog(workflow)
        self.addCleanup(dialog.close)
        dialog.tree.setCurrentItem(dialog._items["2"])
        editor = dialog._fields["message"]
        editor.setText("功率：\n")
        editor.edit.moveCursor(QTextCursor.MoveOperation.End)
        editor.variables.setCurrentIndex(editor.variables.findData("power"))
        editor.insert_button.click()
        self.assertEqual("功率：\n{power}", editor.text())
        self.assertEqual(-1, editor.variables.findData("later"))
        title = dialog._fields["dialog_title"]
        title.setText("")
        title.variables.setCurrentIndex(title.variables.findData("PN"))
        title.insert_button.click()
        self.assertEqual("{PN}", title.text())
        saved = dialog.build_workflow()
        self.assertEqual("功率：\n{power}", saved["steps"][1]["message"])
        self.assertTrue(dialog.validate_flow())
        self.assertIn("prompt", dict(search_actions("弹窗", "流程控制")))


if __name__ == "__main__":
    unittest.main()
