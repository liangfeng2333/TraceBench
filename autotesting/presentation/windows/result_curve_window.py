"""按测试项对比多个 PN 的选区结果，提供显示用插值和拟合。"""

from pathlib import Path

from PySide6.QtCharts import QCategoryAxis, QChart, QChartView, QLineSeries, QScatterSeries, QValueAxis
from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QColor, QCursor, QPainter, QPen
from PySide6.QtWidgets import QDialog, QFileDialog, QLabel, QLineEdit, QListWidgetItem, QMessageBox, QToolTip, QVBoxLayout

from autotesting.application.result_curves import METHODS, curve_segments, smooth_curve
from autotesting.presentation.generated.result_curve_window_ui import Ui_ResultCurveDialog
from autotesting.presentation.theme import CURVE_COLORS, set_role, style_chart
from autotesting.presentation.windows.feedback_widgets import EmptyState


PALETTE = CURVE_COLORS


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
        self.pn_search.setPlaceholderText("筛选 PN 列表…")
        self.pn_search.setClearButtonEnabled(True)
        self.ui.pnLayout.insertWidget(1, self.pn_search)
        self.pn_search.textChanged.connect(self._filter_pns)
        self.ui.summaryLabel.setText(f"{len(data.curves)} 个 PN · {len(data.labels)} 个测试项 · 选区结果快照")
        for method, label in METHODS:
            self.ui.methodCombo.addItem(label, method)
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
        self.y_axis.setLabelFormat("%.6g")
        if hasattr(self.x_axis, "setTruncateLabels"):
            self.x_axis.setTruncateLabels(False)
            self.y_axis.setTruncateLabels(False)
        self.chart.addAxis(self.x_axis, Qt.AlignmentFlag.AlignBottom)
        self.chart.addAxis(self.y_axis, Qt.AlignmentFlag.AlignLeft)
        style_chart(self.chart, (self.x_axis, self.y_axis))
        self.view = QChartView(self.chart)
        self.view.setRenderHint(QPainter.RenderHint.Antialiasing)
        self.view.setRubberBand(QChartView.RubberBand.RectangleRubberBand)
        layout = QVBoxLayout(self.ui.chartContainer)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.view)
        self.empty_state = EmptyState(self.view.viewport(), "暂无可显示的曲线", "勾选左侧 PN，或切换到对应的结果单位。")
        self.cursor_readout = QLabel("悬停曲线查看读数；单击图例隐藏曲线，通过左侧勾选重新显示。")
        set_role(self.cursor_readout, "muted")
        self.ui.rootLayout.insertWidget(self.ui.rootLayout.count() - 1, self.cursor_readout)
        self.ui.methodCombo.currentIndexChanged.connect(self.redraw)
        self.ui.unitCombo.currentIndexChanged.connect(self.redraw)
        self.ui.degreeSpin.valueChanged.connect(self.redraw)
        self.ui.windowSpin.valueChanged.connect(self._window_changed)
        self.ui.showRawCheck.toggled.connect(self.redraw)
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

    def _window_changed(self, value):
        if value % 2 == 0:
            self.ui.windowSpin.setValue(value + 1)
        else:
            self.redraw()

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
        QToolTip.showText(QCursor.pos(), f"PN：{pn}\n测试项：{label}\n结果：{point.y():.10g} {unit}", self.view)

    def redraw(self, *_):
        method, unit = self.ui.methodCombo.currentData(), self.ui.unitCombo.currentData()
        self.ui.degreeSpin.setEnabled(method == "polynomial")
        self.ui.degreeLabel.setEnabled(method == "polynomial")
        self.ui.windowSpin.setEnabled(method == "average")
        self.ui.windowLabel.setEnabled(method == "average")
        self.chart.zoomReset()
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
                    points = smooth_curve(segment, method, self.ui.degreeSpin.value(), self.ui.windowSpin.value())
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
            self.y_axis.setRange(low - margin, high + margin)
        else:
            self.y_axis.setRange(0, 1)
        self.chart.legend().setVisible(bool(all_points))
        self.empty_state.show_message(not all_points)
        notes = [f"显示 {visible} 条 PN 曲线", f"跳过 {self.data.skipped} 个空值或无效值"]
        if not all_points:
            notes.append("当前没有可显示的数据，请勾选 PN 或切换单位")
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
