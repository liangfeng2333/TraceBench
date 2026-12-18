# -*- coding: utf-8 -*-

################################################################################
## Form generated from reading UI file 'connect.ui'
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
from PySide6.QtWidgets import (QApplication, QCheckBox, QGridLayout, QHBoxLayout,
    QLabel, QLineEdit, QPlainTextEdit, QPushButton,
    QSizePolicy, QVBoxLayout, QWidget)

class Ui_Form(object):
    def setupUi(self, Form):
        if not Form.objectName():
            Form.setObjectName(u"Form")
        Form.resize(650, 250)
        Form.setProperty(u"windowSurface", True)
        Form.setMinimumSize(QSize(650, 0))
        self.verticalLayout_3 = QVBoxLayout(Form)
        self.verticalLayout_3.setSpacing(10)
        self.verticalLayout_3.setObjectName(u"verticalLayout_3")
        self.verticalLayout_3.setContentsMargins(16, 16, 16, 16)
        self.instrumentGrid = QGridLayout()
        self.instrumentGrid.setObjectName(u"instrumentGrid")
        self.CBSS = QCheckBox(Form)
        self.CBSS.setObjectName(u"CBSS")

        self.instrumentGrid.addWidget(self.CBSS, 1, 0, 1, 1)

        self.CBSA = QCheckBox(Form)
        self.CBSA.setObjectName(u"CBSA")

        self.instrumentGrid.addWidget(self.CBSA, 2, 0, 1, 1)

        self.CBPS = QCheckBox(Form)
        self.CBPS.setObjectName(u"CBPS")

        self.instrumentGrid.addWidget(self.CBPS, 3, 0, 1, 1)

        self.LESS = QLineEdit(Form)
        self.LESS.setObjectName(u"LESS")

        self.instrumentGrid.addWidget(self.LESS, 1, 1, 1, 1)

        self.LESA = QLineEdit(Form)
        self.LESA.setObjectName(u"LESA")

        self.instrumentGrid.addWidget(self.LESA, 2, 1, 1, 1)

        self.LEPS = QLineEdit(Form)
        self.LEPS.setObjectName(u"LEPS")

        self.instrumentGrid.addWidget(self.LEPS, 3, 1, 1, 1)

        self.ModelSS = QLabel(Form)
        self.ModelSS.setObjectName(u"ModelSS")
        self.ModelSS.setMinimumSize(QSize(110, 0))
        self.ModelSS.setTextFormat(Qt.PlainText)
        self.ModelSS.setProperty(u"uiRole", u"muted")

        self.instrumentGrid.addWidget(self.ModelSS, 1, 2, 1, 1)

        self.ModelSA = QLabel(Form)
        self.ModelSA.setObjectName(u"ModelSA")
        self.ModelSA.setMinimumSize(QSize(110, 0))
        self.ModelSA.setTextFormat(Qt.PlainText)
        self.ModelSA.setProperty(u"uiRole", u"muted")

        self.instrumentGrid.addWidget(self.ModelSA, 2, 2, 1, 1)

        self.ModelPS = QLabel(Form)
        self.ModelPS.setObjectName(u"ModelPS")
        self.ModelPS.setMinimumSize(QSize(110, 0))
        self.ModelPS.setTextFormat(Qt.PlainText)
        self.ModelPS.setProperty(u"uiRole", u"muted")

        self.instrumentGrid.addWidget(self.ModelPS, 3, 2, 1, 1)

        self.instrumentColumn0 = QLabel(Form)
        self.instrumentColumn0.setObjectName(u"instrumentColumn0")
        self.instrumentColumn0.setProperty(u"uiRole", u"section")

        self.instrumentGrid.addWidget(self.instrumentColumn0, 0, 0, 1, 1)

        self.instrumentColumn1 = QLabel(Form)
        self.instrumentColumn1.setObjectName(u"instrumentColumn1")
        self.instrumentColumn1.setProperty(u"uiRole", u"section")

        self.instrumentGrid.addWidget(self.instrumentColumn1, 0, 1, 1, 1)

        self.instrumentColumn2 = QLabel(Form)
        self.instrumentColumn2.setObjectName(u"instrumentColumn2")
        self.instrumentColumn2.setProperty(u"uiRole", u"section")

        self.instrumentGrid.addWidget(self.instrumentColumn2, 0, 2, 1, 1)


        self.verticalLayout_3.addLayout(self.instrumentGrid)

        self.horizontalLayout_2 = QHBoxLayout()
        self.horizontalLayout_2.setObjectName(u"horizontalLayout_2")
        self.BTscan = QPushButton(Form)
        self.BTscan.setObjectName(u"BTscan")
        self.BTscan.setAutoDefault(False)

        self.horizontalLayout_2.addWidget(self.BTscan)

        self.BTconnect = QPushButton(Form)
        self.BTconnect.setObjectName(u"BTconnect")
        self.BTconnect.setProperty(u"uiRole", u"primary")
        self.BTconnect.setAutoDefault(False)

        self.horizontalLayout_2.addWidget(self.BTconnect)

        self.BTdisconnect = QPushButton(Form)
        self.BTdisconnect.setObjectName(u"BTdisconnect")
        self.BTdisconnect.setProperty(u"uiRole", u"danger")
        self.BTdisconnect.setAutoDefault(False)

        self.horizontalLayout_2.addWidget(self.BTdisconnect)

        self.BTclose = QPushButton(Form)
        self.BTclose.setObjectName(u"BTclose")
        self.BTclose.setAutoDefault(False)

        self.horizontalLayout_2.addWidget(self.BTclose)


        self.verticalLayout_3.addLayout(self.horizontalLayout_2)

        self.scanStatus = QPlainTextEdit(Form)
        self.scanStatus.setObjectName(u"scanStatus")
        self.scanStatus.setMinimumSize(QSize(0, 96))
        self.scanStatus.setReadOnly(True)
        self.scanStatus.setTabChangesFocus(True)

        self.verticalLayout_3.addWidget(self.scanStatus)

        self.verticalLayout_3.setStretch(2, 1)

        self.retranslateUi(Form)

        QMetaObject.connectSlotsByName(Form)
    # setupUi

    def retranslateUi(self, Form):
        Form.setWindowTitle(QCoreApplication.translate("Form", u"Form", None))
        self.CBSS.setText(QCoreApplication.translate("Form", u"\u4fe1\u53f7\u6e90", None))
        self.CBSA.setText(QCoreApplication.translate("Form", u"\u9891\u8c31\u4eea", None))
        self.CBPS.setText(QCoreApplication.translate("Form", u"\u7535\u6e90", None))
        self.ModelSS.setText(QCoreApplication.translate("Form", u"\u672a\u8bc6\u522b", None))
        self.ModelSA.setText(QCoreApplication.translate("Form", u"\u672a\u8bc6\u522b", None))
        self.ModelPS.setText(QCoreApplication.translate("Form", u"\u672a\u8bc6\u522b", None))
        self.instrumentColumn0.setText(QCoreApplication.translate("Form", u"\u8bbe\u5907", None))
        self.instrumentColumn1.setText(QCoreApplication.translate("Form", u"IP \u5730\u5740", None))
        self.instrumentColumn2.setText(QCoreApplication.translate("Form", u"\u8bc6\u522b\u578b\u53f7", None))
        self.BTscan.setText(QCoreApplication.translate("Form", u"\u626b\u63cf\u4eea\u5668", None))
        self.BTconnect.setText(QCoreApplication.translate("Form", u"\u8fde\u63a5", None))
        self.BTdisconnect.setText(QCoreApplication.translate("Form", u"\u65ad\u5f00", None))
        self.BTclose.setText(QCoreApplication.translate("Form", u"\u5173\u95ed", None))
#if QT_CONFIG(accessibility)
        self.scanStatus.setAccessibleName(QCoreApplication.translate("Form", u"\u626b\u63cf\u7ed3\u679c\u4e0e\u9519\u8bef\u8be6\u60c5", None))
#endif // QT_CONFIG(accessibility)
    # retranslateUi

