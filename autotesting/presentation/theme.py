"""应用的浅色主题与展示辅助函数，不依赖测试或仪器业务。"""

from PySide6 import QtSvg  # noqa: F401 -- 预加载 SVG 运行库，供 Windows 安装包中的图标插件使用。
from PySide6.QtCore import QEvent, QObject, Qt
from PySide6.QtGui import QColor, QFont, QFontDatabase, QPalette, QPen
from PySide6.QtWidgets import QApplication, QStyledItemDelegate, QWidget
from autotesting.presentation.generated import theme_rc  # noqa: F401 -- 注册内置矢量资源。
from autotesting.presentation.window_effects import enable_native_rounding


CURVE_COLORS = ("#2563eb", "#d97706", "#059669", "#8b5cf6", "#db2777", "#65831d", "#0891b2", "#92400e")

# 样式内置于 Python 模块，源码运行、wheel 和冻结程序使用同一份主题。
STYLESHEET = """
QWidget { color: #243247; }
QMainWindow, QDialog, QWidget[windowSurface="true"] { background: #f3f5f9; }
QLabel { background: transparent; }
QLabel[uiRole="title"] { color: #15243b; font-size: 19px; font-weight: 600; }
QLabel[uiRole="section"] { color: #334155; font-weight: 600; padding: 2px 0; }
QLabel[uiRole="muted"] { color: #64748b; }
QLabel[uiRole="warning"] { color: #a56b12; }
QLabel[uiRole="error"] { color: #b42332; background: #fff0f1; border-radius: 5px; padding: 7px 10px; }
QWidget#emptyState { background: #ffffff; }
QLabel[uiRole="hint"] {
    color: #5b6b81; background: #eaf0f8; border: 1px solid #dce5f0;
    border-radius: 6px; padding: 8px 10px;
}
QWidget[uiRole="panel"] {
    background: #ffffff; border: 1px solid #dfe5ee; border-radius: 8px;
}
QWidget[uiRole="toolbar"] {
    background: #ffffff; border: 1px solid #dfe5ee; border-radius: 6px;
}
QLabel[uiRole="badge"] {
    background: #edf3ff; color: #2563eb; border-radius: 5px;
    padding: 5px 10px; font-weight: 600;
}
QPushButton, QToolButton {
    background: #ffffff; border: 1px solid #cdd6e3; border-radius: 5px;
    padding: 5px 11px; min-height: 20px;
}
QPushButton:hover, QToolButton:hover { background: #edf3ff; border-color: #93b4ed; }
QPushButton:pressed, QToolButton:pressed { background: #dce8fc; border-color: #2563eb; }
QPushButton:focus, QToolButton:focus { border-color: #2563eb; }
QPushButton:default, QPushButton[uiRole="primary"] {
    background: #2563eb; color: #ffffff; border-color: #2563eb; font-weight: 600;
}
QPushButton:default:hover, QPushButton[uiRole="primary"]:hover {
    background: #1d4ed8; border-color: #1d4ed8;
}
QPushButton:default:pressed, QPushButton[uiRole="primary"]:pressed { background: #1e40af; }
QPushButton[uiRole="danger"] { color: #b42332; border-color: #e6bac0; background: #fff9fa; }
QPushButton[uiRole="danger"]:hover { background: #fce8eb; border-color: #ce7580; }
QPushButton[uiRole="accent"] { color: #1d4ed8; background: #edf3ff; border-color: #bfd1f3; }
QPushButton:disabled, QToolButton:disabled,
QPushButton[uiRole="primary"]:disabled, QPushButton[uiRole="danger"]:disabled,
QPushButton[uiRole="accent"]:disabled, QPushButton:default:disabled {
    color: #96a1b1; background: #edf0f5; border-color: #dfe5ee;
}
QToolButton:checked { background: #e7efff; color: #1d4ed8; border-color: #a9c2ed; }
QToolButton[tableControl="true"] { padding: 0; min-width: 0; min-height: 0; }
QLineEdit, QComboBox, QAbstractSpinBox, QKeySequenceEdit {
    background: #ffffff; border: 1px solid #cdd6e3; border-radius: 4px;
    padding: 4px 7px; min-height: 20px;
    selection-background-color: #cfe0ff; selection-color: #153970;
}
QLineEdit:focus, QComboBox:focus, QAbstractSpinBox:focus, QKeySequenceEdit:focus {
    border-color: #2563eb;
}
QLineEdit:read-only { background: #f4f6fa; color: #64748b; }
/* 输入框内部的清除按钮不能继承普通工具按钮的 padding 与最小高度。 */
QLineEdit QToolButton {
    background: transparent; border: none; border-radius: 0;
    padding: 0; min-width: 0; min-height: 0;
}
QLineEdit QToolButton:hover { background: #e7efff; border: none; }
QKeySequenceEdit { background: transparent; border: none; padding: 0; min-height: 0; }
QKeySequenceEdit QLineEdit {
    background: #ffffff; border: 1px solid #cdd6e3; border-radius: 4px;
    padding: 2px 6px; min-height: 0;
}
QKeySequenceEdit QLineEdit:focus { border-color: #2563eb; }
QLineEdit:disabled, QComboBox:disabled, QAbstractSpinBox:disabled {
    background: #edf0f5; color: #96a1b1; border-color: #dfe5ee;
}
QComboBox { padding-right: 22px; }
QComboBox::drop-down { border: none; width: 22px; }
QComboBox::down-arrow { image: url(:/theme/down.svg); width: 12px; height: 12px; }
/* 圆角和边框只由外层弹出窗口提供，列表不再叠加第二层边框。 */
QComboBoxPrivateContainer {
    background: #ffffff; border: 1px solid #d7dfeb; border-radius: 4px;
}
QComboBox QAbstractItemView {
    background: #ffffff; border: none; border-radius: 0;
    padding: 3px; selection-background-color: #e4edff;
}
QAbstractSpinBox { padding-right: 20px; }
QAbstractSpinBox::up-button, QAbstractSpinBox::down-button {
    width: 17px; background: #f0f3f8; border-left: 1px solid #dfe5ee;
}
QAbstractSpinBox::up-arrow { image: url(:/theme/up.svg); width: 10px; height: 10px; }
QAbstractSpinBox::down-arrow { image: url(:/theme/down.svg); width: 10px; height: 10px; }
QPlainTextEdit, QTextEdit {
    background: #ffffff; border: 1px solid #d7dfeb; border-radius: 5px;
    padding: 6px; selection-background-color: #cfe0ff; selection-color: #153970;
}
QPlainTextEdit:focus, QTextEdit:focus { border-color: #2563eb; }
QAbstractItemView {
    background: #ffffff; alternate-background-color: #f6f8fc;
    border: 1px solid #dfe5ee; border-radius: 5px;
    selection-background-color: #e1ecff; selection-color: #173e78;
    outline: 0; gridline-color: #e7ecf3;
}
QListView::item, QTreeView::item { min-height: 27px; padding: 3px 5px; }
QListView::item:hover, QTreeView::item:hover { background: #f0f5ff; }
QListView::item:selected, QTreeView::item:selected { background: #e1ecff; color: #173e78; }
QTableView::item { padding: 1px 4px; }
QTableView::item:selected { background: #dce9ff; color: #173e78; }
QTableView::item:focus { border: 1px solid #6999ed; }
QHeaderView { background: #edf1f7; border: none; }
QHeaderView::section {
    background: #edf1f7; color: #475569; border: none;
    border-right: 1px solid #dfe5ee; border-bottom: 1px solid #dfe5ee;
    padding: 5px 6px; font-weight: 600;
}
QHeaderView::section:vertical { padding: 1px 5px; }
QTableCornerButton::section { background: #edf1f7; border: 1px solid #dfe5ee; }
QTableView QLineEdit, QTableView QComboBox, QTableView QAbstractSpinBox {
    min-height: 0px; padding: 1px 4px; border-radius: 0;
}
QCheckBox, QRadioButton { spacing: 6px; background: transparent; }
QCheckBox::indicator {
    width: 14px; height: 14px; border: 1px solid #b7c5d9; border-radius: 3px; background: #ffffff;
}
QCheckBox::indicator:hover { border-color: #2563eb; }
QCheckBox::indicator:checked { background: #2563eb; border-color: #2563eb; image: url(:/theme/check.svg); }
QCheckBox::indicator:indeterminate { background: #2563eb; border-color: #2563eb; image: url(:/theme/minus.svg); }
QCheckBox::indicator:disabled { background: #edf0f5; border-color: #d7dfeb; }
QCheckBox:disabled, QRadioButton:disabled, QLabel:disabled { color: #96a1b1; }
QGroupBox {
    background: #ffffff; border: 1px solid #dfe5ee; border-radius: 7px;
    margin-top: 13px; padding: 14px 10px 10px 10px; font-weight: 600;
}
QGroupBox::title { subcontrol-origin: margin; left: 12px; top: 3px; padding: 0 5px; color: #334155; }
QTabWidget::pane { background: #ffffff; border: 1px solid #dfe5ee; border-radius: 5px; }
QTabBar::tab {
    background: #e9edf4; color: #64748b; padding: 8px 15px; margin-right: 3px;
    border: 1px solid #dfe5ee; border-bottom: 2px solid transparent;
    border-top-left-radius: 5px; border-top-right-radius: 5px;
}
QTabBar::tab:selected { background: #ffffff; color: #2563eb; border-bottom-color: #2563eb; }
QTabBar::tab:hover { color: #1d4ed8; background: #edf3ff; }
QScrollArea { background: transparent; border: none; }
QWidget#quickPanel { background: #ffffff; border: none; }
QSplitter::handle { background: #e0e6ef; }
QSplitter::handle:horizontal { width: 5px; margin: 5px 1px; }
QSplitter::handle:vertical { height: 5px; margin: 1px 5px; }
QSplitter::handle:hover { background: #93b4ed; }
QScrollBar:vertical { background: #f3f5f9; width: 11px; margin: 0; }
QScrollBar:horizontal { background: #f3f5f9; height: 11px; margin: 0; }
QScrollBar::handle { background: #c2ccda; border-radius: 4px; min-height: 24px; min-width: 24px; }
QScrollBar::handle:hover { background: #99a9c0; }
QScrollBar::add-line, QScrollBar::sub-line { width: 0; height: 0; }
QScrollBar::add-page, QScrollBar::sub-page { background: transparent; }
QSlider::groove:horizontal { background: #dfe6f1; height: 4px; border-radius: 2px; }
QSlider::sub-page:horizontal { background: #6894e5; border-radius: 2px; }
QSlider::handle:horizontal {
    background: #2563eb; border: 2px solid #ffffff; width: 12px; height: 12px;
    margin: -5px 0; border-radius: 8px;
}
QMenuBar { background: #ffffff; border-bottom: 1px solid #dfe5ee; padding: 3px 8px; }
QMenuBar::item { background: transparent; padding: 5px 10px; border-radius: 4px; }
QMenuBar::item:selected { background: #eaf0fc; }
QWidget#menuTitleBar { background: #ffffff; border-bottom: 1px solid #dfe5ee; }
QWidget#menuTitleBar QMenuBar { background: transparent; border: none; padding: 0; }
QWidget#menuTitleBar QMenuBar::item { padding: 5px 10px; }
QLabel#captionTitle { color: #64748b; }
QLabel#captionBrand { color: #15243b; font-weight: 600; }
QMenu { background: #ffffff; border: 1px solid #d7dfeb; border-radius: 4px; padding: 5px; }
QMenu::item { padding: 7px 28px 7px 16px; border-radius: 3px; }
QMenu::item:selected { background: #e7efff; color: #1d4ed8; }
QMenu::item:disabled { color: #96a1b1; }
QMenu::separator { height: 1px; background: #e7ecf3; margin: 5px; }
QStatusBar { background: #edf1f7; color: #64748b; border-top: 1px solid #dfe5ee; }
QStatusBar::item { border: none; }
QWidget#statusPanel[statusTone="ready"] { background: #eaf7f0; border-color: #eaf7f0; }
QWidget#statusPanel[statusTone="running"] { background: #edf3ff; border-color: #edf3ff; }
QWidget#statusPanel[statusTone="idle"] { background: #fff7df; border-color: #fff7df; }
QWidget#statusPanel[statusTone="error"] { background: #fcecef; border-color: #fcecef; }
QProgressBar {
    background: #e7edf6; border: none; border-radius: 4px; min-height: 8px;
    text-align: center;
}
QProgressBar::chunk { background: #2563eb; border-radius: 4px; }
QToolTip { color: #ffffff; background: #26364d; border: none; padding: 6px 9px; }
"""


class _PopupWindowCorners(QObject):
    """弹出窗口整体裁圆，避免圆角列表背后露出方形容器。"""

    def eventFilter(self, watched, event):
        if (event.type() == QEvent.Type.Show and isinstance(watched, QWidget)
                and watched.isWindow() and watched.windowType() == Qt.WindowType.Popup):
            enable_native_rounding(int(watched.winId()), small=True)
        return False


def apply_theme(app: QApplication) -> None:
    """启动时统一控件绘制和明暗色，不受操作系统深色模式影响。"""
    app.setStyle("Fusion")
    font = QFont(app.font())
    font.setFamilies(["Microsoft YaHei UI", "Microsoft YaHei", "Segoe UI"])
    font.setPointSizeF(9.5)
    app.setFont(font)
    palette = QPalette()
    for role, color in (
        (QPalette.ColorRole.Window, "#f3f5f9"),
        (QPalette.ColorRole.WindowText, "#243247"),
        (QPalette.ColorRole.Base, "#ffffff"),
        (QPalette.ColorRole.AlternateBase, "#f6f8fc"),
        (QPalette.ColorRole.Text, "#243247"),
        (QPalette.ColorRole.Button, "#ffffff"),
        (QPalette.ColorRole.ButtonText, "#334155"),
        (QPalette.ColorRole.Highlight, "#dce9ff"),
        (QPalette.ColorRole.HighlightedText, "#173e78"),
        (QPalette.ColorRole.PlaceholderText, "#8c99ac"),
        (QPalette.ColorRole.Link, "#2563eb"),
    ):
        palette.setColor(role, QColor(color))
    for role in (QPalette.ColorRole.Text, QPalette.ColorRole.ButtonText, QPalette.ColorRole.WindowText):
        palette.setColor(QPalette.ColorGroup.Disabled, role, QColor("#96a1b1"))
    app.setPalette(palette)
    app.setStyleSheet(STYLESHEET)
    if app.platformName() == "windows" and not hasattr(app, "_popup_window_corners"):
        app._popup_window_corners = _PopupWindowCorners(app)
        app.installEventFilter(app._popup_window_corners)


def set_role(widget, role: str) -> None:
    """给静态和动态控件复用同一组语义样式。"""
    widget.setProperty("uiRole", role)
    widget.style().unpolish(widget)
    widget.style().polish(widget)
    widget.update()


def monospace(widget) -> None:
    font = QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont)
    font.setPointSizeF(9.5)
    widget.setFont(font)


class _SpacedItemDelegate(QStyledItemDelegate):
    """树和分类列表在尚未展开时也保持相同的可读行高。"""

    def sizeHint(self, option, index):
        hint = super().sizeHint(option, index)
        hint.setHeight(max(hint.height(), option.fontMetrics.height() + 10))
        return hint


def space_rows(view) -> None:
    view.setItemDelegate(_SpacedItemDelegate(view))


def style_chart(chart, axes) -> None:
    """Qt Charts 独立于 QSS，需要显式设置字体、坐标轴和网格。"""
    chart.setBackgroundBrush(QColor("#ffffff"))
    chart.setBackgroundRoundness(7)
    chart.setPlotAreaBackgroundVisible(False)
    chart.setDropShadowEnabled(False)
    chart.legend().setLabelColor(QColor("#475569"))
    label_font = QFont(QApplication.font())
    label_font.setPointSizeF(9)
    chart.legend().setFont(label_font)
    title_font = QFont(label_font)
    title_font.setWeight(QFont.Weight.DemiBold)
    for axis in axes:
        axis.setLabelsFont(label_font)
        axis.setTitleFont(title_font)
        axis.setLabelsColor(QColor("#64748b"))
        axis.setTitleBrush(QColor("#475569"))
        axis.setLinePen(QPen(QColor("#ccd6e4"), 1))
        axis.setGridLinePen(QPen(QColor("#e8edf5"), 1, Qt.PenStyle.DashLine))
        axis.setMinorGridLineVisible(False)
