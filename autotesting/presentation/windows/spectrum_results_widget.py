"""历史结果中的频谱曲线和本机采集文件。"""

from pathlib import Path

from PySide6.QtCharts import QChart, QChartView, QLineSeries, QScatterSeries, QValueAxis
from PySide6.QtCore import QPointF, Qt, QUrl
from PySide6.QtGui import QColor, QCursor, QDesktopServices, QPainter, QPen
from PySide6.QtWidgets import QCheckBox, QComboBox, QFileDialog, QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QMessageBox, QPushButton, QToolTip, QVBoxLayout, QWidget

from autotesting.application.result_curves import smooth_curve
from autotesting.presentation.windows.curve_processing_controls import CurveProcessingControls
from autotesting.presentation.theme import CURVE_COLORS, style_chart
from autotesting.presentation.windows.feedback_widgets import EmptyState


class SpectrumResultsWidget(QWidget):
    def __init__(self, traces, artifacts, parent=None):
        super().__init__(parent)
        self.traces = traces
        layout = QVBoxLayout(self)
        if traces:
            row = QHBoxLayout()
            self.selector = QComboBox()
            for trace in traces:
                self.selector.addItem(f"步骤 {trace.get('step', '')} · {trace.get('label', '频谱曲线')}")
            row.addWidget(self.selector, 1)
            self.overlay_toggle = QCheckBox("多曲线叠加")
            row.addWidget(self.overlay_toggle)
            self.reset = QPushButton("恢复视图")
            row.addWidget(self.reset)
            self.save_button = QPushButton("保存图片…")
            self.save_button.clicked.connect(self.save_image)
            row.addWidget(self.save_button)
            layout.addLayout(row)
            self.processing = CurveProcessingControls()
            layout.addWidget(self.processing)
            self.trace_list = QListWidget()
            self.trace_list.setMaximumHeight(100)
            self.trace_list.hide()
            for index, trace in enumerate(traces):
                entry = QListWidgetItem(self._trace_label(index))
                entry.setToolTip(self._trace_label(index))
                entry.setForeground(QColor(CURVE_COLORS[index % len(CURVE_COLORS)]))
                entry.setFlags(entry.flags() | Qt.ItemFlag.ItemIsUserCheckable)
                entry.setCheckState(Qt.CheckState.Checked)
                self.trace_list.addItem(entry)
            self.trace_list.setMaximumHeight(min(100, 24 * min(len(traces), 3) + 8))
            layout.addWidget(self.trace_list)
            self.chart = QChart()
            self.chart.legend().hide()
            self.x_axis, self.y_axis = QValueAxis(), QValueAxis()
            self.x_axis.setTitleText("频率（MHz）")
            self.y_axis.setTitleText("电平（dBm）")
            self.x_axis.setLabelFormat("%.6g")
            self.y_axis.setLabelFormat("%.1f")
            self.chart.addAxis(self.x_axis, Qt.AlignmentFlag.AlignBottom)
            self.chart.addAxis(self.y_axis, Qt.AlignmentFlag.AlignLeft)
            style_chart(self.chart, (self.x_axis, self.y_axis))
            self.view = QChartView(self.chart)
            self.view.setMinimumHeight(240)
            self.view.setRenderHint(QPainter.RenderHint.Antialiasing)
            self.view.setRubberBand(QChartView.RubberBand.RectangleRubberBand)
            layout.addWidget(self.view, 1)
            self.empty_state = EmptyState(self.view.viewport(), "暂无可显示的迹线", "在多曲线列表中勾选迹线，或关闭叠加后选择单条曲线。")
            self.selector.currentIndexChanged.connect(self._show_trace)
            self.overlay_toggle.toggled.connect(self._overlay_changed)
            self.trace_list.itemChanged.connect(lambda _entry: self._show_trace(self.selector.currentIndex()))
            self.reset.clicked.connect(lambda: self._show_trace(self.selector.currentIndex()))
            self.processing.changed.connect(lambda: self._show_trace(self.selector.currentIndex()))
            layout.addWidget(QLabel("拖动框选可放大；叠加保留各曲线频率。平滑仅用于显示，不修改采集数据或 CSV。"))
            self.processing_status = QLabel()
            self.processing_status.setWordWrap(True)
            layout.addWidget(self.processing_status)
            self._show_trace(0)
        if artifacts:
            layout.addWidget(QLabel("保存到电脑的文件（双击打开）："))
            self.files = QListWidget()
            for artifact in artifacts:
                self.files.addItem(artifact["path"])
            self.files.setMaximumHeight(min(100, 24 * min(len(artifacts), 3) + 8))
            self.files.itemDoubleClicked.connect(self._open_file)
            layout.addWidget(self.files)
        if not traces and not artifacts:
            label = QLabel("暂无曲线或采集文件。完成曲线采集步骤后可在这里查看。")
            label.setWordWrap(True)
            layout.addWidget(label)

    def _trace_label(self, index):
        trace = self.traces[index]
        return f"{index + 1}. 步骤 {trace.get('step', '')} · Trace {trace.get('trace', 1)} · {trace.get('label', '频谱曲线')}"

    def _overlay_changed(self, enabled):
        self.selector.setEnabled(not enabled)
        self.trace_list.setVisible(enabled)
        self._show_trace(self.selector.currentIndex())

    def _show_trace(self, index):
        indices = [row for row in range(self.trace_list.count())
                   if self.trace_list.item(row).checkState() == Qt.CheckState.Checked] if self.overlay_toggle.isChecked() else [index]
        self.chart.zoomReset()
        self.chart.removeAllSeries()
        self.series = None
        all_points = []
        notes = []
        palette = CURVE_COLORS
        for row in indices:
            trace = self.traces[row]
            original = list(zip(trace["frequencies_hz"], trace["amplitudes_dbm"]))
            try:
                processed = smooth_curve(original, self.processing.method, self.processing.degree, self.processing.window)
            except (ValueError, OverflowError) as exc:
                notes.append(f"{self._trace_label(row)}：{exc}，显示原始曲线")
                processed = original
            if self.processing.method == "polynomial" and len(original) <= self.processing.degree:
                notes.append("点数不足的曲线已自动降低拟合阶数")
            points = [QPointF(frequency / 1e6, power) for frequency, power in processed]
            series = QLineSeries()
            series.setName(self._trace_label(row))
            series.setColor(QColor(palette[row % len(palette)]))
            series.setPen(QPen(QColor(palette[row % len(palette)]), 2))
            series.replace(points)
            self.chart.addSeries(series)
            series.hovered.connect(lambda point, state, label=self._trace_label(row): self._hover(point, state, label))
            series.attachAxis(self.x_axis)
            series.attachAxis(self.y_axis)
            if self.series is None:
                self.series = series
            all_points.extend(points)
            if self.processing.ui.showRawCheck.isChecked():
                raw = QScatterSeries()
                raw.setName(self._trace_label(row) + "（原始点）")
                raw_color = QColor(palette[row % len(palette)])
                raw_color.setAlpha(100)
                raw.setColor(raw_color)
                raw.setBorderColor(raw_color)
                raw.setMarkerSize(3)
                raw.replace([QPointF(x / 1e6, y) for x, y in original])
                self.chart.addSeries(raw)
                raw.attachAxis(self.x_axis)
                raw.attachAxis(self.y_axis)
                for marker in self.chart.legend().markers(raw):
                    marker.setVisible(False)
                all_points.extend(raw.points())
        self.chart.legend().setVisible(len(indices) > 1)
        self.empty_state.show_message(not all_points)
        self.chart.legend().setAlignment(Qt.AlignmentFlag.AlignBottom)
        if self.processing.method == "spline":
            notes.append("三次样条可能超出原始点范围；需要保形时可选择保形三次插值")
        count = sum(len(self.traces[row]["frequencies_hz"]) for row in indices)
        self.processing_status.setText("；".join([f"{len(indices)} 条迹线 · {count} 个采集点", *dict.fromkeys(notes)]))
        if all_points:
            frequencies = [point.x() for point in all_points]
            self.x_axis.setRange(min(frequencies), max(frequencies))
            levels = [point.y() for point in all_points]
            margin = max((max(levels) - min(levels)) * 0.05, 0.5)
            self.y_axis.setRange(min(levels) - margin, max(levels) + margin)
        else:
            self.x_axis.setRange(0, 1)
            self.y_axis.setRange(-100, 0)

    def _hover(self, point, state, label):
        if state:
            QToolTip.showText(QCursor.pos(), f"{label}\n频率：{point.x():.9g} MHz\n电平：{point.y():.9g} dBm", self.view)
        else:
            QToolTip.hideText()

    def save_image(self):
        filename, _ = QFileDialog.getSaveFileName(self, "保存频谱图片", "频谱曲线.png", "PNG 图片 (*.png)")
        if filename:
            path = Path(filename)
            if path.suffix.lower() != ".png":
                path = Path(str(path) + ".png")
            if not self.view.grab().save(str(path), "PNG"):
                QMessageBox.warning(self, "保存失败", f"无法保存图片：{path}")

    def _open_file(self, item):
        path = Path(item.text())
        if path.is_file():
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(path.resolve())))
