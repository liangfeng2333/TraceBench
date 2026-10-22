"""基于 Qt Designer 表单编辑当前项目配置。"""

from copy import deepcopy
from typing import Callable, Dict, List, Optional, Sequence, Tuple

import yaml
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
    QDialog,
    QComboBox,
    QCheckBox,
    QHBoxLayout,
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
from autotesting.application.workflow_inputs import parse_input_form
from autotesting.presentation.windows.workflow_editor_window import WorkflowEditorDialog
from autotesting.presentation.windows.workflow_inputs_widget import WorkflowInputsWidget
from autotesting.application.workflow_modules import MODULES
from autotesting.domain.models import (
    ConfigurationError, PowerControl, ProjectConfig, ProjectInfo, TestItem,
    SERIAL_COMMAND_KEYS, parse_serial_commands,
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
    "PNOffsetsHz": ("相噪偏移频率", "Hz，逗号分隔"),
    "CarrierSearchTime": ("载波搜索等待", "秒"),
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

ITEM_OPTION_KEYS = {"DefaultSelected", "PauseOnFailure", "PowerOn", "PowerOff"}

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


class PowerChannelSelector(QWidget):
    """直接勾选一个或多个统计通道。"""

    def __init__(self, channels, parent=None) -> None:
        super().__init__(parent)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(4, 0, 4, 0)
        self.checkboxes = []
        for channel in (1, 2, 3):
            checkbox = QCheckBox(f"CH{channel}", self)
            checkbox.setObjectName(f"powerChannel{channel}CheckBox")
            checkbox.setChecked(channel in channels)
            layout.addWidget(checkbox)
            self.checkboxes.append(checkbox)
        layout.addStretch()

    def selected_channels(self) -> List[int]:
        return [channel for channel, checkbox in enumerate(self.checkboxes, start=1) if checkbox.isChecked()]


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
        self._original = config
        self._on_save = on_save
        self._loading = False
        self.method_library = method_library or TestMethodLibrary()
        self._method_entries = {}
        self._forms: Dict[str, Dict[str, object]] = {}
        for prefix in ("powerOn", "powerOff"):
            combo = getattr(self.ui, f"{prefix}ChannelCombo")
            for channel in range(1, 4):
                combo.addItem(f"CH{channel}", channel)
        self.ui.pathLabel.setText(str(source_path))
        self.ui.pathLabel.setToolTip(str(source_path))
        self.ui.projectNameEdit.setText(config.project.name)
        self.ui.versionEdit.setText(config.project.version)
        self.ui.descriptionEdit.setText(config.project.description)
        self.ui.editorSplitter.setSizes([260, 720])
        header = self.ui.parameterTable.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        self.ui.parameterTable.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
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
                "name": item.name,
                "step": item.step,
                "default_selected": item.default_selected,
                "pause_on_failure": item.pause_on_failure,
                "PowerOn": item.power_on.to_mapping(),
                "PowerOff": item.power_off.to_mapping(),
                "explicit_option_keys": ITEM_OPTION_KEYS.intersection(item.parameters),
                "params": [
                    (key, self._format_value(key, value))
                    for key, value in item.parameters.items()
                    if key not in {"name", "steps", *ITEM_OPTION_KEYS}
                ],
            }
            self._insert_list_item(item.item_id)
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

    def _insert_list_item(self, item_id: str, row: Optional[int] = None) -> None:
        label = self._forms[item_id]["name"]
        item = QListWidgetItem(f"{label} [{item_id}]")
        item.setData(Qt.ItemDataRole.UserRole, item_id)
        if row is None:
            self.ui.itemList.addItem(item)
        else:
            self.ui.itemList.insertItem(row, item)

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

    def _capture_form(self, item_id: str) -> None:
        form = self._forms[item_id]
        form["name"] = self.ui.itemNameEdit.text()
        selected = self.ui.stepCombo.currentData()
        form["step"] = "testWorkflowSteps" if selected in self._method_entries else selected
        form["default_selected"] = self.ui.defaultSelectedCheckBox.isChecked()
        form["pause_on_failure"] = self.ui.pauseOnFailureCheckBox.isChecked()
        for key, prefix in (("PowerOn", "powerOn"), ("PowerOff", "powerOff")):
            form[key] = {
                "Enabled": getattr(self.ui, f"{prefix}CheckBox").isChecked(),
                "Channel": getattr(self.ui, f"{prefix}ChannelCombo").currentData(),
                "Voltage": getattr(self.ui, f"{prefix}VoltageEdit").text(),
            }
        form["params"] = [
            (
                str(self.ui.parameterTable.item(row, 0).data(Qt.ItemDataRole.UserRole)),
                self._parameter_value(row),
            )
            for row in range(self.ui.parameterTable.rowCount())
        ]

    def _show_form(self, item_id: Optional[str]) -> None:
        self._loading = True
        enabled = item_id is not None
        self.ui.itemGroup.setEnabled(enabled)
        self.ui.parameterTable.setEnabled(enabled)
        self.ui.addParameterButton.setEnabled(enabled)
        self.ui.deleteParameterButton.setEnabled(enabled)
        self.ui.copyItemButton.setEnabled(enabled)
        self.ui.deleteItemButton.setEnabled(enabled)
        self.ui.moveUpButton.setEnabled(enabled and self.ui.itemList.currentRow() > 0)
        self.ui.moveDownButton.setEnabled(enabled and self.ui.itemList.currentRow() < self.ui.itemList.count() - 1)
        self.ui.itemIdEdit.setText(item_id or "")
        form = self._forms.get(item_id) if item_id else None
        self.ui.itemNameEdit.setText(str(form["name"]) if form else "")
        self.ui.defaultSelectedCheckBox.setChecked(bool(form["default_selected"]) if form else True)
        self.ui.pauseOnFailureCheckBox.setChecked(bool(form["pause_on_failure"]) if form else True)
        for key, prefix in (("PowerOn", "powerOn"), ("PowerOff", "powerOff")):
            control = form[key] if form else PowerControl().to_mapping()
            getattr(self.ui, f"{prefix}CheckBox").setChecked(control["Enabled"])
            combo = getattr(self.ui, f"{prefix}ChannelCombo")
            combo.setCurrentIndex(combo.findData(control["Channel"]))
            getattr(self.ui, f"{prefix}VoltageEdit").setText(str(control["Voltage"]))
        if form:
            step = str(form["step"])
            reference = next((yaml.safe_load(value) for key, value in form["params"] if key == "WorkflowMethod"), None)
            if step == "testWorkflowSteps" and reference:
                method_key = self._method_key(reference)
                if method_key not in self._method_entries:
                    workflow = next((yaml.safe_load(value) for key, value in form["params"] if key == "Workflow"), None)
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
                self._append_parameter(str(key), str(value))
            self._sync_workflow_inputs()
        self.ui.editWorkflowButton.setVisible(bool(form) and form["step"] == "testWorkflowSteps")
        self._loading = False

    def _append_parameter(self, key: str, value: str) -> None:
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
            button.workflow = yaml.safe_load(value) if value.strip() else empty_workflow()
            self._update_workflow_button(button)
            button.clicked.connect(lambda _checked=False, target=button: self.edit_workflow(target))
            self.ui.parameterTable.setCellWidget(row, 1, button)
        elif key == "WorkflowInputs":
            widget = WorkflowInputsWidget(yaml.safe_load(value) if value.strip() else {}, self.ui.parameterTable,
                references=[(key,form.get("name",key)) for key,form in self._forms.items() if key!=self._selected_id()])
            widget.layout_changed.connect(lambda target=widget: self._resize_inputs_row(target))
            self.ui.parameterTable.setCellWidget(row, 1, widget)
        elif key == "WorkflowMethod":
            reference = yaml.safe_load(value)
            widget = QLabel(f"{reference['name']} · v{reference['version']}")
            widget.method_reference = reference
            self.ui.parameterTable.setCellWidget(row, 1, widget)
        elif key == "InstrumentInitialization":
            combo = QComboBox()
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
            combo = QComboBox(self.ui.parameterTable)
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

    def _parameter_value(self, row: int) -> str:
        widget = self.ui.parameterTable.cellWidget(row, 1)
        if hasattr(widget, "method_reference"):
            return yaml.safe_dump(widget.method_reference, allow_unicode=True)
        if isinstance(widget, QPushButton) and hasattr(widget, "workflow"):
            return yaml.safe_dump(widget.workflow, allow_unicode=True, default_flow_style=True, width=4096)
        if isinstance(widget, WorkflowInputsWidget):
            return yaml.safe_dump(widget.raw_overrides(), allow_unicode=True, default_flow_style=True, width=4096)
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
        dialog = WorkflowEditorDialog(button.workflow if isinstance(button.workflow, dict) else None, self,
            method_library=self.method_library, method_id=reference["id"] if reference and any(entry["id"] == reference["id"] for entry in self.method_library.entries()) else None,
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
            self._reload_methods()
            if reference:
                self._append_parameter("WorkflowMethod", yaml.safe_dump(reference, allow_unicode=True))
            index = self.ui.stepCombo.findData(self._method_key(reference) if reference else "testWorkflowSteps")
            self.ui.stepCombo.setCurrentIndex(index)
            self._loading = False
            self._sync_workflow_inputs(prune=True)

    @staticmethod
    def _method_key(entry):
        return f"method:{entry['id']}:{entry['version']}"

    def _reload_methods(self):
        for entry in self.method_library.entries():
            key = self._method_key(entry)
            self._method_entries[key] = entry
            if self.ui.stepCombo.findData(key) < 0:
                self.ui.stepCombo.addItem(f"{entry['name']} · v{entry['version']}（方法库）", key)

    def apply_method(self, entry):
        """应用固定版本快照，实际参数仍由当前测试项单独保存。"""
        retained = [(str(self.ui.parameterTable.item(row, 0).data(Qt.ItemDataRole.UserRole)), self._parameter_value(row))
                    for row in range(self.ui.parameterTable.rowCount())
                    if self.ui.parameterTable.item(row, 0).data(Qt.ItemDataRole.UserRole) in SERIAL_COMMAND_KEYS]
        old_inputs = next((self.ui.parameterTable.cellWidget(row, 1).raw_overrides() for row in range(self.ui.parameterTable.rowCount())
                           if isinstance(self.ui.parameterTable.cellWidget(row, 1), WorkflowInputsWidget)), {})
        self.ui.parameterTable.setRowCount(0)
        for key, value in retained:
            self._append_parameter(key, value)
        self._append_parameter("Workflow", self._format_value("Workflow", entry["workflow"]))
        self._append_parameter("WorkflowMethod", yaml.safe_dump(self.method_library.reference(entry), allow_unicode=True))
        self._append_parameter("WorkflowInputs", yaml.safe_dump(old_inputs, allow_unicode=True))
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
            self.ui.parameterTable.setRowHeight(input_row, max(38, widget.sizeHint().height() + 8))

    def _resize_inputs_row(self, widget):
        for row in range(self.ui.parameterTable.rowCount()):
            if self.ui.parameterTable.cellWidget(row, 1) is widget:
                self.ui.parameterTable.setRowHeight(row, max(38, widget.sizeHint().height() + 8))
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
        self.ui.itemList.currentItem().setText(f"{value} [{self._selected_id()}]")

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
                if key not in NEW_ITEM_PARAMETERS[step] and not self._parameter_value(row).strip():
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
            "explicit_option_keys": set(),
            "params": [(key, "") for key in NEW_ITEM_PARAMETERS.get(step, ())],
        }
        self._insert_list_item(item_id)
        self.ui.itemList.setCurrentRow(self.ui.itemList.count() - 1)
        if entry:
            self.ui.stepCombo.setCurrentIndex(self.ui.stepCombo.findData(self._method_key(entry)))

    def copy_item(self) -> None:
        selected = self._selected_id()
        if selected is None:
            return
        item_id = self._ask_id("复制测试项")
        if item_id is None:
            return
        self._capture_form(selected)
        self._forms[item_id] = deepcopy(self._forms[selected])
        self._forms[item_id]["name"] = f"{self._forms[selected]['name']} 副本"
        row = self.ui.itemList.currentRow() + 1
        self._insert_list_item(item_id, row)
        self.ui.itemList.setCurrentRow(row)

    def delete_item(self) -> None:
        selected = self._selected_id()
        if selected is None:
            return
        row = self.ui.itemList.currentRow()
        self._loading = True
        self.ui.itemList.takeItem(row)
        del self._forms[selected]
        self._loading = False
        self.ui.itemList.setCurrentRow(min(row, self.ui.itemList.count() - 1))
        self._show_form(self._selected_id())

    def move_item(self, direction: int) -> None:
        row = self.ui.itemList.currentRow()
        target = row + direction
        if not 0 <= target < self.ui.itemList.count():
            return
        selected = self._selected_id()
        self._capture_form(selected)
        self._loading = True
        item = self.ui.itemList.takeItem(row)
        self.ui.itemList.insertItem(target, item)
        self.ui.itemList.setCurrentRow(target)
        self._loading = False
        self._show_form(selected)

    def add_parameter(self) -> None:
        if self._selected_id() is None:
            return
        present = {
            str(self.ui.parameterTable.item(row, 0).data(Qt.ItemDataRole.UserRole))
            for row in range(self.ui.parameterTable.rowCount())
        }
        choices = [
            f"{name} ({key})" for key, (name, _unit) in PARAMETER_INFO.items()
            if key not in present and key != "WorkflowMethod"
        ] + ["自定义参数..."]
        choice, accepted = QInputDialog.getItem(self, "添加参数", "选择参数", choices, 0, False)
        if not accepted:
            return
        if choice == "自定义参数...":
            key, accepted = QInputDialog.getText(self, "自定义参数", "参数键名")
            if not accepted:
                return
            key = key.strip()
        else:
            key = choice.rsplit(" (", 1)[1][:-1]
        if not key or key in present or key in {"name", "steps", "WorkflowMethod", *ITEM_OPTION_KEYS}:
            QMessageBox.warning(self, "添加参数", "参数键名为空、重复或由基本信息栏管理")
            return
        self._append_parameter(key, "")
        self.ui.parameterTable.setCurrentCell(self.ui.parameterTable.rowCount() - 1, 1)

    def delete_parameter(self) -> None:
        row = self.ui.parameterTable.currentRow()
        if row >= 0:
            self.ui.parameterTable.removeRow(row)

    @staticmethod
    def _format_value(key: str, value: object) -> str:
        if key in SERIAL_COMMAND_KEYS:
            return "\n".join(command.hex(" ").upper() for command in parse_serial_commands(value))
        if isinstance(value, list) and key in {"CalcItem", "PNOffsetsHz", "idealValue", "LowerLimit", "UpperLimit"} and not any(isinstance(member, (list, dict)) for member in value):
            return ", ".join(str(member) for member in value)
        if isinstance(value, (list, dict)):
            return yaml.safe_dump(value, allow_unicode=True, default_flow_style=True, width=4096).strip()
        return str(value) if value is not None else ""

    @staticmethod
    def _parse_value(key: str, text: str) -> object:
        if key in SERIAL_COMMAND_KEYS:
            return [command.hex(" ").upper() for command in parse_serial_commands(text)]
        value = text.strip()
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
                    parameters[str(key)] = self._parse_value(str(key), str(value))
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
            for key in ("PowerOn", "PowerOff"):
                control = dict(form[key])
                try:
                    control["Voltage"] = float(control["Voltage"])
                except (TypeError, ValueError) as exc:
                    raise ConfigurationError(f"测试项 {item_id} 的 {key} 电压必须为数值（V）") from exc
                parsed = PowerControl.from_mapping(control)
                if parsed != PowerControl() or key in form["explicit_option_keys"]:
                    parameters[key] = parsed.to_mapping()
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

    def save(self) -> None:
        try:
            self._on_save(self.build_config())
        except Exception as exc:
            QMessageBox.warning(self, "配置未保存", str(exc))
            return
        self.accept()
