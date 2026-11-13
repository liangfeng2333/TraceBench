# -*- coding: utf-8 -*-

################################################################################
## Form generated from reading UI file 'main_window.ui'
##
## Created by: Qt User Interface Compiler version 6.10.3
##
## WARNING! All changes made in this file will be lost when recompiling UI file!
################################################################################

from PySide6.QtCore import (QCoreApplication, QDate, QDateTime, QLocale,
    QMetaObject, QObject, QPoint, QRect,
    QSize, QTime, QUrl, Qt)
from PySide6.QtGui import (QAction, QBrush, QColor, QConicalGradient,
    QCursor, QFont, QFontDatabase, QGradient,
    QIcon, QImage, QKeySequence, QLinearGradient,
    QPainter, QPalette, QPixmap, QRadialGradient,
    QTransform)
from PySide6.QtWidgets import (QAbstractItemView, QApplication, QCheckBox, QComboBox,
    QFrame, QGridLayout, QGroupBox, QHBoxLayout,
    QHeaderView, QLabel, QLineEdit, QMainWindow,
    QMenu, QMenuBar, QPushButton, QSizePolicy,
    QSlider, QSpacerItem, QStatusBar, QTableWidget,
    QTableWidgetItem, QVBoxLayout, QWidget)

class Ui_MainWindow(object):
    def setupUi(self, MainWindow):
        if not MainWindow.objectName():
            MainWindow.setObjectName(u"MainWindow")
        MainWindow.resize(1000, 720)
        MainWindow.setMinimumSize(QSize(1000, 560))
        self.actiondaoru1 = QAction(MainWindow)
        self.actiondaoru1.setObjectName(u"actiondaoru1")
        self.actiondaoru = QAction(MainWindow)
        self.actiondaoru.setObjectName(u"actiondaoru")
        self.actionproj = QAction(MainWindow)
        self.actionproj.setObjectName(u"actionproj")
        self.actionEditConfig = QAction(MainWindow)
        self.actionEditConfig.setObjectName(u"actionEditConfig")
        self.actionNewConfig = QAction(MainWindow)
        self.actionNewConfig.setObjectName(u"actionNewConfig")
        self.actionExportConfig = QAction(MainWindow)
        self.actionExportConfig.setObjectName(u"actionExportConfig")
        self.actionExportAllConfigs = QAction(MainWindow)
        self.actionExportAllConfigs.setObjectName(u"actionExportAllConfigs")
        self.actionManageProjects = QAction(MainWindow)
        self.actionManageProjects.setObjectName(u"actionManageProjects")
        self.actionManageMethods = QAction(MainWindow)
        self.actionManageMethods.setObjectName(u"actionManageMethods")
        self.actionExportResults = QAction(MainWindow)
        self.actionExportResults.setObjectName(u"actionExportResults")
        self.actionExportHistory = QAction(MainWindow)
        self.actionExportHistory.setObjectName(u"actionExportHistory")
        self.actionSerialWindow = QAction(MainWindow)
        self.actionSerialWindow.setObjectName(u"actionSerialWindow")
        self.actionSerialWindow.setCheckable(True)
        self.actionShortcutWindow = QAction(MainWindow)
        self.actionShortcutWindow.setObjectName(u"actionShortcutWindow")
        self.actionShortcutWindow.setCheckable(True)
        self.actionShortcutWindow.setShortcutContext(Qt.ShortcutContext.ApplicationShortcut)
        self.actionShortcutWindow.setAutoRepeat(False)
        self.actionTestSelectedCell = QAction(MainWindow)
        self.actionTestSelectedCell.setObjectName(u"actionTestSelectedCell")
        self.actionTestSelectedCell.setEnabled(False)
        self.actionButtonResult = QAction(MainWindow)
        self.actionButtonResult.setObjectName(u"actionButtonResult")
        self.actionButtonResult.setEnabled(False)
        self.actionResultCurveWindow = QAction(MainWindow)
        self.actionResultCurveWindow.setObjectName(u"actionResultCurveWindow")
        self.actionResultCurveWindow.setEnabled(False)
        self.centralwidget = QWidget(MainWindow)
        self.centralwidget.setObjectName(u"centralwidget")
        self.workspaceLayout = QVBoxLayout(self.centralwidget)
        self.workspaceLayout.setSpacing(12)
        self.workspaceLayout.setObjectName(u"workspaceLayout")
        self.workspaceLayout.setContentsMargins(16, 16, 16, 16)
        self.controlPanels = QHBoxLayout()
        self.controlPanels.setSpacing(8)
        self.controlPanels.setObjectName(u"controlPanels")
        self.controlPanels.setContentsMargins(0, 0, 0, 0)
        self.deviceGroup = QGroupBox(self.centralwidget)
        self.deviceGroup.setObjectName(u"deviceGroup")
        self.deviceGrid = QGridLayout(self.deviceGroup)
        self.deviceGrid.setSpacing(8)
        self.deviceGrid.setObjectName(u"deviceGrid")
        self.deviceGrid.setContentsMargins(12, 12, 12, 12)
        self.label = QLabel(self.deviceGroup)
        self.label.setObjectName(u"label")

        self.deviceGrid.addWidget(self.label, 0, 0, 1, 1)

        self.lineEdit = QLineEdit(self.deviceGroup)
        self.lineEdit.setObjectName(u"lineEdit")

        self.deviceGrid.addWidget(self.lineEdit, 0, 1, 1, 2)

        self.label_5 = QLabel(self.deviceGroup)
        self.label_5.setObjectName(u"label_5")

        self.deviceGrid.addWidget(self.label_5, 1, 0, 1, 1)

        self.comboBox_2 = QComboBox(self.deviceGroup)
        self.comboBox_2.addItem("")
        self.comboBox_2.addItem("")
        self.comboBox_2.setObjectName(u"comboBox_2")

        self.deviceGrid.addWidget(self.comboBox_2, 1, 1, 1, 1)

        self.comboBox_3 = QComboBox(self.deviceGroup)
        self.comboBox_3.addItem("")
        self.comboBox_3.addItem("")
        self.comboBox_3.addItem("")
        self.comboBox_3.addItem("")
        self.comboBox_3.addItem("")
        self.comboBox_3.addItem("")
        self.comboBox_3.addItem("")
        self.comboBox_3.addItem("")
        self.comboBox_3.setObjectName(u"comboBox_3")

        self.deviceGrid.addWidget(self.comboBox_3, 1, 2, 1, 1)

        self.connectionButtons = QHBoxLayout()
        self.connectionButtons.setSpacing(8)
        self.connectionButtons.setObjectName(u"connectionButtons")
        self.connectionButtons.setContentsMargins(0, 0, 0, 0)
        self.pushButton_12 = QPushButton(self.deviceGroup)
        self.pushButton_12.setObjectName(u"pushButton_12")
        self.pushButton_12.setAutoDefault(False)

        self.connectionButtons.addWidget(self.pushButton_12)

        self.pushButton_10 = QPushButton(self.deviceGroup)
        self.pushButton_10.setObjectName(u"pushButton_10")
        self.pushButton_10.setAutoDefault(False)

        self.connectionButtons.addWidget(self.pushButton_10)


        self.deviceGrid.addLayout(self.connectionButtons, 2, 0, 1, 3)

        self.compensationRow = QHBoxLayout()
        self.compensationRow.setObjectName(u"compensationRow")
        self.label_2 = QLabel(self.deviceGroup)
        self.label_2.setObjectName(u"label_2")
        self.label_2.setAlignment(Qt.AlignmentFlag.AlignLeft|Qt.AlignmentFlag.AlignVCenter)
        self.label_2.setProperty(u"uiRole", u"muted")

        self.compensationRow.addWidget(self.label_2)

        self.lineEdit_2 = QLineEdit(self.deviceGroup)
        self.lineEdit_2.setObjectName(u"lineEdit_2")
        self.lineEdit_2.setMaximumSize(QSize(80, 16777215))

        self.compensationRow.addWidget(self.lineEdit_2)

        self.rearAttenuationLabel = QLabel(self.deviceGroup)
        self.rearAttenuationLabel.setObjectName(u"rearAttenuationLabel")
        self.rearAttenuationLabel.setAlignment(Qt.AlignmentFlag.AlignLeft|Qt.AlignmentFlag.AlignVCenter)
        self.rearAttenuationLabel.setProperty(u"uiRole", u"muted")

        self.compensationRow.addWidget(self.rearAttenuationLabel)

        self.rearAttenuationEdit = QLineEdit(self.deviceGroup)
        self.rearAttenuationEdit.setObjectName(u"rearAttenuationEdit")
        self.rearAttenuationEdit.setMaximumSize(QSize(80, 16777215))

        self.compensationRow.addWidget(self.rearAttenuationEdit)


        self.deviceGrid.addLayout(self.compensationRow, 3, 0, 1, 3)


        self.controlPanels.addWidget(self.deviceGroup)

        self.testControlGroup = QGroupBox(self.centralwidget)
        self.testControlGroup.setObjectName(u"testControlGroup")
        self.testControlGrid = QGridLayout(self.testControlGroup)
        self.testControlGrid.setSpacing(8)
        self.testControlGrid.setObjectName(u"testControlGrid")
        self.testControlGrid.setContentsMargins(12, 12, 12, 12)
        self.testItemLabel = QLabel(self.testControlGroup)
        self.testItemLabel.setObjectName(u"testItemLabel")

        self.testControlGrid.addWidget(self.testItemLabel, 0, 0, 1, 1)

        self.comboBox = QComboBox(self.testControlGroup)
        self.comboBox.addItem("")
        self.comboBox.addItem("")
        self.comboBox.addItem("")
        self.comboBox.setObjectName(u"comboBox")
        self.comboBox.setMinimumSize(QSize(140, 0))

        self.testControlGrid.addWidget(self.comboBox, 0, 1, 1, 1)

        self.pushButton_2 = QPushButton(self.testControlGroup)
        self.pushButton_2.setObjectName(u"pushButton_2")
        self.pushButton_2.setAutoDefault(False)

        self.testControlGrid.addWidget(self.pushButton_2, 0, 2, 1, 1)

        self.pushButton_9 = QPushButton(self.testControlGroup)
        self.pushButton_9.setObjectName(u"pushButton_9")
        self.pushButton_9.setAutoDefault(False)

        self.testControlGrid.addWidget(self.pushButton_9, 0, 3, 1, 1)

        self.label_7 = QLabel(self.testControlGroup)
        self.label_7.setObjectName(u"label_7")

        self.testControlGrid.addWidget(self.label_7, 1, 0, 1, 1)

        self.delayLayout = QHBoxLayout()
        self.delayLayout.setSpacing(8)
        self.delayLayout.setObjectName(u"delayLayout")
        self.delayLayout.setContentsMargins(0, 0, 0, 0)
        self.DelayhorizontalSlider = QSlider(self.testControlGroup)
        self.DelayhorizontalSlider.setObjectName(u"DelayhorizontalSlider")
        self.DelayhorizontalSlider.setMinimum(0)
        self.DelayhorizontalSlider.setMaximum(500)
        self.DelayhorizontalSlider.setSingleStep(1)
        self.DelayhorizontalSlider.setPageStep(50)
        self.DelayhorizontalSlider.setOrientation(Qt.Orientation.Horizontal)

        self.delayLayout.addWidget(self.DelayhorizontalSlider)

        self.DelaylineEdit_3 = QLineEdit(self.testControlGroup)
        self.DelaylineEdit_3.setObjectName(u"DelaylineEdit_3")
        self.DelaylineEdit_3.setMaximumSize(QSize(72, 16777215))

        self.delayLayout.addWidget(self.DelaylineEdit_3)


        self.testControlGrid.addLayout(self.delayLayout, 1, 1, 1, 1)

        self.checkBox_2 = QCheckBox(self.testControlGroup)
        self.checkBox_2.setObjectName(u"checkBox_2")

        self.testControlGrid.addWidget(self.checkBox_2, 1, 2, 1, 1)

        self.checkBox = QCheckBox(self.testControlGroup)
        self.checkBox.setObjectName(u"checkBox")

        self.testControlGrid.addWidget(self.checkBox, 1, 3, 1, 1)

        self.runButtons = QHBoxLayout()
        self.runButtons.setSpacing(8)
        self.runButtons.setObjectName(u"runButtons")
        self.runButtons.setContentsMargins(0, 0, 0, 0)
        self.pushButton = QPushButton(self.testControlGroup)
        self.pushButton.setObjectName(u"pushButton")
        self.pushButton.setProperty(u"uiRole", u"primary")
        self.pushButton.setAutoDefault(False)

        self.runButtons.addWidget(self.pushButton)

        self.pushButton_3 = QPushButton(self.testControlGroup)
        self.pushButton_3.setObjectName(u"pushButton_3")
        self.pushButton_3.setAutoDefault(False)

        self.runButtons.addWidget(self.pushButton_3)

        self.pushButton_11 = QPushButton(self.testControlGroup)
        self.pushButton_11.setObjectName(u"pushButton_11")
        self.pushButton_11.setProperty(u"uiRole", u"danger")
        self.pushButton_11.setAutoDefault(False)

        self.runButtons.addWidget(self.pushButton_11)

        self.runButtons.setStretch(0, 2)
        self.runButtons.setStretch(1, 1)
        self.runButtons.setStretch(2, 1)

        self.testControlGrid.addLayout(self.runButtons, 3, 0, 1, 4)

        self.executionStatusRow = QHBoxLayout()
        self.executionStatusRow.setObjectName(u"executionStatusRow")
        self.currentTestLayout = QHBoxLayout()
        self.currentTestLayout.setSpacing(8)
        self.currentTestLayout.setObjectName(u"currentTestLayout")
        self.currentTestLayout.setContentsMargins(0, 0, 0, 0)
        self.label_4 = QLabel(self.testControlGroup)
        self.label_4.setObjectName(u"label_4")
        self.label_4.setProperty(u"uiRole", u"muted")

        self.currentTestLayout.addWidget(self.label_4)

        self.label_6 = QLabel(self.testControlGroup)
        self.label_6.setObjectName(u"label_6")
        self.label_6.setAutoFillBackground(False)
        self.label_6.setOpenExternalLinks(False)
        self.label_6.setProperty(u"uiRole", u"section")
        self.label_6.setWordWrap(True)

        self.currentTestLayout.addWidget(self.label_6)


        self.executionStatusRow.addLayout(self.currentTestLayout)

        self.statusPanel = QWidget(self.testControlGroup)
        self.statusPanel.setObjectName(u"statusPanel")
        self.statusPanel.setProperty(u"uiRole", u"toolbar")
        self.statusLayout = QHBoxLayout(self.statusPanel)
        self.statusLayout.setSpacing(8)
        self.statusLayout.setObjectName(u"statusLayout")
        self.statusLayout.setContentsMargins(8, 8, 8, 8)
        self.label_3 = QLabel(self.statusPanel)
        self.label_3.setObjectName(u"label_3")
        self.label_3.setLineWidth(1)
        self.label_3.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.label_3.setMargin(0)
        self.label_3.setMaximumSize(QSize(24, 32))

        self.statusLayout.addWidget(self.label_3)

        self.statusText = QLabel(self.statusPanel)
        self.statusText.setObjectName(u"statusText")
        self.statusText.setProperty(u"uiRole", u"section")

        self.statusLayout.addWidget(self.statusText)


        self.executionStatusRow.addWidget(self.statusPanel)


        self.testControlGrid.addLayout(self.executionStatusRow, 2, 0, 1, 4)


        self.controlPanels.addWidget(self.testControlGroup)

        self.controlPanels.setStretch(0, 2)
        self.controlPanels.setStretch(1, 3)

        self.workspaceLayout.addLayout(self.controlPanels)

        self.resultsPanel = QWidget(self.centralwidget)
        self.resultsPanel.setObjectName(u"resultsPanel")
        self.resultsPanel.setProperty(u"uiRole", u"panel")
        self.resultsLayout = QVBoxLayout(self.resultsPanel)
        self.resultsLayout.setSpacing(8)
        self.resultsLayout.setObjectName(u"resultsLayout")
        self.resultsLayout.setContentsMargins(12, 12, 12, 12)
        self.resultsHeader = QHBoxLayout()
        self.resultsHeader.setSpacing(8)
        self.resultsHeader.setObjectName(u"resultsHeader")
        self.resultsHeader.setContentsMargins(0, 0, 0, 0)
        self.resultsTitle = QLabel(self.resultsPanel)
        self.resultsTitle.setObjectName(u"resultsTitle")
        self.resultsTitle.setProperty(u"uiRole", u"section")

        self.resultsHeader.addWidget(self.resultsTitle)

        self.resultsHint = QLabel(self.resultsPanel)
        self.resultsHint.setObjectName(u"resultsHint")
        self.resultsHint.setProperty(u"uiRole", u"muted")

        self.resultsHeader.addWidget(self.resultsHint)

        self.resultsHeaderSpacer = QSpacerItem(20, 0, QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)

        self.resultsHeader.addItem(self.resultsHeaderSpacer)

        self.getCurve = QPushButton(self.resultsPanel)
        self.getCurve.setObjectName(u"getCurve")
        self.getCurve.setAutoDefault(False)

        self.resultsHeader.addWidget(self.getCurve)

        self.pushButton_13 = QPushButton(self.resultsPanel)
        self.pushButton_13.setObjectName(u"pushButton_13")
        self.pushButton_13.setAutoDefault(False)

        self.resultsHeader.addWidget(self.pushButton_13)


        self.resultsLayout.addLayout(self.resultsHeader)

        self.resultContent = QHBoxLayout()
        self.resultContent.setSpacing(8)
        self.resultContent.setObjectName(u"resultContent")
        self.resultContent.setContentsMargins(0, 0, 0, 0)
        self.tableWidget = QTableWidget(self.resultsPanel)
        self.tableWidget.setObjectName(u"tableWidget")
        self.tableWidget.setContextMenuPolicy(Qt.ContextMenuPolicy.ActionsContextMenu)
        self.tableWidget.setFrameShadow(QFrame.Shadow.Sunken)
        self.tableWidget.setLineWidth(1)
        self.tableWidget.setMidLineWidth(0)
        self.tableWidget.setAlternatingRowColors(True)
        self.tableWidget.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.tableWidget.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectItems)
        self.tableWidget.setGridStyle(Qt.PenStyle.SolidLine)
        self.tableWidget.setSortingEnabled(False)
        self.tableWidget.setSupportedDragActions(Qt.DropAction.CopyAction|Qt.DropAction.MoveAction)
        self.tableWidget.horizontalHeader().setMinimumSectionSize(90)
        self.tableWidget.horizontalHeader().setDefaultSectionSize(90)

        self.resultContent.addWidget(self.tableWidget)

        self.resultContent.setStretch(0, 1)

        self.resultsLayout.addLayout(self.resultContent)

        self.quickPanel = QWidget(self.resultsPanel)
        self.quickPanel.setObjectName(u"quickPanel")
        self.quickLayout = QHBoxLayout(self.quickPanel)
        self.quickLayout.setSpacing(8)
        self.quickLayout.setObjectName(u"quickLayout")
        self.quickLayout.setContentsMargins(0, 0, 0, 0)
        self.quickTestTitle = QLabel(self.quickPanel)
        self.quickTestTitle.setObjectName(u"quickTestTitle")
        self.quickTestTitle.setProperty(u"uiRole", u"section")

        self.quickLayout.addWidget(self.quickTestTitle)

        self.pushButton_4 = QPushButton(self.quickPanel)
        self.pushButton_4.setObjectName(u"pushButton_4")
        self.pushButton_4.setProperty(u"uiRole", u"accent")
        self.pushButton_4.setAutoDefault(False)

        self.quickLayout.addWidget(self.pushButton_4)

        self.pushButton_5 = QPushButton(self.quickPanel)
        self.pushButton_5.setObjectName(u"pushButton_5")
        self.pushButton_5.setProperty(u"uiRole", u"accent")
        self.pushButton_5.setAutoDefault(False)

        self.quickLayout.addWidget(self.pushButton_5)

        self.pushButton_6 = QPushButton(self.quickPanel)
        self.pushButton_6.setObjectName(u"pushButton_6")
        self.pushButton_6.setProperty(u"uiRole", u"accent")
        self.pushButton_6.setAutoDefault(False)

        self.quickLayout.addWidget(self.pushButton_6)

        self.pushButton_7 = QPushButton(self.quickPanel)
        self.pushButton_7.setObjectName(u"pushButton_7")
        self.pushButton_7.setProperty(u"uiRole", u"accent")
        self.pushButton_7.setAutoDefault(False)

        self.quickLayout.addWidget(self.pushButton_7)

        self.pushButton_8 = QPushButton(self.quickPanel)
        self.pushButton_8.setObjectName(u"pushButton_8")
        self.pushButton_8.setProperty(u"uiRole", u"accent")
        self.pushButton_8.setAutoDefault(False)

        self.quickLayout.addWidget(self.pushButton_8)


        self.resultsLayout.addWidget(self.quickPanel)

        self.resultsLayout.setStretch(1, 1)

        self.workspaceLayout.addWidget(self.resultsPanel)

        self.workspaceLayout.setStretch(1, 1)
        MainWindow.setCentralWidget(self.centralwidget)
        self.menubar = QMenuBar(MainWindow)
        self.menubar.setObjectName(u"menubar")
        self.menubar.setGeometry(QRect(0, 0, 783, 33))
        self.menubar.setAutoFillBackground(True)
        self.menubar.setStyleSheet(u"")
        self.menu = QMenu(self.menubar)
        self.menu.setObjectName(u"menu")
        self.menu_2 = QMenu(self.menubar)
        self.menu_2.setObjectName(u"menu_2")
        self.menuWindow = QMenu(self.menubar)
        self.menuWindow.setObjectName(u"menuWindow")
        MainWindow.setMenuBar(self.menubar)
        self.statusbar = QStatusBar(MainWindow)
        self.statusbar.setObjectName(u"statusbar")
        MainWindow.setStatusBar(self.statusbar)

        self.menubar.addAction(self.menu.menuAction())
        self.menubar.addAction(self.menu_2.menuAction())
        self.menubar.addAction(self.menuWindow.menuAction())
        self.menu.addAction(self.actiondaoru)
        self.menu.addAction(self.actionExportConfig)
        self.menu.addAction(self.actionExportAllConfigs)
        self.menu.addSeparator()
        self.menu.addAction(self.actionNewConfig)
        self.menu.addAction(self.actionEditConfig)
        self.menu.addSeparator()
        self.menu.addAction(self.actionManageProjects)
        self.menu.addAction(self.actionManageMethods)
        self.menu.addSeparator()
        self.menu.addAction(self.actionExportResults)
        self.menu.addAction(self.actionExportHistory)
        self.menuWindow.addAction(self.actionSerialWindow)
        self.menuWindow.addAction(self.actionShortcutWindow)
        self.menuWindow.addAction(self.actionButtonResult)
        self.menuWindow.addAction(self.actionResultCurveWindow)

        self.retranslateUi(MainWindow)
        self.pushButton_10.released.connect(MainWindow.slot1)
        self.pushButton_9.released.connect(MainWindow.slot2)

        QMetaObject.connectSlotsByName(MainWindow)
    # setupUi

    def retranslateUi(self, MainWindow):
        MainWindow.setWindowTitle(QCoreApplication.translate("MainWindow", u"\u5c04\u9891\u81ea\u52a8\u5316\u6d4b\u8bd5", None))
        self.actiondaoru1.setText(QCoreApplication.translate("MainWindow", u"daoru1", None))
        self.actiondaoru.setText(QCoreApplication.translate("MainWindow", u"\u5bfc\u5165\u9879\u76ee\u914d\u7f6e...", None))
#if QT_CONFIG(tooltip)
        self.actiondaoru.setToolTip(QCoreApplication.translate("MainWindow", u"\u5c06\u5916\u90e8 YAML \u4e2d\u7684\u9879\u76ee\u5408\u5e76\u5230\u672c\u673a\u56fa\u5b9a\u7684 projects.yaml\uff0c\u4e0d\u6539\u52a8\u5bfc\u5165\u6e90\u6587\u4ef6", None))
#endif // QT_CONFIG(tooltip)
        self.actionproj.setText(QCoreApplication.translate("MainWindow", u"\u9009\u62e9\u9879\u76ee", None))
        self.actionEditConfig.setText(QCoreApplication.translate("MainWindow", u"\u7f16\u8f91\u5f53\u524d\u9879\u76ee\u914d\u7f6e...", None))
#if QT_CONFIG(tooltip)
        self.actionEditConfig.setToolTip(QCoreApplication.translate("MainWindow", u"\u4fee\u6539\u5f53\u524d\u9879\u76ee\uff0c\u6821\u9a8c\u5e76\u4fdd\u5b58\u540e\u5199\u5165\u672c\u673a\u9879\u76ee\u5e93 projects.yaml", None))
#endif // QT_CONFIG(tooltip)
        self.actionNewConfig.setText(QCoreApplication.translate("MainWindow", u"\u65b0\u5efa\u9879\u76ee\u914d\u7f6e...", None))
#if QT_CONFIG(tooltip)
        self.actionNewConfig.setToolTip(QCoreApplication.translate("MainWindow", u"\u4ee5\u5f53\u524d\u9879\u76ee\u4e3a\u6a21\u677f\uff0c\u5728\u672c\u673a\u9879\u76ee\u5e93 projects.yaml \u4e2d\u65b0\u589e\u4e00\u4e2a\u9879\u76ee", None))
#endif // QT_CONFIG(tooltip)
        self.actionExportConfig.setText(QCoreApplication.translate("MainWindow", u"\u5bfc\u51fa\u5f53\u524d\u9879\u76ee\u914d\u7f6e...", None))
#if QT_CONFIG(tooltip)
        self.actionExportConfig.setToolTip(QCoreApplication.translate("MainWindow", u"\u5bfc\u51fa\u5f53\u524d\u9879\u76ee\u53ca\u5b8c\u6574\u6d41\u7a0b\u5feb\u7167\uff0c\u4e0d\u6539\u53d8\u5f53\u524d\u6587\u4ef6\u548c\u65b9\u6cd5\u5e93", None))
#endif // QT_CONFIG(tooltip)
        self.actionExportAllConfigs.setText(QCoreApplication.translate("MainWindow", u"\u5bfc\u51fa\u5168\u90e8\u9879\u76ee\u914d\u7f6e...", None))
#if QT_CONFIG(tooltip)
        self.actionExportAllConfigs.setToolTip(QCoreApplication.translate("MainWindow", u"\u5c06\u672c\u673a\u9879\u76ee\u5e93\u4e2d\u7684\u5168\u90e8\u9879\u76ee\u5bfc\u51fa\u4e3a\u4e00\u4e2a YAML \u526f\u672c", None))
#endif // QT_CONFIG(tooltip)
        self.actionManageProjects.setText(QCoreApplication.translate("MainWindow", u"\u7ba1\u7406\u9879\u76ee\u914d\u7f6e...", None))
        self.actionManageMethods.setText(QCoreApplication.translate("MainWindow", u"\u7ba1\u7406\u81ea\u5b9a\u4e49\u65b9\u6cd5...", None))
        self.actionExportResults.setText(QCoreApplication.translate("MainWindow", u"\u5bfc\u51fa\u6d4b\u8bd5\u7ed3\u679c...", None))
#if QT_CONFIG(tooltip)
        self.actionExportResults.setToolTip(QCoreApplication.translate("MainWindow", u"\u5bfc\u51fa\u5f53\u524d\u9879\u76ee\u5b8c\u6574\u7ed3\u679c\u8868\u4e3a CSV", None))
#endif // QT_CONFIG(tooltip)
        self.actionExportHistory.setText(QCoreApplication.translate("MainWindow", u"\u5bfc\u51fa\u6d4b\u8bd5\u5386\u53f2...", None))
        self.actionSerialWindow.setText(QCoreApplication.translate("MainWindow", u"\u4e32\u53e3\u7a97\u53e3", None))
        self.actionShortcutWindow.setText(QCoreApplication.translate("MainWindow", u"\u5feb\u6377\u952e\u7a97\u53e3", None))
#if QT_CONFIG(shortcut)
        self.actionShortcutWindow.setShortcut(QCoreApplication.translate("MainWindow", u"Ctrl+H", None))
#endif // QT_CONFIG(shortcut)
        self.actionTestSelectedCell.setText(QCoreApplication.translate("MainWindow", u"\u6d4b\u8bd5\u9009\u4e2d\u5355\u5143\u683c", None))
#if QT_CONFIG(tooltip)
        self.actionTestSelectedCell.setToolTip(QCoreApplication.translate("MainWindow", u"\u6309\u5f53\u524d\u9009\u4e2d\u5355\u5143\u683c\u7684 PN \u7ba1\u53f7\u6267\u884c\u8be5\u5217\u6240\u5c5e\u6d4b\u8bd5\u9879\uff1b\u591a\u7ed3\u679c\u6d4b\u8bd5\u9879\u4f1a\u66f4\u65b0\u5bf9\u5e94\u7684\u5168\u90e8\u7ed3\u679c\u5217\u3002", None))
#endif // QT_CONFIG(tooltip)
        self.actionButtonResult.setText(QCoreApplication.translate("MainWindow", u"\u6700\u8fd1\u6309\u94ae\u7ed3\u679c...", None))
#if QT_CONFIG(tooltip)
        self.actionButtonResult.setToolTip(QCoreApplication.translate("MainWindow", u"\u67e5\u770b\u6700\u8fd1\u4e00\u6b21\u6309\u94ae\u6267\u884c\u7684\u66f2\u7ebf\u3001\u5bfc\u51fa\u6587\u4ef6\u548c\u6d41\u7a0b\u65e5\u5fd7", None))
#endif // QT_CONFIG(tooltip)
        self.actionResultCurveWindow.setText(QCoreApplication.translate("MainWindow", u"\u6d4b\u8bd5\u7ed3\u679c\u66f2\u7ebf...", None))
#if QT_CONFIG(tooltip)
        self.actionResultCurveWindow.setToolTip(QCoreApplication.translate("MainWindow", u"\u91cd\u65b0\u6253\u5f00\u6700\u8fd1\u751f\u6210\u7684\u9009\u533a\u6d4b\u8bd5\u7ed3\u679c\u66f2\u7ebf", None))
#endif // QT_CONFIG(tooltip)
        self.deviceGroup.setTitle(QCoreApplication.translate("MainWindow", u"\u8bbe\u5907\u4e0e\u6837\u54c1", None))
        self.label.setText(QCoreApplication.translate("MainWindow", u"PN", None))
        self.label_5.setText(QCoreApplication.translate("MainWindow", u"\u9009\u62e9\u4e32\u53e3\uff1a", None))
        self.comboBox_2.setItemText(0, QCoreApplication.translate("MainWindow", u"com1", None))
        self.comboBox_2.setItemText(1, QCoreApplication.translate("MainWindow", u"com12", None))

        self.comboBox_3.setItemText(0, QCoreApplication.translate("MainWindow", u"9600 bps", None))
        self.comboBox_3.setItemText(1, QCoreApplication.translate("MainWindow", u"19200 bps", None))
        self.comboBox_3.setItemText(2, QCoreApplication.translate("MainWindow", u"38400 bps", None))
        self.comboBox_3.setItemText(3, QCoreApplication.translate("MainWindow", u"57600 bps", None))
        self.comboBox_3.setItemText(4, QCoreApplication.translate("MainWindow", u"115200 bps", None))
        self.comboBox_3.setItemText(5, QCoreApplication.translate("MainWindow", u"230400 bps", None))
        self.comboBox_3.setItemText(6, QCoreApplication.translate("MainWindow", u"460800 bps", None))
        self.comboBox_3.setItemText(7, QCoreApplication.translate("MainWindow", u"921600 bps", None))

        self.pushButton_12.setText(QCoreApplication.translate("MainWindow", u"\u6253\u5f00\u4e32\u53e3", None))
        self.pushButton_10.setText(QCoreApplication.translate("MainWindow", u"\u4eea\u5668\u8fde\u63a5", None))
        self.label_2.setText(QCoreApplication.translate("MainWindow", u"\u524d\u7ea7\uff08dB\uff09", None))
        self.rearAttenuationLabel.setText(QCoreApplication.translate("MainWindow", u"\u540e\u7ea7\uff08dB\uff09", None))
        self.rearAttenuationEdit.setText(QCoreApplication.translate("MainWindow", u"0", None))
        self.testControlGroup.setTitle(QCoreApplication.translate("MainWindow", u"\u6d4b\u8bd5\u63a7\u5236", None))
        self.testItemLabel.setText(QCoreApplication.translate("MainWindow", u"\u6d4b\u8bd5\u9879", None))
        self.comboBox.setItemText(0, QCoreApplication.translate("MainWindow", u"\u65b0\u5efa\u9879\u76ee", None))
        self.comboBox.setItemText(1, QCoreApplication.translate("MainWindow", u"\u65b0\u5efa\u9879\u76ee", None))
        self.comboBox.setItemText(2, QCoreApplication.translate("MainWindow", u"\u65b0\u5efa\u9879\u76ee", None))

        self.pushButton_2.setText(QCoreApplication.translate("MainWindow", u"\u5355\u72ec\u6d4b\u8bd5", None))
        self.pushButton_9.setText(QCoreApplication.translate("MainWindow", u"\u9009\u62e9\u53c2\u6570", None))
        self.label_7.setText(QCoreApplication.translate("MainWindow", u"\u5ef6\u65f6\uff08s\uff09", None))
#if QT_CONFIG(tooltip)
        self.DelayhorizontalSlider.setToolTip(QCoreApplication.translate("MainWindow", u"\u989d\u5916\u6d4b\u91cf\u7a33\u5b9a\u7b49\u5f85\uff1a0.00\uff5e5.00 \u79d2\uff0c\u6bcf\u683c 0.01 \u79d2", None))
#endif // QT_CONFIG(tooltip)
#if QT_CONFIG(tooltip)
        self.DelaylineEdit_3.setToolTip(QCoreApplication.translate("MainWindow", u"\u8f93\u5165 0.00\uff5e5.00 \u79d2\uff0c\u7cbe\u5ea6 0.01 \u79d2", None))
#endif // QT_CONFIG(tooltip)
        self.DelaylineEdit_3.setText(QCoreApplication.translate("MainWindow", u"0.00", None))
        self.checkBox_2.setText(QCoreApplication.translate("MainWindow", u"\u5168\u901f\u8fd0\u884c", None))
        self.checkBox.setText(QCoreApplication.translate("MainWindow", u"PN\u81ea\u589e", None))
        self.pushButton.setText(QCoreApplication.translate("MainWindow", u"\u5f00\u59cb\u6d4b\u8bd5", None))
        self.pushButton_3.setText(QCoreApplication.translate("MainWindow", u"\u4e0b\u4e00\u53c2\u6570", None))
        self.pushButton_11.setText(QCoreApplication.translate("MainWindow", u"\u505c\u6b62\u6d4b\u8bd5", None))
        self.label_4.setText(QCoreApplication.translate("MainWindow", u"\u5f53\u524d\u6d4b\u8bd5\uff1a", None))
        self.label_6.setText(QCoreApplication.translate("MainWindow", u"TestPrj", None))
        self.label_3.setText(QCoreApplication.translate("MainWindow", u"\u25cf", None))
        self.label_3.setStyleSheet(QCoreApplication.translate("MainWindow", u"font-size: 18px;", None))
        self.statusText.setText(QCoreApplication.translate("MainWindow", u"\u5f85\u673a", None))
        self.resultsTitle.setText(QCoreApplication.translate("MainWindow", u"\u6d4b\u8bd5\u7ed3\u679c", None))
        self.resultsHint.setText(QCoreApplication.translate("MainWindow", u"\u53cc\u51fb\u7f16\u8f91\u7ed3\u679c \u00b7 Shift+\u9f20\u6807\u5de6\u952e\u53cc\u51fb\u6d41\u7a0b\u7ed3\u679c\u67e5\u770b\u65e5\u5fd7", None))
#if QT_CONFIG(tooltip)
        self.getCurve.setToolTip(QCoreApplication.translate("MainWindow", u"\u9009\u4e2d\u7ed3\u679c\u5355\u5143\u683c\u540e\u751f\u6210\u66f2\u7ebf\uff0c\u652f\u6301\u591a\u4e2a PN \u5bf9\u6bd4\u3001\u63d2\u503c\u548c\u5e73\u6ed1\u62df\u5408\uff1b\u6309 Ctrl \u53ef\u591a\u9009", None))
#endif // QT_CONFIG(tooltip)
        self.getCurve.setText(QCoreApplication.translate("MainWindow", u"\u751f\u6210\u66f2\u7ebf", None))
        self.pushButton_13.setText(QCoreApplication.translate("MainWindow", u"\u5bfc\u51fa\u7ed3\u679c", None))
        self.quickTestTitle.setText(QCoreApplication.translate("MainWindow", u"\u72ec\u7acb\u6d4b\u8bd5", None))
        self.pushButton_4.setText(QCoreApplication.translate("MainWindow", u"B1", None))
        self.pushButton_5.setText(QCoreApplication.translate("MainWindow", u"B2", None))
        self.pushButton_6.setText(QCoreApplication.translate("MainWindow", u"B3", None))
        self.pushButton_7.setText(QCoreApplication.translate("MainWindow", u"B4", None))
        self.pushButton_8.setText(QCoreApplication.translate("MainWindow", u"B5", None))
        self.menu.setTitle(QCoreApplication.translate("MainWindow", u"\u6587\u4ef6", None))
        self.menu_2.setTitle(QCoreApplication.translate("MainWindow", u"\u9009\u62e9\u9879\u76ee", None))
        self.menuWindow.setTitle(QCoreApplication.translate("MainWindow", u"\u7a97\u53e3", None))
    # retranslateUi

