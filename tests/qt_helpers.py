"""等待后台 Qt 操作结束，保持界面事件循环处理信号。"""

import time

from PySide6.QtWidgets import QApplication


def wait_until(predicate, timeout: float = 5.0) -> None:
    deadline = time.monotonic() + timeout
    application = QApplication.instance()
    while not predicate():
        application.processEvents()
        if time.monotonic() >= deadline:
            raise AssertionError("后台操作未在预期时间内完成")
        time.sleep(0.005)
    application.processEvents()
