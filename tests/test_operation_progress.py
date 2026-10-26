"""后台操作完成前保持界面响应，并将错误交回调用方。"""

import os
from threading import Event
import unittest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from PySide6.QtCore import QThread, QTimer
from PySide6.QtWidgets import QApplication, QDialog

from autotesting.presentation.windows.operation_progress import run_with_progress


class OperationProgressTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_background_work_keeps_ui_responsive_and_waits_for_completion(self):
        parent = QDialog()
        self.addCleanup(parent.close)
        ready = Event()
        observations = []
        timer = QTimer()
        timer.setInterval(10)

        def tick():
            progress = self.app.activeModalWidget()
            if progress is None:
                return
            progress.reject()
            progress.close()
            observations.append(progress.isVisible())
            if len(observations) >= 3:
                ready.set()

        timer.timeout.connect(tick)
        timer.start()
        try:
            result = run_with_progress(parent, '正在保存…',
                lambda: (QThread.currentThread() != self.app.thread(), ready.wait(2)))
        finally:
            timer.stop()
        self.assertEqual((True, True), result)
        self.assertGreaterEqual(len(observations), 3)
        self.assertTrue(all(observations))
        self.assertEqual(QDialog.DialogCode.Rejected, parent.result())

    def test_failure_propagates_without_accepting_parent(self):
        parent = QDialog()
        self.addCleanup(parent.close)

        def fail():
            raise OSError('磁盘不可写')

        with self.assertRaisesRegex(OSError, '磁盘不可写'):
            run_with_progress(parent, '正在保存…', fail)
        self.assertEqual(QDialog.DialogCode.Rejected, parent.result())
        self.assertIsNone(self.app.activeModalWidget())
