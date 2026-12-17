"""按测试项对比多个 SN 的选区结果，提供显示用插值和拟合。"""

from bisect import bisect_left
from math import isfinite, trunc
from pathlib import Path

from PySide6.QtCharts import QCategoryAxis, QChart, QChartView, QLineSeries, QScatterSeries, QValueAxis
from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QColor, QCursor, QPainter, QPen
from PySide6.QtWidgets import QDialog, QFileDialog, QLabel, QLineEdit, QListWidgetItem, QMessageBox, QToolTip, QVBoxLayout

from autotesting.application.result_curves import curve_segments
from autotesting.presentation.generated.result_curve_window_ui import Ui_ResultCurveDialog
from autotesting.presentation.theme import CURVE_COLORS, set_role, style_chart
from autotesting.presentation.windows.curve_processing_controls import CurveProcessingParameters
from autotesting.presentation.windows.feedback_widgets import EmptyState


PALETTE = CURVE_COLORS
Y_TICK_STEPS = tuple(float(f"{factor}e{power}") for power in range(-1, 308) for factor in (1, 2, 5))
Y_TICK_INTERVALS = 5
MIN_Y_SPAN = Y_TICK_STEPS[0] * Y_TICK_INTERVALS


def _y_tick_step(span):
    return Y_TICK_STEPS[bisect_left(Y_TICK_STEPS, span / Y_TICK_INTERVALS)]


class ResultCurveView(QChartView):
    def __init__(self, chart, y_axis):
        super().__init__(chart)
        self._y_axis = y_axis
        self._drag_y = None
        self._wheel_delta = 0
        self.viewport().setMouseTracking(True)

    def reset_zoom(self):
        self._wheel_delta = 0
        self._y_axis.setTickType(QValueAxis.TickType.TicksFixed)
        self.chart().zoomReset()

    def fit_y_range(self, low, high):
        span = high - low
        if not isfinite(span):
            return
        step = _y_tick_step(span)
        padding = (step * Y_TICK_INTERVALS - span) / 2
        if isfinite(high + padding) and isfinite(low - padding):
            low, high = low - padding, high + padding
        self._set_y_range(low, high, step)
        self._y_axis.setTickType(QValueAxis.TickType.TicksDynamic)

    def _axis_fraction(self, position):
        chart = self.chart()
        plot = chart.plotArea()
        point = chart.mapFromScene(self.mapToScene(position.toPoint()))
        if (not plot.isEmpty() and chart.rect().left() <= point.x() <= plot.left() + 1
                and plot.top() <= point.y() <= plot.bottom()):
            return (plot.bottom() - point.y()) / plot.height()
        return None

    def _set_y_range(self, low, high, step):
        if low < high and isfinite(high - low):
            # 扩大范围时先加大刻度间隔，避免 Qt 临时生成过多刻度。
            self._y_axis.setTickInterval(max(step, self._y_axis.tickInterval()))
            self._y_axis.setRange(low, high)
            self._y_axis.setTickInterval(step)

    def wheelEvent(self, event):
        fraction = self._axis_fraction(event.position())
        # 普通滚轮每档 120 单位，只有像素增量时按 40 像素累计一档。
        delta = event.angleDelta().y() or 3 * event.pixelDelta().y()
        if fraction is None or not delta:
            super().wheelEvent(event)
            return
        event.accept()
        self._wheel_delta += delta
        steps = trunc(self._wheel_delta / 120)
        self._wheel_delta -= steps * 120
        if not steps:
            return

        axis = self._y_axis
        current = bisect_left(Y_TICK_STEPS, axis.tickInterval())
        target = max(0, min(current - steps, len(Y_TICK_STEPS) - 1))
        if target != current:
            step = Y_TICK_STEPS[target]
            span = step * Y_TICK_INTERVALS
            anchor = axis.min() + (axis.max() - axis.min()) * fraction
            self._set_y_range(anchor - span * fraction, anchor + span * (1 - fraction), step)

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and self._axis_fraction(event.position()) is not None:
            self._drag_y = event.position().y()
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self._drag_y is not None and event.buttons() & Qt.MouseButton.LeftButton:
            y = event.position().y()
            height = self.chart().plotArea().height()
            if height > 0:
                low, high = self._y_axis.min(), self._y_axis.max()
                shift = (y - self._drag_y) / height * (high - low)
                if shift:
                    self._set_y_range(low + shift, high + shift, self._y_axis.tickInterval())
            self._drag_y = y
            event.accept()
            return
        self._drag_y = None
        self._update_axis_cursor(event.position())
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and self._drag_y is not None:
            self._drag_y = None
            self._update_axis_cursor(event.position())
            event.accept()
            return
        axis = self._y_axis
        previous_range = (axis.min(), axis.max())
        super().mouseReleaseEvent(event)
        low, high = axis.min(), axis.max()
        span = high - low
        if (low, high) != previous_range and isfinite(span):
            padding = max(0, MIN_Y_SPAN - span) / 2
            self._set_y_range(low - padding, high + padding, _y_tick_step(span))

    def _update_axis_cursor(self, position):
        if self._axis_fraction(position) is None:
            self.viewport().unsetCursor()
        else:
            self.viewport().setCursor(Qt.CursorShape.SizeVerCursor)


class ResultCurveDialog(QDialog):
    def __init__(self, data, parent=None):
        super().__init__(parent)
        self.data = data
        self.ui = Ui_ResultCurveDialog()
        self.ui.setupUi(self)
        self.ui.splitter.setStretchFactor(0, 0)
        self.ui.splitter.setStretchFactor(1, 1)
        self.ui.splitter.setSizes([175, 900])
        self.ui.pnPanel.setMaximumWidth(250)
        self.pn_search = QLineEdit()
        self.pn_search.setPlaceholderText("筛选 SN 列表…")
        self.pn_search.setClearButtonEnabled(True)
        self.ui.pnLayout.insertWidget(1, self.pn_search)
        self.pn_search.textChanged.connect(self._filter_pns)
        self.ui.summaryLabel.setText(f"{len(data.curves)} 个 SN · {len(data.labels)} 个测试项 · 选区结果快照")
        self.processing = CurveProcessingParameters(self.ui, self)
        units = dict.fromkeys(value.unit for curve in data.curves for value in curve.values if value is not None)
        for unit in units:
            self.ui.unitCombo.addItem(unit or "未标注单位", unit)
        for i, curve in enumerate(data.curves):
            item = QListWidgetItem(curve.pn)
            item.setToolTip(curve.pn)
            item.setForeground(QColor(PALETTE[i % len(PALETTE)]))
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(Qt.CheckState.Checked)
            self.ui.pnList.addItem(item)
        self.chart = QChart()
        self.chart.legend().setAlignment(Qt.AlignmentFlag.AlignBottom)
        self.x_axis, self.y_axis = QCategoryAxis(), QValueAxis()
        self.x_axis.setTitleText("测试项")
        self.x_axis.setStartValue(-0.5)
        self.x_axis.setLabelsPosition(QCategoryAxis.AxisLabelsPosition.AxisLabelsPositionOnValue)
        self.x_axis.setLabelsAngle(-30)
        for i, label in enumerate(data.labels):
            self.x_axis.append(label, float(i))
        self.y_axis.setLabelFormat("%.1f")
        self.y_axis.setTickAnchor(0)
        if hasattr(self.x_axis, "setTruncateLabels"):
            self.x_axis.setTruncateLabels(False)
            self.y_axis.setTruncateLabels(False)
        self.chart.addAxis(self.x_axis, Qt.AlignmentFlag.AlignBottom)
        self.chart.addAxis(self.y_axis, Qt.AlignmentFlag.AlignLeft)
        style_chart(self.chart, (self.x_axis, self.y_axis))
        self.view = ResultCurveView(self.chart, self.y_axis)
        self.view.setRenderHint(QPainter.RenderHint.Antialiasing)
        self.view.setRubberBand(QChartView.RubberBand.RectangleRubberBand)
        layout = QVBoxLayout(self.ui.chartContainer)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.view)
        self.empty_state = EmptyState(self.view.viewport(), "暂无可显示的曲线", "勾选左侧 SN，或切换到对应的结果单位。")
        self.cursor_readout = QLabel("Y 轴滚轮逐档缩放（最小刻度 0.1），左键拖动平移。悬停曲线查看读数，单击图例隐藏曲线。")
        set_role(self.cursor_readout, "muted")
        self.ui.rootLayout.insertWidget(self.ui.rootLayout.count() - 1, self.cursor_readout)
        self.processing.changed.connect(self.redraw)
        self.ui.unitCombo.currentIndexChanged.connect(self.redraw)
        self.ui.pnList.itemChanged.connect(self.redraw)
        self.ui.selectAllButton.clicked.connect(lambda: self._select_all(True))
        self.ui.selectNoneButton.clicked.connect(lambda: self._select_all(False))
        self.ui.resetButton.clicked.connect(self.redraw)
        self.ui.closeButton.clicked.connect(self.close)
        self.ui.saveImageButton.clicked.connect(self.save_image)
        self.redraw()

    def _filter_pns(self, query):
        query = query.strip().casefold()
        for index in range(self.ui.pnList.count()):
            item = self.ui.pnList.item(index)
            item.setHidden(query not in item.text().casefold())

    def _toggle_pn(self, name):
        for index in range(self.ui.pnList.count()):
            item = self.ui.pnList.item(index)
            if item.text() == name:
                item.setCheckState(Qt.CheckState.Unchecked if item.checkState() == Qt.CheckState.Checked
                                   else Qt.CheckState.Checked)
                break

    def _select_all(self, enabled):
        self.ui.pnList.blockSignals(True)
        for i in range(self.ui.pnList.count()):
            self.ui.pnList.item(i).setCheckState(Qt.CheckState.Checked if enabled else Qt.CheckState.Unchecked)
        self.ui.pnList.blockSignals(False)
        self.redraw()

    def _add_series(self, points, color, pn, *, scatter=False, raw=False):
        series = QScatterSeries() if scatter else QLineSeries()
        series.setName(pn)
        series.setColor(color)
        if scatter:
            series.setMarkerSize(7)
            series.setBorderColor(color)
        else:
            pen = QPen(color, 1.2 if raw else 2)
            if raw:
                pen.setStyle(Qt.PenStyle.DashLine)
            series.setPen(pen)
        series.replace([QPointF(x, y) for x, y in points])
        self.chart.addSeries(series)
        series.attachAxis(self.x_axis)
        series.attachAxis(self.y_axis)
        series.hovered.connect(lambda point, state: self._hover(point, state, pn, raw or scatter))
        return series

    def _hover(self, point, state, pn, original):
        if not state:
            QToolTip.hideText()
            return
        index = max(0, min(len(self.data.labels) - 1, round(point.x())))
        label = self.data.labels[index] if original else f"{self.data.labels[index]} 附近（处理曲线）"
        unit = self.ui.unitCombo.currentData()
        self.cursor_readout.setText(f"{pn} · {label} · {point.y():.10g} {unit}")
        QToolTip.showText(QCursor.pos(), f"SN：{pn}\n测试项：{label}\n结果：{point.y():.10g} {unit}", self.view)

    def redraw(self, *_):
        method, unit = self.processing.method, self.ui.unitCombo.currentData()
        self.view.reset_zoom()
        self.chart.removeAllSeries()
        all_points, visible, reduced = [], 0, False
        errors = []
        for i, curve in enumerate(self.data.curves):
            if self.ui.pnList.item(i).checkState() != Qt.CheckState.Checked:
                continue
            segments = curve_segments(curve.values, unit)
            if not segments:
                continue
            visible += 1
            first_series = None
            color = QColor(PALETTE[i % len(PALETTE)])
            for segment in segments:
                try:
                    points = self.processing.process(segment)
                except (ValueError, OverflowError) as exc:
                    errors.append(f"{curve.pn}：{exc}")
                    points = segment
                reduced |= method == "polynomial" and 1 < len(segment) <= self.ui.degreeSpin.value()
                series = self._add_series(points, color, curve.pn, scatter=len(points) == 1)
                first_series = first_series or series
                all_points.extend(points)
                if self.ui.showRawCheck.isChecked():
                    if method not in {"raw", "linear"} and len(segment) > 1:
                        self._add_series(segment, color, curve.pn, raw=True)
                    if len(segment) > 1:
                        self._add_series(segment, color, curve.pn, scatter=True)
                    all_points.extend(segment)
            for series in self.chart.series():
                if series.name() == curve.pn:
                    for marker in self.chart.legend().markers(series):
                        marker.setVisible(series is first_series)
                        if series is first_series:
                            marker.clicked.connect(lambda name=curve.pn: self._toggle_pn(name),
                                                   Qt.ConnectionType.QueuedConnection)
        self.x_axis.setRange(-0.3, max(0.7, len(self.data.labels) - 0.7))
        self.y_axis.setTitleText(f"测试结果（{unit}）" if unit else "测试结果")
        if all_points:
            low, high = min(y for _, y in all_points), max(y for _, y in all_points)
            margin = max((high - low) * 0.08, abs(high) * 0.001, 0.01)
            self.view.fit_y_range(low - margin, high + margin)
        else:
            self.view.fit_y_range(0, 1)
        self.chart.legend().setVisible(bool(all_points))
        self.empty_state.show_message(not all_points)
        notes = [f"显示 {visible} 条 SN 曲线", f"跳过 {self.data.skipped} 个空值或无效值"]
        if not all_points:
            notes.append("当前没有可显示的数据，请勾选 SN 或切换单位")
        if reduced:
            notes.append("部分连续数据段点数不足，已自动降低拟合阶数")
        if method == "spline":
            notes.append("三次样条可能超出原始点范围；需要保形时可选择保形三次插值")
        notes.extend(errors)
        self.ui.statusLabel.setText("；".join(notes))

    def save_image(self):
        filename, _ = QFileDialog.getSaveFileName(self, "保存曲线图片", "测试结果曲线.png", "PNG 图片 (*.png)")
        if not filename:
            return
        path = Path(filename)
        if path.suffix.lower() != ".png":
            path = Path(str(path) + ".png")
        if not self.view.grab().save(str(path), "PNG"):
            QMessageBox.warning(self, "保存失败", f"无法保存图片：{path}")
