"""主窗口快捷键定义、校验及运行时绑定。"""

from dataclasses import dataclass

from PySide6.QtCore import QObject, Qt
from PySide6.QtGui import QKeySequence, QShortcut


@dataclass(frozen=True)
class ShortcutSpec:
    key: str
    label: str
    default: str


SHORTCUT_SPECS = (
    ShortcutSpec("focus_pn", "SN 序列号输入框", "Alt+P"),
    ShortcutSpec("single_test", "单独测试", "F6"),
    ShortcutSpec("start_test", "开始测试", "F5"),
    ShortcutSpec("next_parameter", "下一参数", "F7"),
    ShortcutSpec("focus_test_item", "测试项下拉框", "Alt+T"),
    ShortcutSpec("stop_test", "停止测试", "Esc"),
    *(ShortcutSpec(f"button_{index}", f"B{index} 按钮", f"Ctrl+{index}") for index in range(1, 6)),
    ShortcutSpec("test_selected_cell", "测试选中单元格", "Ctrl+Return"),
)
DEFAULT_SHORTCUTS = {spec.key: spec.default for spec in SHORTCUT_SPECS}


def validate_bindings(bindings):
    normalized = {}
    occupied = {"Ctrl+H": "快捷键窗口（固定）"}
    for spec in SHORTCUT_SPECS:
        value = bindings.get(spec.key, "")
        if not isinstance(value, str):
            raise ValueError(f"{spec.label}的快捷键格式无效")
        sequence = QKeySequence.fromString(value, QKeySequence.SequenceFormat.PortableText)
        if value and (sequence.isEmpty() or sequence.count() != 1 or sequence[0].key() == Qt.Key.Key_unknown):
            raise ValueError(f"{spec.label}请使用一组有效的快捷键")
        canonical = sequence.toString(QKeySequence.SequenceFormat.PortableText)
        if canonical and canonical in occupied:
            raise ValueError(f"{spec.label}与{occupied[canonical]}的快捷键冲突：{canonical}")
        if canonical:
            occupied[canonical] = spec.label
        normalized[spec.key] = canonical
    return normalized


class MainWindowShortcuts(QObject):
    def __init__(self, parent, saved, activate):
        super().__init__(parent)
        self._shortcuts = {}
        for spec in SHORTCUT_SPECS:
            shortcut = QShortcut(parent)
            shortcut.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
            shortcut.setAutoRepeat(False)
            shortcut.activated.connect(lambda key=spec.key: activate(key))
            self._shortcuts[spec.key] = shortcut
        restored = {**DEFAULT_SHORTCUTS, **saved} if isinstance(saved, dict) else DEFAULT_SHORTCUTS
        # 修正旧版把显示名误存为默认绑定的配置。Qt 用 Return 表示主键盘回车。
        if restored["test_selected_cell"] == "Ctrl+Enter" and "Ctrl+Return" not in restored.values():
            restored["test_selected_cell"] = DEFAULT_SHORTCUTS["test_selected_cell"]
        try:
            self.set_bindings(restored)
        except ValueError:
            self.set_bindings(DEFAULT_SHORTCUTS)

    def set_bindings(self, bindings):
        self.bindings = validate_bindings(bindings)
        for key, shortcut in self._shortcuts.items():
            shortcut.setKey(QKeySequence(self.bindings[key]))
