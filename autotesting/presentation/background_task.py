"""在工作线程执行阻塞操作，完成后由界面线程读取结果。"""

from typing import Any, Callable, Optional
from threading import Lock

from PySide6.QtCore import QThread, Qt, Signal, Slot


class BackgroundTask(QThread):
    """只在 run 中执行任务；所有 QWidget 操作留在 finished 的接收槽。"""

    progress = Signal(object)
    _progress_ready = Signal()

    def __init__(self, operation: Callable[[], Any], parent=None) -> None:
        super().__init__(parent)
        self._operation = operation
        self.result: Any = None
        self.error: Optional[Exception] = None
        self._progress_lock = Lock()
        self._pending_progress = None
        self._progress_queued = False
        self._progress_ready.connect(self.flush_progress, Qt.ConnectionType.QueuedConnection)

    def report_progress(self, event):
        """只保留最新快照，避免快速流程堵塞界面事件队列。"""
        with self._progress_lock:
            self._pending_progress = event
            if self._progress_queued:
                return
            self._progress_queued = True
        self._progress_ready.emit()

    @Slot()
    def flush_progress(self):
        with self._progress_lock:
            event = self._pending_progress
            self._pending_progress = None
            self._progress_queued = False
        if event is not None:
            self.progress.emit(event)

    def run(self) -> None:
        try:
            self.result = self._operation()
        except Exception as exc:
            self.error = exc
