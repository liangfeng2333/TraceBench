"""项目配置中的流程输入表单；切换项目时保留尚未通过校验的编辑文本。"""

from copy import deepcopy

import yaml
from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QCheckBox, QComboBox, QFormLayout, QHBoxLayout, QLineEdit, QToolButton, QWidget

from autotesting.application.workflow_inputs import input_specs, parse_input_text
from autotesting.domain.models import ConfigurationError


class ChannelsInput(QWidget):
    def __init__(self, channels):
        super().__init__()
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.checkboxes = []
        for channel in (1, 2, 3):
            checkbox = QCheckBox(f"CH{channel}")
            checkbox.setChecked(channel in channels)
            layout.addWidget(checkbox)
            self.checkboxes.append(checkbox)
        layout.addStretch()

    def value(self):
        return [index for index, checkbox in enumerate(self.checkboxes, 1) if checkbox.isChecked()]


class WorkflowInputsWidget(QWidget):
    layout_changed = Signal()

    def __init__(self, values=None, parent=None):
        super().__init__(parent)
        self._values = deepcopy(values or {})
        self._specs = []
        self.editors = {}
        self.form = QFormLayout(self)
        self.form.setContentsMargins(5, 5, 5, 5)
        self._expanded = False

    def raw_overrides(self):
        values = dict(self._values)
        for spec in self._specs:
            widget = self.editors[spec["name"]]
            raw = (widget.isChecked() if isinstance(widget, QCheckBox) else widget.currentData() if isinstance(widget, QComboBox)
                   else widget.value() if isinstance(widget, ChannelsInput) else widget.text())
            try:
                value = parse_input_text(spec, raw)
            except ConfigurationError:
                values[spec["name"]] = raw
            else:
                if value == spec["default"]:
                    values.pop(spec["name"], None)
                else:
                    values[spec["name"]] = value
        return values

    def set_workflow(self, workflow, *, prune=False):
        values = self.raw_overrides()
        specs = input_specs(workflow)
        if prune:
            values = {spec["name"]: values[spec["name"]] for spec in specs if spec["name"] in values}
        while self.form.rowCount():
            self.form.removeRow(0)
        self._values = values
        self._specs = deepcopy(specs)
        self.editors = {}
        self.advanced_pane = QWidget()
        advanced_form = QFormLayout(self.advanced_pane)
        advanced_form.setContentsMargins(0, 0, 0, 0)
        for spec in self._specs:
            value = values.get(spec["name"], spec["default"])
            if spec.get("choices"):
                editor = QComboBox()
                for choice in spec["choices"]:
                    editor.addItem(choice["label"], choice["value"])
                index = editor.findData(value)
                if index < 0:
                    editor.addItem(f"无效值：{value}", value)
                    index = editor.count() - 1
                editor.setCurrentIndex(index)
            elif spec.get("control") == "channels" and isinstance(value, list) and all(type(v) is int and v in (1, 2, 3) for v in value):
                editor = ChannelsInput(value)
            elif spec["type"] == "boolean" and type(value) is bool:
                editor = QCheckBox()
                editor.setChecked(value is True)
            else:
                text = value if isinstance(value, str) else yaml.safe_dump(value, allow_unicode=True, default_flow_style=True, width=4096).replace("\n...", "").strip()
                editor = QLineEdit(text)
                editor.setPlaceholderText(str(spec["default"]))
            label = spec.get("label") or spec["name"]
            if spec.get("unit"):
                label += f"（{spec['unit']}）"
            bounds = ", ".join(f"{key}: {spec[key]}" for key in ("minimum", "maximum") if key in spec)
            editor.setToolTip(f"{spec['name']} · {spec['type']}" + (f"；{bounds}" if bounds else ""))
            editor.setObjectName("workflowInput_" + spec["name"])
            self.editors[spec["name"]] = editor
            (advanced_form if spec.get("advanced", False) else self.form).addRow(label, editor)
        if advanced_form.rowCount():
            self.advanced_toggle = QToolButton()
            self.advanced_toggle.setCheckable(True)
            self.advanced_toggle.setChecked(self._expanded)
            self.advanced_toggle.setText("高级参数")
            self.advanced_toggle.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
            self.advanced_toggle.setArrowType(Qt.ArrowType.DownArrow if self._expanded else Qt.ArrowType.RightArrow)
            self.advanced_toggle.toggled.connect(self._toggle_advanced)
            self.form.addRow(self.advanced_toggle)
            self.form.addRow(self.advanced_pane)
            self.advanced_pane.setVisible(self._expanded)
        else:
            self.advanced_pane.deleteLater()

    def _toggle_advanced(self, expanded):
        self._expanded = expanded
        self.advanced_toggle.setArrowType(Qt.ArrowType.DownArrow if expanded else Qt.ArrowType.RightArrow)
        self.advanced_pane.setVisible(expanded)
        self.form.invalidate()
        self.form.activate()
        self.updateGeometry()
        self.layout_changed.emit()
