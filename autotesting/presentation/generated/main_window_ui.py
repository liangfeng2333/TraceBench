# -*- coding: utf-8 -*-

################################################################################
## Form generated from reading UI file 'main_window.ui'
##
## Created by: Qt User Interface Compiler version 6.11.1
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
    QFrame, QGridLayout, QHBoxLayout, QHeaderView,
    QLabel, QLineEdit, QMainWindow, QMenu,
    QMenuBar, QPushButton, QSizePolicy, QSlider,
    QSpacerItem, QStatusBar, QTableWidget, QTableWidgetItem,
    QVBoxLayout, QWidget)

class Ui_MainWindow(object):
    def setupUi(self, MainWindow):
        if not MainWindow.objectName():
            MainWindow.setObjectName(u"MainWindow")
        MainWindow.resize(783, 643)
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
        self.centralwidget.setMinimumSize(QSize(700, 590))
        self.centralwidget.setAutoFillBackground(False)
        self.centralwidget.setStyleSheet(u"")
        self.gridLayout_2 = QGridLayout(self.centralwidget)
        self.gridLayout_2.setObjectName(u"gridLayout_2")
        self.gridLayout_2.setContentsMargins(-1, 0, -1, -1)
        self.line_5 = QFrame(self.centralwidget)
        self.line_5.setObjectName(u"line_5")
        self.line_5.setFrameShape(QFrame.Shape.HLine)
        self.line_5.setFrameShadow(QFrame.Shadow.Sunken)

        self.gridLayout_2.addWidget(self.line_5, 0, 0, 1, 1)

        self.verticalLayout_2 = QVBoxLayout()
        self.verticalLayout_2.setObjectName(u"verticalLayout_2")
        self.widget_2 = QWidget(self.centralwidget)
        self.widget_2.setObjectName(u"widget_2")
        sizePolicy = QSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Minimum)
        sizePolicy.setHorizontalStretch(0)
        sizePolicy.setVerticalStretch(0)
        sizePolicy.setHeightForWidth(self.widget_2.sizePolicy().hasHeightForWidth())
        self.widget_2.setSizePolicy(sizePolicy)
        self.horizontalLayout = QHBoxLayout(self.widget_2)
        self.horizontalLayout.setObjectName(u"horizontalLayout")
        self.horizontalLayout.setContentsMargins(-1, 0, -1, 0)
        self.widget_3 = QWidget(self.widget_2)
        self.widget_3.setObjectName(u"widget_3")
        self.widget_3.setMaximumSize(QSize(300, 16777215))
        self.verticalLayout_9 = QVBoxLayout(self.widget_3)
        self.verticalLayout_9.setObjectName(u"verticalLayout_9")
        self.verticalLayout = QVBoxLayout()
        self.verticalLayout.setObjectName(u"verticalLayout")
        self.horizontalLayout_5 = QHBoxLayout()
        self.horizontalLayout_5.setObjectName(u"horizontalLayout_5")
        self.label_5 = QLabel(self.widget_3)
        self.label_5.setObjectName(u"label_5")

        self.horizontalLayout_5.addWidget(self.label_5)

        self.comboBox_3 = QComboBox(self.widget_3)
        self.comboBox_3.addItem("")
        self.comboBox_3.addItem("")
        self.comboBox_3.addItem("")
        self.comboBox_3.addItem("")
        self.comboBox_3.addItem("")
        self.comboBox_3.addItem("")
        self.comboBox_3.addItem("")
        self.comboBox_3.addItem("")
        self.comboBox_3.setObjectName(u"comboBox_3")

        self.horizontalLayout_5.addWidget(self.comboBox_3)

        self.comboBox_2 = QComboBox(self.widget_3)
        self.comboBox_2.addItem("")
        self.comboBox_2.addItem("")
        self.comboBox_2.setObjectName(u"comboBox_2")

        self.horizontalLayout_5.addWidget(self.comboBox_2)


        self.verticalLayout.addLayout(self.horizontalLayout_5)

        self.horizontalLayout_4 = QHBoxLayout()
        self.horizontalLayout_4.setObjectName(u"horizontalLayout_4")
        self.pushButton_12 = QPushButton(self.widget_3)
        self.pushButton_12.setObjectName(u"pushButton_12")

        self.horizontalLayout_4.addWidget(self.pushButton_12)


        self.verticalLayout.addLayout(self.horizontalLayout_4)


        self.verticalLayout_9.addLayout(self.verticalLayout)

        self.horizontalLayout_3 = QHBoxLayout()
        self.horizontalLayout_3.setObjectName(u"horizontalLayout_3")
        self.label = QLabel(self.widget_3)
        self.label.setObjectName(u"label")
        self.label.setMaximumSize(QSize(300, 16777215))
        self.label.setBaseSize(QSize(0, 0))
        self.label.setStyleSheet(u"")

        self.horizontalLayout_3.addWidget(self.label)

        self.lineEdit = QLineEdit(self.widget_3)
        self.lineEdit.setObjectName(u"lineEdit")
        self.lineEdit.setMaximumSize(QSize(300, 16777215))

        self.horizontalLayout_3.addWidget(self.lineEdit)


        self.verticalLayout_9.addLayout(self.horizontalLayout_3)


        self.horizontalLayout.addWidget(self.widget_3)

        self.horizontalSpacer = QSpacerItem(40, 20, QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)

        self.horizontalLayout.addItem(self.horizontalSpacer)

        self.line_4 = QFrame(self.widget_2)
        self.line_4.setObjectName(u"line_4")
        self.line_4.setFrameShape(QFrame.Shape.VLine)
        self.line_4.setFrameShadow(QFrame.Shadow.Sunken)

        self.horizontalLayout.addWidget(self.line_4)

        self.horizontalSpacer_2 = QSpacerItem(40, 20, QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)

        self.horizontalLayout.addItem(self.horizontalSpacer_2)

        self.widget = QWidget(self.widget_2)
        self.widget.setObjectName(u"widget")
        sizePolicy1 = QSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Preferred)
        sizePolicy1.setHorizontalStretch(0)
        sizePolicy1.setVerticalStretch(0)
        sizePolicy1.setHeightForWidth(self.widget.sizePolicy().hasHeightForWidth())
        self.widget.setSizePolicy(sizePolicy1)
        self.verticalLayout_10 = QVBoxLayout(self.widget)
        self.verticalLayout_10.setObjectName(u"verticalLayout_10")
        self.horizontalLayout_8 = QHBoxLayout()
        self.horizontalLayout_8.setObjectName(u"horizontalLayout_8")
        self.label_7 = QLabel(self.widget)
        self.label_7.setObjectName(u"label_7")

        self.horizontalLayout_8.addWidget(self.label_7)

        self.DelayhorizontalSlider = QSlider(self.widget)
        self.DelayhorizontalSlider.setObjectName(u"DelayhorizontalSlider")
        self.DelayhorizontalSlider.setMinimum(0)
        self.DelayhorizontalSlider.setMaximum(500)
        self.DelayhorizontalSlider.setSingleStep(1)
        self.DelayhorizontalSlider.setPageStep(50)
        self.DelayhorizontalSlider.setOrientation(Qt.Orientation.Horizontal)

        self.horizontalLayout_8.addWidget(self.DelayhorizontalSlider)

        self.DelaylineEdit_3 = QLineEdit(self.widget)
        self.DelaylineEdit_3.setObjectName(u"DelaylineEdit_3")
        sizePolicy2 = QSizePolicy(QSizePolicy.Policy.MinimumExpanding, QSizePolicy.Policy.Fixed)
        sizePolicy2.setHorizontalStretch(0)
        sizePolicy2.setVerticalStretch(0)
        sizePolicy2.setHeightForWidth(self.DelaylineEdit_3.sizePolicy().hasHeightForWidth())
        self.DelaylineEdit_3.setSizePolicy(sizePolicy2)
        self.DelaylineEdit_3.setMaximumSize(QSize(80, 16777215))

        self.horizontalLayout_8.addWidget(self.DelaylineEdit_3)


        self.verticalLayout_10.addLayout(self.horizontalLayout_8)

        self.horizontalLayout_7 = QHBoxLayout()
        self.horizontalLayout_7.setObjectName(u"horizontalLayout_7")
        self.verticalLayout_3 = QVBoxLayout()
        self.verticalLayout_3.setObjectName(u"verticalLayout_3")
        self.checkBox_2 = QCheckBox(self.widget)
        self.checkBox_2.setObjectName(u"checkBox_2")

        self.verticalLayout_3.addWidget(self.checkBox_2)

        self.checkBox = QCheckBox(self.widget)
        self.checkBox.setObjectName(u"checkBox")

        self.verticalLayout_3.addWidget(self.checkBox)


        self.horizontalLayout_7.addLayout(self.verticalLayout_3)

        self.verticalLayout_4 = QVBoxLayout()
        self.verticalLayout_4.setObjectName(u"verticalLayout_4")
        self.pushButton_10 = QPushButton(self.widget)
        self.pushButton_10.setObjectName(u"pushButton_10")
        sizePolicy1.setHeightForWidth(self.pushButton_10.sizePolicy().hasHeightForWidth())
        self.pushButton_10.setSizePolicy(sizePolicy1)

        self.verticalLayout_4.addWidget(self.pushButton_10)

        self.pushButton_9 = QPushButton(self.widget)
        self.pushButton_9.setObjectName(u"pushButton_9")
        sizePolicy1.setHeightForWidth(self.pushButton_9.sizePolicy().hasHeightForWidth())
        self.pushButton_9.setSizePolicy(sizePolicy1)

        self.verticalLayout_4.addWidget(self.pushButton_9)


        self.horizontalLayout_7.addLayout(self.verticalLayout_4)


        self.verticalLayout_10.addLayout(self.horizontalLayout_7)

        self.horizontalLayout_6 = QHBoxLayout()
        self.horizontalLayout_6.setObjectName(u"horizontalLayout_6")
        self.pushButton_2 = QPushButton(self.widget)
        self.pushButton_2.setObjectName(u"pushButton_2")

        self.horizontalLayout_6.addWidget(self.pushButton_2)

        self.comboBox = QComboBox(self.widget)
        self.comboBox.addItem("")
        self.comboBox.addItem("")
        self.comboBox.addItem("")
        self.comboBox.setObjectName(u"comboBox")
        sizePolicy2.setHeightForWidth(self.comboBox.sizePolicy().hasHeightForWidth())
        self.comboBox.setSizePolicy(sizePolicy2)
        self.comboBox.setMaximumSize(QSize(150, 16777215))

        self.horizontalLayout_6.addWidget(self.comboBox)


        self.verticalLayout_10.addLayout(self.horizontalLayout_6)

        self.horizontalLayout_2 = QHBoxLayout()
        self.horizontalLayout_2.setObjectName(u"horizontalLayout_2")
        self.pushButton = QPushButton(self.widget)
        self.pushButton.setObjectName(u"pushButton")
        sizePolicy3 = QSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        sizePolicy3.setHorizontalStretch(0)
        sizePolicy3.setVerticalStretch(0)
        sizePolicy3.setHeightForWidth(self.pushButton.sizePolicy().hasHeightForWidth())
        self.pushButton.setSizePolicy(sizePolicy3)

        self.horizontalLayout_2.addWidget(self.pushButton)

        self.pushButton_3 = QPushButton(self.widget)
        self.pushButton_3.setObjectName(u"pushButton_3")
        sizePolicy3.setHeightForWidth(self.pushButton_3.sizePolicy().hasHeightForWidth())
        self.pushButton_3.setSizePolicy(sizePolicy3)

        self.horizontalLayout_2.addWidget(self.pushButton_3)

        self.pushButton_11 = QPushButton(self.widget)
        self.pushButton_11.setObjectName(u"pushButton_11")
        sizePolicy3.setHeightForWidth(self.pushButton_11.sizePolicy().hasHeightForWidth())
        self.pushButton_11.setSizePolicy(sizePolicy3)

        self.horizontalLayout_2.addWidget(self.pushButton_11)


        self.verticalLayout_10.addLayout(self.horizontalLayout_2)


        self.horizontalLayout.addWidget(self.widget)

        self.horizontalSpacer_3 = QSpacerItem(40, 20, QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)

        self.horizontalLayout.addItem(self.horizontalSpacer_3)

        self.line_3 = QFrame(self.widget_2)
        self.line_3.setObjectName(u"line_3")
        self.line_3.setFrameShape(QFrame.Shape.VLine)
        self.line_3.setFrameShadow(QFrame.Shadow.Sunken)

        self.horizontalLayout.addWidget(self.line_3)

        self.horizontalSpacer_4 = QSpacerItem(40, 20, QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)

        self.horizontalLayout.addItem(self.horizontalSpacer_4)

        self.widget_5 = QWidget(self.widget_2)
        self.widget_5.setObjectName(u"widget_5")
        self.verticalLayout_8 = QVBoxLayout(self.widget_5)
        self.verticalLayout_8.setObjectName(u"verticalLayout_8")
        self.label_4 = QLabel(self.widget_5)
        self.label_4.setObjectName(u"label_4")

        self.verticalLayout_8.addWidget(self.label_4)

        self.label_6 = QLabel(self.widget_5)
        self.label_6.setObjectName(u"label_6")
        font = QFont()
        font.setBold(True)
        self.label_6.setFont(font)
        self.label_6.setAutoFillBackground(False)
        self.label_6.setStyleSheet(u"color: rgb(0, 170, 0);")
        self.label_6.setWordWrap(False)
        self.label_6.setOpenExternalLinks(False)

        self.verticalLayout_8.addWidget(self.label_6)


        self.horizontalLayout.addWidget(self.widget_5)

        self.label_3 = QLabel(self.widget_2)
        self.label_3.setObjectName(u"label_3")
        sizePolicy4 = QSizePolicy(QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Minimum)
        sizePolicy4.setHorizontalStretch(0)
        sizePolicy4.setVerticalStretch(0)
        sizePolicy4.setHeightForWidth(self.label_3.sizePolicy().hasHeightForWidth())
        self.label_3.setSizePolicy(sizePolicy4)
        font1 = QFont()
        font1.setPointSize(64)
        font1.setBold(False)
        font1.setUnderline(False)
        font1.setStrikeOut(False)
        self.label_3.setFont(font1)
        self.label_3.setStyleSheet(u"color: rgb(255, 0, 0);")
        self.label_3.setLineWidth(1)
        self.label_3.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.label_3.setMargin(0)

        self.horizontalLayout.addWidget(self.label_3)


        self.verticalLayout_2.addWidget(self.widget_2)

        self.line = QFrame(self.centralwidget)
        self.line.setObjectName(u"line")
        self.line.setFrameShape(QFrame.Shape.HLine)
        self.line.setFrameShadow(QFrame.Shadow.Sunken)

        self.verticalLayout_2.addWidget(self.line)

        self.tableW = QWidget(self.centralwidget)
        self.tableW.setObjectName(u"tableW")
        self.tableW.setMinimumSize(QSize(0, 0))
        self.gridLayout = QGridLayout(self.tableW)
        self.gridLayout.setObjectName(u"gridLayout")
        self.line_2 = QFrame(self.tableW)
        self.line_2.setObjectName(u"line_2")
        self.line_2.setFrameShape(QFrame.Shape.VLine)
        self.line_2.setFrameShadow(QFrame.Shadow.Sunken)

        self.gridLayout.addWidget(self.line_2, 0, 1, 1, 1)

        self.tableWidget = QTableWidget(self.tableW)
        if (self.tableWidget.columnCount() < 15):
            self.tableWidget.setColumnCount(15)
        __qtablewidgetitem = QTableWidgetItem()
        self.tableWidget.setHorizontalHeaderItem(0, __qtablewidgetitem)
        __qtablewidgetitem1 = QTableWidgetItem()
        self.tableWidget.setHorizontalHeaderItem(1, __qtablewidgetitem1)
        __qtablewidgetitem2 = QTableWidgetItem()
        self.tableWidget.setHorizontalHeaderItem(2, __qtablewidgetitem2)
        __qtablewidgetitem3 = QTableWidgetItem()
        self.tableWidget.setHorizontalHeaderItem(3, __qtablewidgetitem3)
        __qtablewidgetitem4 = QTableWidgetItem()
        self.tableWidget.setHorizontalHeaderItem(4, __qtablewidgetitem4)
        __qtablewidgetitem5 = QTableWidgetItem()
        self.tableWidget.setHorizontalHeaderItem(5, __qtablewidgetitem5)
        __qtablewidgetitem6 = QTableWidgetItem()
        self.tableWidget.setHorizontalHeaderItem(6, __qtablewidgetitem6)
        __qtablewidgetitem7 = QTableWidgetItem()
        self.tableWidget.setHorizontalHeaderItem(7, __qtablewidgetitem7)
        __qtablewidgetitem8 = QTableWidgetItem()
        self.tableWidget.setHorizontalHeaderItem(8, __qtablewidgetitem8)
        __qtablewidgetitem9 = QTableWidgetItem()
        self.tableWidget.setHorizontalHeaderItem(9, __qtablewidgetitem9)
        __qtablewidgetitem10 = QTableWidgetItem()
        self.tableWidget.setHorizontalHeaderItem(10, __qtablewidgetitem10)
        __qtablewidgetitem11 = QTableWidgetItem()
        self.tableWidget.setHorizontalHeaderItem(11, __qtablewidgetitem11)
        __qtablewidgetitem12 = QTableWidgetItem()
        self.tableWidget.setHorizontalHeaderItem(12, __qtablewidgetitem12)
        __qtablewidgetitem13 = QTableWidgetItem()
        self.tableWidget.setHorizontalHeaderItem(13, __qtablewidgetitem13)
        __qtablewidgetitem14 = QTableWidgetItem()
        self.tableWidget.setHorizontalHeaderItem(14, __qtablewidgetitem14)
        if (self.tableWidget.rowCount() < 14):
            self.tableWidget.setRowCount(14)
        __qtablewidgetitem15 = QTableWidgetItem()
        self.tableWidget.setVerticalHeaderItem(0, __qtablewidgetitem15)
        __qtablewidgetitem16 = QTableWidgetItem()
        self.tableWidget.setVerticalHeaderItem(1, __qtablewidgetitem16)
        __qtablewidgetitem17 = QTableWidgetItem()
        self.tableWidget.setVerticalHeaderItem(2, __qtablewidgetitem17)
        __qtablewidgetitem18 = QTableWidgetItem()
        self.tableWidget.setVerticalHeaderItem(3, __qtablewidgetitem18)
        __qtablewidgetitem19 = QTableWidgetItem()
        self.tableWidget.setVerticalHeaderItem(4, __qtablewidgetitem19)
        __qtablewidgetitem20 = QTableWidgetItem()
        self.tableWidget.setVerticalHeaderItem(5, __qtablewidgetitem20)
        __qtablewidgetitem21 = QTableWidgetItem()
        self.tableWidget.setVerticalHeaderItem(6, __qtablewidgetitem21)
        __qtablewidgetitem22 = QTableWidgetItem()
        self.tableWidget.setVerticalHeaderItem(7, __qtablewidgetitem22)
        __qtablewidgetitem23 = QTableWidgetItem()
        self.tableWidget.setVerticalHeaderItem(8, __qtablewidgetitem23)
        __qtablewidgetitem24 = QTableWidgetItem()
        self.tableWidget.setVerticalHeaderItem(9, __qtablewidgetitem24)
        __qtablewidgetitem25 = QTableWidgetItem()
        self.tableWidget.setVerticalHeaderItem(10, __qtablewidgetitem25)
        __qtablewidgetitem26 = QTableWidgetItem()
        self.tableWidget.setVerticalHeaderItem(11, __qtablewidgetitem26)
        __qtablewidgetitem27 = QTableWidgetItem()
        self.tableWidget.setVerticalHeaderItem(12, __qtablewidgetitem27)
        __qtablewidgetitem28 = QTableWidgetItem()
        self.tableWidget.setVerticalHeaderItem(13, __qtablewidgetitem28)
        __qtablewidgetitem29 = QTableWidgetItem()
        self.tableWidget.setItem(0, 0, __qtablewidgetitem29)
        __qtablewidgetitem30 = QTableWidgetItem()
        self.tableWidget.setItem(1, 0, __qtablewidgetitem30)
        self.tableWidget.setObjectName(u"tableWidget")
        self.tableWidget.setContextMenuPolicy(Qt.ContextMenuPolicy.ActionsContextMenu)
        self.tableWidget.setStyleSheet(u"alternate-background-color: rgb(201, 199, 255);\n"
"gridline-color: rgb(141, 141, 141);\n"
"selection-background-color: rgb(85, 170, 255)")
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

        self.gridLayout.addWidget(self.tableWidget, 0, 0, 1, 1)

        self.widget_4 = QWidget(self.tableW)
        self.widget_4.setObjectName(u"widget_4")
        self.widget_4.setMinimumSize(QSize(80, 0))
        self.verticalLayout_7 = QVBoxLayout(self.widget_4)
        self.verticalLayout_7.setObjectName(u"verticalLayout_7")
        self.verticalLayout_6 = QVBoxLayout()
        self.verticalLayout_6.setObjectName(u"verticalLayout_6")
        self.rearAttenuationLabel = QLabel(self.widget_4)
        self.rearAttenuationLabel.setObjectName(u"rearAttenuationLabel")
        self.rearAttenuationLabel.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self.verticalLayout_6.addWidget(self.rearAttenuationLabel)

        self.rearAttenuationEdit = QLineEdit(self.widget_4)
        self.rearAttenuationEdit.setObjectName(u"rearAttenuationEdit")
        sizePolicy3.setHeightForWidth(self.rearAttenuationEdit.sizePolicy().hasHeightForWidth())
        self.rearAttenuationEdit.setSizePolicy(sizePolicy3)

        self.verticalLayout_6.addWidget(self.rearAttenuationEdit)


        self.verticalLayout_7.addLayout(self.verticalLayout_6)

        self.verticalLayout_5 = QVBoxLayout()
        self.verticalLayout_5.setObjectName(u"verticalLayout_5")
        self.label_2 = QLabel(self.widget_4)
        self.label_2.setObjectName(u"label_2")
        sizePolicy.setHeightForWidth(self.label_2.sizePolicy().hasHeightForWidth())
        self.label_2.setSizePolicy(sizePolicy)
        self.label_2.setMaximumSize(QSize(16777215, 1000))
        self.label_2.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self.verticalLayout_5.addWidget(self.label_2)

        self.lineEdit_2 = QLineEdit(self.widget_4)
        self.lineEdit_2.setObjectName(u"lineEdit_2")
        sizePolicy3.setHeightForWidth(self.lineEdit_2.sizePolicy().hasHeightForWidth())
        self.lineEdit_2.setSizePolicy(sizePolicy3)

        self.verticalLayout_5.addWidget(self.lineEdit_2)

        self.verticalSpacer = QSpacerItem(20, 40, QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Expanding)

        self.verticalLayout_5.addItem(self.verticalSpacer)


        self.verticalLayout_7.addLayout(self.verticalLayout_5)

        self.pushButton_4 = QPushButton(self.widget_4)
        self.pushButton_4.setObjectName(u"pushButton_4")
        sizePolicy5 = QSizePolicy(QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Fixed)
        sizePolicy5.setHorizontalStretch(0)
        sizePolicy5.setVerticalStretch(0)
        sizePolicy5.setHeightForWidth(self.pushButton_4.sizePolicy().hasHeightForWidth())
        self.pushButton_4.setSizePolicy(sizePolicy5)
        self.pushButton_4.setMinimumSize(QSize(0, 26))
        self.pushButton_4.setMaximumSize(QSize(16777215, 16777215))

        self.verticalLayout_7.addWidget(self.pushButton_4)

        self.pushButton_5 = QPushButton(self.widget_4)
        self.pushButton_5.setObjectName(u"pushButton_5")
        sizePolicy5.setHeightForWidth(self.pushButton_5.sizePolicy().hasHeightForWidth())
        self.pushButton_5.setSizePolicy(sizePolicy5)
        self.pushButton_5.setMinimumSize(QSize(0, 26))
        self.pushButton_5.setMaximumSize(QSize(16777215, 16777215))

        self.verticalLayout_7.addWidget(self.pushButton_5)

        self.pushButton_6 = QPushButton(self.widget_4)
        self.pushButton_6.setObjectName(u"pushButton_6")
        sizePolicy5.setHeightForWidth(self.pushButton_6.sizePolicy().hasHeightForWidth())
        self.pushButton_6.setSizePolicy(sizePolicy5)
        self.pushButton_6.setMinimumSize(QSize(0, 26))
        self.pushButton_6.setMaximumSize(QSize(16777215, 16777215))

        self.verticalLayout_7.addWidget(self.pushButton_6)

        self.pushButton_7 = QPushButton(self.widget_4)
        self.pushButton_7.setObjectName(u"pushButton_7")
        sizePolicy5.setHeightForWidth(self.pushButton_7.sizePolicy().hasHeightForWidth())
        self.pushButton_7.setSizePolicy(sizePolicy5)
        self.pushButton_7.setMinimumSize(QSize(0, 26))
        self.pushButton_7.setMaximumSize(QSize(16777215, 16777215))

        self.verticalLayout_7.addWidget(self.pushButton_7)

        self.pushButton_8 = QPushButton(self.widget_4)
        self.pushButton_8.setObjectName(u"pushButton_8")
        sizePolicy5.setHeightForWidth(self.pushButton_8.sizePolicy().hasHeightForWidth())
        self.pushButton_8.setSizePolicy(sizePolicy5)
        self.pushButton_8.setMinimumSize(QSize(0, 26))
        self.pushButton_8.setMaximumSize(QSize(16777215, 16777215))

        self.verticalLayout_7.addWidget(self.pushButton_8)

        self.verticalSpacer_2 = QSpacerItem(20, 40, QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Expanding)

        self.verticalLayout_7.addItem(self.verticalSpacer_2)

        self.getCurve = QPushButton(self.widget_4)
        self.getCurve.setObjectName(u"getCurve")

        self.verticalLayout_7.addWidget(self.getCurve)

        self.pushButton_13 = QPushButton(self.widget_4)
        self.pushButton_13.setObjectName(u"pushButton_13")

        self.verticalLayout_7.addWidget(self.pushButton_13)


        self.gridLayout.addWidget(self.widget_4, 0, 2, 1, 1)


        self.verticalLayout_2.addWidget(self.tableW)


        self.gridLayout_2.addLayout(self.verticalLayout_2, 1, 0, 1, 1)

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
        MainWindow.setWindowTitle(QCoreApplication.translate("MainWindow", u"MainWindow", None))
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
        self.label_5.setText(QCoreApplication.translate("MainWindow", u"\u9009\u62e9\u4e32\u53e3\uff1a", None))
        self.comboBox_3.setItemText(0, QCoreApplication.translate("MainWindow", u"9600 bps", None))
        self.comboBox_3.setItemText(1, QCoreApplication.translate("MainWindow", u"19200 bps", None))
        self.comboBox_3.setItemText(2, QCoreApplication.translate("MainWindow", u"38400 bps", None))
        self.comboBox_3.setItemText(3, QCoreApplication.translate("MainWindow", u"57600 bps", None))
        self.comboBox_3.setItemText(4, QCoreApplication.translate("MainWindow", u"115200 bps", None))
        self.comboBox_3.setItemText(5, QCoreApplication.translate("MainWindow", u"230400 bps", None))
        self.comboBox_3.setItemText(6, QCoreApplication.translate("MainWindow", u"460800 bps", None))
        self.comboBox_3.setItemText(7, QCoreApplication.translate("MainWindow", u"921600 bps", None))

        self.comboBox_2.setItemText(0, QCoreApplication.translate("MainWindow", u"com1", None))
        self.comboBox_2.setItemText(1, QCoreApplication.translate("MainWindow", u"com12", None))

        self.pushButton_12.setText(QCoreApplication.translate("MainWindow", u"\u6253\u5f00\u4e32\u53e3", None))
        self.label.setText(QCoreApplication.translate("MainWindow", u"PN", None))
        self.label_7.setText(QCoreApplication.translate("MainWindow", u"\u6d4b\u8bd5\u5ef6\u65f6", None))
#if QT_CONFIG(tooltip)
        self.DelayhorizontalSlider.setToolTip(QCoreApplication.translate("MainWindow", u"\u989d\u5916\u6d4b\u91cf\u7a33\u5b9a\u7b49\u5f85\uff1a0.00\uff5e5.00 \u79d2\uff0c\u6bcf\u683c 0.01 \u79d2", None))
#endif // QT_CONFIG(tooltip)
#if QT_CONFIG(tooltip)
        self.DelaylineEdit_3.setToolTip(QCoreApplication.translate("MainWindow", u"\u8f93\u5165 0.00\uff5e5.00 \u79d2\uff0c\u7cbe\u5ea6 0.01 \u79d2", None))
#endif // QT_CONFIG(tooltip)
        self.DelaylineEdit_3.setText(QCoreApplication.translate("MainWindow", u"0.00", None))
        self.checkBox_2.setText(QCoreApplication.translate("MainWindow", u"\u5168\u901f\u8fd0\u884c", None))
        self.checkBox.setText(QCoreApplication.translate("MainWindow", u"PN\u81ea\u589e", None))
        self.pushButton_10.setText(QCoreApplication.translate("MainWindow", u"\u4eea\u5668\u8fde\u63a5", None))
        self.pushButton_9.setText(QCoreApplication.translate("MainWindow", u"\u9009\u62e9\u53c2\u6570", None))
        self.pushButton_2.setText(QCoreApplication.translate("MainWindow", u"\u5355\u72ec\u6d4b\u8bd5", None))
        self.comboBox.setItemText(0, QCoreApplication.translate("MainWindow", u"\u65b0\u5efa\u9879\u76ee", None))
        self.comboBox.setItemText(1, QCoreApplication.translate("MainWindow", u"\u65b0\u5efa\u9879\u76ee", None))
        self.comboBox.setItemText(2, QCoreApplication.translate("MainWindow", u"\u65b0\u5efa\u9879\u76ee", None))

        self.pushButton.setText(QCoreApplication.translate("MainWindow", u"\u5f00\u59cb\u6d4b\u8bd5", None))
        self.pushButton_3.setText(QCoreApplication.translate("MainWindow", u"\u4e0b\u4e00\u53c2\u6570", None))
        self.pushButton_11.setText(QCoreApplication.translate("MainWindow", u"\u5168\u901f\u8fd0\u884c", None))
        self.label_4.setText(QCoreApplication.translate("MainWindow", u"\u5f53\u524d\u6d4b\u8bd5\uff1a", None))
        self.label_6.setText(QCoreApplication.translate("MainWindow", u"TestPrj", None))
        self.label_3.setText(QCoreApplication.translate("MainWindow", u"\u25cf", None))
        ___qtablewidgetitem = self.tableWidget.horizontalHeaderItem(0)
        ___qtablewidgetitem.setText(QCoreApplication.translate("MainWindow", u"\u65b0\u5efa\u5217", None))
        ___qtablewidgetitem1 = self.tableWidget.horizontalHeaderItem(1)
        ___qtablewidgetitem1.setText(QCoreApplication.translate("MainWindow", u"\u65b0\u5efa\u5217", None))
        ___qtablewidgetitem2 = self.tableWidget.horizontalHeaderItem(2)
        ___qtablewidgetitem2.setText(QCoreApplication.translate("MainWindow", u"\u65b0\u5efa\u5217", None))
        ___qtablewidgetitem3 = self.tableWidget.horizontalHeaderItem(3)
        ___qtablewidgetitem3.setText(QCoreApplication.translate("MainWindow", u"\u65b0\u5efa\u5217", None))
        ___qtablewidgetitem4 = self.tableWidget.horizontalHeaderItem(4)
        ___qtablewidgetitem4.setText(QCoreApplication.translate("MainWindow", u"\u65b0\u5efa\u5217", None))
        ___qtablewidgetitem5 = self.tableWidget.horizontalHeaderItem(5)
        ___qtablewidgetitem5.setText(QCoreApplication.translate("MainWindow", u"\u65b0\u5efa\u5217", None))
        ___qtablewidgetitem6 = self.tableWidget.horizontalHeaderItem(6)
        ___qtablewidgetitem6.setText(QCoreApplication.translate("MainWindow", u"\u65b0\u5efa\u5217", None))
        ___qtablewidgetitem7 = self.tableWidget.horizontalHeaderItem(7)
        ___qtablewidgetitem7.setText(QCoreApplication.translate("MainWindow", u"\u65b0\u5efa\u5217", None))
        ___qtablewidgetitem8 = self.tableWidget.horizontalHeaderItem(8)
        ___qtablewidgetitem8.setText(QCoreApplication.translate("MainWindow", u"\u65b0\u5efa\u5217", None))
        ___qtablewidgetitem9 = self.tableWidget.horizontalHeaderItem(9)
        ___qtablewidgetitem9.setText(QCoreApplication.translate("MainWindow", u"\u65b0\u5efa\u5217", None))
        ___qtablewidgetitem10 = self.tableWidget.horizontalHeaderItem(10)
        ___qtablewidgetitem10.setText(QCoreApplication.translate("MainWindow", u"\u65b0\u5efa\u5217", None))
        ___qtablewidgetitem11 = self.tableWidget.horizontalHeaderItem(11)
        ___qtablewidgetitem11.setText(QCoreApplication.translate("MainWindow", u"\u65b0\u5efa\u5217", None))
        ___qtablewidgetitem12 = self.tableWidget.horizontalHeaderItem(12)
        ___qtablewidgetitem12.setText(QCoreApplication.translate("MainWindow", u"\u65b0\u5efa\u5217", None))
        ___qtablewidgetitem13 = self.tableWidget.horizontalHeaderItem(13)
        ___qtablewidgetitem13.setText(QCoreApplication.translate("MainWindow", u"\u65b0\u5efa\u5217", None))
        ___qtablewidgetitem14 = self.tableWidget.horizontalHeaderItem(14)
        ___qtablewidgetitem14.setText(QCoreApplication.translate("MainWindow", u"\u65b0\u5efa\u5217", None))
        ___qtablewidgetitem15 = self.tableWidget.verticalHeaderItem(0)
        ___qtablewidgetitem15.setText(QCoreApplication.translate("MainWindow", u"\u65b0\u5efa\u884c", None))
        ___qtablewidgetitem16 = self.tableWidget.verticalHeaderItem(1)
        ___qtablewidgetitem16.setText(QCoreApplication.translate("MainWindow", u"\u65b0\u5efa\u884c", None))
        ___qtablewidgetitem17 = self.tableWidget.verticalHeaderItem(2)
        ___qtablewidgetitem17.setText(QCoreApplication.translate("MainWindow", u"\u65b0\u5efa\u884c", None))
        ___qtablewidgetitem18 = self.tableWidget.verticalHeaderItem(3)
        ___qtablewidgetitem18.setText(QCoreApplication.translate("MainWindow", u"\u65b0\u5efa\u884c", None))
        ___qtablewidgetitem19 = self.tableWidget.verticalHeaderItem(4)
        ___qtablewidgetitem19.setText(QCoreApplication.translate("MainWindow", u"\u65b0\u5efa\u884c", None))
        ___qtablewidgetitem20 = self.tableWidget.verticalHeaderItem(5)
        ___qtablewidgetitem20.setText(QCoreApplication.translate("MainWindow", u"\u65b0\u5efa\u884c", None))
        ___qtablewidgetitem21 = self.tableWidget.verticalHeaderItem(6)
        ___qtablewidgetitem21.setText(QCoreApplication.translate("MainWindow", u"\u65b0\u5efa\u884c", None))
        ___qtablewidgetitem22 = self.tableWidget.verticalHeaderItem(7)
        ___qtablewidgetitem22.setText(QCoreApplication.translate("MainWindow", u"\u65b0\u5efa\u884c", None))
        ___qtablewidgetitem23 = self.tableWidget.verticalHeaderItem(8)
        ___qtablewidgetitem23.setText(QCoreApplication.translate("MainWindow", u"\u65b0\u5efa\u884c", None))
        ___qtablewidgetitem24 = self.tableWidget.verticalHeaderItem(9)
        ___qtablewidgetitem24.setText(QCoreApplication.translate("MainWindow", u"\u65b0\u5efa\u884c", None))
        ___qtablewidgetitem25 = self.tableWidget.verticalHeaderItem(10)
        ___qtablewidgetitem25.setText(QCoreApplication.translate("MainWindow", u"\u65b0\u5efa\u884c", None))
        ___qtablewidgetitem26 = self.tableWidget.verticalHeaderItem(11)
        ___qtablewidgetitem26.setText(QCoreApplication.translate("MainWindow", u"\u65b0\u5efa\u884c", None))
        ___qtablewidgetitem27 = self.tableWidget.verticalHeaderItem(12)
        ___qtablewidgetitem27.setText(QCoreApplication.translate("MainWindow", u"\u65b0\u5efa\u884c", None))
        ___qtablewidgetitem28 = self.tableWidget.verticalHeaderItem(13)
        ___qtablewidgetitem28.setText(QCoreApplication.translate("MainWindow", u"\u65b0\u5efa\u884c", None))

        __sortingEnabled = self.tableWidget.isSortingEnabled()
        self.tableWidget.setSortingEnabled(False)
        ___qtablewidgetitem29 = self.tableWidget.item(0, 0)
        ___qtablewidgetitem29.setText(QCoreApplication.translate("MainWindow", u"111111", None))
        ___qtablewidgetitem30 = self.tableWidget.item(1, 0)
        ___qtablewidgetitem30.setText(QCoreApplication.translate("MainWindow", u"222222", None))
        self.tableWidget.setSortingEnabled(__sortingEnabled)

        self.rearAttenuationLabel.setText(QCoreApplication.translate("MainWindow", u"\u540e\u7ea7\u8870\u51cf", None))
        self.rearAttenuationEdit.setText(QCoreApplication.translate("MainWindow", u"0", None))
        self.label_2.setText(QCoreApplication.translate("MainWindow", u"\u524d\u7ea7\u8870\u51cf", None))
        self.pushButton_4.setText(QCoreApplication.translate("MainWindow", u"B1", None))
        self.pushButton_5.setText(QCoreApplication.translate("MainWindow", u"B2", None))
        self.pushButton_6.setText(QCoreApplication.translate("MainWindow", u"B3", None))
        self.pushButton_7.setText(QCoreApplication.translate("MainWindow", u"B4", None))
        self.pushButton_8.setText(QCoreApplication.translate("MainWindow", u"B5", None))
#if QT_CONFIG(tooltip)
        self.getCurve.setToolTip(QCoreApplication.translate("MainWindow", u"\u9009\u4e2d\u7ed3\u679c\u5355\u5143\u683c\u540e\u751f\u6210\u66f2\u7ebf\uff0c\u652f\u6301\u591a\u4e2a PN \u5bf9\u6bd4\u3001\u63d2\u503c\u548c\u5e73\u6ed1\u62df\u5408\uff1b\u6309 Ctrl \u53ef\u591a\u9009", None))
#endif // QT_CONFIG(tooltip)
        self.getCurve.setText(QCoreApplication.translate("MainWindow", u"\u751f\u6210\u66f2\u7ebf", None))
        self.pushButton_13.setText(QCoreApplication.translate("MainWindow", u"\u5bfc\u51fa\u7ed3\u679c", None))
        self.menu.setTitle(QCoreApplication.translate("MainWindow", u"\u6587\u4ef6", None))
        self.menu_2.setTitle(QCoreApplication.translate("MainWindow", u"\u9009\u62e9\u9879\u76ee", None))
        self.menuWindow.setTitle(QCoreApplication.translate("MainWindow", u"\u7a97\u53e3", None))
    # retranslateUi

