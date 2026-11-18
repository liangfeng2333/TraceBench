"""方法发布去重、历史清理、删除及项目快照兼容性。"""

import os
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

import yaml

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication, QDialog, QMessageBox

from autotesting.application.method_templates import builtin_methods, workflow_digest, validate_method_reference
from autotesting.application.rf_test_steps import TestExecutionContext
from autotesting.application.workflow_test_step import WorkflowTestStep
from autotesting.domain.models import ConfigurationError, ProjectConfig, ProjectInfo
from autotesting.infrastructure.yaml_method_repository import TestMethodLibrary
from autotesting.presentation.windows.config_editor_window import ConfigEditorDialog
from autotesting.presentation.windows.method_library_window import MethodLibraryDialog
from autotesting.presentation.windows.workflow_editor_window import WorkflowEditorDialog
from tests.test_workflow_test_step import action, flow, item


class MethodLibraryTestCase(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.library = TestMethodLibrary(Path(self.directory.name) / "methods.yaml")

    def users(self):
        return [entry for entry in self.library.entries() if not entry.get("builtin")]


class MethodLibraryManagementTest(MethodLibraryTestCase):
    def test_unchanged_publish_with_or_without_reference_reuses_record_without_writing(self):
        workflow = flow([action("output", expression="7")])
        first = self.library.publish(workflow)
        original = self.library.path.read_bytes()
        with patch.object(self.library, "_save_users", side_effect=AssertionError("重复写入")):
            self.assertEqual(first, self.library.publish(workflow, first["id"]))
            self.assertEqual(first, self.library.publish(workflow))
            self.assertEqual(first, self.library.publish(workflow, "builtin.testGainSteps"))
        self.assertEqual(original, self.library.path.read_bytes())
        self.assertEqual(1, len(self.users()))

    def test_modified_unlinked_workflow_uses_existing_name_and_keeps_old_version(self):
        workflow = flow([action("output", expression="7")])
        first = self.library.publish(workflow)
        workflow["steps"][0]["expression"] = "8"
        second = self.library.publish(workflow)
        self.assertEqual(first["id"], second["id"])
        self.assertEqual(2, second["version"])
        self.assertEqual("7", self.users()[0]["workflow"]["steps"][0]["expression"])
        self.assertEqual(first, self.library.publish(first["workflow"]))

    def test_delete_all_versions_preserves_other_methods_and_runnable_project_snapshot(self):
        first = self.library.publish(flow([action("output", expression="7")]))
        modified = deepcopy(first["workflow"])
        modified["steps"][0]["expression"] = "8"
        self.library.publish(modified, first["id"])
        other_flow = deepcopy(modified)
        other_flow["name"] = "另一方法"
        other = self.library.publish(other_flow)
        selected = item(first["workflow"], WorkflowMethod=self.library.reference(first))
        self.library.delete(first["id"])
        self.assertEqual([other], self.users())
        validate_method_reference(selected.parameters)
        self.assertEqual(7, WorkflowTestStep().execute(selected, TestExecutionContext(None)).value)

    def test_builtin_and_missing_method_cannot_be_deleted(self):
        self.library.publish(flow([action("output")]))
        original = self.library.path.read_bytes()
        for method_id in ("builtin.testGainSteps", "unknown"):
            with self.subTest(method_id=method_id), self.assertRaises(ConfigurationError):
                self.library.delete(method_id)
            self.assertEqual(original, self.library.path.read_bytes())

    def test_deduplicate_backs_up_original_and_preserves_distinct_contents_and_snapshots(self):
        first = self.library.publish(flow([action("output", expression="7")]))
        duplicate = {**deepcopy(first), "id": "legacy", "version": 3}
        changed = deepcopy(duplicate)
        changed["version"] = 4
        changed["workflow"]["steps"][0]["expression"] = "8"
        changed["sha256"] = workflow_digest(changed["workflow"])
        self.library.path.write_text(yaml.safe_dump({"methods": [first, duplicate, changed]}), encoding="utf-8")
        original = self.library.path.read_bytes()
        self.assertEqual(1, self.library.deduplicate())
        backup = self.library.path.with_name(self.library.path.name + ".before-dedup.bak")
        self.assertEqual(original, backup.read_bytes())
        self.assertEqual([duplicate, changed], self.users())
        self.assertEqual(0, self.library.deduplicate())
        self.assertEqual(original, backup.read_bytes())
        selected = item(first["workflow"], WorkflowMethod=self.library.reference(first))
        validate_method_reference(selected.parameters)
        self.assertEqual(7, WorkflowTestStep().execute(selected, TestExecutionContext(None)).value)

    def test_failed_delete_or_backup_keeps_original_library(self):
        first = self.library.publish(flow([action("output")]))
        original = self.library.path.read_bytes()
        with patch.object(self.library, "_save_users", side_effect=ConfigurationError("写入失败")):
            with self.assertRaises(ConfigurationError):
                self.library.delete(first["id"])
        self.assertEqual(original, self.library.path.read_bytes())
        self.library._save_users([first, {**first, "version": 2}])
        original = self.library.path.read_bytes()
        with patch("autotesting.infrastructure.yaml_method_repository.copy2", side_effect=OSError("备份失败")):
            with self.assertRaisesRegex(ConfigurationError, "备份"):
                self.library.deduplicate()
        self.assertEqual(original, self.library.path.read_bytes())


class MethodLibraryWidgetTest(MethodLibraryTestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def editor(self, entry):
        config = ProjectConfig(ProjectInfo("方法管理测试"), [item(entry["workflow"], WorkflowMethod=self.library.reference(entry))])
        editor = ConfigEditorDialog(config, ["testWorkflowSteps"], "test.yaml", lambda _: None, method_library=self.library)
        self.addCleanup(editor.close)
        return editor

    def test_manager_deletion_can_be_cancelled_then_confirmed_and_only_lists_custom_methods(self):
        first = self.library.publish(flow([action("output")]))
        manager = MethodLibraryDialog(self.library)
        self.addCleanup(manager.close)
        self.assertEqual(1, manager.method_list.count())
        original = self.library.path.read_bytes()
        with patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.No):
            manager.delete_button.click()
        self.assertEqual(original, self.library.path.read_bytes())
        with patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.Yes):
            manager.delete_button.click()
        self.assertEqual([], self.users())
        self.assertEqual(0, manager.method_list.count())
        self.assertFalse(manager.delete_button.isEnabled())
        self.assertEqual(len(builtin_methods()), len(self.library.entries()))

    def test_delete_refreshes_dropdown_preserves_draft_and_reopens_deleted_project_snapshot(self):
        first = self.library.publish(flow([action("output", expression="7")]))
        other_flow = flow([action("output", expression="8")])
        other_flow["name"] = "其他方法"
        other = self.library.publish(other_flow)
        editor = self.editor(first)
        editor.ui.itemNameEdit.setText("尚未保存的名称")
        editor.ui.projectNameEdit.setText("尚未保存的项目")

        def delete_in_manager(manager):
            self.library.delete(first["id"])
            self.library.delete(other["id"])
            return QDialog.DialogCode.Rejected

        with patch.object(MethodLibraryDialog, "exec", delete_in_manager):
            editor.manage_methods_button.click()
        saved = editor.build_config()
        self.assertEqual("尚未保存的项目", saved.project.name)
        self.assertEqual("尚未保存的名称", saved.test_items[0].name)
        self.assertEqual(first["workflow"], saved.test_items[0].parameters["Workflow"])
        self.assertEqual(self.library.reference(first), saved.test_items[0].parameters["WorkflowMethod"])
        self.assertIn("项目快照", editor.ui.stepCombo.currentText())
        self.assertEqual(-1, editor.ui.stepCombo.findData(editor._method_key(other)))
        reopened = self.editor(first)
        self.assertIn("项目快照", reopened.ui.stepCombo.currentText())
        self.assertEqual(7, WorkflowTestStep().execute(saved.test_items[0], TestExecutionContext(None)).value)

    def test_edit_without_publishing_keeps_lineage_for_later_publish(self):
        first = self.library.publish(flow([action("output", expression="7")]))
        editor = self.editor(first)
        changed = deepcopy(first["workflow"])
        changed["steps"][0]["expression"] = "8"

        def save_draft(dialog):
            self.assertEqual(first["id"], dialog.method_id)
            dialog.result_workflow = changed
            return QDialog.DialogCode.Accepted

        with patch.object(WorkflowEditorDialog, "exec", save_draft):
            editor.edit_workflow()
        self.assertNotIn("WorkflowMethod", editor.build_config().test_items[0].parameters)

        def publish_draft(dialog):
            self.assertEqual(first["id"], dialog.method_id)
            dialog.publish_method()
            dialog.save_workflow()
            return QDialog.DialogCode.Accepted

        with patch.object(WorkflowEditorDialog, "exec", publish_draft):
            editor.edit_workflow()
        reference = editor.build_config().test_items[0].parameters["WorkflowMethod"]
        self.assertEqual(first["id"], reference["id"])
        self.assertEqual(2, reference["version"])
        self.assertEqual(2, len(self.users()))

    def test_dropdown_shows_latest_version_and_keeps_pinned_older_snapshot(self):
        first = self.library.publish(flow([action("output", expression="7")]))
        changed = deepcopy(first["workflow"])
        changed["steps"][0]["expression"] = "8"
        second = self.library.publish(changed, first["id"])
        editor = self.editor(first)
        self.assertIn("项目快照", editor.ui.stepCombo.currentText())
        latest_index = editor.ui.stepCombo.findData(editor._method_key(second))
        self.assertIn("方法库", editor.ui.stepCombo.itemText(latest_index))
        editor.ui.stepCombo.setCurrentIndex(latest_index)
        self.assertEqual(changed, editor.build_config().test_items[0].parameters["Workflow"])
        editor._reload_methods()
        editor._reload_methods()
        keys = [editor.ui.stepCombo.itemData(index) for index in range(editor.ui.stepCombo.count())]
        self.assertEqual(len(keys), len(set(keys)))
