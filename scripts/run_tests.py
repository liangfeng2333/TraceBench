"""运行完整测试，并在各用例结束后在主线程释放 Qt 测试窗口。"""

import faulthandler
import gc
from pathlib import Path
import sys
import unittest


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def dispose_test_windows():
    widgets = sys.modules.get('PySide6.QtWidgets')
    if widgets is None:
        return
    application = widgets.QApplication.instance()
    if application is None:
        return
    from PySide6.QtCore import QCoreApplication, QEvent
    from shiboken6 import isValid

    # close() 只隐藏窗口。延后到循环 GC 或解释器关闭时再销毁 Qt 对象，会使
    # 大批界面用例在任意一次新窗口分配时重入原生析构；这里明确完成销毁。
    for window in application.topLevelWidgets():
        if isValid(window):
            window.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    application.processEvents()
    gc.collect()


class QtTestResult(unittest.TextTestResult):
    def stopTest(self, test):
        try:
            dispose_test_windows()
        finally:
            super().stopTest(test)


if __name__ == '__main__':
    faulthandler.enable()
    suite = unittest.defaultTestLoader.discover(str(ROOT / 'tests'))
    result = unittest.TextTestRunner(resultclass=QtTestResult).run(suite)
    dispose_test_windows()
    raise SystemExit(0 if result.wasSuccessful() else 1)
