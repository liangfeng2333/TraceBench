"""编辑表单时，关闭的下拉框让滚轮继续滚动所在页面。"""

from PySide6.QtCore import QEvent, QObject
from PySide6.QtGui import QWheelEvent
from PySide6.QtWidgets import QAbstractScrollArea, QApplication, QComboBox


def _scroll_parent(combo, event):
    event.ignore()
    parent = combo.parentWidget()
    while parent is not None:
        if isinstance(parent, QAbstractScrollArea):
            viewport = parent.viewport()
            forwarded = QWheelEvent(viewport.mapFromGlobal(event.globalPosition().toPoint()),
                event.globalPosition(), event.pixelDelta(), event.angleDelta(), event.buttons(),
                event.modifiers(), event.phase(), event.inverted())
            QApplication.sendEvent(viewport, forwarded)
            event.setAccepted(forwarded.isAccepted())
            return
        parent = parent.parentWidget()


class ScrollSafeComboBox(QComboBox):
    def wheelEvent(self, event):
        if self.view().isVisible():
            super().wheelEvent(event)
        else:
            _scroll_parent(self, event)


class ComboWheelGuard(QObject):
    def __init__(self, dialog):
        super().__init__(dialog)
        # Designer 创建的下拉框保留原类型，通过过滤器使用相同的滚轮策略。
        for combo in dialog.findChildren(QComboBox):
            combo.installEventFilter(self)

    def eventFilter(self, watched, event):
        if (event.type() == QEvent.Type.Wheel and isinstance(watched, QComboBox)
                and not watched.view().isVisible()):
            _scroll_parent(watched, event)
            return True
        return super().eventFilter(watched, event)
