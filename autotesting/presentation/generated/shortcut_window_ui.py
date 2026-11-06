# -*- coding: utf-8 -*-

################################################################################
## Form generated from reading UI file 'shortcut_window.ui'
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
from PySide6.QtWidgets import (QAbstractItemView, QApplication, QHBoxLayout, QHeaderView,
    QLabel, QPushButton, QSizePolicy, QSpacerItem,
    QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget)

class Ui_ShortcutWindow(object):
    def setupUi(self, ShortcutWindow):
        if not ShortcutWindow.objectName():
            ShortcutWindow.setObjectName(u"ShortcutWindow")
        ShortcutWindow.resize(350, 640)
        ShortcutWindow.setProperty(u"windowSurface", True)
        ShortcutWindow.setMinimumSize(QSize(400, 460))
        self.root_layout = QVBoxLayout(ShortcutWindow)
        self.root_layout.setSpacing(10)
        self.root_layout.setObjectName(u"root_layout")
        self.root_layout.setContentsMargins(16, 16, 16, 16)
        self.help_label = QLabel(ShortcutWindow)
        self.help_label.setObjectName(u"help_label")
        self.help_label.setWordWrap(True)
        self.help_label.setProperty(u"uiRole", u"hint")

        self.root_layout.addWidget(self.help_label)

        self.bindings_table = QTableWidget(ShortcutWindow)
        if (self.bindings_table.columnCount() < 2):
            self.bindings_table.setColumnCount(2)
        __qtablewidgetitem = QTableWidgetItem()
        self.bindings_table.setHorizontalHeaderItem(0, __qtablewidgetitem)
        __qtablewidgetitem1 = QTableWidgetItem()
        self.bindings_table.setHorizontalHeaderItem(1, __qtablewidgetitem1)
        self.bindings_table.setObjectName(u"bindings_table")
        self.bindings_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.bindings_table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.bindings_table.horizontalHeader().setDefaultSectionSize(150)
        self.bindings_table.horizontalHeader().setStretchLastSection(True)

        self.root_layout.addWidget(self.bindings_table)

        self.feedback_label = QLabel(ShortcutWindow)
        self.feedback_label.setObjectName(u"feedback_label")
        self.feedback_label.setWordWrap(True)
        self.feedback_label.setProperty(u"uiRole", u"muted")

        self.root_layout.addWidget(self.feedback_label)

        self.buttons_layout = QHBoxLayout()
        self.buttons_layout.setObjectName(u"buttons_layout")
        self.reset_button = QPushButton(ShortcutWindow)
        self.reset_button.setObjectName(u"reset_button")
        self.reset_button.setAutoDefault(False)

        self.buttons_layout.addWidget(self.reset_button)

        self.button_spacer = QSpacerItem(20, 0, QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)

        self.buttons_layout.addItem(self.button_spacer)

        self.apply_button = QPushButton(ShortcutWindow)
        self.apply_button.setObjectName(u"apply_button")
        self.apply_button.setProperty(u"uiRole", u"primary")
        self.apply_button.setAutoDefault(False)

        self.buttons_layout.addWidget(self.apply_button)

        self.close_button = QPushButton(ShortcutWindow)
        self.close_button.setObjectName(u"close_button")
        self.close_button.setAutoDefault(False)

        self.buttons_layout.addWidget(self.close_button)


        self.root_layout.addLayout(self.buttons_layout)

        self.root_layout.setStretch(1, 1)

        self.retranslateUi(ShortcutWindow)

        QMetaObject.connectSlotsByName(ShortcutWindow)
    # setupUi

    def retranslateUi(self, ShortcutWindow):
        ShortcutWindow.setWindowTitle(QCoreApplication.translate("ShortcutWindow", u"\u5feb\u6377\u952e", None))
        self.help_label.setText(QCoreApplication.translate("ShortcutWindow", u"\u70b9\u51fb\u5feb\u6377\u952e\u680f\u540e\u6309\u4e0b\u7ec4\u5408\u952e\uff0c\u6e05\u7a7a\u53ef\u53d6\u6d88\u7ed1\u5b9a\uff0c\u5e94\u7528\u540e\u751f\u6548\u3002\n"
"Ctrl+H \u56fa\u5b9a\u6253\u5f00\u6216\u9690\u85cf\u6b64\u7a97\u53e3\u3002\u62d6\u52a8\u7a97\u53e3\u5230\u4e3b\u7a97\u53e3\u4e24\u4fa7\u53ef\u81ea\u52a8\u5438\u9644\u3002", None))
        ___qtablewidgetitem = self.bindings_table.horizontalHeaderItem(0)
        ___qtablewidgetitem.setText(QCoreApplication.translate("ShortcutWindow", u"\u64cd\u4f5c", None))
        ___qtablewidgetitem1 = self.bindings_table.horizontalHeaderItem(1)
        ___qtablewidgetitem1.setText(QCoreApplication.translate("ShortcutWindow", u"\u5feb\u6377\u952e", None))
        self.feedback_label.setText(QCoreApplication.translate("ShortcutWindow", u"\u5feb\u6377\u952e\u4ec5\u5728\u4e3b\u7a97\u53e3\u64cd\u4f5c\u533a\u57df\u751f\u6548\uff0c\u7f16\u8f91\u7ed1\u5b9a\u65f6\u4e0d\u4f1a\u6267\u884c\u6d4b\u8bd5\u3002", None))
        self.reset_button.setText(QCoreApplication.translate("ShortcutWindow", u"\u6062\u590d\u9ed8\u8ba4", None))
        self.apply_button.setText(QCoreApplication.translate("ShortcutWindow", u"\u5e94\u7528\u5e76\u4fdd\u5b58", None))
        self.close_button.setText(QCoreApplication.translate("ShortcutWindow", u"\u5173\u95ed", None))
    # retranslateUi

