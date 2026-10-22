"""表达式的局部变量补全、变量选择和即时类型提示。"""

import re

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QCompleter, QHBoxLayout, QLabel, QLineEdit, QMenu, QToolButton, QVBoxLayout, QWidget

from autotesting.application.workflow_expressions import Expression, FUNCTIONS, TYPE_LABELS, require_type, variable_name
from autotesting.domain.models import ConfigurationError


class ExpressionEdit(QLineEdit):
    def __init__(self, text, symbols, parent=None, *, functions=True):
        super().__init__(text, parent)
        self.symbols = symbols
        self.completer = QCompleter([*sorted(symbols), *(name + "()" for name in FUNCTIONS if functions)], self)
        self.completer.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        self.completer.setWidget(self)
        self.completer.activated[str].connect(self.insert_completion)

    def insert_completion(self, completion):
        cursor = self.cursorPosition()
        prefix = re.search(r"[A-Za-z_][A-Za-z0-9_]*$", self.text()[:cursor])
        if prefix:
            self.setSelection(prefix.start(), cursor - prefix.start())
        self.insert(completion)
        if completion.endswith("()"):
            self.setCursorPosition(self.cursorPosition() - 1)

    def keyPressEvent(self, event):
        if self.completer.popup().isVisible() and event.key() in (
            Qt.Key.Key_Enter, Qt.Key.Key_Return, Qt.Key.Key_Escape, Qt.Key.Key_Tab, Qt.Key.Key_Backtab,
        ):
            event.ignore()
            return
        super().keyPressEvent(event)
        prefix = re.search(r"[A-Za-z_][A-Za-z0-9_]*$", self.text()[:self.cursorPosition()])
        if prefix:
            self.completer.setCompletionPrefix(prefix[0])
            self.completer.complete(self.cursorRect())
        else:
            self.completer.popup().hide()


def expression_widget(value, symbols, expected=None, parent=None, *, name_only=False, nonempty=False):
    pane = QWidget(parent)
    layout = QVBoxLayout(pane)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(2)
    row = QHBoxLayout()
    edit = ExpressionEdit(value, symbols, pane, functions=not name_only)
    row.addWidget(edit, 1)
    picker = QToolButton(pane)
    picker.setText("变量 / 函数")
    picker.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
    menu = QMenu(picker)
    for name, info in sorted(symbols.items()):
        action = menu.addAction(f"{name}（{TYPE_LABELS[info.kind]}）")
        action.triggered.connect(lambda _checked=False, value=name: (edit.insert(value), edit.setFocus()))
    if not symbols:
        menu.addAction("当前步骤前暂无可用变量").setEnabled(False)
    if not name_only:
        functions = menu.addMenu("函数")
        for name in FUNCTIONS:
            action = functions.addAction(name + "()")
            action.triggered.connect(lambda _checked=False, value=name + "()": (edit.insert(value), edit.setCursorPosition(edit.cursorPosition() - 1), edit.setFocus()))
    picker.setMenu(menu)
    row.addWidget(picker)
    layout.addLayout(row)
    feedback = QLabel(pane)
    feedback.setWordWrap(True)
    layout.addWidget(feedback)

    def validate():
        try:
            if name_only:
                variable_name(edit.text())
            info = Expression(edit.text(), symbols).infer(symbols)
            require_type(info, expected)
            if nonempty and info.empty is True:
                raise ConfigurationError("此步骤需要非空数值列表")
            feedback.setText("类型：" + TYPE_LABELS[info.kind])
            feedback.setStyleSheet("color: #237a48")
        except ConfigurationError as exc:
            feedback.setText(str(exc))
            feedback.setStyleSheet("color: #bd2525")

    edit.textChanged.connect(validate)
    validate()
    return pane, edit
