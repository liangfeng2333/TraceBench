"""本机项目配置的导入、导出与删除。"""

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractItemView, QDialog, QDialogButtonBox, QFileDialog, QHBoxLayout, QLabel,
    QListWidget, QListWidgetItem, QMessageBox, QPushButton, QVBoxLayout,
)

from autotesting.presentation.theme import set_role
from autotesting.presentation.windows.feedback_widgets import EmptyState
from autotesting.presentation.windows.operation_progress import run_with_progress


class ProjectLibraryDialog(QDialog):
    def __init__(self, config_service, on_import, on_delete, parent=None, *,
                 validate_config=None, exchange_directory=None):
        super().__init__(parent)
        self.config_service = config_service
        self.on_import = on_import
        self.on_delete = on_delete
        self.validate_config = validate_config
        self.exchange_directory = exchange_directory if exchange_directory is not None else Path.home()
        self.setWindowTitle("管理项目配置")
        self.resize(720, 420)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(10)
        description = QLabel("导入和删除立即生效。按 Ctrl 或 Shift 可多选项目进行导出或删除。\n"
                             "导出包含完整流程快照。删除项目后，测试历史和自定义方法仍可使用。")
        description.setWordWrap(True)
        set_role(description, "hint")
        layout.addWidget(description)
        self.path_label = QLabel()
        self.path_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.path_label.setWordWrap(True)
        set_role(self.path_label, "muted")
        layout.addWidget(self.path_label)
        self.project_list = QListWidget(self)
        self.project_list.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        layout.addWidget(self.project_list)
        self.empty_state = EmptyState(self.project_list.viewport(), "暂无项目配置", "点击“导入项目配置…”添加项目。")
        actions = QHBoxLayout()
        self.import_button = QPushButton("导入项目配置…")
        set_role(self.import_button, "primary")
        self.import_button.clicked.connect(self.import_projects)
        actions.addWidget(self.import_button)
        self.export_button = QPushButton("导出所选项目…")
        self.export_button.clicked.connect(lambda: self.export_projects())
        actions.addWidget(self.export_button)
        self.export_all_button = QPushButton("导出全部项目…")
        self.export_all_button.clicked.connect(lambda: self.export_projects(all_projects=True))
        actions.addWidget(self.export_all_button)
        self.delete_button = QPushButton("删除所选项目…")
        set_role(self.delete_button, "danger")
        self.delete_button.clicked.connect(self.delete_projects)
        actions.addWidget(self.delete_button)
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
        self.path_label.setText(f"项目库：{self.config_service.current_path or '尚未加载'}")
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
        selected = bool(self.project_list.selectedItems())
        self.export_button.setEnabled(selected)
        self.export_all_button.setEnabled(self.project_list.count() > 0)
        self.delete_button.setEnabled(selected)

    def _selected_names(self):
        return [item.data(Qt.ItemDataRole.UserRole) for item in self.project_list.selectedItems()]

    def import_projects(self):
        source, _ = QFileDialog.getOpenFileName(
            self, "导入项目配置（合并到本机项目库）", str(self.exchange_directory),
            "YAML 文件 (*.yaml *.yml);;所有文件 (*)",
        )
        if not source:
            return
        try:
            path = Path(source)
            result = self.on_import(path)
            if result is None:
                return
            self.exchange_directory = path.parent
            self.reload_projects()
            self.feedback_label.setText(
                f"导入完成：新增 {result.added} 个项目，替换 {result.replaced} 个项目，跳过 {result.skipped} 个项目。"
            )
        except Exception as exc:  # Qt 错误展示边界
            QMessageBox.critical(self, "导入失败", f"读取项目测试文件失败：\n{exc}")

    def export_projects(self, *, all_projects=False):
        names = self._selected_names()
        if not (all_projects or names) or not self.config_service.configs:
            return
        title = "导出全部项目配置" if all_projects else "导出所选项目配置"
        filename = "projects_export.yaml" if all_projects or len(names) > 1 else "project.yaml"
        destination, _ = QFileDialog.getSaveFileName(
            self, title, str(self.exchange_directory / filename), "项目配置 YAML (*.yaml *.yml)",
        )
        if not destination:
            return
        path = Path(destination)
        if not path.suffix:
            path = path.with_suffix(".yaml")
        try:
            count = run_with_progress(
                self, "正在导出项目配置，请稍候…",
                lambda: self.config_service.export(
                    path, all_projects=all_projects,
                    project_names=None if all_projects else names, validator=self.validate_config,
                ),
            )
            self.exchange_directory = path.parent
            self.feedback_label.setText(f"已导出 {count} 个项目配置（含完整流程快照）：{path}")
        except Exception as exc:  # Qt 错误展示边界
            QMessageBox.critical(self, "项目配置未导出", str(exc))

    def delete_projects(self):
        names = self._selected_names()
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
