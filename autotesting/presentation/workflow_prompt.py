"""将测试线程的提示请求交给界面线程，确认、取消和超时均能结束等待。"""

from dataclasses import dataclass, field
from threading import Event

from PySide6.QtCore import QObject, QThread, Qt, Signal, Slot
from PySide6.QtWidgets import QMessageBox

from autotesting.application.rf_test_steps import TestExecutionCancelled, TestExecutionError


@dataclass(eq=False)
class _PromptRequest:
    title: str
    message: str
    done: Event = field(default_factory=Event)
    confirmed: bool = False
    error: Exception | None = None


class WorkflowPromptController(QObject):
    requested = Signal(object)
    dismissed = Signal(object)

    def __init__(self, parent):
        super().__init__(parent)
        self._dialogs = {}
        self.requested.connect(self._show, Qt.ConnectionType.QueuedConnection)
        self.dismissed.connect(self._dismiss, Qt.ConnectionType.QueuedConnection)

    def show_prompt(self, title, message, *, check_cancelled):
        if QThread.currentThread() == self.thread():
            raise TestExecutionError("弹窗提示步骤必须在测试工作线程执行")
        check_cancelled()
        request = _PromptRequest(title, message)
        self.requested.emit(request)
        try:
            while not request.done.wait(.05):
                check_cancelled()
            check_cancelled()
            if request.error is not None:
                raise request.error
            if not request.confirmed:
                raise TestExecutionCancelled("用户在提示弹窗中停止测试")
        finally:
            request.done.set()
            self.dismissed.emit(request)

    @Slot(object)
    def _show(self, request):
        if request.done.is_set():
            return
        try:
            box = QMessageBox(self.parent())
            box.setWindowTitle(request.title)
            box.setIcon(QMessageBox.Icon.Information)
            box.setTextFormat(Qt.TextFormat.PlainText)
            box.setText(request.message)
            box.setStandardButtons(QMessageBox.StandardButton.Ok | QMessageBox.StandardButton.Cancel)
            box.button(QMessageBox.StandardButton.Ok).setText("继续测试")
            box.button(QMessageBox.StandardButton.Cancel).setText("停止测试")
            box.setDefaultButton(QMessageBox.StandardButton.Ok)
            box.setEscapeButton(QMessageBox.StandardButton.Cancel)
            box.setWindowModality(Qt.WindowModality.WindowModal)
            self._dialogs[request] = box
            box.finished.connect(lambda result: self._finish(request, result))
            box.open()
        except Exception as exc:
            request.error = exc
            request.done.set()
            self._dismiss(request)

    def _finish(self, request, result):
        request.confirmed = result == QMessageBox.StandardButton.Ok
        request.done.set()
        box = self._dialogs.pop(request, None)
        if box is not None:
            box.deleteLater()

    @Slot(object)
    def _dismiss(self, request):
        box = self._dialogs.pop(request, None)
        if box is not None:
            box.reject()
            box.deleteLater()
