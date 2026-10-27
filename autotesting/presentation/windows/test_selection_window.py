"""测试项与选测项双列表窗口。"""

from typing import Callable, Iterable, List

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QAbstractItemView, QListWidget, QListWidgetItem, QWidget

from autotesting.application.test_selection_service import TestSelectionService
from autotesting.domain.models import TestItem
from autotesting.presentation.generated.select_ui import Ui_Form as SelectUi


class TestSelectionWindow(QWidget):
    """编辑选测项，并允许拖动右侧列表调整显示及执行顺序。"""

    def __init__(
        self,
        selection_service: TestSelectionService,
        on_selection_changed: Callable[[], None],
    ) -> None:
        super().__init__()
        self.selection_service = selection_service
        self.on_selection_changed = on_selection_changed
        self.ui = SelectUi()
        self.ui.setupUi(self)
        self.setWindowTitle("测试项选择")
        self.ui.label_2.setText("测试项（拖动调整顺序）")
        self.ui.listWidget_2.setDragEnabled(True)
        self.ui.listWidget_2.setAcceptDrops(True)
        self.ui.listWidget_2.setDropIndicatorShown(True)
        self.ui.listWidget_2.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
        self.ui.listWidget_2.setDefaultDropAction(Qt.DropAction.MoveAction)
        self.ui.listWidget_2.setToolTip(
            "拖动测试项可修改界面显示和测试执行顺序；依赖项必须排在计算步骤之前"
        )

        self.ui.pushButton_3.clicked.connect(self.move_selected_to_selected)
        self.ui.pushButton_4.clicked.connect(self.move_all_to_selected)
        self.ui.pushButton.clicked.connect(self.move_selected_to_available)
        self.ui.pushButton_2.clicked.connect(self.move_all_to_available)
        self.ui.defaultButton.clicked.connect(self.restore_default)
        self.ui.confirmButton.clicked.connect(self.close)
        self.ui.listWidget.itemDoubleClicked.connect(lambda _item: self.move_selected_to_selected())
        self.ui.listWidget_2.itemDoubleClicked.connect(lambda _item: self.move_selected_to_available())
        self.ui.listWidget_2.model().rowsMoved.connect(self._selected_rows_moved)
        self.refresh()

    def refresh(self) -> None:
        self._populate(self.ui.listWidget, self.selection_service.available_items())
        self._populate(self.ui.listWidget_2, self.selection_service.selected_items())
        has_project = self.selection_service.has_project
        self.ui.pushButton_3.setEnabled(has_project and self.ui.listWidget.count() > 0)
        self.ui.pushButton_4.setEnabled(has_project and self.ui.listWidget.count() > 0)
        self.ui.pushButton.setEnabled(has_project and self.ui.listWidget_2.count() > 0)
        self.ui.pushButton_2.setEnabled(has_project and self.ui.listWidget_2.count() > 0)
        self.ui.defaultButton.setEnabled(has_project)

    def restore_default(self) -> None:
        """恢复配置文件中默认选测项及其原始顺序。"""
        if not self.selection_service.has_project:
            return
        self.selection_service.select_defaults()
        self._finish_change()

    def move_selected_to_selected(self) -> None:
        self.selection_service.add(self._selected_ids(self.ui.listWidget))
        self._finish_change()

    def move_all_to_selected(self) -> None:
        self.selection_service.add(
            item.item_id for item in self.selection_service.available_items()
        )
        self._finish_change()

    def move_selected_to_available(self) -> None:
        self.selection_service.remove(self._selected_ids(self.ui.listWidget_2))
        self._finish_change()

    def move_all_to_available(self) -> None:
        self.selection_service.clear()
        self._finish_change()

    def _finish_change(self) -> None:
        self.refresh()
        self.on_selection_changed()

    def _selected_rows_moved(self, *_args) -> None:
        ordered_ids = [
            str(self.ui.listWidget_2.item(row).data(Qt.ItemDataRole.UserRole))
            for row in range(self.ui.listWidget_2.count())
        ]
        self.selection_service.reorder_selected(ordered_ids)
        self.on_selection_changed()

    def _populate(self, widget: QListWidget, items: Iterable[TestItem]) -> None:
        widget.clear()
        for test_item in items:
            list_item = QListWidgetItem(self.selection_service.display_label(test_item))
            list_item.setData(Qt.ItemDataRole.UserRole, test_item.item_id)
            list_item.setToolTip(f"ID: {test_item.item_id}\n测试步骤: {test_item.step or '未配置'}")
            if test_item.is_button_test:
                list_item.setText(f"{test_item.name} [{test_item.item_id} · 按钮测试]")
                list_item.setForeground(QColor("#2563eb"))
                font = list_item.font()
                font.setBold(True)
                list_item.setFont(font)
                list_item.setFlags(list_item.flags() & ~(Qt.ItemFlag.ItemIsSelectable
                    | Qt.ItemFlag.ItemIsDragEnabled | Qt.ItemFlag.ItemIsDropEnabled))
                list_item.setToolTip("仅通过主窗口对应按钮执行，不参加常规选测，不写入表格或保存结果。")
            widget.addItem(list_item)

    @staticmethod
    def _selected_ids(widget: QListWidget) -> List[str]:
        return [str(item.data(Qt.ItemDataRole.UserRole)) for item in widget.selectedItems()]
