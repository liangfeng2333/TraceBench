"""项目列表及流程树的批量剪贴、引用和键盘作用域。"""

from copy import deepcopy
import os
import unittest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from PySide6.QtCore import QItemSelectionModel, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from autotesting.application.method_templates import workflow_digest
from autotesting.application.workflow_editing import clone_steps
from autotesting.application.workflow_test_step import validate_workflow
from autotesting.domain.models import ProjectConfig, ProjectInfo, TestItem
from autotesting.presentation.windows.config_editor_window import ConfigEditorDialog
from autotesting.presentation.windows.workflow_editor_window import WorkflowEditorDialog
from tests.test_workflow_test_step import action, flow


class ListEditingTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def workflow_editor(self, workflow):
        editor = WorkflowEditorDialog(workflow)
        self.addCleanup(editor.close)
        return editor

    def config_editor(self):
        workflow = flow([action('dependency_value', reference='A', target='reading'),
            action('result', expression='reading')], inputs=[
            {'name': 'dependencies', 'label': '依赖', 'type': 'references', 'default': ['A']}])
        config = ProjectConfig(ProjectInfo('编辑测试'), [
            TestItem('A', {'name': 'Alpha', 'steps': 'testWorkflowSteps', 'Workflow': flow([action('result')])}),
            TestItem('B', {'name': 'Beta', 'steps': 'testWorkflowSteps', 'Workflow': workflow,
                'WorkflowInputs': {'dependencies': ['A', 'C']}, 'CalcItem': ['A'],
                'WorkflowMethod': {'id': 'custom', 'name': 'Beta', 'version': 1, 'sha256': workflow_digest(workflow)}}),
            TestItem('C', {'name': 'Gamma', 'steps': 'testWorkflowSteps', 'Workflow': flow([action('result')])}),
        ])
        editor = ConfigEditorDialog(config, ['testWorkflowSteps'], '', lambda _: None)
        self.addCleanup(editor.close)
        return editor, config

    def select_rows(self, editor, rows):
        view = editor.ui.itemList
        view.setCurrentRow(rows[-1], QItemSelectionModel.SelectionFlag.ClearAndSelect)
        view.clearSelection()
        for row in rows:
            view.item(row).setSelected(True)

    def select_steps(self, editor, paths):
        editor.tree.setCurrentItem(editor._items[paths[-1]])
        editor.tree.clearSelection()
        for path in paths:
            editor._items[path].setSelected(True)

    def test_project_copy_is_ordered_and_relinks_only_copied_dependencies(self):
        editor, original = self.config_editor()
        before = original.to_mapping()
        self.select_rows(editor, [1, 0])
        editor.copy_item()
        self.assertEqual(3, editor.ui.itemList.count())
        editor.ui.itemList.setCurrentRow(2)
        editor.paste_item()
        saved = editor.build_config()
        self.assertEqual(['A', 'B', 'C', 'A_copy', 'B_copy'], [item.item_id for item in saved.test_items])
        copied = saved.test_items[-1].parameters
        self.assertEqual(['A_copy'], copied['CalcItem'])
        self.assertEqual('A_copy', copied['Workflow']['steps'][0]['reference'])
        self.assertEqual(['A_copy'], copied['Workflow']['inputs'][0]['default'])
        self.assertCountEqual(['A_copy', 'C'], copied['WorkflowInputs']['dependencies'])
        self.assertNotIn('WorkflowMethod', copied)
        self.assertEqual('A', saved.test_items[1].parameters['Workflow']['steps'][0]['reference'])
        self.assertEqual(before, original.to_mapping())
        editor.paste_item()
        self.assertEqual(['A_copy2', 'B_copy2'], [item.item_id for item in editor.build_config().test_items[-2:]])

    def test_project_cut_keeps_ids_and_delete_handles_noncontiguous_selection(self):
        editor, _ = self.config_editor()
        self.select_rows(editor, [1])
        editor.ui.itemNameEdit.setText('Beta edited')
        editor.cut_item()
        self.assertEqual(['A', 'C'], [item.item_id for item in editor.build_config().test_items])
        editor.ui.itemList.setCurrentRow(1)
        editor.paste_item()
        saved = editor.build_config()
        self.assertEqual(['A', 'C', 'B'], [item.item_id for item in saved.test_items])
        self.assertEqual('Beta edited', saved.test_items[-1].name)
        self.assertIsNone(editor._item_clipboard)
        self.select_rows(editor, [0, 2])
        editor.delete_item()
        self.assertEqual(['C'], [item.item_id for item in editor.build_config().test_items])
        editor.delete_item()
        self.assertEqual(0, editor.ui.itemList.count())
        self.assertFalse(editor.paste_item_button.isEnabled())

    def test_workflow_copy_relinks_internal_results_and_preserves_external_inputs(self):
        original = flow([action('set', target='a', expression='external'),
            action('set', target='b', expression='a + external'), action('result', expression='b')],
            inputs=[{'name': 'external', 'type': 'number', 'default': 2}])
        editor = self.workflow_editor(original)
        self.select_steps(editor, ['2', '1'])
        editor.copy_action()
        editor.tree.setCurrentItem(editor._items['2'])
        editor.paste_action()
        saved = editor.build_workflow()
        first, second = saved['steps'][2:4]
        self.assertNotEqual('a', first['target'])
        self.assertNotEqual('b', second['target'])
        self.assertEqual('external', first['expression'])
        self.assertEqual(first['target'] + ' + external', second['expression'])
        editor.paste_action()
        repeated = editor.build_workflow()
        targets = [node['target'] for node in repeated['steps'][:-1]]
        self.assertEqual(len(targets), len(set(targets)))
        self.assertEqual(2, len(editor.tree.selectedItems()))
        self.assertEqual('a + external', original['steps'][1]['expression'])

    def test_workflow_parent_child_selection_is_processed_once_and_branch_paste_works(self):
        editor = self.workflow_editor(flow([
            action('group', body=[action('wait', seconds='0.1'), action('wait', seconds='0.2')]),
            action('group', body=[]), action('result')]))
        self.select_steps(editor, ['1', '1.body.1'])
        editor.copy_action()
        self.assertEqual(1, len(editor._step_clipboard['nodes']))
        branch = editor._items['2'].child(0)
        editor.tree.setCurrentItem(branch)
        editor.paste_action()
        saved = editor.build_workflow()
        self.assertEqual(1, len(saved['steps'][1]['body']))
        self.assertEqual(2, len(saved['steps'][1]['body'][0]['body']))
        self.select_steps(editor, ['1', '1.body.1'])
        editor.delete_action()
        self.assertEqual(2, len(editor.build_workflow()['steps']))

    def test_workflow_cut_preserves_result_names_and_can_restore_entire_main_list(self):
        editor = self.workflow_editor(flow([action('set', target='a', expression='1'),
            action('wait'), action('result', expression='a')]))
        self.select_steps(editor, ['1'])
        editor.cut_action()
        editor.tree.setCurrentItem(editor._items['1'])
        editor.paste_action()
        saved = editor.build_workflow()
        self.assertEqual('a', saved['steps'][1]['target'])
        self.assertEqual('a', saved['steps'][2]['expression'])
        self.select_steps(editor, ['1', '2', '3'])
        editor.cut_action()
        self.assertEqual([], editor._workflow['steps'])
        self.assertIsNone(editor.tree.currentItem())
        editor.paste_action()
        self.assertEqual(saved, editor.build_workflow())
        self.assertIsNone(editor._step_clipboard)

    def test_paste_constraints_are_atomic_and_keep_clipboard_available(self):
        editor = self.workflow_editor(flow([action('wait'), action('result')]))
        self.select_steps(editor, ['1', '2'])
        editor.copy_action()
        before = deepcopy(editor._workflow)
        editor.paste_action()
        self.assertEqual(before, editor._workflow)
        self.assertIn('最终结果', editor.status_label.text())
        self.select_steps(editor, ['1'])
        editor.copy_action()
        cleanup = editor.tree.topLevelItem(editor.tree.topLevelItemCount() - 1)
        editor.tree.setCurrentItem(cleanup)
        editor.paste_action()
        self.assertEqual(before, editor._workflow)
        self.assertIn('结束清理', editor.status_label.text())
        self.assertIsNotNone(editor._step_clipboard)

    def test_table_aliases_bindings_templates_initial_values_and_column_ids_are_cloned(self):
        workflow = flow([action('for_table', source='points', variable='point', body=[
            action('set', target='lastValue', expression='point_power'),
            action('sample', target='margin', expression='lastValue',
                label='{point_power:g} / lastValue', metadata={'power': '${point_power}'},
                parameters={'mode': 'minimum', 'minimum': '${lastValue}', 'maximum': 0})]),
            action('record', key='recorded', expression='lastValue'), action('result')],
            {'lastValue': 0}, inputs=[{'name': 'points', 'type': 'table',
                'columns': [{'name': 'power', 'type': 'number', 'default': 1}], 'default': [{}]}])
        copied, initial = clone_steps(workflow['steps'][:2], workflow, workflow['variables'])
        loop = copied[0]
        calc, sample = loop['body']
        record = copied[1]
        self.assertEqual(loop['variable'] + '_power', calc['expression'])
        self.assertEqual(calc['target'], sample['expression'])
        self.assertEqual('${' + calc['target'] + '}', sample['parameters']['minimum'])
        self.assertEqual('${' + loop['variable'] + '_power}', sample['metadata']['power'])
        self.assertEqual('{' + loop['variable'] + '_power:g} / lastValue', sample['label'])
        self.assertNotEqual('recorded', record['key'])
        self.assertNotEqual(workflow['steps'][0]['body'][1]['column_key'], sample['column_key'])
        self.assertEqual({calc['target']: 0}, initial)
        workflow['steps'][2:2] = copied
        workflow['variables'].update(initial)
        validate_workflow(workflow)

    def test_shortcuts_are_scoped_to_lists_and_use_separate_clipboards(self):
        editor, _ = self.config_editor()
        editor.show()
        editor.ui.itemList.setFocus()
        self.app.processEvents()
        QTest.keyClick(editor.ui.itemList, Qt.Key.Key_C, Qt.KeyboardModifier.ControlModifier)
        QTest.keyClick(editor.ui.itemList, Qt.Key.Key_V, Qt.KeyboardModifier.ControlModifier)
        self.assertEqual(4, editor.ui.itemList.count())
        edit = editor.ui.itemNameEdit
        edit.setFocus()
        edit.selectAll()
        QTest.keyClick(edit, Qt.Key.Key_Delete)
        self.assertEqual('', edit.text())
        self.assertEqual(4, editor.ui.itemList.count())
        edit.setText('Restored')
        editor.ui.itemList.setFocus()
        QTest.keyClick(editor.ui.itemList, Qt.Key.Key_A, Qt.KeyboardModifier.ControlModifier)
        self.assertEqual(4, len(editor.ui.itemList.selectedItems()))
        QTest.keyClick(editor.ui.itemList, Qt.Key.Key_X, Qt.KeyboardModifier.ControlModifier)
        self.assertEqual(0, editor.ui.itemList.count())
        QTest.keyClick(editor.ui.itemList, Qt.Key.Key_V, Qt.KeyboardModifier.ControlModifier)
        self.assertEqual(4, editor.ui.itemList.count())
        other, _ = self.config_editor()
        other.paste_item()
        self.assertEqual(3, other.ui.itemList.count())
        steps = self.workflow_editor(flow([action('wait'), action('result')]))
        steps.show()
        steps.tree.setFocus()
        self.app.processEvents()
        QTest.keyClick(steps.tree, Qt.Key.Key_C, Qt.KeyboardModifier.ControlModifier)
        QTest.keyClick(steps.tree, Qt.Key.Key_V, Qt.KeyboardModifier.ControlModifier)
        self.assertEqual(3, len(steps._workflow['steps']))
        QTest.keyClick(steps.tree, Qt.Key.Key_Delete)
        self.assertEqual(2, len(steps._workflow['steps']))

    def test_ctrl_shift_mouse_selection_and_batch_delete(self):
        editor, _ = self.config_editor()
        editor.show()
        self.app.processEvents()
        view = editor.ui.itemList
        for row, modifier in ((0, Qt.KeyboardModifier.NoModifier),
                (2, Qt.KeyboardModifier.ShiftModifier), (1, Qt.KeyboardModifier.ControlModifier)):
            QTest.mouseClick(view.viewport(), Qt.MouseButton.LeftButton, modifier,
                view.visualItemRect(view.item(row)).center())
        self.assertEqual([0, 2], [view.row(item) for item in editor._selected_items()])
        steps = self.workflow_editor(flow([action('wait'), action('wait'), action('wait'), action('result')]))
        steps.show()
        self.app.processEvents()
        for path, modifier in (('1', Qt.KeyboardModifier.NoModifier),
                ('3', Qt.KeyboardModifier.ShiftModifier), ('2', Qt.KeyboardModifier.ControlModifier)):
            QTest.mouseClick(steps.tree.viewport(), Qt.MouseButton.LeftButton, modifier,
                steps.tree.visualItemRect(steps._items[path]).center())
        self.assertEqual(['1', '3'], [item.path for item in steps._selected_steps()])
        QTest.keyClick(steps.tree, Qt.Key.Key_Delete)
        self.assertEqual(2, len(steps.build_workflow()['steps']))

    def test_cut_cannot_mix_cleanup_or_paste_break_outside_loop(self):
        editor = self.workflow_editor(flow([action('repeat', body=[action('break')]),
            action('wait'), action('result')], cleanup=[action('source_output', enabled=False)]))
        self.select_steps(editor, ['2', 'cleanup.1'])
        before = deepcopy(editor._workflow)
        editor.cut_action()
        self.assertEqual(before, editor._workflow)
        self.assertIsNone(editor._step_clipboard)
        self.select_steps(editor, ['1.body.1'])
        editor.cut_action()
        editor.tree.setCurrentItem(editor._items['2'])
        editor.paste_action()
        self.assertIsNotNone(editor._step_clipboard)
        self.assertEqual([], editor._workflow['steps'][0]['body'])
        editor.tree.setCurrentItem(editor._items['1'].child(0))
        editor.paste_action()
        self.assertEqual('break', editor.build_workflow()['steps'][0]['body'][0]['action'])

    def test_copy_table_loop_uses_edited_column_definitions(self):
        workflow = flow([action('for_table', source='points', variable='point', body=[
            action('set', target='reading', expression='point_power')]), action('result')],
            inputs=[{'name': 'points', 'type': 'table', 'default': [{}],
                'columns': [{'name': 'power', 'type': 'number', 'default': 1}]}])
        editor = self.workflow_editor(workflow)
        cell = editor.input_table.item(0, 0)
        options = cell.data(Qt.ItemDataRole.UserRole)
        options['columns'].append({'name': 'extra', 'type': 'number', 'default': 2})
        cell.setData(Qt.ItemDataRole.UserRole, options)
        editor.tree.setCurrentItem(editor._items['1.body.1'])
        editor._fields['expression'].setText('point_extra')
        self.select_steps(editor, ['1'])
        editor.copy_action()
        editor.paste_action()
        saved = editor.build_workflow()
        copied = saved['steps'][1]
        self.assertEqual(copied['variable'] + '_extra', copied['body'][0]['expression'])

    def test_project_undo_batch_delete_restores_selection_and_keeps_later_edits(self):
        editor, _ = self.config_editor()
        self.select_rows(editor, [0, 2])
        editor.ui.itemNameEdit.setText('Gamma before delete')
        editor.delete_item()
        editor.ui.itemNameEdit.setText('Beta after delete')
        editor.copy_item()
        later_clipboard = editor._item_clipboard
        editor.undo_item()
        saved = editor.build_config()
        self.assertEqual(['A', 'B', 'C'], [item.item_id for item in saved.test_items])
        self.assertEqual('Beta after delete', saved.test_items[1].name)
        self.assertEqual('Gamma before delete', saved.test_items[2].name)
        self.assertEqual(['A', 'C'], [item.data(Qt.ItemDataRole.UserRole) for item in editor._selected_items()])
        self.assertEqual('C', editor._selected_id())
        self.assertIs(later_clipboard, editor._item_clipboard)
        self.assertFalse(editor.list_actions.actions['undo'].isEnabled())

    def test_project_undo_cut_and_paste_restores_pending_cut_and_previous_clipboard(self):
        editor, _ = self.config_editor()
        editor.copy_item()
        previous_clipboard = editor._item_clipboard
        self.select_rows(editor, [1])
        editor.cut_item()
        pending_cut = editor._item_clipboard
        editor.ui.itemList.setCurrentRow(1)
        editor.paste_item()
        self.assertEqual(['A', 'C', 'B'], [item.item_id for item in editor.build_config().test_items])
        editor.undo_item()
        self.assertEqual(['A', 'C'], [item.item_id for item in editor.build_config().test_items])
        self.assertIs(pending_cut, editor._item_clipboard)
        editor.undo_item()
        self.assertEqual(['A', 'B', 'C'], [item.item_id for item in editor.build_config().test_items])
        self.assertIs(previous_clipboard, editor._item_clipboard)
        editor.paste_item()
        self.assertEqual('A_copy', editor.build_config().test_items[2].item_id)

    def test_project_undo_add_move_and_copy_paste(self):
        editor, _ = self.config_editor()
        editor.move_item(-1)
        editor.copy_item()
        self.assertFalse(editor.list_actions.actions['undo'].isEnabled())
        editor.paste_item()
        editor.undo_item()
        self.assertEqual(3, editor.ui.itemList.count())
        editor._ask_id = lambda _: 'D'
        editor.add_item()
        editor.undo_item()
        self.assertEqual(['A', 'B', 'C'], [item.item_id for item in editor.build_config().test_items])
        editor.move_item(1)
        self.assertEqual('B', editor.build_config().test_items[0].item_id)
        editor.undo_item()
        self.assertEqual('A', editor.build_config().test_items[0].item_id)

    def test_workflow_undo_restores_subtrees_expansion_and_later_result_edit(self):
        editor = self.workflow_editor(flow([
            action('group', body=[action('repeat', body=[action('set', target='a', expression='1')])]),
            action('group', body=[action('wait')]), action('result')]))
        for path in ('1', '1.body.1'):
            editor._items[path].setExpanded(True)
            editor._items[path].child(0).setExpanded(True)
        editor._items['2'].setExpanded(False)
        self.select_steps(editor, ['1', '1.body.1.body.1', '2'])
        editor.delete_action()
        editor._fields['expression'].setText('42')
        editor.undo_action()
        saved = editor.build_workflow()
        self.assertEqual('a', saved['steps'][0]['body'][0]['body'][0]['target'])
        self.assertEqual('42', saved['steps'][2]['expression'])
        self.assertEqual({'1', '1.body.1.body.1', '2'}, {item.path for item in editor.tree.selectedItems()})
        self.assertTrue(editor._items['1'].isExpanded())
        self.assertTrue(editor._items['1.body.1'].child(0).isExpanded())
        self.assertFalse(editor._items['2'].isExpanded())
        self.assertEqual('2', editor.tree.currentItem().path)

    def test_workflow_undo_cut_paste_and_move_preserves_original_identifiers(self):
        original = flow([action('set', target='a', expression='1'), action('wait'), action('result', expression='a')])
        editor = self.workflow_editor(original)
        self.select_steps(editor, ['2'])
        editor.copy_action()
        previous_clipboard = editor._step_clipboard
        self.select_steps(editor, ['1'])
        editor.cut_action()
        pending_cut = editor._step_clipboard
        editor.tree.setCurrentItem(editor._items['1'])
        editor.paste_action()
        editor.undo_action()
        self.assertIs(pending_cut, editor._step_clipboard)
        self.assertEqual(['wait', 'result'], [node['action'] for node in editor._workflow['steps']])
        editor.undo_action()
        self.assertEqual(original, editor.build_workflow())
        self.assertIs(previous_clipboard, editor._step_clipboard)
        editor.move_action(1)
        editor.undo_action()
        self.assertEqual(original, editor.build_workflow())
        self.assertFalse(editor.list_actions.actions['undo'].isEnabled())

    def test_workflow_undo_removes_created_variables_and_keeps_other_variable_edits(self):
        editor = self.workflow_editor(flow([action('set', target='a', expression='1'), action('result', expression='a')],
            {'a': 0, 'external': 10}))
        editor.copy_action()
        editor.paste_action()
        copied_target = editor._workflow['steps'][1]['target']
        self.assertIn(copied_target, editor._initial_variables())
        editor.variable_table.item(1, 1).setText('99')
        editor.add_variable('manual', 7)
        editor.undo_action()
        self.assertEqual({'a': 0, 'external': 99, 'manual': 7}, editor.build_workflow()['variables'])
        editor.add_action('append')
        self.assertEqual(4, editor.variable_table.rowCount())
        editor.undo_action()
        self.assertEqual({'a': 0, 'external': 99, 'manual': 7}, editor.build_workflow()['variables'])
        self.assertEqual(2, len(editor.build_workflow()['steps']))

    def test_workflow_failed_operations_and_later_copy_do_not_consume_undo(self):
        editor = self.workflow_editor(flow([action('wait'), action('result')]))
        self.select_steps(editor, ['2'])
        editor.copy_action()
        editor.paste_action()
        self.assertFalse(editor.list_actions.actions['undo'].isEnabled())
        self.select_steps(editor, ['1'])
        editor.move_action(-1)
        editor.delete_action()
        editor.copy_action()
        clipboard = editor._step_clipboard
        editor.undo_action()
        self.assertEqual(2, len(editor.build_workflow()['steps']))
        self.assertIs(clipboard, editor._step_clipboard)

    def test_ctrl_z_undoes_list_edits_and_text_fields_keep_native_undo(self):
        editor, _ = self.config_editor()
        editor.show()
        editor.ui.itemList.setFocus()
        self.app.processEvents()
        QTest.keyClick(editor.ui.itemList, Qt.Key.Key_Delete)
        self.assertEqual(2, editor.ui.itemList.count())
        edit = editor.ui.itemNameEdit
        edit.setFocus()
        edit.setText('')
        QTest.keyClicks(edit, 'Edited')
        QTest.keyClick(edit, Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier)
        self.assertEqual('', edit.text())
        self.assertEqual(2, editor.ui.itemList.count())
        editor.ui.itemList.setFocus()
        QTest.keyClick(editor.ui.itemList, Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier)
        self.assertEqual(3, editor.ui.itemList.count())
        QTest.keyClick(editor.ui.itemList, Qt.Key.Key_A, Qt.KeyboardModifier.ControlModifier)
        QTest.keyClick(editor.ui.itemList, Qt.Key.Key_Delete)
        self.assertEqual(0, editor.ui.itemList.count())
        QTest.keyClick(editor.ui.itemList, Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier)
        self.assertEqual(3, editor.ui.itemList.count())
        steps = self.workflow_editor(flow([action('wait'), action('result')]))
        steps.show()
        steps.tree.setFocus()
        self.app.processEvents()
        steps.copy_action()
        steps.paste_action()
        edit = steps._fields['seconds'].fixed
        edit.setFocus()
        edit.setText('')
        QTest.keyClicks(edit, '0.8')
        QTest.keyClick(edit, Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier)
        self.assertEqual('', edit.text())
        self.assertEqual(3, len(steps._workflow['steps']))
        steps.tree.setFocus()
        QTest.keyClick(steps.tree, Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier)
        self.assertEqual(2, len(steps.build_workflow()['steps']))

    def test_ctrl_z_works_immediately_after_clicking_delete_button(self):
        editor, _ = self.config_editor()
        editor.show()
        self.app.processEvents()
        QTest.mouseClick(editor.ui.deleteItemButton, Qt.MouseButton.LeftButton)
        self.assertEqual(2, editor.ui.itemList.count())
        QTest.keyClick(editor.ui.deleteItemButton, Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier)
        self.assertEqual(3, editor.ui.itemList.count())
        steps = self.workflow_editor(flow([action('wait'), action('result')]))
        steps.show()
        self.app.processEvents()
        QTest.mouseClick(steps.delete_button, Qt.MouseButton.LeftButton)
        self.assertEqual(1, len(steps._workflow['steps']))
        QTest.keyClick(steps.delete_button, Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier)
        self.assertEqual(2, len(steps.build_workflow()['steps']))
        steps.tree.setFocus()
        QTest.keyClick(steps.tree, Qt.Key.Key_A, Qt.KeyboardModifier.ControlModifier)
        QTest.keyClick(steps.tree, Qt.Key.Key_Delete)
        self.assertEqual([], steps._workflow['steps'])
        QTest.keyClick(steps.tree, Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier)
        self.assertEqual(2, len(steps.build_workflow()['steps']))
