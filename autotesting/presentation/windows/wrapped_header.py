"""固定列宽并按内容高度换行绘制的主表格表头。"""

from PySide6.QtCore import QRect, Qt
from PySide6.QtGui import QFontMetrics, QPainter, QPalette
from PySide6.QtWidgets import QHeaderView, QStyle, QStyleOptionHeader


class WrappedHeader(QHeaderView):
    COLUMN_WIDTH = 90
    MINIMUM_HEIGHT = 27
    HORIZONTAL_PADDING = 4
    VERTICAL_PADDING = 2
    TEXT_FLAGS = (
        Qt.AlignmentFlag.AlignCenter
        | Qt.TextFlag.TextWordWrap
        | Qt.TextFlag.TextWrapAnywhere
    )

    def __init__(self, parent=None) -> None:
        super().__init__(Qt.Orientation.Horizontal, parent)
        self.setSectionResizeMode(QHeaderView.ResizeMode.Fixed)
        self.setDefaultSectionSize(self.COLUMN_WIDTH)
        self.setMinimumSectionSize(self.COLUMN_WIDTH)
        self.setSectionsMovable(True)
        self.setSectionsClickable(True)
        self.setStretchLastSection(False)

    def refresh_height(self) -> None:
        model = self.model()
        if model is None:
            return
        metrics = QFontMetrics(self.font())
        available = QRect(0, 0, self.COLUMN_WIDTH - self.HORIZONTAL_PADDING * 2, 1000)
        text_height = max(
            (
                metrics.boundingRect(
                    available,
                    self.TEXT_FLAGS,
                    str(model.headerData(column, Qt.Orientation.Horizontal) or ""),
                ).height()
                for column in range(model.columnCount())
            ),
            default=metrics.height(),
        )
        self.setFixedHeight(max(self.MINIMUM_HEIGHT, text_height + self.VERTICAL_PADDING * 2))

    def paintSection(self, painter: QPainter, rect: QRect, logical_index: int) -> None:
        if not rect.isValid():
            return
        option = QStyleOptionHeader()
        self.initStyleOptionForIndex(option, logical_index)
        option.rect = rect
        option.text = ""
        painter.save()
        self.style().drawControl(QStyle.ControlElement.CE_Header, option, painter, self)
        painter.setPen(option.palette.color(QPalette.ColorRole.ButtonText))
        text = str(self.model().headerData(logical_index, Qt.Orientation.Horizontal) or "")
        painter.drawText(
            rect.adjusted(
                self.HORIZONTAL_PADDING, self.VERTICAL_PADDING,
                -self.HORIZONTAL_PADDING, -self.VERTICAL_PADDING,
            ),
            self.TEXT_FLAGS, text,
        )
        painter.restore()
