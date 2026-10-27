"""用户测试方法管理；删除方法库记录不会改动项目流程快照。"""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog, QDialogButtonBox, QLabel, QListWidget, QListWidgetItem,
    QMessageBox, QPushButton, QVBoxLayout,
)

from autotesting.domain.models import ConfigurationError


class MethodLibraryDialog(QDialog):
    def __init__(self, method_library, parent=None):
        super().__init__(parent)
        self.method_library = method_library
        self.setWindowTitle("管理自定义测试方法")
        self.resize(600, 380)
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel("删除会立即移除方法的全部版本；已有项目保留流程快照，可继续运行。"))
        self.method_list = QListWidget(self)
        layout.addWidget(self.method_list)
        self.delete_button = QPushButton("删除所选方法…", self)
        self.delete_button.clicked.connect(self.delete_method)
        self.method_list.currentItemChanged.connect(
            lambda current, _previous: self.delete_button.setEnabled(current is not None))
        layout.addWidget(self.delete_button)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close, self)
        buttons.button(QDialogButtonBox.StandardButton.Close).setText("关闭")
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self.reload_methods()

    def reload_methods(self):
        groups = {}
        for entry in self.method_library.entries():
            if not entry.get("builtin"):
                groups.setdefault(entry["id"], []).append(entry)
        self.method_list.clear()
        self.delete_button.setEnabled(False)
        for method_id, versions in groups.items():
            latest = max(versions, key=lambda entry: entry["version"])
            duplicate_name = sum(any(entry["name"] == latest["name"] for entry in group)
                                 for group in groups.values()) > 1
            suffix = f" [{method_id[:8]}]" if duplicate_name else ""
            item = QListWidgetItem(
                f"{latest['name']}{suffix} · v{latest['version']}（共 {len(versions)} 个版本）")
            item.setData(Qt.ItemDataRole.UserRole, (method_id, latest["name"], len(versions)))
            self.method_list.addItem(item)
        if self.method_list.count():
            self.method_list.setCurrentRow(0)

    def delete_method(self):
        selected = self.method_list.currentItem()
        if selected is None:
            return
        method_id, name, count = selected.data(Qt.ItemDataRole.UserRole)
        answer = QMessageBox.question(self, "删除自定义方法",
            f"确定删除“{name}”的全部 {count} 个版本？\n删除立即生效，已有项目的流程快照会保留。",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No)
        if answer != QMessageBox.StandardButton.Yes:
            return
        try:
            self.method_library.delete(method_id)
            self.reload_methods()
        except (ConfigurationError, OSError) as exc:
            QMessageBox.warning(self, "方法未删除", str(exc))
