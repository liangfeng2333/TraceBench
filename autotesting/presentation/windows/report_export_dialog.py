"""同一次导出共用的 Word 模板字段和文件输出方式。"""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox, QDialog, QDialogButtonBox, QFormLayout, QLabel, QLineEdit, QScrollArea, QVBoxLayout, QWidget,
)

from autotesting.application.report_data import parse_report_input
from autotesting.presentation.theme import set_role


class ReportExportDialog(QDialog):
    def __init__(self, keywords, remembered, count, parent=None):
        super().__init__(parent)
        self.setWindowTitle("导出报告")
        self.setMinimumWidth(420)
        self.editors = {}
        self.output_mode = None
        layout = QVBoxLayout(self)

        if count > 1:
            self.output_mode = QComboBox(self)
            self.output_mode.addItem("每个 SN 导出一份 Word", True)
            self.output_mode.addItem("全部 SN 合并成一份 Word", False)
            form = QFormLayout()
            form.addRow(f"{count} 个 SN 的导出方式", self.output_mode)
            layout.addLayout(form)

        if keywords:
            fields = QWidget()
            form = QFormLayout(fields)
            form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
            form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
            for keyword in keywords:
                label = QLabel(keyword, fields)
                label.setTextFormat(Qt.TextFormat.PlainText)
                label.setWordWrap(True)
                previous = remembered.get(keyword)
                editor = QLineEdit(previous if isinstance(previous, str) else "", fields)
                editor.setToolTip("输入 {2.3,5} 可在 2.3 到 5 之间随机取值，包含两端。每个 SN 单独取值。")
                label.setBuddy(editor)
                form.addRow(label, editor)
                self.editors[keyword] = editor
            scroll = QScrollArea(self)
            scroll.setWidgetResizable(True)
            scroll.setWidget(fields)
            scroll.setMinimumHeight(min(fields.sizeHint().height() + 4, 400))
            layout.addWidget(scroll)
            next(iter(self.editors.values())).setFocus()

        self.validation_error = QLabel(self)
        self.validation_error.setTextFormat(Qt.TextFormat.PlainText)
        self.validation_error.setWordWrap(True)
        self.validation_error.hide()
        layout.addWidget(self.validation_error)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        continue_button = buttons.button(QDialogButtonBox.StandardButton.Ok)
        continue_button.setText("继续")
        set_role(continue_button, "primary")
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("取消")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def values(self):
        return {keyword: editor.text() for keyword, editor in self.editors.items()}

    def accept(self):
        for keyword, editor in self.editors.items():
            try:
                parse_report_input(editor.text())
            except ValueError as exc:
                self.validation_error.setText(f"{keyword}：{exc}")
                self.validation_error.show()
                editor.setFocus()
                editor.selectAll()
                return
        super().accept()

    def separate_files(self):
        return self.output_mode is not None and self.output_mode.currentData()
