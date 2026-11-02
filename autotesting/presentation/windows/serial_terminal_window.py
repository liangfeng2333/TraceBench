"""可在主窗口两侧吸附的串口收发窗口，与自动测试共享一个串口会话。"""

from collections import deque

from PySide6.QtGui import QFontDatabase

from autotesting.presentation.serial_port_controller import SerialPortController
from autotesting.presentation.windows.attached_tool_window import AttachedToolWindow
from autotesting.presentation.generated.serial_terminal_ui import Ui_SerialTerminalWindow


class SerialTerminalWindow(AttachedToolWindow):
    def __init__(self, controller: SerialPortController, parent):
        super().__init__(parent)
        self.controller = controller
        self._records = deque(controller.traffic_history, maxlen=2000)
        self.ui = Ui_SerialTerminalWindow()
        self.ui.setupUi(self)
        for combo in (self.ui.display_format, self.ui.send_format):
            combo.setItemData(0, "hex")
            combo.setItemData(1, "text")
        self.ui.log_edit.setFont(QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont))
        for index, value in enumerate((b"", b"\r\n", b"\n", b"\r")):
            self.ui.line_ending.setItemData(index, value)
        controller.traffic_recorded.connect(self._append_record)
        controller.state_changed.connect(self._update_state)
        controller.manual_send_finished.connect(self._send_finished)
        self.ui.send_format.currentIndexChanged.connect(self._update_send_format)
        self.ui.display_format.currentIndexChanged.connect(self._render_records)
        self.ui.clear_button.clicked.connect(self._clear_records)
        self.ui.send_button.clicked.connect(self.send_input)
        self.ui.input_edit.returnPressed.connect(self.send_input)
        self._update_send_format()
        self._update_state()
        self._render_records()

    def _update_send_format(self, *_args):
        is_text = self.ui.send_format.currentData() == "text"
        self.ui.line_ending.setEnabled(is_text)
        self.ui.input_edit.setPlaceholderText("输入文本，按 Enter 发送" if is_text else "例如 AA 03 01 EE，按 Enter 发送")

    def _update_state(self):
        serial = self.controller.serial_port
        if serial.isOpen():
            self.ui.connection_label.setText(
                f"已连接：{self.controller.port_selector.currentData()} · "
                f"{self.controller.baud_selector.currentData()} bps · 8N1"
            )
        else:
            self.ui.connection_label.setText("串口未连接，请在主窗口选择串口并打开")
        reason = self.controller.manual_send_block_reason
        self.ui.send_button.setEnabled(not reason)
        self.ui.send_button.setToolTip(reason)
        self.ui.feedback_label.setText(reason)

    def send_input(self):
        if self.controller.manual_send_block_reason:
            self.ui.feedback_label.setText(self.controller.manual_send_block_reason)
            return
        text = self.ui.input_edit.text()
        try:
            if self.ui.send_format.currentData() == "hex":
                try:
                    payload = bytes.fromhex(text)
                except ValueError:
                    raise ValueError("HEX 格式无效，请填写完整的十六进制字节，例如 AA 03 01 EE") from None
            else:
                payload = text.encode("utf-8")
                if payload:
                    payload += self.ui.line_ending.currentData()
            self.controller.send_manual(payload)
        except (ValueError, RuntimeError) as exc:
            self.ui.feedback_label.setText(str(exc))

    def _send_finished(self, error):
        self.ui.feedback_label.setText(f"发送失败：{error}" if error else "发送完成")

    def _format_record(self, record):
        if self.ui.display_format.currentData() == "hex":
            content = record.payload.hex(" ").upper()
        else:
            # 转义控制字符，确保每条原始数据块始终只占一条记录。
            content = "".join(
                character if character.isprintable() else repr(character)[1:-1]
                for character in record.payload.decode("utf-8", errors="backslashreplace")
            )
        label = "发送 TX" if record.direction == "TX" else "接收 RX"
        timestamp = record.timestamp.strftime("%H:%M:%S.%f")[:-3]
        return f"[{timestamp}] {label} ({len(record.payload)} B)  {content}"

    def _append_record(self, record):
        self._records.append(record)
        self.ui.log_edit.appendPlainText(self._format_record(record))

    def _render_records(self, *_args):
        self.ui.log_edit.setPlainText("\n".join(self._format_record(record) for record in self._records))
        self.ui.log_edit.verticalScrollBar().setValue(self.ui.log_edit.verticalScrollBar().maximum())

    def _clear_records(self):
        self.controller.clear_traffic()
        self._records.clear()
        self.ui.log_edit.clear()
