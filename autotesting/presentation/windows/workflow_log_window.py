"""从测试历史的结构化结果展示流程执行日志。"""

import json

from PySide6.QtWidgets import QDialog, QDialogButtonBox, QLabel, QPlainTextEdit, QTabWidget, QVBoxLayout
from autotesting.presentation.theme import monospace, set_role
from autotesting.presentation.windows.feedback_widgets import LogPanel


class WorkflowLogDialog(QDialog):
    def __init__(self, result, parent=None, *, focus_results=False):
        super().__init__(parent)
        self.setWindowTitle("流程执行日志 · " + result.get("name", ""))
        self.resize(900, 620)
        root = QVBoxLayout(self)
        root.setContentsMargins(16, 16, 16, 16)
        root.setSpacing(10)
        metadata = result.get("metadata", {})
        message = QLabel(result.get("message", ""))
        message.setWordWrap(True)
        set_role(message, "hint")
        root.addWidget(message)
        tabs = QTabWidget()
        root.addWidget(tabs)
        self.log_panel = LogPanel()
        self.trace_edit = self.log_panel.edit
        rows = []
        statuses = {"completed": "完成", "error": "报错", "warning": "警告", "break": "退出循环", "cancelled": "已取消"}
        for entry in metadata.get("workflow_trace", []):
            loops = ", ".join(f"{key}={value}" for key, value in entry.get("loops", {}).items())
            rows.append(f"[{entry.get('elapsed_seconds', 0):.3f}s] {entry.get('step', '')} "
                        f"{entry.get('label', '')} [{statuses.get(entry.get('status'), entry.get('status', ''))}] "
                        f"{('(' + loops + ') ') if loops else ''}{entry.get('detail', '')}")
        self.log_panel.set_entries(zip(rows, (entry.get("status", "") for entry in metadata.get("workflow_trace", []))))
        tabs.addTab(self.log_panel, "执行日志")
        variables = QPlainTextEdit()
        variables.setReadOnly(True)
        monospace(variables)
        variables.setPlainText(json.dumps({"输入参数": metadata.get("workflow_inputs", {}), "变量": metadata.get("workflow_variables", {}),
            "方法版本": metadata.get("workflow_method"), "模块结果": metadata.get("workflow_modules", {}),
            "采集点": result.get("measurements", []), "不合格原因": metadata.get("workflow_failures", [])},
            ensure_ascii=False, indent=2))
        tabs.addTab(variables, "变量与采集值")
        instruments = QPlainTextEdit()
        instruments.setReadOnly(True)
        monospace(instruments)
        labels = {"signal_source": "信号源", "spectrum_analyzer": "频谱仪", "power_supply": "电源"}
        instruments.setPlainText("\n".join(f"{labels.get(entry['instrument'], entry['instrument'])} · {entry['operation']} · "
            f"{'复用' if entry.get('reused') else '执行'} · {entry.get('reason', '')}"
            for entry in metadata.get("instrument_actions", [])) or "此记录没有仪器状态操作。")
        tabs.addTab(instruments, "仪器状态")
        if metadata.get("spectrum_traces") or metadata.get("artifacts"):
            from autotesting.presentation.windows.spectrum_results_widget import SpectrumResultsWidget
            tabs.addTab(SpectrumResultsWidget(metadata.get("spectrum_traces", []), metadata.get("artifacts", [])), "曲线与文件")
            if focus_results:
                tabs.setCurrentIndex(tabs.count() - 1)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.button(QDialogButtonBox.StandardButton.Close).setText("关闭")
        buttons.rejected.connect(self.reject)
        root.addWidget(buttons)
