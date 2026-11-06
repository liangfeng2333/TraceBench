# -*- coding: utf-8 -*-

################################################################################
## Form generated from reading UI file 'config_editor.ui'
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
from PySide6.QtWidgets import (QAbstractItemView, QApplication, QCheckBox, QComboBox,
    QDialog, QFormLayout, QGridLayout, QGroupBox,
    QHBoxLayout, QHeaderView, QLabel, QLineEdit,
    QListWidget, QListWidgetItem, QPushButton, QSizePolicy,
    QSpacerItem, QSplitter, QTableWidget, QTableWidgetItem,
    QVBoxLayout, QWidget)

class Ui_ConfigEditorDialog(object):
    def setupUi(self, ConfigEditorDialog):
        if not ConfigEditorDialog.objectName():
            ConfigEditorDialog.setObjectName(u"ConfigEditorDialog")
        ConfigEditorDialog.resize(1160, 820)
        ConfigEditorDialog.setProperty(u"windowSurface", True)
        ConfigEditorDialog.setMinimumSize(QSize(960, 720))
        self.rootLayout = QVBoxLayout(ConfigEditorDialog)
        self.rootLayout.setSpacing(10)
        self.rootLayout.setObjectName(u"rootLayout")
        self.rootLayout.setContentsMargins(16, 16, 16, 16)
        self.projectGroup = QGroupBox(ConfigEditorDialog)
        self.projectGroup.setObjectName(u"projectGroup")
        sizePolicy = QSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Maximum)
        sizePolicy.setHorizontalStretch(0)
        sizePolicy.setVerticalStretch(0)
        sizePolicy.setHeightForWidth(self.projectGroup.sizePolicy().hasHeightForWidth())
        self.projectGroup.setSizePolicy(sizePolicy)
        self.projectForm = QGridLayout(self.projectGroup)
        self.projectForm.setObjectName(u"projectForm")
        self.projectNameLabel = QLabel(self.projectGroup)
        self.projectNameLabel.setObjectName(u"projectNameLabel")

        self.projectForm.addWidget(self.projectNameLabel, 0, 0, 1, 1)

        self.projectNameEdit = QLineEdit(self.projectGroup)
        self.projectNameEdit.setObjectName(u"projectNameEdit")

        self.projectForm.addWidget(self.projectNameEdit, 0, 1, 1, 1)

        self.versionLabel = QLabel(self.projectGroup)
        self.versionLabel.setObjectName(u"versionLabel")

        self.projectForm.addWidget(self.versionLabel, 0, 2, 1, 1)

        self.versionEdit = QLineEdit(self.projectGroup)
        self.versionEdit.setObjectName(u"versionEdit")
        self.versionEdit.setMaximumSize(QSize(160, 16777215))

        self.projectForm.addWidget(self.versionEdit, 0, 3, 1, 1)

        self.descriptionLabel = QLabel(self.projectGroup)
        self.descriptionLabel.setObjectName(u"descriptionLabel")

        self.projectForm.addWidget(self.descriptionLabel, 1, 0, 1, 1)

        self.descriptionEdit = QLineEdit(self.projectGroup)
        self.descriptionEdit.setObjectName(u"descriptionEdit")

        self.projectForm.addWidget(self.descriptionEdit, 1, 1, 1, 3)


        self.rootLayout.addWidget(self.projectGroup)

        self.editorSplitter = QSplitter(ConfigEditorDialog)
        self.editorSplitter.setObjectName(u"editorSplitter")
        self.editorSplitter.setOrientation(Qt.Orientation.Horizontal)
        self.itemsPane = QWidget(self.editorSplitter)
        self.itemsPane.setObjectName(u"itemsPane")
        self.itemsLayout = QVBoxLayout(self.itemsPane)
        self.itemsLayout.setObjectName(u"itemsLayout")
        self.itemsLayout.setContentsMargins(0, 0, 0, 0)
        self.itemsLabel = QLabel(self.itemsPane)
        self.itemsLabel.setObjectName(u"itemsLabel")
        self.itemsLabel.setProperty(u"uiRole", u"section")

        self.itemsLayout.addWidget(self.itemsLabel)

        self.itemList = QListWidget(self.itemsPane)
        self.itemList.setObjectName(u"itemList")

        self.itemsLayout.addWidget(self.itemList)

        self.itemButtonsLayout = QGridLayout()
        self.itemButtonsLayout.setObjectName(u"itemButtonsLayout")
        self.addItemButton = QPushButton(self.itemsPane)
        self.addItemButton.setObjectName(u"addItemButton")
        self.addItemButton.setAutoDefault(False)

        self.itemButtonsLayout.addWidget(self.addItemButton, 0, 0, 1, 1)

        self.copyItemButton = QPushButton(self.itemsPane)
        self.copyItemButton.setObjectName(u"copyItemButton")
        self.copyItemButton.setAutoDefault(False)

        self.itemButtonsLayout.addWidget(self.copyItemButton, 0, 1, 1, 1)

        self.deleteItemButton = QPushButton(self.itemsPane)
        self.deleteItemButton.setObjectName(u"deleteItemButton")
        self.deleteItemButton.setProperty(u"uiRole", u"danger")
        self.deleteItemButton.setAutoDefault(False)

        self.itemButtonsLayout.addWidget(self.deleteItemButton, 0, 2, 1, 1)

        self.moveUpButton = QPushButton(self.itemsPane)
        self.moveUpButton.setObjectName(u"moveUpButton")
        self.moveUpButton.setAutoDefault(False)

        self.itemButtonsLayout.addWidget(self.moveUpButton, 1, 0, 1, 1)

        self.moveDownButton = QPushButton(self.itemsPane)
        self.moveDownButton.setObjectName(u"moveDownButton")
        self.moveDownButton.setAutoDefault(False)

        self.itemButtonsLayout.addWidget(self.moveDownButton, 1, 1, 1, 1)


        self.itemsLayout.addLayout(self.itemButtonsLayout)

        self.editorSplitter.addWidget(self.itemsPane)
        self.detailsPane = QWidget(self.editorSplitter)
        self.detailsPane.setObjectName(u"detailsPane")
        self.detailsLayout = QVBoxLayout(self.detailsPane)
        self.detailsLayout.setObjectName(u"detailsLayout")
        self.detailsLayout.setContentsMargins(0, 0, 0, 0)
        self.itemGroup = QGroupBox(self.detailsPane)
        self.itemGroup.setObjectName(u"itemGroup")
        self.itemForm = QFormLayout(self.itemGroup)
        self.itemForm.setObjectName(u"itemForm")
        self.itemIdLabel = QLabel(self.itemGroup)
        self.itemIdLabel.setObjectName(u"itemIdLabel")

        self.itemForm.setWidget(0, QFormLayout.ItemRole.LabelRole, self.itemIdLabel)

        self.itemIdEdit = QLineEdit(self.itemGroup)
        self.itemIdEdit.setObjectName(u"itemIdEdit")
        self.itemIdEdit.setReadOnly(True)

        self.itemForm.setWidget(0, QFormLayout.ItemRole.FieldRole, self.itemIdEdit)

        self.itemNameLabel = QLabel(self.itemGroup)
        self.itemNameLabel.setObjectName(u"itemNameLabel")

        self.itemForm.setWidget(1, QFormLayout.ItemRole.LabelRole, self.itemNameLabel)

        self.itemNameEdit = QLineEdit(self.itemGroup)
        self.itemNameEdit.setObjectName(u"itemNameEdit")

        self.itemForm.setWidget(1, QFormLayout.ItemRole.FieldRole, self.itemNameEdit)

        self.stepLabel = QLabel(self.itemGroup)
        self.stepLabel.setObjectName(u"stepLabel")

        self.itemForm.setWidget(2, QFormLayout.ItemRole.LabelRole, self.stepLabel)

        self.stepControlsLayout = QHBoxLayout()
        self.stepControlsLayout.setObjectName(u"stepControlsLayout")
        self.stepCombo = QComboBox(self.itemGroup)
        self.stepCombo.setObjectName(u"stepCombo")

        self.stepControlsLayout.addWidget(self.stepCombo)

        self.editWorkflowButton = QPushButton(self.itemGroup)
        self.editWorkflowButton.setObjectName(u"editWorkflowButton")
        sizePolicy1 = QSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
        sizePolicy1.setHorizontalStretch(0)
        sizePolicy1.setVerticalStretch(0)
        sizePolicy1.setHeightForWidth(self.editWorkflowButton.sizePolicy().hasHeightForWidth())
        self.editWorkflowButton.setSizePolicy(sizePolicy1)
        self.editWorkflowButton.setAutoDefault(False)

        self.stepControlsLayout.addWidget(self.editWorkflowButton)


        self.itemForm.setLayout(2, QFormLayout.ItemRole.FieldRole, self.stepControlsLayout)

        self.itemOptionsLayout = QHBoxLayout()
        self.itemOptionsLayout.setObjectName(u"itemOptionsLayout")
        self.defaultSelectedCheckBox = QCheckBox(self.itemGroup)
        self.defaultSelectedCheckBox.setObjectName(u"defaultSelectedCheckBox")
        self.defaultSelectedCheckBox.setChecked(True)

        self.itemOptionsLayout.addWidget(self.defaultSelectedCheckBox)

        self.pauseOnFailureCheckBox = QCheckBox(self.itemGroup)
        self.pauseOnFailureCheckBox.setObjectName(u"pauseOnFailureCheckBox")
        self.pauseOnFailureCheckBox.setChecked(True)

        self.itemOptionsLayout.addWidget(self.pauseOnFailureCheckBox)

        self.itemOptionsSpacer = QSpacerItem(40, 20, QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)

        self.itemOptionsLayout.addItem(self.itemOptionsSpacer)


        self.itemForm.setLayout(3, QFormLayout.ItemRole.FieldRole, self.itemOptionsLayout)

        self.powerOnLayout = QHBoxLayout()
        self.powerOnLayout.setSpacing(4)
        self.powerOnLayout.setObjectName(u"powerOnLayout")
        self.powerOnCheckBox = QCheckBox(self.itemGroup)
        self.powerOnCheckBox.setObjectName(u"powerOnCheckBox")

        self.powerOnLayout.addWidget(self.powerOnCheckBox)

        self.powerOnChannelCombo = QComboBox(self.itemGroup)
        self.powerOnChannelCombo.setObjectName(u"powerOnChannelCombo")
        self.powerOnChannelCombo.setMaximumSize(QSize(90, 16777215))

        self.powerOnLayout.addWidget(self.powerOnChannelCombo)

        self.powerOnVoltageEdit = QLineEdit(self.itemGroup)
        self.powerOnVoltageEdit.setObjectName(u"powerOnVoltageEdit")
        self.powerOnVoltageEdit.setMinimumSize(QSize(65, 0))
        self.powerOnVoltageEdit.setMaximumSize(QSize(80, 16777215))

        self.powerOnLayout.addWidget(self.powerOnVoltageEdit)

        self.powerOnCurrentEdit = QLineEdit(self.itemGroup)
        self.powerOnCurrentEdit.setObjectName(u"powerOnCurrentEdit")
        self.powerOnCurrentEdit.setMinimumSize(QSize(65, 0))
        self.powerOnCurrentEdit.setMaximumSize(QSize(80, 16777215))

        self.powerOnLayout.addWidget(self.powerOnCurrentEdit)

        self.powerOnEndSpacer = QSpacerItem(0, 0, QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)

        self.powerOnLayout.addItem(self.powerOnEndSpacer)


        self.itemForm.setLayout(4, QFormLayout.ItemRole.FieldRole, self.powerOnLayout)

        self.powerOffLayout = QHBoxLayout()
        self.powerOffLayout.setSpacing(4)
        self.powerOffLayout.setObjectName(u"powerOffLayout")
        self.powerOffCheckBox = QCheckBox(self.itemGroup)
        self.powerOffCheckBox.setObjectName(u"powerOffCheckBox")

        self.powerOffLayout.addWidget(self.powerOffCheckBox)

        self.powerOffChannelCombo = QComboBox(self.itemGroup)
        self.powerOffChannelCombo.setObjectName(u"powerOffChannelCombo")
        self.powerOffChannelCombo.setMaximumSize(QSize(90, 16777215))

        self.powerOffLayout.addWidget(self.powerOffChannelCombo)

        self.powerOffEndSpacer = QSpacerItem(0, 0, QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)

        self.powerOffLayout.addItem(self.powerOffEndSpacer)


        self.itemForm.setLayout(5, QFormLayout.ItemRole.FieldRole, self.powerOffLayout)


        self.detailsLayout.addWidget(self.itemGroup)

        self.parametersLabel = QLabel(self.detailsPane)
        self.parametersLabel.setObjectName(u"parametersLabel")
        self.parametersLabel.setProperty(u"uiRole", u"section")

        self.detailsLayout.addWidget(self.parametersLabel)

        self.parameterTable = QTableWidget(self.detailsPane)
        if (self.parameterTable.columnCount() < 3):
            self.parameterTable.setColumnCount(3)
        __qtablewidgetitem = QTableWidgetItem()
        self.parameterTable.setHorizontalHeaderItem(0, __qtablewidgetitem)
        __qtablewidgetitem1 = QTableWidgetItem()
        self.parameterTable.setHorizontalHeaderItem(1, __qtablewidgetitem1)
        __qtablewidgetitem2 = QTableWidgetItem()
        self.parameterTable.setHorizontalHeaderItem(2, __qtablewidgetitem2)
        self.parameterTable.setObjectName(u"parameterTable")
        self.parameterTable.setAlternatingRowColors(True)
        self.parameterTable.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)

        self.detailsLayout.addWidget(self.parameterTable)

        self.parameterButtonsLayout = QHBoxLayout()
        self.parameterButtonsLayout.setObjectName(u"parameterButtonsLayout")
        self.addParameterButton = QPushButton(self.detailsPane)
        self.addParameterButton.setObjectName(u"addParameterButton")
        self.addParameterButton.setAutoDefault(False)

        self.parameterButtonsLayout.addWidget(self.addParameterButton)

        self.deleteParameterButton = QPushButton(self.detailsPane)
        self.deleteParameterButton.setObjectName(u"deleteParameterButton")
        self.deleteParameterButton.setProperty(u"uiRole", u"danger")
        self.deleteParameterButton.setAutoDefault(False)

        self.parameterButtonsLayout.addWidget(self.deleteParameterButton)

        self.parameterSpacer = QSpacerItem(40, 20, QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)

        self.parameterButtonsLayout.addItem(self.parameterSpacer)


        self.detailsLayout.addLayout(self.parameterButtonsLayout)

        self.parameterHint = QLabel(self.detailsPane)
        self.parameterHint.setObjectName(u"parameterHint")
        self.parameterHint.setWordWrap(True)
        self.parameterHint.setProperty(u"uiRole", u"muted")

        self.detailsLayout.addWidget(self.parameterHint)

        self.editorSplitter.addWidget(self.detailsPane)

        self.rootLayout.addWidget(self.editorSplitter)

        self.footerLayout = QHBoxLayout()
        self.footerLayout.setObjectName(u"footerLayout")
        self.pathLabel = QLabel(ConfigEditorDialog)
        self.pathLabel.setObjectName(u"pathLabel")
        self.pathLabel.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.pathLabel.setProperty(u"uiRole", u"muted")
        self.pathLabel.setWordWrap(False)

        self.footerLayout.addWidget(self.pathLabel)

        self.footerSpacer = QSpacerItem(40, 20, QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)

        self.footerLayout.addItem(self.footerSpacer)

        self.cancelButton = QPushButton(ConfigEditorDialog)
        self.cancelButton.setObjectName(u"cancelButton")
        self.cancelButton.setAutoDefault(False)

        self.footerLayout.addWidget(self.cancelButton)

        self.saveButton = QPushButton(ConfigEditorDialog)
        self.saveButton.setObjectName(u"saveButton")
        self.saveButton.setProperty(u"uiRole", u"primary")

        self.footerLayout.addWidget(self.saveButton)


        self.rootLayout.addLayout(self.footerLayout)


        self.retranslateUi(ConfigEditorDialog)

        self.saveButton.setDefault(True)


        QMetaObject.connectSlotsByName(ConfigEditorDialog)
    # setupUi

    def retranslateUi(self, ConfigEditorDialog):
        ConfigEditorDialog.setWindowTitle(QCoreApplication.translate("ConfigEditorDialog", u"\u9879\u76ee\u914d\u7f6e", None))
        self.projectGroup.setTitle(QCoreApplication.translate("ConfigEditorDialog", u"\u5f53\u524d\u9879\u76ee", None))
        self.projectNameLabel.setText(QCoreApplication.translate("ConfigEditorDialog", u"\u9879\u76ee\u540d\u79f0", None))
        self.versionLabel.setText(QCoreApplication.translate("ConfigEditorDialog", u"\u7248\u672c", None))
        self.descriptionLabel.setText(QCoreApplication.translate("ConfigEditorDialog", u"\u8bf4\u660e", None))
        self.itemsLabel.setText(QCoreApplication.translate("ConfigEditorDialog", u"\u6d4b\u8bd5\u9879\u76ee\uff08\u6309\u5217\u8868\u987a\u5e8f\u6267\u884c\uff09", None))
        self.addItemButton.setText(QCoreApplication.translate("ConfigEditorDialog", u"\u65b0\u589e", None))
        self.copyItemButton.setText(QCoreApplication.translate("ConfigEditorDialog", u"\u590d\u5236", None))
        self.deleteItemButton.setText(QCoreApplication.translate("ConfigEditorDialog", u"\u5220\u9664", None))
        self.moveUpButton.setText(QCoreApplication.translate("ConfigEditorDialog", u"\u4e0a\u79fb", None))
        self.moveDownButton.setText(QCoreApplication.translate("ConfigEditorDialog", u"\u4e0b\u79fb", None))
        self.itemGroup.setTitle(QCoreApplication.translate("ConfigEditorDialog", u"\u6d4b\u8bd5\u9879", None))
        self.itemIdLabel.setText(QCoreApplication.translate("ConfigEditorDialog", u"\u552f\u4e00 ID", None))
        self.itemNameLabel.setText(QCoreApplication.translate("ConfigEditorDialog", u"\u663e\u793a\u540d\u79f0", None))
        self.stepLabel.setText(QCoreApplication.translate("ConfigEditorDialog", u"\u6d4b\u8bd5\u65b9\u6cd5", None))
        self.editWorkflowButton.setText(QCoreApplication.translate("ConfigEditorDialog", u"\u7f16\u8f91\u6d41\u7a0b...", None))
        self.defaultSelectedCheckBox.setText(QCoreApplication.translate("ConfigEditorDialog", u"\u9ed8\u8ba4\u9009\u4e2d", None))
#if QT_CONFIG(tooltip)
        self.defaultSelectedCheckBox.setToolTip(QCoreApplication.translate("ConfigEditorDialog", u"\u53d6\u6d88\u540e\uff0c\u5bfc\u5165\u914d\u7f6e\u65f6\u8be5\u9879\u4f4d\u4e8e\u5f85\u6d4b\u9879\u4e2d\uff1b\u4ecd\u53ef\u624b\u52a8\u52a0\u5165\u6d4b\u8bd5\u9879", None))
#endif // QT_CONFIG(tooltip)
        self.pauseOnFailureCheckBox.setText(QCoreApplication.translate("ConfigEditorDialog", u"\u5931\u8d25\u6682\u505c", None))
#if QT_CONFIG(tooltip)
        self.pauseOnFailureCheckBox.setToolTip(QCoreApplication.translate("ConfigEditorDialog", u"\u53d6\u6d88\u540e\uff0c\u8be5\u6d4b\u8bd5\u9879\u5931\u8d25\u65f6\u7ee7\u7eed\u6267\u884c\u4e0b\u4e00\u9879\uff1b\u5355\u72ec\u6d4b\u8bd5\u4ecd\u5728\u5b8c\u6210\u540e\u6682\u505c", None))
#endif // QT_CONFIG(tooltip)
        self.powerOnCheckBox.setText(QCoreApplication.translate("ConfigEditorDialog", u"\u5f00\u542f\u7535\u6e90", None))
#if QT_CONFIG(tooltip)
        self.powerOnCheckBox.setToolTip(QCoreApplication.translate("ConfigEditorDialog", u"\u6d4b\u8bd5\u6b64\u9879\u524d\u8bbe\u7f6e\u7535\u538b\u3001\u9650\u6d41\u5e76\u5f00\u542f\u6240\u9009\u901a\u9053\uff1b\u7535\u6e90\u672a\u8fde\u63a5\u6216\u64cd\u4f5c\u5931\u8d25\u65f6\u7ee7\u7eed\u6d4b\u8bd5", None))
#endif // QT_CONFIG(tooltip)
#if QT_CONFIG(tooltip)
        self.powerOnChannelCombo.setToolTip(QCoreApplication.translate("ConfigEditorDialog", u"\u5f00\u542f\u7535\u6e90\u7684\u901a\u9053\uff081\uff5e3\uff09", None))
#endif // QT_CONFIG(tooltip)
        self.powerOnVoltageEdit.setPlaceholderText(QCoreApplication.translate("ConfigEditorDialog", u"\u7535\u538b(V)", None))
#if QT_CONFIG(tooltip)
        self.powerOnVoltageEdit.setToolTip(QCoreApplication.translate("ConfigEditorDialog", u"\u5f00\u542f\u8f93\u51fa\u524d\u8bbe\u7f6e\u7684\u7535\u538b\uff0c\u5355\u4f4d V\uff1b\u5177\u4f53\u8303\u56f4\u7531\u7535\u6e90\u578b\u53f7\u548c\u901a\u9053\u51b3\u5b9a", None))
#endif // QT_CONFIG(tooltip)
        self.powerOnCurrentEdit.setPlaceholderText(QCoreApplication.translate("ConfigEditorDialog", u"\u9650\u6d41(A)", None))
#if QT_CONFIG(tooltip)
        self.powerOnCurrentEdit.setToolTip(QCoreApplication.translate("ConfigEditorDialog", u"\u5f00\u542f\u8f93\u51fa\u524d\u8bbe\u7f6e\u7684\u9650\u6d41\uff0c\u5355\u4f4d A\uff1b\u7559\u7a7a\u4fdd\u6301\u539f\u8bbe\u7f6e\uff0c\u5177\u4f53\u8303\u56f4\u7531\u7535\u6e90\u578b\u53f7\u548c\u901a\u9053\u51b3\u5b9a", None))
#endif // QT_CONFIG(tooltip)
        self.powerOffCheckBox.setText(QCoreApplication.translate("ConfigEditorDialog", u"\u5173\u95ed\u7535\u6e90", None))
#if QT_CONFIG(tooltip)
        self.powerOffCheckBox.setToolTip(QCoreApplication.translate("ConfigEditorDialog", u"\u6b64\u9879\u6d4b\u8bd5\u6b63\u5e38\u5b8c\u6210\u540e\u5173\u95ed\u6240\u9009\u901a\u9053\uff1b\u6d4b\u8bd5\u62a5\u9519\u6216\u53d6\u6d88\u65f6\u4fdd\u6301\u8f93\u51fa\u72b6\u6001\uff0c\u7535\u6e90\u64cd\u4f5c\u5931\u8d25\u4e0d\u5f71\u54cd\u6d4b\u8bd5", None))
#endif // QT_CONFIG(tooltip)
#if QT_CONFIG(tooltip)
        self.powerOffChannelCombo.setToolTip(QCoreApplication.translate("ConfigEditorDialog", u"\u5173\u95ed\u7535\u6e90\u7684\u901a\u9053\uff081\uff5e3\uff09", None))
#endif // QT_CONFIG(tooltip)
        self.parametersLabel.setText(QCoreApplication.translate("ConfigEditorDialog", u"\u6d4b\u8bd5\u53c2\u6570", None))
        ___qtablewidgetitem = self.parameterTable.horizontalHeaderItem(0)
        ___qtablewidgetitem.setText(QCoreApplication.translate("ConfigEditorDialog", u"\u53c2\u6570", None))
        ___qtablewidgetitem1 = self.parameterTable.horizontalHeaderItem(1)
        ___qtablewidgetitem1.setText(QCoreApplication.translate("ConfigEditorDialog", u"\u503c", None))
        ___qtablewidgetitem2 = self.parameterTable.horizontalHeaderItem(2)
        ___qtablewidgetitem2.setText(QCoreApplication.translate("ConfigEditorDialog", u"\u5355\u4f4d", None))
        self.addParameterButton.setText(QCoreApplication.translate("ConfigEditorDialog", u"\u6dfb\u52a0\u53c2\u6570", None))
        self.deleteParameterButton.setText(QCoreApplication.translate("ConfigEditorDialog", u"\u79fb\u9664\u53c2\u6570", None))
        self.parameterHint.setText(QCoreApplication.translate("ConfigEditorDialog", u"\u591a\u4e2a\u6570\u503c\u7528\u82f1\u6587\u9017\u53f7\u5206\u9694\uff1b\u590d\u6742\u53c2\u6570\u53ef\u586b\u5199 YAML \u5217\u8868\u6216\u5bf9\u8c61\u3002", None))
        self.pathLabel.setText(QCoreApplication.translate("ConfigEditorDialog", u"\u672a\u5173\u8054\u6587\u4ef6", None))
        self.cancelButton.setText(QCoreApplication.translate("ConfigEditorDialog", u"\u53d6\u6d88", None))
        self.saveButton.setText(QCoreApplication.translate("ConfigEditorDialog", u"\u6821\u9a8c\u5e76\u4fdd\u5b58", None))
    # retranslateUi

