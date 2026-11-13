"""测试项边界的多通道电源设置。"""

from PySide6.QtWidgets import QCheckBox, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QSizePolicy, QWidget

from autotesting.domain.models import PowerControl


class PowerControlWidget(QWidget):
    def __init__(self, parent=None, *, configure=False):
        super().__init__(parent)
        self.configure = configure
        self.checkboxes = []
        self.voltage_edits = []
        self.current_edits = []
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(12)
        for channel in (1, 2, 3):
            checkbox = QCheckBox(f"CH{channel}")
            self.checkboxes.append(checkbox)
            if configure:
                group = QWidget(self)
                fields = QGridLayout(group)
                fields.setContentsMargins(0, 0, 0, 0)
                fields.setHorizontalSpacing(4)
                fields.setVerticalSpacing(2)
                fields.addWidget(checkbox, 0, 0, 1, 4)
                voltage = QLineEdit("0.0")
                current = QLineEdit()
                voltage.setPlaceholderText("电压（V）")
                current.setPlaceholderText("保持")
                voltage.setToolTip(f"CH{channel} 电压（V）")
                current.setToolTip(f"CH{channel} 限流（A）；留空保持仪器原设定")
                voltage.setMaximumWidth(80)
                current.setMaximumWidth(90)
                fields.addWidget(voltage, 1, 0)
                fields.addWidget(QLabel("V"), 1, 1)
                fields.addWidget(current, 1, 2)
                fields.addWidget(QLabel("A"), 1, 3)
                fields.setColumnStretch(0, 1)
                fields.setColumnStretch(2, 1)
                layout.addWidget(group, 1)
                self.voltage_edits.append(voltage)
                self.current_edits.append(current)
                checkbox.toggled.connect(voltage.setEnabled)
                checkbox.toggled.connect(current.setEnabled)
            else:
                layout.addWidget(checkbox)
        if not configure:
            layout.addStretch()
        self.set_control(PowerControl().to_mapping())

    def set_control(self, control):
        channels = control.get("Channels", [control])
        selected = {entry.get("Channel", 1): entry for entry in channels}
        self._channel_values = selected
        for index, checkbox in enumerate(self.checkboxes):
            entry = selected.get(index + 1, {})
            checkbox.setChecked(index + 1 in selected)
            if self.configure:
                self.voltage_edits[index].setText(str(entry.get("Voltage", 0.0)))
                current = entry.get("Current")
                self.current_edits[index].setText(str(current) if current is not None else "")
                self.voltage_edits[index].setEnabled(checkbox.isChecked())
                self.current_edits[index].setEnabled(checkbox.isChecked())

    def raw_control(self, enabled):
        channels = []
        for index, checkbox in enumerate(self.checkboxes):
            if checkbox.isChecked():
                entry = {"Channel": index + 1, "Voltage": 0.0}
                if self.configure:
                    entry["Voltage"] = self.voltage_edits[index].text()
                    entry["Current"] = self.current_edits[index].text()
                else:
                    original = self._channel_values.get(index + 1, {})
                    entry["Voltage"] = original.get("Voltage", 0.0)
                    if original.get("Current") is not None:
                        entry["Current"] = original["Current"]
                channels.append(entry)
        if len(channels) == 1:
            return {"Enabled": enabled, **channels[0]}
        return {"Enabled": enabled, "Channels": channels}
