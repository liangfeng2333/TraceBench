"""流程中的串口帧配置和离线预览。"""

import ast
from copy import deepcopy

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox, QDialog, QDialogButtonBox, QFormLayout, QGroupBox, QHBoxLayout, QLabel,
    QLineEdit, QPlainTextEdit, QPushButton, QScrollArea, QSpinBox, QVBoxLayout, QWidget,
)

from autotesting.application.workflow_expressions import Expression, require_type, value_type
from autotesting.application.workflow_serial_frame import BYTE_ORDERS, CRC_PRESETS, FIELD_TYPES, compile_frame, template_parts
from autotesting.domain.models import ConfigurationError
from autotesting.presentation.windows.combo_wheel_guard import ScrollSafeComboBox
from autotesting.presentation.windows.workflow_controls import ValueEditor


def _choices(options, value):
    combo = ScrollSafeComboBox()
    for label, data in options:
        combo.addItem(label, data)
    combo.setCurrentIndex(max(0, combo.findData(value)))
    return combo


def _number(minimum, maximum, value):
    editor = QSpinBox()
    editor.setRange(minimum, maximum)
    if type(value) is int:
        editor.setValue(value)
    return editor


class _FieldEditor(QGroupBox):
    def __init__(self, name, rule, symbols, labels, inputs):
        super().__init__(f"{{{name}}}")
        default_kind = "length" if name == "帧长" else "crc" if name.upper() == "CRC" else "value"
        self.kind = _choices(FIELD_TYPES, rule.get("kind", default_kind))
        self.order = _choices(BYTE_ORDERS, rule.get("byteorder", "little"))
        self.width = _number(1, 8, rule.get("width", 1))
        self.signed = QCheckBox("有符号整数")
        self.signed.setChecked(rule.get("signed") is True)
        self.source = ValueEditor(rule.get("expression", "0"), symbols, labels, inputs)
        self.algorithm = _choices(((name, name) for name in CRC_PRESETS), rule.get("algorithm", "CRC-16/MODBUS"))
        self.start = _number(1, 4096, rule.get("start", 1))
        self.end = _number(0, 4096, rule.get("end", 0))
        coverage = QWidget()
        row = QHBoxLayout(coverage)
        row.setContentsMargins(0, 0, 0, 0)
        row.addWidget(self.start)
        row.addWidget(QLabel("至"))
        row.addWidget(self.end, 1)

        form = QFormLayout(self)
        form.addRow("字段类型", self.kind)
        form.addRow("字节序", self.order)
        form.addRow("字节宽度", self.width)
        form.addRow("整数类型", self.signed)
        form.addRow("数值来源", self.source)
        form.addRow("CRC 型号", self.algorithm)
        form.addRow("字节范围（从 1 开始，含首尾）", coverage)

        def update_rows():
            kind = self.kind.currentData()
            form.setRowVisible(self.width, kind != "crc")
            form.setRowVisible(self.signed, kind == "value")
            form.setRowVisible(self.source, kind == "value")
            form.setRowVisible(self.algorithm, kind == "crc")
            form.setRowVisible(coverage, kind != "value")
            self.end.setSpecialValueText("CRC 前一字节" if kind == "crc" else "帧末尾")

        self.kind.currentIndexChanged.connect(update_rows)
        update_rows()

    def value(self):
        kind = self.kind.currentData()
        rule = {"kind": kind, "byteorder": self.order.currentData()}
        if kind == "value":
            rule.update(width=self.width.value(), signed=self.signed.isChecked(), expression=self.source.value())
        else:
            rule.update(start=self.start.value(), end=self.end.value())
            if kind == "crc":
                rule["algorithm"] = self.algorithm.currentData()
            else:
                rule["width"] = self.width.value()
        return rule


class SerialFrameEditor(QPushButton):
    def __init__(self, value, symbols, labels, inputs):
        super().__init__("配置帧模板与预览…")
        self._value = deepcopy(value) if isinstance(value, dict) else {}
        self.symbols, self.labels, self.inputs = symbols, labels, inputs
        self.clicked.connect(self._configure)

    def value(self):
        return deepcopy(self._value)

    def _configure(self):
        dialog = _FrameDialog(self._value, self.symbols, self.labels, self.inputs, self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self._value = dialog.config


class _FrameDialog(QDialog):
    def __init__(self, config, symbols, labels, inputs, parent):
        super().__init__(parent)
        self.setWindowTitle("配置串口 HEX 帧")
        self.resize(730, 660)
        self.symbols, self.labels, self.inputs = symbols, labels, inputs
        rules = config.get("fields")
        self.rules = rules.copy() if isinstance(rules, dict) else {}
        self.editors = {}

        layout = QVBoxLayout(self)
        layout.addWidget(QLabel("用 HEX 字节和 {字段名} 编写模板。字段可重复引用，按模板顺序发送。"))
        template_row = QHBoxLayout()
        self.template = QLineEdit(config.get("template") or "")
        self.template.setMaxLength(4096)
        self.template.setPlaceholderText("AA {帧长} 30 21 {参数1} {参数2} {CRC} 55")
        template_row.addWidget(self.template, 1)
        refresh = QPushButton("更新字段")
        template_row.addWidget(refresh)
        layout.addLayout(template_row)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        container = QWidget()
        self.fields = QVBoxLayout(container)
        self.fields.addStretch()
        scroll.setWidget(container)
        layout.addWidget(scroll, 1)
        self.status = QLabel()
        self.status.setWordWrap(True)
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(self.status)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        preview = buttons.addButton("预览 HEX…", QDialogButtonBox.ButtonRole.ActionRole)
        layout.addWidget(buttons)
        self.template.editingFinished.connect(self._sync_fields)
        refresh.clicked.connect(self._sync_fields)
        preview.clicked.connect(self._preview)
        buttons.accepted.connect(self._save)
        buttons.rejected.connect(self.reject)
        self._sync_fields()

    def _sync_fields(self):
        try:
            parts = template_parts(self.template.text())
            names = list(dict.fromkeys(part for part in parts if isinstance(part, str)))
            if sum(isinstance(part, str) for part in parts) > 64:
                raise ConfigurationError("HEX 帧模板最多允许 64 个字段位置")
        except ConfigurationError as exc:
            self.status.setText(str(exc))
            return False

        if names != list(self.editors):
            self.rules.update({name: editor.value() for name, editor in self.editors.items()})
            for editor in self.editors.values():
                self.fields.removeWidget(editor)
                editor.hide()
                editor.deleteLater()
            self.editors.clear()
            for name in names:
                rule = self.rules.get(name)
                editor = _FieldEditor(name, rule if isinstance(rule, dict) else {}, self.symbols, self.labels, self.inputs)
                self.fields.insertWidget(self.fields.count() - 1, editor)
                self.editors[name] = editor
        self.status.clear()
        return True

    def _compile(self):
        if not self._sync_fields():
            return None
        config = {"template": self.template.text().strip(),
                  "fields": {name: editor.value() for name, editor in self.editors.items()}}
        try:
            plan = compile_frame(config, self.symbols)
        except ConfigurationError as exc:
            self.status.setText(str(exc))
            return None
        return config, plan

    def _save(self):
        result = self._compile()
        if result is not None:
            self.config, _ = result
            self.accept()

    def _preview(self):
        result = self._compile()
        if result is not None:
            _PreviewDialog(result[1], self.symbols, self.labels, self).exec()


class _PreviewDialog(QDialog):
    def __init__(self, plan, symbols, labels, parent):
        super().__init__(parent)
        self.setWindowTitle("HEX 帧预览")
        self.resize(640, 430)
        self.plan, self.symbols = plan, symbols
        referenced = {node.id for field in plan.fields if field.expression is not None
                      for node in ast.walk(field.expression.node) if isinstance(node, ast.Name) and node.id in symbols}
        layout = QVBoxLayout(self)
        self.samples = {}
        if referenced:
            layout.addWidget(QLabel("输入示例值后生成预览。列表写为 [1, 2]，开关写为 True 或 False。"))
            form = QFormLayout()
            form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
            container = QWidget()
            container.setLayout(form)
            scroll = QScrollArea()
            scroll.setWidgetResizable(True)
            scroll.setWidget(container)
            layout.addWidget(scroll)
            for name in sorted(referenced):
                editor = QLineEdit()
                editor.setMaxLength(512)
                self.samples[name] = editor
                title = labels.get(name, name)
                form.addRow(f"{title}（{name}）" if title != name else name, editor)

        self.output = QPlainTextEdit()
        self.output.setReadOnly(True)
        layout.addWidget(self.output, 1)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        generate = buttons.addButton("生成预览", QDialogButtonBox.ButtonRole.ActionRole)
        generate.clicked.connect(self._generate)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        if not referenced:
            self._generate()

    def _generate(self):
        values = {}
        try:
            for name, editor in self.samples.items():
                try:
                    value = Expression(editor.text(), {}).evaluate({})
                    require_type(value_type(value), self.symbols[name].kind if self.symbols[name].kind != "unknown" else None)
                except ConfigurationError as exc:
                    raise ConfigurationError(f"示例变量 {name}：{exc}") from exc
                values[name] = value
            payload, details = self.plan.render(values)
        except ConfigurationError as exc:
            self.output.setPlainText(str(exc))
            return
        self.output.setPlainText(f"{payload.hex(' ').upper()}\n\n共 {len(payload)} 字节\n{details}")
