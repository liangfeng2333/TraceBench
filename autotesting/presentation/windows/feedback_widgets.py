"""界面反馈、空白状态与日志检索；不改变原始数据。"""

from weakref import WeakSet

from PySide6.QtCore import QEvent, QTimer, Qt
from PySide6.QtGui import QColor, QPen, QSyntaxHighlighter, QTextCharFormat
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QHBoxLayout, QLabel, QLineEdit, QPlainTextEdit,
    QStyledItemDelegate, QVBoxLayout, QWidget,
    QAbstractSpinBox, QTableWidget,
)
from autotesting.presentation.theme import monospace, set_role


class DraftIndicator(QLabel):
    """仅标记草稿输入，不触发保存、校验或新的确认弹窗。"""
    def __init__(self, editor):
        super().__init__("草稿 · 校验保存后生效", editor)
        self.editor = editor
        self._watched = WeakSet()
        self._scan_timer = QTimer(self)
        self._scan_timer.setSingleShot(True)
        self._scan_timer.timeout.connect(self.scan)
        set_role(self, "muted")
        self.scan()

    def scan(self):
        for widget in [self.editor, *self.editor.findChildren(QWidget)]:
            if widget.window() is not self.editor or widget in self._watched:
                continue
            self._watched.add(widget)
            widget.installEventFilter(self)
            if isinstance(widget, QLineEdit):
                widget.textEdited.connect(self.mark)
            elif isinstance(widget, QPlainTextEdit):
                widget.textChanged.connect(self.mark)
            elif isinstance(widget, QComboBox):
                widget.activated.connect(self.mark)
            elif isinstance(widget, QCheckBox):
                widget.clicked.connect(self.mark)
            elif isinstance(widget, QAbstractSpinBox) and hasattr(widget, "valueChanged"):
                widget.valueChanged.connect(self.mark)
            elif isinstance(widget, QTableWidget):
                widget.itemChanged.connect(self.mark)
                widget.model().rowsInserted.connect(self.mark)
                widget.model().rowsRemoved.connect(self.mark)

    def eventFilter(self, watched, event):
        if event.type() == QEvent.Type.ChildAdded:
            self._scan_timer.start(0)
        return False

    def mark(self, *_):
        if getattr(self.editor, "_loading", False) or getattr(self.editor, "_rebuilding", False):
            return
        self.setText("● 草稿已修改 · 尚未保存")
        set_role(self, "warning")


class EmptyState(QWidget):
    def __init__(self, parent, title, description):
        super().__init__(parent)
        self.setObjectName("emptyState")
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 12, 20, 12)
        layout.addStretch()
        self.title = QLabel(title)
        self.description = QLabel(description)
        for label in (self.title, self.description):
            label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            label.setWordWrap(True)
            layout.addWidget(label)
        set_role(self.title, "section")
        set_role(self.description, "muted")
        layout.addStretch()
        parent.installEventFilter(self)
        self.setGeometry(parent.rect())
        self.hide()

    def eventFilter(self, watched, event):
        if event.type() == QEvent.Type.Resize:
            self.setGeometry(watched.rect())
        return False

    def show_message(self, visible, title=None, description=None):
        if title is not None:
            self.title.setText(title)
        if description is not None:
            self.description.setText(description)
        self.setGeometry(self.parentWidget().rect())
        self.setVisible(visible)
        if visible:
            self.raise_()


class ResultCellDelegate(QStyledItemDelegate):
    def __init__(self, view):
        super().__init__(view)
        self.view = view
        self.row, self.columns = -1, ()

    def set_active(self, row=-1, columns=()):
        self.row, self.columns = row, tuple(columns)
        self.view.viewport().update()

    def paint(self, painter, option, index):
        super().paint(painter, option, index)
        if index.row() == self.row and index.column() in self.columns:
            painter.save()
            painter.setPen(QPen(QColor("#2563eb"), 2))
            painter.drawRect(option.rect.adjusted(1, 1, -1, -1))
            painter.restore()


class LogHighlighter(QSyntaxHighlighter):
    def highlightBlock(self, text):
        color = None
        if any(word in text for word in ("报错", "错误", "失败", "ERROR")):
            color = "#b42332"
        elif any(word in text for word in ("警告", "WARNING", "已取消")):
            color = "#a56b12"
        elif "发送 TX" in text:
            color = "#2563eb"
        elif "接收 RX" in text:
            color = "#087b68"
        if color:
            style = QTextCharFormat()
            style.setForeground(QColor(color))
            self.setFormat(0, len(text), style)


class LogToolbar(QWidget):
    def __init__(self, choices, parent=None):
        super().__init__(parent)
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(8)
        self.search = QLineEdit()
        self.search.setPlaceholderText("搜索记录…")
        self.search.setClearButtonEnabled(True)
        self.search.setMinimumWidth(0)
        row.addWidget(self.search, 1)
        self.filter = QComboBox()
        for label, value in choices:
            self.filter.addItem(label, value)
        row.addWidget(self.filter)
        self.follow = QCheckBox("自动滚动")
        self.follow.setChecked(True)
        row.addWidget(self.follow)


class LogPanel(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.entries = []
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(8)
        self.toolbar = LogToolbar((("全部级别", ""), ("错误", "error"),
                                  ("警告", "warning"), ("完成", "completed")))
        root.addWidget(self.toolbar)
        self.edit = QPlainTextEdit()
        self.edit.setReadOnly(True)
        self.edit.setPlaceholderText("暂无执行记录。流程运行后可在这里查看详细日志。")
        monospace(self.edit)
        self.highlighter = LogHighlighter(self.edit.document())
        root.addWidget(self.edit, 1)
        self.count = QLabel()
        set_role(self.count, "muted")
        root.addWidget(self.count)
        self.toolbar.search.textChanged.connect(self.refresh)
        self.toolbar.filter.currentIndexChanged.connect(self.refresh)
        self.toolbar.follow.toggled.connect(self.refresh)
        self.refresh()

    def set_entries(self, entries):
        self.entries = list(entries)
        self.refresh()

    def refresh(self, *_):
        query = self.toolbar.search.text().strip().casefold()
        level = self.toolbar.filter.currentData()
        lines = [text for text, status in self.entries
                 if (not level or status == level) and (not query or query in text.casefold())]
        bar = self.edit.verticalScrollBar()
        position = bar.value()
        self.edit.setPlainText("\n".join(lines))
        bar.setValue(bar.maximum() if self.toolbar.follow.isChecked() else min(position, bar.maximum()))
        self.count.setText(f"显示 {len(lines)} / {len(self.entries)} 条记录")
        self.edit.setPlaceholderText("没有匹配的记录，请调整关键词或级别。" if self.entries else "暂无执行记录。")
