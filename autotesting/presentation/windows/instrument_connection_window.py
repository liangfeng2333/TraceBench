"""仪器连接窗口控制器。"""

from typing import Dict, List, Mapping, Tuple

from PySide6.QtCore import Signal, Slot
from PySide6.QtWidgets import QCheckBox, QInputDialog, QLabel, QLineEdit, QMessageBox, QWidget

from autotesting.application.instrument_connection_service import (
    InstrumentConnectionError,
    InstrumentConnectionService,
)
from autotesting.presentation.generated.connect_ui import Ui_Form as ConnectUi
from autotesting.presentation.background_task import BackgroundTask
from autotesting.presentation.theme import set_role
from autotesting.domain.instrument_discovery import InstrumentScanResult
from drivers.scpi_instrument import InstrumentDriverError, InstrumentIdentity


class InstrumentConnectionWindow(QWidget):
    """连接或显式断开勾选的仪器；关闭窗口不会断开任何连接。"""

    _CONNECTED_STYLE = "QCheckBox { color: #008000; }"
    _DISCONNECTED_STYLE = "QCheckBox { color: #CC0000; }"
    operation_finished = Signal()
    address_changed = Signal(str, str)
    selection_changed = Signal(str, bool)

    def __init__(
        self,
        connection_service: InstrumentConnectionService,
        saved_addresses: Mapping[str, str] = None,
        saved_selections: Mapping[str, bool] = None,
    ) -> None:
        super().__init__()
        self.connection_service = connection_service
        self._task = None
        self._close_requested = False
        self._operation_title = ""
        self._scanning = False
        self._known_models: Dict[str, Tuple[str, str]] = {}
        self.ui = ConnectUi()
        self.ui.setupUi(self)
        self.setWindowTitle("仪器连接")

        self._controls: Dict[str, Tuple[QCheckBox, QLineEdit]] = {
            "signal_source": (self.ui.CBSS, self.ui.LESS),
            "spectrum_analyzer": (self.ui.CBSA, self.ui.LESA),
            "power_supply": (self.ui.CBPS, self.ui.LEPS),
        }
        self._model_labels: Dict[str, QLabel] = {
            "signal_source": self.ui.ModelSS,
            "spectrum_analyzer": self.ui.ModelSA,
            "power_supply": self.ui.ModelPS,
        }
        self._status_labels = {}
        title = QLabel("连接状态")
        set_role(title, "section")
        self.ui.instrumentGrid.addWidget(title, 0, 3)
        for row, instrument_id in enumerate(self._controls, 1):
            label = QLabel()
            label.setMinimumWidth(70)
            self._status_labels[instrument_id] = label
            self.ui.instrumentGrid.addWidget(label, row, 3)
        for instrument_id, (check_box, line_edit) in self._controls.items():
            check_box.setChecked((saved_selections or {}).get(instrument_id) is True)
            check_box.toggled.connect(
                lambda checked, key=instrument_id: self.selection_changed.emit(key, checked)
            )
            line_edit.setPlaceholderText("请输入仪器 IP 地址")
            line_edit.setText(str((saved_addresses or {}).get(instrument_id, "")))
            line_edit.textChanged.connect(
                lambda value, key=instrument_id: self._on_address_changed(key, value)
            )

        self.ui.BTconnect.clicked.connect(self.connect_selected)
        self.ui.BTdisconnect.clicked.connect(self.disconnect_selected)
        self.ui.BTclose.clicked.connect(self.close)
        self.ui.BTscan.clicked.connect(self.scan_instruments)
        self.ui.scanStatus.hide()
        self.refresh_states()

    def scan_instruments(self) -> None:
        if self.is_busy:
            return
        known_addresses = tuple(line_edit.text().strip() for _, line_edit in self._controls.values())
        self.ui.scanStatus.setPlainText("正在扫描网络仪器并识别类型…")
        self.ui.scanStatus.show()
        self._start_operation("仪器扫描失败", lambda: self.connection_service.scan(known_addresses), scanning=True)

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

    def _start_operation(self, title: str, operation, scanning: bool = False) -> None:
        self._operation_title = title
        self._scanning = scanning
        self.ui.BTconnect.setEnabled(False)
        self.ui.BTdisconnect.setEnabled(False)
        self.ui.BTscan.setEnabled(False)
        self.ui.BTscan.setText("扫描中…" if scanning else "扫描仪器")
        for check_box, line_edit in self._controls.values():
            check_box.setEnabled(False)
            line_edit.setReadOnly(True)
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
        if self._scanning:
            if task.error:
                self.ui.scanStatus.setPlainText(f"扫描失败：{task.error}")
            else:
                self._apply_scan_result(task.result)
            errors = []
        else:
            errors = [str(task.error)] if task.error else task.result
        self._task = None
        task.deleteLater()
        self.ui.BTconnect.setEnabled(True)
        self.ui.BTdisconnect.setEnabled(True)
        self.ui.BTscan.setEnabled(True)
        self.ui.BTscan.setText("扫描仪器")
        for check_box, _line_edit in self._controls.values():
            check_box.setEnabled(True)
        self.refresh_states()
        self._show_errors(self._operation_title, errors)
        self.operation_finished.emit()
        if self._close_requested:
            self.close()

    def _apply_scan_result(self, result: InstrumentScanResult) -> None:
        for instrument in result.instruments:
            try:
                identity = InstrumentIdentity.parse(instrument.identity)
            except InstrumentDriverError:
                continue
            self._known_models[instrument.address] = (identity.model, identity.raw)
        filled = []
        for instrument_id, (check_box, line_edit) in self._controls.items():
            if self.connection_service.state(instrument_id).connected:
                continue
            candidates = [item for item in result.instruments if item.instrument_id == instrument_id]
            if not candidates:
                continue
            selected = candidates[0]
            if len(candidates) > 1:
                if self._close_requested:
                    continue
                labels = [f"{item.address} — {item.identity}" for item in candidates]
                current = next((i for i, item in enumerate(candidates)
                                if item.address == line_edit.text().strip()), 0)
                choice, accepted = QInputDialog.getItem(
                    self, "选择仪器", f"发现多台{check_box.text()}，请选择：", labels, current, False,
                )
                if not accepted:
                    continue
                selected = candidates[labels.index(choice)]
            line_edit.setText(selected.address)
            filled.append(f"{check_box.text()} {selected.address}")

        messages = ["扫描完成，已填入：" + "；".join(filled) if filled else "扫描完成，未填入新的 IP 地址。"]
        connected = [f"{state.display_name} {state.model_name} {state.address}"
                     for state in self.connection_service.states() if state.connected]
        if connected:
            messages.append("已连接仪器：" + "；".join(connected))
        inferred = [f"{item.address}：{item.classification_note}" for item in result.instruments
                    if item.instrument_id and item.classification_note]
        if inferred:
            messages.append("\n".join(inferred))
        unknown = [f"{item.address}：{item.identity}"
                   + (f"（{item.classification_note}）" if item.classification_note else "")
                   for item in result.instruments if not item.instrument_id]
        if unknown:
            messages.append("以下设备类型未识别，请手动选择类型并填写 IP：\n" + "\n".join(unknown))
        if not result.instruments and not connected:
            messages.append("未发现可识别的网络仪器；请检查仪器网络、VISA 配置，或手动填写 IP。")
        if result.errors:
            messages.append("部分设备扫描失败：\n" + "\n".join(result.errors))
        self.ui.scanStatus.setPlainText("\n".join(messages))
        for instrument_id in self._controls:
            self._refresh_model(instrument_id)

    def _on_address_changed(self, instrument_id: str, address: str) -> None:
        self._refresh_model(instrument_id)
        self.address_changed.emit(instrument_id, address)

    def _refresh_model(self, instrument_id: str) -> None:
        address = self._controls[instrument_id][1].text().strip()
        state = self.connection_service.state(instrument_id)
        if state.connected and state.address == address and state.model_name:
            self._known_models[address] = (state.model_name, state.identity)
        model, identity = self._known_models.get(address, ("", ""))
        label = self._model_labels[instrument_id]
        label.setText(model or "未识别")
        label.setToolTip(identity or "扫描或连接后显示仪器型号")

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
            label = self._status_labels[instrument_id]
            label.setText("已连接" if state.connected else "未连接")
            label.setStyleSheet(
                "color: #147d57; background: #eaf7f0; border-radius: 4px; padding: 5px 8px;"
                if state.connected else
                "color: #64748b; background: #edf1f7; border-radius: 4px; padding: 5px 8px;"
            )
            if state.address and (state.connected or not line_edit.text().strip()):
                line_edit.setText(state.address)
            line_edit.setReadOnly(state.connected)
            self._refresh_model(instrument_id)

    def _selected_instrument_ids(self) -> List[str]:
        return [
            instrument_id
            for instrument_id, (check_box, _line_edit) in self._controls.items()
            if check_box.isChecked()
        ]

    def _show_errors(self, title: str, errors: List[str]) -> None:
        if errors and not self._close_requested:
            QMessageBox.warning(self, title, "\n".join(errors))
