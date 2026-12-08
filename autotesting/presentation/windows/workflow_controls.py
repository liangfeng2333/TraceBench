"""流程编辑器使用的分类检索、取值、条件、门限和表格控件。"""

import ast
from copy import deepcopy

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (QApplication, QCheckBox, QComboBox, QDialog, QDialogButtonBox,
    QFormLayout, QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem, QPushButton, QPlainTextEdit,
    QStackedWidget, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget, QSizePolicy)

from autotesting.application.workflow_expressions import Expression, TYPE_LABELS, ValueType, value_type
from autotesting.application.workflow_inputs import parse_input_text,validate_input_value
from autotesting.application.workflow_schema import CATEGORIES, search_actions
from autotesting.domain.models import ConfigurationError, POWER_SAMPLE_CHANNELS
from autotesting.presentation.windows.workflow_expression_edit import ExpressionEdit
from autotesting.presentation.windows.combo_wheel_guard import ScrollSafeComboBox
from autotesting.application.workflow_text import RUNTIME_TEXT_DEFAULTS
from autotesting.presentation.theme import set_role, space_rows


class ActionPicker(QDialog):
    def __init__(self, location, in_loop=False, parent=None):
        super().__init__(parent)
        self.setWindowTitle("添加步骤")
        self.resize(850, 510)
        self.selected_action = None
        self.in_loop = in_loop
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(10)
        layout.addWidget(QLabel("添加到：" + location))
        self.search = QLineEdit()
        self.search.setPlaceholderText("搜索步骤，例如：频率、峰值、RBW、双音、循环、功耗")
        self.search.setClearButtonEnabled(True)
        layout.addWidget(self.search)
        row = QHBoxLayout()
        self.categories = QListWidget()
        self.categories.setUniformItemSizes(True)
        space_rows(self.categories)
        self.categories.addItems(["全部步骤", *CATEGORIES])
        self.categories.setMaximumWidth(140)
        row.addWidget(self.categories)
        self.results = QListWidget()
        row.addWidget(self.results, 2)
        self.description = QLabel()
        self.description.setWordWrap(True)
        self.description.setMinimumWidth(200)
        self.description.setAlignment(Qt.AlignmentFlag.AlignTop)
        set_role(self.description, "hint")
        row.addWidget(self.description, 1)
        layout.addLayout(row)
        self.buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        self.buttons.button(QDialogButtonBox.StandardButton.Ok).setText("添加步骤")
        self.buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("取消")
        set_role(self.buttons.button(QDialogButtonBox.StandardButton.Ok), "primary")
        self.buttons.accepted.connect(self.choose)
        self.buttons.rejected.connect(self.reject)
        layout.addWidget(self.buttons)
        self.search.textChanged.connect(self.refresh)
        self.categories.currentRowChanged.connect(self.refresh)
        self.results.currentItemChanged.connect(self.describe)
        self.results.itemDoubleClicked.connect(lambda _: self.choose())
        self.categories.setCurrentRow(0)
        self.search.setFocus()

    def refresh(self, *_):
        self.results.clear()
        category = self.categories.currentItem().text() if self.categories.currentRow() > 0 else None
        for key, action in search_actions(self.search.text(), category):
            item = QListWidgetItem(f"{action.label}  ·  {action.category}")
            item.setData(Qt.ItemDataRole.UserRole, key)
            item.setData(Qt.ItemDataRole.UserRole + 1, action.description or f"添加“{action.label}”，通过右侧表单设置参数。")
            if key == "break" and not self.in_loop:
                item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEnabled)
                item.setToolTip("退出循环只能添加到循环内部")
            self.results.addItem(item)
        first = next((self.results.item(i) for i in range(self.results.count())
                      if self.results.item(i).flags() & Qt.ItemFlag.ItemIsEnabled), None)
        self.results.setCurrentItem(first)
        self.describe(first)

    def describe(self, item, *_):
        self.description.setText(item.data(Qt.ItemDataRole.UserRole + 1) if item else "没有匹配的步骤，请换一个关键词。")
        self.buttons.button(QDialogButtonBox.StandardButton.Ok).setEnabled(item is not None)

    def choose(self):
        item = self.results.currentItem()
        if item and item.flags() & Qt.ItemFlag.ItemIsEnabled:
            self.selected_action = item.data(Qt.ItemDataRole.UserRole)
            self.accept()


class DirectoryEditor(QWidget):
    """电脑本地保存目录，保留手工路径输入和浏览选择两种方式。"""

    def __init__(self, value="", parent=None):
        super().__init__(parent)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.edit = QLineEdit(value)
        self.edit.setPlaceholderText("留空保存到应用数据目录下的 captures")
        layout.addWidget(self.edit, 1)
        self.browse = QPushButton("浏览…")
        self.browse.clicked.connect(self._browse)
        layout.addWidget(self.browse)

    def _browse(self):
        from PySide6.QtWidgets import QFileDialog
        path = QFileDialog.getExistingDirectory(self, "选择电脑保存目录", self.text())
        if path:
            self.setText(path)

    def text(self):
        return self.edit.text()

    def setText(self, text):
        self.edit.setText(text)


class ValueEditor(QWidget):
    changed = Signal()

    def __init__(self, value, symbols, labels=None, inputs=(), expected="number", unit="", choices=(), storage="expression", parent=None):
        super().__init__(parent)
        self.symbols, self.labels = symbols, labels or {}
        self.expected, self.storage, self.choices = expected, storage, choices
        self.input_names = set(inputs)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        row = QHBoxLayout()
        self.mode = ScrollSafeComboBox()
        self.mode.setMaximumWidth(100)
        for title, key in (("固定值", "fixed"), ("流程参数", "input"), ("步骤结果", "result"), ("公式", "formula")):
            self.mode.addItem(title, key)
        row.addWidget(self.mode)
        self.stack = QStackedWidget()
        self.fixed = ScrollSafeComboBox() if choices else QCheckBox("开启") if expected == "boolean" else QLineEdit()
        self.fixed.setMinimumHeight(28)
        if choices:
            for title, key in choices:
                self.fixed.addItem(title, key)
        self.reference = ScrollSafeComboBox()
        self.reference.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.reference.setMinimumContentsLength(10)
        self.reference.setSizePolicy(QSizePolicy.Policy.Ignored,QSizePolicy.Policy.Fixed)
        self.reference.setMinimumHeight(28)
        self.mode.setMinimumHeight(28)
        self.formula = ExpressionEdit("",symbols)
        self.formula.setMinimumHeight(28)
        self.formula.setPlaceholderText("例如：峰值结果 - 输入功率；可从下方插入数据")
        self.stack.addWidget(self.fixed)
        self.stack.addWidget(self.reference)
        self.stack.addWidget(self.formula)
        row.addWidget(self.stack, 1)
        self.unit = ScrollSafeComboBox()
        if unit in {"Hz", "kHz", "MHz", "GHz"}:
            for name in ("Hz", "kHz", "MHz", "GHz"):
                self.unit.addItem(name)
        elif unit:
            self.unit.addItem(unit)
        self.base_unit = unit
        self.unit.setCurrentText(unit)
        self.unit.setVisible(bool(unit))
        row.addWidget(self.unit)
        layout.addLayout(row)
        self.feedback = QLabel()
        self.feedback.setWordWrap(True)
        layout.addWidget(self.feedback)
        self.insert = ScrollSafeComboBox()
        self.insert.setMinimumHeight(28)
        self.insert.setSizePolicy(QSizePolicy.Policy.Ignored,QSizePolicy.Policy.Fixed)
        self.insert.addItem("插入参数 / 结果…", None)
        for key in symbols:
            self.insert.addItem(self.labels.get(key, key), key)
        layout.addWidget(self.insert)
        self.insert.currentIndexChanged.connect(self.insert_reference)
        self.mode.currentIndexChanged.connect(self.switch)
        self.reference.currentIndexChanged.connect(lambda _: self.changed.emit())
        self.formula.textChanged.connect(lambda _: self.changed.emit())
        if isinstance(self.fixed, QLineEdit): self.fixed.textChanged.connect(lambda _: self.changed.emit())
        elif isinstance(self.fixed, QCheckBox): self.fixed.toggled.connect(lambda _: self.changed.emit())
        else: self.fixed.currentIndexChanged.connect(lambda _: self.changed.emit())
        self.changed.connect(self.validate_value)
        self.unit.currentIndexChanged.connect(lambda _: self.changed.emit())
        self.setValue(value)

    def switch(self, *_):
        mode = self.mode.currentData()
        previous = self.reference.currentData()
        self.reference.blockSignals(True)
        self.reference.clear()
        for key, info in self.symbols.items():
            if (key in self.input_names) != (mode == "input"):
                continue
            if self.choices and key in RUNTIME_TEXT_DEFAULTS and info.kind == "text" and key not in self.input_names:
                # 时间、序列号等公共文本不能充当门限模式、仪器模式等枚举选项。
                continue
            if self.expected and info.kind not in {self.expected, "unknown"}:
                continue
            self.reference.addItem(self.labels.get(key, key), key)
        if previous is not None:
            self.reference.setCurrentIndex(self.reference.findData(previous))
        source = "流程参数" if mode == "input" else "步骤结果"
        self.reference.setPlaceholderText(f"没有类型匹配的{source}")
        self.reference.setEnabled(self.reference.count() > 0)
        self.reference.blockSignals(False)
        self.stack.setCurrentIndex(0 if mode == "fixed" else 2 if mode == "formula" else 1)
        self.insert.setVisible(mode == "formula")
        self.unit.setVisible(bool(self.base_unit) and mode == "fixed")
        self.changed.emit()

    def setValue(self, value):
        bound = isinstance(value, str) and value.startswith("${") and value.endswith("}")
        source = value[2:-1] if isinstance(value, str) and value.startswith("${") and value.endswith("}") else value
        if isinstance(source, str) and source in self.symbols:
            self.mode.setCurrentIndex(1 if source in self.input_names else 2)
            self.switch()
            self.reference.setCurrentIndex(self.reference.findData(source))
        else:
            literal = source
            if isinstance(source, str) and (bound or not (self.expected == "text" or self.choices or self.storage == "binding")):
                try: literal = ast.literal_eval(source)
                except (ValueError, SyntaxError): literal = None
            valid_fixed = literal is not None and (not self.choices or any(v == literal for _, v in self.choices))
            if valid_fixed:
                self.mode.setCurrentIndex(0)
                if isinstance(self.fixed, QLineEdit):
                    self.fixed.setText(str(literal))
                elif isinstance(self.fixed, QCheckBox): self.fixed.setChecked(literal is True)
                else: self.fixed.setCurrentIndex(self.fixed.findData(literal))
            else:
                self.mode.setCurrentIndex(3)
                self.formula.setText(str(source))
        self.switch()

    def setText(self, value):
        self.setValue(value)

    def text(self):
        mode = self.mode.currentData()
        if mode in {"input", "result"}:
            return self.reference.currentData() or ""
        if mode == "formula":
            return self.formula.text().strip()
        if isinstance(self.fixed, QCheckBox): return str(self.fixed.isChecked())
        if isinstance(self.fixed, QComboBox): return str(self.fixed.currentData())
        result = self.fixed.text().strip()
        if self.expected=="list" and not result.startswith("["):
            result="["+result.replace("，",",")+"]"
        if self.base_unit in {"Hz", "kHz", "MHz", "GHz"} and self.unit.currentText() != self.base_unit:
            scales = {"Hz": 1, "kHz": 1e3, "MHz": 1e6, "GHz": 1e9}
            try: result = str(float(result) * scales[self.unit.currentText()] / scales[self.base_unit])
            except ValueError: pass
        return result

    def value(self):
        text = self.text()
        if self.mode.currentData() != "fixed":
            return "${" + text + "}" if self.storage in {"binding", "choice"} else text
        if isinstance(self.fixed, QCheckBox): return self.fixed.isChecked()
        if isinstance(self.fixed, QComboBox): return self.fixed.currentData()
        if self.storage == "binding":
            if self.expected == "text": return text
            try: return ast.literal_eval(text)
            except (ValueError, SyntaxError): return text
        return text

    def insert_reference(self, *_):
        value = self.insert.currentData()
        if value:
            self.formula.insert(value)
            self.insert.setCurrentIndex(0)

    def setCursorPosition(self,position): self.formula.setCursorPosition(position)
    def cursorPosition(self): return self.formula.cursorPosition()
    def insert_completion(self,value): self.formula.insert_completion(value)

    def validate_value(self):
        try:
            if self.mode.currentData() in {"input", "result"} and not self.reference.count():
                source = "流程参数" if self.mode.currentData() == "input" else "步骤结果"
                kind = TYPE_LABELS[self.expected] + "类型" if self.expected else "类型匹配的"
                raise ConfigurationError(f"当前没有可用的{kind}{source}，请改用固定值或先定义匹配的{source}。")
            if self.mode.currentData() == "fixed" and (self.expected == "text" or self.choices):
                self.feedback.clear()
                self.feedback.setVisible(False)
                return
            info = Expression(self.text(), self.symbols).infer(self.symbols)
            if self.expected and info.kind not in {self.expected, "unknown"}:
                raise ConfigurationError("请选择类型匹配的参数或结果")
            self.feedback.clear()
            self.feedback.setVisible(False)
        except ConfigurationError as exc:
            self.feedback.setStyleSheet("color:#bd2525")
            self.feedback.setText(str(exc))
            self.feedback.setVisible(True)


class FilenameTemplateEditor(QWidget):
    def __init__(self, value, symbols, labels, parent=None):
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.edit = QLineEdit(value)
        self.edit.setPlaceholderText("例如：{SN}_{item_name}_{timestamp}_{freq:.3f}")
        self.edit.setToolTip("支持 {变量名}、{数值:.3f}、{选项:label}；时间取本测试项开始时刻")
        layout.addWidget(self.edit)
        row = QHBoxLayout()
        self.variables = ScrollSafeComboBox()
        self.variables.addItem("选择要插入的变量", None)
        for key, info in symbols.items():
            if info.kind in {"number", "boolean", "text", "unknown"}:
                self.variables.addItem(f"{labels.get(key, key)} · {{{key}}}", key)
        self.variables.setMinimumContentsLength(10)
        self.variables.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.variables.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        row.addWidget(self.variables, 1)
        self.insert_button = QPushButton("插入变量")
        self.insert_button.setEnabled(False)
        self.variables.currentIndexChanged.connect(lambda _index: self.insert_button.setEnabled(bool(self.variables.currentData())))
        self.insert_button.clicked.connect(self._insert)
        row.addWidget(self.insert_button)
        layout.addLayout(row)

    def _insert(self):
        name = self.variables.currentData()
        if name:
            self.edit.insert("{" + name + "}")
            self.edit.setFocus()

    def text(self):
        return self.edit.text()

    def setText(self, text):
        self.edit.setText(text)


class MessageTemplateEditor(FilenameTemplateEditor):
    """多行提示模板，变量列表只提供当前步骤作用域中的标量。"""

    def __init__(self, value, symbols, labels, parent=None, *, multiline=True):
        super().__init__(value, symbols, labels, parent)
        self.multiline = multiline
        previous = self.edit
        if multiline:
            self.edit = QPlainTextEdit(value)
            self.edit.setMinimumHeight(90)
            self.edit.setMaximumHeight(180)
            self.layout().replaceWidget(previous, self.edit)
            previous.deleteLater()
        self.edit.setPlaceholderText("例如：请连接 {SN}，当前功率为 {power:.2f} dBm。")
        self.edit.setToolTip("支持多行文字、{变量名}、{数值:.3f}、{选项:label}；显示花括号请写 {{ 和 }}")

    def _insert(self):
        name = self.variables.currentData()
        if name:
            if self.multiline:
                self.edit.insertPlainText("{" + name + "}")
            else:
                self.edit.insert("{" + name + "}")
            self.edit.setFocus()

    def text(self):
        return self.edit.toPlainText() if self.multiline else self.edit.text()

    def setText(self, text):
        if self.multiline:
            self.edit.setPlainText(text)
        else:
            self.edit.setText(text)


class MeasurementNameEditor(QWidget):
    def __init__(self,value,parent=None):
        super().__init__(parent);self.automatic=value if '{' in value else ''
        layout=QHBoxLayout(self);layout.setContentsMargins(0,0,0,0)
        self.mode=ScrollSafeComboBox();self.mode.addItems(['自动生成名称','自定义名称'])
        self.edit=QLineEdit(value if '{' not in value else '')
        self.hint=QLabel('根据流程或当前测量点生成')
        layout.addWidget(self.mode);layout.addWidget(self.edit,1);layout.addWidget(self.hint,1)
        self.mode.currentIndexChanged.connect(self.refresh)
        self.mode.setCurrentIndex(0 if '{' in value or not value else 1);self.refresh()
    def refresh(self,*_):
        self.edit.setVisible(self.mode.currentIndex()==1);self.hint.setVisible(self.mode.currentIndex()==0)
    def text(self):return self.automatic if self.mode.currentIndex()==0 else self.edit.text()
    def setText(self,value):self.mode.setCurrentIndex(1);self.edit.setText(value)


class ConditionEditor(QWidget):
    changed = Signal()
    OPERATORS = (("等于", "=="), ("不等于", "!="), ("大于", ">"), ("至少达到（≥）", ">="), ("小于", "<"), ("不超过（≤）", "<="),("已开启 / 为真","is_true"),("已关闭 / 为假","is_false"))
    def __init__(self, expression, symbols, labels, inputs, parent=None):
        super().__init__(parent)
        self.symbols, self.labels, self.inputs = symbols, labels, inputs
        self.rows = []
        self.original=expression;self.dirty=False
        layout = QVBoxLayout(self); layout.setContentsMargins(0,0,0,0)
        self.mode = ScrollSafeComboBox(); self.mode.addItems(["条件表单", "高级公式"]);layout.addWidget(self.mode)
        self.form = QWidget(); self.form_layout = QVBoxLayout(self.form);self.form_layout.setContentsMargins(0,0,0,0)
        self.join = ScrollSafeComboBox(); self.join.addItem("同时满足全部条件", "and");self.join.addItem("满足任一条件", "or")
        self.form_layout.addWidget(self.join)
        add = QPushButton("添加条件"); add.clicked.connect(lambda: self.add_row("0", ">=", "0"));self.form_layout.addWidget(add)
        layout.addWidget(self.form)
        self.formula = ValueEditor(expression,symbols,labels,inputs,expected="boolean")
        layout.addWidget(self.formula)
        self.mode.currentIndexChanged.connect(self.refresh)
        self.setText(expression)
        self.join.currentIndexChanged.connect(self.mark_dirty)
        self.formula.changed.connect(self.mark_dirty)

    def mark_dirty(self,*_): self.dirty=True

    def add_row(self,left,op,right):
        pane=QWidget(); row=QVBoxLayout(pane);row.setContentsMargins(0,0,0,0)
        lhs=ValueEditor(left,self.symbols,self.labels,self.inputs,expected=None)
        rhs=ValueEditor(right,self.symbols,self.labels,self.inputs)
        combo=ScrollSafeComboBox()
        for label,value in self.OPERATORS: combo.addItem(label,value)
        combo.setCurrentIndex(combo.findData(op))
        remove=QPushButton("删除")
        entry=(pane,lhs,combo,rhs);self.rows.append(entry)
        remove.clicked.connect(lambda: (self.rows.remove(entry),pane.deleteLater()))
        header=QHBoxLayout();header.addWidget(combo);header.addWidget(remove)
        row.addWidget(lhs);row.addLayout(header);row.addWidget(rhs)
        self.form_layout.insertWidget(self.form_layout.count()-1,pane)
        lhs.changed.connect(self.mark_dirty);rhs.changed.connect(self.mark_dirty);combo.currentIndexChanged.connect(self.mark_dirty)
        remove.clicked.connect(self.mark_dirty)
        combo.currentIndexChanged.connect(lambda *_:rhs.setVisible(combo.currentData() not in {'is_true','is_false'}))
        rhs.setVisible(combo.currentData() not in {'is_true','is_false'})

    def refresh(self,*_):
        self.form.setVisible(self.mode.currentIndex()==0)
        self.formula.setVisible(self.mode.currentIndex()==1)
        self.dirty=True

    def setText(self, expression):
        for pane,*_ in self.rows: pane.deleteLater()
        self.rows=[]
        try:
            tree=ast.parse(expression,mode="eval").body
            nodes=tree.values if isinstance(tree,ast.BoolOp) else [tree]
            if isinstance(tree,ast.BoolOp): self.join.setCurrentIndex(0 if isinstance(tree.op,ast.And) else 1)
            for node in nodes:
                if isinstance(node,ast.Name) and self.symbols.get(node.id,ValueType('unknown')).kind=='boolean':
                    self.add_row(node.id,'is_true','0');continue
                if not isinstance(node,ast.Compare) or len(node.ops)!=1: raise ValueError()
                op=next(symbol for cls,symbol in ((ast.Eq,"=="),(ast.NotEq,"!="),(ast.Gt,">"),(ast.GtE,">="),(ast.Lt,"<"),(ast.LtE,"<=")) if isinstance(node.ops[0],cls))
                self.add_row(ast.unparse(node.left),op,ast.unparse(node.comparators[0]))
            self.mode.setCurrentIndex(0)
        except (ValueError,SyntaxError,StopIteration):
            self.mode.setCurrentIndex(1);self.formula.setText(expression)
        self.refresh()
        self.original=expression;self.dirty=False

    def text(self):
        if not self.dirty:return self.original
        if self.mode.currentIndex()==1: return self.formula.text()
        return (" "+self.join.currentData()+" ").join(
            f"({lhs.text()})" if op.currentData()=='is_true' else f"(not {lhs.text()})" if op.currentData()=='is_false'
            else f"({lhs.text()} {op.currentData()} {rhs.text()})" for _,lhs,op,rhs in self.rows) or "False"


class RuleEditor(QWidget):
    def __init__(self, mapping, symbols, labels, inputs, parent=None):
        super().__init__(parent)
        self.original=deepcopy(mapping);self.dirty=False
        layout=QFormLayout(self);layout.setContentsMargins(0,0,0,0)
        choices=(("仅记录", "none"),("至少达到（≥）","minimum"),("不超过（≤）","maximum"),("位于区间（含边界）","inside"),("区间之外（不含边界）","outside"))
        mode=mapping.get("mode",mapping.get("LimitMode","none" if not mapping else "maximum"))
        self.mode=ValueEditor(mode,symbols,labels,inputs,expected="text",choices=choices,storage="choice")
        lower=mapping.get("minimum",mapping.get("LowerLimit",mapping.get("idealValue",0)))
        upper=mapping.get("maximum",mapping.get("UpperLimit",mapping.get("idealValue",0)))
        self.lower=ValueEditor(lower,symbols,labels,inputs,storage="binding")
        self.upper=ValueEditor(upper,symbols,labels,inputs,storage="binding")
        layout.addRow("判定方式",self.mode)
        hint=QLabel("判定方式引用文本值（none / minimum / maximum / inside / outside）；数值门限请在下限或上限中选择。")
        hint.setWordWrap(True)
        layout.addRow(hint)
        layout.addRow("下限",self.lower);layout.addRow("上限",self.upper)
        self.form=layout
        layout.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapAllRows)
        for editor in (self.mode,self.lower,self.upper): editor.changed.connect(self.change)
        self.refresh()

    def change(self): self.dirty=True;self.refresh()
    def refresh(self):
        mode=self.mode.value()
        self.form.setRowVisible(self.lower,mode in {"minimum","inside","outside"} or str(mode).startswith("${"))
        self.form.setRowVisible(self.upper,mode in {"maximum","inside","outside"} or str(mode).startswith("${"))
    def value(self):
        if not self.dirty: return deepcopy(self.original)
        mode=self.mode.value()
        return {} if mode=="none" else {"mode":mode,"minimum":self.lower.value(),"maximum":self.upper.value()}


class MappingEditor(QWidget):
    """附加信息通过表格配置；保留模板自动管理的复合值。"""
    def __init__(self,mapping,symbols,labels,inputs,parent=None):
        super().__init__(parent)
        self.symbols,self.labels,self.inputs=symbols,labels,inputs
        self.complex={}
        layout=QVBoxLayout(self);layout.setContentsMargins(0,0,0,0)
        self.table=QTableWidget(0,2);self.table.setHorizontalHeaderLabels(["信息名称","数据来源"])
        self.table.horizontalHeader().setStretchLastSection(True);layout.addWidget(self.table)
        self.table.setMinimumHeight(130)
        for key,value in mapping.items(): self.add_row(key,value)
        row=QHBoxLayout();add=QPushButton("添加信息");remove=QPushButton("删除信息")
        add.clicked.connect(lambda:self.add_row("",0));remove.clicked.connect(lambda:self.table.removeRow(self.table.currentRow()) if self.table.currentRow()>=0 else None)
        row.addWidget(add);row.addWidget(remove);layout.addLayout(row)

    def add_row(self,key,value):
        index=self.table.rowCount();self.table.insertRow(index);self.table.setItem(index,0,QTableWidgetItem(key))
        if isinstance(value,(dict,list)):
            label=QLabel("由模板的测量点或上下文自动生成")
            label.setProperty("storedValue",deepcopy(value));self.table.setCellWidget(index,1,label)
        else:
            source=value[2:-1] if isinstance(value,str) and value.startswith('${') else None
            expected=self.symbols[source].kind if source in self.symbols else "boolean" if type(value) is bool else "text" if isinstance(value,str) and not value.startswith("${") else "number"
            self.table.setCellWidget(index,1,ValueEditor(value,self.symbols,self.labels,self.inputs,expected=expected,storage="binding"))

    def value(self):
        result={}
        for row in range(self.table.rowCount()):
            key=self.table.item(row,0).text().strip();editor=self.table.cellWidget(row,1)
            if not key: raise ConfigurationError("请填写附加信息名称")
            if key in result: raise ConfigurationError("附加信息名称不能重复")
            result[key]=editor.value() if isinstance(editor,ValueEditor) else deepcopy(editor.property("storedValue"))
        return result


class TableEditor(QWidget):
    changed=Signal()
    def __init__(self,spec,rows,parent=None):
        super().__init__(parent);self.spec=deepcopy(spec)
        layout=QVBoxLayout(self);layout.setContentsMargins(0,0,0,0)
        self.table=QTableWidget(0,len(spec['columns']))
        self.table.setHorizontalHeaderLabels([c.get('label',c['name'])+(f"（{c['unit']}）" if c.get('unit') else '') for c in spec['columns']])
        self.table.setMinimumHeight(180);layout.addWidget(self.table)
        self.table.setMaximumHeight(320)
        controls=QHBoxLayout()
        for title,callback in (("添加行",lambda:self.add_row({})),("删除行",self.remove_row),("粘贴多行",self.paste)):
            button=QPushButton(title);button.clicked.connect(callback);controls.addWidget(button)
        layout.addLayout(controls)
        if any(column.get('advanced') for column in spec['columns']):
            self.advanced=QCheckBox('显示高级列')
            self.advanced.toggled.connect(self.show_advanced)
            layout.addWidget(self.advanced)
            self.show_advanced(False)
        self.error=QLabel();self.error.setStyleSheet('color:#bd2525');self.error.setWordWrap(True);layout.addWidget(self.error)
        for row in rows: self.add_row(row)
        self.table.cellChanged.connect(lambda *_:self.changed.emit())
        self.table.horizontalHeader().setStretchLastSection(True)
        self.paste_shortcut=QShortcut(QKeySequence.StandardKey.Paste,self.table);self.paste_shortcut.activated.connect(self.paste)
        self.paste_shortcut.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        self.copy_shortcut=QShortcut(QKeySequence.StandardKey.Copy,self.table);self.copy_shortcut.activated.connect(self.copy)
        self.copy_shortcut.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        self.changed.connect(self.validate_current)
        self.validate_current()

    def validate_current(self):
        try:
            rows=self.value();validate_input_value({**self.spec,'type':'table'},rows)
            for i,row in enumerate(rows,1):
                if row.get('mode') in {'inside','outside'} and row.get('minimum',0)>row.get('maximum',0):
                    raise ConfigurationError(f'第 {i} 行：下限不能大于上限')
            self.error.clear();self.error.setVisible(False)
        except ConfigurationError as exc:self.error.setText(str(exc));self.error.setVisible(True)

    def copy(self):
        ranges=self.table.selectedRanges()
        if not ranges:return
        top=min(r.topRow() for r in ranges);bottom=max(r.bottomRow() for r in ranges)
        left=min(r.leftColumn() for r in ranges);right=max(r.rightColumn() for r in ranges)
        rows=[]
        for row in range(top,bottom+1):
            values=[]
            for column in range(left,right+1):
                if self.table.isColumnHidden(column):continue
                widget=self.table.cellWidget(row,column);item=self.table.item(row,column)
                values.append(widget.currentText() if isinstance(widget,QComboBox) and widget.currentData() is not None else item.text() if item else '')
            rows.append('\t'.join(values))
        QApplication.clipboard().setText('\n'.join(rows))

    def show_advanced(self,enabled):
        for i,column in enumerate(self.spec['columns']):self.table.setColumnHidden(i,column.get('advanced',False) and not enabled)

    def update_thresholds(self):
        names=[column['name'] for column in self.spec['columns']]
        if not {'mode','minimum','maximum'}<=set(names):return
        for row in range(self.table.rowCount()):
            mode=self.table.cellWidget(row,names.index('mode')).currentData()
            for key,enabled in (('minimum',mode in {'minimum','inside','outside'}),('maximum',mode in {'maximum','inside','outside'})):
                item=self.table.item(row,names.index(key))
                if item:
                    item.setFlags(item.flags()|Qt.ItemFlag.ItemIsEditable if enabled else item.flags()&~Qt.ItemFlag.ItemIsEditable)
                    item.setToolTip('' if enabled else '当前判定方式不使用此限值')

    def add_row(self,values):
        row=self.table.rowCount();self.table.insertRow(row)
        for col,spec in enumerate(self.spec['columns']):
            value=values.get(spec['name'],spec.get('default',''))
            if spec.get('choices'):
                editor=ScrollSafeComboBox()
                for choice in spec['choices']:editor.addItem(choice['label'],choice['value'])
                index=editor.findData(value)
                if index<0:editor.addItem(f"无效值：{value}",value);index=editor.count()-1
                editor.setCurrentIndex(index);self.table.setCellWidget(row,col,editor)
                editor.currentIndexChanged.connect(lambda *_:(self.update_thresholds(),self.changed.emit()))
            elif spec['type']=='boolean':
                editor=ScrollSafeComboBox();editor.addItem('使用公共参数',None);editor.addItem('开启',True);editor.addItem('关闭',False)
                editor.setCurrentIndex(editor.findData(value) if type(value) is bool else 0);self.table.setCellWidget(row,col,editor)
                editor.currentIndexChanged.connect(lambda *_:self.changed.emit())
            else:
                cell=QTableWidgetItem('' if isinstance(value,str) and value.startswith('${') else str(value))
                if isinstance(value,str) and value.startswith('${'):cell.setToolTip('留空使用公共参数')
                self.table.setItem(row,col,cell)
        self.update_thresholds();self.changed.emit()

    def remove_row(self):
        if self.table.currentRow()>=0:self.table.removeRow(self.table.currentRow());self.changed.emit()

    def value(self):
        rows=[]
        for row in range(self.table.rowCount()):
            values={}
            for col,spec in enumerate(self.spec['columns']):
                editor=self.table.cellWidget(row,col)
                if isinstance(editor,QComboBox):
                    value=editor.currentData()
                    if value is None and 'default' in spec:continue
                elif isinstance(editor,QCheckBox):value=editor.isChecked()
                else:
                    text=self.table.item(row,col).text().strip() if self.table.item(row,col) else ''
                    if not text and 'default' in spec:continue
                    value=parse_input_text(spec,text)
                values[spec['name']]=value
            rows.append(values)
        return rows

    def raw_value(self):
        try:return self.value()
        except ConfigurationError:
            rows=[]
            for row in range(self.table.rowCount()):
                values={}
                for col,spec in enumerate(self.spec['columns']):
                    widget=self.table.cellWidget(row,col)
                    value=widget.currentData() if isinstance(widget,QComboBox) else widget.isChecked() if isinstance(widget,QCheckBox) else self.table.item(row,col).text()
                    if value!='':values[spec['name']]=value
                rows.append(values)
            return rows

    def paste(self):
        text=QApplication.clipboard().text()
        if not text.strip():return
        try:
            pending=[]
            columns=[spec for i,spec in enumerate(self.spec['columns']) if not self.table.isColumnHidden(i)]
            for line in text.splitlines():
                cells=line.split('\t')
                if len(cells)>len(columns):raise ConfigurationError('粘贴列数超过测量点表的可见列数')
                values={}
                for spec,cell in zip(columns,cells):
                    if not cell.strip():continue
                    choices={choice['label']:choice['value'] for choice in spec.get('choices',[])}
                    values[spec['name']]=choices[cell] if cell in choices else parse_input_text(spec,cell)
                pending.append(values)
            for values in pending:self.add_row(values)
            self.error.clear()
        except (ConfigurationError,ValueError) as exc:self.error.setText(str(exc))


class TableDefinitionEditor(QWidget):
    def __init__(self,columns,symbols,labels,inputs,parent=None):
        super().__init__(parent);self.symbols,self.labels,self.inputs=symbols,labels,inputs
        self.definitions=[];layout=QVBoxLayout(self);layout.setContentsMargins(0,0,0,0)
        self.table=QTableWidget(0,4);self.table.setHorizontalHeaderLabels(['列名称','类型','默认值 / 公共参数','单位'])
        self.table.horizontalHeader().setStretchLastSection(True);layout.addWidget(self.table)
        controls=QHBoxLayout();add=QPushButton('添加列');remove=QPushButton('删除列')
        add.clicked.connect(lambda:self.add_column({}));remove.clicked.connect(self.remove_column)
        controls.addWidget(add);controls.addWidget(remove);layout.addLayout(controls)
        for column in columns:self.add_column(column)
    def add_column(self,column):
        from uuid import uuid4
        column=deepcopy(column) or {'name':'field_'+uuid4().hex[:8],'label':'新列','type':'number','default':0}
        self.definitions.append(column);row=self.table.rowCount();self.table.insertRow(row)
        self.table.setItem(row,0,QTableWidgetItem(column.get('label',column['name'])))
        kind=ScrollSafeComboBox()
        for label,key in [('数值','number'),('文本','text'),('开关','boolean')]:kind.addItem(label,key)
        kind.setCurrentIndex(kind.findData(column['type']));self.table.setCellWidget(row,1,kind)
        self.table.setCellWidget(row,2,ValueEditor(column.get('default',0),self.symbols,self.labels,self.inputs,expected=column['type'],storage='binding'))
        self.table.setItem(row,3,QTableWidgetItem(column.get('unit','')))
        self.table.setRowHeight(row,75)
    def remove_column(self):
        row=self.table.currentRow()
        if row>=0:self.table.removeRow(row);self.definitions.pop(row)
    def value(self):
        result=[]
        for row,column in enumerate(self.definitions):
            column=deepcopy(column);column.update(label=self.table.item(row,0).text(),type=self.table.cellWidget(row,1).currentData(),
                default=self.table.cellWidget(row,2).value(),unit=self.table.item(row,3).text())
            if column['type']!='number':
                for key in ('minimum','maximum'):column.pop(key,None)
            result.append(column)
        return result


class DependencyEditor(QWidget):
    def __init__(self,mapping,symbols,labels,inputs,references=(),power=False,parent=None):
        super().__init__(parent);self.power=power
        layout=QFormLayout(self);layout.setContentsMargins(0,0,0,0)
        self.source=ScrollSafeComboBox();self.source.addItem('勾选测试项','fixed')
        for key in inputs:
            if key in symbols and symbols[key].kind in {'references','list'}:self.source.addItem('使用参数：'+labels.get(key,key),key)
        value=mapping.get('CalcItem',[])
        if isinstance(value,str) and value.startswith('${'):self.source.setCurrentIndex(self.source.findData(value[2:-1]))
        layout.addRow('依赖来源',self.source)
        self.items=QListWidget()
        chosen=value if isinstance(value,list) else []
        options={key:title for key,title in references}
        for key in chosen:options.setdefault(key,key)
        for key,title in options.items():
            item=QListWidgetItem(title);item.setData(Qt.ItemDataRole.UserRole,key)
            item.setFlags(item.flags()|Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(Qt.CheckState.Checked if key in chosen else Qt.CheckState.Unchecked)
            self.items.addItem(item)
        layout.addRow('依赖测试项',self.items)
        self.source.currentIndexChanged.connect(lambda *_:self.items.setVisible(self.source.currentData()=='fixed'))
        self.items.setVisible(self.source.currentData()=='fixed')
        self.channel_source=ScrollSafeComboBox();self.channel_source.addItem('勾选通道','fixed')
        for key in inputs:
            if key in symbols and symbols[key].kind=='list':self.channel_source.addItem('使用参数：'+labels.get(key,key),key)
        channels=mapping.get('PowerChannels',[1])
        if isinstance(channels,str) and channels.startswith('${'):self.channel_source.setCurrentIndex(self.channel_source.findData(channels[2:-1]))
        layout.addRow('通道来源',self.channel_source)
        self.channels=QWidget();row=QHBoxLayout(self.channels);row.setContentsMargins(0,0,0,0)
        self.checkboxes=[]
        for channel, label in POWER_SAMPLE_CHANNELS.items():
            box = QCheckBox(label)
            box.setChecked(isinstance(channels, list) and channel in channels)
            row.addWidget(box)
            self.checkboxes.append(box)
        layout.addRow('采样通道（指定采样点时，留空使用该点配置）',self.channels)
        layout.setRowVisible(self.channel_source,power);layout.setRowVisible(self.channels,power and self.channel_source.currentData()=='fixed')
        self.channel_source.currentIndexChanged.connect(lambda *_:layout.setRowVisible(self.channels,power and self.channel_source.currentData()=='fixed'))
        if power:
            self.power_point = ValueEditor(mapping.get("PowerSamplePoint", ""), symbols, labels, inputs,
                                           expected="text", storage="binding")
            self.power_point.fixed.setPlaceholderText("留空使用全程采样")
            layout.addRow("功耗采样点名称", self.power_point)

    def value(self):
        key=self.source.currentData()
        result={'CalcItem':[self.items.item(i).data(Qt.ItemDataRole.UserRole) for i in range(self.items.count())
            if self.items.item(i).checkState()==Qt.CheckState.Checked] if key=='fixed' else '${'+str(key)+'}'}
        if self.power:
            key=self.channel_source.currentData()
            result['PowerChannels'] = ([channel for channel, box in zip(POWER_SAMPLE_CHANNELS, self.checkboxes)
                                        if box.isChecked()] if key == 'fixed' else '${' + str(key) + '}')
            point = self.power_point.value()
            if point:
                result["PowerSamplePoint"] = point
        return result
