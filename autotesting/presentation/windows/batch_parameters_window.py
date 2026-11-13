"""选择当前测试项中需要同步到多选项目的参数。"""

import yaml
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractItemView, QDialog, QDialogButtonBox, QHeaderView, QLabel,
    QTableWidget, QTableWidgetItem, QVBoxLayout,
)


class BatchParametersDialog(QDialog):
    def __init__(self, source_name, count, options, parent=None):
        super().__init__(parent)
        self.setWindowTitle("同步修改测试参数")
        self.resize(760, 480)
        layout = QVBoxLayout(self)
        description = QLabel(f"将当前项“{source_name}”的参数同步到选中的 {count} 个测试项。\n"
                             "勾选要同步的参数；数值取自右侧表单当前内容。未勾选的参数保持各项原值，校验保存后生效。")
        description.setWordWrap(True)
        layout.addWidget(description)
        self.table = QTableWidget(len(options), 2)
        self.table.setHorizontalHeaderLabels(["选择同步参数", "当前值"])
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        for row, option in enumerate(options):
            item = QTableWidgetItem(option["label"])
            item.setData(Qt.ItemDataRole.UserRole, option["key"])
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(Qt.CheckState.Unchecked)
            self.table.setItem(row, 0, item)
            value = option["value"]
            text = value if isinstance(value, str) else yaml.safe_dump(
                value, allow_unicode=True, default_flow_style=True, width=4096).replace("\n...", "").strip()
            preview = QTableWidgetItem(text)
            preview.setToolTip(text)
            self.table.setItem(row, 1, preview)
        layout.addWidget(self.table)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        self.apply_button = buttons.button(QDialogButtonBox.StandardButton.Ok)
        self.apply_button.setText("同步所选参数")
        self.apply_button.setEnabled(False)
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("取消")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        self.table.itemChanged.connect(lambda *_: self.apply_button.setEnabled(bool(self.selected_keys())))
        layout.addWidget(buttons)

    def selected_keys(self):
        return [tuple(self.table.item(row, 0).data(Qt.ItemDataRole.UserRole))
                for row in range(self.table.rowCount())
                if self.table.item(row, 0).checkState() == Qt.CheckState.Checked]
