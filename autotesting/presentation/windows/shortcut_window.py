"""可查看、编辑和保存主窗口快捷键的工具窗口。"""

from PySide6.QtGui import QKeySequence
from PySide6.QtWidgets import QHeaderView, QKeySequenceEdit, QLineEdit, QTableWidgetItem

from autotesting.presentation.generated.shortcut_window_ui import Ui_ShortcutWindow
from autotesting.presentation.shortcut_bindings import DEFAULT_SHORTCUTS, SHORTCUT_SPECS
from autotesting.presentation.windows.attached_tool_window import AttachedToolWindow


class EnterKeySequenceEdit(QKeySequenceEdit):
    """将主回车的显示名改为 Enter，保留 Qt 内部的 Key_Return 绑定。"""

    def __init__(self):
        super().__init__()
        self.keySequenceChanged.connect(self._format_display)
        self.editingFinished.connect(self._format_display)

    def _format_display(self, *_):
        line = self.findChild(QLineEdit)
        line.setText(line.text().replace("Return", "Enter"))

    def keyPressEvent(self, event):
        super().keyPressEvent(event)
        self._format_display()

    def keyReleaseEvent(self, event):
        super().keyReleaseEvent(event)
        self._format_display()


class ShortcutWindow(AttachedToolWindow):
    def __init__(self, shortcuts, apply_bindings, parent):
        super().__init__(parent)
        self.shortcuts = shortcuts
        self._apply_bindings = apply_bindings
        self.ui = Ui_ShortcutWindow()
        self.ui.setupUi(self)
        table = self.ui.bindings_table
        table.setRowCount(len(SHORTCUT_SPECS))
        table.verticalHeader().hide()
        table.verticalHeader().setDefaultSectionSize(36)
        table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Interactive)
        table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.editors = {}
        for row, spec in enumerate(SHORTCUT_SPECS):
            table.setItem(row, 0, QTableWidgetItem(spec.label))
            editor = EnterKeySequenceEdit()
            editor.setObjectName(f"shortcut_{spec.key}")
            editor.setMaximumSequenceLength(1)
            editor.setClearButtonEnabled(True)
            self.editors[spec.key] = editor
            table.setCellWidget(row, 1, editor)
        self.ui.apply_button.clicked.connect(self.apply)
        self.ui.reset_button.clicked.connect(lambda: self._load(DEFAULT_SHORTCUTS))
        self.ui.close_button.clicked.connect(self.close)
        self._load(shortcuts.bindings)

    def _load(self, bindings):
        for key, editor in self.editors.items():
            editor.setKeySequence(QKeySequence(bindings[key]))
        self.ui.feedback_label.setText("修改后点击“应用并保存”生效，Ctrl+H 为固定快捷键。")

    def set_panel_visible(self, visible):
        if visible and not self._requested_visible:
            self._load(self.shortcuts.bindings)
        super().set_panel_visible(visible)

    def apply(self):
        bindings = {
            key: editor.keySequence().toString(QKeySequence.SequenceFormat.PortableText)
            for key, editor in self.editors.items()
        }
        try:
            self._apply_bindings(bindings)
        except (ValueError, OSError) as exc:
            self.ui.feedback_label.setText(str(exc))
            return
        self.ui.feedback_label.setText("快捷键已应用并保存" if self.parentWidget().settings_repository else "快捷键已应用（本次会话）")
