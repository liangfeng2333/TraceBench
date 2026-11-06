"""主窗口串口选择、连接及 Qt 串口会话的生命周期。"""

from collections import deque
from dataclasses import dataclass, field
from datetime import datetime
from threading import Event
from typing import Any, Callable, Mapping, Optional, Sequence, Tuple

from PySide6.QtCore import QEventLoop, QIODevice, QObject, QThread, QTimer, Qt, Signal, Slot
from PySide6.QtSerialPort import QSerialPort, QSerialPortInfo
from PySide6.QtWidgets import QComboBox, QPushButton


@dataclass
class _SerialSendRequest:
    commands: Tuple[bytes, ...]
    is_cancelled: Callable[[], bool]
    done: Event = field(default_factory=Event)
    error: Optional[Exception] = None
    manual: bool = False
    require_open: bool = False


@dataclass(frozen=True)
class SerialTrafficRecord:
    timestamp: datetime
    direction: str
    payload: bytes


class SerialPortController(QObject):
    settings_changed = Signal()
    message = Signal(str)
    error = Signal(str)
    state_changed = Signal()
    traffic_recorded = Signal(object)
    manual_send_finished = Signal(str)
    _send_requested = Signal(object)
    _send_finished = Signal(object)

    BAUD_RATES = (9600, 19200, 38400, 57600, 115200, 230400, 460800, 921600)
    WRITE_TIMEOUT_MS = 5000

    def __init__(
        self,
        port_selector: QComboBox,
        baud_selector: QComboBox,
        toggle_button: QPushButton,
        settings: Mapping[str, Any],
        parent: Optional[QObject] = None,
    ) -> None:
        super().__init__(parent)
        self.port_selector = port_selector
        self.baud_selector = baud_selector
        self.toggle_button = toggle_button
        self.serial_port = QSerialPort(self)
        self._enabled = True
        self._opening = False
        self._closing = False
        self._send_request: Optional[_SerialSendRequest] = None
        self.traffic_history = deque(maxlen=2000)
        self._command_index = 0
        self._payload = b""
        self._queued_bytes = 0
        self._written_bytes = 0
        self._send_timeout = QTimer(self)
        self._send_timeout.setSingleShot(True)
        self._send_timeout.timeout.connect(self._send_timed_out)
        self._send_poll = QTimer(self)
        self._send_poll.setInterval(20)
        self._send_poll.timeout.connect(self._check_send_cancelled)
        self._send_requested.connect(self._start_send, Qt.ConnectionType.QueuedConnection)
        self.serial_port.bytesWritten.connect(self._on_bytes_written)
        self.serial_port.readyRead.connect(self._read_available_data)
        saved_port = settings.get("serial_port", "")
        self._preferred_port = saved_port if isinstance(saved_port, str) else ""

        self.baud_selector.clear()
        for rate in self.BAUD_RATES:
            self.baud_selector.addItem(f"{rate} bps", rate)
        saved_baud = settings.get("serial_baud_rate", 9600)
        index = self.baud_selector.findData(saved_baud)
        self.baud_selector.setCurrentIndex(max(0, index))
        self.baud_selector.setToolTip("波特率；数据格式：8 位数据位、无校验、1 位停止位、无流控")
        self.port_selector.clear()
        self.port_selector.setPlaceholderText("无可用串口")
        self.port_selector.setToolTip("自动刷新本机可用串口")
        self.refresh_ports()

        self.port_selector.currentIndexChanged.connect(self._selection_changed)
        self.baud_selector.currentIndexChanged.connect(self.settings_changed)
        self.toggle_button.clicked.connect(self.toggle_connection)
        self.serial_port.errorOccurred.connect(self._on_serial_error)
        self._refresh_timer = QTimer(self)
        self._refresh_timer.setInterval(2000)
        self._refresh_timer.timeout.connect(self.refresh_ports)
        self._refresh_timer.start()

    def settings(self) -> dict:
        return {
            "serial_port": self.port_selector.currentData() or self._preferred_port,
            "serial_baud_rate": self.baud_selector.currentData(),
        }

    def _selection_changed(self, _index: int) -> None:
        self._preferred_port = self.port_selector.currentData() or self._preferred_port
        self.settings_changed.emit()

    def refresh_ports(self) -> None:
        if not self._enabled or self.serial_port.isOpen():
            return
        ports = sorted(QSerialPortInfo.availablePorts(), key=lambda port: port.portName())
        names = [port.portName() for port in ports]
        previous = [self.port_selector.itemData(i) for i in range(self.port_selector.count())]
        if names != previous:
            selected = self.port_selector.currentData() or self._preferred_port
            was_blocked = self.port_selector.blockSignals(True)
            try:
                self.port_selector.clear()
                for port in ports:
                    self.port_selector.addItem(port.portName(), port.portName())
                    self.port_selector.setItemData(
                        self.port_selector.count() - 1, port.description(),
                        Qt.ItemDataRole.ToolTipRole,
                    )
                index = self.port_selector.findData(selected)
                self.port_selector.setCurrentIndex(index if index >= 0 else (0 if ports else -1))
            finally:
                self.port_selector.blockSignals(was_blocked)
        self._update_controls()

    def set_enabled(self, enabled: bool) -> None:
        self._enabled = enabled
        self._update_controls()

    def _update_controls(self) -> None:
        opened = self.serial_port.isOpen()
        self.port_selector.setEnabled(self._enabled and not opened)
        self.baud_selector.setEnabled(self._enabled and not opened)
        self.toggle_button.setEnabled(self._enabled and (opened or self.port_selector.count() > 0))
        self.toggle_button.setText("关闭串口" if opened else "打开串口")
        self.state_changed.emit()

    @property
    def is_sending(self) -> bool:
        return self._send_request is not None

    @property
    def manual_send_block_reason(self) -> str:
        if not self.serial_port.isOpen():
            return "请先在主窗口打开串口"
        if not self._enabled:
            return "测试运行或退出期间暂停手动发送"
        if self.is_sending:
            return "串口正在发送，请稍候"
        return ""

    def send_manual(self, payload: bytes) -> None:
        """复用现有发送队列，异步完成手动发送，不阻塞界面。"""
        reason = self.manual_send_block_reason
        if reason:
            raise RuntimeError(reason)
        if not payload:
            raise ValueError("请输入要发送的数据")
        self._start_send(_SerialSendRequest((payload,), lambda: False, manual=True))

    def _record_traffic(self, direction: str, payload: bytes) -> None:
        if payload:
            record = SerialTrafficRecord(datetime.now(), direction, payload)
            self.traffic_history.append(record)
            self.traffic_recorded.emit(record)

    def clear_traffic(self) -> None:
        self.traffic_history.clear()

    def _read_available_data(self) -> None:
        self._record_traffic("RX", bytes(self.serial_port.readAll()))

    def toggle_connection(self) -> None:
        if not self._enabled:
            return
        if self.serial_port.isOpen():
            self.close()
            self.message.emit("串口已关闭")
            self.refresh_ports()
            return
        name = self.port_selector.currentData()
        if not name:
            self.error.emit("未检测到可用串口，请连接设备后重试。")
            return
        self._opening = True
        try:
            self.serial_port.setPortName(name)
            configured = (
                self.serial_port.setBaudRate(self.baud_selector.currentData())
                and self.serial_port.setDataBits(QSerialPort.DataBits.Data8)
                and self.serial_port.setParity(QSerialPort.Parity.NoParity)
                and self.serial_port.setStopBits(QSerialPort.StopBits.OneStop)
                and self.serial_port.setFlowControl(QSerialPort.FlowControl.NoFlowControl)
            )
            opened = configured and self.serial_port.open(QIODevice.OpenModeFlag.ReadWrite)
            if not opened:
                details = self.serial_port.errorString()
                self.close()
                self.error.emit(f"无法打开串口 {name}：{details}")
                return
        finally:
            self._opening = False
            self._update_controls()
        self._preferred_port = name
        self.settings_changed.emit()
        self.message.emit(f"串口 {name} 已打开，波特率 {self.baud_selector.currentData()} bps（8N1）")

    def _on_serial_error(self, error: QSerialPort.SerialPortError) -> None:
        if self._opening or self._closing or not self.serial_port.isOpen():
            return
        if error in (
            QSerialPort.SerialPortError.ResourceError,
            QSerialPort.SerialPortError.DeviceNotFoundError,
            QSerialPort.SerialPortError.PermissionError,
            QSerialPort.SerialPortError.ReadError,
            QSerialPort.SerialPortError.WriteError,
        ):
            details = self.serial_port.errorString()
            self.close()
            self.error.emit(f"串口连接中断：{details}")

    def send_commands(self, commands: Sequence[bytes], *, is_cancelled: Callable[[], bool],
                      require_open: bool = False) -> None:
        """工作线程等待发送完成，实际串口读写始终由串口所属的界面线程执行。"""
        if not commands:
            return
        request = _SerialSendRequest(tuple(commands), is_cancelled, require_open=require_open)
        if QThread.currentThread() == self.thread():
            # 兼容直接调用执行服务；嵌套事件循环仍处理界面、取消和串口事件。
            loop = QEventLoop()

            def finish(completed):
                if completed is request:
                    loop.quit()

            self._send_finished.connect(finish)
            try:
                self._send_requested.emit(request)
                loop.exec()
            finally:
                self._send_finished.disconnect(finish)
        else:
            self._send_requested.emit(request)
            request.done.wait()
        if request.error is not None:
            raise request.error

    @Slot(object)
    def _start_send(self, request: _SerialSendRequest) -> None:
        if self._send_request is not None:
            request.error = RuntimeError("串口正在发送另一组指令")
            request.done.set()
            self._send_finished.emit(request)
            return
        if not self.serial_port.isOpen():
            if request.require_open:
                request.error = RuntimeError("串口未连接，请在主窗口打开串口")
            request.done.set()
            self._send_finished.emit(request)
            return
        self._send_request = request
        self._command_index = 0
        self._send_poll.start()
        self.state_changed.emit()
        self._send_next_command()

    def _check_send_cancelled(self) -> bool:
        if self._send_request is not None and self._send_request.is_cancelled():
            self._finish_send(RuntimeError("串口指令发送已取消"))
            return True
        return False

    def _send_next_command(self) -> None:
        if self._check_send_cancelled() or self._send_request is None:
            return
        if not self.serial_port.isOpen():
            self._finish_send(RuntimeError("串口已关闭"))
            return
        if self._command_index >= len(self._send_request.commands):
            self._finish_send()
            return
        self._payload = self._send_request.commands[self._command_index]
        self._queued_bytes = 0
        self._written_bytes = 0
        self._send_timeout.start(self.WRITE_TIMEOUT_MS)
        self._queue_remaining_bytes()

    def _queue_remaining_bytes(self) -> None:
        request = self._send_request
        if request is None:
            return
        try:
            accepted = self.serial_port.write(self._payload[self._queued_bytes:])
            if request is not self._send_request:
                return
            if accepted <= 0:
                raise RuntimeError(self.serial_port.errorString())
            self._queued_bytes += accepted
        except Exception as exc:
            self._finish_send(RuntimeError(f"第 {self._command_index + 1} 条指令写入失败: {exc}"))

    def _on_bytes_written(self, count: int) -> None:
        if self._send_request is None:
            return
        self._record_traffic("TX", self._payload[self._written_bytes:self._written_bytes + count])
        if self._check_send_cancelled():
            return
        self._written_bytes += count
        if self._written_bytes < self._queued_bytes:
            return
        if self._queued_bytes < len(self._payload):
            self._queue_remaining_bytes()
            return
        self._send_timeout.stop()
        self._command_index += 1
        self._send_next_command()

    def _send_timed_out(self) -> None:
        self._finish_send(RuntimeError(f"第 {self._command_index + 1} 条串口指令发送超时"))

    def _finish_send(self, error: Optional[Exception] = None) -> None:
        request = self._send_request
        if request is None:
            return
        self._send_request = None
        self._send_timeout.stop()
        self._send_poll.stop()
        if error is not None:
            # 关闭失败会话，防止已排队的数据在后续测试中迟发。
            self.close()
        request.error = error
        request.done.set()
        self._send_finished.emit(request)
        self.state_changed.emit()
        if request.manual:
            self.manual_send_finished.emit(str(error) if error else "")

    def close(self) -> None:
        self._closing = True
        try:
            if self.serial_port.isOpen():
                self.serial_port.close()
        finally:
            self._closing = False
            self._update_controls()
            self._finish_send(RuntimeError("串口已关闭，指令发送中断"))

    def shutdown(self) -> None:
        self._refresh_timer.stop()
        self.set_enabled(False)
        self.close()
