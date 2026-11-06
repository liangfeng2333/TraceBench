"""用户测试方法的导入、导出与删除；项目保留独立流程快照。"""

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog, QDialogButtonBox, QFileDialog, QHBoxLayout, QLabel, QListWidget, QListWidgetItem,
    QMessageBox, QPushButton, QVBoxLayout,
)

from autotesting.domain.models import ConfigurationError
from autotesting.presentation.theme import set_role
from autotesting.presentation.windows.feedback_widgets import EmptyState


class MethodLibraryDialog(QDialog):
    def __init__(self, method_library, parent=None):
        super().__init__(parent)
        self.method_library = method_library
        self.setWindowTitle("管理自定义测试方法")
        self.resize(720, 420)
        self._exchange_directory = Path.home()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(10)
        description = QLabel("这里管理可复用的自定义方法，导入和删除立即生效。导出包含方法的全部版本。\n"
                             "项目配置在主窗口导入导出；已有项目保留流程快照，不随方法库变化。")
        description.setWordWrap(True)
        set_role(description, "hint")
        layout.addWidget(description)
        path_label = QLabel(f"方法库：{self.method_library.path}")
        path_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        path_label.setWordWrap(True)
        set_role(path_label, "muted")
        layout.addWidget(path_label)
        self.method_list = QListWidget(self)
        self.empty_state = EmptyState(self.method_list.viewport(), "暂无自定义方法", "导入方法文件，或在流程编辑器中将方法保存到方法库。")
        layout.addWidget(self.method_list)
        actions = QHBoxLayout()
        self.import_button = QPushButton("导入方法…", self)
        set_role(self.import_button, "primary")
        self.import_button.clicked.connect(self.import_methods)
        actions.addWidget(self.import_button)
        self.export_button = QPushButton("导出所选方法…", self)
        self.export_button.clicked.connect(lambda: self.export_methods())
        actions.addWidget(self.export_button)
        self.export_all_button = QPushButton("导出全部方法…", self)
        self.export_all_button.clicked.connect(lambda: self.export_methods(all_methods=True))
        actions.addWidget(self.export_all_button)
        self.delete_button = QPushButton("删除所选方法…", self)
        set_role(self.delete_button, "danger")
        self.delete_button.clicked.connect(self.delete_method)
        self.method_list.currentItemChanged.connect(
            lambda current, _previous: self._update_actions())
        actions.addWidget(self.delete_button)
        layout.addLayout(actions)
        self.feedback_label = QLabel(self)
        self.feedback_label.setWordWrap(True)
        layout.addWidget(self.feedback_label)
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
        self._update_actions()
        self.empty_state.show_message(self.method_list.count() == 0)

    def _update_actions(self):
        selected = self.method_list.currentItem() is not None
        self.delete_button.setEnabled(selected)
        self.export_button.setEnabled(selected)
        self.export_all_button.setEnabled(self.method_list.count() > 0)

    def import_methods(self):
        source, _ = QFileDialog.getOpenFileName(
            self, "导入自定义方法", str(self._exchange_directory), "方法库 YAML (*.yaml *.yml)")
        if not source:
            return
        try:
            added, skipped = self.method_library.import_file(Path(source))
            self._exchange_directory = Path(source).parent
            self.reload_methods()
            self.feedback_label.setText(f"导入完成：新增 {added} 个版本，跳过 {skipped} 个已有版本。")
        except (ConfigurationError, OSError) as exc:
            QMessageBox.warning(self, "方法未导入", str(exc))

    def export_methods(self, *, all_methods=False):
        selected = self.method_list.currentItem()
        if not all_methods and selected is None:
            return
        method_ids = None if all_methods else [selected.data(Qt.ItemDataRole.UserRole)[0]]
        destination, _ = QFileDialog.getSaveFileName(
            self, "导出全部自定义方法" if all_methods else "导出所选自定义方法（全部版本）",
            str(self._exchange_directory / "custom_methods.yaml"), "方法库 YAML (*.yaml *.yml)")
        if not destination:
            return
        path = Path(destination)
        if not path.suffix:
            path = path.with_suffix(".yaml")
        try:
            count = self.method_library.export_file(path, method_ids)
            self._exchange_directory = path.parent
            self.feedback_label.setText(f"已导出 {count} 个版本：{path}")
        except (ConfigurationError, OSError) as exc:
            QMessageBox.warning(self, "方法未导出", str(exc))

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
            self.feedback_label.setText(f"已删除“{name}”的全部 {count} 个版本，已有项目快照保留。")
        except (ConfigurationError, OSError) as exc:
            QMessageBox.warning(self, "方法未删除", str(exc))
