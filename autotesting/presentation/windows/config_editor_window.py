"""基于 Qt Designer 表单编辑当前项目配置。"""

from copy import deepcopy
from typing import Callable, Dict, List, Optional, Sequence, Tuple

import yaml
from PySide6.QtCore import QItemSelectionModel, Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QAbstractItemView,
    QDialog,
    QComboBox,
    QCheckBox,
    QHeaderView,
    QInputDialog,
    QLabel,
    QListWidgetItem,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QTableWidgetItem,
    QWidget,
)

from autotesting.application.rf_test_steps import POWER_STATISTICS
from autotesting.application.workflow_schema import empty_workflow
from autotesting.application.workflow_inputs import input_specs, parse_input_form, resolve_inputs, parse_input_text
from autotesting.presentation.windows.batch_parameters_window import BatchParametersDialog
from autotesting.presentation.windows.power_settings_window import PowerSettingsDialog, parse_power_control
from autotesting.presentation.windows.workflow_editor_window import WorkflowEditorDialog
from autotesting.presentation.theme import set_role
from autotesting.presentation.windows.feedback_widgets import DraftIndicator, EmptyState
from autotesting.presentation.windows.method_library_window import MethodLibraryDialog
from autotesting.presentation.windows.workflow_inputs_widget import ChannelsInput, WorkflowInputsWidget
from autotesting.presentation.windows.combo_wheel_guard import ComboWheelGuard, ScrollSafeComboBox
from autotesting.presentation.windows.list_edit_actions import ListEditActions, ListUndoHistory
from autotesting.application.workflow_editing import remap_item_references
from autotesting.application.workflow_modules import MODULES
from autotesting.domain.models import (
    ConfigurationError, PowerControl, ProjectConfig, ProjectInfo, TestItem,
    BUTTON_TEST_IDS, POWER_SETTING_KEYS, SERIAL_COMMAND_KEYS, parse_serial_commands,
)
from autotesting.presentation.generated.config_editor_ui import Ui_ConfigEditorDialog
from autotesting.infrastructure.yaml_method_repository import TestMethodLibrary
from autotesting.application.method_templates import workflow_digest


PARAMETER_INFO = {
    "Workflow": ("自定义流程", "按步骤顺序执行"),
    "WorkflowInputs": ("流程输入参数", "按声明填写"),
    "WorkflowMethod": ("方法版本", "固定版本"),
    "InstrumentInitialization": ("仪器初始化", ""),
    "BeforeTestCommands": ("测试前指令", "十六进制，每行一条"),
    "AfterTestCommands": ("测试后指令", "十六进制，每行一条"),
    "SSFreq": ("信号源频率", "MHz"),
    "SSPow": ("信号源功率", "dBm"),
    "SSStartPow": ("起始输入功率", "dBm"),
    "SSStopPow": ("终止输入功率", "dBm"),
    "SSPowStep": ("输入功率步进", "dB"),
    "SAMidFreq": ("频谱仪中心频率", "MHz"),
    "SAFreq": ("频谱仪频率", "MHz"),
    "SASpan": ("频谱仪频宽", "MHz"),
    "SARLEV": ("参考电平", "dBm"),
    "SSPathLoss": ("输入路径损耗", "dB"),
    "idealValue": ("合格目标", "区间填：下限, 上限"),
    "LimitMode": ("判定方向", ""),
    "LowerLimit": ("下限", "按测试方法"),
    "UpperLimit": ("上限", "按测试方法"),
    "CalcItem": ("依赖测试项", "ID，逗号分隔"),
    "PowerStatistic": ("功耗统计方式", ""),
    "PowerChannels": ("功耗统计通道", "可单选或多选"),
    "PowerSamplePoint": ("功耗采样点名称", "留空使用全程采样"),
    "PNOffsetsHz": ("相噪偏移频率", "Hz，逗号分隔"),
    "CarrierSearchTime": ("载波搜索超时", "秒"),
    "SettlingTime": ("稳定等待", "秒"),
    "ToneSpacingHz": ("双音间隔", "Hz"),
    "IMDTargetPower": ("IMD 目标功率", "dBm"),
    "GainPoints": ("增益测量频点", "列表"),
    "MarkerSettlingTime": ("相噪标记等待", "秒"),
    "MultitoneSetupTime": ("多音配置等待", "秒"),
    "PhaseNoiseApplicationTime": ("相噪应用等待", "秒"),
    "PhaseNoiseConfigTime": ("相噪配置等待", "秒"),
    "PresetTime": ("仪器预设等待", "秒"),
    "SARBWHz": ("分辨率带宽", "Hz"),
    "SAVBWHz": ("视频带宽", "Hz"),
    "SaturationDeltaDb": ("饱和增量阈值", "dB"),
    "Unit": ("结果单位", ""),
    "unit": ("结果单位（小写键）", ""),
}

LIMIT_MODES = (
    ("大于目标", "minimum"),
    ("小于目标", "maximum"),
    ("目标之间", "inside"),
    ("目标之外", "outside"),
)

ITEM_OPTION_KEYS = {"DefaultSelected", "PauseOnFailure", *POWER_SETTING_KEYS}
STRUCTURED_PARAMETER_KEYS = {"Workflow", "WorkflowInputs", "WorkflowMethod"}

STEP_LABELS = {
    "testGainSteps": "增益",
    "testDeltSteps": "增益平坦度",
    "testPNSteps": "相位噪声",
    "testPowerSteps": "饱和功率",
    "testIMDSteps": "IMD3",
    "testPowerConsumptionSteps": "功耗",
    "testWorkflowSteps": "自定义流程",
}

NEW_ITEM_PARAMETERS = {
    "testGainSteps": ("SSFreq", "SSPow", "idealValue", "SAMidFreq", "SASpan", "SARLEV"),
    "testDeltSteps": ("CalcItem", "idealValue"),
    "testPowerConsumptionSteps": ("CalcItem", "PowerStatistic", "PowerChannels"),
    "testWorkflowSteps": ("Workflow",),
    "testPNSteps": ("SSFreq", "SSPow", "PNOffsetsHz", "idealValue"),
    "testPowerSteps": (
        "SSFreq", "SSStartPow", "SSStopPow", "SSPowStep", "SAMidFreq", "SASpan", "SARLEV", "idealValue",
    ),
    "testIMDSteps": (
        "SSFreq", "SSStartPow", "SSStopPow", "SSPowStep", "ToneSpacingHz",
        "SAMidFreq", "SASpan", "SARLEV", "idealValue",
    ),
}


class PowerChannelSelector(ChannelsInput):
    """直接勾选一个或多个统计通道。"""

    def __init__(self, channels, parent=None) -> None:
        super().__init__(channels, parent)
        self.layout().setContentsMargins(4, 0, 4, 0)

    def selected_channels(self) -> List[int]:
        return self.value()


class ConfigEditorDialog(QDialog):
    """在草稿中编辑；只有校验通过并点击保存后才更新服务和文件。"""

    def __init__(
        self,
        config: ProjectConfig,
        available_steps: Sequence[str],
        source_path: str,
        on_save: Callable[[ProjectConfig], None],
        parent=None,
        *, method_library=None,
    ) -> None:
        super().__init__(parent)
        self.ui = Ui_ConfigEditorDialog()
        self.ui.setupUi(self)
        self._combo_wheel_guard = ComboWheelGuard(self)
        self._original = config
        self._on_save = on_save
        self._loading = False
        self._item_clipboard = None
        self._undo_history = ListUndoHistory(self._restore_item_state)
        self.ui.itemList.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.ui.itemList.setToolTip('Ctrl / Shift 多选；右侧编辑当前项后点击“同步参数”；Ctrl+C / Ctrl+V / Ctrl+X / Delete 操作选中项；Ctrl+Z 撤销')
        self.cut_item_button = QPushButton('剪切', self)
        self.paste_item_button = QPushButton('粘贴', self)
        self.ui.itemButtonsLayout.addWidget(self.cut_item_button, 2, 0)
        self.ui.itemButtonsLayout.addWidget(self.paste_item_button, 2, 1)
        self.sync_parameters_button = QPushButton('同步参数…', self)
        self.ui.itemButtonsLayout.addWidget(self.sync_parameters_button, 3, 0, 1, 2)
        self.sync_parameters_button.clicked.connect(self.open_batch_parameters)
        self.cut_item_button.clicked.connect(self.cut_item)
        self.paste_item_button.clicked.connect(self.paste_item)
        self.list_actions = ListEditActions(self.ui.itemList, self.copy_item, self.paste_item,
            self.cut_item, self.delete_item, self.undo_item)
        for button in (self.ui.addItemButton, self.ui.copyItemButton, self.ui.deleteItemButton,
                self.ui.moveUpButton, self.ui.moveDownButton, self.cut_item_button, self.paste_item_button):
            button.addAction(self.list_actions.actions['undo'])
        self.ui.itemList.itemSelectionChanged.connect(self._update_list_actions)
        self.method_library = method_library or TestMethodLibrary()
        self.manage_methods_button = QPushButton("管理自定义方法…", self)
        self.manage_methods_button.clicked.connect(self.manage_methods)
        self.manage_methods_button.setSizePolicy(self.ui.editWorkflowButton.sizePolicy())
        self.ui.stepControlsLayout.insertWidget(
            self.ui.stepControlsLayout.indexOf(self.ui.editWorkflowButton), self.manage_methods_button)
        self._method_entries = {}
        self._forms: Dict[str, Dict[str, object]] = {}
        self.power_settings = PowerSettingsDialog(self)
        self.ui.powerConfigButton.clicked.connect(self._edit_power_settings)
        self.ui.powerConfigCheckBox.toggled.connect(self._set_power_config_enabled)
        self.ui.pathLabel.setText("配置文件：" + str(source_path).replace("\\", "/").rsplit("/", 1)[-1])
        self.ui.pathLabel.setToolTip(str(source_path))
        self.ui.projectNameEdit.setText(config.project.name)
        self.ui.versionEdit.setText(config.project.version)
        self.ui.descriptionEdit.setText(config.project.description)
        self.ui.editorSplitter.setSizes([260, 720])
        self.ui.rootLayout.setStretchFactor(self.ui.editorSplitter, 1)
        self.ui.detailsLayout.setStretchFactor(self.ui.parameterTable, 1)
        header = self.ui.parameterTable.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        self.ui.parameterTable.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        set_role(self.manage_methods_button, "accent")
        self.ui.parameterTable.setEditTriggers(
            QAbstractItemView.EditTrigger.DoubleClicked
            | QAbstractItemView.EditTrigger.EditKeyPressed
            | QAbstractItemView.EditTrigger.AnyKeyPressed
        )
        for step in available_steps:
            if step in {key for _,key in MODULES}:
                continue
            self.ui.stepCombo.addItem(f"{STEP_LABELS.get(step, step)} ({step})", step)
        self._reload_methods()
        for item in config.test_items:
            self._forms[item.item_id] = {
                "method_id": (item.parameters.get("WorkflowMethod") or {}).get("id"),
                "name": item.name,
                "step": item.step,
                "default_selected": item.default_selected,
                "pause_on_failure": item.pause_on_failure,
                "PowerOn": item.power_on.to_mapping(),
                "PowerOff": item.power_off.to_mapping(),
                "PowerConfigEnabled": item.parameters.get("PowerConfigEnabled"),
                "explicit_option_keys": ITEM_OPTION_KEYS.intersection(item.parameters),
                "params": [
                    (key, self._format_value(key, value))
                    for key, value in item.parameters.items()
                    if key not in {"name", "steps", *ITEM_OPTION_KEYS}
                ],
            }
            self._insert_list_item(item.item_id)
        self._original_forms = deepcopy(self._forms)
        self.ui.itemList.currentItemChanged.connect(self._selection_changed)
        self.ui.itemNameEdit.textChanged.connect(self._update_current_label)
        self.ui.stepCombo.currentIndexChanged.connect(self._step_changed)
        self.ui.editWorkflowButton.clicked.connect(lambda: self.edit_workflow())
        self.ui.addItemButton.clicked.connect(self.add_item)
        self.ui.copyItemButton.clicked.connect(self.copy_item)
        self.ui.deleteItemButton.clicked.connect(self.delete_item)
        self.ui.moveUpButton.clicked.connect(lambda: self.move_item(-1))
        self.ui.moveDownButton.clicked.connect(lambda: self.move_item(1))
        self.ui.addParameterButton.clicked.connect(self.add_parameter)
        self.ui.deleteParameterButton.clicked.connect(self.delete_parameter)
        self.ui.saveButton.clicked.connect(self.save)
        self.ui.cancelButton.clicked.connect(self.reject)
        if self.ui.itemList.count():
            self.ui.itemList.setCurrentRow(0)
        else:
            self._show_form(None)
        self._update_list_actions()
        self.draft_indicator = DraftIndicator(self)
        self.ui.rootLayout.insertWidget(0, self.draft_indicator)
        self.validation_feedback = QLabel()
        self.validation_feedback.setWordWrap(True)
        set_role(self.validation_feedback, "error")
        self.validation_feedback.hide()
        self.ui.rootLayout.insertWidget(self.ui.rootLayout.count() - 1, self.validation_feedback)
        self.items_empty = EmptyState(self.ui.itemList.viewport(), "暂无测试项", "点击“新增”创建测试项，再配置方法和参数。")
        self.ui.itemList.model().rowsInserted.connect(lambda *_: self.items_empty.show_message(self.ui.itemList.count() == 0))
        self.ui.itemList.model().rowsRemoved.connect(lambda *_: self.items_empty.show_message(self.ui.itemList.count() == 0))
        self.items_empty.show_message(self.ui.itemList.count() == 0)

    def _insert_list_item(self, item_id: str, row: Optional[int] = None) -> QListWidgetItem:
        label = self._forms[item_id]["name"]
        item = QListWidgetItem(f"{label} [{item_id}]")
        item.setData(Qt.ItemDataRole.UserRole, item_id)
        ids = [str(self.ui.itemList.item(index).data(Qt.ItemDataRole.UserRole))
               for index in range(self.ui.itemList.count())]
        normal_count = sum(key not in BUTTON_TEST_IDS for key in ids)
        if item_id in BUTTON_TEST_IDS:
            row = normal_count + sum(key in BUTTON_TEST_IDS and key < item_id for key in ids)
            item.setText(f"{label} [{item_id} · 按钮测试]")
            item.setForeground(QColor("#2563eb"))
            font = item.font()
            font.setBold(True)
            item.setFont(font)
            item.setToolTip("固定排列在列表末尾，仅通过主窗口对应按钮执行；不写入表格或保存结果。")
        else:
            row = normal_count if row is None else min(row, normal_count)
        self.ui.itemList.insertItem(row, item)
        return item

    def _can_move_item(self, direction: int) -> bool:
        row = self.ui.itemList.currentRow()
        target = row + direction
        return (self._selected_id() not in BUTTON_TEST_IDS and 0 <= target < self.ui.itemList.count()
                and self.ui.itemList.item(target).data(Qt.ItemDataRole.UserRole) not in BUTTON_TEST_IDS)

    def _selected_id(self) -> Optional[str]:
        item = self.ui.itemList.currentItem()
        return str(item.data(Qt.ItemDataRole.UserRole)) if item is not None else None

    def _selection_changed(self, current, previous) -> None:
        if self._loading:
            return
        if previous is not None:
            previous_id = str(previous.data(Qt.ItemDataRole.UserRole))
            if previous_id in self._forms:
                self._capture_form(previous_id)
        self._show_form(str(current.data(Qt.ItemDataRole.UserRole)) if current else None)

    def _set_power_config_enabled(self, enabled):
        if self._loading:
            return
        item_id = self._selected_id()
        if item_id is not None:
            self._forms[item_id]["PowerConfigEnabled"] = enabled
            if hasattr(self, "draft_indicator"):
                self.draft_indicator.mark()

    def _edit_power_settings(self):
        item_id = self._selected_id()
        if item_id is None:
            return
        original = self.power_settings.raw_controls()
        if self.power_settings.exec() == QDialog.DialogCode.Accepted:
            current = self.power_settings.raw_controls()
            if current != original:
                self._forms[item_id].update(current)
                if self._forms[item_id]["PowerConfigEnabled"] is None:
                    self._loading = True
                    self.ui.powerConfigCheckBox.setChecked(current["PowerOn"]["Enabled"] or current["PowerOff"]["Enabled"])
                    self._loading = False
                self.draft_indicator.mark()
        else:
            self.power_settings.set_controls(item_id, original["PowerOn"], original["PowerOff"])

    def _capture_form(self, item_id: str) -> None:
        form = self._forms[item_id]
        form["name"] = self.ui.itemNameEdit.text()
        selected = self.ui.stepCombo.currentData()
        form["step"] = "testWorkflowSteps" if selected in self._method_entries else selected
        form["default_selected"] = self.ui.defaultSelectedCheckBox.isChecked()
        form["pause_on_failure"] = self.ui.pauseOnFailureCheckBox.isChecked()
        form.update(self.power_settings.raw_controls())
        form["params"] = [
            (
                str(self.ui.parameterTable.item(row, 0).data(Qt.ItemDataRole.UserRole)),
                self._parameter_value(row),
            )
            for row in range(self.ui.parameterTable.rowCount())
        ]

    def _show_form(self, item_id: Optional[str]) -> None:
        self._loading = True
        current = self._forms.get(item_id) if item_id else None
        self.ui.itemGroup.setTitle(f"测试项 · {current['name']}" if current else "测试项 · 选择或新增")
        enabled = item_id is not None
        self.ui.itemGroup.setEnabled(enabled)
        self.ui.parameterTable.setEnabled(enabled)
        self.ui.addParameterButton.setEnabled(enabled)
        self.ui.deleteParameterButton.setEnabled(enabled)
        self.ui.copyItemButton.setEnabled(enabled)
        self.ui.deleteItemButton.setEnabled(enabled)
        self.ui.moveUpButton.setEnabled(enabled and self._can_move_item(-1))
        self.ui.moveDownButton.setEnabled(enabled and self._can_move_item(1))
        self.ui.itemIdEdit.setText(item_id or "")
        form = self._forms.get(item_id) if item_id else None
        self.ui.itemNameEdit.setText(str(form["name"]) if form else "")
        self.ui.defaultSelectedCheckBox.setChecked(bool(form["default_selected"]) if form else True)
        self.ui.pauseOnFailureCheckBox.setChecked(bool(form["pause_on_failure"]) if form else True)
        self.ui.defaultSelectedCheckBox.setEnabled(item_id not in BUTTON_TEST_IDS)
        self.ui.pauseOnFailureCheckBox.setEnabled(item_id not in BUTTON_TEST_IDS)
        on, off = ((form["PowerOn"], form["PowerOff"]) if form else
                   (PowerControl().to_mapping(), PowerControl().to_mapping()))
        self.power_settings.set_controls(item_id or "", on, off)
        power_enabled = form.get("PowerConfigEnabled") if form else None
        self.ui.powerConfigCheckBox.setChecked((on["Enabled"] or off["Enabled"]) if power_enabled is None else power_enabled)
        if form:
            step = str(form["step"])
            reference = next((self._parse_value(key, value) for key, value in form["params"] if key == "WorkflowMethod"), None)
            if step == "testWorkflowSteps" and reference:
                method_key = self._method_key(reference)
                if method_key not in self._method_entries:
                    workflow = next((self._parse_value(key, value) for key, value in form["params"] if key == "Workflow"), None)
                    self._method_entries[method_key] = {**reference, "workflow": workflow}
                    self.ui.stepCombo.addItem(f"{reference['name']} · v{reference['version']}（项目快照）", method_key)
                step = method_key
            index = self.ui.stepCombo.findData(step)
            if index < 0:
                self.ui.stepCombo.addItem(step, step)
                index = self.ui.stepCombo.findData(step)
            self.ui.stepCombo.setCurrentIndex(index)
        self.ui.parameterTable.setRowCount(0)
        if form:
            for key, value in form["params"]:
                self._append_parameter(str(key), value)
            self._sync_workflow_inputs()
        self.ui.editWorkflowButton.setVisible(bool(form) and form["step"] == "testWorkflowSteps")
        self._loading = False
        self._update_list_actions()

    def _selected_items(self):
        return sorted(self.ui.itemList.selectedItems(), key=self.ui.itemList.row)

    def _update_list_actions(self):
        if self._loading:
            return
        count = len(self.ui.itemList.selectedItems())
        self.list_actions.refresh(count, self._item_clipboard, self._undo_history.label)
        self.ui.copyItemButton.setEnabled(count > 0)
        self.ui.deleteItemButton.setEnabled(count > 0)
        self.cut_item_button.setEnabled(count > 0)
        self.paste_item_button.setEnabled(bool(self._item_clipboard))
        current = self.ui.itemList.currentItem()
        single = count == 1 and current is not None and current.isSelected()
        self.ui.moveUpButton.setEnabled(single and self._can_move_item(-1))
        self.ui.moveDownButton.setEnabled(single and self._can_move_item(1))
        self.sync_parameters_button.setEnabled(count > 1 and current is not None and current.isSelected())
        self.ui.itemsLabel.setText(f'测试项目（已选中 {count} 项）')

    def batch_parameter_options(self):
        current = self._selected_id()
        selected = [str(item.data(Qt.ItemDataRole.UserRole)) for item in self._selected_items()]
        if current not in selected or len(selected) < 2:
            raise ConfigurationError("请多选至少两个测试项，并将当前项作为参数来源")
        self._capture_form(current)
        source = self._forms[current]
        common = set(dict(source['params'])) - STRUCTURED_PARAMETER_KEYS
        for item_id in selected:
            common.intersection_update(dict(self._forms[item_id]['params']))
        options = [dict(key=('parameter', key), label=PARAMETER_INFO.get(key, (key, ''))[0], value=value)
                   for key, value in source['params'] if key in common]
        for key, field, label in (("DefaultSelected", "default_selected", "默认选中"),
                                  ("PauseOnFailure", "pause_on_failure", "失败暂停"),
                                  ("PowerOn", "PowerOn", "测试前电源配置"),
                                  ("PowerOff", "PowerOff", "测试后电源配置")):
            if key in {"DefaultSelected", "PauseOnFailure"} and any(i in BUTTON_TEST_IDS for i in selected):
                continue
            options.append(dict(key=('option', key), label=label, value=source[field]))
        if all(self._forms[item_id]['step'] == 'testWorkflowSteps' for item_id in selected):
            workflows = {item_id: self._parse_value('Workflow', dict(self._forms[item_id]['params']).get('Workflow', {}))
                         for item_id in selected}
            specs = {item_id: {spec['name']: spec for spec in input_specs(workflow)}
                     for item_id, workflow in workflows.items()}
            raw = self._parse_value('WorkflowInputs', dict(source['params']).get('WorkflowInputs', {}))
            for name, spec in specs[current].items():
                if all(name in specs[item_id] and all(spec.get(field) == specs[item_id][name].get(field)
                       for field in ('type', 'unit', 'columns', 'control')) for item_id in selected):
                    options.append(dict(key=('input', name), label='流程输入 · ' + spec.get('label', name),
                                        value=raw.get(name, spec['default'])))
        return options

    def sync_selected_parameters(self, keys):
        options = {option['key']: option for option in self.batch_parameter_options()}
        keys = list(dict.fromkeys(tuple(key) for key in keys))
        if not keys or any(key not in options for key in keys):
            raise ConfigurationError("请选择所有选中测试项共有且类型一致的参数")
        state = self._item_state()
        updated = deepcopy(self._forms)
        selected = [str(item.data(Qt.ItemDataRole.UserRole)) for item in self._selected_items()]
        for item_id in selected:
            target = updated[item_id]
            params = dict(target['params'])
            for kind, key in keys:
                value = deepcopy(options[(kind, key)]['value'])
                if kind == 'parameter':
                    # 先校验 YAML/串口等参数格式，失败时不修改任何草稿。
                    self._parse_value(key, value)
                    params[key] = value
                elif kind == 'option':
                    field = {'DefaultSelected': 'default_selected', 'PauseOnFailure': 'pause_on_failure'}.get(key, key)
                    if key in {'PowerOn', 'PowerOff'}:
                        value = parse_power_control(value, item_id, key).to_mapping()
                    target[field] = value
                    target['explicit_option_keys'].add(key)
                else:
                    workflow = self._parse_value('Workflow', params['Workflow'])
                    spec = next(spec for spec in input_specs(workflow) if spec['name'] == key)
                    value = parse_input_text(spec, value)
                    overrides = self._parse_value('WorkflowInputs', params.get('WorkflowInputs', {}))
                    overrides[key] = value
                    # 明确写入默认值，避免不同方法默认值导致同步后数值不一致。
                    params['WorkflowInputs'] = overrides
            if any(kind == 'input' for kind, _ in keys):
                workflow = self._parse_value('Workflow', params['Workflow'])
                params['WorkflowInputs'] = parse_input_form(workflow, params['WorkflowInputs'])
                resolve_inputs(workflow, params['WorkflowInputs'])
            target['params'] = list(params.items())
        self._forms = updated
        self._show_form(self._selected_id())
        self._remember_item_edit('同步参数', state)

    def open_batch_parameters(self):
        try:
            options = self.batch_parameter_options()
            dialog = BatchParametersDialog(str(self._forms[self._selected_id()]['name']),
                                           len(self._selected_items()), options, self)
            if dialog.exec() == QDialog.DialogCode.Accepted:
                self.sync_selected_parameters(dialog.selected_keys())
        except (ConfigurationError, yaml.YAMLError) as exc:
            QMessageBox.warning(self, "参数未同步", str(exc))

    def _item_state(self):
        current = self._selected_id()
        if current is not None:
            self._capture_form(current)
        return {
            # 保留表单对象，使撤销列表操作不会覆盖存留项目后来编辑的参数。
            'forms': dict(self._forms),
            'order': [str(self.ui.itemList.item(row).data(Qt.ItemDataRole.UserRole))
                for row in range(self.ui.itemList.count())],
            'current': current,
            'selected': {str(item.data(Qt.ItemDataRole.UserRole)) for item in self.ui.itemList.selectedItems()},
            'scroll': self.ui.itemList.verticalScrollBar().value(),
            'clipboard': self._item_clipboard,
        }

    def _remember_item_edit(self, label, state):
        if hasattr(self, "draft_indicator"):
            self.draft_indicator.mark()
        state['clipboard_after'] = self._item_clipboard
        self._undo_history.record(label, state)
        self._update_list_actions()

    def _restore_item_state(self, state):
        current = self._selected_id()
        if current is not None:
            self._capture_form(current)
        self._loading = True
        self.ui.itemList.clear()
        self._forms = dict(state['forms'])
        for key in state['order']:
            self._insert_list_item(key)
        row = state['order'].index(state['current']) if state['current'] is not None else -1
        self.ui.itemList.setCurrentRow(row, QItemSelectionModel.SelectionFlag.NoUpdate)
        for index, key in enumerate(state['order']):
            self.ui.itemList.item(index).setSelected(key in state['selected'])
        if self._item_clipboard is state['clipboard_after']:
            self._item_clipboard = state['clipboard']
        self._loading = False
        self._show_form(state['current'])
        self.ui.itemList.verticalScrollBar().setValue(state['scroll'])

    def undo_item(self):
        self._undo_history.undo()
        self._update_list_actions()

    def _append_parameter(self, key: str, value: object) -> None:
        row = self.ui.parameterTable.rowCount()
        self.ui.parameterTable.insertRow(row)
        name, unit = PARAMETER_INFO.get(key, (key, ""))
        name_item = QTableWidgetItem(name)
        name_item.setData(Qt.ItemDataRole.UserRole, key)
        name_item.setToolTip(key)
        name_item.setFlags(name_item.flags() & ~Qt.ItemFlag.ItemIsEditable)
        unit_item = QTableWidgetItem(unit)
        unit_item.setFlags(unit_item.flags() & ~Qt.ItemFlag.ItemIsEditable)
        self.ui.parameterTable.setItem(row, 0, name_item)
        if key == "Workflow":
            button = QPushButton(self.ui.parameterTable)
            button.workflow = self._parse_value(key, value) if value else empty_workflow()
            self._update_workflow_button(button)
            button.clicked.connect(lambda _checked=False, target=button: self.edit_workflow(target))
            self.ui.parameterTable.setCellWidget(row, 1, button)
        elif key == "WorkflowInputs":
            widget = WorkflowInputsWidget(self._parse_value(key, value) if value else {}, self.ui.parameterTable,
                references=[(key,form.get("name",key)) for key,form in self._forms.items() if key!=self._selected_id()])
            widget.layout_changed.connect(lambda target=widget: self._resize_inputs_row(target))
            self.ui.parameterTable.setCellWidget(row, 1, widget)
        elif key == "WorkflowMethod":
            reference = self._parse_value(key, value)
            widget = QLabel(f"{reference['name']} · v{reference['version']}")
            widget.method_reference = reference
            self.ui.parameterTable.setCellWidget(row, 1, widget)
        elif key == "InstrumentInitialization":
            combo = ScrollSafeComboBox()
            combo.addItem("自动复用已知状态", "auto")
            combo.addItem("每次强制初始化", "always")
            combo.setCurrentIndex(combo.findData(value.strip() or "auto"))
            self.ui.parameterTable.setCellWidget(row, 1, combo)
        elif key in SERIAL_COMMAND_KEYS:
            editor = QPlainTextEdit(self.ui.parameterTable)
            editor.setPlaceholderText("每行一条，例如：\nAA 03 01 EE\nAA 03 02 EE")
            editor.setToolTip("按行依次发送十六进制原始字节，不自动追加换行；串口未打开时跳过")
            editor.setPlainText(value)
            self.ui.parameterTable.setCellWidget(row, 1, editor)
            self.ui.parameterTable.setRowHeight(row, 82)
        elif key == "PowerChannels":
            channels = yaml.safe_load(value) if value.strip() else []
            if type(channels) is int:
                channels = [channels]
            selector = PowerChannelSelector(channels or [], self.ui.parameterTable)
            self.ui.parameterTable.setCellWidget(row, 1, selector)
        elif key in {"LimitMode", "PowerStatistic"}:
            combo = ScrollSafeComboBox(self.ui.parameterTable)
            for label, mode in (LIMIT_MODES if key == "LimitMode" else POWER_STATISTICS):
                combo.addItem(label, mode)
            default_mode = "maximum" if key == "PowerStatistic" or self.ui.stepCombo.currentData() in {
                "testDeltSteps", "testPNSteps", "testIMDSteps", "testPowerConsumptionSteps"
            } else "minimum"
            normalized = value.strip().lower() or default_mode
            index = combo.findData(normalized)
            if index < 0:
                combo.addItem(value, value)
                index = combo.count() - 1
            combo.setCurrentIndex(index)
            if key == "LimitMode":
                combo.currentIndexChanged.connect(self._ensure_interval_target)
            self.ui.parameterTable.setCellWidget(row, 1, combo)
        else:
            self.ui.parameterTable.setItem(row, 1, QTableWidgetItem(value))
        self.ui.parameterTable.setItem(row, 2, unit_item)

    def _parameter_value(self, row: int) -> object:
        widget = self.ui.parameterTable.cellWidget(row, 1)
        if hasattr(widget, "method_reference"):
            return deepcopy(widget.method_reference)
        if isinstance(widget, QPushButton) and hasattr(widget, "workflow"):
            return deepcopy(widget.workflow)
        if isinstance(widget, WorkflowInputsWidget):
            return widget.raw_overrides()
        if isinstance(widget, QComboBox):
            return str(widget.currentData())
        if isinstance(widget, PowerChannelSelector):
            return yaml.safe_dump(widget.selected_channels(), default_flow_style=True).strip()
        if isinstance(widget, QPlainTextEdit):
            return widget.toPlainText()
        item = self.ui.parameterTable.item(row, 1)
        return item.text() if item is not None else ""

    @staticmethod
    def _update_workflow_button(button):
        workflow = button.workflow or empty_workflow()
        if not isinstance(workflow, dict):
            button.setText("流程格式错误，点击重新配置...")
            return
        button.setText(f"编辑流程...（{workflow.get('name', '自定义方法')}，{len(workflow.get('steps', []))} 个顶层步骤）")

    def edit_workflow(self, button=None):
        if self._selected_id() is None:
            return
        if button is None:
            for row in range(self.ui.parameterTable.rowCount()):
                if self.ui.parameterTable.item(row, 0).data(Qt.ItemDataRole.UserRole) == "Workflow":
                    button = self.ui.parameterTable.cellWidget(row, 1)
                    break
        if button is None:
            self._append_parameter("Workflow", "")
            button = self.ui.parameterTable.cellWidget(self.ui.parameterTable.rowCount() - 1, 1)
        reference = next((self.ui.parameterTable.cellWidget(row, 1).method_reference for row in range(self.ui.parameterTable.rowCount())
                          if self.ui.parameterTable.item(row, 0).data(Qt.ItemDataRole.UserRole) == "WorkflowMethod"), None)
        method_id = reference["id"] if reference else self._forms[self._selected_id()].get("method_id")
        dialog = WorkflowEditorDialog(button.workflow if isinstance(button.workflow, dict) else None, self,
            method_library=self.method_library, method_id=method_id if any(entry["id"] == method_id for entry in self.method_library.entries()) else None,
            references=[(key,form.get("name",key)) for key,form in self._forms.items() if key!=self._selected_id()])
        outcome = dialog.exec()
        self._loading = True
        self._reload_methods()
        self._loading = False
        if outcome == QDialog.DialogCode.Accepted and dialog.result_workflow is not None:
            button.workflow = deepcopy(dialog.result_workflow)
            self._update_workflow_button(button)
            selected = dialog.saved_method if dialog.saved_method and dialog.saved_method["sha256"] == workflow_digest(button.workflow) else None
            if selected:
                reference = self.method_library.reference(selected)
            elif reference and reference["sha256"] != workflow_digest(button.workflow):
                reference = None
            for row in range(self.ui.parameterTable.rowCount() - 1, -1, -1):
                if self.ui.parameterTable.item(row, 0).data(Qt.ItemDataRole.UserRole) == "WorkflowMethod":
                    self.ui.parameterTable.removeRow(row)
            self._loading = True
            if reference:
                self._append_parameter("WorkflowMethod", reference)
            self._forms[self._selected_id()]["method_id"] = dialog.method_id
            self._capture_form(self._selected_id())
            self._reload_methods()
            index = self.ui.stepCombo.findData(self._method_key(reference) if reference else "testWorkflowSteps")
            self.ui.stepCombo.setCurrentIndex(index)
            self._loading = False
            self._sync_workflow_inputs(prune=True)

    @staticmethod
    def _method_key(entry):
        return f"method:{entry['id']}:{entry['version']}"

    def _reload_methods(self):
        entries = self.method_library.entries()
        latest = {}
        for entry in entries:
            if entry["id"] not in latest or entry["version"] > latest[entry["id"]]["version"]:
                latest[entry["id"]] = entry
        selected = self.ui.stepCombo.currentData()
        blocked = self.ui.stepCombo.blockSignals(True)
        try:
            for index in range(self.ui.stepCombo.count() - 1, -1, -1):
                if str(self.ui.stepCombo.itemData(index)).startswith("method:"):
                    self.ui.stepCombo.removeItem(index)
            self._method_entries = {}
            for entry in latest.values():
                key = self._method_key(entry)
                self._method_entries[key] = entry
                self.ui.stepCombo.addItem(f"{entry['name']} · v{entry['version']}（方法库）", key)
            # 旧版本、已清理或已删除的方法仍能通过项目快照使用。
            for form in self._forms.values():
                params = dict(form["params"])
                reference = self._parse_value("WorkflowMethod", params["WorkflowMethod"]) if "WorkflowMethod" in params else None
                if reference and self._method_key(reference) not in self._method_entries:
                    key = self._method_key(reference)
                    self._method_entries[key] = {**reference, "workflow": self._parse_value("Workflow", params["Workflow"])}
                    self.ui.stepCombo.addItem(f"{reference['name']} · v{reference['version']}（项目快照）", key)
            index = self.ui.stepCombo.findData(selected)
            if index < 0:
                index = self.ui.stepCombo.findData("testWorkflowSteps")
            self.ui.stepCombo.setCurrentIndex(index)
        finally:
            self.ui.stepCombo.blockSignals(blocked)

    def manage_methods(self):
        item_id = self._selected_id()
        if item_id:
            self._capture_form(item_id)
        dialog = MethodLibraryDialog(self.method_library, self)
        dialog.exec()
        self._reload_methods()
        self._show_form(item_id)

    def apply_method(self, entry):
        """应用固定版本快照，实际参数仍由当前测试项单独保存。"""
        self._forms[self._selected_id()]["method_id"] = entry["id"]
        retained = [(str(self.ui.parameterTable.item(row, 0).data(Qt.ItemDataRole.UserRole)), self._parameter_value(row))
                    for row in range(self.ui.parameterTable.rowCount())
                    if self.ui.parameterTable.item(row, 0).data(Qt.ItemDataRole.UserRole) in SERIAL_COMMAND_KEYS]
        old_inputs = next((self.ui.parameterTable.cellWidget(row, 1).raw_overrides() for row in range(self.ui.parameterTable.rowCount())
                           if isinstance(self.ui.parameterTable.cellWidget(row, 1), WorkflowInputsWidget)), {})
        self.ui.parameterTable.setRowCount(0)
        for key, value in retained:
            self._append_parameter(key, value)
        self._append_parameter("Workflow", self._format_value("Workflow", entry["workflow"]))
        self._append_parameter("WorkflowMethod", self.method_library.reference(entry))
        self._append_parameter("WorkflowInputs", old_inputs)
        self._sync_workflow_inputs(prune=True)
        self.ui.editWorkflowButton.setVisible(True)

    def _sync_workflow_inputs(self, *, prune=False):
        workflow = None
        input_row = None
        for row in range(self.ui.parameterTable.rowCount()):
            key = self.ui.parameterTable.item(row, 0).data(Qt.ItemDataRole.UserRole)
            if key == "Workflow":
                workflow = self.ui.parameterTable.cellWidget(row, 1).workflow
            elif key == "WorkflowInputs":
                input_row = row
        if not isinstance(workflow, dict):
            return
        if not workflow.get("inputs") and prune and input_row is not None:
            self.ui.parameterTable.removeRow(input_row)
            return
        if workflow.get("inputs") and input_row is None:
            self._append_parameter("WorkflowInputs", "{}")
            input_row = self.ui.parameterTable.rowCount() - 1
        if input_row is not None:
            widget = self.ui.parameterTable.cellWidget(input_row, 1)
            widget.set_workflow(workflow, prune=prune)
            self._resize_inputs_row(widget)

    def _resize_inputs_row(self, widget):
        for row in range(self.ui.parameterTable.rowCount()):
            if self.ui.parameterTable.cellWidget(row, 1) is widget:
                height = max(38, widget.sizeHint().height() + 8)
                if self.ui.parameterTable.rowHeight(row) != height:
                    self.ui.parameterTable.setRowHeight(row, height)
                break

    def _ensure_interval_target(self, _index: int) -> None:
        if self._loading:
            return
        modes = [
            self._parameter_value(row)
            for row in range(self.ui.parameterTable.rowCount())
            if self.ui.parameterTable.item(row, 0) is not None
            and self.ui.parameterTable.item(row, 0).data(Qt.ItemDataRole.UserRole) == "LimitMode"
        ]
        if not any(mode in {"inside", "outside"} for mode in modes):
            return
        present = {
            str(self.ui.parameterTable.item(row, 0).data(Qt.ItemDataRole.UserRole))
            for row in range(self.ui.parameterTable.rowCount())
        }
        if "idealValue" not in present:
            self._append_parameter("idealValue", "")
        for row in range(self.ui.parameterTable.rowCount()):
            if self.ui.parameterTable.item(row, 0).data(Qt.ItemDataRole.UserRole) == "idealValue":
                self.ui.parameterTable.item(row, 1).setToolTip(
                    "填写两个目标值，例如 60, 70；相噪可填写 [[下限1, 上限1], [下限2, 上限2]]"
                )
                break

    def _update_current_label(self, value: str) -> None:
        if self._loading or self._selected_id() is None:
            return
        item_id = self._selected_id()
        suffix = f"{item_id} · 按钮测试" if item_id in BUTTON_TEST_IDS else item_id
        self.ui.itemList.currentItem().setText(f"{value} [{suffix}]")

    def _step_changed(self, _index: int) -> None:
        if self._loading or self._selected_id() is None:
            return
        step = str(self.ui.stepCombo.currentData())
        if step in self._method_entries:
            self.apply_method(self._method_entries[step])
            return
        self.ui.editWorkflowButton.setVisible(step == "testWorkflowSteps")
        if step in {"testPowerConsumptionSteps", "testWorkflowSteps"}:
            # 新增项从射频方法切换到功耗时，移除尚未填写的旧参数。
            for row in range(self.ui.parameterTable.rowCount() - 1, -1, -1):
                key = self.ui.parameterTable.item(row, 0).data(Qt.ItemDataRole.UserRole)
                value = self._parameter_value(row)
                if key not in NEW_ITEM_PARAMETERS[step] and isinstance(value, str) and not value.strip():
                    self.ui.parameterTable.removeRow(row)
        present = {
            str(self.ui.parameterTable.item(row, 0).data(Qt.ItemDataRole.UserRole))
            for row in range(self.ui.parameterTable.rowCount())
        }
        for key in NEW_ITEM_PARAMETERS.get(step, ()):
            if key not in present:
                self._append_parameter(key, "")

    def _ask_id(self, title: str) -> Optional[str]:
        item_id, accepted = QInputDialog.getText(self, title, "输入唯一测试项 ID")
        item_id = item_id.strip()
        if not accepted:
            return None
        if not item_id or item_id in self._forms:
            QMessageBox.warning(self, title, "测试项 ID 不能为空，也不能与现有 ID 重复")
            return None
        return item_id

    def add_item(self) -> None:
        item_id = self._ask_id("新增测试项")
        if item_id is None:
            return
        before = self._item_state()
        selected = self.ui.stepCombo.currentData()
        entry = self._method_entries.get(selected)
        step = "testWorkflowSteps" if entry else str(selected or "testGainSteps")
        self._forms[item_id] = {
            "name": item_id,
            "step": step,
            "default_selected": True,
            "pause_on_failure": True,
            "PowerOn": PowerControl().to_mapping(),
            "PowerOff": PowerControl().to_mapping(),
            "PowerConfigEnabled": None,
            "explicit_option_keys": set(),
            "params": [(key, "") for key in NEW_ITEM_PARAMETERS.get(step, ())],
        }
        item = self._insert_list_item(item_id)
        self.ui.itemList.setCurrentItem(item, QItemSelectionModel.SelectionFlag.ClearAndSelect)
        if entry:
            self.ui.stepCombo.setCurrentIndex(self.ui.stepCombo.findData(self._method_key(entry)))
        self._remember_item_edit('新增测试项', before)

    def copy_item(self) -> None:
        selected = self._selected_items()
        if not selected:
            return
        current = self._selected_id()
        if current is not None:
            self._capture_form(current)
        entries = [(str(item.data(Qt.ItemDataRole.UserRole)), deepcopy(self._forms[str(item.data(Qt.ItemDataRole.UserRole))]))
            for item in selected]
        names = [form['name'] for form in self._forms.values()]
        aliases = {form['name']: key for key, form in entries if names.count(form['name']) == 1
            and form['name'] not in self._forms}
        self._item_clipboard = {'entries': entries, 'cut': False, 'aliases': aliases}
        self._update_list_actions()

    def cut_item(self):
        if not self._selected_items():
            return
        before = self._item_state()
        self.copy_item()
        self._item_clipboard['cut'] = True
        self.delete_item(record_undo=False)
        self._remember_item_edit('剪切测试项', before)

    def paste_item(self):
        if not self._item_clipboard:
            return
        current = self._selected_id()
        if current is not None:
            self._capture_form(current)
        clipboard = self._item_clipboard
        reserved = set(self._forms)
        replacements = {}
        for old, _ in clipboard['entries']:
            new = old
            if not clipboard['cut'] or new in reserved:
                new = old + '_copy'
                index = 2
                while new in reserved:
                    new = old + '_copy' + str(index)
                    index += 1
            reserved.add(new)
            replacements[old] = new
        replacements.update({name: replacements[key] for name, key in clipboard['aliases'].items()
            if replacements[key] != key})
        added = []
        # 先准备完整副本，参数错误不会留下半批粘贴结果。
        for old, original in clipboard['entries']:
            form = deepcopy(original)
            new = replacements[old]
            if new != old:
                form['name'] = str(form['name']) + ' 副本'
            params = dict(form['params'])
            for key in ('CalcItem', 'Workflow', 'WorkflowInputs'):
                if key in params:
                    parsed = self._parse_value(key, params[key])
                    params[key] = self._format_value(key, remap_item_references(parsed, replacements))
            if 'CalcItem' in params:
                refs = self._parse_value('CalcItem', params['CalcItem'])
                params['CalcItem'] = self._format_value('CalcItem', [replacements.get(ref, ref) for ref in refs])
            original_workflow = self._parse_value('Workflow', dict(original['params']).get('Workflow', {}))
            workflow = params.get('Workflow', {})
            if 'WorkflowInputs' in params:
                for spec in workflow.get('inputs', []):
                    if spec['type'] == 'references' and isinstance(params['WorkflowInputs'].get(spec['name']), list):
                        params['WorkflowInputs'][spec['name']] = [replacements.get(ref, ref)
                            for ref in params['WorkflowInputs'][spec['name']]]
            if workflow != original_workflow:
                params.pop('WorkflowMethod', None)
            form['params'] = list(params.items())
            added.append((new, form))
        row = self.ui.itemList.currentRow() + 1 if current else self.ui.itemList.count()
        before = self._item_state()
        self._loading = True
        pasted_items = []
        for offset, (key, form) in enumerate(added):
            self._forms[key] = form
            pasted_items.append(self._insert_list_item(key, row + offset))
        self.ui.itemList.clearSelection()
        self.ui.itemList.setCurrentItem(pasted_items[-1], QItemSelectionModel.SelectionFlag.NoUpdate)
        for item in pasted_items:
            item.setSelected(True)
        if clipboard['cut']:
            self._item_clipboard = None
        self._loading = False
        self._show_form(self._selected_id())
        self._remember_item_edit('粘贴测试项', before)

    def delete_item(self, *, record_undo=True) -> None:
        selected = self._selected_items()
        if not selected:
            return
        before = self._item_state() if record_undo else None
        current = self._selected_id()
        if current is not None:
            self._capture_form(current)
        row = self.ui.itemList.row(selected[0])
        self._loading = True
        for item in reversed(selected):
            self.ui.itemList.takeItem(self.ui.itemList.row(item))
            del self._forms[str(item.data(Qt.ItemDataRole.UserRole))]
        self.ui.itemList.setCurrentRow(min(row, self.ui.itemList.count() - 1))
        self._loading = False
        self._show_form(self._selected_id())
        if record_undo:
            self._remember_item_edit('删除测试项', before)

    def move_item(self, direction: int) -> None:
        selected_items = self._selected_items()
        if len(selected_items) != 1 or self.ui.itemList.currentItem() is not selected_items[0]:
            return
        row = self.ui.itemList.currentRow()
        target = row + direction
        if not self._can_move_item(direction):
            return
        before = self._item_state()
        selected = self._selected_id()
        self._capture_form(selected)
        self._loading = True
        item = self.ui.itemList.takeItem(row)
        self.ui.itemList.insertItem(target, item)
        self.ui.itemList.setCurrentRow(target)
        self._loading = False
        self._show_form(selected)
        self._remember_item_edit('移动测试项', before)

    def add_parameter(self) -> None:
        if self._selected_id() is None:
            return
        selected = self.ui.stepCombo.currentData()
        is_workflow = selected == "testWorkflowSteps" or selected in self._method_entries
        allowed = set(PARAMETER_INFO) - STRUCTURED_PARAMETER_KEYS
        if selected != "testPowerConsumptionSteps":
            allowed.discard("PowerSamplePoint")
        if is_workflow:
            allowed = {"InstrumentInitialization", *SERIAL_COMMAND_KEYS}
            workflow = next((self.ui.parameterTable.cellWidget(row, 1).workflow
                for row in range(self.ui.parameterTable.rowCount())
                if self.ui.parameterTable.item(row, 0).data(Qt.ItemDataRole.UserRole) == "Workflow"), {})
            steps = workflow.get("steps", []) if isinstance(workflow, dict) else []
            # 完整结果已在流程内部判定；只有数值输出接受测试项级别的门限。
            if steps and steps[-1].get("action") == "output":
                allowed.update({"idealValue", "LimitMode", "LowerLimit", "UpperLimit"})
        present = {
            str(self.ui.parameterTable.item(row, 0).data(Qt.ItemDataRole.UserRole))
            for row in range(self.ui.parameterTable.rowCount())
        }
        choices = [
            f"{name} ({key})" for key, (name, _unit) in PARAMETER_INFO.items()
            if key in allowed and key not in present
        ]
        if not is_workflow:
            choices.append("自定义参数...")
        if not choices:
            QMessageBox.information(self, "添加参数", "当前可用参数已全部添加。测量参数请在“编辑流程”的输入参数中配置。")
            return
        prompt = "选择参数（测量参数请在流程输入中配置）" if is_workflow else "选择参数"
        choice, accepted = QInputDialog.getItem(self, "添加参数", prompt, choices, 0, False)
        if not accepted:
            return
        if choice == "自定义参数...":
            key, accepted = QInputDialog.getText(self, "自定义参数", "参数键名")
            if not accepted:
                return
            key = key.strip()
        else:
            key = choice.rsplit(" (", 1)[1][:-1]
        if not key or key in present or key in {"name", "steps", *STRUCTURED_PARAMETER_KEYS, *ITEM_OPTION_KEYS}:
            QMessageBox.warning(self, "添加参数", "参数键名为空、重复或由基本信息栏管理")
            return
        self._append_parameter(key, "")
        self.ui.parameterTable.setCurrentCell(self.ui.parameterTable.rowCount() - 1, 1)

    def delete_parameter(self) -> None:
        row = self.ui.parameterTable.currentRow()
        if row >= 0:
            self.ui.parameterTable.removeRow(row)

    @staticmethod
    def _format_value(key: str, value: object) -> object:
        if key in STRUCTURED_PARAMETER_KEYS:
            return deepcopy(value)
        if key in SERIAL_COMMAND_KEYS:
            return "\n".join(command.hex(" ").upper() for command in parse_serial_commands(value))
        if isinstance(value, list) and key in {"CalcItem", "PNOffsetsHz", "idealValue", "LowerLimit", "UpperLimit"} and not any(isinstance(member, (list, dict)) for member in value):
            return ", ".join(str(member) for member in value)
        if isinstance(value, (list, dict)):
            return yaml.safe_dump(value, allow_unicode=True, default_flow_style=True, width=4096).strip()
        return str(value) if value is not None else ""

    @staticmethod
    def _parse_value(key: str, text: object) -> object:
        if key in STRUCTURED_PARAMETER_KEYS and not isinstance(text, str):
            return deepcopy(text)
        if key in SERIAL_COMMAND_KEYS:
            return [command.hex(" ").upper() for command in parse_serial_commands(text)]
        value = text.strip()
        if key == "PowerSamplePoint":
            return value
        if key == "CalcItem":
            return [member.strip() for member in value.replace("，", ",").split(",") if member.strip()]
        if key in {"PNOffsetsHz", "idealValue", "LowerLimit", "UpperLimit", "PowerChannels"}:
            value = value.replace("，", ",")
        if key in {"PNOffsetsHz", "idealValue", "LowerLimit", "UpperLimit", "PowerChannels"} and "," in value and not value.startswith("["):
            return [yaml.safe_load(member.strip()) for member in value.split(",")]
        return yaml.safe_load(value)

    def build_config(self) -> ProjectConfig:
        current = self._selected_id()
        if current is not None:
            self._capture_form(current)
        project_name = self.ui.projectNameEdit.text().strip()
        if not project_name:
            raise ConfigurationError("项目名称不能为空")
        items: List[TestItem] = []
        for row in range(self.ui.itemList.count()):
            item_id = str(self.ui.itemList.item(row).data(Qt.ItemDataRole.UserRole))
            form = self._forms[item_id]
            name = str(form["name"]).strip()
            if not name:
                raise ConfigurationError(f"测试项 {item_id} 的显示名称不能为空")
            parameters: Dict[str, object] = {"name": name, "steps": str(form["step"])}
            for key, value in form["params"]:
                try:
                    parameters[str(key)] = self._parse_value(str(key), value)
                except yaml.YAMLError as exc:
                    raise ConfigurationError(f"测试项 {item_id} 的参数 {key} 格式不正确: {exc}") from exc
            if parameters["steps"] == "testWorkflowSteps" and "WorkflowInputs" in parameters:
                parameters["WorkflowInputs"] = parse_input_form(parameters.get("Workflow", {}), parameters["WorkflowInputs"])
            for key, selected in (
                ("DefaultSelected", bool(form["default_selected"])),
                ("PauseOnFailure", bool(form["pause_on_failure"])),
            ):
                if not selected or key in form["explicit_option_keys"]:
                    parameters[key] = selected
            parameters.update(self._power_parameters(item_id, form))
            items.append(TestItem(item_id, parameters))
        # 旧配置允许 CalcItem 使用显示名称。名称改动后将对应引用改为稳定的 ID。
        original_ids = {item.item_id for item in self._original.test_items}
        original_names = [item.name for item in self._original.test_items]
        renamed = {
            original.name: original.item_id
            for original in self._original.test_items
            if original_names.count(original.name) == 1
            and original.name not in original_ids
            and any(
                current.item_id == original.item_id and current.name != original.name
                for current in items
            )
        }
        for item in items:
            references = item.parameters.get("CalcItem")
            if isinstance(references, list):
                item.parameters["CalcItem"] = [renamed.get(reference, reference) for reference in references]
        project = ProjectInfo(
            project_name,
            self.ui.versionEdit.text().strip(),
            self.ui.descriptionEdit.text(),
            deepcopy(self._original.project.extra),
        )
        return ProjectConfig(project, items, deepcopy(self._original.extra))

    @staticmethod
    def _power_parameters(item_id, form):
        result = {}
        if form["PowerConfigEnabled"] is not None:
            result["PowerConfigEnabled"] = form["PowerConfigEnabled"]
        for key in ("PowerOn", "PowerOff"):
            control = parse_power_control(form[key], item_id, key)
            if control != PowerControl() or key in form["explicit_option_keys"]:
                result[key] = control.to_mapping()
        return result

    @staticmethod
    def _non_power_form(form):
        return {**{key: value for key, value in form.items() if key not in POWER_SETTING_KEYS},
                "explicit_option_keys": form["explicit_option_keys"].difference(POWER_SETTING_KEYS)}

    def _build_power_edit(self):
        """Use the loaded test methods directly when only the power controls changed."""
        current = self._selected_id()
        if current is not None:
            self._capture_form(current)
        project = self._original.project
        order = [str(self.ui.itemList.item(row).data(Qt.ItemDataRole.UserRole))
                 for row in range(self.ui.itemList.count())]
        if (self.ui.projectNameEdit.text().strip() != project.name
                or self.ui.versionEdit.text().strip() != project.version
                or self.ui.descriptionEdit.text() != project.description
                or order != list(self._original_forms)
                or any(self._non_power_form(self._forms[item_id]) != self._non_power_form(self._original_forms[item_id])
                       for item_id in order)):
            return None
        items = []
        for item in self._original.test_items:
            form = self._forms[item.item_id]
            original = self._original_forms[item.item_id]
            if form == original:
                items.append(item)
                continue
            power = self._power_parameters(item.item_id, form)
            before = self._power_parameters(item.item_id, original)
            parameters = dict(item.parameters)
            for key in POWER_SETTING_KEYS:
                if power.get(key) != before.get(key):
                    if key in power:
                        parameters[key] = power[key]
                    else:
                        parameters.pop(key, None)
            items.append(TestItem(item.item_id, parameters) if parameters != item.parameters else item)
        return ProjectConfig(project, items, self._original.extra)

    def save(self) -> None:
        try:
            power_edit = self._build_power_edit()
            self._on_save(power_edit if power_edit is not None else self.build_config())
        except Exception as exc:
            self.validation_feedback.setText("配置未保存：" + str(exc))
            self.validation_feedback.show()
            QMessageBox.warning(self, "配置未保存", str(exc))
            return
        self.accept()
