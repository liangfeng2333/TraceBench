"""方法交换、项目库合并及其原子性、界面入口和重启恢复。"""

import os
import tempfile
import unittest
from copy import deepcopy
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

import yaml

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication, QFileDialog, QMessageBox, QTableWidgetItem

from autotesting.application.config_service import ConfigService
from autotesting.application.method_templates import workflow_digest
from autotesting.application.rf_test_steps import TestExecutionContext
from autotesting.application.workflow_test_step import WorkflowTestStep
from autotesting.domain.models import ConfigurationError, ProjectConfig, ProjectInfo
from autotesting.infrastructure.app_settings_repository import AppSettingsRepository
from autotesting.infrastructure.yaml_config_repository import YamlConfigRepository
from autotesting.infrastructure.yaml_method_repository import TestMethodLibrary
from autotesting.presentation.windows.config_editor_window import ConfigEditorDialog
from autotesting.presentation.windows.main_window import MainWindow
from autotesting.presentation.windows.method_library_window import MethodLibraryDialog
from autotesting.presentation.windows.project_library_window import ProjectLibraryDialog
from tests.qt_helpers import wait_until
from tests.test_workflow_test_step import action, flow, item


class ExchangeTestCase(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        override = patch.dict(os.environ, {"AUTOTESTING_DATA_DIR": directory.name})
        override.start()
        self.addCleanup(override.stop)
        self.library = TestMethodLibrary(self.root / "methods.yaml")
        self.repository = YamlConfigRepository()

    def method(self, expression="7", method_id=None):
        return self.library.publish(flow([action("output", expression=expression)]), method_id)

    def project(self, name, entry=None):
        entry = entry or self.method()
        return ProjectConfig(ProjectInfo(name), [item(entry["workflow"], WorkflowMethod=self.library.reference(entry))])

    def source(self, name, configs):
        path = self.root / name
        self.repository.save_all(path, configs)
        return path


class MethodExchangeTest(ExchangeTestCase):
    def test_selected_export_preserves_all_versions_and_reimport_is_idempotent(self):
        first = self.method()
        second = self.method("8", first["id"])
        other = flow([action("output", expression="9")])
        other["name"] = "另一个方法"
        self.library.publish(other)
        original = self.library.path.read_bytes()
        exported = self.root / "export.yaml"
        self.assertEqual(2, self.library.export_file(exported, [first["id"]]))
        self.assertEqual(original, self.library.path.read_bytes())
        imported = TestMethodLibrary(self.root / "imported.yaml")
        self.assertEqual((2, 0), imported.import_file(exported))
        self.assertEqual([first, second], [e for e in imported.entries() if not e.get("builtin")])
        with patch.object(imported, "_save_users", side_effect=AssertionError("重复导入不应写文件")):
            self.assertEqual((0, 2), imported.import_file(exported))

    def test_conflicting_or_invalid_late_entry_never_partially_imports(self):
        first = self.method()
        original = self.library.path.read_bytes()
        new = {**deepcopy(first), "id": "another-id"}
        conflict = deepcopy(first)
        conflict["workflow"]["steps"][0]["expression"] = "100"
        conflict["sha256"] = workflow_digest(conflict["workflow"])
        invalid = {**deepcopy(first), "id": "bad", "sha256": "wrong"}
        for last in (conflict, invalid, {**first, "id": "builtin.fake"}, {**first, "builtin": True}):
            with self.subTest(last=last):
                source = self.root / "incoming.yaml"
                source.write_text(yaml.safe_dump({"methods": [new, last]}), encoding="utf-8")
                with self.assertRaises(ConfigurationError):
                    self.library.import_file(source)
                self.assertEqual(original, self.library.path.read_bytes())

    def test_failed_import_write_and_export_to_library_preserve_original(self):
        first = self.method()
        incoming = self.root / "incoming.yaml"
        incoming.write_text(yaml.safe_dump({"methods": [{**first, "id": "new"}]}), encoding="utf-8")
        original = self.library.path.read_bytes()
        with patch("autotesting.infrastructure.yaml_config_repository.os.replace", side_effect=OSError("写入失败")):
            with self.assertRaises(ConfigurationError):
                self.library.import_file(incoming)
        with self.assertRaisesRegex(ConfigurationError, "不能覆盖"):
            self.library.export_file(self.library.path)
        self.assertEqual(original, self.library.path.read_bytes())

    def test_import_keeps_distinct_method_ids_with_same_name_and_validates_file_type(self):
        first = self.method()
        source = self.root / "incoming.yaml"
        source.write_text(yaml.safe_dump({"methods": [{**first, "id": "same-name-other-id"}]}), encoding="utf-8")
        self.assertEqual((1, 0), self.library.import_file(source))
        self.assertEqual(2, len([e for e in self.library.entries() if not e.get("builtin")]))
        project = self.source("project.yaml", [self.project("甲", first)])
        original = self.library.path.read_bytes()
        with self.assertRaisesRegex(ConfigurationError, "项目配置"):
            self.library.import_file(project)
        self.assertEqual(original, self.library.path.read_bytes())
        with self.assertRaisesRegex(ConfigurationError, "管理自定义方法"):
            self.repository.load(source)


class ProjectExchangeTest(ExchangeTestCase):
    def test_merges_projects_at_fixed_path_preserves_sources_and_active_project(self):
        service = ConfigService(self.repository)
        destination = self.root / "projects.yaml"
        first = self.source("first.yaml", [self.project("甲")])
        second = self.source("second.yaml", [self.project("乙"), self.project("丙")])
        originals = [path.read_bytes() for path in (first, second)]
        result = service.apply_import(service.prepare_import(first, destination))
        self.assertEqual((1, 0, 0), (result.added, result.replaced, result.skipped))
        result = service.apply_import(service.prepare_import(second, destination))
        self.assertEqual((2, 0, 0), (result.added, result.replaced, result.skipped))
        self.assertEqual(("甲", "乙", "丙"), service.project_names)
        self.assertEqual("甲", service.config.project.name)
        self.assertEqual(destination, service.current_path)
        self.assertEqual(originals, [path.read_bytes() for path in (first, second)])
        with patch.object(self.repository, "save_all", side_effect=AssertionError("重复导入不应写文件")):
            result = service.apply_import(service.prepare_import(second, destination))
        self.assertEqual(2, result.skipped)
        reloaded = ConfigService(self.repository)
        reloaded.load(destination)
        self.assertEqual(service.project_names, reloaded.project_names)

    def test_conflicts_keep_replace_and_failure_are_atomic(self):
        service = ConfigService(self.repository)
        first = self.project("甲")
        destination = self.source("projects.yaml", [first])
        service.load(destination)
        changed = deepcopy(first)
        changed.project = replace(changed.project, description="新版")
        source = self.source("incoming.yaml", [changed, self.project("乙")])
        plan = service.prepare_import(source, destination)
        original = destination.read_bytes()
        self.assertEqual(("甲",), plan.conflicts)
        with self.assertRaisesRegex(ConfigurationError, "同名"):
            service.apply_import(plan)
        self.assertEqual(original, destination.read_bytes())
        with patch("autotesting.infrastructure.yaml_config_repository.os.replace", side_effect=OSError("写入失败")):
            with self.assertRaises(ConfigurationError):
                service.apply_import(plan, conflict_policy="replace")
        self.assertEqual(original, destination.read_bytes())
        self.assertEqual(("甲",), service.project_names)
        result = service.apply_import(plan, conflict_policy="keep")
        self.assertEqual((1, 0, 1), (result.added, result.replaced, result.skipped))
        self.assertEqual(first.to_mapping(), service.config.to_mapping())
        result = service.apply_import(service.prepare_import(source, destination), conflict_policy="replace")
        self.assertEqual((0, 1, 1), (result.added, result.replaced, result.skipped))
        self.assertEqual("新版", service.config.project.description)

    def test_export_current_and_all_preserves_snapshots_and_current_storage(self):
        service = ConfigService(self.repository)
        destination = self.source("projects.yaml", [self.project("甲"), self.project("乙")])
        service.load(destination)
        service.select_project("乙")
        original = destination.read_bytes()
        current = self.root / "current.yaml"
        all_projects = self.root / "all.yaml"
        self.assertEqual(1, service.export(current))
        self.assertEqual(2, service.export(all_projects, all_projects=True))
        self.assertEqual(destination, service.current_path)
        self.assertEqual("乙", service.config.project.name)
        self.assertEqual(original, destination.read_bytes())
        exported = self.repository.load_all(current)
        self.assertEqual([service.config.to_mapping()], [c.to_mapping() for c in exported])
        self.library.path.unlink()
        self.assertEqual(7, WorkflowTestStep().execute(exported[0].test_items[0], TestExecutionContext(None)).value)
        with self.assertRaisesRegex(ConfigurationError, "不能覆盖"):
            service.export(destination)
        self.assertEqual(original, destination.read_bytes())

    def test_imported_project_edits_and_new_projects_only_update_managed_library(self):
        service = ConfigService(self.repository)
        source = self.source("external.yaml", [self.project("甲")])
        original = source.read_bytes()
        destination = self.root / "projects.yaml"
        service.apply_import(service.prepare_import(source, destination))
        edited = deepcopy(service.config)
        edited.project = replace(edited.project, description="修改本机配置")
        service.replace_current_config(edited)
        added = deepcopy(edited)
        added.project = replace(added.project, name="乙")
        service.append_config(added)
        service.save()
        self.assertEqual(original, source.read_bytes())
        local = self.repository.load_all(destination)
        self.assertEqual(["甲", "乙"], [c.project.name for c in local])
        self.assertEqual("修改本机配置", local[0].project.description)


class ExchangeWindowTest(ExchangeTestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def window(self, settings=None):
        window = MainWindow(ConfigService(self.repository), settings_repository=settings)

        def close():
            window.close()
            wait_until(lambda: window._shutdown_complete)

        self.addCleanup(close)
        return window

    def test_method_buttons_import_export_and_cancel(self):
        first = self.method()
        second = self.method("8", first["id"])
        exported = self.root / "export.yaml"
        self.library.export_file(exported)
        target = TestMethodLibrary(self.root / "target.yaml")
        dialog = MethodLibraryDialog(target)
        self.addCleanup(dialog.close)
        self.assertFalse(dialog.export_button.isEnabled())
        with patch.object(QFileDialog, "getOpenFileName", return_value=(str(exported), "")):
            dialog.import_button.click()
        self.assertEqual(1, dialog.method_list.count())
        self.assertIn("新增 2", dialog.feedback_label.text())
        self.assertTrue(dialog.export_button.isEnabled())
        with patch.object(QFileDialog, "getSaveFileName", return_value=(str(self.root / "out"), "")):
            dialog.export_button.click()
        self.assertEqual([first, second], yaml.safe_load((self.root / "out.yaml").read_text(encoding="utf-8"))["methods"])
        original = target.path.read_bytes()
        with patch.object(QFileDialog, "getOpenFileName", return_value=("", "")):
            dialog.import_button.click()
        self.assertEqual(original, target.path.read_bytes())

    def test_opening_editor_keeps_identical_historical_records(self):
        first = self.method()
        self.library._save_users([first, {**first, "version": 2}])
        original = self.library.path.read_bytes()
        dialog = ConfigEditorDialog(self.project("甲", first), ["testWorkflowSteps"], "project.yaml",
                                    lambda _: None, method_library=self.library)
        self.addCleanup(dialog.close)
        self.assertEqual(original, self.library.path.read_bytes())
        self.assertFalse(self.library.path.with_name(self.library.path.name + ".before-dedup.bak").exists())

    def test_project_merge_keeps_active_results_and_conflict_can_cancel_or_replace(self):
        window = self.window()
        first = self.project("甲")
        source = self.source("source.yaml", [first])
        window.import_project_file(source)
        row = window._ensure_pn_row("123")
        window.ui.tableWidget.setItem(row, 0, QTableWidgetItem("7"))
        second = self.source("second.yaml", [self.project("乙")])
        window.import_project_file(second)
        self.assertEqual(("甲", "乙"), window.config_service.project_names)
        self.assertEqual("7", window.ui.tableWidget.item(row, 0).text())
        changed = deepcopy(first)
        changed.project = replace(changed.project, description="替换")
        conflict = self.source("conflict.yaml", [changed, self.project("丙")])
        original = window.project_config_path.read_bytes()
        with patch.object(window, "_resolve_project_conflicts", return_value=None):
            self.assertIsNone(window.import_project_file(conflict, resolve_conflicts=True))
        self.assertEqual(original, window.project_config_path.read_bytes())
        with patch.object(window, "_resolve_project_conflicts", return_value="replace"):
            window.import_project_file(conflict, resolve_conflicts=True)
        self.assertEqual(("甲", "乙", "丙"), window.config_service.project_names)
        self.assertEqual("替换", window.config_service.config.project.description)
        self.assertEqual([first.to_mapping()], [c.to_mapping() for c in self.repository.load_all(source)])

    def test_invalid_batch_or_result_read_failure_cannot_change_project_library(self):
        window = self.window()
        source = self.source("source.yaml", [self.project("甲")])
        window.import_project_file(source)
        original = window.project_config_path.read_bytes()
        invalid = self.source("invalid.yaml", [self.project("乙")])
        with invalid.open("a", encoding="utf-8") as handle:
            handle.write("\n---\nproject:\n  name: invalid\ntestProgress:\n- bad:\n    steps: missing\n")
        with self.assertRaises(ConfigurationError):
            window.import_project_file(invalid)
        changed = self.project("甲")
        changed.project = replace(changed.project, description="changed")
        incoming = self.source("changed.yaml", [changed])
        with patch.object(window, "_resolve_project_conflicts", return_value="replace"), \
                patch.object(window, "test_data_repository") as data:
            data.load_rows.side_effect = OSError("结果读取失败")
            with self.assertRaises(OSError):
                window.import_project_file(incoming, resolve_conflicts=True)
        self.assertEqual(original, window.project_config_path.read_bytes())
        self.assertEqual(("甲",), window.config_service.project_names)

    def test_main_menu_and_startup_use_managed_library_without_source_file(self):
        settings = AppSettingsRepository(self.root / "settings.json")
        window = self.window(settings)
        menu_actions = {action.objectName() for action in window.ui.menu.actions()}
        self.assertTrue(menu_actions.isdisjoint({"actiondaoru", "actionExportConfig", "actionExportAllConfigs"}))
        self.assertTrue(window.ui.actionManageMethods.isEnabled())
        managers = []
        with patch.object(MethodLibraryDialog, "exec", lambda dialog: managers.append(dialog) or 0):
            window.ui.actionManageMethods.trigger()
        self.assertEqual(1, len(managers))
        source = self.source("source.yaml", [self.project("甲"), self.project("乙"), self.project("丙")])
        completed = []

        def exercise_project_manager(dialog):
            self.assertTrue(dialog.import_button.isEnabled())
            self.assertFalse(dialog.export_button.isEnabled())
            self.assertFalse(dialog.export_all_button.isEnabled())
            with patch.object(QFileDialog, "getOpenFileName", return_value=(str(source), "")):
                dialog.import_button.click()
            self.assertEqual(3, dialog.project_list.count())
            self.assertIn(str(window.project_config_path), dialog.path_label.text())
            self.assertIn("新增 3", dialog.feedback_label.text())
            window._select_imported_config(1)
            dialog.project_list.item(2).setSelected(True)
            with patch.object(QFileDialog, "getSaveFileName", return_value=(str(self.root / "selected"), "")):
                dialog.export_button.click()
            selected = self.repository.load_all(self.root / "selected.yaml")
            self.assertEqual(["甲", "丙"], [config.project.name for config in selected])
            self.assertEqual("乙", window.config_service.config.project.name)
            dialog.project_list.clearSelection()
            self.assertFalse(dialog.export_button.isEnabled())
            self.assertFalse(dialog.delete_button.isEnabled())
            with patch.object(QFileDialog, "getSaveFileName", return_value=(str(self.root / "all.yaml"), "")):
                dialog.export_all_button.click()
            self.assertEqual(3, len(self.repository.load_all(self.root / "all.yaml")))
            completed.append(dialog)
            return 0

        with patch.object(ProjectLibraryDialog, "exec", exercise_project_manager):
            window.ui.actionManageProjects.trigger()
        self.assertEqual(1, len(completed))
        source.unlink()
        restored = self.window(settings)
        self.assertEqual(("甲", "乙", "丙"), restored.config_service.project_names)
        self.assertEqual("乙", restored.config_service.config.project.name)
        self.assertEqual(restored.project_config_path, restored.config_service.current_path)
        window._execution_active = True
        window._set_execution_controls_enabled(False)
        self.assertFalse(window.ui.actionManageMethods.isEnabled())
        self.assertFalse(window.ui.actionManageProjects.isEnabled())
        window._execution_active = False
        window._set_execution_controls_enabled(True)

    def test_legacy_project_migrates_once_without_changing_source(self):
        source = self.source("legacy.yaml", [self.project("甲"), self.project("乙")])
        original = source.read_bytes()
        settings = AppSettingsRepository(self.root / "settings.json")
        settings.save({"config_path": str(source), "project_name": "乙"})
        window = self.window(settings)
        self.assertTrue(window.project_config_path.is_file())
        self.assertEqual("乙", window.config_service.config.project.name)
        self.assertEqual(original, source.read_bytes())
        window._save_settings()
        self.assertEqual(str(window.project_config_path.resolve()), settings.load()["config_path"])


if __name__ == "__main__":
    unittest.main()
