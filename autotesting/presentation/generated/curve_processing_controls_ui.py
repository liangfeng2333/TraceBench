# -*- coding: utf-8 -*-

################################################################################
## Form generated from reading UI file 'curve_processing_controls.ui'
##
## Created by: Qt User Interface Compiler version 6.10.3
##
## WARNING! All changes made in this file will be lost when recompiling UI file!
################################################################################

from PySide6.QtCore import (QCoreApplication, QDate, QDateTime, QLocale,
    QMetaObject, QObject, QPoint, QRect,
    QSize, QTime, QUrl, Qt)
from PySide6.QtGui import (QBrush, QColor, QConicalGradient, QCursor,
    QFont, QFontDatabase, QGradient, QIcon,
    QImage, QKeySequence, QLinearGradient, QPainter,
    QPalette, QPixmap, QRadialGradient, QTransform)
from PySide6.QtWidgets import (QApplication, QCheckBox, QComboBox, QHBoxLayout,
    QLabel, QSizePolicy, QSpacerItem, QSpinBox,
    QWidget)

class Ui_CurveProcessingControls(object):
    def setupUi(self, CurveProcessingControls):
        if not CurveProcessingControls.objectName():
            CurveProcessingControls.setObjectName(u"CurveProcessingControls")
        self.controlsLayout = QHBoxLayout(CurveProcessingControls)
        self.controlsLayout.setObjectName(u"controlsLayout")
        self.controlsLayout.setContentsMargins(0, 0, 0, 0)
        self.methodLabel = QLabel(CurveProcessingControls)
        self.methodLabel.setObjectName(u"methodLabel")

        self.controlsLayout.addWidget(self.methodLabel)

        self.methodCombo = QComboBox(CurveProcessingControls)
        self.methodCombo.setObjectName(u"methodCombo")

        self.controlsLayout.addWidget(self.methodCombo)

        self.degreeLabel = QLabel(CurveProcessingControls)
        self.degreeLabel.setObjectName(u"degreeLabel")

        self.controlsLayout.addWidget(self.degreeLabel)

        self.degreeSpin = QSpinBox(CurveProcessingControls)
        self.degreeSpin.setObjectName(u"degreeSpin")
        self.degreeSpin.setMinimum(1)
        self.degreeSpin.setMaximum(5)
        self.degreeSpin.setValue(2)

        self.controlsLayout.addWidget(self.degreeSpin)

        self.windowLabel = QLabel(CurveProcessingControls)
        self.windowLabel.setObjectName(u"windowLabel")

        self.controlsLayout.addWidget(self.windowLabel)

        self.windowSpin = QSpinBox(CurveProcessingControls)
        self.windowSpin.setObjectName(u"windowSpin")
        self.windowSpin.setMinimum(3)
        self.windowSpin.setMaximum(21)
        self.windowSpin.setSingleStep(2)
        self.windowSpin.setValue(3)

        self.controlsLayout.addWidget(self.windowSpin)

        self.showRawCheck = QCheckBox(CurveProcessingControls)
        self.showRawCheck.setObjectName(u"showRawCheck")

        self.controlsLayout.addWidget(self.showRawCheck)

        self.spacer = QSpacerItem(20, 20, QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)

        self.controlsLayout.addItem(self.spacer)


        self.retranslateUi(CurveProcessingControls)

        QMetaObject.connectSlotsByName(CurveProcessingControls)
    # setupUi

    def retranslateUi(self, CurveProcessingControls):
        self.methodLabel.setText(QCoreApplication.translate("CurveProcessingControls", u"\u66f2\u7ebf\u5904\u7406", None))
        self.degreeLabel.setText(QCoreApplication.translate("CurveProcessingControls", u"\u9636\u6570", None))
        self.windowLabel.setText(QCoreApplication.translate("CurveProcessingControls", u"\u5e73\u5747\u7a97\u53e3", None))
        self.showRawCheck.setText(QCoreApplication.translate("CurveProcessingControls", u"\u663e\u793a\u539f\u59cb\u70b9", None))
        pass
    # retranslateUi

