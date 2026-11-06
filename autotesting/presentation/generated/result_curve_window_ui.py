# -*- coding: utf-8 -*-

################################################################################
## Form generated from reading UI file 'result_curve_window.ui'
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
from PySide6.QtWidgets import (QApplication, QCheckBox, QComboBox, QDialog,
    QHBoxLayout, QLabel, QListWidget, QListWidgetItem,
    QPushButton, QSizePolicy, QSpacerItem, QSpinBox,
    QSplitter, QVBoxLayout, QWidget)

class Ui_ResultCurveDialog(object):
    def setupUi(self, ResultCurveDialog):
        if not ResultCurveDialog.objectName():
            ResultCurveDialog.setObjectName(u"ResultCurveDialog")
        ResultCurveDialog.resize(1120, 740)
        ResultCurveDialog.setMinimumSize(QSize(860, 580))
        ResultCurveDialog.setProperty(u"windowSurface", True)
        self.rootLayout = QVBoxLayout(ResultCurveDialog)
        self.rootLayout.setSpacing(10)
        self.rootLayout.setObjectName(u"rootLayout")
        self.rootLayout.setContentsMargins(16, 16, 16, 16)
        self.summaryLabel = QLabel(ResultCurveDialog)
        self.summaryLabel.setObjectName(u"summaryLabel")
        self.summaryLabel.setWordWrap(True)
        self.summaryLabel.setProperty(u"uiRole", u"section")

        self.rootLayout.addWidget(self.summaryLabel)

        self.controlsLayout = QHBoxLayout()
        self.controlsLayout.setObjectName(u"controlsLayout")
        self.unitLabel = QLabel(ResultCurveDialog)
        self.unitLabel.setObjectName(u"unitLabel")

        self.controlsLayout.addWidget(self.unitLabel)

        self.unitCombo = QComboBox(ResultCurveDialog)
        self.unitCombo.setObjectName(u"unitCombo")

        self.controlsLayout.addWidget(self.unitCombo)

        self.methodLabel = QLabel(ResultCurveDialog)
        self.methodLabel.setObjectName(u"methodLabel")

        self.controlsLayout.addWidget(self.methodLabel)

        self.methodCombo = QComboBox(ResultCurveDialog)
        self.methodCombo.setObjectName(u"methodCombo")

        self.controlsLayout.addWidget(self.methodCombo)

        self.degreeLabel = QLabel(ResultCurveDialog)
        self.degreeLabel.setObjectName(u"degreeLabel")

        self.controlsLayout.addWidget(self.degreeLabel)

        self.degreeSpin = QSpinBox(ResultCurveDialog)
        self.degreeSpin.setObjectName(u"degreeSpin")
        self.degreeSpin.setMinimum(1)
        self.degreeSpin.setMaximum(5)
        self.degreeSpin.setValue(2)

        self.controlsLayout.addWidget(self.degreeSpin)

        self.windowLabel = QLabel(ResultCurveDialog)
        self.windowLabel.setObjectName(u"windowLabel")

        self.controlsLayout.addWidget(self.windowLabel)

        self.windowSpin = QSpinBox(ResultCurveDialog)
        self.windowSpin.setObjectName(u"windowSpin")
        self.windowSpin.setMinimum(3)
        self.windowSpin.setMaximum(21)
        self.windowSpin.setSingleStep(2)
        self.windowSpin.setValue(3)

        self.controlsLayout.addWidget(self.windowSpin)

        self.showRawCheck = QCheckBox(ResultCurveDialog)
        self.showRawCheck.setObjectName(u"showRawCheck")
        self.showRawCheck.setChecked(True)

        self.controlsLayout.addWidget(self.showRawCheck)

        self.controlsSpacer = QSpacerItem(10, 20, QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)

        self.controlsLayout.addItem(self.controlsSpacer)

        self.resetButton = QPushButton(ResultCurveDialog)
        self.resetButton.setObjectName(u"resetButton")
        self.resetButton.setAutoDefault(False)

        self.controlsLayout.addWidget(self.resetButton)


        self.rootLayout.addLayout(self.controlsLayout)

        self.splitter = QSplitter(ResultCurveDialog)
        self.splitter.setObjectName(u"splitter")
        self.splitter.setOrientation(Qt.Horizontal)
        self.pnPanel = QWidget(self.splitter)
        self.pnPanel.setObjectName(u"pnPanel")
        self.pnLayout = QVBoxLayout(self.pnPanel)
        self.pnLayout.setObjectName(u"pnLayout")
        self.pnLayout.setContentsMargins(0, 0, 0, 0)
        self.pnLabel = QLabel(self.pnPanel)
        self.pnLabel.setObjectName(u"pnLabel")
        self.pnLabel.setProperty(u"uiRole", u"section")

        self.pnLayout.addWidget(self.pnLabel)

        self.pnList = QListWidget(self.pnPanel)
        self.pnList.setObjectName(u"pnList")

        self.pnLayout.addWidget(self.pnList)

        self.pnButtonsLayout = QHBoxLayout()
        self.pnButtonsLayout.setObjectName(u"pnButtonsLayout")
        self.selectAllButton = QPushButton(self.pnPanel)
        self.selectAllButton.setObjectName(u"selectAllButton")
        self.selectAllButton.setAutoDefault(False)

        self.pnButtonsLayout.addWidget(self.selectAllButton)

        self.selectNoneButton = QPushButton(self.pnPanel)
        self.selectNoneButton.setObjectName(u"selectNoneButton")
        self.selectNoneButton.setAutoDefault(False)

        self.pnButtonsLayout.addWidget(self.selectNoneButton)


        self.pnLayout.addLayout(self.pnButtonsLayout)

        self.splitter.addWidget(self.pnPanel)
        self.chartContainer = QWidget(self.splitter)
        self.chartContainer.setObjectName(u"chartContainer")
        self.splitter.addWidget(self.chartContainer)

        self.rootLayout.addWidget(self.splitter)

        self.statusLabel = QLabel(ResultCurveDialog)
        self.statusLabel.setObjectName(u"statusLabel")
        self.statusLabel.setWordWrap(True)
        self.statusLabel.setProperty(u"uiRole", u"muted")

        self.rootLayout.addWidget(self.statusLabel)

        self.helpLabel = QLabel(ResultCurveDialog)
        self.helpLabel.setObjectName(u"helpLabel")
        self.helpLabel.setWordWrap(True)
        self.helpLabel.setProperty(u"uiRole", u"muted")

        self.rootLayout.addWidget(self.helpLabel)

        self.footerLayout = QHBoxLayout()
        self.footerLayout.setObjectName(u"footerLayout")
        self.saveImageButton = QPushButton(ResultCurveDialog)
        self.saveImageButton.setObjectName(u"saveImageButton")
        self.saveImageButton.setProperty(u"uiRole", u"primary")
        self.saveImageButton.setAutoDefault(False)

        self.footerLayout.addWidget(self.saveImageButton)

        self.footerSpacer = QSpacerItem(40, 20, QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)

        self.footerLayout.addItem(self.footerSpacer)

        self.closeButton = QPushButton(ResultCurveDialog)
        self.closeButton.setObjectName(u"closeButton")
        self.closeButton.setAutoDefault(False)

        self.footerLayout.addWidget(self.closeButton)


        self.rootLayout.addLayout(self.footerLayout)

        self.rootLayout.setStretch(2, 1)

        self.retranslateUi(ResultCurveDialog)

        QMetaObject.connectSlotsByName(ResultCurveDialog)
    # setupUi

    def retranslateUi(self, ResultCurveDialog):
        ResultCurveDialog.setWindowTitle(QCoreApplication.translate("ResultCurveDialog", u"\u6d4b\u8bd5\u7ed3\u679c\u66f2\u7ebf", None))
        self.summaryLabel.setText(QCoreApplication.translate("ResultCurveDialog", u"\u9009\u4e2d\u7684\u6d4b\u8bd5\u7ed3\u679c", None))
        self.unitLabel.setText(QCoreApplication.translate("ResultCurveDialog", u"\u5355\u4f4d", None))
        self.methodLabel.setText(QCoreApplication.translate("ResultCurveDialog", u"\u66f2\u7ebf\u5904\u7406", None))
        self.degreeLabel.setText(QCoreApplication.translate("ResultCurveDialog", u"\u9636\u6570", None))
        self.windowLabel.setText(QCoreApplication.translate("ResultCurveDialog", u"\u5e73\u5747\u7a97\u53e3", None))
        self.showRawCheck.setText(QCoreApplication.translate("ResultCurveDialog", u"\u663e\u793a\u539f\u59cb\u70b9", None))
        self.resetButton.setText(QCoreApplication.translate("ResultCurveDialog", u"\u6062\u590d\u89c6\u56fe", None))
        self.pnLabel.setText(QCoreApplication.translate("ResultCurveDialog", u"PN \u66f2\u7ebf", None))
        self.selectAllButton.setText(QCoreApplication.translate("ResultCurveDialog", u"\u5168\u9009", None))
        self.selectNoneButton.setText(QCoreApplication.translate("ResultCurveDialog", u"\u6e05\u7a7a", None))
        self.statusLabel.setText("")
        self.helpLabel.setText(QCoreApplication.translate("ResultCurveDialog", u"\u6a2a\u8f74\u6309\u8868\u683c\u5f53\u524d\u5217\u987a\u5e8f\u7b49\u95f4\u9694\u6392\u5217\u3002\u6846\u9009\u66f2\u7ebf\u53ef\u653e\u5927\uff1b\u5e73\u6ed1\u4ec5\u7528\u4e8e\u663e\u793a\uff0c\u4e0d\u4fee\u6539\u6d4b\u8bd5\u7ed3\u679c\u3002", None))
        self.saveImageButton.setText(QCoreApplication.translate("ResultCurveDialog", u"\u4fdd\u5b58\u56fe\u7247...", None))
        self.closeButton.setText(QCoreApplication.translate("ResultCurveDialog", u"\u5173\u95ed", None))
    # retranslateUi

