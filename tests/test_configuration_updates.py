"""多通道电源、项目删除和多选参数同步的回归测试。"""

from copy import deepcopy
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from PySide6.QtCore import QItemSelectionModel, Qt
from PySide6.QtWidgets import QApplication, QMessageBox, QTableWidgetItem

from autotesting.application.config_service import ConfigService
from autotesting.application.workflow_inputs import resolve_inputs
from autotesting.domain.models import ConfigurationError, PowerControl, ProjectConfig, ProjectInfo, TestItem
from autotesting.infrastructure.app_settings_repository import AppSettingsRepository
from autotesting.infrastructure.yaml_config_repository import YamlConfigRepository
from autotesting.infrastructure.yaml_method_repository import TestMethodLibrary
from autotesting.presentation.windows.batch_parameters_window import BatchParametersDialog
from autotesting.presentation.windows.config_editor_window import ConfigEditorDialog
from autotesting.presentation.windows.main_window import MainWindow
from autotesting.presentation.windows.project_library_window import ProjectLibraryDialog
from autotesting.presentation.windows.workflow_inputs_widget import WorkflowInputsWidget
from tests.qt_helpers import wait_until
from tests.test_workflow_test_step import action, flow


class ConfigurationUpdatesTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.path = self.root / 'projects.yaml'
        self.repo = YamlConfigRepository()
        self.service = ConfigService(self.repo)
        override = patch.dict(os.environ, {'AUTOTESTING_DATA_DIR': str(self.root)})
        override.start()
        self.addCleanup(override.stop)

    def project(self, name='甲'):
        items = []
        for index, default in enumerate((1, 2, 3)):
            workflow = flow([action('output', expression='gain')], inputs=[
                {'name': 'gain', 'label': '增益', 'type': 'number', 'default': default, 'unit': 'dB'},
                {'name': 'delay', 'type': 'number', 'default': 0},
            ])
            items.append(TestItem(f'T{index}', {'name': f'测试{index}', 'steps': 'testWorkflowSteps',
                                               'Workflow': workflow, 'SettlingTime': index + 0.5}))
        return ProjectConfig(ProjectInfo(name), items)

    def load(self, names=('甲', '乙', '丙')):
        self.repo.save_all(self.path, [self.project(name) for name in names])
        return self.service.load(self.path)

    def editor(self, config=None):
        dialog = ConfigEditorDialog(config or self.project(), ['testWorkflowSteps'], str(self.path), lambda _: None,
                                    method_library=TestMethodLibrary(self.root / 'methods.yaml'))
        self.addCleanup(dialog.close)
        return dialog

    def select(self, editor, rows=(0, 1)):
        editor.ui.itemList.setCurrentRow(rows[0], QItemSelectionModel.SelectionFlag.ClearAndSelect)
        for row in rows:
            editor.ui.itemList.item(row).setSelected(True)

    def main_window(self, service=None):
        window = MainWindow(service or self.service, settings_repository=AppSettingsRepository(self.root / 'settings.json'),
                            project_config_path=self.path)
        def close():
            window.close()
            wait_until(lambda: window._shutdown_complete)
        self.addCleanup(close)
        return window

    def test_multichannel_model_round_trip_rejects_invalid_channels_and_limits(self):
        raw = {'Enabled': True, 'Channels': [{'Channel': 1, 'Voltage': 5, 'Current': 0.25},
                                            {'Channel': 3, 'Voltage': 12}]}
        control = PowerControl.from_mapping(raw)
        self.assertEqual(raw, control.to_mapping())
        self.assertEqual([1, 3], [entry.channel for entry in control.channel_controls])
        for entries in ([], [{'Channel': 1}, {'Channel': 1}], [{'Channel': True}],
                        [{'Channel': 4}], [{'Channel': 1, 'Current': float('nan')}],
                        [{'Channel': 1, 'Current': -1}], [{'Channels': [{'Channel': 1}]}]):
            with self.subTest(entries=entries), self.assertRaises(ConfigurationError):
                PowerControl.from_mapping({'Enabled': True, 'Channels': entries})

    def test_multichannel_editor_persists_independent_values_and_blank_limit(self):
        dialog = self.editor()
        on = dialog.power_controls['powerOn']
        off = dialog.power_controls['powerOff']
        dialog.ui.powerOnCheckBox.setChecked(True)
        dialog.ui.powerOffCheckBox.setChecked(True)
        on.checkboxes[2].setChecked(True)
        off.checkboxes[2].setChecked(True)
        on.voltage_edits[0].setText('5')
        on.current_edits[0].setText('0.25')
        on.voltage_edits[2].setText('12')
        dialog.ui.itemList.setCurrentRow(1)
        dialog.ui.itemList.setCurrentRow(0)
        config = dialog.build_config()
        self.repo.save(self.path, config)
        reopened = self.editor(self.repo.load(self.path))
        result = reopened.build_config().test_items[0]
        self.assertEqual([5, 12], [entry.voltage for entry in result.power_on.channel_controls])
        self.assertEqual([0.25, None], [entry.current for entry in result.power_on.channel_controls])
        self.assertEqual([1, 3], [entry.channel for entry in result.power_off.channel_controls])
        reopened.power_controls['powerOn'].current_edits[2].setText('-1')
        with self.assertRaises(ConfigurationError):
            reopened.build_config()
        self.assertNotIn('PowerOn', config.test_items[1].parameters)

    def test_delete_preserves_active_project_and_rolls_back_failed_save(self):
        self.load()
        active = self.service.config
        original = self.path.read_bytes()
        with patch.object(self.repo, 'save_all', side_effect=OSError('写入失败')):
            with self.assertRaises(OSError):
                self.service.delete_projects(['乙'])
        self.assertEqual(('甲', '乙', '丙'), self.service.project_names)
        self.assertIs(active, self.service.config)
        self.assertEqual(original, self.path.read_bytes())
        self.service.delete_projects(['乙'])
        self.assertIs(active, self.service.config)
        self.assertEqual(['甲', '丙'], [config.project.name for config in self.repo.load_all(self.path)])
        with self.assertRaises(ConfigurationError):
            self.service.delete_projects(['不存在'])

    def test_project_deletion_updates_main_view_and_empty_library_survives_restart(self):
        self.load()
        window = self.main_window()
        row = window._ensure_pn_row('123')
        window.ui.tableWidget.setItem(row, 0, QTableWidgetItem('7'))
        window._delete_project_configs(['乙'])
        self.assertEqual('7', window.ui.tableWidget.item(row, 0).text())
        self.assertEqual(2, len(window.ui.menu_2.actions()))
        window._delete_project_configs(['甲'])
        self.assertEqual('丙', self.service.config.project.name)
        window._delete_project_configs(['丙'])
        self.assertFalse(window.selection_service.has_project)
        self.assertEqual(0, window.ui.tableWidget.columnCount())
        self.assertTrue(window.ui.actionNewConfig.isEnabled())
        reloaded = self.main_window(ConfigService(self.repo))
        self.assertEqual((), reloaded.config_service.configs)
        self.assertFalse(reloaded.selection_service.has_project)
        self.assertTrue(reloaded.ui.actionNewConfig.isEnabled())
        self.assertNotIn('恢复失败', reloaded.statusBar().currentMessage())
        window._save_new_config(self.project('新项目'))
        self.assertEqual(('新项目',), self.service.project_names)

    def test_empty_library_can_import_and_failed_result_read_cannot_delete_active_project(self):
        self.load()
        window = self.main_window()
        original = self.path.read_bytes()
        window.test_data_repository = Mock()
        window.test_data_repository.load_rows.side_effect = OSError('结果读取失败')
        with self.assertRaises(OSError):
            window._delete_project_configs(['甲'])
        self.assertEqual(('甲', '乙', '丙'), self.service.project_names)
        self.assertEqual('甲', self.service.config.project.name)
        self.assertEqual(original, self.path.read_bytes())
        window.test_data_repository = None
        window._execution_active = True
        try:
            with self.assertRaises(ConfigurationError):
                window._delete_project_configs(['甲'])
        finally:
            window._execution_active = False
        window._delete_project_configs(['甲', '乙', '丙'])
        source = self.root / 'incoming.yaml'
        self.repo.save(source, self.project('导入项目'))
        window.import_project_file(source)
        self.assertEqual(('导入项目',), self.service.project_names)
        self.assertTrue(window.selection_service.has_project)

    def test_batch_excludes_inputs_with_different_types_or_units(self):
        config = self.project()
        config.test_items[1].parameters['Workflow']['inputs'][0].update(type='text', default='3')
        editor = self.editor(config)
        self.select(editor)
        keys = {option['key'] for option in editor.batch_parameter_options()}
        self.assertNotIn(('input', 'gain'), keys)
        self.assertIn(('input', 'delay'), keys)
        with self.assertRaises(ConfigurationError):
            editor.sync_selected_parameters([('input', 'gain')])

    def test_delete_dialog_cancel_confirm_and_failed_write(self):
        self.load()
        dialog = ProjectLibraryDialog(self.service, self.service.delete_projects)
        self.addCleanup(dialog.close)
        dialog.project_list.item(1).setSelected(True)
        with patch.object(QMessageBox, 'question', return_value=QMessageBox.StandardButton.No):
            dialog.delete_button.click()
        self.assertEqual(3, dialog.project_list.count())
        with patch.object(QMessageBox, 'question', return_value=QMessageBox.StandardButton.Yes), \
                patch.object(self.repo, 'save_all', side_effect=OSError('只读')), \
                patch.object(QMessageBox, 'warning') as warning:
            dialog.delete_button.click()
        warning.assert_called_once()
        self.assertEqual(3, dialog.project_list.count())
        with patch.object(QMessageBox, 'question', return_value=QMessageBox.StandardButton.Yes):
            dialog.delete_button.click()
        self.assertEqual(('丙',), self.service.project_names)
        self.assertEqual(1, dialog.project_list.count())

    def test_batch_sync_inputs_preserves_other_values_snapshots_and_supports_undo(self):
        config = self.project()
        config.test_items[1].parameters['WorkflowInputs'] = {'delay': 9}
        original = deepcopy(config.to_mapping())
        editor = self.editor(config)
        self.select(editor)
        widget = editor.findChild(WorkflowInputsWidget)
        widget.editors['gain'].setText('7')
        self.assertTrue(editor.sync_parameters_button.isEnabled())
        editor.sync_selected_parameters([('input', 'gain')])
        result = editor.build_config()
        self.assertEqual({'delay': 9, 'gain': 7}, result.test_items[1].parameters['WorkflowInputs'])
        self.assertEqual(config.test_items[1].parameters['Workflow'], result.test_items[1].parameters['Workflow'])
        self.assertEqual('测试1', result.test_items[1].name)
        self.assertNotIn('WorkflowInputs', result.test_items[2].parameters)
        self.assertEqual(original, config.to_mapping())
        editor.undo_item()
        self.assertEqual({'delay': 9}, editor.build_config().test_items[1].parameters['WorkflowInputs'])
        self.assertEqual(2, len(editor.ui.itemList.selectedItems()))

    def test_sync_default_overrides_different_target_default_and_invalid_batch_is_atomic(self):
        editor = self.editor()
        self.select(editor)
        editor.sync_selected_parameters([('input', 'gain')])
        result = editor.build_config()
        self.assertEqual(1, resolve_inputs(result.test_items[1].parameters['Workflow'],
                                          result.test_items[1].parameters['WorkflowInputs'])['gain'])
        before = deepcopy(editor._forms)
        # 调整目标上限后，源值必须在整个批次应用前通过目标校验。
        workflow = dict(editor._forms['T1']['params'])['Workflow']
        workflow['inputs'][0].update(default=0, maximum=0.5)
        unchanged = deepcopy(editor._forms)
        with self.assertRaises(ConfigurationError):
            editor.sync_selected_parameters([('input', 'gain'), ('option', 'PauseOnFailure')])
        self.assertEqual(unchanged, editor._forms)
        self.assertEqual(before['T0'], editor._forms['T0'])

    def test_batch_sync_options_and_legacy_parameters_keep_unselected_items(self):
        editor = self.editor()
        self.select(editor)
        editor.ui.pauseOnFailureCheckBox.setChecked(False)
        editor.ui.powerOnCheckBox.setChecked(True)
        editor.power_controls['powerOn'].checkboxes[2].setChecked(True)
        editor.sync_selected_parameters([('parameter', 'SettlingTime'), ('option', 'PauseOnFailure'), ('option', 'PowerOn')])
        result = editor.build_config()
        self.assertEqual(0.5, result.test_items[1].parameters['SettlingTime'])
        self.assertFalse(result.test_items[1].pause_on_failure)
        self.assertEqual([1, 3], [entry.channel for entry in result.test_items[1].power_on.channel_controls])
        self.assertEqual(2.5, result.test_items[2].parameters['SettlingTime'])
        self.assertTrue(result.test_items[2].pause_on_failure)
        dialog = BatchParametersDialog('测试0', 2, editor.batch_parameter_options())
        self.addCleanup(dialog.close)
        self.assertFalse(dialog.apply_button.isEnabled())
        dialog.table.item(0, 0).setCheckState(Qt.CheckState.Checked)
        self.assertTrue(dialog.apply_button.isEnabled())
        self.assertEqual(1, len(dialog.selected_keys()))
