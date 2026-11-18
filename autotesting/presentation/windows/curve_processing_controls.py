"""频谱和结果曲线共用的显示处理参数。"""

from PySide6.QtCore import QObject, QSignalBlocker, Signal
from PySide6.QtWidgets import QWidget

from autotesting.application.result_curves import DEGREE_METHODS, METHODS, WINDOW_SETTINGS, smooth_curve
from autotesting.presentation.generated.curve_processing_controls_ui import Ui_CurveProcessingControls


class CurveProcessingParameters(QObject):
    changed = Signal()

    def __init__(self, ui, parent):
        super().__init__(parent)
        self.ui = ui
        self._windows = {method: default for method, (_, _, default) in WINDOW_SETTINGS.items()}
        for method, label in METHODS:
            self.ui.methodCombo.addItem(label, method)
        self.ui.methodCombo.currentIndexChanged.connect(self._method_changed)
        self.ui.degreeSpin.valueChanged.connect(self.changed)
        self.ui.windowSpin.valueChanged.connect(self._window_changed)
        self.ui.showRawCheck.toggled.connect(self.changed)
        self._method_changed()

    @property
    def method(self):
        return self.ui.methodCombo.currentData()

    @property
    def degree(self):
        return self.ui.degreeSpin.value()

    @property
    def window(self):
        return self.ui.windowSpin.value()

    def _window_changed(self, value):
        if value % 2 == 0:
            self.ui.windowSpin.setValue(value + 1)
            return
        if self.method in WINDOW_SETTINGS:
            self._windows[self.method] = value
        self.changed.emit()

    def _method_changed(self, *_):
        method = self.method
        self.ui.degreeSpin.setEnabled(method in DEGREE_METHODS)
        self.ui.degreeLabel.setEnabled(method in DEGREE_METHODS)
        self.ui.windowSpin.setEnabled(method in WINDOW_SETTINGS)
        self.ui.windowLabel.setEnabled(method in WINDOW_SETTINGS)
        self.ui.windowLabel.setText("邻域点数" if method == "robust_lowess" else "窗口点数")
        self.ui.windowSpin.setToolTip({
            "savitzky_golay": "选择奇数窗口；窗口点数大于阶数加一时才会产生平滑效果。",
            "robust_lowess": "参与局部回归的邻域点数；点数越多，平滑范围越大。",
        }.get(method, ""))
        if method in WINDOW_SETTINGS:
            minimum, maximum, _ = WINDOW_SETTINGS[method]
            with QSignalBlocker(self.ui.windowSpin):
                self.ui.windowSpin.setRange(minimum, maximum)
                self.ui.windowSpin.setValue(self._windows[method])
        self.changed.emit()

    def process(self, points):
        window = self.window if self.method in WINDOW_SETTINGS else None
        return smooth_curve(points, self.method, self.degree, window)


class CurveProcessingControls(QWidget):
    changed = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.ui = Ui_CurveProcessingControls()
        self.ui.setupUi(self)
        self.parameters = CurveProcessingParameters(self.ui, self)
        self.parameters.changed.connect(self.changed)
