"""列表编辑快捷键及撤销历史，保留输入框自己的文字快捷键。"""

from collections import deque

from PySide6.QtCore import Qt
from PySide6.QtGui import QAction, QKeySequence


class ListEditActions:
    def __init__(self, view, copy, paste, cut, delete, undo):
        self.actions = {}
        view.setContextMenuPolicy(Qt.ContextMenuPolicy.ActionsContextMenu)
        for key, title, shortcut, callback in (
            ('undo', '撤销', QKeySequence.StandardKey.Undo, undo),
            ('cut', '剪切', QKeySequence.StandardKey.Cut, cut),
            ('copy', '复制', QKeySequence.StandardKey.Copy, copy),
            ('paste', '粘贴', QKeySequence.StandardKey.Paste, paste),
            ('delete', '删除', QKeySequence.StandardKey.Delete, delete),
            ('all', '全选', QKeySequence.StandardKey.SelectAll, view.selectAll),
        ):
            action = QAction(title, view)
            action.setShortcut(QKeySequence(shortcut))
            action.setShortcutContext(Qt.ShortcutContext.WidgetShortcut)
            action.triggered.connect(callback)
            view.addAction(action)
            self.actions[key] = action

    def refresh(self, selected, clipboard, undo_label=''):
        for key in ('copy', 'cut', 'delete'):
            self.actions[key].setEnabled(bool(selected))
        self.actions['paste'].setEnabled(bool(clipboard))
        self.actions['undo'].setEnabled(bool(undo_label))
        self.actions['undo'].setText('撤销 ' + undo_label if undo_label else '撤销')


class ListUndoHistory:
    """保留当前窗口最近 100 次列表操作；复制和选择不占用撤销记录。"""
    def __init__(self, restore):
        self._entries = deque(maxlen=100)
        self._restore = restore

    @property
    def label(self):
        return self._entries[-1][0] if self._entries else ''

    def record(self, label, state):
        self._entries.append((label, state))

    def undo(self):
        if not self._entries:
            return None
        label, state = self._entries[-1]
        self._restore(state)
        self._entries.pop()
        return label
