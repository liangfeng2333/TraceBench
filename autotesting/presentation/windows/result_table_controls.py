"""结果表的图标工具、可撤销编辑及 PN 行标题编辑。"""

import csv
import io
import math
from collections import deque
from shiboken6 import isValid

from PySide6.QtCore import QEvent, QItemSelectionModel, QObject, QRect, QSize, QTimer, Qt
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (
    QApplication, QHBoxLayout, QLineEdit, QMessageBox, QToolButton, QWidget,
)

from autotesting.domain.test_data import StoredTestCell, StoredTestRow
from autotesting.presentation.result_curve_data import RESULT_STATUS_ROLE, RESULT_UNIT_ROLE, RESULT_VALUE_ROLE


class ResultTableControls(QObject):
    def __init__(self, window):
        super().__init__(window)
        self.window, self.table = window, window.ui.tableWidget
        self._busy = False
        self._disposed = False
        self._undo = deque(maxlen=10)
        self.toolbar = QWidget()
        self.toolbar.setObjectName("resultTableTools")
        layout = QHBoxLayout(self.toolbar)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)
        self.buttons = {}
        specs = (
            ("delete", "delete-rows", "删除选中行", "删除选区涉及的完整 PN 行，包含隐藏列；历史记录保留，可撤销。", self.delete_rows),
            ("clear_selection", "clear-cells", "清空选区", "清除选中的可见结果，保留 PN、列与未选中数据；可撤销。", self.clear_selection),
            ("clear_all", "clear-table", "清空表格", "清空当前项目的全部 PN 行和结果，包含隐藏列；历史记录保留，可撤销。", self.clear_all),
            ("undo", "undo", "撤销", "撤销最近的删除、清空或 PN 改名，最多 10 步；开始测试、修改结果或切换项目后重置。", self.undo),
            ("copy", "copy", "复制选区", "复制可见选区，包含 PN 和列名，可直接粘贴到 Excel。", self.copy_selection),
            ("locate", "locate", "定位当前 PN", "定位正在测试的 PN；未运行时定位 PN 输入框中的管号。", self.locate_pn),
            ("hide_rows", "hide-rows", "隐藏行", "直接隐藏当前选区涉及的 PN 行；数据保留并参与完整导出，可用“显示所有行”恢复。", self.hide_rows),
            ("show_all_rows", "show-all-rows", "显示所有行", "直接恢复当前表格中全部隐藏的 PN 行。", self.show_all_rows),
        )
        for key, icon, title, detail, callback in specs:
            button = QToolButton()
            button.setObjectName(f"table_{key}")
            button.setProperty("tableControl", True)
            button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly)
            button.setIcon(QIcon(f":/theme/{icon}.svg"))
            button.setIconSize(QSize(20, 20))
            button.setFixedSize(32, 32)
            button.setAccessibleName(title)
            button.setToolTip(f"{title}\n{detail}")
            button.clicked.connect(callback)
            layout.addWidget(button)
            self.buttons[key] = button
        window.ui.quickLayout.insertWidget(0, self.toolbar)
        window.ui.quickPanel.show()
        self._update_timer = QTimer(self)
        self._update_timer.setSingleShot(True)
        self._update_timer.timeout.connect(self.update_enabled)
        self.table.itemSelectionChanged.connect(self.schedule_update)
        self.table.itemChanged.connect(self._external_edit)
        self._table_viewport = self.table.viewport()
        self._table_viewport.installEventFilter(self)
        for signal in (self.table.model().rowsInserted, self.table.model().rowsRemoved, self.table.model().modelReset):
            signal.connect(self.schedule_update)
        window.ui.lineEdit.textChanged.connect(self.schedule_update)
        self.pn_editor = QLineEdit(self.table.verticalHeader().viewport())
        self.pn_editor.setObjectName("pnHeaderEditor")
        self.pn_editor.setStyleSheet("QLineEdit { min-height: 0; padding: 1px 4px; border-radius: 2px; }")
        self.pn_editor.setToolTip("输入 PN 后按 Enter 保存，Esc 取消；PN 不能为空或重复。")
        self.pn_editor.hide()
        self.pn_editor.installEventFilter(self)
        self.pn_editor.editingFinished.connect(self.finish_pn_edit)
        self._edit_row = -1
        header = self.table.verticalHeader()
        self._header_viewport = header.viewport()
        header.viewport().installEventFilter(self)
        header.setToolTip("单击选择整行，Ctrl / Shift 多选；双击 PN 改名，Enter 保存，Esc 取消。")
        self.table.verticalScrollBar().valueChanged.connect(self.cancel_pn_edit)
        header.sectionResized.connect(self.cancel_pn_edit)
        window.closed.connect(self.dispose)
        self.update_enabled()

    def dispose(self):
        self._disposed = True
        self._update_timer.stop()
        self.cancel_pn_edit()
        self.pn_editor.removeEventFilter(self)
        self._header_viewport.removeEventFilter(self)
        self._table_viewport.removeEventFilter(self)

    def editable(self):
        return not self._busy and not self.window._execution_active and not self.window._close_requested

    def schedule_update(self, *_):
        if not self._disposed and isValid(self.table) and isValid(self._update_timer):
            self._update_timer.start(0)

    def _external_edit(self, *_):
        if not self._busy:
            self._undo.clear()
        self.schedule_update()

    def update_enabled(self):
        if self._disposed or not isValid(self.table):
            return
        selection = self.selected_cells()
        editable = self.editable()
        for key in ("delete", "clear_selection", "hide_rows"):
            self.buttons[key].setEnabled(editable and bool(selection))
        self.buttons["clear_all"].setEnabled(editable and self.table.rowCount() > 0)
        self.buttons["undo"].setEnabled(editable and bool(self._undo))
        self.buttons["copy"].setEnabled(bool(selection) and not self.window._close_requested)
        self.buttons["locate"].setEnabled(self._pn_row(self.current_pn()) >= 0 and not self.window._close_requested)
        self.buttons["show_all_rows"].setEnabled(editable and any(self.table.isRowHidden(r) for r in range(self.table.rowCount())))

    def reset_project(self):
        self.cancel_pn_edit()
        self._undo.clear()
        self.schedule_update()

    def execution_changed(self):
        if self.window._execution_active or self.window._close_requested:
            self.cancel_pn_edit()
            self._undo.clear()
        self.update_enabled()

    def selected_cells(self):
        return {(index.row(), index.column()) for index in self.table.selectedIndexes()
                if not self.table.isColumnHidden(index.column()) and not self.table.isRowHidden(index.row())}

    def visual_columns(self, include_hidden=False):
        return sorted((c for c in range(self.table.columnCount()) if include_hidden or not self.table.isColumnHidden(c)),
                      key=self.table.horizontalHeader().visualIndex)

    def _snapshot(self):
        table = self.table
        return {
            "rows": [(table.verticalHeaderItem(r).clone(),
                      [table.item(r, c).clone() if table.item(r, c) else None for c in range(table.columnCount())], table.isRowHidden(r))
                     for r in range(table.rowCount())],
            "selection": self.selected_cells(), "current": (table.currentRow(), table.currentColumn()),
            "pn": self.window.ui.lineEdit.text(), "active_pn": self.window._active_pn,
            "logs": dict(self.window._workflow_logs),
        }

    def _restore(self, snapshot):
        self.table.setRowCount(0)
        for row, (header, cells, hidden) in enumerate(snapshot["rows"]):
            self.table.insertRow(row)
            self.table.setVerticalHeaderItem(row, header.clone())
            self.table.setRowHidden(row, hidden)
            for column, item in enumerate(cells):
                if item is not None:
                    self.table.setItem(row, column, item.clone())
        self.table.clearSelection()
        model = self.table.selectionModel()
        for row, column in snapshot["selection"]:
            model.select(self.table.model().index(row, column), QItemSelectionModel.SelectionFlag.Select)
        row, column = snapshot["current"]
        self.table.setCurrentCell(row, column, QItemSelectionModel.SelectionFlag.NoUpdate)
        self.window.ui.lineEdit.setText(snapshot["pn"])
        self.window._active_pn = snapshot["active_pn"]
        self.window._workflow_logs = dict(snapshot["logs"])

    def _persist(self):
        repository = self.window.test_data_repository
        if repository is None:
            return
        rows = []
        for row in range(self.table.rowCount()):
            cells = []
            for column, descriptor in enumerate(self.window._table_columns):
                cell = self.table.item(row, column)
                if cell is None or not cell.text():
                    continue
                numeric = cell.data(RESULT_VALUE_ROLE)
                if numeric is None or cell.text() != format(float(numeric), ".6g"):
                    try:
                        numeric = float(cell.text())
                        if not math.isfinite(numeric):
                            numeric = None
                    except ValueError:
                        numeric = None
                unit = cell.data(RESULT_UNIT_ROLE) or ""
                message = cell.toolTip()
                if unit:
                    message = message.removesuffix(f"\n单位：{unit}")
                cells.append(StoredTestCell(descriptor.column_key, descriptor.item_id, cell.text(), numeric,
                                            unit, cell.data(RESULT_STATUS_ROLE) or "measured", message))
            rows.append(StoredTestRow(self.table.verticalHeaderItem(row).text(), tuple(cells)))
        repository.replace_current_rows(self.window._project_storage_key, rows)

    def _perform(self, label, edit, *, undo=False):
        if not self.editable():
            return False
        if self.pn_editor.isVisible() and not self.finish_pn_edit():
            return False
        before = self._snapshot()
        self._busy = True
        self.table.setUpdatesEnabled(False)
        try:
            edit()
            self._persist()
        except Exception as exc:
            self._restore(before)
            QMessageBox.warning(self.window, "结果表未修改", f"无法保存修改，已恢复原表格：{exc}")
            return False
        else:
            if undo:
                self._undo.pop()
            else:
                self._undo.append((label, before))
            # 旧依赖结果不应在删改后被“下一参数”继续复用。
            self.window.test_execution_service.clear_results()
            self.window._last_test_item_id = None
            self.window._next_test_index = 0
            self.window._execution_item_ids = ()
            if self._pn_row(self.window._active_pn) < 0:
                self.window._active_pn = ""
            self.window.statusBar().showMessage(f"{label}；历史测试记录保留。")
            return True
        finally:
            self._busy = False
            self.table.setUpdatesEnabled(True)
            self.window._fit_pn_header_width()
            self.window._invalidate_results_feedback()
            self.update_enabled()

    def delete_rows(self):
        rows = sorted({r for r, _ in self.selected_cells()}, reverse=True)
        if not rows or not self.editable():
            return
        names = [self.table.verticalHeaderItem(r).text() for r in reversed(rows)]
        preview = "、".join(names[:5]) + ("…" if len(names) > 5 else "")
        if QMessageBox.question(self.window, "删除选中行", f"删除 {len(rows)} 个 PN 的整行结果（包含隐藏列）？\n{preview}\n可撤销，历史测试记录保留。",
                                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                                QMessageBox.StandardButton.No) != QMessageBox.StandardButton.Yes:
            return
        def edit():
            for row in rows:
                self.table.removeRow(row)
            self.window._workflow_logs = {key: value for key, value in self.window._workflow_logs.items() if key[1] not in names}
        self._perform("已删除选中行", edit)

    def clear_selection(self):
        cells = self.selected_cells()
        if not any(self.table.item(r, c) is not None for r, c in cells):
            return
        def edit():
            for row, column in cells:
                self.table.takeItem(row, column)
                pn = self.table.verticalHeaderItem(row).text()
                self.window._workflow_logs.pop((self.window._project_storage_key, pn, self.window._table_columns[column].item_id), None)
        self._perform("已清空选区", edit)

    def clear_all(self):
        if not self.table.rowCount() or not self.editable():
            return
        if QMessageBox.question(self.window, "清空表格", f"清空当前表格的 {self.table.rowCount()} 个 PN 及全部结果（包含隐藏列）？\n可撤销，历史测试记录保留。",
                                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                                QMessageBox.StandardButton.No) != QMessageBox.StandardButton.Yes:
            return
        def edit():
            self.table.setRowCount(0)
            self.window._workflow_logs.clear()
        self._perform("已清空表格", edit)

    def undo(self):
        if self.pn_editor.isVisible() and not self.finish_pn_edit():
            return
        if self._undo and self.editable():
            label, snapshot = self._undo[-1]
            self._perform(f"已撤销：{label}", lambda: self._restore(snapshot), undo=True)

    def copy_selection(self):
        selected = self.selected_cells()
        if not selected:
            return
        columns = [c for c in self.visual_columns() if any(column == c for _, column in selected)]
        text = io.StringIO()
        writer = csv.writer(text, delimiter="\t", lineterminator="\n")
        writer.writerow(["PN", *(self.table.horizontalHeaderItem(c).text().replace("\n", " ") for c in columns)])
        for row in sorted({r for r, _ in selected}, key=self.table.verticalHeader().visualIndex):
            writer.writerow([self.table.verticalHeaderItem(row).text(), *(
                self.table.item(row, c).text() if (row, c) in selected and self.table.item(row, c) else "" for c in columns)])
        QApplication.clipboard().setText(text.getvalue())
        self.window.statusBar().showMessage(f"已复制 {len(selected)} 个结果单元格，包含 PN 和列名。")

    def _pn_row(self, pn):
        return next((r for r in range(self.table.rowCount()) if self.table.verticalHeaderItem(r).text() == pn), -1) if pn else -1

    def current_pn(self):
        return self.window._active_pn if self.window._execution_active else (self.window.ui.lineEdit.text().strip() or self.window._active_pn)

    def locate_pn(self):
        row = self._pn_row(self.current_pn())
        if row < 0:
            self.window.statusBar().showMessage("当前 PN 尚未出现在结果表中。")
            return
        self.table.setRowHidden(row, False)
        self.window._schedule_results_feedback()
        columns = self.visual_columns()
        if not columns:
            self.window.statusBar().showMessage("结果列已全部隐藏，请先显示需要的列。")
            return
        self.table.setCurrentCell(row, columns[0])
        self.table.scrollTo(self.table.model().index(row, columns[0]))

    def set_row_visible(self, row, visible):
        if not self.editable():
            return
        self.table.setRowHidden(row, not visible)
        self.window._schedule_results_feedback()
        self.update_enabled()

    def hide_rows(self):
        if not self.editable():
            return
        if self.pn_editor.isVisible() and not self.finish_pn_edit():
            return
        rows = {row for row, _ in self.selected_cells()}
        if not rows:
            return
        self.table.setUpdatesEnabled(False)
        try:
            for row in rows:
                self.table.setRowHidden(row, True)
            self.table.clearSelection()
        finally:
            self.table.setUpdatesEnabled(True)
        self.window._schedule_results_feedback()
        self.update_enabled()
        self.window.statusBar().showMessage(f"已隐藏 {len(rows)} 行，数据保留；点击“显示所有行”恢复。")

    def show_all_rows(self):
        if not self.editable():
            return
        self.table.setUpdatesEnabled(False)
        try:
            for row in range(self.table.rowCount()):
                self.table.setRowHidden(row, False)
        finally:
            self.table.setUpdatesEnabled(True)
        self.window._schedule_results_feedback()
        self.update_enabled()
        self.window.statusBar().showMessage(f"已显示全部 {self.table.rowCount()} 个 PN。")

    def eventFilter(self, watched, event):
        if self._disposed or not isValid(self.table) or not isValid(self.pn_editor):
            return False
        if (watched is self._table_viewport and event.type() == QEvent.Type.MouseButtonDblClick
                and event.button() == Qt.MouseButton.LeftButton
                and event.modifiers() & Qt.KeyboardModifier.ShiftModifier):
            index = self.table.indexAt(event.position().toPoint())
            if index.isValid() and not self.window._close_requested:
                self.window.show_workflow_log(index.row(), index.column())
            return True  # 日志手势不再传给视图，避免同时进入编辑。
        if watched is self.pn_editor and event.type() == QEvent.Type.ShortcutOverride and event.key() == Qt.Key.Key_Escape:
            event.accept()
            return True
        if watched is self.pn_editor and event.type() == QEvent.Type.KeyPress and event.key() == Qt.Key.Key_Escape:
            self.cancel_pn_edit()
            return True
        if watched is self._header_viewport:
            if event.type() == QEvent.Type.MouseButtonDblClick and event.button() == Qt.MouseButton.LeftButton and self.editable():
                row = self.table.verticalHeader().logicalIndexAt(event.position().toPoint())
                if row >= 0:
                    if self.pn_editor.isVisible() and not self.finish_pn_edit():
                        return True
                    self._edit_row = row
                    header = self.table.verticalHeader()
                    self.pn_editor.setGeometry(QRect(1, header.sectionViewportPosition(row), header.width() - 2, header.sectionSize(row)))
                    self.pn_editor.setText(self.table.verticalHeaderItem(row).text())
                    self.pn_editor.show()
                    self.pn_editor.setFocus()
                    self.pn_editor.selectAll()
                    return True
            elif event.type() in (QEvent.Type.Resize, QEvent.Type.Hide):
                self.cancel_pn_edit()
        return False

    def cancel_pn_edit(self, *_):
        self._edit_row = -1
        self.pn_editor.hide()

    def finish_pn_edit(self):
        row = self._edit_row
        if row < 0 or not self.pn_editor.isVisible():
            return True
        if not self.editable() or row >= self.table.rowCount():
            self.cancel_pn_edit()
            return False
        old = self.table.verticalHeaderItem(row).text()
        new = self.pn_editor.text().strip()
        if not new or (new != old and self._pn_row(new) >= 0):
            self.window.statusBar().showMessage("PN 管号不能为空。" if not new else f"PN 管号 {new} 已存在，请使用不同管号。")
            QTimer.singleShot(0, self.pn_editor.setFocus)
            return False
        self.cancel_pn_edit()
        if new == old:
            return True
        def edit():
            self.table.verticalHeaderItem(row).setText(new)
            if self.window.ui.lineEdit.text().strip() == old:
                self.window.ui.lineEdit.setText(new)
            if self.window._active_pn == old:
                self.window._active_pn = new
            self.window._workflow_logs = {(key[0], new if key[1] == old else key[1], key[2]): value
                                          for key, value in self.window._workflow_logs.items()}
        return self._perform(f"已将 PN {old} 改为 {new}", edit)
