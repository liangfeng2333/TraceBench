"""本机项目配置管理；删除立即持久化。"""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractItemView, QDialog, QDialogButtonBox, QHBoxLayout, QLabel,
    QListWidget, QListWidgetItem, QMessageBox, QPushButton, QVBoxLayout,
)

from autotesting.presentation.theme import set_role
from autotesting.presentation.windows.feedback_widgets import EmptyState


class ProjectLibraryDialog(QDialog):
    def __init__(self, config_service, on_delete, parent=None):
        super().__init__(parent)
        self.config_service = config_service
        self.on_delete = on_delete
        self.setWindowTitle("管理项目配置")
        self.resize(720, 420)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(10)
        description = QLabel("选择项目后删除，支持 Ctrl / Shift 多选。删除立即生效。\n"
                             "删除当前项目会切换到剩余项目；测试历史和自定义方法会保留。")
        description.setWordWrap(True)
        set_role(description, "hint")
        layout.addWidget(description)
        path = QLabel(f"项目库：{config_service.current_path or '尚未加载'}")
        path.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        path.setWordWrap(True)
        set_role(path, "muted")
        layout.addWidget(path)
        self.project_list = QListWidget(self)
        self.project_list.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        layout.addWidget(self.project_list)
        self.empty_state = EmptyState(self.project_list.viewport(), "暂无项目配置", "从文件菜单导入或新建项目配置。")
        actions = QHBoxLayout()
        self.delete_button = QPushButton("删除所选项目…")
        set_role(self.delete_button, "danger")
        self.delete_button.clicked.connect(self.delete_projects)
        actions.addWidget(self.delete_button)
        actions.addStretch()
        layout.addLayout(actions)
        self.feedback_label = QLabel()
        self.feedback_label.setWordWrap(True)
        layout.addWidget(self.feedback_label)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.button(QDialogButtonBox.StandardButton.Close).setText("关闭")
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self.project_list.itemSelectionChanged.connect(self._update_actions)
        self.reload_projects()

    def reload_projects(self):
        self.project_list.clear()
        for config in self.config_service.configs:
            active = config is self.config_service.config
            item = QListWidgetItem(f"{config.project.name} · {config.project.version or '-'}"
                                   f"（{len(config.test_items)} 个测试项）" + (" · 当前项目" if active else ""))
            item.setData(Qt.ItemDataRole.UserRole, config.project.name)
            item.setToolTip(config.project.description)
            self.project_list.addItem(item)
        if self.project_list.count():
            self.project_list.setCurrentRow(0)
        self.empty_state.show_message(self.project_list.count() == 0)
        self._update_actions()

    def _update_actions(self):
        self.delete_button.setEnabled(bool(self.project_list.selectedItems()))

    def delete_projects(self):
        names = [item.data(Qt.ItemDataRole.UserRole) for item in self.project_list.selectedItems()]
        if not names:
            return
        answer = QMessageBox.question(self, "删除项目配置",
            f"确定删除以下 {len(names)} 个项目配置？\n" + "\n".join(names) + "\n删除后立即保存。",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, QMessageBox.StandardButton.No)
        if answer != QMessageBox.StandardButton.Yes:
            return
        try:
            self.on_delete(names)
        except Exception as exc:
            QMessageBox.warning(self, "项目未删除", str(exc))
            return
        self.reload_projects()
        self.feedback_label.setText(f"已删除 {len(names)} 个项目配置。")
