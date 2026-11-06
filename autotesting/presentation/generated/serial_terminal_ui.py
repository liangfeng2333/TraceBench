# -*- coding: utf-8 -*-

################################################################################
## Form generated from reading UI file 'serial_terminal.ui'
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
from PySide6.QtWidgets import (QApplication, QComboBox, QHBoxLayout, QLabel,
    QLineEdit, QPlainTextEdit, QPushButton, QSizePolicy,
    QSpacerItem, QVBoxLayout, QWidget)

class Ui_SerialTerminalWindow(object):
    def setupUi(self, SerialTerminalWindow):
        if not SerialTerminalWindow.objectName():
            SerialTerminalWindow.setObjectName(u"SerialTerminalWindow")
        SerialTerminalWindow.resize(380, 620)
        SerialTerminalWindow.setProperty(u"windowSurface", True)
        SerialTerminalWindow.setMinimumSize(QSize(380, 400))
        self.root_layout = QVBoxLayout(SerialTerminalWindow)
        self.root_layout.setSpacing(10)
        self.root_layout.setObjectName(u"root_layout")
        self.root_layout.setContentsMargins(16, 16, 16, 16)
        self.connection_label = QLabel(SerialTerminalWindow)
        self.connection_label.setObjectName(u"connection_label")
        self.connection_label.setWordWrap(True)
        self.connection_label.setProperty(u"uiRole", u"hint")

        self.root_layout.addWidget(self.connection_label)

        self.display_layout = QHBoxLayout()
        self.display_layout.setObjectName(u"display_layout")
        self.display_label = QLabel(SerialTerminalWindow)
        self.display_label.setObjectName(u"display_label")
        self.display_label.setProperty(u"uiRole", u"muted")

        self.display_layout.addWidget(self.display_label)

        self.display_format = QComboBox(SerialTerminalWindow)
        self.display_format.addItem("")
        self.display_format.addItem("")
        self.display_format.setObjectName(u"display_format")

        self.display_layout.addWidget(self.display_format)

        self.display_spacer = QSpacerItem(20, 0, QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)

        self.display_layout.addItem(self.display_spacer)

        self.clear_button = QPushButton(SerialTerminalWindow)
        self.clear_button.setObjectName(u"clear_button")
        self.clear_button.setAutoDefault(False)

        self.display_layout.addWidget(self.clear_button)


        self.root_layout.addLayout(self.display_layout)

        self.log_edit = QPlainTextEdit(SerialTerminalWindow)
        self.log_edit.setObjectName(u"log_edit")
        self.log_edit.setReadOnly(True)
        self.log_edit.setMaximumBlockCount(2000)

        self.root_layout.addWidget(self.log_edit)

        self.options_layout = QHBoxLayout()
        self.options_layout.setObjectName(u"options_layout")
        self.send_label = QLabel(SerialTerminalWindow)
        self.send_label.setObjectName(u"send_label")
        self.send_label.setProperty(u"uiRole", u"muted")

        self.options_layout.addWidget(self.send_label)

        self.send_format = QComboBox(SerialTerminalWindow)
        self.send_format.addItem("")
        self.send_format.addItem("")
        self.send_format.setObjectName(u"send_format")

        self.options_layout.addWidget(self.send_format)

        self.line_ending = QComboBox(SerialTerminalWindow)
        self.line_ending.addItem("")
        self.line_ending.addItem("")
        self.line_ending.addItem("")
        self.line_ending.addItem("")
        self.line_ending.setObjectName(u"line_ending")
        self.line_ending.setEnabled(False)

        self.options_layout.addWidget(self.line_ending)


        self.root_layout.addLayout(self.options_layout)

        self.send_layout = QHBoxLayout()
        self.send_layout.setObjectName(u"send_layout")
        self.input_edit = QLineEdit(SerialTerminalWindow)
        self.input_edit.setObjectName(u"input_edit")

        self.send_layout.addWidget(self.input_edit)

        self.send_button = QPushButton(SerialTerminalWindow)
        self.send_button.setObjectName(u"send_button")
        self.send_button.setEnabled(False)
        self.send_button.setProperty(u"uiRole", u"primary")
        self.send_button.setAutoDefault(False)

        self.send_layout.addWidget(self.send_button)

        self.send_layout.setStretch(0, 1)

        self.root_layout.addLayout(self.send_layout)

        self.footer_layout = QHBoxLayout()
        self.footer_layout.setObjectName(u"footer_layout")
        self.feedback_label = QLabel(SerialTerminalWindow)
        self.feedback_label.setObjectName(u"feedback_label")
        self.feedback_label.setWordWrap(True)
        self.feedback_label.setProperty(u"uiRole", u"muted")

        self.footer_layout.addWidget(self.feedback_label)

        self.close_button = QPushButton(SerialTerminalWindow)
        self.close_button.setObjectName(u"close_button")
        self.close_button.setAutoDefault(False)

        self.footer_layout.addWidget(self.close_button)

        self.footer_layout.setStretch(0, 1)

        self.root_layout.addLayout(self.footer_layout)

        self.root_layout.setStretch(2, 1)
        QWidget.setTabOrder(self.input_edit, self.send_button)
        QWidget.setTabOrder(self.send_button, self.send_format)
        QWidget.setTabOrder(self.send_format, self.line_ending)
        QWidget.setTabOrder(self.line_ending, self.clear_button)
        QWidget.setTabOrder(self.clear_button, self.display_format)
        QWidget.setTabOrder(self.display_format, self.log_edit)

        self.retranslateUi(SerialTerminalWindow)

        QMetaObject.connectSlotsByName(SerialTerminalWindow)
    # setupUi

    def retranslateUi(self, SerialTerminalWindow):
        SerialTerminalWindow.setWindowTitle(QCoreApplication.translate("SerialTerminalWindow", u"\u4e32\u53e3\u6536\u53d1", None))
        self.connection_label.setText(QCoreApplication.translate("SerialTerminalWindow", u"\u4e32\u53e3\u672a\u8fde\u63a5\uff0c\u8bf7\u5728\u4e3b\u7a97\u53e3\u9009\u62e9\u4e32\u53e3\u5e76\u6253\u5f00", None))
        self.display_label.setText(QCoreApplication.translate("SerialTerminalWindow", u"\u663e\u793a\u683c\u5f0f", None))
        self.display_format.setItemText(0, QCoreApplication.translate("SerialTerminalWindow", u"HEX", None))
        self.display_format.setItemText(1, QCoreApplication.translate("SerialTerminalWindow", u"\u6587\u672c\uff08UTF-8\uff09", None))

        self.clear_button.setText(QCoreApplication.translate("SerialTerminalWindow", u"\u6e05\u7a7a\u8bb0\u5f55", None))
        self.log_edit.setPlaceholderText(QCoreApplication.translate("SerialTerminalWindow", u"\u4e32\u53e3\u6536\u53d1\u8bb0\u5f55\uff1aTX \u4e3a\u53d1\u9001\uff0cRX \u4e3a\u63a5\u6536", None))
        self.send_label.setText(QCoreApplication.translate("SerialTerminalWindow", u"\u53d1\u9001\u683c\u5f0f", None))
        self.send_format.setItemText(0, QCoreApplication.translate("SerialTerminalWindow", u"HEX", None))
        self.send_format.setItemText(1, QCoreApplication.translate("SerialTerminalWindow", u"\u6587\u672c\uff08UTF-8\uff09", None))

        self.line_ending.setItemText(0, QCoreApplication.translate("SerialTerminalWindow", u"\u65e0\u6362\u884c", None))
        self.line_ending.setItemText(1, QCoreApplication.translate("SerialTerminalWindow", u"CRLF", None))
        self.line_ending.setItemText(2, QCoreApplication.translate("SerialTerminalWindow", u"LF", None))
        self.line_ending.setItemText(3, QCoreApplication.translate("SerialTerminalWindow", u"CR", None))

        self.input_edit.setPlaceholderText(QCoreApplication.translate("SerialTerminalWindow", u"\u4f8b\u5982 AA 03 01 EE\uff0c\u6309 Enter \u53d1\u9001", None))
        self.send_button.setText(QCoreApplication.translate("SerialTerminalWindow", u"\u53d1\u9001", None))
        self.feedback_label.setText(QCoreApplication.translate("SerialTerminalWindow", u"\u8bf7\u5148\u5728\u4e3b\u7a97\u53e3\u6253\u5f00\u4e32\u53e3", None))
        self.close_button.setText(QCoreApplication.translate("SerialTerminalWindow", u"\u5173\u95ed", None))
    # retranslateUi

