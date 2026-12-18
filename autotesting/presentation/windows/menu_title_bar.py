"""统一绘制菜单、项目标题和窗口按钮，Windows 只负责移动与缩放。"""

import ctypes
from ctypes import wintypes

from PySide6.QtCore import QEvent, QPoint, QRectF, QSize, QTimer, Qt
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QAbstractButton, QApplication, QHBoxLayout, QLabel, QSizePolicy, QWidget
from autotesting import APP_NAME
from autotesting.presentation.window_effects import enable_native_rounding


class _WindowPosition(ctypes.Structure):
    _fields_ = [
        ("hwnd", wintypes.HWND), ("insert_after", wintypes.HWND),
        ("x", ctypes.c_int), ("y", ctypes.c_int),
        ("width", ctypes.c_int), ("height", ctypes.c_int), ("flags", wintypes.UINT),
    ]


class _MonitorInfo(ctypes.Structure):
    _fields_ = [
        ("size", wintypes.DWORD), ("monitor", wintypes.RECT),
        ("work", wintypes.RECT), ("flags", wintypes.DWORD),
    ]


class CaptionButton(QAbstractButton):
    """使用几何图形绘制图标，不受字体或全局工具按钮样式影响。"""

    def __init__(self, code, window, parent):
        super().__init__(parent)
        self.code = code
        self._window = window
        self._hovered = False
        self.setObjectName({8: "captionMinimize", 9: "captionMaximize", 20: "captionClose"}[code])
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setFixedWidth(46)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Expanding)
        self.pressed.connect(self.update)
        self.released.connect(self.update)
        self.sync_state()

    def sync_state(self):
        text = {8: "最小化", 9: "还原" if self._window.isMaximized() else "最大化", 20: "关闭"}[self.code]
        self.setToolTip(text)
        self.setAccessibleName(text)
        self.update()

    def enterEvent(self, event):
        self._hovered = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event):
        self._hovered = False
        self.update()
        super().leaveEvent(event)

    def paintEvent(self, event):
        painter = QPainter(self)
        background, foreground = "#ffffff", "#243247"
        if self.isDown():
            background = "#c50f1f" if self.code == 20 else "#d6deea"
        elif self._hovered:
            background = "#e81123" if self.code == 20 else "#e8edf4"
        if self.code == 20 and (self._hovered or self.isDown()):
            foreground = "#ffffff"
        painter.fillRect(self.rect(), QColor(background))
        painter.setPen(QPen(QColor(foreground), 1))
        x, y = (self.width() - 10) // 2, (self.height() - 10) // 2
        if self.code == 8:
            painter.drawLine(x, y + 5, x + 10, y + 5)
        elif self.code == 20:
            painter.drawLine(x, y, x + 9, y + 9)
            painter.drawLine(x + 9, y, x, y + 9)
        elif self._window.isMaximized():
            painter.drawRect(x + 3, y, 7, 7)
            painter.fillRect(x, y + 3, 8, 8, QColor(background))
            painter.drawRect(x, y + 3, 7, 7)
        else:
            painter.drawRect(x, y, 9, 9)


class MenuTitleBar(QWidget):
    def __init__(self, window, menu_bar):
        super().__init__(window)
        self.setObjectName("menuTitleBar")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self._window = window
        self.menu_bar = menu_bar
        self._win32 = None
        self._native_caption = QApplication.platformName() == "windows"
        # 不再扩展到系统标题栏下面；整个标题区由同一组 Qt 控件绘制。
        flags = int(window.windowFlags()) | int(Qt.WindowType.FramelessWindowHint)
        for name in ("ExpandedClientAreaHint", "NoTitleBarBackgroundHint"):
            flags &= ~int(getattr(Qt.WindowType, name, 0))
        window.setWindowFlags(Qt.WindowType(flags))
        safe_area = getattr(Qt.WidgetAttribute, "WA_ContentsMarginsRespectsSafeArea", None)
        if safe_area is not None:
            window.setAttribute(safe_area, False)
            self.setAttribute(safe_area, False)
        row = QHBoxLayout(self)
        row.setContentsMargins(8, 0, 0, 1)
        row.setSpacing(0)
        logo = QLabel()
        logo.setPixmap(window.windowIcon().pixmap(QSize(20, 20), window.devicePixelRatioF()))
        logo.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        row.addWidget(logo)
        row.addSpacing(5)
        self.brand_label = QLabel(APP_NAME)
        self.brand_label.setObjectName("captionBrand")
        self.brand_label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        row.addWidget(self.brand_label)
        row.addSpacing(14)
        menu_bar.setNativeMenuBar(False)
        menu_bar.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Preferred)
        row.addWidget(menu_bar, alignment=Qt.AlignmentFlag.AlignVCenter)
        row.addStretch()
        self.title_label = QLabel(window.windowTitle())
        self.title_label.setObjectName("captionTitle")
        self.title_label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.title_label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.title_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        row.addWidget(self.title_label, 1)
        row.addStretch()
        self.button_space = QWidget()
        buttons = QHBoxLayout(self.button_space)
        buttons.setContentsMargins(0, 0, 0, 0)
        buttons.setSpacing(0)
        self.buttons = {}
        for code in (8, 9, 20):
            button = CaptionButton(code, window, self.button_space)
            buttons.addWidget(button)
            self.buttons[code] = button
        self.buttons[8].clicked.connect(window.showMinimized)
        self.buttons[9].clicked.connect(self._toggle_maximized)
        self.buttons[20].clicked.connect(window.close)
        row.addWidget(self.button_space)
        window.windowTitleChanged.connect(self.title_label.setText)
        window.installEventFilter(self)
        self._sync_caption()

    def _sync_caption(self):
        self.setFixedHeight(max(36, self.menu_bar.sizeHint().height() + 1))
        for button in self.buttons.values():
            button.sync_state()

    def prepare_native_window(self):
        """显示前保留原生缩放和贴靠所需样式，不启用系统标题栏绘制。"""
        if not self._native_caption or self._window.isVisible():
            return
        hwnd = int(self._window.winId())
        api = self._native_api()
        # WS_THICKFRAME | WS_SYSMENU | WS_MAXIMIZEBOX | WS_MINIMIZEBOX。
        # 无 WS_CAPTION，避免系统图标/标题/按钮覆盖 Qt 的标题区。
        style = (api.GetWindowLongPtrW(hwnd, -16) & ~0x00c00000) | 0x000f0000
        api.SetWindowLongPtrW(hwnd, -16, style)
        api.SetWindowPos(hwnd, None, 0, 0, 0, 0, 0x0037)  # FRAMECHANGED + 保持位置/大小/层级/焦点
        enable_native_rounding(hwnd)

    def _native_api(self):
        if self._win32 is None:
            api = ctypes.WinDLL("user32", use_last_error=True)
            api.ScreenToClient.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.POINT)]
            api.ScreenToClient.restype = wintypes.BOOL
            # 32 位 Windows 仅导出 Get/SetWindowLongW。
            if not hasattr(api, "GetWindowLongPtrW"):
                api.GetWindowLongPtrW, api.SetWindowLongPtrW = api.GetWindowLongW, api.SetWindowLongW
            api.GetWindowLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int]
            api.GetWindowLongPtrW.restype = ctypes.c_ssize_t
            api.SetWindowLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_ssize_t]
            api.SetWindowLongPtrW.restype = ctypes.c_ssize_t
            api.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int,
                                         ctypes.c_int, ctypes.c_int, wintypes.UINT]
            api.SetWindowPos.restype = wintypes.BOOL
            api.IsZoomed.argtypes = [wintypes.HWND]
            api.IsZoomed.restype = wintypes.BOOL
            api.MonitorFromRect.argtypes = [ctypes.POINTER(wintypes.RECT), wintypes.DWORD]
            api.MonitorFromRect.restype = wintypes.HANDLE
            api.GetMonitorInfoW.argtypes = [wintypes.HANDLE, ctypes.POINTER(_MonitorInfo)]
            api.GetMonitorInfoW.restype = wintypes.BOOL
            self._win32 = api
        return self._win32

    def caption_button_rect(self, code):
        button = self.buttons[code]
        return QRectF(button.mapTo(self._window, QPoint()), button.size())

    def eventFilter(self, watched, event):
        if event.type() in (QEvent.Type.Show, QEvent.Type.WindowStateChange):
            QTimer.singleShot(0, self._sync_caption)
        return super().eventFilter(watched, event)

    def hit_test(self, point, resize_border=6):
        """菜单和窗口按钮接收普通鼠标事件；空白标题区与边缘交给 Windows。"""
        window = self._window
        if QApplication.activePopupWidget() is not None:
            return 1  # HTCLIENT
        if not window.isMaximized() and not window.isFullScreen():
            left = point.x() < resize_border
            right = point.x() >= window.width() - resize_border
            top = point.y() < resize_border
            bottom = point.y() >= window.height() - resize_border
            if left:
                return 13 if top else 16 if bottom else 10
            if right:
                return 14 if top else 17 if bottom else 11
            if top:
                return 12
            if bottom:
                return 15
        if self.menu_bar.rect().contains(self.menu_bar.mapFrom(window, point)):
            return 1
        if self.button_space.rect().contains(self.button_space.mapFrom(window, point)):
            return 1
        if self.rect().contains(self.mapFrom(window, point)):
            return 2  # HTCAPTION
        return 1

    def _fit_native_maximized(self, msg):
        api = self._native_api()
        if not api.IsZoomed(msg.hWnd) or self._window.isFullScreen():
            return
        position = _WindowPosition.from_address(msg.lParam)
        if position.flags & 0x0003:  # SWP_NOSIZE | SWP_NOMOVE
            return
        # 原生边框的最大化外框会越过任务栏。使用目标屏幕的工作区，
        # 让实际窗口边界与下方 WM_NCCALCSIZE 设置的客户区保持一致。
        bounds = wintypes.RECT(position.x, position.y, position.x + position.width, position.y + position.height)
        monitor = api.MonitorFromRect(ctypes.byref(bounds), 2)  # MONITOR_DEFAULTTONEAREST
        info = _MonitorInfo(ctypes.sizeof(_MonitorInfo))
        if api.GetMonitorInfoW(monitor, ctypes.byref(info)):
            position.x, position.y = info.work.left, info.work.top
            position.width = info.work.right - info.work.left
            position.height = info.work.bottom - info.work.top

    def native_event(self, event_type, message):
        if not self._native_caption or event_type != b"windows_generic_MSG":
            return None

        msg = wintypes.MSG.from_address(int(message))
        if msg.message == 0x0046:  # WM_WINDOWPOSCHANGING
            self._fit_native_maximized(msg)
            return None
        if msg.message == 0x0083 and msg.wParam:  # WM_NCCALCSIZE
            # WS_THICKFRAME 只提供系统窗口能力，实际客户区包含整个窗口。
            return True, 0
        if msg.message != 0x0084:  # WM_NCHITTEST
            return None
        # 屏幕物理坐标先转客户区物理坐标，再按 DPR 转成 Qt 坐标。
        position = wintypes.POINT(ctypes.c_short(msg.lParam & 0xffff).value,
                                 ctypes.c_short((msg.lParam >> 16) & 0xffff).value)
        if not self._native_api().ScreenToClient(msg.hWnd, ctypes.byref(position)):
            return None
        ratio = self._window.devicePixelRatioF()
        return True, self.hit_test(QPoint(round(position.x / ratio), round(position.y / ratio)))

    def _toggle_maximized(self):
        if self._window.isMaximized():
            self._window.showNormal()
        else:
            self._window.showMaximized()

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and self._window.windowHandle():
            if self._window.windowHandle().startSystemMove():
                event.accept()
                return
        super().mousePressEvent(event)

    def mouseDoubleClickEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self._toggle_maximized()
            event.accept()
            return
        super().mouseDoubleClickEvent(event)
