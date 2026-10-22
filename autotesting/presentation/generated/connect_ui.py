# -*- coding: utf-8 -*-

################################################################################
## Form generated from reading UI file 'connect.ui'
##
## Created by: Qt User Interface Compiler version 6.11.1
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
from PySide6.QtWidgets import (QApplication, QCheckBox, QHBoxLayout, QLineEdit,
    QPushButton, QSizePolicy, QVBoxLayout, QWidget)

class Ui_Form(object):
    def setupUi(self, Form):
        if not Form.objectName():
            Form.setObjectName(u"Form")
        Form.resize(523, 143)
        self.verticalLayout_3 = QVBoxLayout(Form)
        self.verticalLayout_3.setObjectName(u"verticalLayout_3")
        self.horizontalLayout = QHBoxLayout()
        self.horizontalLayout.setObjectName(u"horizontalLayout")
        self.verticalLayout = QVBoxLayout()
        self.verticalLayout.setObjectName(u"verticalLayout")
        self.CBSS = QCheckBox(Form)
        self.CBSS.setObjectName(u"CBSS")

        self.verticalLayout.addWidget(self.CBSS)

        self.CBSA = QCheckBox(Form)
        self.CBSA.setObjectName(u"CBSA")

        self.verticalLayout.addWidget(self.CBSA)

        self.CBPS = QCheckBox(Form)
        self.CBPS.setObjectName(u"CBPS")

        self.verticalLayout.addWidget(self.CBPS)


        self.horizontalLayout.addLayout(self.verticalLayout)

        self.verticalLayout_2 = QVBoxLayout()
        self.verticalLayout_2.setObjectName(u"verticalLayout_2")
        self.LESS = QLineEdit(Form)
        self.LESS.setObjectName(u"LESS")

        self.verticalLayout_2.addWidget(self.LESS)

        self.LESA = QLineEdit(Form)
        self.LESA.setObjectName(u"LESA")

        self.verticalLayout_2.addWidget(self.LESA)

        self.LEPS = QLineEdit(Form)
        self.LEPS.setObjectName(u"LEPS")

        self.verticalLayout_2.addWidget(self.LEPS)


        self.horizontalLayout.addLayout(self.verticalLayout_2)


        self.verticalLayout_3.addLayout(self.horizontalLayout)

        self.horizontalLayout_2 = QHBoxLayout()
        self.horizontalLayout_2.setObjectName(u"horizontalLayout_2")
        self.BTconnect = QPushButton(Form)
        self.BTconnect.setObjectName(u"BTconnect")

        self.horizontalLayout_2.addWidget(self.BTconnect)

        self.BTdisconnect = QPushButton(Form)
        self.BTdisconnect.setObjectName(u"BTdisconnect")

        self.horizontalLayout_2.addWidget(self.BTdisconnect)

        self.BTclose = QPushButton(Form)
        self.BTclose.setObjectName(u"BTclose")

        self.horizontalLayout_2.addWidget(self.BTclose)


        self.verticalLayout_3.addLayout(self.horizontalLayout_2)


        self.retranslateUi(Form)

        QMetaObject.connectSlotsByName(Form)
    # setupUi

    def retranslateUi(self, Form):
        Form.setWindowTitle(QCoreApplication.translate("Form", u"Form", None))
        self.CBSS.setText(QCoreApplication.translate("Form", u"\u4fe1\u53f7\u6e90", None))
        self.CBSA.setText(QCoreApplication.translate("Form", u"\u9891\u8c31\u4eea", None))
        self.CBPS.setText(QCoreApplication.translate("Form", u"\u7535\u6e90", None))
        self.BTconnect.setText(QCoreApplication.translate("Form", u"\u8fde\u63a5", None))
        self.BTdisconnect.setText(QCoreApplication.translate("Form", u"\u65ad\u5f00", None))
        self.BTclose.setText(QCoreApplication.translate("Form", u"\u5173\u95ed", None))
    # retranslateUi

