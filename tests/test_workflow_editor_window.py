"""通过真实 Qt 控件配置、编辑和校验自定义流程。"""

import os
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication, QDialog

from autotesting.application.rf_test_steps import TestExecutionContext
from autotesting.application.workflow_test_step import WorkflowTestStep
from autotesting.domain.models import ConfigurationError
from autotesting.presentation.windows.workflow_editor_window import WorkflowEditorDialog
from tests.test_workflow_test_step import action, flow, item


class WorkflowEditorTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def editor(self, workflow=None):
        dialog = WorkflowEditorDialog(workflow)
        self.addCleanup(dialog.close)
        return dialog

    def test_build_frequency_loop_statistics_and_output_through_forms(self):
        dialog = self.editor()
        dialog.name_edit.setText("范围统计")
        dialog.add_variable("values", [])
        dialog.add_action("for_range")
        dialog._fields["variable"].setText("freq")
        dialog._fields["start"].setText("1000")
        dialog._fields["stop"].setText("1200")
        dialog._fields["step"].setText("100")
        dialog.add_action("set", as_child=True)
        dialog._fields["target"].setText("gain")
        dialog._fields["expression"].setText("freq / 100")
        dialog.tree.setCurrentItem(dialog._items["1"])
        dialog.add_action("append", as_child=True)
        dialog._fields["target"].setCurrentIndex(dialog._fields["target"].findData("values"))
        dialog._fields["expression"].setText("gain")
        dialog.tree.setCurrentItem(dialog._items["1"])
        dialog.add_action("statistic")
        dialog._fields["target"].setText("average")
        dialog._fields["source"].setText("values")
        dialog.add_action("output")
        dialog._fields["expression"].setText("average")
        dialog._fields["unit"].setText("dB")
        dialog.save_workflow()
        self.assertEqual(QDialog.DialogCode.Accepted, dialog.result())
        self.assertEqual("范围统计", dialog.result_workflow["name"])
        result = WorkflowTestStep().execute(item(dialog.result_workflow), TestExecutionContext(None))
        self.assertEqual(11., result.value)
        self.assertEqual("dB", result.unit)

    def test_add_to_both_condition_branches_and_define_shared_variable(self):
        dialog = self.editor(flow([action("if", condition="True")]))
        dialog.add_action("set", as_child=True, branch_key="then")
        dialog._fields["target"].setText("answer")
        dialog._fields["expression"].setText("3")
        dialog.tree.setCurrentItem(dialog._items["1"])
        dialog.add_action("set", as_child=True, branch_key="else")
        dialog._fields["target"].setText("answer")
        dialog._fields["expression"].setText("7")
        dialog.add_action("output")
        dialog._fields["expression"].setText("answer")
        self.assertTrue(dialog.validate_flow())
        saved = dialog.build_workflow()
        self.assertEqual("3", saved["steps"][0]["then"][0]["expression"])
        self.assertEqual("7", saved["steps"][0]["else"][0]["expression"])

    def test_save_validates_one_snapshot_and_keeps_latest_edits(self):
        from autotesting.application.workflow_test_step import validate_workflow
        dialog = self.editor(flow([action('result', expression='1')]))
        self.assertTrue(dialog.validate_flow())
        dialog._fields['expression'].setText('42')
        with patch('autotesting.presentation.windows.workflow_editor_window.validate_workflow',
                wraps=validate_workflow) as validate:
            dialog.save_workflow()
        self.assertEqual(1, validate.call_count)
        self.assertEqual('42', dialog.result_workflow['steps'][0]['expression'])
        self.assertEqual(QDialog.DialogCode.Accepted, dialog.result())

    def test_copy_move_and_delete_preserve_complete_subtrees_without_mutating_original(self):
        original = flow([action("repeat", body=[action("set", target="value", expression="3")]), action("output")])
        dialog = self.editor(original)
        dialog.copy_action()
        dialog.paste_action()
        dialog.tree.setCurrentItem(dialog._items["2.body.1"])
        dialog._fields["expression"].setText("7")
        dialog.tree.setCurrentItem(dialog._items["2"])
        dialog.move_action(-1)
        saved = dialog.build_workflow()
        self.assertEqual("7", saved["steps"][0]["body"][0]["expression"])
        self.assertEqual("3", saved["steps"][1]["body"][0]["expression"])
        dialog.delete_action()
        self.assertEqual(2, len(dialog.build_workflow()["steps"]))
        dialog.reject()
        self.assertIsNone(dialog.result_workflow)
        self.assertEqual("3", original["steps"][0]["body"][0]["expression"])

    def test_validation_focuses_invalid_nested_step(self):
        dialog = self.editor(flow([action("repeat", body=[action("set", expression="missing")]), action("output")]))
        self.assertFalse(dialog.validate_flow())
        self.assertIn("missing", dialog.status_label.text())
        self.assertEqual("1.body.1", dialog.tree.currentItem().path)
        dialog._fields["expression"].setText("1")
        self.assertTrue(dialog.validate_flow())

    def test_delete_preserves_nested_branches_and_selects_nearby_step(self):
        dialog = self.editor(flow([
            action('group', body=[action('repeat', body=[action('if', condition='True',
                then=[action('wait'), action('wait')], **{'else': [action('wait')]})])]),
            action('group', body=[action('wait')]), action('result')]))
        for path in ('1', '1.body.1', '1.body.1.body.1'):
            dialog._items[path].setExpanded(True)
            dialog._items[path].child(0).setExpanded(True)
        dialog._items['1.body.1.body.1'].child(1).setExpanded(False)
        dialog._items['2'].setExpanded(False)
        cleanup = dialog.tree.topLevelItem(dialog.tree.topLevelItemCount() - 1)
        cleanup.setExpanded(True)
        dialog.tree.setCurrentItem(dialog._items['1.body.1.body.1.then.1'])
        dialog.delete_action()
        self.assertEqual('1.body.1.body.1.then.1', dialog.tree.currentItem().path)
        for path in ('1', '1.body.1', '1.body.1.body.1'):
            self.assertTrue(dialog._items[path].isExpanded())
            self.assertTrue(dialog._items[path].child(0).isExpanded())
        self.assertFalse(dialog._items['1.body.1.body.1'].child(1).isExpanded())
        self.assertFalse(dialog._items['2'].isExpanded())
        self.assertTrue(dialog.tree.topLevelItem(dialog.tree.topLevelItemCount() - 1).isExpanded())
        # 删除分支的最后一个步骤后仍停留在该分支，便于继续添加步骤。
        dialog.delete_action()
        self.assertEqual('1.body.1.body.1.then', dialog.tree.currentItem().path)
        self.assertTrue(dialog.tree.currentItem().isExpanded())

    def test_move_keeps_expansion_states_attached_to_nodes_after_paths_change(self):
        dialog = self.editor(flow([
            action('group', body=[action('repeat', body=[action('wait')])]),
            action('repeat', body=[action('wait')]), action('result')]))
        dialog._items['1'].setExpanded(True)
        dialog._items['1'].child(0).setExpanded(True)
        dialog._items['1.body.1'].setExpanded(False)
        dialog._items['2'].setExpanded(False)
        dialog.tree.setCurrentItem(dialog._items['1'])
        dialog.move_action(1)
        self.assertFalse(dialog._items['1'].isExpanded())
        self.assertTrue(dialog._items['2'].isExpanded())
        self.assertTrue(dialog._items['2'].child(0).isExpanded())
        self.assertFalse(dialog._items['2.body.1'].isExpanded())

    def test_missing_output_and_duplicate_initial_variables_cannot_save(self):
        dialog = self.editor()
        dialog.add_action("set")
        self.assertFalse(dialog.validate_flow())
        self.assertIn("输出最终结果", dialog.status_label.text())
        dialog.add_action("output")
        dialog.add_variable("value", 1)
        dialog.add_variable("value", 2)
        with self.assertRaisesRegex(ConfigurationError, "重复"):
            dialog.build_workflow()

    def test_serial_form_accepts_multiple_commands_and_existing_output_is_unique(self):
        dialog = self.editor()
        dialog.add_action("serial")
        dialog._fields["commands"].setPlainText("AA 03 01 EE\nAA 03 02 EE")
        dialog.add_action("output")
        dialog.add_action("output")
        saved = dialog.build_workflow()
        self.assertEqual(2, len(saved["steps"]))
        self.assertEqual("AA 03 01 EE\nAA 03 02 EE", saved["steps"][0]["commands"])


if __name__ == "__main__":
    unittest.main()
