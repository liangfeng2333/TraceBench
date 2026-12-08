"""实时流程定位窗口，只接收界面线程中的执行快照。"""

import json

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QAbstractItemView, QDialog, QHBoxLayout, QHeaderView, QLabel, QPlainTextEdit,
    QPushButton, QSplitter, QTableWidget, QTableWidgetItem, QTreeWidget,
    QTreeWidgetItem, QVBoxLayout, QWidget,
)

from autotesting.application.workflow_schema import ACTIONS, action_summary
from autotesting.presentation.theme import monospace, set_role, space_rows
from autotesting.presentation.windows.feedback_widgets import LogPanel


class WorkflowMonitorDialog(QDialog):
    cancel_requested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("自定义流程 · 实时执行")
        self.resize(1080, 700)
        self.setMinimumSize(820, 520)
        root = QVBoxLayout(self)
        root.setContentsMargins(16, 16, 16, 16)
        root.setSpacing(10)
        self.progress_label = QLabel()
        self.progress_label.setWordWrap(True)
        set_role(self.progress_label, "hint")
        root.addWidget(self.progress_label)
        self.loop_label = QLabel()
        self.loop_label.setWordWrap(True)
        set_role(self.loop_label, "muted")
        root.addWidget(self.loop_label)
        splitter = QSplitter(Qt.Orientation.Horizontal)
        root.addWidget(splitter, 1)
        self.tree = QTreeWidget()
        self.tree.setAlternatingRowColors(True)
        self.tree.setUniformRowHeights(True)
        space_rows(self.tree)
        self.tree.setIndentation(22)
        self.tree.setHeaderLabels(["流程步骤", "参数摘要"])
        self.tree.header().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        splitter.addWidget(self.tree)
        right = QWidget()
        side = QVBoxLayout(right)
        side.setContentsMargins(0, 0, 0, 0)
        side.addWidget(QLabel("实时变量（长列表显示前 20 项）"))
        self.variable_table = QTableWidget(0, 3)
        self.variable_table.setHorizontalHeaderLabels(["名称", "当前值", "来源"])
        self.variable_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.variable_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        self.variable_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.variable_table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        side.addWidget(self.variable_table, 1)
        side.addWidget(QLabel("最近执行记录（结束后 Shift+鼠标左键双击主表格查看完整日志）"))
        self.log_panel = LogPanel()
        self.trace_edit = self.log_panel.edit
        side.addWidget(self.log_panel, 1)
        splitter.addWidget(right)
        splitter.setSizes([560, 500])
        footer = QHBoxLayout()
        footer.addWidget(QLabel("关闭此窗口不停止测试，可从“文件 → 实时流程...”重新打开。"))
        footer.addStretch()
        self.stop_button = QPushButton("停止测试")
        set_role(self.stop_button, "danger")
        self.stop_button.clicked.connect(self._request_stop)
        footer.addWidget(self.stop_button)
        close = QPushButton("关闭窗口")
        close.clicked.connect(self.close)
        footer.addWidget(close)
        root.addLayout(footer)
        self._items = {}
        self._running = False
        self.last_event = {}

    def set_workflow(self, item, pn):
        workflow = item.parameters["Workflow"]
        self.input_names = {spec["name"] for spec in workflow.get("inputs", [])}
        self._items = {}
        self.tree.clear()

        def add(nodes, parent, prefix=""):
            for index, node in enumerate(nodes, 1):
                path = f"{prefix}.{index}" if prefix else str(index)
                spec = ACTIONS[node["action"]]
                child = QTreeWidgetItem(parent, [f"{index}. {spec.label}", action_summary(node)])
                self._items[path] = child
                for key, label in spec.branches:
                    branch = QTreeWidgetItem(child, [label, ""])
                    add(node.get(key, []), branch, path + "." + key)

        add(workflow["steps"], self.tree)
        self.tree.expandAll()
        self.tree.resizeColumnToContents(0)
        prefix = f"SN {pn} · " if pn else ""
        self.progress_label.setText(f"{prefix}{item.name} · 准备执行")
        self.progress_label.setStyleSheet("")
        self.loop_label.setText("")
        self.trace_edit.clear()
        self.log_panel.set_entries([])
        self.variable_table.setRowCount(0)
        self.stop_button.setEnabled(True)
        self.last_event = {}
        self._running = True

    def _request_stop(self):
        self.stop_button.setEnabled(False)
        self.progress_label.setText(self.progress_label.text() + " · 正在停止…")
        self.cancel_requested.emit()

    def update_progress(self, event):
        if self._running:
            self._display(event)

    def _display(self, event):
        self.last_event = event
        path = event.get("path", "")
        self.progress_label.setText(f"步骤 {path} · {event.get('label', '')} · "
                                    f"已执行 {event.get('executed_steps', 0)} 步 · {event.get('elapsed_seconds', 0):.2f} 秒")
        loops = event.get("loops", {})
        self.loop_label.setText("；".join(f"{name} = {frame['value']}（第 {frame['index']} / {frame['count']} 次）"
                                            for name, frame in loops.items()))
        if path in self._items:
            self.tree.setCurrentItem(self._items[path])
            self.tree.scrollToItem(self._items[path])
        variables = event.get("variables", {})
        lengths = event.get("list_lengths", {})
        self.variable_table.setRowCount(len(variables))
        for row, (name, value) in enumerate(variables.items()):
            text = json.dumps(value, ensure_ascii=False)
            if lengths.get(name, 0) > 20:
                text += f"…（共 {lengths[name]} 项）"
            for column, content in enumerate((name, text, "输入参数" if name in self.input_names else "变量")):
                self.variable_table.setItem(row, column, QTableWidgetItem(content))
        lines = [f"{entry.get('step', '')} {entry.get('label', '')}：{entry.get('detail', '')}"
                 for entry in event.get("trace", [])]
        bar = self.trace_edit.verticalScrollBar()
        follow = bar.value() >= bar.maximum() - 2
        position = bar.value()
        self.log_panel.set_entries(zip(lines, (entry.get("status", "") for entry in event.get("trace", []))))
        if not self.log_panel.toolbar.follow.isChecked():
            bar.setValue(min(position, bar.maximum()))

    def finish(self, payload):
        metadata = payload.get("metadata", {})
        variables = metadata.get("workflow_variables", {})
        trace = metadata.get("workflow_trace", [])
        last = trace[-1] if trace else {}
        self._display({"path": metadata.get("workflow_current_step", last.get("step", "")),
            "label": last.get("label", ""), "executed_steps": metadata.get("workflow_executed_steps", len(trace)),
            "elapsed_seconds": last.get("elapsed_seconds", 0), "loops": metadata.get("workflow_loop_frames", {}),
            "variables": {name: value[:20] if isinstance(value, list) else value for name, value in list(variables.items())[:200]},
            "list_lengths": {name: len(value) for name, value in variables.items() if isinstance(value, list)}, "trace": trace[-50:]})
        status = payload.get("status", "")
        self.progress_label.setText(payload.get("message", "流程执行结束"))
        self.progress_label.setStyleSheet("color: #bd2525" if status in {"failed", "error"} else "color: #8c6500" if status == "cancelled" else "color: #237a48")
        current = self.tree.currentItem()
        if current is not None and status in {"cancelled", "error"}:
            current.setForeground(0, QColor("#bd2525" if status == "error" else "#8c6500"))
        self._running = False
        self.stop_button.setEnabled(False)
