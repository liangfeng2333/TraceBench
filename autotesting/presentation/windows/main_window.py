"""主窗口及其子窗口的界面编排。"""

import hashlib
import json
import math
from copy import deepcopy
from dataclasses import asdict, dataclass, replace
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple
from uuid import uuid4

from PySide6.QtCore import Qt, Slot
from PySide6.QtGui import QAction, QActionGroup, QColor, QDoubleValidator
from PySide6.QtWidgets import (
    QFileDialog,
    QMainWindow,
    QLineEdit,
    QMessageBox,
    QTableWidgetItem,
    QWidget,
)

from autotesting.application.config_service import ConfigService
from autotesting.application.instrument_connection_service import InstrumentConnectionService
from autotesting.application.ports import TestDataRepository
from autotesting.application.test_execution_service import TestExecutionService
from autotesting.application.rf_test_steps import TestExecutionCancelled
from autotesting.application.test_selection_service import TestSelectionService
from autotesting.domain.models import BUTTON_TEST_IDS, ConfigurationError, ProjectConfig, TestItem
from autotesting.domain.test_data import StoredTestCell, StoredTestRow, TestAttemptTrace
from autotesting.infrastructure.app_settings_repository import AppSettingsRepository
from autotesting.presentation.background_task import BackgroundTask
from autotesting.presentation.serial_port_controller import SerialPortController
from autotesting.domain.test_results import TestResult, TestStatus
from autotesting.presentation.generated.main_window_ui import Ui_MainWindow as MainWindowUi
from autotesting.presentation.windows.instrument_connection_window import InstrumentConnectionWindow
from autotesting.presentation.windows.config_editor_window import ConfigEditorDialog
from autotesting.presentation.windows.operation_progress import run_with_progress
from autotesting.presentation.windows.workflow_log_window import WorkflowLogDialog
from autotesting.presentation.windows.workflow_monitor_window import WorkflowMonitorDialog
from autotesting.application.workflow_modules import workflow_columns
from autotesting.presentation.windows.test_selection_window import TestSelectionWindow
from autotesting.presentation.windows.wrapped_header import WrappedHeader
from drivers.instrument_factory import SupportedInstrumentDriverFactory
from drivers.pyvisa_connector import PyVisaInstrumentConnector


@dataclass(frozen=True)
class _ProjectTableColumn:
    item_id: str
    name: str
    measurement_offset_hz: Optional[float] = None
    measurement_key: Optional[str] = None
    match_field: str = ""
    match_value: Any = None

    @property
    def column_key(self) -> str:
        if self.measurement_key is not None:
            return f"{self.item_id}:{self.measurement_key}"
        if self.measurement_offset_hz is None:
            return self.item_id
        return f"{self.item_id}:{format(self.measurement_offset_hz, 'g')}"


class MainWindow(QMainWindow):
    """处理界面交互，并把配置和选择业务委托给应用服务。"""

    def __init__(
        self,
        config_service: ConfigService,
        selection_service: Optional[TestSelectionService] = None,
        instrument_connection_service: Optional[InstrumentConnectionService] = None,
        test_execution_service: Optional[TestExecutionService] = None,
        test_data_repository: Optional[TestDataRepository] = None,
        settings_repository: Optional[AppSettingsRepository] = None,
    ) -> None:
        super().__init__()
        self.config_service = config_service
        self.selection_service = selection_service or TestSelectionService()
        self.instrument_connection_service = (
            instrument_connection_service
            or InstrumentConnectionService(
                PyVisaInstrumentConnector(),
                SupportedInstrumentDriverFactory(),
            )
        )
        self.test_execution_service = test_execution_service or TestExecutionService(
            self.config_service,
            self.instrument_connection_service,
        )
        self.test_data_repository = test_data_repository
        self.settings_repository = settings_repository
        self._settings = settings_repository.load() if settings_repository else {}
        self._restoring_settings = True
        self.child_windows: Dict[str, QWidget] = {}
        self.loaded_config: Dict[str, Any] = {}
        self._project_column_by_id: Dict[str, int] = {}
        self._project_columns_by_id: Dict[str, List[int]] = {}
        self._table_columns: List[_ProjectTableColumn] = []
        self._config_menu_actions: Dict[int, QAction] = {}
        self._config_action_group: Optional[QActionGroup] = None
        self._active_pn = ""
        self._execution_item_ids: Tuple[str, ...] = ()
        self._next_test_index = 0
        self._run_had_failures = False
        self._project_storage_key = ""
        self._execution_active = False
        self._cancel_requested = False
        self._worker: Optional[BackgroundTask] = None
        self._active_workflow_run_id = None
        self._workflow_logs = {}
        self._sequence_items: List[TestItem] = []
        self._sequence_row = 0
        self._stop_after_one = False
        self._full_speed = False
        self._close_requested = False
        self._shutdown_complete = False
        self._shutdown_worker: Optional[BackgroundTask] = None

        self.ui = MainWindowUi()
        self.ui.setupUi(self)
        self._workflow_monitor_action = QAction("实时流程...", self)
        self._workflow_monitor_action.setEnabled(False)
        self._workflow_monitor_action.triggered.connect(self.open_workflow_monitor)
        self.ui.menu.addAction(self._workflow_monitor_action)
        self.serial_controller = SerialPortController(
            self.ui.comboBox_2, self.ui.comboBox_3, self.ui.pushButton_12,
            self._settings, self,
        )
        self.serial_controller.settings_changed.connect(self._save_settings)
        self.serial_controller.message.connect(self.statusBar().showMessage)
        self.serial_controller.error.connect(self._show_serial_error)
        if isinstance(self.test_execution_service, TestExecutionService):
            self.test_execution_service.set_serial_command_sender(self.serial_controller)
        self.ui.DelayhorizontalSlider.setRange(0, 500)
        delay_validator = QDoubleValidator(0.0, 5.0, 2, self)
        delay_validator.setNotation(QDoubleValidator.Notation.StandardNotation)
        self.ui.DelaylineEdit_3.setValidator(delay_validator)
        self.ui.DelayhorizontalSlider.valueChanged.connect(self._delay_slider_changed)
        self.ui.DelaylineEdit_3.editingFinished.connect(self._delay_text_finished)
        self.ui.tableWidget.setHorizontalHeader(WrappedHeader(self.ui.tableWidget))
        self.ui.tableWidget.cellDoubleClicked.connect(self.show_workflow_log)
        table = self.ui.tableWidget
        table_font = table.font()
        table.setFont(table_font)
        table.horizontalHeader().setFont(table_font)
        vertical_header = table.verticalHeader()
        vertical_header.setFont(table_font)
        original_row_height = vertical_header.defaultSectionSize()
        vertical_header.setMinimumSectionSize(
            max(1, round(vertical_header.minimumSectionSize() * 0.7))
        )
        vertical_header.setDefaultSectionSize(max(1, round(original_row_height * 0.7)))
        self._fit_pn_header_width()
        self.ui.menu_2.setTitle("选择配置")
        self.ui.actiondaoru.triggered.connect(self.import_yaml_config)
        self.ui.actionNewConfig.triggered.connect(self.open_new_config_editor)
        self.ui.actionEditConfig.triggered.connect(self.open_config_editor)
        self.ui.actionExportHistory.triggered.connect(self.export_test_history)
        self.ui.comboBox.currentIndexChanged.connect(self._update_current_test_label)
        self.ui.pushButton.clicked.connect(self.start_testing)
        self.ui.pushButton_2.clicked.connect(self.run_single_test)
        self.ui.pushButton_3.clicked.connect(self.run_next_parameter)
        self.ui.pushButton_11.clicked.connect(self.cancel_testing)
        self._button_test_item = None
        self._button_test_items = {}
        self._button_test_buttons = dict(zip(BUTTON_TEST_IDS, (
            self.ui.pushButton_4, self.ui.pushButton_5, self.ui.pushButton_6,
            self.ui.pushButton_7, self.ui.pushButton_8,
        )))
        for item_id, button in self._button_test_buttons.items():
            button.hide()
            button.clicked.connect(lambda _checked=False, key=item_id: self.run_button_test(key))
        self._prepare_empty_project_views()
        self.set_status_indicator_color("#FFFF00")
        for widget in (self.ui.lineEdit, self.ui.lineEdit_2, self.ui.rearAttenuationEdit):
            widget.textChanged.connect(self._save_settings)
        for widget in (self.ui.checkBox, self.ui.checkBox_2):
            widget.toggled.connect(self._save_settings)
        self._restore_settings()
        self._restoring_settings = False

    def _restore_settings(self) -> None:
        try:
            delay = float(self._settings.get("test_delay_seconds", 0.0))
            if not math.isfinite(delay) or not 0 <= delay <= 5:
                ticks = 0
            else:
                ticks = round(delay * 100)
                if not math.isclose(delay * 100, ticks, abs_tol=1e-9):
                    ticks = 0
        except (TypeError, ValueError):
            ticks = 0
        self.ui.DelayhorizontalSlider.setValue(ticks)
        self.ui.DelaylineEdit_3.setText(f"{ticks / 100:.2f}")
        self.ui.lineEdit.setText(str(self._settings.get("pn", self.ui.lineEdit.text())))
        self.ui.lineEdit_2.setText(str(self._settings.get("attenuation", self.ui.lineEdit_2.text())))
        self.ui.rearAttenuationEdit.setText(str(self._settings.get("rear_attenuation", "0")))
        self.ui.checkBox.setChecked(bool(self._settings.get("increment_pn", self.ui.checkBox.isChecked())))
        self.ui.checkBox_2.setChecked(bool(self._settings.get("full_speed", self.ui.checkBox_2.isChecked())))
        path = self._settings.get("config_path")
        if not isinstance(path, str) or not path:
            return
        try:
            with self.config_service.transaction():
                config = self.config_service.load(Path(path), validator=self._validate_project_config)
                project_name = self._settings.get("project_name")
                if isinstance(project_name, str) and project_name in self.config_service.project_names:
                    config = self.config_service.select_project(project_name)
                self.load_project_config(config, Path(path))
            selected = self._settings.get("selected_item_ids")
            if isinstance(selected, list):
                valid = {item.item_id for item in self.selection_service.all_items()}
                self.selection_service.set_selected(item_id for item_id in selected if item_id in valid)
                self.refresh_selection_views()
        except Exception as exc:
            self.statusBar().showMessage(f"上次配置恢复失败：{exc}")
            self.set_status_indicator_color("#CC0000")

    def _save_settings(self, *_args) -> None:
        if self._restoring_settings or self.settings_repository is None:
            return
        self._settings.update({
            "pn": self.ui.lineEdit.text(),
            "attenuation": self.ui.lineEdit_2.text(),
            "rear_attenuation": self.ui.rearAttenuationEdit.text(),
            "increment_pn": self.ui.checkBox.isChecked(),
            "full_speed": self.ui.checkBox_2.isChecked(),
            "test_delay_seconds": self.ui.DelayhorizontalSlider.value() / 100.0,
            "selected_item_ids": self.selection_service.selected_item_ids,
        })
        self._settings.update(self.serial_controller.settings())
        if self.config_service.current_path is not None:
            self._settings["config_path"] = str(self.config_service.current_path.resolve())
            self._settings["project_name"] = self.config_service.config.project.name
        try:
            self.settings_repository.save(self._settings)
        except OSError as exc:
            self.statusBar().showMessage(f"界面设置保存失败：{exc}")

    def _show_serial_error(self, message: str) -> None:
        self.statusBar().showMessage(message)
        QMessageBox.warning(self, "串口错误", message)

    def _delay_slider_changed(self, ticks: int) -> None:
        self.ui.DelaylineEdit_3.setText(f"{ticks / 100:.2f}")
        self._save_settings()

    def _delay_text_finished(self) -> None:
        ticks = self._delay_ticks_from_text()
        if ticks is None:
            return
        self.ui.DelayhorizontalSlider.setValue(ticks)
        self.ui.DelaylineEdit_3.setText(f"{ticks / 100:.2f}")
        self._save_settings()

    def _delay_ticks_from_text(self) -> Optional[int]:
        try:
            value = float(self.ui.DelaylineEdit_3.text().strip())
            ticks = round(value * 100)
        except ValueError:
            return None
        if not math.isfinite(value) or not 0 <= value <= 5:
            return None
        if not math.isclose(value * 100, ticks, abs_tol=1e-9):
            return None
        return ticks

    def _remember_address(self, instrument_id: str, address: str) -> None:
        addresses = self._settings.get("instrument_addresses")
        if not isinstance(addresses, dict):
            addresses = {}
            self._settings["instrument_addresses"] = addresses
        addresses[instrument_id] = address
        self._save_settings()

    def _remember_instrument_selection(self, instrument_id: str, checked: bool) -> None:
        selections = self._settings.get("instrument_selections")
        if not isinstance(selections, dict):
            selections = {}
            self._settings["instrument_selections"] = selections
        selections[instrument_id] = checked
        self._save_settings()

    # 这两个名称由现有 Qt Designer 文件中的槽位引用。
    def slot1(self) -> None:
        self.open_connect_window()

    def slot2(self) -> None:
        self.open_select_window()

    def set_status_indicator_color(self, color: str, text: str = "●") -> None:
        self.ui.label_3.setText(text)
        self.ui.label_3.setStyleSheet(f"color: {color};")

    def import_yaml_config(self) -> None:
        """菜单栏“导入”的交互入口。"""
        if self._execution_active or self._close_requested:
            return
        initial_directory = str(Path.cwd() / "configs" / "products")
        file_path, _ = QFileDialog.getOpenFileName(
            self,
            "选择 YAML 项目测试文件",
            initial_directory,
            "YAML 文件 (*.yaml *.yml);;所有文件 (*)",
        )
        if not file_path:
            return

        try:
            self.import_project_file(Path(file_path))
            project_names = "、".join(self.config_service.project_names)
            QMessageBox.information(
                self,
                "导入成功",
                f"已导入 {len(self.config_service.configs)} 个配置：{project_names}\n{file_path}",
            )
        except Exception as exc:  # Qt 错误展示边界
            self.set_status_indicator_color("#FF0000")
            QMessageBox.critical(self, "导入失败", f"读取项目测试文件失败：\n{exc}")

    def import_project_file(self, path: Path) -> None:
        """校验所有文档；恢复数据失败时也回滚配置服务，保持原视图和结果。"""
        if self._execution_active or self._close_requested:
            raise ConfigurationError("测试运行或退出期间不能导入配置")
        with self.config_service.transaction():
            config = self.config_service.load(path, validator=self._validate_project_config)
            self.load_project_config(config, path)

    def _can_open_config_editor(self) -> bool:
        if self._execution_active or self._close_requested or not self.config_service.configs:
            return False
        connection_window = self.child_windows.get("connect_window")
        if isinstance(connection_window, InstrumentConnectionWindow) and connection_window.is_busy:
            QMessageBox.warning(self, "无法编辑配置", "请等待仪器连接操作完成")
            return False
        return True

    def open_config_editor(self) -> None:
        if not self._can_open_config_editor():
            return
        dialog = ConfigEditorDialog(
            self.config_service.config,
            self.test_execution_service.available_steps,
            str(self.config_service.current_path),
            self._save_edited_config,
            self,
        )
        dialog.exec()

    def open_new_config_editor(self) -> None:
        if not self._can_open_config_editor():
            return
        template = deepcopy(self.config_service.config)
        base_name = f"{template.project.name}_副本"
        suggested_name = base_name
        suffix = 2
        while suggested_name in self.config_service.project_names:
            suggested_name = f"{base_name}{suffix}"
            suffix += 1
        template.project = replace(template.project, name=suggested_name)
        dialog = ConfigEditorDialog(
            template,
            self.test_execution_service.available_steps,
            str(self.config_service.current_path),
            self._save_new_config,
            self,
        )
        dialog.setWindowTitle("新建配置（以当前配置为模板）")
        dialog.ui.saveButton.setText("创建配置")
        dialog.ui.projectNameEdit.setFocus()
        dialog.ui.projectNameEdit.selectAll()
        dialog.exec()

    def _save_new_config(self, config: ProjectConfig) -> None:
        if self._execution_active or self._close_requested:
            raise ConfigurationError("测试运行或退出期间不能新建配置")
        path = self.config_service.current_path
        if path is None:
            raise ConfigurationError("尚未加载配置文件")
        if config.project.name in self.config_service.project_names:
            raise ConfigurationError(f"项目名称已存在: {config.project.name}")
        self._validate_project_config(config)
        if self.test_data_repository is not None:
            self.test_data_repository.load_rows(self._make_project_storage_key(config))
        with self.config_service.transaction():
            added = self.config_service.append_config(config)
            run_with_progress(self, "正在保存项目配置，请稍候…", self.config_service.save)
            self.load_project_config(added, path)

    def _save_edited_config(self, config: ProjectConfig) -> None:
        if self._execution_active or self._close_requested:
            raise ConfigurationError("测试运行或退出期间不能修改配置")
        path = self.config_service.current_path
        if path is None:
            raise ConfigurationError("尚未加载配置文件")
        if any(
            existing.project.name == config.project.name
            for index, existing in enumerate(self.config_service.configs)
            if index != self.config_service.active_config_index
        ):
            raise ConfigurationError(f"项目名称已存在: {config.project.name}")
        self._validate_project_config(config)
        if self.test_data_repository is not None:
            self.test_data_repository.load_rows(self._make_project_storage_key(config))
        with self.config_service.transaction():
            self.config_service.replace_current_config(config)
            run_with_progress(self, "正在保存项目配置，请稍候…", self.config_service.save)
            self.load_project_config(config, path)

    def export_test_history(self) -> None:
        if self._execution_active or self._close_requested or self.test_data_repository is None:
            return
        if not self.selection_service.has_project:
            return
        destination, _ = QFileDialog.getSaveFileName(
            self, "导出当前项目的测试历史",
            str(Path.cwd() / "test-history.csv"), "CSV 文件 (*.csv)",
        )
        if not destination:
            return
        try:
            count = self.test_data_repository.export_history_csv(
                self._project_storage_key, Path(destination),
            )
            self.statusBar().showMessage(f"已导出 {count} 条测量记录：{destination}")
        except Exception as exc:
            QMessageBox.critical(self, "导出失败", str(exc))

    def _validate_project_config(self, config: ProjectConfig) -> None:
        validation_issues = self.test_execution_service.validate_configuration(config=config)
        if validation_issues:
            details = "；".join(f"{item_id}: {message}" for item_id, message in validation_issues.items())
            raise ConfigurationError(f"测试步骤参数校验失败: {details}")
        for item in config.test_items:
            self._table_columns_for_item(item)

    def load_project_config(self, config: ProjectConfig, source_path: Optional[Path] = None) -> None:
        """先完成校验和数据库读取，再替换界面及执行状态。"""
        if self._execution_active or self._close_requested:
            raise ConfigurationError("测试运行或退出期间不能切换配置")
        self._validate_project_config(config)
        storage_key = self._make_project_storage_key(config)
        stored_rows = self.test_data_repository.load_rows(storage_key) if self.test_data_repository else ()

        self.loaded_config = config.to_mapping()
        self.selection_service.load_project(config)
        self.test_execution_service.clear_results()
        self._workflow_logs.clear()
        self._active_pn = ""
        self._execution_item_ids = ()
        self._next_test_index = 0
        self._run_had_failures = False
        self._project_storage_key = storage_key
        self._initialize_full_project_table()
        self._restore_persisted_data(stored_rows)
        self._build_config_menu()
        self.ui.actionNewConfig.setEnabled(True)
        self.ui.actionEditConfig.setEnabled(True)
        self.ui.actionExportHistory.setEnabled(self.test_data_repository is not None)
        self.refresh_selection_views()
        self.setWindowTitle(f"AutoTesting - {config.project.name}")
        if source_path is not None:
            self.statusBar().showMessage(
                f"当前配置: {config.project.name}；来源: {source_path}"
            )
        self.set_status_indicator_color("#00AA00")
        self._save_settings()

    def refresh_selection_views(self) -> None:
        """把共享测试项选择状态同步到单测下拉框、表格和选择窗口。"""
        self._refresh_button_tests()
        selected_ids = set(self.selection_service.selected_item_ids)

        current_item_id = self.ui.comboBox.currentData(Qt.ItemDataRole.UserRole)
        self.ui.comboBox.blockSignals(True)
        self.ui.comboBox.clear()
        for item in self.selection_service.selected_items():
            self.ui.comboBox.addItem(
                self.selection_service.display_label(item),
                userData=item.item_id,
            )
        if current_item_id in selected_ids:
            index = self.ui.comboBox.findData(current_item_id, role=Qt.ItemDataRole.UserRole)
            self.ui.comboBox.setCurrentIndex(index)
        self.ui.comboBox.setEnabled(self.ui.comboBox.count() > 0)
        self.ui.comboBox.blockSignals(False)

        for item_id, columns in self._project_columns_by_id.items():
            for column in columns:
                self.ui.tableWidget.setColumnHidden(column, item_id not in selected_ids)
        self._apply_test_item_visual_order()

        selection_window = self.child_windows.get("select_window")
        if isinstance(selection_window, TestSelectionWindow):
            selection_window.refresh()
        self._update_current_test_label()
        self._save_settings()

    def _refresh_button_tests(self) -> None:
        self._button_test_items = {item.item_id: item for item in self.selection_service.all_items()
                                   if item.is_button_test}
        for item_id, button in self._button_test_buttons.items():
            item = self._button_test_items.get(item_id)
            button.setVisible(item is not None)
            button.setText(item.name if item else item_id)
            button.setToolTip(f"{item_id}：独立执行，不写入表格或保存结果" if item else "")
            button.setEnabled(item is not None and not self._execution_active and not self._close_requested)

    def run_button_test(self, item_id: str) -> None:
        """独立执行按钮测试，不读取 PN 或改变常规测试进度及表格。"""
        if self._execution_active or self._close_requested or item_id not in self._button_test_items:
            return
        connect_window = self.child_windows.get("connect_window")
        if isinstance(connect_window, InstrumentConnectionWindow) and connect_window.is_busy:
            self._show_test_warning("无法开始测试", "请等待仪器连接操作完成")
            return
        item = self._button_test_items[item_id]
        issues = self.test_execution_service.validate_execution_plan([item_id])
        if issues:
            self._show_test_warning("按钮测试配置不正确", "；".join(issues.values()))
            return
        if not self._apply_execution_settings():
            return
        self.test_execution_service.reset_cancellation()
        self._button_test_item = item
        self._execution_active = True
        self._cancel_requested = False
        self._active_workflow_run_id = None
        self._set_execution_controls_enabled(False)
        self.set_status_indicator_color("#FFFF00")
        self.statusBar().showMessage(f"正在执行按钮测试：{item.name}")
        if item.step == "testWorkflowSteps" and isinstance(self.test_execution_service, TestExecutionService):
            run_id = self._prepare_workflow_monitor(item, "")
            worker = BackgroundTask(lambda: self.test_execution_service.execute_item(item_id,
                on_workflow_event=lambda event: worker.report_progress({**event, "run_id": run_id})), self)
            worker.progress.connect(self._on_workflow_progress)
        else:
            worker = BackgroundTask(lambda: self.test_execution_service.execute_item(item_id), self)
        self._worker = worker
        worker.finished.connect(self._on_button_test_finished)
        worker.start()

    @Slot()
    def _on_button_test_finished(self) -> None:
        task = self._worker
        task.wait()
        task.flush_progress()
        self._worker = None
        task.deleteLater()
        item = self._button_test_item
        self._button_test_item = None
        cancelled = isinstance(task.error, TestExecutionCancelled) or self._cancel_requested
        result = task.result
        if task.error is not None:
            result = replace(TestResult.error_result(item.item_id, item.name, item.step, str(task.error)),
                             metadata=getattr(task.error, "workflow_metadata", {}))
        if item.step == "testWorkflowSteps":
            payload = json.loads(json.dumps(asdict(result), ensure_ascii=False, default=str))
            if cancelled:
                payload.update(status="cancelled", message="按钮测试已停止")
            self._finish_workflow_monitor(payload)
        if cancelled:
            message, color = f"按钮测试已停止：{item.name}", "#FFFF00"
        else:
            passed = result.status not in {TestStatus.FAILED, TestStatus.ERROR}
            message = f"按钮测试{'通过' if passed else '失败'}：{item.name}；{result.message}"
            color = "#00AA00" if passed else "#CC0000"
        self._finish_sequence(message, color)

    def _apply_test_item_visual_order(self) -> None:
        """只移动界面表头视觉位置，逻辑列和保存顺序始终保持 YAML 原序。"""
        selected_ids = self.selection_service.selected_item_ids
        selected = set(selected_ids)
        original_ids = [item.item_id for item in self.selection_service.all_items()]
        ordered_ids = [*selected_ids, *(item_id for item_id in original_ids if item_id not in selected)]
        desired_logical_columns = [
            column
            for item_id in ordered_ids
            for column in self._project_columns_by_id.get(item_id, [])
        ]
        header = self.ui.tableWidget.horizontalHeader()
        for visual_index, logical_index in enumerate(desired_logical_columns):
            current_visual_index = header.visualIndex(logical_index)
            if current_visual_index != visual_index:
                header.moveSection(current_visual_index, visual_index)

    def get_full_project_table_snapshot(self) -> List[Dict[str, Any]]:
        """按完整项目顺序返回所有列，包括当前隐藏列，供未来导出功能使用。"""
        selected_ids = set(self.selection_service.selected_item_ids)
        row_names = [
            self.ui.tableWidget.verticalHeaderItem(row).text()
            if self.ui.tableWidget.verticalHeaderItem(row) is not None
            else ""
            for row in range(self.ui.tableWidget.rowCount())
        ]
        snapshot: List[Dict[str, Any]] = []
        for column, descriptor in enumerate(self._table_columns):
            values = []
            for row in range(self.ui.tableWidget.rowCount()):
                cell = self.ui.tableWidget.item(row, column)
                values.append(cell.text() if cell is not None else "")
            snapshot.append(
                {
                    "item_id": descriptor.item_id,
                    "name": descriptor.name,
                    "measurement_offset_hz": descriptor.measurement_offset_hz,
                    "selected": descriptor.item_id in selected_ids,
                    "row_names": list(row_names),
                    "values": values,
                }
            )
        return snapshot

    def start_testing(self) -> None:
        """从首个选测项开始，按 YAML 顺序运行，失败时按运行模式决定是否暂停。"""
        prepared = self._prepare_execution(increment_pn=self.ui.checkBox.isChecked(), restart=True)
        if prepared is None:
            return
        row, items = prepared
        self._next_test_index = 0
        self._run_sequence(row, items, 0, stop_after_one=False)

    def run_single_test(self) -> None:
        """只执行下拉框指定项目，完成后无条件暂停。"""
        prepared = self._prepare_execution(increment_pn=False, restart=False)
        if prepared is None:
            return
        row, items = prepared
        current_item_id = self.ui.comboBox.currentData(Qt.ItemDataRole.UserRole)
        item_index = next(
            (index for index, item in enumerate(items) if item.item_id == current_item_id),
            None,
        )
        if item_index is None:
            self._show_test_warning("单独测试", "请选择需要执行的测试项目")
            return
        self._run_sequence(row, items, item_index, stop_after_one=True)

    def run_next_parameter(self) -> None:
        """从暂停位置的下一项继续；合格则继续向后，不合格则再次暂停。"""
        prepared = self._prepare_execution(increment_pn=False, restart=False)
        if prepared is None:
            return
        row, items = prepared
        if self._next_test_index >= len(items):
            self.statusBar().showMessage("当前 PN 的选测项目已经全部完成")
            self.set_status_indicator_color("#CC0000" if self._run_had_failures else "#00AA00")
            return
        self._run_sequence(row, items, self._next_test_index, stop_after_one=False)

    def open_connect_window(self) -> None:
        if self._execution_active or self._close_requested:
            return
        existing_window = self.child_windows.get("connect_window")
        if existing_window is not None:
            existing_window.raise_()
            existing_window.activateWindow()
            return

        saved_addresses = self._settings.get("instrument_addresses")
        saved_selections = self._settings.get("instrument_selections")
        widget = InstrumentConnectionWindow(
            self.instrument_connection_service,
            saved_addresses if isinstance(saved_addresses, dict) else {},
            saved_selections if isinstance(saved_selections, dict) else {},
        )
        widget.address_changed.connect(self._remember_address)
        widget.selection_changed.connect(self._remember_instrument_selection)
        widget.operation_finished.connect(self._maybe_shutdown)
        widget.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self._register_child_window("connect_window", widget)
        widget.show()

    def open_select_window(self) -> None:
        if self._execution_active or self._close_requested:
            return
        existing_window = self.child_windows.get("select_window")
        if existing_window is not None:
            existing_window.raise_()
            existing_window.activateWindow()
            return

        widget = TestSelectionWindow(self.selection_service, self.refresh_selection_views)
        widget.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self._register_child_window("select_window", widget)
        widget.show()

    def _prepare_empty_project_views(self) -> None:
        self.ui.menu_2.clear()
        self._config_menu_actions.clear()
        self._config_action_group = None
        self.ui.menu_2.setEnabled(False)
        self.ui.actionNewConfig.setEnabled(False)
        self.ui.actionEditConfig.setEnabled(False)
        self.ui.actionExportHistory.setEnabled(False)
        self.ui.comboBox.clear()
        self.ui.comboBox.setEnabled(False)
        self.ui.tableWidget.clearContents()
        self.ui.tableWidget.setColumnCount(0)
        self.ui.tableWidget.setRowCount(0)
        self.ui.lineEdit.setPlaceholderText("请输入 PN 管号")
        self.ui.lineEdit_2.setPlaceholderText("前级衰减（dB）")
        self.ui.rearAttenuationEdit.setPlaceholderText("后级衰减（dB）")
        if not self.ui.lineEdit_2.text().strip():
            self.ui.lineEdit_2.setText("0")
        # 复用 Designer 中闲置的按钮，不修改自动生成代码。
        self.ui.pushButton_11.setText("停止测试")
        self.ui.pushButton_11.setEnabled(False)
        self.ui.label_6.setText("未导入项目")

    def _initialize_full_project_table(self) -> None:
        """只在导入项目时重建完整列；后续选择只隐藏列，不删除数据。"""
        table = self.ui.tableWidget
        all_items = self.selection_service.all_items()
        table.setRowCount(0)
        self._fit_pn_header_width()
        table.clearContents()
        self._project_column_by_id.clear()
        self._project_columns_by_id.clear()
        self._table_columns = []
        for item in all_items:
            self._table_columns.extend(self._table_columns_for_item(item))

        table.setColumnCount(len(self._table_columns))
        for column, descriptor in enumerate(self._table_columns):
            item = next(item for item in all_items if item.item_id == descriptor.item_id)
            self._project_columns_by_id.setdefault(item.item_id, []).append(column)
            self._project_column_by_id.setdefault(item.item_id, column)
            header = QTableWidgetItem(descriptor.name)
            header.setData(Qt.ItemDataRole.UserRole, item.item_id)
            header.setToolTip(f"ID: {item.item_id}\n测试步骤: {item.step or '未配置'}")
            table.setHorizontalHeaderItem(column, header)
        table.horizontalHeader().refresh_height()

    def _table_columns_for_item(self, item: TestItem) -> List[_ProjectTableColumn]:
        if item.is_button_test:
            return []
        if item.step == "testWorkflowSteps":
            columns = workflow_columns(item)
            if columns:
                return [_ProjectTableColumn(item.item_id, name, measurement_key=key, match_field=field, match_value=value)
                        for key, name, field, value in columns]
        if item.step != "testPNSteps":
            return [_ProjectTableColumn(item.item_id, self.selection_service.display_label(item))]

        offsets = item.parameters.get("PNOffsetsHz")
        if not isinstance(offsets, (list, tuple)) or not offsets:
            raise ConfigurationError(f"测试项 {item.item_id} 的 PNOffsetsHz 必须是非空偏移点列表")
        if any(isinstance(value, bool) for value in offsets):
            raise ConfigurationError(f"测试项 {item.item_id} 的 PNOffsetsHz 必须是数值")
        try:
            configured_offsets = tuple(float(value) for value in offsets)
        except (TypeError, ValueError) as exc:
            raise ConfigurationError(f"测试项 {item.item_id} 的 PNOffsetsHz 配置不正确") from exc
        if any(not math.isfinite(offset) or offset <= 0 for offset in configured_offsets):
            raise ConfigurationError(
                f"测试项 {item.item_id} 的 PNOffsetsHz 必须是大于 0 的有限数值"
            )
        if len(configured_offsets) != len(set(configured_offsets)):
            raise ConfigurationError(f"测试项 {item.item_id} 的 PNOffsetsHz 不能包含重复偏移点")
        frequency_name = self._format_rf_frequency(float(item.parameters.get("SSFreq", 0)))
        return [
            _ProjectTableColumn(
                item.item_id,
                f"PN{frequency_name}_{self._format_offset(offset)}",
                offset,
            )
            for offset in configured_offsets
        ]

    def _prepare_execution(
        self,
        increment_pn: bool,
        restart: bool,
    ) -> Optional[Tuple[int, List[TestItem]]]:
        if self._execution_active or self._close_requested:
            return None
        connect_window = self.child_windows.get("connect_window")
        if isinstance(connect_window, InstrumentConnectionWindow) and connect_window.is_busy:
            self._show_test_warning("无法开始测试", "请等待仪器连接操作完成")
            return None
        if not self.selection_service.has_project:
            self._show_test_warning("无法开始测试", "请先导入项目 YAML 配置")
            return None
        items = self.selection_service.selected_items()
        if not items:
            self._show_test_warning("无法开始测试", "当前没有选中的测试项目")
            return None

        pn = self._read_pn(increment=increment_pn)
        if pn is None:
            return None
        if not self._apply_execution_settings():
            return None

        item_ids = tuple(item.item_id for item in items)
        context_changed = pn != self._active_pn or item_ids != self._execution_item_ids
        if restart or context_changed:
            self.test_execution_service.clear_results()
            self._next_test_index = 0
            self._run_had_failures = False
        self._active_pn = pn
        self._execution_item_ids = item_ids
        try:
            row = self._ensure_pn_row(pn)
        except Exception as exc:
            self._show_test_warning("无法开始测试", str(exc))
            return None
        self.ui.tableWidget.setCurrentCell(row, 0)
        return row, items

    def _apply_execution_settings(self) -> bool:
        front_attenuation_db = self._read_attenuation_db(self.ui.lineEdit_2, "前级衰减")
        rear_attenuation_db = self._read_attenuation_db(self.ui.rearAttenuationEdit, "后级衰减")
        if front_attenuation_db is None or rear_attenuation_db is None:
            return False
        try:
            self.test_execution_service.set_front_attenuation_db(front_attenuation_db)
            self.test_execution_service.set_analyzer_amplitude_offset_db(rear_attenuation_db)
        except Exception as exc:
            self._show_test_warning("衰减补偿不正确", str(exc))
            return False
        delay_ticks = self._delay_ticks_from_text()
        if delay_ticks is None:
            self._show_test_warning("测试延时不正确", "测试延时必须为 0.00～5.00 秒，最多两位小数")
            return False
        self.ui.DelayhorizontalSlider.setValue(delay_ticks)
        self.ui.DelaylineEdit_3.setText(f"{delay_ticks / 100:.2f}")
        try:
            self.test_execution_service.set_measurement_delay_seconds(delay_ticks / 100.0)
        except Exception as exc:
            self._show_test_warning("测试延时不正确", str(exc))
            return False
        return True

    def _read_pn(self, increment: bool) -> Optional[str]:
        raw_value = self.ui.lineEdit.text().strip()
        if not raw_value:
            self._show_test_warning("PN 管号为空", "请输入 PN 管号后再开始测试")
            return None
        if not increment:
            return raw_value
        try:
            incremented = int(raw_value) + 1
        except ValueError:
            self._show_test_warning("PN 自增失败", "勾选 PN 自增时，PN 管号必须是整数")
            return None
        if incremented < 0:
            self._show_test_warning("PN 自增失败", "PN 管号自增后的值不能小于 0")
            return None
        next_value = str(incremented).zfill(len(raw_value))
        self.ui.lineEdit.setText(next_value)
        return next_value

    def _read_attenuation_db(self, widget: QLineEdit, label: str) -> Optional[float]:
        raw_value = widget.text().strip()
        try:
            attenuation_db = float(raw_value)
        except ValueError:
            self._show_test_warning("衰减补偿不正确", f"{label}必须是 dB 数值")
            return None
        if not math.isfinite(attenuation_db):
            self._show_test_warning("衰减补偿不正确", f"{label}必须是有限数值")
            return None
        if not -200.0 <= attenuation_db <= 200.0:
            self._show_test_warning("衰减补偿不正确", f"{label}必须在 -200～200 dB 范围内")
            return None
        return attenuation_db

    def _ensure_pn_row(self, pn: str, persist: bool = True) -> int:
        table = self.ui.tableWidget
        for row in range(table.rowCount()):
            header = table.verticalHeaderItem(row)
            if header is not None and header.text() == pn:
                return row
        row = table.rowCount()
        table.insertRow(row)
        table.setVerticalHeaderItem(row, QTableWidgetItem(pn))
        self._fit_pn_header_width()
        if persist and self.test_data_repository is not None and self._project_storage_key:
            self.test_data_repository.ensure_row(self._project_storage_key, pn)
        return row

    def _fit_pn_header_width(self) -> None:
        table = self.ui.tableWidget
        metrics = table.verticalHeader().fontMetrics()
        width = max(
            (metrics.horizontalAdvance(table.verticalHeaderItem(row).text()) + 16
             for row in range(table.rowCount())
             if table.verticalHeaderItem(row) is not None),
            default=60,
        )
        table.verticalHeader().setFixedWidth(max(60, width))

    def _run_sequence(
        self,
        row: int,
        items: Sequence[TestItem],
        start_index: int,
        stop_after_one: bool,
    ) -> None:
        plan = items[start_index:start_index + 1] if stop_after_one else items[start_index:]
        issues = self.test_execution_service.validate_execution_plan(item.item_id for item in plan)
        if issues:
            self._show_test_warning("执行顺序或依赖不正确", "；".join(issues.values()))
            return
        self.test_execution_service.reset_cancellation()
        self._execution_active = True
        self._cancel_requested = False
        self._sequence_items = list(items)
        self._sequence_row = row
        self._next_test_index = start_index
        self._stop_after_one = stop_after_one
        self._full_speed = self.ui.checkBox_2.isChecked()
        self._set_execution_controls_enabled(False)
        self.set_status_indicator_color("#FFFF00")
        self._start_next_item()

    def _start_next_item(self) -> None:
        item = self._sequence_items[self._next_test_index]
        self._show_current_item(item, self._sequence_row)
        self.statusBar().showMessage(
            f"正在测试 PN {self._active_pn}：{item.name} "
            f"({self._next_test_index + 1}/{len(self._sequence_items)})"
        )
        self._active_workflow_run_id = None
        if item.step == "testWorkflowSteps" and isinstance(self.test_execution_service, TestExecutionService):
            run_id = self._prepare_workflow_monitor(item, self._active_pn)

            def execute():
                return self.test_execution_service.execute_item(item.item_id,
                    on_workflow_event=lambda event: worker.report_progress({**event, "run_id": run_id}))

            worker = BackgroundTask(execute, self)
            worker.progress.connect(self._on_workflow_progress)
            self._worker = worker
        else:
            self._worker = BackgroundTask(lambda: self.test_execution_service.execute_item(item.item_id), self)
        self._worker.finished.connect(self._on_item_finished)
        self._worker.start()

    @Slot()
    def _on_item_finished(self) -> None:
        task = self._worker
        task.wait()
        task.flush_progress()
        self._worker = None
        task.deleteLater()
        item = self._sequence_items[self._next_test_index]
        if isinstance(task.error, TestExecutionCancelled):
            message = "测试已停止，可单独重测当前项或继续下一参数"
            color = "#FFFF00"
            if item.step == "testWorkflowSteps" and isinstance(self.test_execution_service, TestExecutionService):
                result = self.test_execution_service.result(item.item_id)
                payload = json.loads(json.dumps(asdict(result), ensure_ascii=False, default=str))
                payload.update(status="cancelled", message="流程已取消；中断记录保留，原结果未覆盖")
                self._workflow_logs[(self._project_storage_key, self._active_pn, item.item_id)] = payload
                self._finish_workflow_monitor(payload)
                try:
                    if self.test_data_repository is not None:
                        self.test_data_repository.save_attempt(self._project_storage_key, self._active_pn,
                                                               self._make_attempt_trace(item, result, payload))
                        message += "；中断日志已保存"
                except Exception as exc:
                    message = f"测试已停止，但中断日志保存失败: {exc}"
                    color = "#CC0000"
            self._finish_sequence(message, color)
            return
        result = task.result
        if task.error is not None:
            result = TestResult.error_result(item.item_id, item.name, item.step, str(task.error))
            if item.step == "testWorkflowSteps" and isinstance(self.test_execution_service, TestExecutionService):
                try:
                    result = self.test_execution_service.result(item.item_id)
                except ConfigurationError:
                    pass
        if item.step == "testWorkflowSteps":
            self._finish_workflow_monitor(json.loads(json.dumps(asdict(result), ensure_ascii=False, default=str)))
        previous_cells = {
            column: (QTableWidgetItem(current) if current is not None else None)
            for column in self._project_columns_by_id.get(item.item_id, [])
            for current in [self.ui.tableWidget.item(self._sequence_row, column)]
        }
        try:
            self._write_test_result(self._sequence_row, item, result)
        except Exception as exc:
            for column, previous in previous_cells.items():
                if previous is None:
                    self.ui.tableWidget.takeItem(self._sequence_row, column)
                else:
                    self.ui.tableWidget.setItem(self._sequence_row, column, previous)
            self._run_had_failures = True
            self._finish_sequence(f"测量完成，但自动保存失败，已停止：{exc}", "#CC0000")
            return
        self._next_test_index += 1
        failed = result.status in {TestStatus.FAILED, TestStatus.ERROR}
        self._run_had_failures |= failed
        if self._cancel_requested:
            self._finish_sequence("测试已停止，已完成结果已保存", "#FFFF00")
            return
        if self._stop_after_one:
            self._finish_sequence(
                f"单独测试完成并暂停：{item.name}；{result.message or result.status.value}",
                "#CC0000" if failed else "#FFFF00",
            )
            return
        if failed and item.pause_on_failure and not self._full_speed:
            self._finish_sequence(
                f"测试不合格，已暂停：{item.name}；{result.message or result.status.value}", "#CC0000",
            )
            return
        if self._next_test_index < len(self._sequence_items):
            self._start_next_item()
            return
        summary = "存在不合格项目" if self._run_had_failures else "全部合格"
        self._finish_sequence(
            f"PN {self._active_pn} 测试完成：{summary}",
            "#CC0000" if self._run_had_failures else "#00AA00",
        )

    def cancel_testing(self) -> None:
        if not self._execution_active:
            return
        self._cancel_requested = True
        self.test_execution_service.request_cancel()
        self.ui.pushButton_11.setEnabled(False)
        self.statusBar().showMessage("正在停止测试，等待当前仪器操作返回并关闭输出…")

    def _finish_sequence(self, message: str, color: str) -> None:
        self._execution_active = False
        self._active_workflow_run_id = None
        self._set_execution_controls_enabled(not self._close_requested)
        self.set_status_indicator_color(color)
        self.statusBar().showMessage(message)
        self._maybe_shutdown()

    def _write_test_result(self, row: int, item: TestItem, result: TestResult) -> None:
        self._write_test_result_cells(row, item, result)
        if item.step == "testWorkflowSteps":
            payload = json.loads(json.dumps(asdict(result), ensure_ascii=False, default=str))
            pn_item = self.ui.tableWidget.verticalHeaderItem(row)
            if pn_item is not None:
                self._workflow_logs[(self._project_storage_key, pn_item.text(), item.item_id)] = payload
            for column in self._project_columns_by_id.get(item.item_id, []):
                cell = self.ui.tableWidget.item(row, column)
                if cell is not None:
                    cell.setData(Qt.ItemDataRole.UserRole, payload)

    def show_workflow_log(self, row: int, column: int) -> None:
        if not 0 <= column < len(self._table_columns):
            return
        item_id = self._table_columns[column].item_id
        if self.config_service.get_test_item(item_id).step != "testWorkflowSteps":
            return
        cell = self.ui.tableWidget.item(row, column)
        pn_item = self.ui.tableWidget.verticalHeaderItem(row)
        payload = self._workflow_logs.get((self._project_storage_key, pn_item.text(), item_id)) if pn_item else None
        if not payload and self.test_data_repository is not None:
            if pn_item is not None:
                try:
                    for attempt in self.test_data_repository.load_attempts(self._project_storage_key, pn_item.text(), limit=10000):
                        if attempt.trace.item_id == item_id and attempt.trace.result_json:
                            payload = json.loads(attempt.trace.result_json)
                            break
                except Exception as exc:
                    self.statusBar().showMessage(f"读取流程日志失败: {exc}")
                    return
        if not payload and cell is not None:
            payload = cell.data(Qt.ItemDataRole.UserRole)
        if payload:
            WorkflowLogDialog(payload, self).exec()
        else:
            self.statusBar().showMessage("此单元格暂无流程执行日志")

    def _prepare_workflow_monitor(self, item, pn):
        run_id = uuid4().hex
        self._active_workflow_run_id = run_id
        monitor = self.child_windows.get("workflow_monitor")
        if not isinstance(monitor, WorkflowMonitorDialog):
            monitor = WorkflowMonitorDialog(self)
            monitor.cancel_requested.connect(self.cancel_testing)
            self._register_child_window("workflow_monitor", monitor)
        monitor.set_workflow(item, pn)
        self._workflow_monitor_action.setEnabled(True)
        return run_id

    def open_workflow_monitor(self):
        monitor = self.child_windows.get("workflow_monitor")
        if isinstance(monitor, WorkflowMonitorDialog):
            monitor.show()
            monitor.raise_()
            monitor.activateWindow()

    @Slot(object)
    def _on_workflow_progress(self, event):
        if not self._execution_active or event.get("run_id") != self._active_workflow_run_id:
            return
        monitor = self.child_windows.get("workflow_monitor")
        if isinstance(monitor, WorkflowMonitorDialog):
            monitor.update_progress(event)
        loops = "；".join(f"{name}: {frame['index']}/{frame['count']}" for name, frame in event.get("loops", {}).items())
        self.statusBar().showMessage(f"流程步骤 {event.get('path', '')}：{event.get('label', '')} " + loops)

    def _finish_workflow_monitor(self, payload):
        monitor = self.child_windows.get("workflow_monitor")
        if isinstance(monitor, WorkflowMonitorDialog):
            monitor.finish(payload)

    def _write_test_result_cells(self, row: int, item: TestItem, result: TestResult) -> None:
        columns = self._project_columns_by_id.get(item.item_id, [])
        stored_cells: List[StoredTestCell] = []
        if item.step == "testPNSteps" or any(self._table_columns[column].measurement_key is not None for column in columns):
            points_by_offset = {
                float(point.metadata["offset_hz"]): point
                for point in result.measurements
                if "offset_hz" in point.metadata
            }
            for column in columns:
                descriptor = self._table_columns[column]
                point = (next((point for point in result.measurements if point.metadata.get(descriptor.match_field) == descriptor.match_value), None)
                         if descriptor.measurement_key is not None else points_by_offset.get(float(descriptor.measurement_offset_hz or 0)))
                if point is None:
                    self._set_error_cell(row, column, result.message or "测量点缺失")
                    stored_cells.append(
                        self._make_stored_cell(
                            column,
                            item.item_id,
                            "错误",
                            None,
                            "",
                            TestStatus.ERROR,
                            result.message or "相噪测量点缺失",
                        )
                    )
                else:
                    self._set_result_cell(
                        row,
                        column,
                        point.value,
                        point.unit,
                        point.passed,
                        result.message,
                    )
                    stored_cells.append(
                        self._make_stored_cell(
                            column,
                            item.item_id,
                            format(float(point.value), ".6g"),
                            point.value,
                            point.unit,
                            self._status_from_passed(point.passed),
                            result.message,
                        )
                    )
            self._persist_cells(stored_cells, item, result)
            return

        if not columns:
            return
        if result.value is None:
            self._set_error_cell(row, columns[0], result.message or "测试没有返回数值")
            self._persist_cells(
                [
                    self._make_stored_cell(
                        columns[0],
                        item.item_id,
                        "错误",
                        None,
                        result.unit,
                        TestStatus.ERROR,
                        result.message or "测试没有返回数值",
                    )
                ], item, result
            )
            return
        self._set_result_cell(
            row,
            columns[0],
            result.value,
            result.unit,
            result.passed,
            result.message,
        )
        self._persist_cells(
            [
                self._make_stored_cell(
                    columns[0],
                    item.item_id,
                    format(float(result.value), ".6g"),
                    result.value,
                    result.unit,
                    result.status,
                    result.message,
                )
            ], item, result
        )

    def _set_result_cell(
        self,
        row: int,
        column: int,
        value: float,
        unit: str,
        passed: Optional[bool],
        message: str,
    ) -> None:
        cell = QTableWidgetItem(format(float(value), ".6g"))
        cell.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
        cell.setToolTip(f"{message}\n单位：{unit}".strip())
        if passed is True:
            cell.setForeground(QColor("#008000"))
        elif passed is False:
            cell.setForeground(QColor("#CC0000"))
        self.ui.tableWidget.setItem(row, column, cell)

    def _set_error_cell(self, row: int, column: int, message: str) -> None:
        cell = QTableWidgetItem("错误")
        cell.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
        cell.setForeground(QColor("#CC0000"))
        cell.setToolTip(message)
        self.ui.tableWidget.setItem(row, column, cell)

    def _show_current_item(self, item: TestItem, row: int) -> None:
        index = self.ui.comboBox.findData(item.item_id, role=Qt.ItemDataRole.UserRole)
        if index >= 0:
            self.ui.comboBox.setCurrentIndex(index)
        self.ui.label_6.setText(self.selection_service.display_label(item))
        columns = self._project_columns_by_id.get(item.item_id, [])
        if columns:
            self.ui.tableWidget.setCurrentCell(row, columns[0])
            current_cell = self.ui.tableWidget.item(row, columns[0])
            if current_cell is not None:
                self.ui.tableWidget.scrollToItem(current_cell)

    def _make_stored_cell(
        self,
        column: int,
        item_id: str,
        display_text: str,
        numeric_value: Optional[float],
        unit: str,
        status: TestStatus,
        message: str,
    ) -> StoredTestCell:
        return StoredTestCell(
            column_key=self._table_columns[column].column_key,
            item_id=item_id,
            display_text=display_text,
            numeric_value=numeric_value,
            unit=unit,
            status=status.value,
            message=message,
        )

    def _persist_cells(
        self, cells: Sequence[StoredTestCell], item: TestItem, result: TestResult,
    ) -> None:
        if self.test_data_repository is None or not cells:
            return
        self.test_data_repository.save_cells(self._project_storage_key, self._active_pn, cells,
                                             self._make_attempt_trace(item, result))

    def _make_attempt_trace(self, item, result, payload=None):
        config_bytes = json.dumps(
            self.config_service.config.to_mapping(), ensure_ascii=False,
            sort_keys=True, separators=(",", ":"), default=str,
        ).encode("utf-8")
        payload = asdict(result) if payload is None else payload
        return TestAttemptTrace(
            item_id=item.item_id,
            item_name=item.name,
            step=item.step,
            status=payload.get("status", result.status.value),
            message=payload.get("message", result.message),
            config_sha256=hashlib.sha256(config_bytes).hexdigest(),
            result_json=json.dumps(payload, ensure_ascii=False, separators=(",", ":"), default=str),
        )

    def _restore_persisted_data(self, stored_rows: Sequence[StoredTestRow]) -> None:
        columns_by_key = {
            descriptor.column_key: column
            for column, descriptor in enumerate(self._table_columns)
        }
        for stored_row in stored_rows:
            row = self._ensure_pn_row(stored_row.pn, persist=False)
            for stored_cell in stored_row.cells:
                column = columns_by_key.get(stored_cell.column_key)
                if column is None:
                    continue
                cell = QTableWidgetItem(stored_cell.display_text)
                cell.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                cell.setToolTip(
                    f"{stored_cell.message}\n单位：{stored_cell.unit}".strip()
                )
                if stored_cell.status == TestStatus.PASSED.value:
                    cell.setForeground(QColor("#008000"))
                elif stored_cell.status in {
                    TestStatus.FAILED.value,
                    TestStatus.ERROR.value,
                }:
                    cell.setForeground(QColor("#CC0000"))
                self.ui.tableWidget.setItem(row, column, cell)

    @staticmethod
    def _status_from_passed(passed: Optional[bool]) -> TestStatus:
        if passed is True:
            return TestStatus.PASSED
        if passed is False:
            return TestStatus.FAILED
        return TestStatus.MEASURED

    @staticmethod
    def _make_project_storage_key(config: ProjectConfig) -> str:
        return f"{config.project.name}\x1f{config.project.version}"

    def _set_execution_controls_enabled(self, enabled: bool) -> None:
        self.serial_controller.set_enabled(enabled)
        for item_id, button in self._button_test_buttons.items():
            button.setEnabled(enabled and item_id in self._button_test_items)
        for widget in (
            self.ui.pushButton, self.ui.pushButton_2, self.ui.pushButton_3,
            self.ui.pushButton_9, self.ui.pushButton_10, self.ui.lineEdit,
            self.ui.lineEdit_2, self.ui.rearAttenuationEdit, self.ui.checkBox, self.ui.checkBox_2,
            self.ui.DelayhorizontalSlider, self.ui.DelaylineEdit_3,
        ):
            widget.setEnabled(enabled)
        self.ui.comboBox.setEnabled(enabled and self.ui.comboBox.count() > 0)
        self.ui.pushButton_11.setEnabled(self._execution_active and not self._cancel_requested)
        self.ui.actiondaoru.setEnabled(enabled)
        self.ui.actionNewConfig.setEnabled(enabled and bool(self.config_service.configs))
        self.ui.actionEditConfig.setEnabled(enabled and bool(self.config_service.configs))
        self.ui.actionExportHistory.setEnabled(
            enabled and bool(self.config_service.configs) and self.test_data_repository is not None
        )
        self.ui.menu_2.setEnabled(enabled and bool(self.config_service.configs))
        for widget in self.child_windows.values():
            widget.setEnabled(enabled or isinstance(widget, WorkflowMonitorDialog))

    def _show_test_warning(self, title: str, message: str) -> None:
        self.set_status_indicator_color("#CC0000")
        self.statusBar().showMessage(message)
        QMessageBox.warning(self, title, message)

    @staticmethod
    def _format_rf_frequency(frequency_mhz: float) -> str:
        if frequency_mhz <= 0 or not math.isfinite(frequency_mhz):
            raise ConfigurationError(f"PN 测试 SSFreq 必须是正数: {frequency_mhz}")
        if frequency_mhz >= 1000:
            return f"{format(frequency_mhz / 1000.0, 'g')}GHz"
        return f"{format(frequency_mhz, 'g')}MHz"

    @staticmethod
    def _format_offset(offset_hz: float) -> str:
        if offset_hz >= 1000 and offset_hz % 1000 == 0:
            return f"{format(offset_hz / 1000.0, 'g')}KHz"
        return f"{format(offset_hz, 'g')}Hz"

    def _build_config_menu(self) -> None:
        """用 menu_2 展示当前 YAML 文件中的全部项目配置。"""
        menu = self.ui.menu_2
        menu.clear()
        configs = self.config_service.configs
        menu.setEnabled(bool(configs))
        self._config_menu_actions.clear()
        self._config_action_group = QActionGroup(menu)
        self._config_action_group.setExclusive(True)

        for index, config in enumerate(configs):
            action = menu.addAction(config.project.name)
            action.setCheckable(True)
            action.setChecked(index == self.config_service.active_config_index)
            action.setData(index)
            action.setToolTip(
                f"版本: {config.project.version or '-'}\n{config.project.description}"
            )
            action.triggered.connect(
                lambda checked=False, config_index=index: self._select_imported_config(
                    config_index
                ) if checked else None
            )
            self._config_action_group.addAction(action)
            self._config_menu_actions[index] = action

    def _select_imported_config(self, config_index: int) -> None:
        """切换活动配置，并同步重建测试项、表格与持久化数据视图。"""
        if self._execution_active or self._close_requested:
            self._sync_config_menu_selection()
            return
        if config_index == self.config_service.active_config_index:
            return
        try:
            with self.config_service.transaction():
                config = self.config_service.select_config(config_index)
                self.load_project_config(config, self.config_service.current_path)
            self.statusBar().showMessage(f"已切换配置: {config.project.name}")
        except Exception as exc:
            self._sync_config_menu_selection()
            self.set_status_indicator_color("#CC0000")
            QMessageBox.critical(self, "切换配置失败", str(exc))

    def _sync_config_menu_selection(self) -> None:
        active_index = self.config_service.active_config_index
        for index, action in self._config_menu_actions.items():
            action.blockSignals(True)
            action.setChecked(index == active_index)
            action.blockSignals(False)

    def _update_current_test_label(self, _index: int = -1) -> None:
        if self.ui.comboBox.count() == 0:
            text = "未选择测试项" if self.selection_service.has_project else "未导入项目"
        else:
            text = self.ui.comboBox.currentText()
        self.ui.label_6.setText(text)

    def _register_child_window(self, window_name: str, widget: QWidget) -> None:
        self.child_windows[window_name] = widget
        widget.destroyed.connect(lambda *_args, name=window_name: self.child_windows.pop(name, None))

    def closeEvent(self, event) -> None:
        self._save_settings()
        if not self._shutdown_complete:
            event.ignore()
            self._close_requested = True
            if self._execution_active:
                self.cancel_testing()
            self._set_execution_controls_enabled(False)
            self._maybe_shutdown()
            return
        for widget in list(self.child_windows.values()):
            widget.close()
        super().closeEvent(event)

    @Slot()
    def _maybe_shutdown(self) -> None:
        if not self._close_requested or self._execution_active or self._shutdown_worker is not None:
            return
        connect_window = self.child_windows.get("connect_window")
        if isinstance(connect_window, InstrumentConnectionWindow) and connect_window.is_busy:
            self.statusBar().showMessage("正在退出，等待仪器连接操作完成…")
            return
        self.serial_controller.shutdown()
        self.statusBar().showMessage("正在关闭输出并释放仪器连接…")
        self._shutdown_worker = BackgroundTask(self.instrument_connection_service.shutdown, self)
        self._shutdown_worker.finished.connect(self._on_shutdown_finished)
        self._shutdown_worker.start()

    @Slot()
    def _on_shutdown_finished(self) -> None:
        task = self._shutdown_worker
        task.wait()
        errors = [str(task.error)] if task.error else task.result
        task.deleteLater()
        self._shutdown_worker = None
        self._shutdown_complete = True
        if errors:
            QMessageBox.warning(self, "退出时仪器清理失败", "\n".join(errors))
        self.close()
