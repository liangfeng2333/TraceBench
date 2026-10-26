"""让纯数据校验和文件操作在后台执行，界面显示忙碌进度。"""

from PySide6.QtCore import QTimer, Qt, Slot
from PySide6.QtWidgets import QApplication, QDialog, QProgressDialog

from autotesting.presentation.background_task import BackgroundTask


class _OperationProgressDialog(QProgressDialog):
    def __init__(self, parent, message, operation):
        super().__init__(message, "", 0, 0, parent)
        self.setWindowTitle("正在处理")
        self.setWindowModality(Qt.WindowModality.ApplicationModal)
        self.setWindowFlag(Qt.WindowType.WindowCloseButtonHint, False)
        self.setCancelButton(None)
        self.setMinimumDuration(0)
        self.setMinimumWidth(340)
        self.setAutoClose(False)
        self.setAutoReset(False)
        self._completed = False
        self.worker = BackgroundTask(operation, self)
        self.worker.finished.connect(self._finish)

    @Slot()
    def _finish(self):
        self.worker.wait()
        self._completed = True
        self.done(QDialog.DialogCode.Accepted)

    def reject(self):
        if self._completed:
            super().reject()

    def closeEvent(self, event):
        if self._completed:
            super().closeEvent(event)
        else:
            event.ignore()


def run_with_progress(parent, message, operation):
    """operation 只能访问数据或文件；读取控件及更新界面留在调用线程。"""
    parent = QApplication.activeModalWidget() or parent
    dialog = _OperationProgressDialog(parent, message, operation)
    try:
        QTimer.singleShot(0, dialog.worker.start)
        dialog.exec()
        dialog.worker.wait()
        if dialog.worker.error is not None:
            raise dialog.worker.error
        return dialog.worker.result
    finally:
        dialog.deleteLater()
