"""在真实 Windows 事件循环中反复启动，并检查关闭按钮悬停不会退出。"""

import ctypes
from ctypes import wintypes
import json
import os
from pathlib import Path
import sys
import tempfile

os.environ["QT_QPA_PLATFORM"] = "windows"
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from PySide6.QtCore import QTimer, Qt
from PySide6.QtWidgets import QApplication
import autotesting.bootstrap as bootstrap


class InvisibleWindow(bootstrap.MainWindow):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.setWindowOpacity(0)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)


def run(cycles=8):
    bootstrap.MainWindow = InvisibleWindow
    app = QApplication([])
    api = ctypes.WinDLL("user32")
    api.SendMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    api.SendMessageW.restype = ctypes.c_ssize_t
    api.ClientToScreen.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.POINT)]
    reports = []
    with tempfile.TemporaryDirectory(dir=ROOT / "build/test-temp", prefix="startup-") as folder:
        os.environ["AUTOTESTING_DATA_DIR"] = folder
        for index in range(cycles):
            application = bootstrap.AutoTestingApplication(["startup-probe"])
            window = application.main_window
            expected_close = []
            def exercise():
                hwnd = int(window.winId())
                def button_position(code, screen=False):
                    center = window.title_bar.caption_button_rect(code).center()
                    ratio = window.devicePixelRatioF()
                    pos = wintypes.POINT(round(center.x() * ratio), round(center.y() * ratio))
                    if screen:
                        assert api.ClientToScreen(hwnd, ctypes.byref(pos))
                    return (pos.x & 0xffff) | ((pos.y & 0xffff) << 16)
                for expected_maximized in (True, False):
                    position = button_position(9)
                    api.SendMessageW(hwnd, 0x0201, 1, position)
                    api.SendMessageW(hwnd, 0x0202, 0, position)
                    app.processEvents()
                    assert window.isMaximized() == expected_maximized
                packed = button_position(20, screen=True)
                for _ in range(100):
                    assert api.SendMessageW(hwnd, 0x0084, 0, packed) == 1
                packed = button_position(20)
                api.SendMessageW(hwnd, 0x0202, 0, packed)
                assert window.isVisible() and not window._close_requested
                expected_close.append(True)
                # 真实的按下、松开序列仍须正常清理并关闭。
                api.SendMessageW(hwnd, 0x0201, 1, packed)
                api.SendMessageW(hwnd, 0x0202, 0, packed)
            timer, watchdog = QTimer(), QTimer()
            timer.setSingleShot(True)
            timer.timeout.connect(exercise)
            watchdog.setSingleShot(True)
            watchdog.timeout.connect(lambda: app.exit(7))
            timer.start(100)
            watchdog.start(5000)
            code = application.run()
            timer.stop()
            watchdog.stop()
            assert code == 0 and expected_close and window._shutdown_complete, (index, code, expected_close)
            reports.append(index)
            window.deleteLater()
            app.processEvents()
    return {"cycles": len(reports), "hover_queries": cycles * 100, "clean_shutdowns": len(reports)}


if __name__ == "__main__":
    print(json.dumps(run(int(sys.argv[1]) if len(sys.argv) > 1 else 8)))
