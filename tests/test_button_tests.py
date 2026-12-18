"""B1～B5 的按钮绑定、执行隔离、固定排序和列表展示。"""

import os
import tempfile
import unittest
from contextlib import ExitStack
from copy import deepcopy
from pathlib import Path
from unittest.mock import Mock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QCoreApplication, QEvent, Qt
from PySide6.QtTest import QSignalSpy
from PySide6.QtWidgets import QApplication, QInputDialog, QMessageBox, QTabWidget

from autotesting.application.config_service import ConfigService
from autotesting.application.rf_test_steps import TestExecutionCancelled, create_default_test_step_registry
from autotesting.application.test_execution_service import TestExecutionService
from autotesting.application.test_selection_service import TestSelectionService
from autotesting.domain.models import BUTTON_TEST_IDS, ConfigurationError, ProjectConfig, ProjectInfo, TestItem
from autotesting.domain.test_results import TestResult, TestStatus
from autotesting.infrastructure.sqlite_test_data_repository import SqliteTestDataRepository
from autotesting.infrastructure.yaml_config_repository import YamlConfigRepository
from autotesting.infrastructure.yaml_method_repository import TestMethodLibrary
from autotesting.presentation.windows.config_editor_window import ConfigEditorDialog
from autotesting.presentation.windows.main_window import MainWindow
from autotesting.presentation.windows.workflow_log_window import WorkflowLogDialog
from autotesting.presentation.windows.test_selection_window import TestSelectionWindow
from drivers.keysight_n9020a import KeysightN9020A
from tests.qt_helpers import wait_until
from tests.test_spectrum_steps import resource as spectrum_resource
from tests.test_workflow_test_step import action, flow


def button_item(item_id, **parameters):
    return TestItem(item_id, {"name": f"功能 {item_id}", "steps": "buttonStub", **parameters})


class ButtonStep:
    def __init__(self):
        self.calls = []

    def validate(self, item):
        pass

    def execute(self, item, context):
        self.calls.append(item.item_id)
        if item.parameters.get("mutate_cache"):
            context.results_by_id["N1"].metadata["values"].append(99)
            context.results_by_id.clear()
        context.sleep(item.parameters.get("delay", 0))
        if item.parameters.get("raise_error"):
            raise RuntimeError("按钮执行报错")
        return TestResult(item.item_id, item.name, item.step,
            TestStatus(item.parameters.get("status", "passed")), value=7, metadata={"values": [7]})


class ButtonTestCase(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name)
        self.config = ProjectConfig(ProjectInfo("按钮测试配置"), [
            button_item("B5"), button_item("N1"), button_item("B1"), button_item("N2")])
        repository = YamlConfigRepository()
        self.path = self.root / "project.yaml"
        repository.save(self.path, self.config)
        self.config_service = ConfigService(repository)
        self.config = self.config_service.load(self.path)
        self.step = ButtonStep()
        registry = create_default_test_step_registry()
        registry.register("buttonStub", self.step)
        self.instruments = Mock()
        self.runner = TestExecutionService(self.config_service, self.instruments, registry)


class ButtonServiceTest(ButtonTestCase):
    def test_exact_ids_and_project_crud_keep_buttons_in_fixed_tail_order(self):
        self.assertEqual(["N1", "N2", "B1", "B5"], [item.item_id for item in self.config.test_items])
        for item_id in BUTTON_TEST_IDS:
            self.assertTrue(button_item(item_id).is_button_test)
        for item_id in ("B0", "B6", "b1", "B1_copy", "B10"):
            self.assertFalse(button_item(item_id).is_button_test)
        self.config.add_test_item(button_item("B3"), position=0)
        self.config.add_test_item(button_item("N3"))
        self.config.update_test_item("N2", button_item("B2"))
        self.assertEqual(["N1", "N3", "B1", "B2", "B3", "B5"], [item.item_id for item in self.config.test_items])

    def test_buttons_stay_out_of_default_select_all_and_restored_selection(self):
        service = TestSelectionService()
        for select_all in (None, True, False):
            service.load_project(self.config, select_all=select_all)
            self.assertFalse(set(BUTTON_TEST_IDS).intersection(service.selected_item_ids))
            service.select_all()
            self.assertEqual(["N1", "N2"], service.selected_item_ids)
            service.select_defaults()
            self.assertEqual(["N1", "N2"], service.selected_item_ids)
        service.set_selected(["B5", "N2", "B1", "N1"])
        self.assertEqual(["N2", "N1"], service.selected_item_ids)
        self.assertEqual(["B1", "B5"], [item.item_id for item in service.available_items()])
        with self.assertRaises(ConfigurationError):
            service.add(["unknown"])

    def test_button_success_failure_and_error_never_change_normal_result_cache(self):
        self.runner.execute_item("N1")
        expected = deepcopy(self.runner.results)
        for status in ("passed", "failed", "measured"):
            self.config_service.update_test_item("B1", {"status": status, "mutate_cache": True})
            self.assertEqual(TestStatus(status), self.runner.execute_item("B1").status)
            self.assertEqual(expected, self.runner.results)
        self.config_service.update_test_item("B1", {"raise_error": True})
        with self.assertRaisesRegex(RuntimeError, "按钮执行报错"):
            self.runner.execute_item("B1")
        self.assertEqual(expected, self.runner.results)

    def test_bulk_execution_excludes_buttons_and_button_results_cannot_be_dependencies(self):
        self.assertEqual(["N1", "N2"], [result.item_id for result in self.runner.execute_items()])
        self.assertEqual(["N1", "N2"], self.step.calls)
        with self.assertRaisesRegex(ConfigurationError, "按钮"):
            self.runner.execute_items(["B1"])
        self.config_service.update_test_item("N2", {"steps": "testWorkflowSteps", "Workflow": flow([
            action("dependency_value", reference="B1", target="reading"), action("output", expression="reading")])})
        self.assertIn("不保存结果", self.runner.validate_configuration()["N2"])

    def test_button_execution_keeps_configured_serial_and_power_actions(self):
        sender = Mock()
        self.runner.set_serial_command_sender(sender)
        self.config_service.update_test_item("B1", {
            "BeforeTestCommands": ["AA 01"], "AfterTestCommands": ["AA 00"],
            "PowerOn": {"Enabled": True, "Channel": 1, "Voltage": 12},
            "PowerOff": {"Enabled": True, "Channel": 1, "Voltage": 0}})
        self.runner.execute_item("B1")
        self.assertEqual([(bytes.fromhex("AA 01"),), (bytes.fromhex("AA 00"),)],
                         [call.args[0] for call in sender.send_commands.call_args_list])
        supply = self.instruments.power_supply.return_value
        supply.set_voltage.assert_called_once_with(1, 12)
        self.assertEqual([(1, True), (1, False)], [call.args for call in supply.set_output.call_args_list])
        self.assertEqual({}, self.runner.results)


class ButtonWindowTest(ButtonTestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def window(self):
        repository = SqliteTestDataRepository(self.root / "results.sqlite3")
        window = MainWindow(self.config_service, test_execution_service=self.runner, test_data_repository=repository)
        window.load_project_config(self.config)
        self.addCleanup(self.close_window, window)
        return window

    @staticmethod
    def close_window(window):
        window.close()
        wait_until(lambda: window._shutdown_complete)

    def test_buttons_use_item_names_hide_missing_and_refresh_on_config_change(self):
        window = self.window()
        self.assertFalse(window.ui.pushButton_4.isHidden())
        self.assertEqual("功能 B1", window.ui.pushButton_4.text())
        self.assertEqual("功能 B5", window.ui.pushButton_8.text())
        self.assertTrue(all(window._button_test_buttons[key].isHidden() for key in ("B2", "B3", "B4")))
        self.assertEqual(2, window.ui.tableWidget.columnCount())
        self.assertEqual(["N1", "N2"], window.selection_service.selected_item_ids)
        self.config_service.delete_test_item("B1")
        self.config_service.update_test_item("B5", {"name": "关闭输出"})
        window.load_project_config(self.config_service.config)
        self.assertTrue(window.ui.pushButton_4.isHidden())
        self.assertEqual("关闭输出", window.ui.pushButton_8.text())

    def test_button_runs_without_pn_or_selection_and_never_writes_table_or_database(self):
        window = self.window()
        window.selection_service.clear()
        window.refresh_selection_views()
        window.ui.lineEdit.clear()
        snapshot = window.get_full_project_table_snapshot()
        with ExitStack() as stack:
            spies = [stack.enter_context(patch.object(window.test_data_repository, name))
                     for name in ("ensure_row", "save_cells", "save_attempt")]
            table_spies = [stack.enter_context(patch.object(window, name, side_effect=AssertionError("操作了表格")))
                           for name in ("_ensure_pn_row", "_show_current_item", "_write_test_result")]
            window.ui.pushButton_4.click()
            wait_until(lambda: not window._execution_active)
        for spy in spies + table_spies:
            spy.assert_not_called()
        self.assertEqual(snapshot, window.get_full_project_table_snapshot())
        self.assertEqual(0, window.ui.tableWidget.rowCount())
        self.assertEqual({}, self.runner.results)
        self.assertIn("#00AA00", window.ui.label_3.styleSheet())
        self.assertEqual([], list(window.test_data_repository.load_rows(window._project_storage_key)))

    def test_buttons_preserve_normal_table_results_and_paused_sequence_state_for_all_outcomes(self):
        window = self.window()
        window.ui.lineEdit.setText("001")
        window.run_single_test()
        wait_until(lambda: not window._execution_active)
        table_before = window.get_full_project_table_snapshot()
        rows_before = window.test_data_repository.load_rows(window._project_storage_key)
        attempts_before = window.test_data_repository.load_attempts(window._project_storage_key)
        cache_before = deepcopy(self.runner.results)
        sequence_before = (window._next_test_index, window._active_pn, window._execution_item_ids,
                           window._run_had_failures, window.ui.comboBox.currentData(), window.ui.tableWidget.currentRow(),
                           window.ui.tableWidget.currentColumn())
        for parameters in ({"status": "passed"}, {"status": "failed"}, {"status": "measured"}, {"raise_error": True}):
            with self.subTest(parameters=parameters):
                self.config_service.update_test_item("B1", parameters)
                window.ui.pushButton_4.click()
                wait_until(lambda: not window._execution_active)
                color = "#CC0000" if parameters.get("status") == "failed" or parameters.get("raise_error") else "#00AA00"
                self.assertIn(color, window.ui.label_3.styleSheet())
                self.assertEqual(table_before, window.get_full_project_table_snapshot())
                self.assertEqual(rows_before, window.test_data_repository.load_rows(window._project_storage_key))
                self.assertEqual(attempts_before, window.test_data_repository.load_attempts(window._project_storage_key))
                self.assertEqual(cache_before, self.runner.results)
                self.assertEqual(sequence_before, (window._next_test_index, window._active_pn, window._execution_item_ids,
                    window._run_had_failures, window.ui.comboBox.currentData(), window.ui.tableWidget.currentRow(),
                    window.ui.tableWidget.currentColumn()))
        window.run_next_parameter()
        wait_until(lambda: not window._execution_active)
        self.assertEqual(["N1", "B1", "B1", "B1", "B1", "N2"], self.step.calls)

    def test_stop_and_reentry_do_not_save_button_attempts(self):
        self.config_service.update_test_item("B1", {"delay": 30})
        window = self.window()
        window.ui.pushButton_4.click()
        wait_until(lambda: "B1" in self.step.calls)
        self.assertFalse(window.ui.pushButton_4.isEnabled())
        self.assertFalse(window.ui.pushButton_8.isEnabled())
        window.run_button_test("B5")
        window.ui.pushButton_11.click()
        wait_until(lambda: not window._execution_active)
        self.assertEqual(["B1"], self.step.calls)
        self.assertEqual({}, self.runner.results)
        self.assertIn("#FFFF00", window.ui.label_3.styleSheet())
        self.assertTrue(window.ui.pushButton_8.isEnabled())
        self.assertEqual((), window.test_data_repository.load_attempts(window._project_storage_key))
        self.assertEqual(0, window.ui.tableWidget.rowCount())

    def test_button_only_project_workflow_monitor_stays_manual_and_no_history_is_saved(self):
        self.config.test_items = [TestItem("B2", {"name": "检查状态", "steps": "testWorkflowSteps",
            "Workflow": flow([action("output", expression="7")])})]
        window = self.window()
        self.assertEqual(0, window.ui.tableWidget.columnCount())
        window.ui.pushButton_5.click()
        wait_until(lambda: not window._execution_active)
        self.assertEqual(0, window.ui.tableWidget.rowCount())
        self.assertEqual({}, self.runner.results)
        self.assertEqual({}, window._workflow_logs)
        monitor = window.child_windows["workflow_monitor"]
        self.assertFalse(monitor.isVisible())
        window._workflow_monitor_action.trigger()
        self.assertTrue(monitor.isVisible())
        self.assertEqual((), window.test_data_repository.load_attempts(window._project_storage_key))

    def curve_button(self, tail=None):
        self.instruments.spectrum_analyzer.return_value = KeysightN9020A(spectrum_resource())
        self.config.test_items = [TestItem("B2", {"name": "保存曲线", "steps": "testWorkflowSteps",
            "Workflow": flow([action("analyzer_read_trace", seconds="0", save_csv=True,
                                     directory=str(self.root), prefix="button_curve"),
                              *(tail or [action("output", expression="len(tracePowers)")])], cleanup=[])})]
        return self.window()

    def test_curve_button_displays_chart_and_csv_and_can_reopen_without_saving_history(self):
        window = self.curve_button()
        self.assertFalse(window._button_result_action.isEnabled())
        window.ui.pushButton_5.click()
        wait_until(lambda: not window._execution_active)
        dialog = next(widget for widget in window.child_windows.values() if isinstance(widget, WorkflowLogDialog))
        self.assertTrue(dialog.isVisible())
        self.assertFalse(dialog.isModal())
        tabs = dialog.findChild(QTabWidget)
        self.assertEqual("曲线与文件", tabs.tabText(tabs.currentIndex()))
        viewer = tabs.currentWidget()
        self.assertEqual(11, viewer.chart.series()[0].count())
        self.assertEqual(1, viewer.files.count())
        self.assertTrue(Path(viewer.files.item(0).text()).is_file())
        self.assertTrue(window.ui.pushButton_5.isEnabled())
        self.assertEqual(0, window.ui.tableWidget.rowCount())
        self.assertEqual({}, self.runner.results)
        self.assertEqual((), window.test_data_repository.load_attempts(window._project_storage_key))
        dialog.close()
        window._button_result_action.trigger()
        reopened = [widget for widget in window.child_windows.values()
                    if isinstance(widget, WorkflowLogDialog) and widget.isVisible()]
        self.assertEqual(1, len(reopened))
        tabs = reopened[0].findChild(QTabWidget)
        self.assertEqual(11, tabs.currentWidget().chart.series()[0].count())

    def test_curve_collected_before_error_is_still_displayed(self):
        window = self.curve_button([action("set", target="divisor", expression="0"),
                                    action("output", expression="1 / divisor")])
        window.ui.pushButton_5.click()
        wait_until(lambda: not window._execution_active)
        self.assertEqual("error", window._last_button_result["status"])
        dialog = next(widget for widget in window.child_windows.values() if isinstance(widget, WorkflowLogDialog))
        self.assertTrue(dialog.isVisible())
        self.assertEqual(11, dialog.findChild(QTabWidget).currentWidget().chart.series()[0].count())

    def test_repeated_button_curves_close_previous_result_dialogs(self):
        window = self.curve_button()
        window.ui.pushButton_5.click()
        wait_until(lambda: not window._execution_active)
        for _ in range(3):
            previous = window.child_windows["button_result"]
            destroyed = QSignalSpy(previous.destroyed)
            window.ui.pushButton_5.click()
            wait_until(lambda: not window._execution_active)
            QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
            self.assertEqual(1, destroyed.count())
            dialog = window.child_windows["button_result"]
            self.assertEqual([dialog], window.findChildren(WorkflowLogDialog))
            self.assertTrue(dialog.isVisible())
            self.assertEqual(11, dialog.findChild(QTabWidget).currentWidget().chart.series()[0].count())

    def test_plain_button_result_stays_manual_and_menu_shows_latest_execution(self):
        window = self.window()
        window.ui.pushButton_4.click()
        wait_until(lambda: not window._execution_active)
        self.assertEqual([], [widget for widget in window.child_windows.values() if isinstance(widget, WorkflowLogDialog)])
        window.ui.pushButton_8.click()
        wait_until(lambda: not window._execution_active)
        self.assertEqual("B5", window._last_button_result["item_id"])
        window._button_result_action.trigger()
        dialog = next(widget for widget in window.child_windows.values() if isinstance(widget, WorkflowLogDialog))
        self.assertTrue(dialog.isVisible())
        self.assertIn("功能 B5", dialog.windowTitle())
        self.assertEqual(3, dialog.findChild(QTabWidget).count())

    def test_available_list_styles_buttons_at_end_and_does_not_select_them(self):
        selection = TestSelectionService()
        selection.load_project(self.config, select_all=False)
        view = TestSelectionWindow(selection, lambda: None)
        self.addCleanup(view.close)
        keys = [view.ui.listWidget.item(row).data(Qt.ItemDataRole.UserRole) for row in range(view.ui.listWidget.count())]
        self.assertEqual(["N1", "N2", "B1", "B5"], keys)
        for row in (2, 3):
            entry = view.ui.listWidget.item(row)
            self.assertTrue(entry.font().bold())
            self.assertFalse(entry.flags() & Qt.ItemFlag.ItemIsSelectable)
            self.assertIn("按钮测试", entry.text())
        view.move_all_to_selected()
        self.assertEqual(["N1", "N2"], selection.selected_item_ids)
        self.assertEqual(2, view.ui.listWidget.count())

    def test_missing_button_dependency_does_not_show_popup_and_can_recover(self):
        self.config.test_items = [button_item("N1"), TestItem("B1", {"name": "依赖检查", "steps": "testWorkflowSteps",
            "Workflow": flow([action("dependency_value", reference="N1", target="value"),
                              action("output", expression="value")])})]
        window = self.window()
        with patch.object(QMessageBox, "warning") as warning:
            window.ui.pushButton_4.click()
            wait_until(lambda: not window._execution_active)
        warning.assert_not_called()
        self.assertFalse(window._execution_active)
        self.assertTrue(window._last_button_result["metadata"]["missing_dependencies"])
        self.assertIn("#CC0000", window.ui.label_3.styleSheet())
        self.assertEqual(0, window.ui.tableWidget.rowCount())
        self.runner.execute_item("N1")
        window.ui.pushButton_4.click()
        wait_until(lambda: not window._execution_active)
        self.assertIn("#00AA00", window.ui.label_3.styleSheet())


class ButtonEditorTest(ButtonTestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def editor(self):
        editor = ConfigEditorDialog(self.config, ["buttonStub", "testWorkflowSteps"], str(self.path), lambda _: None,
                                    method_library=TestMethodLibrary(self.root / "methods.yaml"))
        self.addCleanup(editor.close)
        return editor

    @staticmethod
    def ids(editor):
        return [editor.ui.itemList.item(row).data(Qt.ItemDataRole.UserRole) for row in range(editor.ui.itemList.count())]

    def test_button_order_is_fixed_and_normal_items_cannot_cross_into_button_tail(self):
        editor = self.editor()
        self.assertEqual(["N1", "N2", "B1", "B5"], self.ids(editor))
        for row in (2, 3):
            editor.ui.itemList.setCurrentRow(row)
            entry = editor.ui.itemList.item(row)
            self.assertTrue(entry.font().bold())
            self.assertEqual("#2563eb", entry.foreground().color().name())
            self.assertFalse(editor.ui.moveUpButton.isEnabled())
            self.assertFalse(editor.ui.moveDownButton.isEnabled())
            self.assertFalse(editor.ui.defaultSelectedCheckBox.isEnabled())
            editor.move_item(-1)
            editor.move_item(1)
            self.assertEqual(["N1", "N2", "B1", "B5"], self.ids(editor))
        editor.ui.itemList.setCurrentRow(1)
        self.assertFalse(editor.ui.moveDownButton.isEnabled())
        editor.move_item(1)
        editor.move_item(-1)
        self.assertEqual(["N2", "N1", "B1", "B5"], self.ids(editor))
        self.assertEqual(self.ids(editor), [item.item_id for item in editor.build_config().test_items])

    def test_add_paste_cut_and_undo_keep_reserved_buttons_sorted_at_tail(self):
        editor = self.editor()
        with patch.object(QInputDialog, "getText", return_value=("B3", True)):
            editor.add_item()
        self.assertEqual("B3", editor._selected_id())
        self.assertEqual(["N1", "N2", "B1", "B3", "B5"], self.ids(editor))
        editor.ui.itemNameEdit.setText("复位设备")
        self.assertIn("按钮测试", editor.ui.itemList.currentItem().text())
        editor.copy_item()
        editor.paste_item()
        self.assertEqual(["N1", "N2", "B3_copy", "B1", "B3", "B5"], self.ids(editor))
        self.assertEqual("B3_copy", editor._selected_id())
        editor.undo_item()
        self.assertEqual(["N1", "N2", "B1", "B3", "B5"], self.ids(editor))
        editor.ui.itemList.setCurrentRow(3)
        editor.cut_item()
        editor.ui.itemList.setCurrentRow(0)
        editor.paste_item()
        self.assertEqual(["N1", "N2", "B1", "B3", "B5"], self.ids(editor))
        self.assertEqual("B3", editor._selected_id())
        with patch.object(QInputDialog, "getText", return_value=("N3", True)):
            editor.add_item()
        self.assertEqual(["N1", "N2", "N3", "B1", "B3", "B5"], self.ids(editor))
        self.assertEqual("N3", editor._selected_id())
