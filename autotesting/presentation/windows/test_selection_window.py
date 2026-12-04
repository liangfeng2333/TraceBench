"""测试项与选测项双列表窗口。"""

from typing import Callable, Iterable, List

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QAbstractItemView, QLabel, QListWidget, QListWidgetItem, QWidget

from autotesting.application.test_selection_service import TestSelectionService
from autotesting.domain.models import TestItem
from autotesting.presentation.generated.select_ui import Ui_Form as SelectUi


RESULT_COLUMN_ROLE = int(Qt.ItemDataRole.UserRole) + 1


class TestSelectionWindow(QWidget):
    """选择执行项和可见结果列，拖动执行项可调整顺序。"""

    def __init__(
        self,
        selection_service: TestSelectionService,
        on_selection_changed: Callable[[], None],
        result_columns: Callable[[str], Iterable[tuple[str, str]]] | None = None,
    ) -> None:
        super().__init__()
        self.selection_service = selection_service
        self.on_selection_changed = on_selection_changed
        self.result_columns = result_columns
        self.ui = SelectUi()
        self.ui.setupUi(self)
        self.setWindowTitle("测试项选择")
        self.ui.label_2.setText("已选测试项 / 可见结果列")
        hint = QLabel("↳ 表示结果列，移到左侧即可隐藏。拖动测试项可调整执行顺序。")
        hint.setProperty("uiRole", "muted")
        hint.setWordWrap(True)
        self.ui.rootLayout.insertWidget(0, hint)
        self.ui.listWidget_2.setDragEnabled(True)
        self.ui.listWidget_2.setAcceptDrops(True)
        self.ui.listWidget_2.setDropIndicatorShown(True)
        self.ui.listWidget_2.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
        self.ui.listWidget_2.setDefaultDropAction(Qt.DropAction.MoveAction)
        self.ui.listWidget_2.setToolTip(
            "拖动测试项可修改界面显示和测试执行顺序；依赖项必须排在计算步骤之前"
        )
        self.ui.pushButton.setToolTip("移除选中的测试项或隐藏选中的结果列")
        self.ui.pushButton_3.setToolTip("启用选中的测试项或显示选中的结果列")
        self.ui.pushButton_4.setToolTip("启用全部测试项并显示全部结果列")
        self.ui.defaultButton.setToolTip("恢复默认选测项、执行顺序及结果列显示")

        self.ui.pushButton_3.clicked.connect(self.move_selected_to_selected)
        self.ui.pushButton_4.clicked.connect(self.move_all_to_selected)
        self.ui.pushButton.clicked.connect(self.move_selected_to_available)
        self.ui.pushButton_2.clicked.connect(self.move_all_to_available)
        self.ui.defaultButton.clicked.connect(self.restore_default)
        self.ui.confirmButton.clicked.connect(self.close)
        self.ui.listWidget.itemDoubleClicked.connect(
            lambda item: self.move_selected_to_selected() if self._selectable(item) else None)
        self.ui.listWidget_2.itemDoubleClicked.connect(
            lambda item: self.move_selected_to_available() if self._selectable(item) else None)
        self.ui.listWidget_2.model().rowsMoved.connect(self._selected_rows_moved)
        self.refresh()

    def refresh(self) -> None:
        available, selected = self.ui.listWidget, self.ui.listWidget_2
        available_position = available.verticalScrollBar().value()
        selected_position = selected.verticalScrollBar().value()
        available.clear()
        selected.clear()
        hidden = self.selection_service.hidden_result_columns
        for item in self.selection_service.selected_items():
            label = self.selection_service.display_label(item)
            self._add_test_item(selected, item, label)
            for key, name in self._outputs(item):
                if (item.item_id, key) in hidden:
                    self._add_result_column(available, item, key, name, parent_label=label)
                else:
                    self._add_result_column(selected, item, key, name)
        for item in self.selection_service.available_items():
            self._add_test_item(available, item, self.selection_service.display_label(item))
            for key, name in self._outputs(item):
                self._add_result_column(available, item, key, name, enabled=False)

        can_add = any(self._selectable(available.item(row)) for row in range(available.count()))
        self.ui.pushButton_3.setEnabled(can_add)
        self.ui.pushButton_4.setEnabled(can_add or bool(hidden))
        self.ui.pushButton.setEnabled(selected.count() > 0)
        self.ui.pushButton_2.setEnabled(selected.count() > 0)
        self.ui.defaultButton.setEnabled(self.selection_service.has_project)
        available.verticalScrollBar().setValue(available_position)
        selected.verticalScrollBar().setValue(selected_position)

    def restore_default(self) -> None:
        """恢复配置文件中默认选测项及其原始顺序。"""
        if not self.selection_service.has_project:
            return
        self.selection_service.select_defaults()
        self._finish_change()

    def move_selected_to_selected(self) -> None:
        items, columns = self._selected_entries(self.ui.listWidget)
        if items:
            self.selection_service.add(items)
        self.selection_service.set_result_columns_visible(columns, True)
        self._finish_change()

    def move_all_to_selected(self) -> None:
        self.selection_service.add(
            item.item_id for item in self.selection_service.available_items()
        )
        self.selection_service.set_hidden_result_columns(())
        self._finish_change()

    def move_selected_to_available(self) -> None:
        items, columns = self._selected_entries(self.ui.listWidget_2)
        if items:
            self.selection_service.remove(items)
        self.selection_service.set_result_columns_visible(columns, False)
        self._finish_change()

    def move_all_to_available(self) -> None:
        self.selection_service.clear()
        self._finish_change()

    def _finish_change(self) -> None:
        self.refresh()
        self.on_selection_changed()

    def _selected_rows_moved(self, *_args) -> None:
        widget = self.ui.listWidget_2
        entries = (widget.item(row) for row in range(widget.count()))
        ordered_ids = [entry.data(Qt.ItemDataRole.UserRole) for entry in entries
                       if entry.data(RESULT_COLUMN_ROLE) is None]
        self.selection_service.reorder_selected(ordered_ids)
        self._finish_change()

    def _outputs(self, item: TestItem) -> Iterable[tuple[str, str]]:
        return self.result_columns(item.item_id) if self.result_columns is not None else ()

    @staticmethod
    def _add_test_item(widget: QListWidget, item: TestItem, label: str) -> None:
        entry = QListWidgetItem(label)
        entry.setData(Qt.ItemDataRole.UserRole, item.item_id)
        entry.setToolTip(f"ID: {item.item_id}\n测试步骤: {item.step or '未配置'}")
        if item.is_button_test:
            entry.setText(f"{item.name} [{item.item_id} · 按钮测试]")
            entry.setForeground(QColor("#2563eb"))
            font = entry.font()
            font.setBold(True)
            entry.setFont(font)
            entry.setFlags(entry.flags() & ~(Qt.ItemFlag.ItemIsSelectable
                | Qt.ItemFlag.ItemIsDragEnabled | Qt.ItemFlag.ItemIsDropEnabled))
            entry.setToolTip("仅通过主窗口对应按钮执行，不参加常规选测，不写入表格或保存结果。")
        widget.addItem(entry)

    @staticmethod
    def _add_result_column(widget, item, key, name, *, parent_label=None, enabled=True):
        label = name.removeprefix(f"{item.name} · ")
        if key == item.item_id:
            label = "主结果"
        if parent_label is not None:
            label = f"{parent_label} · {label}"
        entry = QListWidgetItem(f"    ↳ {label}")
        entry.setData(Qt.ItemDataRole.UserRole, item.item_id)
        entry.setData(RESULT_COLUMN_ROLE, key)
        entry.setForeground(QColor("#475569"))
        flags = entry.flags() & ~(Qt.ItemFlag.ItemIsDragEnabled | Qt.ItemFlag.ItemIsDropEnabled)
        if not enabled:
            flags &= ~(Qt.ItemFlag.ItemIsSelectable | Qt.ItemFlag.ItemIsEnabled)
        entry.setFlags(flags)
        help_text = "移入或移出右侧仅切换表格列显示。" if enabled else "启用所属测试项后可调整此结果列的显示。"
        entry.setToolTip(f"{item.name} · 结果列\n{name}\n{help_text}")
        widget.addItem(entry)

    @staticmethod
    def _selectable(item: QListWidgetItem) -> bool:
        return bool(item.flags() & Qt.ItemFlag.ItemIsSelectable)

    @staticmethod
    def _selected_entries(widget: QListWidget) -> tuple[List[str], List[tuple[str, str]]]:
        items, columns = [], []
        for entry in widget.selectedItems():
            item_id = entry.data(Qt.ItemDataRole.UserRole)
            key = entry.data(RESULT_COLUMN_ROLE)
            if key is None:
                items.append(item_id)
            else:
                columns.append((item_id, key))
        return items, columns
