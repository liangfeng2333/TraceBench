"""项目配置中的流程输入表单；切换项目时保留尚未通过校验的编辑文本。"""

from copy import deepcopy

import yaml
from PySide6.QtCore import QEvent, Qt, Signal
from PySide6.QtWidgets import QCheckBox, QComboBox, QFormLayout, QHBoxLayout, QLineEdit, QToolButton, QWidget, QListWidget, QListWidgetItem, QVBoxLayout

from autotesting.application.workflow_inputs import input_specs, parse_input_text
from autotesting.domain.models import ConfigurationError, POWER_SAMPLE_CHANNELS
from autotesting.presentation.windows.workflow_controls import TableEditor
from autotesting.presentation.windows.combo_wheel_guard import ScrollSafeComboBox


class ChannelsInput(QWidget):
    def __init__(self, channels, parent=None):
        super().__init__(parent)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.checkboxes = []
        for channel, label in POWER_SAMPLE_CHANNELS.items():
            checkbox = QCheckBox(label)
            checkbox.setObjectName(f"powerChannel{channel}CheckBox")
            checkbox.setChecked(channel in channels)
            layout.addWidget(checkbox)
            self.checkboxes.append(checkbox)
        layout.addStretch()

    def value(self):
        return [channel for channel, checkbox in zip(POWER_SAMPLE_CHANNELS, self.checkboxes) if checkbox.isChecked()]


class ReferencesInput(QWidget):
    def __init__(self,values,references):
        super().__init__();layout=QVBoxLayout(self);layout.setContentsMargins(0,0,0,0)
        self.list=QListWidget();self.list.setMaximumHeight(140);layout.addWidget(self.list)
        options=dict(references)
        for key in values:options.setdefault(key,key)
        for key,title in options.items():
            item=QListWidgetItem(title);item.setData(Qt.ItemDataRole.UserRole,key)
            item.setFlags(item.flags()|Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(Qt.CheckState.Checked if key in values else Qt.CheckState.Unchecked)
            self.list.addItem(item)
    def value(self):
        return [self.list.item(i).data(Qt.ItemDataRole.UserRole) for i in range(self.list.count()) if self.list.item(i).checkState()==Qt.CheckState.Checked]


class ThresholdInput(QWidget):
    def __init__(self,value):
        super().__init__();layout=QHBoxLayout(self);layout.setContentsMargins(0,0,0,0)
        self.lower=QLineEdit();self.upper=QLineEdit();self.lower.setPlaceholderText('下限');self.upper.setPlaceholderText('上限')
        pair=isinstance(value,list) and len(value)==2
        self.lower.setText(str(value[0] if pair else value));self.upper.setText(str(value[1] if pair else value))
        layout.addWidget(self.lower);layout.addWidget(self.upper);self.mode='inside' if pair else 'minimum';self.set_mode(self.mode)
    def set_mode(self,mode):
        self.mode=mode;self.lower.setVisible(mode in {'minimum','inside','outside'});self.upper.setVisible(mode in {'maximum','inside','outside'})
    def value(self):
        def read(edit):
            try:return float(edit.text())
            except ValueError:return edit.text()
        return [read(self.lower),read(self.upper)] if self.mode in {'inside','outside'} else read(self.lower if self.mode=='minimum' else self.upper)
    def text(self):return str(self.value())
    def setText(self,text):
        self.lower.setText(text);self.upper.setText(text)


class WorkflowInputsWidget(QWidget):
    layout_changed = Signal()

    def __init__(self, values=None, parent=None, references=()):
        super().__init__(parent)
        self._values = deepcopy(values or {})
        self._specs = []
        self.editors = {}
        self.form = QFormLayout(self)
        self.form.setContentsMargins(5, 5, 5, 5)
        self._expanded = False
        self.references = list(references)

    def raw_overrides(self):
        values = dict(self._values)
        for spec in self._specs:
            widget = self.editors[spec["name"]]
            raw = (widget.isChecked() if isinstance(widget, QCheckBox) else widget.currentData() if isinstance(widget, QComboBox)
                   else widget.raw_value() if isinstance(widget, TableEditor)
                   else widget.value() if isinstance(widget, (ChannelsInput,ReferencesInput,ThresholdInput)) else widget.text())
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
            if spec["type"] == "references" and isinstance(value,list):
                editor = ReferencesInput(value,self.references)
            elif spec["name"] == "idealValue" and not spec.get("choices") and (type(value) in (int,float) or isinstance(value,list) and len(value)==2 and all(type(v) in (int,float) for v in value)):
                editor = ThresholdInput(value)
            elif spec["type"] == "table":
                editor = TableEditor(spec, value if isinstance(value, list) else [])
                editor.changed.connect(self.layout_changed.emit)
            elif spec.get("choices"):
                editor = ScrollSafeComboBox()
                for choice in spec["choices"]:
                    editor.addItem(choice["label"], choice["value"])
                index = editor.findData(value)
                if index < 0:
                    editor.addItem(f"无效值：{value}", value)
                    index = editor.count() - 1
                editor.setCurrentIndex(index)
            elif spec.get("control") == "channels" and isinstance(value, list) and all(
                    type(v) is int and v in POWER_SAMPLE_CHANNELS for v in value):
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
        if isinstance(self.editors.get("idealValue"),ThresholdInput) and isinstance(self.editors.get("LimitMode"),QComboBox):
            mode=self.editors["LimitMode"];target=self.editors["idealValue"]
            target.set_mode(mode.currentData())
            mode.currentIndexChanged.connect(lambda *_:target.set_mode(mode.currentData()))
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
        self.form.invalidate()
        self.updateGeometry()
        self.layout_changed.emit()

    def event(self, event):
        result = super().event(event)
        if event.type() == QEvent.Type.LayoutRequest:
            # 已显示的表格中新增控件要等布局完成后，才能得到完整表单高度。
            self.layout_changed.emit()
        return result

    def _toggle_advanced(self, expanded):
        self._expanded = expanded
        self.advanced_toggle.setArrowType(Qt.ArrowType.DownArrow if expanded else Qt.ArrowType.RightArrow)
        self.advanced_pane.setVisible(expanded)
        self.form.invalidate()
        self.form.activate()
        self.updateGeometry()
        self.layout_changed.emit()
