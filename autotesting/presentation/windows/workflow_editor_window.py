"""流程树、模块参数、输入声明及测试方法发布。"""

from copy import deepcopy

import yaml
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFormLayout, QHBoxLayout,
    QHeaderView, QInputDialog, QLabel, QLineEdit, QPlainTextEdit, QPushButton, QMessageBox,
    QSpinBox, QSplitter, QTabWidget, QTableWidget, QTableWidgetItem,
    QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget,
)

from autotesting.application.workflow_schema import ACTIONS, action_summary, empty_workflow, expression_kind, new_action
from autotesting.application.workflow_test_step import WorkflowValidationError, validate_workflow, workflow_scope
from autotesting.application.workflow_inputs import INPUT_TYPES, input_specs
from autotesting.presentation.windows.workflow_expression_edit import expression_widget
from autotesting.domain.models import ConfigurationError, parse_serial_commands


class WorkflowEditorDialog(QDialog):
    def __init__(self, workflow=None, parent=None, *, method_library=None, method_id=None):
        super().__init__(parent)
        self.setWindowTitle("自定义测试方法 · 流程编辑器")
        self.resize(1060, 720)
        self.setMinimumSize(820, 560)
        self._workflow = deepcopy(workflow) if workflow else empty_workflow()
        self.result_workflow = None
        self.method_library = method_library
        self.method_id = method_id
        self.saved_method = None
        self._selected_node = None
        self._fields = {}
        self._rebuilding = False
        self._items = {}
        root = QVBoxLayout(self)
        top = QHBoxLayout()
        top.addWidget(QLabel("方法名称"))
        self.name_edit = QLineEdit(self._workflow.get("name", "自定义方法"))
        self.name_edit.setObjectName("workflowNameEdit")
        top.addWidget(self.name_edit, 1)
        top.addWidget(QLabel("最大执行步数"))
        self.budget_spin = QSpinBox()
        self.budget_spin.setRange(1, 100000)
        self.budget_spin.setValue(self._workflow.get("max_steps", 10000))
        top.addWidget(self.budget_spin)
        top.addWidget(QLabel("超时（秒）"))
        self.timeout_spin = QSpinBox()
        self.timeout_spin.setRange(1, 3600)
        self.timeout_spin.setValue(int(self._workflow.get("timeout_seconds", 600)))
        top.addWidget(self.timeout_spin)
        root.addLayout(top)
        policy_row = QHBoxLayout()
        policy_row.addWidget(QLabel("仪器初始化"))
        self.initialization_combo = QComboBox()
        self.initialization_combo.addItem("自动复用已知状态", "auto")
        self.initialization_combo.addItem("每次强制初始化", "always")
        self.initialization_combo.setCurrentIndex(self.initialization_combo.findData(self._workflow.get("initialization", "auto")))
        policy_row.addWidget(self.initialization_combo)
        policy_row.addStretch()
        self.publish_button = QPushButton("保存到方法库…")
        self.publish_button.clicked.connect(self.publish_method)
        policy_row.addWidget(self.publish_button)
        root.addLayout(policy_row)
        root.addWidget(QLabel("从上到下执行；选中循环或条件分支后，可添加子步骤。双击主表格的流程结果可查看执行日志。"))
        splitter = QSplitter(Qt.Orientation.Horizontal)
        root.addWidget(splitter, 1)
        self.tree = QTreeWidget()
        self.tree.setObjectName("workflowTree")
        self.tree.setHeaderLabels(["测试步骤", "参数摘要"])
        self.tree.header().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        self.tree.header().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        splitter.addWidget(self.tree)
        self.tabs = QTabWidget()
        self.properties = QWidget()
        properties_layout = QVBoxLayout(self.properties)
        self.form = QFormLayout()
        properties_layout.addLayout(self.form)
        properties_layout.addStretch()
        self.form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.ExpandingFieldsGrow)
        self.form.setFormAlignment(Qt.AlignmentFlag.AlignTop)
        self.tabs.addTab(self.properties, "步骤参数")
        variable_pane = QWidget()
        variable_layout = QVBoxLayout(variable_pane)
        variable_layout.addWidget(QLabel("每次测试重新初始化。变量名使用英文字母、数字和下划线，以字母开头。"))
        self.variable_table = QTableWidget(0, 2)
        self.variable_table.setObjectName("workflowVariablesTable")
        self.variable_table.setHorizontalHeaderLabels(["变量名称", "初始值"])
        self.variable_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        variable_layout.addWidget(self.variable_table)
        variable_layout.addWidget(QLabel("初始值示例：-40、true、[]、[1, 2, 3]"))
        variable_buttons = QHBoxLayout()
        add_variable = QPushButton("添加变量")
        add_variable.clicked.connect(lambda: self.add_variable())
        delete_variable = QPushButton("删除变量")
        delete_variable.clicked.connect(self.delete_variable)
        variable_buttons.addWidget(add_variable)
        variable_buttons.addWidget(delete_variable)
        variable_layout.addLayout(variable_buttons)
        self.tabs.addTab(variable_pane, "初始变量")
        input_pane = QWidget()
        input_layout = QVBoxLayout(input_pane)
        input_help = QLabel("声明流程输入参数。实际值在项目配置中填写；输入参数在流程中只读。")
        input_help.setWordWrap(True)
        input_layout.addWidget(input_help)
        self.input_table = QTableWidget(0, 7)
        self.input_table.setObjectName("workflowInputDefinitions")
        self.input_table.setHorizontalHeaderLabels(["参数名", "显示名称", "类型", "默认值", "单位", "下限", "上限"])
        self.input_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        input_layout.addWidget(self.input_table)
        input_buttons = QHBoxLayout()
        add_input = QPushButton("添加输入参数")
        add_input.clicked.connect(lambda: self.add_input())
        delete_input = QPushButton("删除输入参数")
        delete_input.clicked.connect(lambda: self.input_table.removeRow(self.input_table.currentRow()) if self.input_table.currentRow() >= 0 else None)
        input_buttons.addWidget(add_input)
        input_buttons.addWidget(delete_input)
        options = QPushButton("参数选项…")
        options.clicked.connect(self.edit_input_options)
        input_buttons.addWidget(options)
        input_layout.addLayout(input_buttons)
        self.tabs.addTab(input_pane, "输入参数")
        for definition in self._workflow.get("inputs", []):
            self.add_input(definition)
        splitter.addWidget(self.tabs)
        splitter.setSizes([580, 440])
        for name, value in self._workflow.get("variables", {}).items():
            self.add_variable(name, value)
        toolbar = QHBoxLayout()
        self.add_button = QPushButton("添加步骤")
        self.child_button = QPushButton("添加子步骤")
        self.copy_button = QPushButton("复制")
        self.delete_button = QPushButton("删除")
        self.up_button = QPushButton("上移")
        self.down_button = QPushButton("下移")
        for button in (self.add_button, self.child_button, self.copy_button,
                       self.delete_button, self.up_button, self.down_button):
            toolbar.addWidget(button)
        toolbar.addStretch()
        self.validate_button = QPushButton("校验流程")
        toolbar.addWidget(self.validate_button)
        root.addLayout(toolbar)
        self.status_label = QLabel("添加步骤后点击“校验流程”；最后一步应为“输出最终结果”。")
        self.status_label.setWordWrap(True)
        root.addWidget(self.status_label)
        self.buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        self.buttons.button(QDialogButtonBox.StandardButton.Save).setText("保存流程")
        self.buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("取消")
        self.buttons.accepted.connect(self.save_workflow)
        self.buttons.rejected.connect(self.reject)
        root.addWidget(self.buttons)
        self.add_button.clicked.connect(lambda: self._ask_action(False))
        self.child_button.clicked.connect(lambda: self._ask_action(True))
        self.copy_button.clicked.connect(self.copy_action)
        self.delete_button.clicked.connect(self.delete_action)
        self.up_button.clicked.connect(lambda: self.move_action(-1))
        self.down_button.clicked.connect(lambda: self.move_action(1))
        self.validate_button.clicked.connect(self.validate_flow)
        self.tree.currentItemChanged.connect(self._selection_changed)
        self.tabs.currentChanged.connect(self._tab_changed)
        self._rebuild()

    def _tab_changed(self, index):
        if index == 0 and not self._rebuilding:
            self._capture()
            self._show_properties()

    def add_variable(self, name=None, value=0):
        if name is None:
            existing = {self.variable_table.item(row, 0).text() for row in range(self.variable_table.rowCount())}
            index = 1
            while f"value{index}" in existing:
                index += 1
            name = f"value{index}"
        row = self.variable_table.rowCount()
        self.variable_table.insertRow(row)
        self.variable_table.setItem(row, 0, QTableWidgetItem(name))
        formatted = yaml.safe_dump(value, default_flow_style=True).replace("\n...", "").strip()
        self.variable_table.setItem(row, 1, QTableWidgetItem(formatted))

    def delete_variable(self):
        row = self.variable_table.currentRow()
        if row >= 0:
            self.variable_table.removeRow(row)

    def add_input(self, definition=None):
        if definition is None:
            names = {self.input_table.item(row, 0).text() for row in range(self.input_table.rowCount())}
            index = 1
            while f"parameter{index}" in names:
                index += 1
            definition = {"name": f"parameter{index}", "label": f"参数{index}", "type": "number", "default": 0, "unit": ""}
        row = self.input_table.rowCount()
        self.input_table.insertRow(row)
        for column, key in enumerate(("name", "label", "type", "default", "unit", "minimum", "maximum")):
            if key == "type":
                combo = QComboBox()
                for label, kind in INPUT_TYPES:
                    combo.addItem(label, kind)
                combo.setCurrentIndex(combo.findData(definition.get(key, "number")))
                self.input_table.setCellWidget(row, column, combo)
            else:
                value = definition.get(key, "")
                if key in {"default", "minimum", "maximum"} and value != "":
                    value = yaml.safe_dump(value, default_flow_style=True).replace("\n...", "").strip()
                item = QTableWidgetItem(str(value))
                if key == "name":
                    item.setData(Qt.ItemDataRole.UserRole, {key: deepcopy(value) for key, value in definition.items() if key not in {"name", "label", "type", "default", "unit", "minimum", "maximum"}})
                self.input_table.setItem(row, column, item)

    def _input_definitions(self):
        definitions = []
        for row in range(self.input_table.rowCount()):
            spec = deepcopy(self.input_table.item(row, 0).data(Qt.ItemDataRole.UserRole) or {})
            for column, key in enumerate(("name", "label", "type", "default", "unit", "minimum", "maximum")):
                if key == "type":
                    spec[key] = self.input_table.cellWidget(row, column).currentData()
                    continue
                cell = self.input_table.item(row, column)
                text = cell.text().strip() if cell else ""
                if key in {"minimum", "maximum"} and not text:
                    continue
                try:
                    spec[key] = yaml.safe_load(text) if key in {"default", "minimum", "maximum"} else text
                except yaml.YAMLError as exc:
                    raise ConfigurationError(f"输入参数第 {row + 1} 行的 {key} 格式错误") from exc
            definitions.append(spec)
        return definitions

    def edit_input_options(self):
        row = self.input_table.currentRow()
        if row < 0:
            self.status_label.setText("请先在输入参数表中选择一行。")
            return
        try:
            spec = self._input_definitions()[row]
        except ConfigurationError as exc:
            self.status_label.setText(str(exc))
            return
        dialog = QDialog(self)
        dialog.setWindowTitle("输入参数选项 · " + spec["name"])
        layout = QFormLayout(dialog)
        advanced = QCheckBox("归入高级参数（调用时默认折叠）")
        advanced.setChecked(spec.get("advanced", False))
        layout.addRow(advanced)
        control = QComboBox()
        control.addItem("自动表单", "")
        control.addItem("电源通道多选", "channels")
        control.setCurrentIndex(control.findData(spec.get("control", "")))
        layout.addRow("输入控件", control)
        choices = QPlainTextEdit()
        choices.setPlaceholderText("留空为自由输入；下拉选项示例：\n- {label: 平均值, value: average}\n- {label: 最大值, value: maximum}")
        choices.setPlainText(yaml.safe_dump(spec["choices"], allow_unicode=True) if spec.get("choices") else "")
        layout.addRow("下拉选项", choices)
        error = QLabel()
        error.setWordWrap(True)
        layout.addRow(error)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        layout.addRow(buttons)
        def save():
            try:
                candidate = {key: value for key, value in spec.items() if key not in {"advanced", "control", "choices"}}
                if advanced.isChecked():
                    candidate["advanced"] = True
                if control.currentData():
                    candidate["control"] = control.currentData()
                if choices.toPlainText().strip():
                    candidate["choices"] = yaml.safe_load(choices.toPlainText())
                input_specs({"inputs": [candidate]})
            except (ConfigurationError, yaml.YAMLError) as exc:
                error.setText(str(exc))
                return
            self.input_table.item(row, 0).setData(Qt.ItemDataRole.UserRole,
                {key: value for key, value in candidate.items() if key in {"advanced", "control", "choices"}})
            dialog.accept()
        buttons.accepted.connect(save)
        buttons.rejected.connect(dialog.reject)
        dialog.exec()

    def _capture(self):
        if self._selected_node is None:
            return
        for key, widget in self._fields.items():
            if isinstance(widget, QCheckBox):
                value = widget.isChecked()
            elif isinstance(widget, QComboBox):
                value = widget.currentData()
            elif isinstance(widget, QPlainTextEdit):
                value = widget.toPlainText()
                if ACTIONS[self._selected_node["action"]].fields and next((field.kind for field in ACTIONS[self._selected_node["action"]].fields if field.key == key), None) == "mapping":
                    try:
                        value = yaml.safe_load(value)
                    except yaml.YAMLError:
                        pass
            else:
                value = widget.text().strip()
            self._selected_node[key] = value
        summary = action_summary(self._selected_node)
        for item in self._items.values():
            if getattr(item, "node", None) is self._selected_node:
                item.setText(1, summary)
                break

    def _selection_changed(self, current, _previous):
        if self._rebuilding:
            return
        self._capture()
        self._selected_node = getattr(current, "node", None)
        self._show_properties()
        self._update_buttons()

    def _show_properties(self):
        while self.form.rowCount():
            self.form.removeRow(0)
        self._fields = {}
        if self._selected_node is None:
            self.form.addRow(QLabel("选择一个步骤以编辑参数。\n选中“循环体 / 满足时 / 否则”可向该分支添加步骤。"))
            return
        spec = ACTIONS[self._selected_node["action"]]
        self.form.addRow(QLabel(spec.label))
        current = self.tree.currentItem()
        try:
            draft = deepcopy(self._workflow)
            draft.update(variables=self._initial_variables(), inputs=self._input_definitions())
            symbols = workflow_scope(draft, current.path)
        except ConfigurationError:
            symbols = workflow_scope(self._workflow, current.path)
        for field in spec.fields:
            value = self._selected_node.get(field.key, field.default)
            if field.kind == "bool":
                widget = QCheckBox()
                widget.setChecked(value)
            elif field.kind == "choice":
                widget = QComboBox()
                for label, data in field.choices:
                    widget.addItem(label, data)
                widget.setCurrentIndex(widget.findData(value))
            elif field.kind in {"commands", "mapping"}:
                widget = QPlainTextEdit()
                widget.setMaximumHeight(300 if field.kind == "mapping" else 120)
                widget.setMinimumHeight(170 if field.kind == "mapping" else 70)
                widget.setPlaceholderText("SSFreq: ${SSFreq}\nSSPow: ${SSPow}" if field.kind == "mapping" else "AA 03 01 EE\nAA 03 02 EE")
                if field.kind == "mapping" and not isinstance(value, str):
                    value = yaml.safe_dump(value, allow_unicode=True, sort_keys=False)
                elif isinstance(value, list):
                    value = "\n".join(value)
                widget.setPlainText(value)
            elif field.kind == "expression" or (self._selected_node["action"] == "append" and field.key == "target"):
                name_only = field.kind == "name"
                available = symbols
                if name_only:
                    input_names = {spec["name"] for spec in draft.get("inputs", [])}
                    available = {key: info for key, info in symbols.items() if info.kind == "list" and key not in input_names}
                pane, widget = expression_widget(str(value), available,
                    "list" if name_only else expression_kind(self._selected_node["action"], field.key), self.properties,
                    name_only=name_only, nonempty=self._selected_node["action"] in {"statistic", "for_each"})
                self._fields[field.key] = widget
                widget.setObjectName("workflowField_" + field.key)
                self.form.addRow(field.label, pane)
                continue
            else:
                widget = QLineEdit(str(value))
                if field.kind == "expression":
                    widget.setToolTip("支持 + - * / %、比较和逻辑；函数：abs、round、min、max、sum、len、mean。")
            widget.setObjectName("workflowField_" + field.key)
            self._fields[field.key] = widget
            if field.kind == "mapping":
                widget.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
                self.form.addRow(QLabel(field.label))
                self.form.addRow(widget)
            else:
                self.form.addRow(field.label, widget)
        if not spec.fields:
            self.form.addRow(QLabel("此动作不需要参数。"))

    def _rebuild(self, selected=None):
        self._rebuilding = True
        self._selected_node = None
        self._fields = {}
        self.tree.clear()
        self._items = {}
        chosen = None

        def add(nodes, parent, prefix=""):
            nonlocal chosen
            for index, node in enumerate(nodes, 1):
                path = f"{prefix}.{index}" if prefix else str(index)
                spec = ACTIONS[node["action"]]
                item = QTreeWidgetItem(parent, [f"{index}. {spec.label}", action_summary(node)])
                item.node = node
                item.nodes = nodes
                item.path = path
                self._items[path] = item
                if node is selected:
                    chosen = item
                for key, label in spec.branches:
                    children = node.setdefault(key, [])
                    branch = QTreeWidgetItem(item, [label, ""])
                    branch.branch_nodes = children
                    branch.path = path + "." + key
                    add(children, branch, branch.path)
                item.setExpanded(True)

        add(self._workflow["steps"], self.tree)
        self.tree.expandAll()
        self.tree.resizeColumnToContents(0)
        self._rebuilding = False
        if chosen is None and self.tree.topLevelItemCount():
            chosen = self.tree.topLevelItem(0)
        self.tree.setCurrentItem(chosen)
        if chosen is None:
            self._show_properties()
            self._update_buttons()

    def _update_buttons(self):
        item = self.tree.currentItem()
        node = getattr(item, "node", None)
        self.copy_button.setEnabled(node is not None and node["action"] not in {"output", "module_output", "result"})
        self.delete_button.setEnabled(node is not None)
        self.child_button.setEnabled(hasattr(item, "branch_nodes") or bool(node and ACTIONS[node["action"]].branches))
        if node is not None:
            index = next(i for i, value in enumerate(item.nodes) if value is node)
            self.up_button.setEnabled(index > 0)
            self.down_button.setEnabled(index < len(item.nodes) - 1)
        else:
            self.up_button.setEnabled(False)
            self.down_button.setEnabled(False)

    def _ask_action(self, as_child):
        labels = [spec.label for spec in ACTIONS.values()]
        choice, accepted = QInputDialog.getItem(self, "添加子步骤" if as_child else "添加步骤", "选择动作", labels, 0, False)
        if accepted:
            kind = next(key for key, spec in ACTIONS.items() if spec.label == choice)
            self.add_action(kind, as_child)

    def add_action(self, kind, as_child=False, branch_key=None):
        self._capture()
        item = self.tree.currentItem()
        node = getattr(item, "node", None)
        nodes = self._workflow["steps"]
        index = len(nodes)
        if kind in {"output", "module_output", "result"}:
            existing = next((n for n in nodes if n["action"] in {"output", "module_output", "result"}), None)
            if existing is not None:
                self.status_label.setText("已有最终输出，请编辑现有的“输出最终结果”步骤。")
                self._rebuild(existing)
                return
        elif hasattr(item, "branch_nodes"):
            nodes = item.branch_nodes
            index = len(nodes)
        elif as_child and node and ACTIONS[node["action"]].branches:
            branches = ACTIONS[node["action"]].branches
            if branch_key is None:
                if len(branches) == 1:
                    branch_key = branches[0][0]
                else:
                    choice, accepted = QInputDialog.getItem(self, "选择分支", "添加到", [label for _, label in branches], 0, False)
                    if not accepted:
                        return
                    branch_key = next(key for key, label in branches if label == choice)
            nodes = node[branch_key]
            index = len(nodes)
        elif node is not None:
            nodes = item.nodes
            index = next(i for i, value in enumerate(nodes) if value is node) + 1
        if kind not in {"output", "module_output", "result"} and nodes is self._workflow["steps"] and nodes and nodes[-1]["action"] in {"output", "module_output", "result"}:
            index = min(index, len(nodes) - 1)
        added = new_action(kind)
        nodes.insert(index, added)
        self._rebuild(added)
        self.tabs.setCurrentIndex(0)

    def copy_action(self):
        self._capture()
        item = self.tree.currentItem()
        if getattr(item, "node", None) is None or item.node["action"] in {"output", "module_output", "result"}:
            return
        copied = deepcopy(item.node)
        index = next(i for i, node in enumerate(item.nodes) if node is item.node)
        item.nodes.insert(index + 1, copied)
        self._rebuild(copied)

    def delete_action(self):
        self._capture()
        item = self.tree.currentItem()
        if getattr(item, "node", None) is None:
            return
        index = next(i for i, node in enumerate(item.nodes) if node is item.node)
        item.nodes.pop(index)
        self._rebuild()

    def move_action(self, direction):
        self._capture()
        item = self.tree.currentItem()
        if getattr(item, "node", None) is None:
            return
        index = next(i for i, node in enumerate(item.nodes) if node is item.node)
        target = index + direction
        if 0 <= target < len(item.nodes):
            item.nodes[index], item.nodes[target] = item.nodes[target], item.nodes[index]
            self._rebuild(item.node)

    def _initial_variables(self):
        variables = {}
        for row in range(self.variable_table.rowCount()):
            name_item = self.variable_table.item(row, 0)
            value_item = self.variable_table.item(row, 1)
            name = name_item.text().strip() if name_item else ""
            if name in variables:
                raise ConfigurationError(f"初始变量名重复: {name}")
            try:
                variables[name] = yaml.safe_load(value_item.text()) if value_item else None
            except yaml.YAMLError as exc:
                raise ConfigurationError(f"变量 {name} 的初始值格式错误") from exc
        return variables

    def build_workflow(self):
        self._capture()
        variables = self._initial_variables()
        workflow = deepcopy(self._workflow)
        workflow.update(name=self.name_edit.text().strip(), variables=variables,
                        max_steps=self.budget_spin.value(), timeout_seconds=self.timeout_spin.value())
        if "initialization" in workflow or self.initialization_combo.currentData() != "auto":
            workflow["initialization"] = self.initialization_combo.currentData()
        definitions = self._input_definitions()
        if definitions or "inputs" in workflow:
            workflow["inputs"] = definitions
        validate_workflow(workflow)
        return workflow

    def validate_flow(self):
        try:
            workflow = self.build_workflow()
        except ConfigurationError as exc:
            self.status_label.setStyleSheet("color: #bd2525")
            self.status_label.setText(str(exc))
            if isinstance(exc, WorkflowValidationError) and exc.path in self._items:
                self.tree.setCurrentItem(self._items[exc.path])
                self.tabs.setCurrentIndex(0)
            return False
        self.status_label.setStyleSheet("color: #168047")
        self.status_label.setText(f"校验通过：{workflow['name']}；最大执行 {workflow['max_steps']} 步。")
        return True

    def save_workflow(self):
        if self.validate_flow():
            self.result_workflow = self.build_workflow()
            self.accept()

    def publish_method(self):
        if not self.validate_flow():
            return
        if self.method_library is None:
            from autotesting.infrastructure.yaml_method_repository import TestMethodLibrary
            self.method_library = TestMethodLibrary()
        try:
            self.saved_method = self.method_library.publish(self.build_workflow(), self.method_id)
            self.method_id = self.saved_method["id"]
            self.status_label.setText(f"已保存到方法库：{self.saved_method['name']} · v{self.saved_method['version']}；可在项目测试方法列表调用。")
        except (ConfigurationError, OSError) as exc:
            QMessageBox.warning(self, "方法未保存", str(exc))
