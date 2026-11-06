# -*- coding: utf-8 -*-

################################################################################
## Form generated from reading UI file 'select.ui'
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
from PySide6.QtWidgets import (QAbstractItemView, QApplication, QHBoxLayout, QLabel,
    QListWidget, QListWidgetItem, QPushButton, QSizePolicy,
    QSpacerItem, QVBoxLayout, QWidget)

class Ui_Form(object):
    def setupUi(self, Form):
        if not Form.objectName():
            Form.setObjectName(u"Form")
        Form.resize(611, 423)
        Form.setProperty(u"windowSurface", True)
        Form.setMinimumSize(QSize(720, 460))
        self.rootLayout = QVBoxLayout(Form)
        self.rootLayout.setSpacing(10)
        self.rootLayout.setObjectName(u"rootLayout")
        self.rootLayout.setContentsMargins(16, 16, 16, 16)
        self.horizontalLayout = QHBoxLayout()
        self.horizontalLayout.setObjectName(u"horizontalLayout")
        self.verticalLayout = QVBoxLayout()
        self.verticalLayout.setObjectName(u"verticalLayout")
        self.label = QLabel(Form)
        self.label.setObjectName(u"label")
        self.label.setProperty(u"uiRole", u"section")

        self.verticalLayout.addWidget(self.label)

        self.listWidget = QListWidget(Form)
        QListWidgetItem(self.listWidget)
        QListWidgetItem(self.listWidget)
        QListWidgetItem(self.listWidget)
        QListWidgetItem(self.listWidget)
        QListWidgetItem(self.listWidget)
        self.listWidget.setObjectName(u"listWidget")
        self.listWidget.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)

        self.verticalLayout.addWidget(self.listWidget)


        self.horizontalLayout.addLayout(self.verticalLayout)

        self.verticalLayout_3 = QVBoxLayout()
        self.verticalLayout_3.setObjectName(u"verticalLayout_3")
        self.pushButton = QPushButton(Form)
        self.pushButton.setObjectName(u"pushButton")
        self.pushButton.setAutoDefault(False)

        self.verticalLayout_3.addWidget(self.pushButton)

        self.pushButton_2 = QPushButton(Form)
        self.pushButton_2.setObjectName(u"pushButton_2")
        self.pushButton_2.setAutoDefault(False)

        self.verticalLayout_3.addWidget(self.pushButton_2)

        self.pushButton_3 = QPushButton(Form)
        self.pushButton_3.setObjectName(u"pushButton_3")
        self.pushButton_3.setAutoDefault(False)

        self.verticalLayout_3.addWidget(self.pushButton_3)

        self.pushButton_4 = QPushButton(Form)
        self.pushButton_4.setObjectName(u"pushButton_4")
        self.pushButton_4.setAutoDefault(False)

        self.verticalLayout_3.addWidget(self.pushButton_4)


        self.horizontalLayout.addLayout(self.verticalLayout_3)

        self.verticalLayout_2 = QVBoxLayout()
        self.verticalLayout_2.setObjectName(u"verticalLayout_2")
        self.label_2 = QLabel(Form)
        self.label_2.setObjectName(u"label_2")
        self.label_2.setProperty(u"uiRole", u"section")

        self.verticalLayout_2.addWidget(self.label_2)

        self.listWidget_2 = QListWidget(Form)
        QListWidgetItem(self.listWidget_2)
        QListWidgetItem(self.listWidget_2)
        QListWidgetItem(self.listWidget_2)
        QListWidgetItem(self.listWidget_2)
        QListWidgetItem(self.listWidget_2)
        self.listWidget_2.setObjectName(u"listWidget_2")
        self.listWidget_2.setAcceptDrops(True)
        self.listWidget_2.setDragEnabled(True)
        self.listWidget_2.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
        self.listWidget_2.setDefaultDropAction(Qt.DropAction.MoveAction)
        self.listWidget_2.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)

        self.verticalLayout_2.addWidget(self.listWidget_2)


        self.horizontalLayout.addLayout(self.verticalLayout_2)


        self.rootLayout.addLayout(self.horizontalLayout)

        self.buttonLayout = QHBoxLayout()
        self.buttonLayout.setObjectName(u"buttonLayout")
        self.buttonSpacer = QSpacerItem(40, 20, QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)

        self.buttonLayout.addItem(self.buttonSpacer)

        self.defaultButton = QPushButton(Form)
        self.defaultButton.setObjectName(u"defaultButton")
        self.defaultButton.setAutoDefault(False)

        self.buttonLayout.addWidget(self.defaultButton)

        self.confirmButton = QPushButton(Form)
        self.confirmButton.setObjectName(u"confirmButton")
        self.confirmButton.setProperty(u"uiRole", u"primary")
        self.confirmButton.setAutoDefault(False)

        self.buttonLayout.addWidget(self.confirmButton)


        self.rootLayout.addLayout(self.buttonLayout)


        self.retranslateUi(Form)
        self.listWidget.itemSelectionChanged.connect(self.listWidget_2.clearSelection)
        self.listWidget_2.itemSelectionChanged.connect(self.listWidget.clearSelection)

        QMetaObject.connectSlotsByName(Form)
    # setupUi

    def retranslateUi(self, Form):
        Form.setWindowTitle(QCoreApplication.translate("Form", u"Form", None))
        self.label.setText(QCoreApplication.translate("Form", u"\u53ef\u9009\u6d4b\u8bd5\u9879", None))

        __sortingEnabled = self.listWidget.isSortingEnabled()
        self.listWidget.setSortingEnabled(False)
        ___qlistwidgetitem = self.listWidget.item(0)
        ___qlistwidgetitem.setText(QCoreApplication.translate("Form", u"\u65b0\u5efa\u9879\u76ee", None))
        ___qlistwidgetitem1 = self.listWidget.item(1)
        ___qlistwidgetitem1.setText(QCoreApplication.translate("Form", u"\u65b0\u5efa\u9879\u76ee", None))
        ___qlistwidgetitem2 = self.listWidget.item(2)
        ___qlistwidgetitem2.setText(QCoreApplication.translate("Form", u"\u65b0\u5efa\u9879\u76ee", None))
        ___qlistwidgetitem3 = self.listWidget.item(3)
        ___qlistwidgetitem3.setText(QCoreApplication.translate("Form", u"\u65b0\u5efa\u9879\u76ee", None))
        ___qlistwidgetitem4 = self.listWidget.item(4)
        ___qlistwidgetitem4.setText(QCoreApplication.translate("Form", u"\u65b0\u5efa\u9879\u76ee", None))
        self.listWidget.setSortingEnabled(__sortingEnabled)

        self.pushButton.setText(QCoreApplication.translate("Form", u"<", None))
#if QT_CONFIG(tooltip)
        self.pushButton.setToolTip(QCoreApplication.translate("Form", u"\u79fb\u9664\u6240\u9009\u6d4b\u8bd5\u9879", None))
#endif // QT_CONFIG(tooltip)
        self.pushButton_2.setText(QCoreApplication.translate("Form", u"<<", None))
#if QT_CONFIG(tooltip)
        self.pushButton_2.setToolTip(QCoreApplication.translate("Form", u"\u79fb\u9664\u5168\u90e8\u6d4b\u8bd5\u9879", None))
#endif // QT_CONFIG(tooltip)
        self.pushButton_3.setText(QCoreApplication.translate("Form", u">", None))
#if QT_CONFIG(tooltip)
        self.pushButton_3.setToolTip(QCoreApplication.translate("Form", u"\u6dfb\u52a0\u6240\u9009\u6d4b\u8bd5\u9879", None))
#endif // QT_CONFIG(tooltip)
        self.pushButton_4.setText(QCoreApplication.translate("Form", u">>", None))
#if QT_CONFIG(tooltip)
        self.pushButton_4.setToolTip(QCoreApplication.translate("Form", u"\u6dfb\u52a0\u5168\u90e8\u6d4b\u8bd5\u9879", None))
#endif // QT_CONFIG(tooltip)
        self.label_2.setText(QCoreApplication.translate("Form", u"\u6d4b\u8bd5\u9879\uff08\u62d6\u52a8\u8c03\u6574\u987a\u5e8f\uff09", None))

        __sortingEnabled1 = self.listWidget_2.isSortingEnabled()
        self.listWidget_2.setSortingEnabled(False)
        ___qlistwidgetitem5 = self.listWidget_2.item(0)
        ___qlistwidgetitem5.setText(QCoreApplication.translate("Form", u"\u65b0\u5efa\u9879\u76ee", None))
        ___qlistwidgetitem6 = self.listWidget_2.item(1)
        ___qlistwidgetitem6.setText(QCoreApplication.translate("Form", u"\u65b0\u5efa\u9879\u76ee", None))
        ___qlistwidgetitem7 = self.listWidget_2.item(2)
        ___qlistwidgetitem7.setText(QCoreApplication.translate("Form", u"\u65b0\u5efa\u9879\u76ee", None))
        ___qlistwidgetitem8 = self.listWidget_2.item(3)
        ___qlistwidgetitem8.setText(QCoreApplication.translate("Form", u"\u65b0\u5efa\u9879\u76ee", None))
        ___qlistwidgetitem9 = self.listWidget_2.item(4)
        ___qlistwidgetitem9.setText(QCoreApplication.translate("Form", u"\u65b0\u5efa\u9879\u76ee", None))
        self.listWidget_2.setSortingEnabled(__sortingEnabled1)

#if QT_CONFIG(tooltip)
        self.listWidget_2.setToolTip(QCoreApplication.translate("Form", u"\u62d6\u52a8\u6d4b\u8bd5\u9879\u53ef\u4fee\u6539\u754c\u9762\u663e\u793a\u548c\u6d4b\u8bd5\u6267\u884c\u987a\u5e8f\uff1b\u4f9d\u8d56\u9879\u5fc5\u987b\u6392\u5728\u8ba1\u7b97\u6b65\u9aa4\u4e4b\u524d", None))
#endif // QT_CONFIG(tooltip)
        self.defaultButton.setText(QCoreApplication.translate("Form", u"\u9ed8\u8ba4", None))
#if QT_CONFIG(tooltip)
        self.defaultButton.setToolTip(QCoreApplication.translate("Form", u"\u6062\u590d\u9879\u76ee\u914d\u7f6e\u4e2d\u52fe\u9009\u201c\u9ed8\u8ba4\u9009\u4e2d\u201d\u7684\u6d4b\u8bd5\u9879\u53ca\u5176\u539f\u59cb\u987a\u5e8f", None))
#endif // QT_CONFIG(tooltip)
        self.confirmButton.setText(QCoreApplication.translate("Form", u"\u786e\u5b9a", None))
    # retranslateUi

