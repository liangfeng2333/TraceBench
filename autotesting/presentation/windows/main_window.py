"""主窗口及其子窗口的界面编排。"""

import hashlib
import json
import logging
import math
import re
import time
from collections import Counter, defaultdict
from copy import deepcopy
from dataclasses import asdict, dataclass, replace
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple
from uuid import uuid4

from PySide6.QtCore import QSize, QTimer, Qt, Signal, Slot
from PySide6.QtGui import QAction, QActionGroup, QColor, QDoubleValidator, QIcon, QKeySequence
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QFileDialog,
    QHeaderView,
    QMainWindow,
    QLineEdit,
    QLabel,
    QMessageBox,
    QPushButton,
    QTableWidgetItem,
    QSizePolicy,
    QWidget,
)

from autotesting import APP_NAME
from autotesting.application.config_service import ConfigService
from autotesting.application.instrument_connection_service import InstrumentConnectionService
from autotesting.application.method_templates import NOISE_FIGURE_METHOD
from autotesting.application.noise_figure import NoiseFigureSettings
from autotesting.application.ports import TestDataRepository
from autotesting.application.report_data import (
    SN_KEYWORDS, parse_report_input, report_result_columns, report_row_fields,
)
from autotesting.application.test_execution_service import TestExecutionService
from autotesting.application.rf_test_steps import TestExecutionCancelled
from autotesting.application.test_selection_service import TestSelectionService
from autotesting.application.workflow_noise_figure import noise_figure_plans
from autotesting.domain.models import (
    BUTTON_TEST_IDS, POWER_SETTING_KEYS, ConfigurationError, ProjectConfig, ProjectInfo, TestItem,
    validate_power_settings,
)
from autotesting.domain.test_data import StoredTestCell, StoredTestRow, TestAttemptTrace
from autotesting.infrastructure.app_settings_repository import AppSettingsRepository
from autotesting.infrastructure.csv_table_export import export_table_csv
from autotesting.infrastructure.word_report_export import (
    REPORT_TEMPLATES_DIRECTORY, export_word_reports, load_report_template,
)
from autotesting.infrastructure.yaml_method_repository import TestMethodLibrary
from autotesting.presentation.background_task import BackgroundTask
from autotesting.presentation.theme import set_role
from autotesting.presentation.workflow_prompt import WorkflowPromptController
from autotesting.presentation.serial_port_controller import SerialPortController
from autotesting.presentation.shortcut_bindings import MainWindowShortcuts, validate_bindings
from autotesting.presentation.result_curve_data import RESULT_STATUS_ROLE, RESULT_UNIT_ROLE, RESULT_VALUE_ROLE, capture_result_curves
from autotesting.domain.test_results import TestResult, TestStatus
from autotesting.presentation.generated.main_window_ui import Ui_MainWindow as MainWindowUi
from autotesting.presentation.windows.instrument_connection_window import InstrumentConnectionWindow
from autotesting.presentation.windows.noise_figure_window import NoiseFigureDialog
from autotesting.presentation.windows.config_editor_window import ConfigEditorDialog
from autotesting.presentation.windows.method_library_window import MethodLibraryDialog
from autotesting.presentation.windows.project_library_window import ProjectLibraryDialog
from autotesting.presentation.windows.operation_progress import run_with_progress
from autotesting.presentation.windows.report_export_dialog import ReportExportDialog
from autotesting.presentation.windows.power_settings_window import ProjectPowerSettingsDialog
from autotesting.presentation.windows.workflow_log_window import WorkflowLogDialog
from autotesting.presentation.windows.workflow_monitor_window import WorkflowMonitorDialog
from autotesting.presentation.windows.serial_terminal_window import SerialTerminalWindow
from autotesting.presentation.windows.shortcut_window import ShortcutWindow
from autotesting.presentation.windows.attached_tool_window import AttachedToolWindow
from autotesting.presentation.windows.menu_title_bar import MenuTitleBar
from autotesting.presentation.windows.feedback_widgets import EmptyState, ResultCellDelegate
from autotesting.presentation.windows.result_table_controls import ResultTableControls
from autotesting.application.workflow_modules import workflow_columns
from autotesting.presentation.windows.test_selection_window import TestSelectionWindow
from autotesting.presentation.windows.wrapped_header import WrappedHeader
from autotesting.runtime_paths import data_directory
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

    closing = Signal()
    closed = Signal()

    def __init__(
        self,
        config_service: ConfigService,
        selection_service: Optional[TestSelectionService] = None,
        instrument_connection_service: Optional[InstrumentConnectionService] = None,
        test_execution_service: Optional[TestExecutionService] = None,
        test_data_repository: Optional[TestDataRepository] = None,
        settings_repository: Optional[AppSettingsRepository] = None,
        *, project_config_path: Optional[Path] = None,
        initialize_projects: Optional[Callable[[], Path]] = None,
        update_projects: Optional[Callable[
            [Callable[[ProjectConfig], None]], Optional[Tuple[ProjectConfig, ...]],
        ]] = None,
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
        self.project_config_path = Path(project_config_path) if project_config_path is not None else data_directory() / "projects.yaml"
        self._project_exchange_directory = Path.home()
        self._settings = settings_repository.load() if settings_repository else {}
        if isinstance(self.test_execution_service, TestExecutionService):
            self.test_execution_service.noise_figure.settings = NoiseFigureSettings.from_mapping(self._settings.get("noise_figure"))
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
        self._last_test_item_id: Optional[str] = None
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
        self._project_restore_task: Optional[BackgroundTask] = None

        self.ui = MainWindowUi()
        self.ui.setupUi(self)
        self._noise_button = QPushButton("噪声校准", self.ui.deviceGroup)
        self._noise_button.setObjectName("noiseFigureButton")
        self._noise_button.setToolTip("噪声系数配置和系统校准")
        self._noise_button.clicked.connect(self.open_noise_figure)
        self.ui.compensationRow.addWidget(self._noise_button)
        self.setWindowTitle(APP_NAME)
        self.setWindowIcon(QIcon(":/theme/tracebench.svg"))
        self.title_bar = MenuTitleBar(self, self.ui.menubar)
        self.setMenuWidget(self.title_bar)
        self._initialize_workspace_feedback()
        self._workflow_monitor_action = QAction("实时流程...", self)
        self._workflow_monitor_action.setEnabled(False)
        self._workflow_monitor_action.triggered.connect(self.open_workflow_monitor)
        self.ui.menu.addAction(self._workflow_monitor_action)
        self._last_button_result = None
        self._button_result_action = self.ui.actionButtonResult
        self._button_result_action.triggered.connect(self.open_button_test_result)
        self._result_curve_data = None
        self.ui.getCurve.clicked.connect(self.generate_result_curve)
        self.ui.actionResultCurveWindow.triggered.connect(self.open_result_curve)
        self.serial_controller = SerialPortController(
            self.ui.comboBox_2, self.ui.comboBox_3, self.ui.pushButton_12,
            self._settings, self,
        )
        self.serial_controller.settings_changed.connect(self._save_settings)
        self.serial_controller.message.connect(self.statusBar().showMessage)
        self.serial_controller.error.connect(self._show_serial_error)
        self._window_menu = self.ui.menuWindow
        self._serial_window_action = self.ui.actionSerialWindow
        self._serial_window_action.toggled.connect(self._toggle_serial_window)
        self.ui.actionShortcutWindow.toggled.connect(self._toggle_shortcut_window)
        self.ui.tableWidget.addAction(self.ui.actionTestSelectedCell)
        self.ui.actionTestSelectedCell.triggered.connect(self.run_selected_cell_test)
        if isinstance(self.test_execution_service, TestExecutionService):
            self.test_execution_service.set_serial_command_sender(self.serial_controller)
            self.workflow_prompt = WorkflowPromptController(self)
            self.test_execution_service.set_workflow_prompt(self.workflow_prompt)
        self.ui.DelayhorizontalSlider.setRange(0, 500)
        delay_validator = QDoubleValidator(0.0, 5.0, 2, self)
        delay_validator.setNotation(QDoubleValidator.Notation.StandardNotation)
        self.ui.DelaylineEdit_3.setValidator(delay_validator)
        self.ui.DelayhorizontalSlider.valueChanged.connect(self._delay_slider_changed)
        self.ui.DelaylineEdit_3.editingFinished.connect(self._delay_text_finished)
        self.ui.tableWidget.setHorizontalHeader(WrappedHeader(self.ui.tableWidget))
        table = self.ui.tableWidget
        table.setHorizontalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        table.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        table_font = table.font()
        table.setFont(table_font)
        header_font = table.font()
        header_font.setPointSizeF(max(8.5, table_font.pointSizeF() - 0.5))
        table.horizontalHeader().setFont(header_font)
        vertical_header = table.verticalHeader()
        vertical_header.setFont(table_font)
        original_row_height = vertical_header.defaultSectionSize()
        vertical_header.setMinimumSectionSize(
            max(1, round(vertical_header.minimumSectionSize() * 0.7))
        )
        vertical_header.setDefaultSectionSize(max(1, round(original_row_height * 0.7)))
        vertical_header.setSectionResizeMode(QHeaderView.ResizeMode.Fixed)
        self._fit_pn_header_width()
        self.ui.menu_2.setTitle("选择配置")
        self.ui.actionManageMethods.triggered.connect(self.open_method_library)
        self.ui.actionManageProjects.triggered.connect(self.open_project_library)
        self.ui.actionExportResults.triggered.connect(self.export_current_table)
        self.ui.actionNewConfig.triggered.connect(self.open_new_config_editor)
        self.ui.actionEditConfig.triggered.connect(self.open_config_editor)
        self.power_config_button = QPushButton("电源配置", self)
        self.power_config_button.setObjectName("powerConfigButton")
        self.power_config_button.setAutoDefault(False)
        self.power_config_button.clicked.connect(self.open_power_config)
        self.ui.connectionButtons.addWidget(self.power_config_button)
        self.ui.actionExportHistory.triggered.connect(self.export_test_history)
        self.ui.comboBox.currentIndexChanged.connect(self._update_current_test_label)
        self.ui.pushButton.clicked.connect(self.start_testing)
        self.ui.pushButton_2.clicked.connect(self.run_single_test)
        self.ui.pushButton_3.clicked.connect(self.run_next_parameter)
        self.ui.pushButton_11.clicked.connect(self.cancel_testing)
        self.ui.pushButton_13.clicked.connect(self.export_current_table)
        self.ui.pushButton_13.setToolTip("导出当前项目的完整结果表（包含隐藏列）为 CSV")
        self.ui.exportReportButton.clicked.connect(self.export_test_report)
        self._button_test_item = None
        self._button_test_items = {}
        self._button_test_buttons = dict(zip(BUTTON_TEST_IDS, (
            self.ui.pushButton_4, self.ui.pushButton_5, self.ui.pushButton_6,
            self.ui.pushButton_7, self.ui.pushButton_8,
        )))
        for item_id, button in self._button_test_buttons.items():
            button.hide()
            button.clicked.connect(lambda _checked=False, key=item_id: self.run_button_test(key))
        self.ui.quickPanel.hide()
        self._prepare_empty_project_views()
        self.set_status_indicator_color("#FFFF00")
        for widget in (self.ui.lineEdit, self.ui.lineEdit_2, self.ui.rearAttenuationEdit):
            widget.textChanged.connect(self._save_settings)
        for widget in (self.ui.checkBox, self.ui.checkBox_2):
            widget.toggled.connect(self._save_settings)
        self.table_controls = ResultTableControls(self)
        self._restore_settings()
        if initialize_projects is None:
            self._restore_project()
            self._restoring_settings = False
        self.shortcuts = MainWindowShortcuts(self, self._settings.get("shortcuts"), self._activate_shortcut)
        self._update_cell_shortcut_label()
        self._fit_workspace_size(initial=True)
        self.title_bar.prepare_native_window()
        if initialize_projects is not None:
            self._start_project_restore(initialize_projects, update_projects)

    def _initialize_workspace_feedback(self):
        self._status_state = "idle"
        self._run_started_at = None
        self._run_elapsed = 0.0
        self.run_details = QLabel("等待开始")
        set_role(self.run_details, "muted")
        self.statusBar().addPermanentWidget(self.run_details)
        self._run_clock = QTimer(self)
        self._run_clock.setInterval(500)
        self._run_clock.timeout.connect(self._update_run_details)
        table = self.ui.tableWidget
        self.result_delegate = ResultCellDelegate(table)
        table.setItemDelegate(self.result_delegate)
        self.results_empty = EmptyState(table.viewport(), "还没有测试结果", "填写 SN 序列号后开始测试，结果会显示在这里。")
        self._results_feedback_timer = QTimer(self)
        self._results_feedback_timer.setSingleShot(True)
        self._results_feedback_timer.timeout.connect(self._update_results_feedback)
        self._summary_dirty = True
        self._summary_cells = {}
        self._summary_columns = defaultdict(Counter)
        table.itemChanged.connect(self._track_result_change)
        for signal in (table.model().rowsInserted, table.model().rowsRemoved, table.model().modelReset,
                       table.model().columnsInserted, table.model().columnsRemoved):
            signal.connect(self._invalidate_results_feedback)
        self.ui.label_6.setToolTip("当前测试项；运行时自动定位到对应结果列。")
        self.ui.statusPanel.setMaximumWidth(160)
        self.ui.statusPanel.setMinimumWidth(108)
        self.ui.resultsHint.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.ui.resultsHeader.setStretch(self.ui.resultsHeader.indexOf(self.ui.resultsHint), 1)
        self.ui.deviceGrid.setColumnStretch(1, 1)
        self.ui.deviceGrid.setColumnStretch(2, 1)
        self.ui.testControlGrid.setColumnStretch(1, 1)
        self.ui.quickLayout.insertStretch(0, 1)
        for index in range(4, 9):
            getattr(self.ui, f"pushButton_{index}").setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
        self.ui.lineEdit.setClearButtonEnabled(True)
        self.ui.resultsHint.setToolTip("双击编辑结果；Shift+鼠标左键双击流程结果查看日志。")
        self._schedule_results_feedback()

    def _schedule_results_feedback(self, *_):
        self._results_feedback_timer.start(0)

    def _invalidate_results_feedback(self, *_):
        self._summary_dirty = True
        self._schedule_results_feedback()

    def _track_result_change(self, cell):
        if not self._summary_dirty:
            key = (cell.row(), cell.column())
            if key in self._summary_cells:
                self._summary_columns[cell.column()][self._summary_cells.pop(key)] -= 1
            if cell.text():
                status = cell.data(RESULT_STATUS_ROLE)
                self._summary_cells[key] = status
                self._summary_columns[cell.column()][status] += 1
        self._schedule_results_feedback()

    def _update_results_feedback(self):
        table = self.ui.tableWidget
        columns = [column for column in range(table.columnCount()) if not table.isColumnHidden(column)]
        if self._summary_dirty:
            self._summary_cells.clear()
            self._summary_columns.clear()
            for row in range(table.rowCount()):
                for column in range(table.columnCount()):
                    cell = table.item(row, column)
                    if cell is not None and cell.text():
                        status = cell.data(RESULT_STATUS_ROLE)
                        self._summary_cells[(row, column)] = status
                        self._summary_columns[column][status] += 1
            self._summary_dirty = False
        totals = Counter()
        for column in columns:
            totals.update(self._summary_columns[column])
        measured = sum(totals.values()) - totals[TestStatus.PENDING.value]
        passed = totals[TestStatus.PASSED.value]
        failed = totals[TestStatus.FAILED.value] + totals[TestStatus.ERROR.value]
        visible_rows = sum(not table.isRowHidden(row) for row in range(table.rowCount()))
        pn_summary = f"{table.rowCount()} 个 SN" + (f"（显示 {visible_rows}）" if visible_rows < table.rowCount() else "")
        self.ui.resultsHint.setText(
            f"{pn_summary} · {len(columns)} 个结果列 · {measured} 个读数 · 通过 {passed} · 未通过 {failed}"
        )
        self.ui.resultsHint.setToolTip(self.ui.resultsHint.text() + "\n表头汇总包含隐藏行。多选后悬浮查看所选可见单元格的统计或 SN 差异。"
                                       "双击编辑结果，Shift+鼠标左键双击流程结果查看日志。")
        has_project = self.selection_service.has_project
        no_selection = has_project and not self.selection_service.selected_item_ids
        columns_hidden = has_project and not no_selection and not columns
        rows_hidden = bool(table.rowCount()) and not visible_rows and bool(columns)
        self.results_empty.show_message(
            table.rowCount() == 0 or not columns or rows_hidden,
            "结果行已全部隐藏" if rows_hidden else "结果列已全部隐藏" if columns_hidden else
            "尚未选择测试项" if no_selection else "还没有测试结果" if has_project else "选择项目，开始测试",
            "点击表格下方的“显示所有行”按钮，重新显示全部 SN。" if rows_hidden else
            "在“选择参数”中将需要显示的结果列移回右侧。" if columns_hidden else
            "点击“选择参数”添加选测项；独立测试通过下方按钮执行。" if no_selection else
            "填写 SN 序列号后点击“开始测试”；独立测试通过下方按钮执行。" if has_project else
            "从“文件 → 管理项目配置”导入项目，或从“选择配置”切换已有项目。",
        )

    def _update_run_details(self):
        if self._run_started_at is not None and self._status_state in {"running", "stopping"}:
            self._run_elapsed = time.monotonic() - self._run_started_at
        seconds = int(self._run_elapsed)
        elapsed = f"{seconds // 60:02}:{seconds % 60:02}"
        if self._status_state in {"idle", "ready"}:
            self.run_details.setText("输入 SN 后开始测试")
        elif self._status_state in {"running", "stopping"}:
            total = len(self._sequence_items)
            detail = (f"SN {self._active_pn} · 第 {min(self._next_test_index + 1, total)}/{total} 项"
                      if self._button_test_item is None and total else "独立测试")
            self.run_details.setText(f"{detail} · 耗时 {elapsed}")
        else:
            self.run_details.setText(f"耗时 {elapsed}")

    def _fit_workspace_size(self, *, initial=False):
        """按控件实际尺寸约束窗口，测试按钮不依赖隐藏的侧栏滚动区域。"""
        self.ensurePolished()
        self.ui.workspaceLayout.activate()
        content = self.ui.workspaceLayout.minimumSize()
        minimum = QSize(
            max(1000, content.width()),
            max(560, content.height() + self.title_bar.height() + self.statusBar().sizeHint().height()),
        )
        self.setMinimumSize(minimum)
        if initial:
            available = self.screen().availableGeometry().size() - QSize(32, 48)
            preferred = QSize(1120, 740).boundedTo(available).expandedTo(minimum)
            self.resize(preferred)

    def nativeEvent(self, event_type, message):
        title_bar = getattr(self, "title_bar", None)
        if title_bar is not None:
            handled = title_bar.native_event(event_type, message)
            if handled is not None:
                return handled
        return super().nativeEvent(event_type, message)

    def _activate_shortcut(self, key: str) -> None:
        if (self._close_requested or QApplication.activeModalWidget() is not None
                or QApplication.activeWindow() is not self):
            return
        targets = {
            "focus_pn": self.ui.lineEdit,
            "focus_test_item": self.ui.comboBox,
            "single_test": self.ui.pushButton_2,
            "start_test": self.ui.pushButton,
            "next_parameter": self.ui.pushButton_3,
            "stop_test": self.ui.pushButton_11,
            **{f"button_{index}": button for index, button in enumerate(self._button_test_buttons.values(), 1)},
        }
        if key == "test_selected_cell":
            if not self._execution_active and self.ui.actionTestSelectedCell.isEnabled():
                self.ui.actionTestSelectedCell.trigger()
            return
        target = targets.get(key)
        if target is None or not target.isEnabled() or not target.isVisibleTo(self):
            return
        if key in ("focus_pn", "focus_test_item"):
            target.setFocus(Qt.FocusReason.ShortcutFocusReason)
            if key == "focus_pn":
                target.selectAll()
            else:
                target.showPopup()
        else:
            target.click()

    def _apply_shortcut_bindings(self, bindings) -> None:
        normalized = validate_bindings(bindings)
        settings = {**self._settings, "shortcuts": normalized}
        if self.settings_repository is not None:
            self.settings_repository.save(settings)
        self._settings = settings
        self.shortcuts.set_bindings(normalized)
        self._update_cell_shortcut_label()

    def _update_cell_shortcut_label(self) -> None:
        key = QKeySequence(self.shortcuts.bindings["test_selected_cell"]).toString().replace("Return", "Enter")
        self.ui.actionTestSelectedCell.setText("测试选中单元格" + (f"\t{key}" if key else ""))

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
        # 沿用旧设置键，以便启动时恢复已保存的设备序列号和自增开关。
        self.ui.lineEdit.setText(str(self._settings.get("pn", self.ui.lineEdit.text())))
        self.ui.lineEdit_2.setText(str(self._settings.get("attenuation", self.ui.lineEdit_2.text())))
        self.ui.rearAttenuationEdit.setText(str(self._settings.get("rear_attenuation", "0")))
        self.ui.checkBox.setChecked(bool(self._settings.get("increment_pn", self.ui.checkBox.isChecked())))
        self.ui.checkBox_2.setChecked(bool(self._settings.get("full_speed", self.ui.checkBox_2.isChecked())))

    def _restore_project(self) -> None:
        legacy_path = self._settings.get("config_path")
        if self.settings_repository is not None and self.project_config_path.exists():
            path = self.project_config_path
        elif isinstance(legacy_path, str) and legacy_path:
            path = Path(legacy_path)
        else:
            return
        try:
            with self.config_service.transaction():
                if path.resolve() != self.project_config_path.resolve():
                    # 首次升级时把旧版最后使用的项目文件迁入固定目录，保留原文件。
                    self.import_project_file(path)
                    config = self.config_service.config
                else:
                    config = self.config_service.load(path, validator=self._validate_project_config)
                project_name = self._settings.get("project_name")
                if isinstance(project_name, str) and project_name in self.config_service.project_names:
                    config = self.config_service.select_project(project_name)
                if config is None:
                    self._clear_loaded_project()
                    return
                self.load_project_config(config, self.project_config_path)
            self._restore_project_selection()
        except Exception as exc:
            self.statusBar().showMessage(f"上次配置恢复失败：{exc}")
            self.set_status_indicator_color("#CC0000")

    @property
    def project_restore_pending(self) -> bool:
        return self._project_restore_task is not None

    def _start_project_restore(self, initialize_projects, update_projects) -> None:
        self._set_execution_controls_enabled(False)
        self.ui.label_6.setText("正在恢复项目…")
        self.statusBar().showMessage("正在恢复项目和测试结果…")
        self._project_restore_task = BackgroundTask(
            lambda: self._prepare_project_restore(initialize_projects, update_projects), self,
        )
        self._project_restore_task.finished.connect(self._on_project_restored)
        self._project_restore_task.start()

    def _prepare_project_restore(self, initialize_projects, update_projects):
        if update_projects is None:
            return self._read_startup_project(initialize_projects()), None
        path = self.project_config_path
        try:
            configs = update_projects(self._validate_project_config)
        except (ConfigurationError, OSError) as exc:
            if not path.is_file():
                raise
            return self._read_startup_project(path), f"随包项目更新未完成，下次启动时将重试：{exc}"
        return self._read_startup_project(path, configs), None

    def _read_startup_project(
        self, path: Path, configs: Optional[Tuple[ProjectConfig, ...]] = None,
    ) -> Tuple[Path, Tuple[ProjectConfig, ...], int, Sequence[StoredTestRow]]:
        if configs is None:
            configs = self.config_service.prepare_load(path, self._validate_project_config)
        project_name = self._settings.get("project_name")
        active_index = next((i for i, config in enumerate(configs) if config.project.name == project_name), 0)
        rows = ()
        if configs and self.test_data_repository is not None:
            rows = self.test_data_repository.load_rows(self._make_project_storage_key(configs[active_index]))
        return path, configs, active_index, rows

    @Slot()
    def _on_project_restored(self) -> None:
        task = self._project_restore_task
        task.wait()
        task.deleteLater()
        self._project_restore_task = None
        if self._close_requested:
            self._maybe_shutdown()
            return
        self.statusBar().clearMessage()
        try:
            if task.error is not None:
                raise task.error
            (path, configs, active_index, rows), update_message = task.result
            with self.config_service.transaction():
                config = self.config_service.apply_load(path, configs, active_index)
                if config is None:
                    self._clear_loaded_project()
                else:
                    self._apply_project_config(config, path, rows)
                    self._restore_project_selection()
            if update_message:
                self.statusBar().showMessage(update_message)
        except Exception as exc:
            self.statusBar().showMessage(f"上次配置恢复失败：{exc}")
            self.set_status_indicator_color("#CC0000")
        finally:
            self._restoring_settings = False
            self._update_current_test_label()
            self._set_execution_controls_enabled(True)

    def _restore_project_selection(self) -> None:
        selected = self._settings.get("selected_item_ids")
        if isinstance(selected, list):
            valid = {item.item_id for item in self.selection_service.all_items()}
            self.selection_service.set_selected(item_id for item_id in selected if item_id in valid)
            self.refresh_selection_views()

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
            self._settings["project_name"] = (self.config_service.config.project.name
                                              if self.config_service.configs else "")
        try:
            self.settings_repository.save(self._settings)
        except OSError as exc:
            self.statusBar().showMessage(f"界面设置保存失败：{exc}")

    def _show_serial_error(self, message: str) -> None:
        self.statusBar().showMessage(message)
        QMessageBox.warning(self, "串口错误", message)

    def _toggle_serial_window(self, visible: bool) -> None:
        if visible and self._close_requested:
            self._serial_window_action.setChecked(False)
            return
        window = self.child_windows.get("serial_terminal")
        if window is None and visible:
            window = SerialTerminalWindow(self.serial_controller, self)
            window.closed.connect(lambda: self._serial_window_action.setChecked(False))
            self._register_child_window("serial_terminal", window)
        if window is not None:
            window.set_panel_visible(visible)

    def _toggle_shortcut_window(self, visible: bool) -> None:
        if visible and self._close_requested:
            self.ui.actionShortcutWindow.setChecked(False)
            return
        window = self.child_windows.get("shortcuts")
        if window is None and visible:
            window = ShortcutWindow(self.shortcuts, self._apply_shortcut_bindings, self)
            window.closed.connect(lambda: self.ui.actionShortcutWindow.setChecked(False))
            self._register_child_window("shortcuts", window)
        if window is not None:
            window.set_panel_visible(visible)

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

    def set_status_indicator_color(self, color: str, text: str = "●", *, state=None) -> None:
        self.ui.label_3.setText(text)
        self.ui.label_3.setStyleSheet(f"color: {color}; font-size: 18px;")
        if state is None:
            state = ("running" if self._execution_active else "idle") if color.upper() == "#FFFF00" else (
                "completed" if color.upper() in {"#00AA00", "#008000"} else "failed")
        presentations = {
            "idle": ("待机", "#64748b", "idle"), "ready": ("就绪", "#147d57", "ready"),
            "running": ("运行中", "#1d4ed8", "running"), "stopping": ("正在停止", "#a56b12", "idle"),
            "completed": ("已完成", "#147d57", "ready"), "failed": ("未通过 / 报错", "#b42332", "error"),
            "stopped": ("已停止", "#a56b12", "idle"),
        }
        if state == "running" and self._status_state not in {"running", "stopping"}:
            self._run_started_at, self._run_elapsed = time.monotonic(), 0.0
            self._run_clock.start()
        elif state not in {"running", "stopping"}:
            if self._status_state in {"running", "stopping"} and self._run_started_at is not None:
                self._run_elapsed = time.monotonic() - self._run_started_at
            self._run_clock.stop()
            self.result_delegate.set_active()
        self._status_state = state
        if state in {"idle", "ready"}:
            self._run_elapsed = 0.0
        label, foreground, tone = presentations[state]
        self.ui.statusText.setText(label)
        self.ui.statusText.setStyleSheet(f"color: {foreground};")
        self.ui.statusPanel.setProperty("statusTone", tone)
        set_role(self.ui.statusPanel, "toolbar")
        self._update_run_details()

    def open_method_library(self) -> None:
        if self._execution_active or self._close_requested:
            return
        try:
            dialog = MethodLibraryDialog(TestMethodLibrary(), self)
            dialog.exec()
        except (ConfigurationError, OSError) as exc:
            QMessageBox.warning(self, "无法打开方法库", str(exc))

    def open_project_library(self) -> None:
        if self._execution_active or self._close_requested:
            return
        dialog = ProjectLibraryDialog(
            self.config_service, lambda path: self.import_project_file(path, resolve_conflicts=True),
            self._delete_project_configs, self, validate_config=self._validate_project_config,
            exchange_directory=self._project_exchange_directory,
        )
        dialog.exec()
        self._project_exchange_directory = dialog.exchange_directory

    def _delete_project_configs(self, names) -> None:
        if self._execution_active or self._close_requested:
            raise ConfigurationError("测试运行或退出期间不能删除配置")
        previous = self.config_service.config if self.config_service.configs else None
        stored_rows = ()

        def prepare(config):
            nonlocal stored_rows
            if config is not None and config is not previous:
                self._validate_project_config(config)
                if self.test_data_repository is not None:
                    stored_rows = self.test_data_repository.load_rows(self._make_project_storage_key(config))

        self.config_service.delete_projects(names, before_commit=prepare)
        if not self.config_service.configs:
            self._clear_loaded_project()
        elif self.config_service.config is previous:
            self._build_config_menu()
            self._save_settings()
        else:
            self.load_project_config(self.config_service.config, self.config_service.current_path,
                                     stored_rows=stored_rows)
        self.statusBar().showMessage(f"已删除 {len(names)} 个项目配置")

    def _clear_loaded_project(self):
        self.loaded_config = {}
        self.selection_service.clear_project()
        self.test_execution_service.clear_results()
        self._workflow_logs.clear()
        self._active_pn = ""
        self._execution_item_ids = ()
        self._next_test_index = 0
        self._last_test_item_id = None
        self._project_storage_key = ""
        self._project_column_by_id.clear()
        self._project_columns_by_id.clear()
        self._table_columns.clear()
        if hasattr(self, "table_controls"):
            self.table_controls.reset_project()
        self._prepare_empty_project_views()
        self.refresh_selection_views()
        self.setWindowTitle(APP_NAME)
        self.set_status_indicator_color("#888888", state="idle")
        self._save_settings()

    def import_project_file(self, path: Path, *, resolve_conflicts: bool = False):
        """整批预检后合并到固定文件；校验、读结果或写入失败均保留原状态。"""
        if self._execution_active or self._close_requested:
            raise ConfigurationError("测试运行或退出期间不能导入配置")
        plan = self.config_service.prepare_import(path, self.project_config_path, validator=self._validate_project_config)
        policy = "error"
        if plan.conflicts and resolve_conflicts:
            policy = self._resolve_project_conflicts(plan.conflicts)
            if policy is None:
                return None
        prepared_rows = []

        def prepare_results(config):
            if getattr(self, "loaded_config", None) == config.to_mapping():
                return
            rows = self.test_data_repository.load_rows(self._make_project_storage_key(config)) if self.test_data_repository else ()
            prepared_rows.extend(rows)

        result = self.config_service.apply_import(plan, conflict_policy=policy, before_commit=prepare_results)
        self._project_exchange_directory = Path(path).parent
        if getattr(self, "loaded_config", None) == self.config_service.config.to_mapping():
            self._build_config_menu()
            self.statusBar().showMessage(f"当前配置：{self.config_service.config.project.name}；项目库：{self.project_config_path}")
            self._save_settings()
        else:
            self.load_project_config(self.config_service.config, self.project_config_path, stored_rows=tuple(prepared_rows))
        return result

    def _resolve_project_conflicts(self, names):
        box = QMessageBox(QApplication.activeModalWidget() or self)
        box.setWindowTitle("导入项目配置：存在同名项目")
        box.setIcon(QMessageBox.Icon.Question)
        box.setText("以下项目与本机内容不同：\n" + "、".join(names))
        box.setInformativeText("选择如何处理这些同名项目；其他新项目将正常追加。")
        keep = box.addButton("保留本地项目", QMessageBox.ButtonRole.NoRole)
        replace_button = box.addButton("替换为导入项目", QMessageBox.ButtonRole.YesRole)
        box.addButton(QMessageBox.StandardButton.Cancel)
        box.setDefaultButton(keep)
        box.exec()
        if box.clickedButton() is keep:
            return "keep"
        if box.clickedButton() is replace_button:
            return "replace"
        return None

    def _can_open_config_editor(self, *, allow_empty=False) -> bool:
        if self._execution_active or self._close_requested or (not allow_empty and not self.config_service.configs):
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

    def open_power_config(self) -> None:
        if self._can_open_config_editor():
            dialog = ProjectPowerSettingsDialog(self.config_service.config, self._save_power_changes, self)
            dialog.exec()

    def _save_power_changes(self, changes) -> None:
        if not changes:
            return
        config = self.config_service.config
        eligible = {item.item_id for item in config.test_items if item.power_config_enabled}
        if set(changes).difference(eligible) or any(set(values).difference(POWER_SETTING_KEYS) for values in changes.values()):
            raise ConfigurationError("当前项目的可修改电源配置已变化，请重新打开电源配置")
        items = [TestItem(item.item_id, {**item.parameters, **changes[item.item_id]})
                 if item.item_id in changes else item for item in config.test_items]
        self._save_edited_config(ProjectConfig(config.project, items, config.extra))

    def open_new_config_editor(self) -> None:
        if not self._can_open_config_editor(allow_empty=True):
            return
        has_template = bool(self.config_service.configs)
        template = (deepcopy(self.config_service.config) if has_template
                    else ProjectConfig(ProjectInfo("新项目")))
        base_name = f"{template.project.name}_副本" if has_template else "新项目"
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
        dialog.setWindowTitle("新建配置（以当前配置为模板）" if has_template else "新建项目配置")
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
        old = self.config_service.config
        changed = self._power_only_changes(old, config)
        if changed is not None and not changed:
            return
        if any(
            existing.project.name == config.project.name
            for index, existing in enumerate(self.config_service.configs)
            if index != self.config_service.active_config_index
        ):
            raise ConfigurationError(f"项目名称已存在: {config.project.name}")
        def save():
            stored_rows = ()
            if changed is None:
                self._validate_project_config(config)
                if self.test_data_repository is not None:
                    stored_rows = self.test_data_repository.load_rows(self._make_project_storage_key(config))
            else:
                for item in changed:
                    validate_power_settings(item.parameters)
            self.config_service.store_current_replacement(config)
            return stored_rows

        stored_rows = run_with_progress(self, "正在保存项目配置，请稍候…", save)
        self.config_service.replace_current_config(config)
        if changed is None:
            self._apply_project_config(config, path, stored_rows)
            return
        self.selection_service.update_power_config(config)
        updated_items = {item.item_id: item for item in changed}
        self.loaded_config["testProgress"] = [
            updated_items[item_id].to_entry() if (item_id := next(iter(entry))) in updated_items else entry
            for entry in self.loaded_config["testProgress"]
        ]
        self._button_test_items.update((item.item_id, item) for item in changed if item.is_button_test)
        self.test_execution_service.invalidate_results_for_items(changed)
        self.statusBar().showMessage(f"已保存 {len(changed)} 项电源配置", 4000)

    @staticmethod
    def _power_only_changes(old, new):
        if (old.project != new.project or old.extra != new.extra
                or len(old.test_items) != len(new.test_items)):
            return None
        changed = []
        for before, after in zip(old.test_items, new.test_items):
            if before.item_id != after.item_id:
                return None
            if before == after:
                continue
            before_other = {key: value for key, value in before.parameters.items() if key not in POWER_SETTING_KEYS}
            after_other = {key: value for key, value in after.parameters.items() if key not in POWER_SETTING_KEYS}
            if before_other != after_other:
                return None
            changed.append(after)
        return changed

    def export_current_table(self) -> None:
        """导出当前表格的完整快照，不读取或修改测试历史。"""
        if self._execution_active or self._close_requested or not self.selection_service.has_project:
            return
        snapshot = self.get_full_project_table_snapshot()
        if not snapshot or not snapshot[0]["row_names"]:
            QMessageBox.information(self, "导出测试结果", "当前没有测试数据可导出。")
            return
        saved_directory = self._settings.get("results_export_directory")
        directory = Path(saved_directory) if isinstance(saved_directory, str) else Path()
        try:
            directory_available = directory.is_absolute() and directory.is_dir()
        except OSError:
            directory_available = False
        if not directory_available:
            directory = Path.cwd()
        destination, _ = QFileDialog.getSaveFileName(
            self, "导出当前项目的测试结果", str(directory / "test-results.csv"), "CSV 文件 (*.csv)",
        )
        if not destination:
            return
        path = Path(destination)
        if not path.suffix:
            path = path.with_suffix(".csv")
        self._settings["results_export_directory"] = str(path.parent.absolute())
        self._save_settings()
        try:
            count = run_with_progress(self, "正在导出测试结果，请稍候…",
                                      lambda: export_table_csv(path, snapshot))
            self.statusBar().showMessage(f"已导出 {count} 行测试结果、{len(snapshot)} 个测试列：{path}")
        except Exception as exc:
            QMessageBox.critical(self, "导出失败", str(exc))

    def export_test_report(self) -> None:
        if self._execution_active or self._close_requested or not self.selection_service.has_project:
            return
        table = self.ui.tableWidget
        selected_rows = {row for row, _ in self.table_controls.selected_cells()}
        if not selected_rows:
            pn = self.table_controls.current_pn()
            selected_rows = {row for row in range(table.rowCount())
                             if table.verticalHeaderItem(row).text() == pn}
        if not selected_rows:
            QMessageBox.information(self, "导出报告", "请选择要导出报告的 SN 行或结果单元格。")
            return

        rows = []
        for row in sorted(selected_rows, key=table.verticalHeader().visualIndex):
            cells = []
            for column, descriptor in enumerate(self._table_columns):
                cell = table.item(row, column)
                if cell is not None and cell.text().strip():
                    cells.append(StoredTestCell(
                        descriptor.column_key, descriptor.item_id, cell.text(), cell.data(RESULT_VALUE_ROLE),
                        cell.data(RESULT_UNIT_ROLE) or "", cell.data(RESULT_STATUS_ROLE) or TestStatus.MEASURED.value,
                    ))
            rows.append(StoredTestRow(table.verticalHeaderItem(row).text(), tuple(cells)))

        saved_directory = self._settings.get("report_template_directory")
        directory = Path(saved_directory) if isinstance(saved_directory, str) and saved_directory else REPORT_TEMPLATES_DIRECTORY
        if not directory.is_dir():
            directory = REPORT_TEMPLATES_DIRECTORY if REPORT_TEMPLATES_DIRECTORY.is_dir() else Path.cwd()
        source, _ = QFileDialog.getOpenFileName(self, "选择 Word 报告模板", str(directory), "Word 文档 (*.docx)")
        if not source:
            return

        try:
            template = run_with_progress(self, "正在读取 Word 报告模板…", lambda: load_report_template(Path(source)))
            self._settings["report_template_directory"] = str(template.path.parent)
            self._save_settings()
            config = ProjectConfig.from_mapping(self.loaded_config)
            column_names = {column.column_key: column.name for column in self._table_columns}
            result_columns = report_result_columns(config, column_names)
            manual_keywords = [name for name in template.keywords if name not in result_columns and name not in SN_KEYWORDS]
            manual_fields = {}
            separate = False
            if manual_keywords or len(rows) > 1:
                cache = self._settings.get("report_template_values")
                cache = dict(cache) if isinstance(cache, dict) else {}
                template_key = str(template.path)
                remembered = cache.get(template_key)
                remembered = dict(remembered) if isinstance(remembered, dict) else {}
                dialog = ReportExportDialog(manual_keywords, remembered, len(rows), self)
                if not dialog.exec():
                    return
                shared_values = dialog.values()
                manual_fields = {name: parse_report_input(value) for name, value in shared_values.items()}
                separate = dialog.separate_files()
                if manual_keywords:
                    cache[template_key] = {**remembered, **shared_values}
                    self._settings["report_template_values"] = cache
                    self._save_settings()

            paths = self._report_output_paths([row.pn for row in rows], separate)
            if not paths:
                return
            fields = [report_row_fields(row, result_columns, manual_fields) for row in rows]
            outputs = dict(zip(paths, ([record] for record in fields), strict=True)) if separate else {paths[0]: fields}
            run_with_progress(self, "正在生成 Word 测试报告…", lambda: export_word_reports(template, outputs))
            self._settings["report_export_directory"] = str(paths[0].parent.resolve())
            self._save_settings()
            self.statusBar().showMessage(f"已导出 {len(rows)} 个 SN 的测试报告，共 {len(paths)} 份 Word 文件。")
        except (OSError, ValueError, RuntimeError) as exc:
            QMessageBox.warning(self, "报告未导出", str(exc))

    def _report_output_paths(self, serial_numbers: Sequence[str], separate: bool) -> list[Path]:
        def safe_stem(pn):
            return re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", f"测试报告_{pn}")[:120].rstrip(". ")

        saved_directory = self._settings.get("report_export_directory")
        directory = Path(saved_directory) if isinstance(saved_directory, str) and saved_directory else Path.cwd()
        if not directory.is_dir():
            directory = Path.cwd()

        if separate:
            destination = QFileDialog.getExistingDirectory(self, "选择批量报告保存目录", str(directory))
            if not destination:
                return []
            paths = []
            occupied = set()
            for pn in serial_numbers:
                stem = safe_stem(pn)
                filename = f"{stem}.docx"
                number = 2
                while filename.casefold() in occupied:
                    filename = f"{stem} ({number}).docx"
                    number += 1
                occupied.add(filename.casefold())
                paths.append(Path(destination) / filename)
            conflicts = [path.name for path in paths if path.exists()]
            if conflicts:
                preview = "、".join(conflicts[:5])
                answer = QMessageBox.question(self, "覆盖已有报告", f"有 {len(conflicts)} 份同名报告（{preview}）。是否覆盖？")
                if answer != QMessageBox.StandardButton.Yes:
                    return []
            return paths

        stem = safe_stem(serial_numbers[0]) if len(serial_numbers) == 1 else "测试报告_汇总"
        destination, _ = QFileDialog.getSaveFileName(
            self, "保存 Word 测试报告", str(directory / f"{stem}.docx"), "Word 文档 (*.docx)",
        )
        if not destination:
            return []
        path = Path(destination)
        if not path.suffix:
            path = path.with_suffix(".docx")
            if path.exists() and QMessageBox.question(self, "覆盖报告", f"是否覆盖 {path.name}？") != QMessageBox.StandardButton.Yes:
                return []
        return [path]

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

    def load_project_config(self, config: ProjectConfig, source_path: Optional[Path] = None, *, stored_rows=None) -> None:
        """先完成校验和数据库读取，再替换界面及执行状态。"""
        if self._execution_active or self._close_requested:
            raise ConfigurationError("测试运行或退出期间不能切换配置")
        self._validate_project_config(config)
        if stored_rows is None:
            stored_rows = (self.test_data_repository.load_rows(self._make_project_storage_key(config))
                           if self.test_data_repository else ())
        self._apply_project_config(config, source_path, stored_rows)

    def _apply_project_config(
        self, config: ProjectConfig, source_path: Optional[Path], stored_rows: Sequence[StoredTestRow],
    ) -> None:
        self.loaded_config = config.to_mapping()
        self.selection_service.load_project(config)
        self.test_execution_service.clear_results()
        self._workflow_logs.clear()
        self._active_pn = ""
        self._execution_item_ids = ()
        self._next_test_index = 0
        self._last_test_item_id = None
        self._run_had_failures = False
        self._project_storage_key = self._make_project_storage_key(config)
        self._initialize_full_project_table()
        self._restore_result_column_visibility()
        self._restore_persisted_data(stored_rows)
        self._build_config_menu()
        self.ui.actionNewConfig.setEnabled(True)
        self.ui.actionEditConfig.setEnabled(True)
        self.power_config_button.setEnabled(True)
        self.ui.actionExportResults.setEnabled(bool(self._table_columns))
        self.ui.actionExportHistory.setEnabled(self.test_data_repository is not None)
        self.ui.pushButton_13.setEnabled(bool(self._table_columns))
        self.ui.exportReportButton.setEnabled(bool(self._table_columns))
        self.ui.getCurve.setEnabled(bool(self._table_columns))
        self.ui.actionTestSelectedCell.setEnabled(True)
        self.refresh_selection_views()
        self.setWindowTitle(config.project.name)
        if source_path is not None:
            self.statusBar().showMessage(
                f"当前配置: {config.project.name}；来源: {source_path}"
            )
        self.set_status_indicator_color("#00AA00", state="ready")
        self._save_settings()

    def refresh_selection_views(self) -> None:
        """把共享测试项选择状态同步到单测下拉框、表格和选择窗口。"""
        self._refresh_button_tests()
        self._refresh_noise_calibration_button()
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

        hidden_columns = self.selection_service.hidden_result_columns
        for column, descriptor in enumerate(self._table_columns):
            hidden = descriptor.item_id not in selected_ids or (descriptor.item_id, descriptor.column_key) in hidden_columns
            self.ui.tableWidget.setColumnHidden(column, hidden)
        self._apply_test_item_visual_order()

        selection_window = self.child_windows.get("select_window")
        if isinstance(selection_window, TestSelectionWindow):
            selection_window.refresh()
        self._update_current_test_label()
        self._schedule_results_feedback()
        self._remember_result_column_visibility(hidden_columns)
        self._save_settings()

    def _remember_result_column_visibility(self, hidden_columns):
        if not self._project_storage_key:
            return
        stored = self._settings.get("hidden_result_columns")
        if hidden_columns:
            if not isinstance(stored, dict):
                stored = self._settings["hidden_result_columns"] = {}
            stored[self._project_storage_key] = [list(column) for column in sorted(hidden_columns)]
        elif isinstance(stored, dict):
            stored.pop(self._project_storage_key, None)
            if not stored:
                self._settings.pop("hidden_result_columns", None)

    def _restore_result_column_visibility(self):
        stored = self._settings.get("hidden_result_columns")
        hidden = stored.get(self._project_storage_key) if isinstance(stored, dict) else None
        if not isinstance(hidden, list):
            return
        valid = {(item_id, key) for item_id in self._project_columns_by_id
                 for key, _ in self._selectable_result_columns(item_id)}
        self.selection_service.set_hidden_result_columns(
            tuple(column) for column in hidden
            if isinstance(column, list) and len(column) == 2
            and all(isinstance(value, str) for value in column) and tuple(column) in valid
        )

    def _refresh_button_tests(self) -> None:
        self._button_test_items = {item.item_id: item for item in self.selection_service.all_items()
                                   if item.is_button_test}
        for item_id, button in self._button_test_buttons.items():
            item = self._button_test_items.get(item_id)
            button.setVisible(item is not None)
            button.setText(item.name if item else item_id)
            button.setToolTip(f"{item_id}：独立执行；采集曲线后自动显示，可从“窗口 → 最近按钮结果...”重新查看" if item else "")
            button.setEnabled(item is not None and not self._execution_active and not self._close_requested)
        self.ui.quickPanel.setVisible(True)
        QTimer.singleShot(0, self._fit_workspace_size)

    def run_button_test(self, item_id: str) -> None:
        """独立执行按钮测试，使用输入框中已有的 SN，独立于常规测试进度和结果表。"""
        if self._execution_active or self._close_requested or item_id not in self._button_test_items:
            return
        if self.serial_controller.is_sending:
            self.statusBar().showMessage("串口正在发送，请等待发送完成后再开始测试")
            return
        connect_window = self.child_windows.get("connect_window")
        if isinstance(connect_window, InstrumentConnectionWindow) and connect_window.is_busy:
            self._show_test_warning("无法开始测试", "请等待仪器连接操作完成")
            return
        item = self._button_test_items[item_id]
        issues = self.test_execution_service.validate_execution_plan([item_id], allow_missing_dependencies=True)
        if issues:
            self._show_test_warning("按钮测试配置不正确", "；".join(issues.values()))
            return
        if not self._apply_execution_settings((item,)):
            return
        self.test_execution_service.reset_cancellation()
        if isinstance(self.test_execution_service, TestExecutionService):
            self.test_execution_service.begin_test_session()
        self._button_test_item = item
        self._execution_active = True
        self._cancel_requested = False
        self._active_workflow_run_id = None
        self._set_execution_controls_enabled(False)
        self.set_status_indicator_color("#FFFF00")
        self.statusBar().showMessage(f"正在执行按钮测试：{item.name}")
        if item.step == "testWorkflowSteps" and isinstance(self.test_execution_service, TestExecutionService):
            run_id = self._prepare_workflow_monitor(item, "")
            capture_pn = self.ui.lineEdit.text().strip()
            worker = BackgroundTask(lambda: self.test_execution_service.execute_item(item_id,
                on_workflow_event=lambda event: worker.report_progress({**event, "run_id": run_id}), pn=capture_pn), self)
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
        payload = json.loads(json.dumps(asdict(result), ensure_ascii=False, default=str))
        if cancelled:
            payload.update(status="cancelled", message="按钮测试已停止")
        self._last_button_result = payload
        self._button_result_action.setEnabled(True)
        if item.step == "testWorkflowSteps":
            self._finish_workflow_monitor(payload)
        if cancelled:
            message, color = f"按钮测试已停止：{item.name}", "#FFFF00"
        else:
            passed = result.status not in {TestStatus.FAILED, TestStatus.ERROR}
            message = f"按钮测试{'通过' if passed else '失败'}：{item.name}；{result.message}"
            color = "#00AA00" if passed else "#CC0000"
        self._finish_sequence(message, color)
        if payload.get("metadata", {}).get("spectrum_traces"):
            self.open_button_test_result()

    def open_button_test_result(self) -> None:
        if self._last_button_result is None or self._close_requested:
            return
        dialog = WorkflowLogDialog(self._last_button_result, self, focus_results=True)
        dialog.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        previous = self.child_windows.get("button_result")
        if previous is not None:
            previous.close()
        self._register_child_window("button_result", dialog)
        dialog.show()
        dialog.raise_()
        dialog.activateWindow()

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
        """按完整项目顺序返回所有列，包括当前隐藏列，供 CSV 导出使用。"""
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

    def generate_result_curve(self) -> None:
        if self._execution_active or self._close_requested:
            return
        try:
            data = capture_result_curves(self.ui.tableWidget)
        except ValueError as exc:
            self.statusBar().showMessage(str(exc))
            QMessageBox.information(self, "生成曲线", str(exc))
            return
        previous = self.child_windows.pop("result_curve", None)
        if previous is not None:
            previous.close()
            previous.deleteLater()
        self._result_curve_data = data
        self.ui.actionResultCurveWindow.setEnabled(True)
        self.open_result_curve()

    def open_result_curve(self) -> None:
        if self._result_curve_data is None or self._close_requested:
            return
        dialog = self.child_windows.get("result_curve")
        if dialog is None:
            from autotesting.presentation.windows.result_curve_window import ResultCurveDialog
            dialog = ResultCurveDialog(self._result_curve_data, self)
            self._register_child_window("result_curve", dialog)
        dialog.show()
        dialog.raise_()
        dialog.activateWindow()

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
        if self._last_test_item_id is not None:
            self._next_test_index = next(
                (index + 1 for index, item in enumerate(items) if item.item_id == self._last_test_item_id),
                self._next_test_index,
            )
        if self._next_test_index >= len(items):
            self.statusBar().showMessage("当前 SN 的选测项目已经全部完成")
            self.set_status_indicator_color("#CC0000" if self._run_had_failures else "#00AA00")
            return
        self._run_sequence(row, items, self._next_test_index, stop_after_one=False)

    def run_selected_cell_test(self) -> None:
        """以选中单元格的 SN 行重测所属测试项，沿用正常测量和持久化流程。"""
        if self._execution_active or self._close_requested:
            return
        table = self.ui.tableWidget
        index = table.currentIndex()
        selected = table.selectedIndexes()
        if (len(selected) != 1 or not index.isValid() or not table.selectionModel().isSelected(index)
                or not 0 <= index.column() < len(self._table_columns)
                or table.isColumnHidden(index.column())):
            self._show_test_warning("测试选中单元格", "请先在结果表格中选中一个可见的测试单元格")
            return
        header = table.verticalHeaderItem(index.row())
        if header is None or not header.text().strip():
            self._show_test_warning("测试选中单元格", "所选行没有有效的 SN 序列号")
            return
        item_id = self._table_columns[index.column()].item_id
        items = self.selection_service.selected_items()
        item_index = next((i for i, item in enumerate(items) if item.item_id == item_id), None)
        if item_index is None:
            self._show_test_warning("测试选中单元格", "该测试项未选测，请先在选择参数窗口启用")
            return
        prepared = self._prepare_execution(increment_pn=False, restart=False, pn_override=header.text())
        if prepared is not None:
            row, items = prepared
            self._run_sequence(row, items, item_index, stop_after_one=True)

    def open_noise_figure(self) -> None:
        if (self._execution_active or self._close_requested
                or not isinstance(self.test_execution_service, TestExecutionService)):
            return
        connection = self.child_windows.get("connect_window")
        if isinstance(connection, InstrumentConnectionWindow) and connection.is_busy:
            return
        items = self.config_service.list_test_items() if self.config_service.configs else []
        state = self.instrument_connection_service.state("spectrum_analyzer")
        instrument = self.instrument_connection_service.session("spectrum_analyzer") if state.connected else None
        dialog = NoiseFigureDialog(self, self.test_execution_service, state, instrument, items,
                                   (self.ui.lineEdit_2.text(), self.ui.rearAttenuationEdit.text()), self._save_noise_settings)
        try:
            dialog.exec()
        finally:
            dialog.deleteLater()
            self._refresh_noise_calibration_button()

    def _refresh_noise_calibration_button(self) -> None:
        if not isinstance(self.test_execution_service, TestExecutionService):
            return
        service = self.test_execution_service.noise_figure
        state = self.instrument_connection_service.state("spectrum_analyzer")
        analyzer = self.instrument_connection_service.session("spectrum_analyzer") if state.connected else None
        if analyzer and service.supports_state_recall(analyzer):
            key = state.identity.split(",", 3)[:3] if state.identity else [state.model_name, state.address]
            service.bind_instrument(analyzer, key)
        details = []
        severity = 0
        missing = False
        for item in self.selection_service.all_items():
            try:
                plans = noise_figure_plans(item)
            except ConfigurationError:
                continue
            for name, plan in plans:
                entry = service.calibration_for(analyzer, plan, service.settings.fixture_id)
                if entry is None:
                    missing = True
                    source = service.saved_source(analyzer, plan)
                    error = source and service.recall_errors.get((id(analyzer), service.settings.fixture_id, source.plan))
                    status = error or ("待恢复" if source else "无匹配校准")
                    level = 4 if error else 2
                else:
                    status = entry.status
                    level = 1 if status == "CAL" else 3 if status in {"~CAL", "INTERPCAL"} else 4
                severity = max(severity, level)
                details.append(f"{name} · {status}")
        role = "primary" if missing else ""
        if self._noise_button.property("uiRole") != role:
            set_role(self._noise_button, role)
        self._noise_button.setToolTip("\n".join(details) or "噪声系数配置和系统校准")
        colors = {1: ("#147449", "white"), 2: ("#b45309", "white"),
                  3: ("#facc15", "#422006"), 4: ("#bc2525", "white")}
        style = ""
        if severity and service.supports_state_recall(analyzer):
            background, foreground = colors[severity]
            style = f"QPushButton#noiseFigureButton {{background-color: {background}; color: {foreground};}}"
        self._noise_button.setStyleSheet(style)

    def _save_noise_settings(self, settings) -> None:
        self._settings["noise_figure"] = asdict(settings)
        self._save_settings()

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
        widget.operation_finished.connect(self._refresh_noise_calibration_button)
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

        widget = TestSelectionWindow(self.selection_service, self.refresh_selection_views,
                                     self._selectable_result_columns)
        widget.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self._register_child_window("select_window", widget)
        widget.show()

    def _prepare_empty_project_views(self) -> None:
        self.ui.menu_2.clear()
        self._config_menu_actions.clear()
        self._config_action_group = None
        self.ui.menu_2.setEnabled(False)
        self.ui.actionNewConfig.setEnabled(self.config_service.current_path is not None)
        self.ui.actionEditConfig.setEnabled(False)
        self.power_config_button.setEnabled(False)
        self.ui.actionExportResults.setEnabled(False)
        self.ui.actionExportHistory.setEnabled(False)
        self.ui.comboBox.clear()
        self.ui.comboBox.setEnabled(False)
        self.ui.tableWidget.clearContents()
        self.ui.tableWidget.setColumnCount(0)
        self.ui.tableWidget.setRowCount(0)
        self.ui.lineEdit.setPlaceholderText("请输入 SN 序列号")
        self.ui.lineEdit_2.setPlaceholderText("前级衰减（dB）")
        self.ui.rearAttenuationEdit.setPlaceholderText("后级衰减（dB）")
        if not self.ui.lineEdit_2.text().strip():
            self.ui.lineEdit_2.setText("0")
        # 复用 Designer 中闲置的按钮，不修改自动生成代码。
        self.ui.pushButton_11.setText("停止测试")
        self.ui.pushButton_11.setEnabled(False)
        self.ui.pushButton_13.setEnabled(False)
        self.ui.exportReportButton.setEnabled(False)
        self.ui.getCurve.setEnabled(False)
        self.ui.actionTestSelectedCell.setEnabled(False)
        self.ui.label_6.setText("未导入项目")

    def _initialize_full_project_table(self) -> None:
        """只在导入项目时重建完整列；后续选择只隐藏列，不删除数据。"""
        if hasattr(self, "table_controls"):
            self.table_controls.reset_project()
        table = self.ui.tableWidget
        all_items = self.selection_service.all_items()
        table.setRowCount(0)
        self._fit_pn_header_width()
        table.clearContents()
        self._project_column_by_id.clear()
        self._project_columns_by_id.clear()
        self._table_columns = []
        self.table_controls.set_statistics_project(all_items)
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

    def _selectable_result_columns(self, item_id: str) -> tuple[tuple[str, str], ...]:
        columns = self._project_columns_by_id.get(item_id, ())
        if len(columns) < 2:
            return ()
        return tuple((self._table_columns[column].column_key, self._table_columns[column].name)
                     for column in columns)

    def _table_columns_for_item(self, item: TestItem) -> List[_ProjectTableColumn]:
        if item.is_button_test:
            return []
        if item.step == "testWorkflowSteps":
            columns = workflow_columns(item)
            if columns:
                show_primary = item.parameters["Workflow"]["steps"][-1].get("show_primary", False)
                label = self.selection_service.display_label(item)
                results = [_ProjectTableColumn(item.item_id, label)] if show_primary else []
                results.extend(
                    _ProjectTableColumn(item.item_id, name, measurement_key=key, match_field=field, match_value=value)
                    for key, name, field, value in columns
                )
                return results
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
        pn_override: Optional[str] = None,
    ) -> Optional[Tuple[int, List[TestItem]]]:
        if self._execution_active or self._close_requested:
            return None
        if self.serial_controller.is_sending:
            self.statusBar().showMessage("串口正在发送，请等待发送完成后再开始测试")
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

        pn = pn_override.strip() if pn_override is not None else self._read_pn(increment=increment_pn)
        if pn is None:
            return None
        if not self._apply_execution_settings(items):
            return None

        if pn_override is not None:
            self.ui.lineEdit.setText(pn)

        item_ids = tuple(item.item_id for item in items)
        if restart or pn != self._active_pn:
            self._last_test_item_id = None
            self.test_execution_service.clear_results()
            self._next_test_index = 0
            self._run_had_failures = False
        elif item_ids != self._execution_item_ids:
            self._next_test_index = 0
        self._active_pn = pn
        self._execution_item_ids = item_ids
        try:
            row = self._ensure_pn_row(pn)
        except Exception as exc:
            self._show_test_warning("无法开始测试", str(exc))
            return None
        self.ui.tableWidget.setCurrentCell(row, 0)
        return row, items

    def _apply_execution_settings(self, items=()) -> bool:
        noise_only = (items and all(item.step == "testWorkflowSteps" and
                                   (item.parameters.get("WorkflowMethod") or {}).get("id") == f"builtin.{NOISE_FIGURE_METHOD}"
                                   for item in items)
                      and isinstance(self.test_execution_service, TestExecutionService))
        noise_settings = self.test_execution_service.noise_figure.settings if noise_only else None
        read_front = noise_settings is None or (noise_settings.front_db is None and not noise_settings.front_in_calibration)
        read_rear = noise_settings is None or (noise_settings.rear_db is None and not noise_settings.rear_in_calibration)
        if noise_settings is not None and self._noise_items_use_state(items):
            read_front = read_rear = False
        front_attenuation_db = self._read_attenuation_db(self.ui.lineEdit_2, "前级衰减") if read_front else 0.0
        rear_attenuation_db = self._read_attenuation_db(self.ui.rearAttenuationEdit, "后级衰减") if read_rear else 0.0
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

    def _noise_items_use_state(self, items) -> bool:
        instruments = self.instrument_connection_service
        if not instruments.state("spectrum_analyzer").connected:
            return False
        analyzer = instruments.session("spectrum_analyzer")
        service = self.test_execution_service.noise_figure
        try:
            groups = [noise_figure_plans(item) for item in items]
        except ConfigurationError:
            return False
        def manual(plan):
            entry = service.calibration_for(analyzer, plan, service.settings.fixture_id)
            if entry:
                return bool(entry.state_path)
            source = service.saved_source(analyzer, plan)
            return source is not None and source.saved is None

        return all(groups) and all(manual(plan) for group in groups for _, plan in group)

    def _read_pn(self, increment: bool) -> Optional[str]:
        raw_value = self.ui.lineEdit.text().strip()
        if not raw_value:
            self._show_test_warning("SN 序列号为空", "请输入 SN 序列号后再开始测试")
            return None
        if not increment:
            return raw_value
        try:
            incremented = int(raw_value) + 1
        except ValueError:
            self._show_test_warning("SN 自增失败", "勾选 SN 自增时，序列号必须是整数")
            return None
        if incremented < 0:
            self._show_test_warning("SN 自增失败", "SN 序列号自增后的值不能小于 0")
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
                if table.isRowHidden(row):
                    table.setRowHidden(row, False)
                    self._schedule_results_feedback()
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
        issues = self.test_execution_service.validate_execution_plan(
            (item.item_id for item in plan), allow_missing_dependencies=True,
        )
        if issues:
            self._show_test_warning("执行顺序或依赖不正确", "；".join(issues.values()))
            return
        self.test_execution_service.reset_cancellation()
        if isinstance(self.test_execution_service, TestExecutionService):
            self.test_execution_service.begin_test_session()
        self._execution_active = True
        self._cancel_requested = False
        self._sequence_items = list(items)
        self._sequence_row = row
        self._next_test_index = start_index
        self._last_test_item_id = None
        self._stop_after_one = stop_after_one
        self._full_speed = self.ui.checkBox_2.isChecked()
        self._set_execution_controls_enabled(False)
        self.set_status_indicator_color("#FFFF00")
        self._start_next_item()

    def _start_next_item(self) -> None:
        item = self._sequence_items[self._next_test_index]
        self._show_current_item(item, self._sequence_row)
        self.statusBar().showMessage(
            f"正在测试 SN {self._active_pn}：{item.name} "
            f"({self._next_test_index + 1}/{len(self._sequence_items)})"
        )
        self._active_workflow_run_id = None
        workflow = item.step == "testWorkflowSteps" and isinstance(self.test_execution_service, TestExecutionService)
        if workflow:
            run_id = self._prepare_workflow_monitor(item, self._active_pn)

        def execute():
            service = self.test_execution_service
            updates = {}
            try:
                if workflow:
                    result = service.execute_item(item.item_id,
                        on_workflow_event=lambda event: worker.report_progress({**event, "run_id": run_id}), pn=self._active_pn)
                else:
                    result = service.execute_item(item.item_id)
                if isinstance(service, TestExecutionService):
                    updates = service.calculate_power_results(item.item_id, pn=self._active_pn)
                    worker.power_results = updates
                return result
            finally:
                if isinstance(service, TestExecutionService):
                    worker.pending_power = service.pending_power_results(item.item_id, updates)

        worker = BackgroundTask(execute, self)
        if workflow:
            worker.progress.connect(self._on_workflow_progress)
        self._worker = worker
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
        pending_error = None
        for power_id, reason in getattr(task, "pending_power", {}).items():
            power_item = self.config_service.get_test_item(power_id)
            pending = TestResult(
                power_id, power_item.name, power_item.step, TestStatus.PENDING,
                unit="W", message=reason, metadata={"source_item_id": item.item_id},
            )
            try:
                self._write_test_result(self._sequence_row, power_item, pending)
            except Exception as exc:
                pending_error = exc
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
            if pending_error is not None:
                message += f"；功耗待更新状态保存失败：{pending_error}"
                color = "#CC0000"
            self._finish_sequence(message, color)
            return
        result = task.result
        if task.error is not None:
            result = TestResult.error_result(item.item_id, item.name, item.step, str(task.error))
            if isinstance(self.test_execution_service, TestExecutionService):
                try:
                    result = self.test_execution_service.result(item.item_id)
                except ConfigurationError:
                    pass
            if getattr(task.error, "waiting_for_power_sample", False):
                result = replace(result, status=TestStatus.PENDING, unit="W")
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
        if pending_error is not None:
            self._run_had_failures = True
            self._finish_sequence(f"测量完成，但功耗待更新状态保存失败，已停止：{pending_error}", "#CC0000")
            return
        for power_id, power_result in getattr(task, "power_results", {}).items():
            power_item = self.config_service.get_test_item(power_id)
            power_previous = {
                column: QTableWidgetItem(cell) if cell is not None else None
                for column in self._project_columns_by_id.get(power_id, [])
                for cell in [self.ui.tableWidget.item(self._sequence_row, column)]
            }
            try:
                self._write_test_result(self._sequence_row, power_item, power_result)
                self._run_had_failures |= power_result.status in {TestStatus.FAILED, TestStatus.ERROR}
            except Exception as exc:
                for column, previous in power_previous.items():
                    if previous is None:
                        self.ui.tableWidget.takeItem(self._sequence_row, column)
                    else:
                        self.ui.tableWidget.setItem(self._sequence_row, column, previous)
                self._run_had_failures = True
                self._finish_sequence(f"测量完成，但功耗自动保存失败，已停止：{exc}", "#CC0000")
                return
        self._next_test_index += 1
        self._last_test_item_id = item.item_id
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
        missing_power = result.metadata.get("unavailable_instrument") == "power_supply"
        missing_dependencies = bool(result.metadata.get("missing_dependencies"))
        if failed and item.pause_on_failure and not self._full_speed and not missing_power and not missing_dependencies:
            self._finish_sequence(
                f"测试不合格，已暂停：{item.name}；{result.message or result.status.value}", "#CC0000",
            )
            return
        if self._next_test_index < len(self._sequence_items):
            self._start_next_item()
            return
        summary = "存在不合格项目" if self._run_had_failures else "全部合格"
        self._finish_sequence(
            f"SN {self._active_pn} 测试完成：{summary}",
            "#CC0000" if self._run_had_failures else "#00AA00",
        )

    def cancel_testing(self) -> None:
        if not self._execution_active:
            return
        self._cancel_requested = True
        self.set_status_indicator_color("#FFFF00", state="stopping")
        self.test_execution_service.request_cancel()
        self.ui.pushButton_11.setEnabled(False)
        self.statusBar().showMessage("正在停止测试，等待当前仪器操作返回并关闭输出…")

    def _finish_sequence(self, message: str, color: str) -> None:
        if isinstance(self.test_execution_service, TestExecutionService):
            self.statusBar().showMessage("测试已结束，正在恢复自动校准和本地面板操作…")
            self.ui.pushButton_11.setEnabled(False)
            worker = BackgroundTask(self.test_execution_service.finish_test_session, self)
            self._worker = worker
            worker.finished.connect(lambda: self._on_test_session_finished(message, color))
            worker.start()
            return
        self._complete_sequence(message, color)

    def _on_test_session_finished(self, message: str, color: str) -> None:
        worker = self._worker
        worker.wait()
        errors = [str(worker.error)] if worker.error else worker.result
        self._worker = None
        worker.deleteLater()
        if errors:
            detail = "；".join(errors)
            logging.getLogger(__name__).warning("测试结束时仪器恢复失败：%s", detail)
            message += f"；仪器恢复异常：{detail}"
        self._complete_sequence(message, color)

    def _complete_sequence(self, message: str, color: str) -> None:
        self._execution_active = False
        self._active_workflow_run_id = None
        self._set_execution_controls_enabled(not self._close_requested)
        self._refresh_noise_calibration_button()
        self.set_status_indicator_color(color, state="stopped" if self._cancel_requested else None)
        self.statusBar().showMessage(message)
        self._maybe_shutdown()

    def _write_test_result(self, row: int, item: TestItem, result: TestResult) -> None:
        if "nf_calibration_status" in result.metadata:
            self._refresh_noise_calibration_button()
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
        if result.status is TestStatus.PENDING:
            for column in columns:
                cell = QTableWidgetItem("待更新")
                cell.setData(RESULT_STATUS_ROLE, result.status.value)
                cell.setData(RESULT_UNIT_ROLE, result.unit)
                cell.setToolTip(result.message)
                cell.setForeground(QColor("#806000"))
                self.ui.tableWidget.setItem(row, column, cell)
                stored_cells.append(self._make_stored_cell(
                    column, item.item_id, cell.text(), None, result.unit, result.status, result.message))
            self._persist_cells(stored_cells, item, result)
            return
        if item.step == "testPNSteps" or any(self._table_columns[column].measurement_key is not None for column in columns):
            missing_columns = result.metadata.get("missing_result_columns")
            if not isinstance(missing_columns, dict) or result.status is TestStatus.ERROR:
                missing_columns = {}
            points_by_offset = {
                float(point.metadata["offset_hz"]): point
                for point in result.measurements
                if "offset_hz" in point.metadata
            }
            for column in columns:
                descriptor = self._table_columns[column]
                if descriptor.measurement_key is None and descriptor.measurement_offset_hz is None:
                    stored_cells.append(self._write_primary_result_cell(row, column, item, result))
                    continue
                point = (next((point for point in result.measurements if point.metadata.get(descriptor.match_field) == descriptor.match_value), None)
                         if descriptor.measurement_key is not None else points_by_offset.get(float(descriptor.measurement_offset_hz or 0)))
                if point is None:
                    options = missing_columns.get(descriptor.measurement_key, [])
                    if not isinstance(options, list):
                        options = []
                    reason = next((entry for entry in options if isinstance(entry, dict) and entry.get("when")), None)
                    if reason is not None:
                        text = str(reason.get("display", "待更新"))
                        message = str(reason.get("message", text))
                        unit = str(reason.get("unit", ""))
                        cell = QTableWidgetItem(text)
                        cell.setData(RESULT_STATUS_ROLE, TestStatus.PENDING.value)
                        cell.setData(RESULT_UNIT_ROLE, unit)
                        cell.setToolTip(message)
                        cell.setForeground(QColor("#806000"))
                        self.ui.tableWidget.setItem(row, column, cell)
                        stored_cells.append(self._make_stored_cell(
                            column, item.item_id, text, None, unit, TestStatus.PENDING, message))
                        continue
                    self._set_error_cell(row, column, result.message or "测量点缺失")
                    stored_cells.append(
                        self._make_stored_cell(
                            column,
                            item.item_id,
                            "错误",
                            None,
                            "",
                            TestStatus.ERROR,
                            result.message or "测量点缺失",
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
        cell = self._write_primary_result_cell(row, columns[0], item, result)
        self._persist_cells([cell], item, result)

    def _write_primary_result_cell(self, row, column, item, result):
        if result.value is None:
            message = result.message or "测试没有返回数值"
            self._set_error_cell(row, column, message)
            return self._make_stored_cell(column, item.item_id, "错误", None, result.unit, TestStatus.ERROR, message)
        passed = result.metadata.get("primary_result_passed", result.passed)
        status = self._status_from_passed(passed) if "primary_result_passed" in result.metadata else result.status
        self._set_result_cell(row, column, result.value, result.unit, passed, result.message)
        return self._make_stored_cell(column, item.item_id, format(float(result.value), ".6g"),
                                      result.value, result.unit, status, result.message)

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
        cell.setData(RESULT_VALUE_ROLE, float(value))
        cell.setData(RESULT_UNIT_ROLE, unit)
        cell.setData(RESULT_STATUS_ROLE, self._status_from_passed(passed).value)
        cell.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        cell.setToolTip(f"{message}\n单位：{unit}".strip())
        if passed is True:
            cell.setForeground(QColor("#008000"))
        elif passed is False:
            cell.setForeground(QColor("#CC0000"))
            cell.setBackground(QColor("#fff0f1"))
        self.ui.tableWidget.setItem(row, column, cell)

    def _set_error_cell(self, row: int, column: int, message: str) -> None:
        cell = QTableWidgetItem("错误")
        cell.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
        cell.setForeground(QColor("#CC0000"))
        cell.setBackground(QColor("#fff0f1"))
        cell.setData(RESULT_STATUS_ROLE, TestStatus.ERROR.value)
        cell.setToolTip(message)
        self.ui.tableWidget.setItem(row, column, cell)

    def _show_current_item(self, item: TestItem, row: int) -> None:
        index = self.ui.comboBox.findData(item.item_id, role=Qt.ItemDataRole.UserRole)
        if index >= 0:
            self.ui.comboBox.setCurrentIndex(index)
        self.ui.label_6.setText(self.selection_service.display_label(item))
        self.ui.label_6.setToolTip(self.selection_service.display_label(item))
        columns = self._project_columns_by_id.get(item.item_id, [])
        self.result_delegate.set_active(row, columns)
        table = self.ui.tableWidget
        column = next((column for column in columns if not table.isColumnHidden(column)), None)
        if column is not None:
            table.setCurrentCell(row, column)
            table.scrollTo(table.currentIndex(), QAbstractItemView.ScrollHint.PositionAtCenter)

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
                cell.setData(RESULT_VALUE_ROLE, stored_cell.numeric_value)
                cell.setData(RESULT_UNIT_ROLE, stored_cell.unit)
                cell.setData(RESULT_STATUS_ROLE, stored_cell.status)
                cell.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                cell.setToolTip(
                    f"{stored_cell.message}\n单位：{stored_cell.unit}".strip()
                )
                if stored_cell.status == TestStatus.PASSED.value:
                    cell.setForeground(QColor("#008000"))
                elif stored_cell.status == TestStatus.PENDING.value:
                    cell.setForeground(QColor("#806000"))
                elif stored_cell.status in {
                    TestStatus.FAILED.value,
                    TestStatus.ERROR.value,
                }:
                    cell.setForeground(QColor("#CC0000"))
                    cell.setBackground(QColor("#fff0f1"))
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
        if hasattr(self, "table_controls"):
            self.table_controls.execution_changed()
        self.serial_controller.set_enabled(enabled)
        for item_id, button in self._button_test_buttons.items():
            button.setEnabled(enabled and item_id in self._button_test_items)
        for widget in (
            self.ui.pushButton, self.ui.pushButton_2, self.ui.pushButton_3,
            self.ui.pushButton_9, self.ui.pushButton_10, self.ui.lineEdit,
            self.ui.lineEdit_2, self.ui.rearAttenuationEdit, self.ui.checkBox, self.ui.checkBox_2,
            self.ui.DelayhorizontalSlider, self.ui.DelaylineEdit_3, self._noise_button,
        ):
            widget.setEnabled(enabled)
        self.ui.comboBox.setEnabled(enabled and self.ui.comboBox.count() > 0)
        self.ui.pushButton_13.setEnabled(enabled and self.selection_service.has_project and bool(self._table_columns))
        self.ui.exportReportButton.setEnabled(enabled and self.selection_service.has_project and bool(self._table_columns))
        self.ui.getCurve.setEnabled(enabled and self.selection_service.has_project and bool(self._table_columns))
        self.ui.actionTestSelectedCell.setEnabled(enabled and self.selection_service.has_project)
        self.ui.pushButton_11.setEnabled(self._execution_active and not self._cancel_requested)
        self.ui.actionManageMethods.setEnabled(enabled)
        self.ui.actionManageProjects.setEnabled(enabled)
        self.ui.actionExportResults.setEnabled(enabled and self.selection_service.has_project and bool(self._table_columns))
        self.ui.actionNewConfig.setEnabled(enabled and self.config_service.current_path is not None)
        self.ui.actionEditConfig.setEnabled(enabled and bool(self.config_service.configs))
        self.power_config_button.setEnabled(enabled and self.selection_service.has_project)
        self.ui.actionExportHistory.setEnabled(
            enabled and bool(self.config_service.configs) and self.test_data_repository is not None
        )
        self.ui.menu_2.setEnabled(enabled and bool(self.config_service.configs))
        for widget in self.child_windows.values():
            widget.setEnabled(enabled or isinstance(widget, (WorkflowMonitorDialog, AttachedToolWindow)))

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
        def unregister(*_args):
            if self.child_windows.get(window_name) is widget:
                self.child_windows.pop(window_name, None)
        widget.destroyed.connect(unregister)

    def closeEvent(self, event) -> None:
        super().closeEvent(event)
        if self._close_requested or not event.isAccepted():
            return
        self._close_requested = True
        self.hide()
        self.closing.emit()
        for widget in list(self.child_windows.values()):
            widget.hide()
            widget.close()
        if self._execution_active:
            self.cancel_testing()
        self._save_settings()
        self._set_execution_controls_enabled(False)
        self._maybe_shutdown()

    @Slot()
    def _maybe_shutdown(self) -> None:
        if (not self._close_requested or self._shutdown_complete or self.project_restore_pending
                or self._execution_active or self._shutdown_worker is not None):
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
            logging.getLogger(__name__).warning("退出时仪器清理失败：%s", "\n".join(errors))
        self.closed.emit()
