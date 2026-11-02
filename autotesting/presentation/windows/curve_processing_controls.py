"""频谱曲线的显示处理参数。"""

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QWidget

from autotesting.application.result_curves import METHODS
from autotesting.presentation.generated.curve_processing_controls_ui import Ui_CurveProcessingControls


class CurveProcessingControls(QWidget):
    changed = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.ui = Ui_CurveProcessingControls()
        self.ui.setupUi(self)
        for method, label in METHODS:
            self.ui.methodCombo.addItem(label, method)
        self.ui.methodCombo.currentIndexChanged.connect(self._changed)
        self.ui.degreeSpin.valueChanged.connect(self._changed)
        self.ui.windowSpin.valueChanged.connect(self._window_changed)
        self.ui.showRawCheck.toggled.connect(self._changed)
        self._changed()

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
        else:
            self._changed()

    def _changed(self, *_):
        self.ui.degreeSpin.setEnabled(self.method == "polynomial")
        self.ui.degreeLabel.setEnabled(self.method == "polynomial")
        self.ui.windowSpin.setEnabled(self.method == "average")
        self.ui.windowLabel.setEnabled(self.method == "average")
        self.changed.emit()
