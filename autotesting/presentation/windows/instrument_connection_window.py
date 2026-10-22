"""仪器连接窗口控制器。"""

from typing import Dict, List, Mapping, Tuple

from PySide6.QtCore import Signal, Slot
from PySide6.QtWidgets import QCheckBox, QLineEdit, QMessageBox, QWidget

from autotesting.application.instrument_connection_service import (
    InstrumentConnectionError,
    InstrumentConnectionService,
)
from autotesting.presentation.generated.connect_ui import Ui_Form as ConnectUi
from autotesting.presentation.background_task import BackgroundTask


class InstrumentConnectionWindow(QWidget):
    """连接或显式断开勾选的仪器；关闭窗口不会断开任何连接。"""

    _CONNECTED_STYLE = "QCheckBox { color: #008000; }"
    _DISCONNECTED_STYLE = "QCheckBox { color: #CC0000; }"
    operation_finished = Signal()
    address_changed = Signal(str, str)

    def __init__(self, connection_service: InstrumentConnectionService, saved_addresses: Mapping[str, str] = None) -> None:
        super().__init__()
        self.connection_service = connection_service
        self._task = None
        self._close_requested = False
        self._operation_title = ""
        self.ui = ConnectUi()
        self.ui.setupUi(self)
        self.setWindowTitle("仪器连接")

        self._controls: Dict[str, Tuple[QCheckBox, QLineEdit]] = {
            "signal_source": (self.ui.CBSS, self.ui.LESS),
            "spectrum_analyzer": (self.ui.CBSA, self.ui.LESA),
            "power_supply": (self.ui.CBPS, self.ui.LEPS),
        }
        for instrument_id, (_check_box, line_edit) in self._controls.items():
            line_edit.setPlaceholderText("请输入仪器 IP 地址")
            line_edit.setText(str((saved_addresses or {}).get(instrument_id, "")))
            line_edit.textChanged.connect(
                lambda value, key=instrument_id: self.address_changed.emit(key, value)
            )

        self.ui.BTconnect.clicked.connect(self.connect_selected)
        self.ui.BTdisconnect.clicked.connect(self.disconnect_selected)
        self.ui.BTclose.clicked.connect(self.close)
        self.refresh_states()

    def connect_selected(self) -> None:
        if self.is_busy:
            return
        selected_ids = self._selected_instrument_ids()
        if not selected_ids:
            QMessageBox.warning(self, "未选择仪器", "请先勾选需要连接的仪器")
            return

        targets = [
            (instrument_id, self._controls[instrument_id][1].text())
            for instrument_id in selected_ids
        ]
        self._start_operation("仪器连接失败", lambda: self._connect_targets(targets))

    def disconnect_selected(self) -> None:
        if self.is_busy:
            return
        selected_ids = self._selected_instrument_ids()
        if not selected_ids:
            QMessageBox.warning(self, "未选择仪器", "请先勾选需要断开的仪器")
            return

        self._start_operation("仪器断开失败", lambda: self._disconnect_targets(selected_ids))

    @property
    def is_busy(self) -> bool:
        return self._task is not None

    def _start_operation(self, title: str, operation) -> None:
        self._operation_title = title
        self.ui.BTconnect.setEnabled(False)
        self.ui.BTdisconnect.setEnabled(False)
        self._task = BackgroundTask(operation, self)
        self._task.finished.connect(self._on_operation_finished)
        self._task.start()

    def _connect_targets(self, targets) -> List[str]:
        errors: List[str] = []
        for instrument_id, address in targets:
            try:
                self.connection_service.connect(instrument_id, address)
            except InstrumentConnectionError as exc:
                errors.append(str(exc))
        return errors

    def _disconnect_targets(self, instrument_ids) -> List[str]:
        errors: List[str] = []
        for instrument_id in instrument_ids:
            try:
                self.connection_service.disconnect(instrument_id)
            except InstrumentConnectionError as exc:
                errors.append(str(exc))
        return errors

    @Slot()
    def _on_operation_finished(self) -> None:
        task = self._task
        task.wait()
        errors = [str(task.error)] if task.error else task.result
        self._task = None
        task.deleteLater()
        self.ui.BTconnect.setEnabled(True)
        self.ui.BTdisconnect.setEnabled(True)
        self.refresh_states()
        self._show_errors(self._operation_title, errors)
        self.operation_finished.emit()
        if self._close_requested:
            self.close()

    def closeEvent(self, event) -> None:
        if self.is_busy:
            self._close_requested = True
            event.ignore()
            return
        super().closeEvent(event)

    def refresh_states(self) -> None:
        for instrument_id, (check_box, line_edit) in self._controls.items():
            state = self.connection_service.state(instrument_id)
            check_box.setStyleSheet(
                self._CONNECTED_STYLE if state.connected else self._DISCONNECTED_STYLE
            )
            check_box.setToolTip(
                (
                    f"已连接：{state.address}\n"
                    f"设备：{state.identity or state.model_name}\n"
                    f"控制指令集：{state.command_profile}"
                    if state.connected
                    else "未连接"
                )
            )
            if state.address and (state.connected or not line_edit.text().strip()):
                line_edit.setText(state.address)
            line_edit.setReadOnly(state.connected)

    def _selected_instrument_ids(self) -> List[str]:
        return [
            instrument_id
            for instrument_id, (check_box, _line_edit) in self._controls.items()
            if check_box.isChecked()
        ]

    def _show_errors(self, title: str, errors: List[str]) -> None:
        if errors:
            QMessageBox.warning(self, title, "\n".join(errors))
