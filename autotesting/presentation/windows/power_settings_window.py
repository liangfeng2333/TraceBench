"""单项电源设置和当前项目的批量编辑。"""

from copy import deepcopy

from PySide6.QtWidgets import (
    QAbstractItemView, QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFormLayout,
    QHBoxLayout, QHeaderView, QLabel, QLineEdit, QMessageBox, QPushButton, QTableWidget,
    QTableWidgetItem, QVBoxLayout,
)

from autotesting.domain.models import (
    ConfigurationError, POWER_CONTROL_CHANNELS, POWER_MODES, POWER_SETTING_KEYS,
    PARALLEL_POWER_CHANNEL, PowerControl, TestItem,
    validate_power_settings,
)
from autotesting.presentation.windows.power_control_widget import PowerControlWidget


def parse_power_control(raw, item_id, key):
    control = deepcopy(raw)
    for entry in control.get("Channels", [control]):
        for field, label in (("Voltage", "电压"), ("Current", "限流")):
            value = entry.get(field, 0.0 if field == "Voltage" else None)
            if field == "Current" and (value is None or isinstance(value, str) and not value.strip()):
                entry.pop(field, None)
                continue
            try:
                entry[field] = float(value)
            except (TypeError, ValueError) as exc:
                channel = POWER_CONTROL_CHANNELS.get(entry.get("Channel", 1), "未知通道")
                raise ConfigurationError(f"测试项 {item_id} 的 {key} {channel} {label}必须为数值") from exc
    try:
        return PowerControl.from_mapping(control)
    except ConfigurationError as exc:
        raise ConfigurationError(f"测试项 {item_id} 的 {key}: {exc}") from exc


class PowerSettingsDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("电源配置")
        self.item_id = ""
        form = QFormLayout()
        self.mode = QComboBox()
        for value, label in POWER_MODES.items():
            self.mode.addItem(label, value)
        self.mode.setToolTip(
            "自动模式下，CH1、CH2 同电压或选择 PARA 时，DP832 使用同步跟踪，UDP3305S-E 使用并联。\n"
            "并联会合并两路限流，请确认接线。两路需独立供电时请选择独立模式。"
        )
        form.addRow("测试前模式", self.mode)
        self.on_enabled = QCheckBox("测试前开启")
        self.off_enabled = QCheckBox("测试后关闭")
        self.on = PowerControlWidget(configure=True)
        self.off = PowerControlWidget()
        form.addRow(self.on_enabled, self.on)
        form.addRow(self.off_enabled, self.off)
        self.mode.activated.connect(self._select_mode_channels)
        self.on.voltage_edits[0].textChanged.connect(self._mirror_tracking_voltage)
        self.buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(self.buttons)

    def _select_mode_channels(self):
        mode = self.mode.currentData()
        if mode == "parallel":
            self.on.checkboxes[0].setChecked(False)
            self.on.checkboxes[1].setChecked(False)
            self.on.checkboxes[3].setChecked(True)
        elif mode in {"independent", "track"}:
            self.on.checkboxes[3].setChecked(False)
            if mode == "track":
                self.on.checkboxes[0].setChecked(True)
                self.on.checkboxes[1].setChecked(True)
        self._update_mode_controls()

    def _mirror_tracking_voltage(self):
        if self.mode.currentData() == "track":
            self.on.voltage_edits[1].setText(self.on.voltage_edits[0].text())

    def _update_mode_controls(self):
        mode = self.mode.currentData()
        self.on.checkboxes[0].setEnabled(mode not in {"track", "parallel"})
        self.on.checkboxes[1].setEnabled(mode not in {"track", "parallel"})
        self.on.checkboxes[3].setEnabled(not mode)
        self.on.voltage_edits[1].setReadOnly(mode == "track")
        self._mirror_tracking_voltage()

    def set_controls(self, item_id, on, off):
        self.item_id = item_id
        self.on_enabled.setChecked(on["Enabled"])
        self.off_enabled.setChecked(off["Enabled"])
        self.mode.setCurrentIndex(self.mode.findData(""))
        self.on.set_control(on)
        self.off.set_control(off)
        self.mode.setCurrentIndex(self.mode.findData(on.get("Mode", "")))
        self._update_mode_controls()

    def raw_controls(self):
        on = self.on.raw_control(self.on_enabled.isChecked())
        if self.mode.currentData():
            on["Mode"] = self.mode.currentData()
        return {"PowerOn": on, "PowerOff": self.off.raw_control(self.off_enabled.isChecked())}

    def accept(self):
        try:
            values = {key: parse_power_control(raw, self.item_id, key).to_mapping()
                      for key, raw in self.raw_controls().items()}
            validate_power_settings(values)
        except ConfigurationError as exc:
            QMessageBox.warning(self, "电源配置有误", str(exc))
            return
        super().accept()


class BatchPowerSettingsDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("批量修改电源字段")
        form = QFormLayout(self)
        self.phase = QComboBox()
        self.phase.addItem("测试前", "PowerOn")
        self.phase.addItem("测试后", "PowerOff")
        form.addRow("执行阶段", self.phase)
        self.channel = QComboBox()
        for channel, label in POWER_CONTROL_CHANNELS.items():
            self.channel.addItem(label, channel)
        form.addRow("通道", self.channel)
        self.action = QComboBox()
        self.action.addItem("保持各项设置", None)
        self.action.addItem("启用动作", True)
        self.action.addItem("停用动作", False)
        form.addRow("阶段开关", self.action)
        self.membership = QComboBox()
        self.membership.addItem("保持各项设置", None)
        self.membership.addItem("加入通道", True)
        self.membership.addItem("移除通道", False)
        form.addRow("所选通道", self.membership)
        self.edit_voltage = QCheckBox("修改电压（V）")
        self.edit_current = QCheckBox("修改限流（A）")
        self.voltage = QLineEdit()
        self.current = QLineEdit()
        self.current.setPlaceholderText("留空使用仪器原限流")
        for choice, field in ((self.edit_voltage, self.voltage), (self.edit_current, self.current)):
            field.setEnabled(False)
            choice.toggled.connect(field.setEnabled)
            form.addRow(choice, field)
        self.phase.currentIndexChanged.connect(self._update_phase)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        form.addRow(buttons)

    def _update_phase(self):
        before = self.phase.currentData() == "PowerOn"
        for choice in (self.edit_voltage, self.edit_current):
            if not before:
                choice.setChecked(False)
            choice.setEnabled(before)

    def update_item(self, item):
        key = self.phase.currentData()
        control = (item.power_on if key == "PowerOn" else item.power_off)
        channel = self.channel.currentData()
        action, membership = self.action.currentData(), self.membership.currentData()
        edit_voltage, edit_current = self.edit_voltage.isChecked(), self.edit_current.isChecked()
        if action is None and membership is None and not (edit_voltage or edit_current):
            return item
        selected = {entry.channel: {k: v for k, v in entry.to_mapping().items() if k not in {"Enabled", "Mode"}}
                    for entry in control.channel_controls}
        enabled = control.enabled if action is None else action
        if membership is False:
            selected.pop(channel, None)
        elif membership and channel not in selected:
            if key == "PowerOn" and not edit_voltage:
                raise ConfigurationError(f"测试项 {item.item_id} 新增测前通道时需要填写电压")
            selected[channel] = {"Channel": channel, "Voltage": 0.0}
        if edit_voltage or edit_current:
            if channel not in selected:
                raise ConfigurationError(f"测试项 {item.item_id} 尚未配置 {POWER_CONTROL_CHANNELS[channel]}")
            if edit_voltage:
                selected[channel]["Voltage"] = self.voltage.text()
                if control.mode == "track" and channel in {1, 2} and 3 - channel in selected:
                    selected[3 - channel]["Voltage"] = self.voltage.text()
            if edit_current:
                selected[channel]["Current"] = self.current.text()
        raw = {"Enabled": enabled}
        if control.mode:
            raw["Mode"] = control.mode
        if len(selected) == 1:
            raw.update(next(iter(selected.values())))
        elif selected or enabled:
            raw["Channels"] = list(selected.values())
        result = parse_power_control(raw, item.item_id, key)
        return item if result == control else TestItem(item.item_id, {**item.parameters, key: result.to_mapping()})


class ProjectPowerSettingsDialog(QDialog):
    def __init__(self, config, on_save, parent=None):
        super().__init__(parent)
        self.setWindowTitle(f"电源配置 · {config.project.name}")
        self.resize(950, 440)
        self._original = {item.item_id: item for item in config.test_items if item.power_config_enabled}
        self._items = dict(self._original)
        self._on_save = on_save
        self.table = QTableWidget(len(self._items), 5)
        self.table.setHorizontalHeaderLabels(["编号", "测试项", "测试前模式", "测试前开启（V / A）", "测试后关闭"])
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        self.table.doubleClicked.connect(self._edit_item)
        self.table.itemSelectionChanged.connect(self._update_buttons)
        self.edit_button = QPushButton("编辑单项…")
        self.edit_button.clicked.connect(self._edit_item)
        self.batch_button = QPushButton("批量修改字段…")
        self.batch_button.clicked.connect(self._edit_batch)
        toolbar = QHBoxLayout()
        toolbar.addWidget(self.edit_button)
        toolbar.addWidget(self.batch_button)
        toolbar.addStretch()
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Save).setText("确认")
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("取消")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        layout.addLayout(toolbar)
        if not self._items:
            layout.addWidget(QLabel("当前项目没有启用电源配置的测试项。"))
        layout.addWidget(self.table)
        layout.addWidget(buttons)
        for row, item in enumerate(self._items.values()):
            self._show_row(row, item)
        self._update_buttons()

    def _show_row(self, row, item):
        on, off = item.power_on, item.power_off
        before = "；".join(f"{POWER_CONTROL_CHANNELS[c.channel]} {c.voltage:g} V / " +
                           (f"{c.current:g} A" if c.current is not None else "保持") for c in on.channel_controls)
        after = "、".join(POWER_CONTROL_CHANNELS[c.channel] for c in off.channel_controls)
        mode = on.mode or ("parallel" if any(c.channel == PARALLEL_POWER_CHANNEL for c in on.channel_controls) else "")
        for column, text in enumerate((item.item_id, item.name, POWER_MODES[mode],
                                       before if on.enabled else "停用", after if off.enabled else "停用")):
            cell = QTableWidgetItem(text)
            cell.setToolTip(text)
            self.table.setItem(row, column, cell)

    def _selected_rows(self):
        return sorted(index.row() for index in self.table.selectionModel().selectedRows())

    def _update_buttons(self):
        count = len(self._selected_rows())
        self.edit_button.setEnabled(count == 1)
        self.batch_button.setEnabled(count > 0)

    def _edit_item(self):
        rows = self._selected_rows()
        if len(rows) != 1:
            return
        row = rows[0]
        item_id = self.table.item(row, 0).text()
        item = self._items[item_id]
        dialog = PowerSettingsDialog(self)
        dialog.set_controls(item_id, item.power_on.to_mapping(), item.power_off.to_mapping())
        if dialog.exec() == QDialog.DialogCode.Accepted:
            parameters = dict(item.parameters)
            for key, raw in dialog.raw_controls().items():
                control = parse_power_control(raw, item_id, key)
                if control != (item.power_on if key == "PowerOn" else item.power_off):
                    parameters[key] = control.to_mapping()
            # Legacy items derive their participation from the original action switches.
            if parameters != item.parameters:
                parameters["PowerConfigEnabled"] = True
                self._items[item_id] = TestItem(item_id, parameters)
                self._show_row(row, self._items[item_id])

    def _edit_batch(self):
        rows = self._selected_rows()
        dialog = BatchPowerSettingsDialog(self)
        while dialog.exec() == QDialog.DialogCode.Accepted:
            try:
                updated = {}
                for row in rows:
                    item = self._items[self.table.item(row, 0).text()]
                    result = dialog.update_item(item)
                    if result != item:
                        result = TestItem(item.item_id, {**result.parameters, "PowerConfigEnabled": True})
                    updated[row] = result
            except ConfigurationError as exc:
                QMessageBox.warning(self, "批量配置有误", str(exc))
                continue
            for row, item in updated.items():
                self._items[item.item_id] = item
                self._show_row(row, item)
            break

    def accept(self):
        changes = {item_id: {key: item.parameters[key] for key in POWER_SETTING_KEYS
                             if key in item.parameters and item.parameters[key] != self._original[item_id].parameters.get(key)}
                   for item_id, item in self._items.items() if item != self._original[item_id]}
        try:
            self._on_save(changes)
        except Exception as exc:
            QMessageBox.warning(self, "电源配置未保存", str(exc))
            return
        super().accept()
