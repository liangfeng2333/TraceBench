"""独立工具窗口共享的边缘吸附、跟随与显隐行为。"""

from PySide6.QtCore import QEvent, QRect, QTimer, Qt, Signal
from PySide6.QtGui import QGuiApplication, QRegion
from PySide6.QtWidgets import QWidget


class AttachedToolWindow(QWidget):
    closed = Signal()
    GAP = 6
    SNAP_DISTANCE = 24

    def __init__(self, parent: QWidget):
        super().__init__(parent, Qt.WindowType.Tool)
        # 关闭统一使用窗口内容中的按钮，避免 Windows 工具标题栏的红色小叉。
        self.setWindowFlags(
            Qt.WindowType.Tool | Qt.WindowType.CustomizeWindowHint | Qt.WindowType.WindowTitleHint
        )
        self._requested_visible = False
        self._positioning = False
        self._attached_side = None
        self._has_opened = False
        self._native_interaction = False
        self._native_dragging = False
        self._native_release_pending = False
        self._expected_position = None
        self._sync_timer = QTimer(self)
        self._sync_timer.setSingleShot(True)
        self._sync_timer.timeout.connect(self._sync_with_parent)
        self._snap_timer = QTimer(self)
        self._snap_timer.setSingleShot(True)
        self._snap_timer.setInterval(100)
        self._snap_timer.timeout.connect(self._finish_drag)
        parent.installEventFilter(self)

    def set_panel_visible(self, visible):
        self._requested_visible = visible
        if visible:
            self._sync_with_parent()
            if not self._has_opened:
                self._has_opened = True
                self._place_initially()
                self._sync_with_parent()
            self.raise_()
            self.activateWindow()
        else:
            self._snap_timer.stop()
            self.hide()

    def _attached_frame(self, side):
        main = self.parentWidget().frameGeometry()
        frame = self.frameGeometry()
        frame_extra = frame.height() - self.height()
        height = max(main.height(), self.minimumHeight() + frame_extra)
        left = (main.left() - frame.width() - self.GAP if side == "left"
                else main.right() + 1 + self.GAP)
        return QRect(left, main.top(), frame.width(), height)

    @staticmethod
    def _fits_on_screens(frame):
        remaining = QRegion(frame)
        for screen in QGuiApplication.screens():
            remaining -= QRegion(screen.availableGeometry())
        return remaining.isEmpty()

    def _apply_frame(self, frame):
        self._positioning = True
        try:
            frame_extra = self.frameGeometry().height() - self.height()
            self.resize(self.width(), max(self.minimumHeight(), frame.height() - frame_extra))
            self._expected_position = frame.topLeft()
            self.move(self._expected_position)
        finally:
            self._positioning = False

    def _keep_visible(self, frame):
        available = self.parentWidget().screen().availableGeometry()
        frame.moveLeft(max(available.left(), min(frame.left(), available.right() - frame.width() + 1)))
        frame.moveTop(max(available.top(), min(frame.top(), available.bottom() - frame.height() + 1)))
        self._apply_frame(frame)

    def _place_initially(self):
        self._snap_timer.stop()
        # 优先使用尚未被其他工具窗占用的一侧；不挪动主窗口。
        occupied = {
            window._attached_side for window in self.parentWidget().findChildren(AttachedToolWindow)
            if window is not self and window.isVisible()
        }
        for side in sorted(("left", "right"), key=lambda side: side in occupied):
            if self._fits_on_screens(self._attached_frame(side)):
                self._attached_side = side
                return
        self._keep_visible(self._attached_frame("right"))

    def _find_snap_side(self):
        main = self.parentWidget().frameGeometry()
        frame = self.frameGeometry()
        overlap = min(main.bottom(), frame.bottom()) - max(main.top(), frame.top()) + 1
        if overlap < min(48, main.height(), frame.height()):
            return None
        distances = {
            "left": abs(frame.right() + 1 + self.GAP - main.left()),
            "right": abs(frame.left() - main.right() - 1 - self.GAP),
        }
        for side in sorted(distances, key=distances.get):
            if distances[side] <= self.SNAP_DISTANCE and self._fits_on_screens(self._attached_frame(side)):
                return side
        return None

    def _finish_drag(self):
        if not self._requested_visible or not self.isVisible() or self._native_interaction:
            return
        # 非 Windows 窗口管理器通过移动事件与鼠标状态判断拖动结束。
        if not self._native_release_pending and QGuiApplication.mouseButtons() & Qt.MouseButton.LeftButton:
            self._snap_timer.start()
            return
        self._native_release_pending = False
        self._attached_side = self._find_snap_side()
        self._sync_with_parent()

    def _sync_with_parent(self):
        parent = self.parentWidget()
        if not self._requested_visible or not parent.isVisible() or parent.isMinimized():
            self.hide()
            return
        if not self.isVisible():
            self._positioning = True
            try:
                self.show()
            finally:
                self._positioning = False
        if self._attached_side is None or self._positioning or self._native_interaction:
            return
        target = self._attached_frame(self._attached_side)
        if not self._fits_on_screens(target):
            other_side = "right" if self._attached_side == "left" else "left"
            alternative = self._attached_frame(other_side)
            if self._fits_on_screens(alternative):
                self._attached_side, target = other_side, alternative
            else:
                self._attached_side = None
                self._keep_visible(target)
                return
        self._apply_frame(target)

    def _handle_native_move(self, message_id):
        if message_id == 0x0231:  # WM_ENTERSIZEMOVE
            self._native_interaction = True
            self._native_dragging = False
            self._native_release_pending = False
            self._snap_timer.stop()
        elif message_id == 0x0216 and self._native_interaction:  # WM_MOVING
            self._native_dragging = True
            self._attached_side = None
        elif message_id == 0x0232:  # WM_EXITSIZEMOVE
            was_dragging = self._native_dragging
            self._native_interaction = False
            self._native_dragging = False
            if was_dragging:
                self._native_release_pending = True
                self._snap_timer.start(0)
            else:
                self._sync_timer.start(0)

    def nativeEvent(self, event_type, message):
        if event_type == b"windows_generic_MSG":
            from ctypes.wintypes import MSG

            self._handle_native_move(MSG.from_address(int(message)).message)
        # 仅观察移动消息，继续交给 Qt 和系统处理原生窗口交互。
        return False, 0

    def eventFilter(self, watched, event):
        if watched is self.parentWidget() and event.type() in (
            QEvent.Type.Move, QEvent.Type.Resize, QEvent.Type.Show,
            QEvent.Type.Hide, QEvent.Type.WindowStateChange,
        ):
            if event.type() in (QEvent.Type.Move, QEvent.Type.Resize):
                # Windows 标题栏拖动使用系统模态循环，零延迟 Qt 计时器也可能被推迟。
                self._sync_with_parent()
            self._sync_timer.start(0)
        return super().eventFilter(watched, event)

    def moveEvent(self, event):
        super().moveEvent(event)
        if not self._requested_visible or self._positioning or event.pos() == self._expected_position:
            return
        if self._native_interaction:
            return
        if QGuiApplication.platformName() == "windows":
            # Windows 下只由 WM_MOVING 解除吸附。系统异步调整边框、DPI 或跟随
            # 位置也会发出 moveEvent，不能把这些通知当成用户拖离。
            if self._attached_side is not None:
                self._sync_timer.start(0)
            return
        self._attached_side = None
        self._snap_timer.start()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if (not self._positioning and self._requested_visible
                and self._attached_side is not None and not self._native_interaction):
            self._sync_timer.start(0)

    def closeEvent(self, event):
        self._requested_visible = False
        self._snap_timer.stop()
        self.closed.emit()
        super().closeEvent(event)
