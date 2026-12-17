"""流程树、模块参数、输入声明及测试方法发布。"""

from copy import deepcopy
from uuid import uuid4

import yaml
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractItemView, QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFormLayout, QHBoxLayout,
    QHeaderView, QInputDialog, QLabel, QLineEdit, QPlainTextEdit, QPushButton, QMessageBox,
    QSpinBox, QSplitter, QToolButton, QTabWidget, QTableWidget, QTableWidgetItem, QScrollArea,
    QTreeWidget, QTreeWidgetItem, QTreeWidgetItemIterator, QVBoxLayout, QWidget,
)

from autotesting.application.workflow_schema import LOOP_ACTIONS, ACTIONS, action_summary, empty_workflow, expression_kind, new_action, spectrum_field_active
from autotesting.application.workflow_test_step import WorkflowValidationError, validate_workflow, workflow_scope
from autotesting.application.workflow_text import workflow_runtime_text_defaults
from autotesting.application.workflow_noise_figure import NOISE_FIGURE_ACTION, NOISE_FIGURE_OUTPUTS
from autotesting.application.workflow_inputs import INPUT_TYPES, input_specs
from autotesting.presentation.windows.workflow_expression_edit import expression_widget
from autotesting.presentation.windows.workflow_serial_frame_editor import SerialFrameEditor
from autotesting.presentation.windows.combo_wheel_guard import ScrollSafeComboBox
from autotesting.presentation.theme import set_role, space_rows
from autotesting.presentation.windows.feedback_widgets import DraftIndicator, EmptyState
from autotesting.presentation.windows.operation_progress import run_with_progress
from autotesting.presentation.windows.list_edit_actions import ListEditActions, ListUndoHistory
from autotesting.application.workflow_editing import clone_steps, walk_steps
from autotesting.domain.models import ConfigurationError, normalize_power_mode, parse_serial_commands
from autotesting.presentation.windows.workflow_controls import (
    ActionPicker, ValueEditor, ConditionEditor, RuleEditor, MappingEditor, DependencyEditor, TableEditor, TableDefinitionEditor, MeasurementNameEditor, DirectoryEditor, FilenameTemplateEditor, MessageTemplateEditor)



class WorkflowEditorDialog(QDialog):
    def __init__(self, workflow=None, parent=None, *, method_library=None, method_id=None, references=()):
        super().__init__(parent)
        self.setWindowTitle("自定义测试方法 · 流程编辑器")
        self.resize(1060, 720)
        self.setMinimumSize(820, 560)
        self._workflow = deepcopy(workflow) if workflow else empty_workflow()
        self.result_workflow = None
        self.method_library = method_library
        self.method_id = method_id
        self.saved_method = None
        self.references = list(references)
        self._selected_node = None
        self._fields = {}
        self._rebuilding = False
        self._items = {}
        self._step_clipboard = None
        self._undo_history = ListUndoHistory(self._restore_step_state)
        root = QVBoxLayout(self)
        root.setContentsMargins(16, 16, 16, 16)
        root.setSpacing(10)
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
        self.advanced_toggle = QToolButton()
        self.advanced_toggle.setText("高级设置")
        self.advanced_toggle.setCheckable(True)
        root.addWidget(self.advanced_toggle)
        self.advanced_options = QWidget()
        advanced_options_layout = QHBoxLayout(self.advanced_options)
        while top.count() > 2:
            item = top.takeAt(2)
            if item.widget(): advanced_options_layout.addWidget(item.widget())
        self.advanced_options.setVisible(False)
        root.addWidget(self.advanced_options)
        policy_row = QHBoxLayout()
        policy_row.addWidget(QLabel("仪器初始化"))
        self.initialization_combo = ScrollSafeComboBox()
        self.initialization_combo.addItem("自动复用已知状态", "auto")
        self.initialization_combo.addItem("每次强制初始化", "always")
        self.initialization_combo.setCurrentIndex(self.initialization_combo.findData(self._workflow.get("initialization", "auto")))
        policy_row.addWidget(self.initialization_combo)
        policy_row.addStretch()
        self.publish_button = QPushButton("保存到方法库…")
        self.publish_button.setToolTip("立即发布到本机方法库；项目配置仍需在项目编辑窗口校验并保存")
        self.publish_button.clicked.connect(self.publish_method)
        policy_row.addWidget(self.publish_button)
        root.addLayout(policy_row)
        root.addWidget(QLabel("从上到下执行；选中循环或条件分支后，可添加子步骤。Shift+鼠标左键双击主表格的流程结果可查看执行日志。"))
        splitter = QSplitter(Qt.Orientation.Horizontal)
        root.addWidget(splitter, 1)
        self.tree = QTreeWidget()
        self.tree.setObjectName("workflowTree")
        self.tree.setAlternatingRowColors(True)
        self.tree.setUniformRowHeights(True)
        space_rows(self.tree)
        self.tree.setIndentation(22)
        self.tree.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.tree.setToolTip('Ctrl / Shift 多选；右侧编辑当前步骤；Ctrl+C / Ctrl+V / Ctrl+X / Delete 操作选中步骤；Ctrl+Z 撤销列表操作')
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
        self.form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapAllRows)
        self.form.setFormAlignment(Qt.AlignmentFlag.AlignTop)
        property_scroll=QScrollArea()
        property_scroll.setWidgetResizable(True)
        property_scroll.setWidget(self.properties)
        self.tabs.addTab(property_scroll, "步骤参数")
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
        self.tabs.addTab(variable_pane, "高级变量")
        self.tabs.setTabVisible(1, False)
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
        self.cut_button = QPushButton("剪切")
        self.paste_button = QPushButton("粘贴")
        self.delete_button = QPushButton("删除")
        self.up_button = QPushButton("上移")
        self.down_button = QPushButton("下移")
        for button in (self.add_button, self.child_button, self.copy_button, self.cut_button, self.paste_button,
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
        self.buttons.button(QDialogButtonBox.StandardButton.Save).setText("应用到项目草稿")
        self.buttons.button(QDialogButtonBox.StandardButton.Save).setToolTip("返回项目编辑窗口，校验并保存后才写入项目文件")
        self.buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("取消")
        set_role(self.add_button, "accent")
        set_role(self.delete_button, "danger")
        set_role(self.publish_button, "accent")
        set_role(self.validate_button, "accent")
        set_role(self.status_label, "hint")
        set_role(self.buttons.button(QDialogButtonBox.StandardButton.Save), "primary")
        self.buttons.accepted.connect(self.save_workflow)
        self.buttons.rejected.connect(self.reject)
        root.addWidget(self.buttons)
        self.add_button.clicked.connect(lambda: self._ask_action(False))
        self.child_button.clicked.connect(lambda: self._ask_action(True))
        self.copy_button.clicked.connect(self.copy_action)
        self.cut_button.clicked.connect(self.cut_action)
        self.paste_button.clicked.connect(self.paste_action)
        self.delete_button.clicked.connect(self.delete_action)
        self.up_button.clicked.connect(lambda: self.move_action(-1))
        self.down_button.clicked.connect(lambda: self.move_action(1))
        self.validate_button.clicked.connect(self.validate_flow)
        self.tree.currentItemChanged.connect(self._selection_changed)
        self.tabs.currentChanged.connect(self._tab_changed)
        self.advanced_toggle.toggled.connect(self._toggle_advanced)
        self.list_actions = ListEditActions(self.tree, self.copy_action, self.paste_action,
            self.cut_action, self.delete_action, self.undo_action)
        for button in (self.add_button, self.child_button, self.copy_button, self.cut_button,
                self.paste_button, self.delete_button, self.up_button, self.down_button):
            button.addAction(self.list_actions.actions['undo'])
        self.tree.itemSelectionChanged.connect(self._update_buttons)
        self._rebuild()
        self.draft_indicator = DraftIndicator(self)
        root.insertWidget(1, self.draft_indicator)
        self.tree_empty = EmptyState(self.tree.viewport(), "从第一个步骤开始", "点击“添加步骤”，选择仪器操作、数据处理或流程控制。")
        self.tree_empty.show_message(not self._workflow["steps"] and not self._workflow.get("cleanup"))

    def _toggle_advanced(self, enabled):
        self._capture()
        self.advanced_options.setVisible(enabled)
        self.tabs.setTabVisible(1, enabled)
        self._show_properties()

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
                combo = ScrollSafeComboBox()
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
                if key=="default" and definition.get("type")=="table" and definition.get("columns"):
                    self.input_table.setCellWidget(row,column,TableEditor(definition,definition.get("default",[])))
                    self.input_table.setRowHeight(row,260)

    def _input_definitions(self):
        definitions = []
        for row in range(self.input_table.rowCount()):
            spec = deepcopy(self.input_table.item(row, 0).data(Qt.ItemDataRole.UserRole) or {})
            for column, key in enumerate(("name", "label", "type", "default", "unit", "minimum", "maximum")):
                if key == "type":
                    spec[key] = self.input_table.cellWidget(row, column).currentData()
                    continue
                cell = self.input_table.item(row, column)
                widget=self.input_table.cellWidget(row,column)
                if key=="default" and isinstance(widget,TableEditor):
                    spec[key]=widget.value()
                    continue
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
        control = ScrollSafeComboBox()
        control.addItem("自动表单", "")
        control.addItem("电源通道多选", "channels")
        control.addItem("测量点表格", "table")
        control.setCurrentIndex(control.findData(spec.get("control", "")))
        layout.addRow("输入控件", control)
        choices = TableEditor({"name":"choices","columns":[
            {"name":"label","label":"显示名称","type":"text","default":"选项"},
            {"name":"value","label":"保存值","type":"data","default":0}]},spec.get("choices",[]))
        layout.addRow("下拉选项", choices)
        columns=None
        if spec["type"]=="table":
            from autotesting.application.workflow_expressions import value_type
            definitions=self._input_definitions()
            symbols={s["name"]:value_type(s["default"]) for s in definitions if s["name"]!=spec["name"]}
            labels={s["name"]:s.get("label",s["name"]) for s in definitions}
            columns=TableDefinitionEditor(spec.get("columns",[]),symbols,labels,set(symbols))
            layout.addRow("测量点列",columns)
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
                selected_choices=choices.value()
                if selected_choices:candidate["choices"]=selected_choices
                if columns is not None:
                    candidate["columns"]=columns.value();candidate["control"]="table"
                    if not isinstance(candidate["default"],list):candidate["default"]=[]
                input_specs({"inputs": [candidate]})
            except (ConfigurationError, yaml.YAMLError) as exc:
                error.setText(str(exc))
                return
            self.input_table.item(row, 0).setData(Qt.ItemDataRole.UserRole,
                {key: value for key, value in candidate.items() if key in {"advanced", "control", "choices","columns"}})
            if columns is not None:
                self.input_table.setCellWidget(row,3,TableEditor(candidate,candidate["default"]))
                self.input_table.setRowHeight(row,260)
            dialog.accept()
        buttons.accepted.connect(save)
        buttons.rejected.connect(dialog.reject)
        dialog.exec()

    def _capture(self):
        if self._selected_node is None:
            return
        if hasattr(self, "_title_edit"):
            title = self._title_edit.text().strip()
            if title:
                self._selected_node["title"] = title
        fields = {field.key: field for field in ACTIONS[self._selected_node["action"]].fields}
        for key, widget in self._fields.items():
            if isinstance(widget, (ValueEditor, MappingEditor, RuleEditor, DependencyEditor, SerialFrameEditor)):
                value = widget.value()
            elif isinstance(widget, ConditionEditor):
                value = widget.text()
            elif isinstance(widget, MessageTemplateEditor):
                value = widget.text()
            elif isinstance(widget, QCheckBox):
                value = widget.isChecked()
            elif isinstance(widget, QComboBox):
                value = widget.currentData()
            elif isinstance(widget, QPlainTextEdit):
                value = widget.toPlainText()
                if fields[key].kind == "mapping":
                    try:
                        value = yaml.safe_load(value)
                    except yaml.YAMLError:
                        pass
            else:
                value = widget.text().strip()
            if fields[key].optional and key not in self._selected_node and value == fields[key].default:
                continue
            self._selected_node[key] = value
        if self._selected_node["action"] == "sample" and "parameters" in self._fields:
            self._selected_node["judge"] = bool(self._selected_node["parameters"])
        summary = self._summary(self._selected_node)
        for item in self._items.values():
            if getattr(item, "node", None) is self._selected_node:
                item.setText(1, summary)
                title = self._selected_node.get("title") or (self._selected_node.get("label") if self._selected_node["action"]=="group" else ACTIONS[self._selected_node["action"]].label)
                item.setText(0,f"{item.nodes.index(self._selected_node)+1}. {title}")
                break

    def _selection_changed(self, current, _previous):
        if self._rebuilding:
            return
        self._capture()
        self._selected_node = getattr(current, "node", None)
        self._show_properties()
        self._update_buttons()

    def _show_properties(self):
        while self.form.rowCount(): self.form.removeRow(0)
        self._fields = {}
        if hasattr(self, "_title_edit"): del self._title_edit
        if self._selected_node is None:
            self.form.addRow(QLabel("选择步骤填写参数；选择循环体或条件分支后，可添加子步骤。"))
            return
        node = self._selected_node
        spec = ACTIONS[node["action"]]
        self.form.addRow(QLabel(spec.label))
        self._title_edit = QLineEdit(node.get("title", ""))
        self._title_edit.setPlaceholderText(spec.label)
        self.form.addRow("步骤名称（可选）", self._title_edit)
        current = self.tree.currentItem()
        draft = deepcopy(self._workflow)
        try:
            draft.update(variables=self._initial_variables(), inputs=self._input_definitions())
        except ConfigurationError: pass
        symbols = workflow_scope(draft, current.path)
        inputs = {entry["name"] for entry in draft.get("inputs", [])}
        labels = {entry["name"]:entry.get("label",entry["name"]) for entry in draft.get("inputs", [])}
        labels.update({"analyzerOffset":"主窗口后级衰减补偿", "frontAttenuation":"主窗口前级衰减补偿",
                       "measurementDelay":"额外测量延时"})
        labels.update({"timestamp":"测试项开始时间", "date":"测试项开始日期", "time":"测试项开始时分秒",
                       "PN":"当前序列号（旧版变量 PN）", "item_id":"测试项 ID", "item_name":"测试项名称"})
        if "SN" in workflow_runtime_text_defaults(draft, inputs):
            labels["SN"] = "当前序列号（SN）"
        for entry in self._items.values():
            source = getattr(entry, "node", None)
            if not source: continue
            title = source.get("title") or ACTIONS[source["action"]].label
            if "target" in source: labels[source["target"]] = title + " · 结果"
            if "frequency_target" in source: labels[source["frequency_target"]] = title + " · 频率（Hz）"
            if source["action"] == NOISE_FIGURE_ACTION:
                labels.update({source[key]: f"{title} · {label}" for key, label in NOISE_FIGURE_OUTPUTS.items() if key in source})
            if "variable" in source:
                labels[source["variable"]] = title + " · 当前次数 / 扫描值"
                if source["action"] == "for_table":
                    table = next((d for d in draft.get("inputs",[]) if d["name"]==source["source"]), {})
                    for column in table.get("columns",[]):
                        labels[source["variable"]+"_"+column["name"]] = "当前测量点 · " + column.get("label",column["name"])
        advanced = self.advanced_toggle.isChecked()
        for field in spec.fields:
            value = node.get(field.key, field.default)
            if node["action"] == "power_mode" and field.key == "mode":
                value = normalize_power_mode(value)
            hidden = field.advanced or field.kind == "name" or field.key in {"metadata", "columns", "index", "labels", "judge"}
            if node["action"] == "append" and field.key == "target":
                widget = ScrollSafeComboBox()
                for key,info in symbols.items():
                    if info.kind == "list" and key not in inputs: widget.addItem(labels.get(key,key),key)
                widget.setCurrentIndex(widget.findData(value))
                hidden = False
            elif field.key == "label" and node["action"] == "sample":
                widget=MeasurementNameEditor(value)
            elif field.key == "prefix" and node["action"] in {"analyzer_screenshot", "analyzer_read_trace"}:
                widget = FilenameTemplateEditor(value, symbols, labels)
            elif node["action"] == "prompt" and field.key in {"dialog_title", "message"}:
                widget = MessageTemplateEditor(value, symbols, labels, multiline=field.key == "message")
            elif field.key == "condition":
                widget = ConditionEditor(str(value), symbols, labels, inputs)
            elif field.key == "parameters" and node["action"] in {"sample", "result", NOISE_FIGURE_ACTION}:
                widget = RuleEditor(value, symbols, labels, inputs)
            elif field.key == "parameters" and node["action"] == "collect":
                widget = DependencyEditor(value, symbols, labels, inputs, self.references, node["kind"]=="power")
            elif field.kind == "mapping":
                widget = MappingEditor(value, symbols, labels, inputs)
            elif field.kind == "channels":
                widget = ValueEditor([value] if type(value) is int else value, symbols, labels, inputs,
                                     expected="list", storage="binding")
            elif field.kind == "expression":
                sources = {key: info for key, info in symbols.items() if key in inputs} if node["action"] == NOISE_FIGURE_ACTION else symbols
                widget = ValueEditor(str(value), sources, labels, inputs,
                    expected=expression_kind(node["action"],field.key), unit=field.unit)
            elif field.kind == "bool":
                widget = ValueEditor(value, symbols, labels, inputs, expected="boolean", storage="boolean")
            elif field.kind == "choice":
                if field.key == "kind" or (node["action"], field.key) == ("analyzer_frequency_point", "mode"):
                    widget = ScrollSafeComboBox()
                    for label,data in field.choices: widget.addItem(label,data)
                    widget.setCurrentIndex(widget.findData(value))
                    if field.key == "kind":
                        widget.currentIndexChanged.connect(self._dependent_changed)
                else:
                    expected = "text" if isinstance(field.choices[0][1],str) else "number"
                    widget = ValueEditor(value, symbols, labels, inputs, expected=expected,
                        choices=field.choices, storage="choice")
                    if field.key=="display":widget.mode.setEnabled(False)
            elif field.kind == "commands":
                widget = QPlainTextEdit(value if isinstance(value,str) else "\n".join(value))
                widget.setMaximumHeight(120);widget.setPlaceholderText("AA 03 01 EE\nAA 03 02 EE")
            elif field.kind == "serial_frame":
                widget = SerialFrameEditor(value, symbols, labels, inputs)
            elif field.kind == "directory":
                widget = DirectoryEditor(value)
            elif field.key == "source" and node["action"] == "for_table":
                widget = ScrollSafeComboBox()
                for definition in draft.get("inputs",[]):
                    if definition["type"] == "table": widget.addItem(definition.get("label",definition["name"]),definition["name"])
                widget.setCurrentIndex(widget.findData(value))
            elif field.key == "column" and node["action"] == "sample":
                widget=ScrollSafeComboBox();widget.addItem("选择当前测量点的数值列","")
                prefixes=[entry.node["variable"]+"_" for entry in self._items.values() if hasattr(entry,"node") and entry.node["action"]=="for_table"]
                for key,info in symbols.items():
                    if info.kind=="number" and any(key.startswith(prefix) for prefix in prefixes):widget.addItem(labels.get(key,key),key)
                widget.setCurrentIndex(widget.findData(value))
            elif field.key == "reference" and node["action"] in {"dependency_value","dependency_values"}:
                widget=ScrollSafeComboBox()
                for key,title in self.references:widget.addItem(title,key)
                if widget.findData(value)<0 and value:widget.addItem(value,value)
                widget.setCurrentIndex(widget.findData(value))
            else:
                widget = QLineEdit(str(value))
            widget.setObjectName("workflowField_"+field.key)
            self._fields[field.key] = widget
            label = "合格规则" if field.key=="parameters" and node["action"] in {"sample","result"} else field.label
            if field.key=="expression":label={"sample":"记录哪个数值","result":"最终主结果","set":"计算公式","append":"追加哪个数值"}.get(node["action"],label)
            if field.key=="label" and node["action"]=="sample":label="测量点名称"
            self.form.addRow(label,widget)
            self.form.setRowVisible(widget,advanced or not hidden)
            if current.path.startswith("cleanup.") and field.key=="enabled":self.form.setRowVisible(widget,False)
            if field.key == "value" and node["action"] in {"analyzer_rbw","analyzer_vbw"}:
                self.form.setRowVisible(widget, node.get("auto") is not True)
        if node["action"] in {"for_range","repeat"}:
            self.range_preview = QLabel()
            self.range_preview.setWordWrap(True)
            self.form.addRow("循环预览",self.range_preview)
            self._update_range_preview()
            for key in ("start","stop","step","count","include_stop"):
                widget=self._fields.get(key)
                if isinstance(widget,ValueEditor): widget.changed.connect(self._update_range_preview)
        if node["action"] in {"analyzer_rbw","analyzer_vbw"}:
            self._fields["auto"].changed.connect(self._bandwidth_visibility)
        if node["action"]=="sample":
            self._fields["display"].changed.connect(self._column_visibility)
            self._column_visibility()
        if node["action"] in {"analyzer_input", "analyzer_sweep", "analyzer_read_trace"}:
            key = "save_csv" if node["action"] == "analyzer_read_trace" else "auto"
            self._fields[key].changed.connect(self._spectrum_visibility)
            self._spectrum_visibility()
        if node["action"] == "analyzer_frequency_point":
            self._fields["mode"].currentIndexChanged.connect(self._spectrum_visibility)
            self._spectrum_visibility()

    def _spectrum_visibility(self):
        kind = self._selected_node["action"]
        if kind == "analyzer_input":
            self.form.setRowVisible(self._fields["attenuation"], self._fields["auto"].value() is not True)
        elif kind == "analyzer_sweep":
            self.form.setRowVisible(self._fields["seconds"], self._fields["auto"].value() is not True)
        elif kind == "analyzer_read_trace":
            for key in ("directory", "prefix"):
                self.form.setRowVisible(self._fields[key], self._fields["save_csv"].value() is not False)
        elif kind == "analyzer_frequency_point":
            mode = self._fields["mode"].currentData()
            frequency = self._fields["frequency"]
            self.form.setRowVisible(frequency, spectrum_field_active(kind, "frequency", mode))
            label = "相对当前 Marker 的频率偏移" if mode == "offset" else "指定频率"
            self.form.labelForField(frequency).setText(label)

    def _column_visibility(self):
        self.form.setRowVisible(self._fields["column"],self._fields["display"].value()=="points")

    def _dependent_changed(self,*_):
        self._capture()
        if self._selected_node["action"] == "collect" and self._selected_node["kind"] == "power":
            self._selected_node["parameters"].setdefault("PowerChannels",[1])
        self._show_properties()

    def _bandwidth_visibility(self):
        self.form.setRowVisible(self._fields["value"],self._fields["auto"].value() is not True)

    def _update_range_preview(self):
        from decimal import Decimal
        from autotesting.application.workflow_expressions import Expression
        from autotesting.application.workflow_inputs import resolve_inputs
        try:
            values={**resolve_inputs(self._workflow),**self._workflow.get("variables",{})}
            get=lambda key:Expression(self._fields[key].text(),values).evaluate(values)
            if self._selected_node["action"]=="repeat":
                count=get("count")
                if count!=int(count) or not 1<=count<=100000: raise ValueError("次数需要是正整数")
                text=f"共 {int(count)} 次"
            else:
                start,stop,step=(get(key) for key in ("start","stop","step"))
                if not step or (stop-start)*step<0: raise ValueError("请检查步进方向和数值")
                count=int((Decimal(str(stop))-Decimal(str(start)))/Decimal(str(step)))+1
                if not 1<=count<=100000: raise ValueError("循环次数超过上限")
                last=float(Decimal(str(start))+(count-1)*Decimal(str(step)))
                include=self._fields["include_stop"].value() is True
                if include and last!=stop:count+=1;last=stop
                text=f"共 {count} 次；首值 {start:g}，末值 {last:g}"+("；补测终点" if include else "；按步进停止")
            self.range_preview.setText(text)
        except (ConfigurationError,ArithmeticError,ValueError,TypeError) as exc:
            self.range_preview.setText("运行前计算；"+str(exc))

    def _summary(self,node):
        import re
        from autotesting.application.workflow_modules import walk_nodes
        labels={spec["name"]:spec.get("label",spec["name"]) for spec in self._workflow.get("inputs",[])}
        labels.update({"analyzerOffset":"主窗口后级衰减补偿","frontAttenuation":"主窗口前级衰减补偿",
                       "measurementDelay":"额外测量延时"})
        for source in walk_nodes(self._workflow):
            title=source.get("title") or ACTIONS[source["action"]].label
            if "target" in source:labels[source["target"]]=title+"的结果"
            if "frequency_target" in source:labels[source["frequency_target"]]=title+"的频率"
            if source["action"] == NOISE_FIGURE_ACTION:
                labels.update({source[key]: f"{title} · {label}" for key, label in NOISE_FIGURE_OUTPUTS.items() if key in source})
            if "variable" in source:
                labels[source["variable"]]="当前次数" if source["action"]=="repeat" else "当前行" if source["action"]=="for_table" else "当前扫描值"
                if source["action"]=="for_table":
                    spec=next((spec for spec in self._workflow.get("inputs",[]) if spec["name"]==source["source"]),{})
                    for column in spec.get("columns",[]):labels[source["variable"]+"_"+column["name"]]="当前行·"+column.get("label",column["name"])
        display=dict(node)
        if node["action"]=="sample" and "{" in node.get("label",""):display["label"]="自动生成"
        text=action_summary(display)
        if labels:
            pattern=r"\b("+"|".join(re.escape(key) for key in sorted(labels,key=len,reverse=True))+r")\b"
            text=re.sub(pattern,lambda match:labels[match[0]],text)
        return text

    def _rebuild(self, selected=None, selected_nodes=()):
        expanded = {}
        iterator = QTreeWidgetItemIterator(self.tree)
        while iterator.value() is not None:
            item = iterator.value()
            if hasattr(item, "node"):
                expanded[("node", id(item.node))] = item.isExpanded()
            elif hasattr(item, "branch_nodes"):
                expanded[("branch", id(item.branch_nodes))] = item.isExpanded()
            iterator += 1
        scroll = self.tree.verticalScrollBar().value()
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
                title=node.get("title") or (node.get("label") if node["action"]=="group" else spec.label)
                item = QTreeWidgetItem(parent, [f"{index}. {title}", self._summary(node)])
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
                    if children is selected:
                        chosen = branch
                    add(children, branch, branch.path)
                    branch.setExpanded(expanded.get(("branch", id(children)), False))
                item.setExpanded(expanded.get(("node", id(node)), node["action"] != "group"))

        add(self._workflow["steps"], self.tree)
        cleanup = self._workflow.get("cleanup", [])
        cleanup_item = QTreeWidgetItem(self.tree,["结束清理（始终执行）", "正常结束、取消或报错时依次尝试"])
        cleanup_item.branch_nodes = cleanup
        cleanup_item.path = "cleanup"
        add(cleanup, cleanup_item, "cleanup")
        cleanup_item.setExpanded(expanded.get(("branch", id(cleanup)), False))
        if cleanup is selected:
            chosen = cleanup_item
        self._cleanup_nodes = cleanup
        self.tree.resizeColumnToContents(0)
        self._rebuilding = False
        if hasattr(self, "tree_empty"):
            self.tree_empty.show_message(not self._workflow["steps"] and not self._workflow.get("cleanup"))
        emptied_main = selected is self._workflow['steps'] and not self._workflow['steps']
        if chosen is None and self.tree.topLevelItemCount() and not emptied_main:
            chosen = self.tree.topLevelItem(0)
        self.tree.setCurrentItem(chosen)
        if selected_nodes:
            selected_ids = {id(node) for node in selected_nodes}
            blocked = self.tree.blockSignals(True)
            self.tree.clearSelection()
            for item in self._items.values():
                item.setSelected(id(item.node) in selected_ids)
            self.tree.blockSignals(blocked)
            self._update_buttons()
        self.tree.verticalScrollBar().setValue(scroll)
        if selected is not None and chosen is not None:
            ancestor=chosen.parent()
            while ancestor is not None:
                ancestor.setExpanded(True)
                ancestor=ancestor.parent()
            self.tree.scrollToItem(chosen)
        if chosen is None:
            self._show_properties()
            self._update_buttons()

    def _update_buttons(self):
        if self._rebuilding:
            return
        item = self.tree.currentItem()
        node = getattr(item, "node", None)
        selected = self._selected_steps()
        self.list_actions.refresh(selected, self._step_clipboard, self._undo_history.label)
        self.copy_button.setEnabled(bool(selected))
        self.cut_button.setEnabled(bool(selected))
        self.paste_button.setEnabled(bool(self._step_clipboard))
        self.delete_button.setEnabled(bool(selected))
        self.child_button.setEnabled(hasattr(item, "branch_nodes") or bool(node and ACTIONS[node["action"]].branches))
        if node is not None and len(selected) == 1 and selected[0] is item:
            index = next(i for i, value in enumerate(item.nodes) if value is node)
            self.up_button.setEnabled(index > 0)
            self.down_button.setEnabled(index < len(item.nodes) - 1)
        else:
            self.up_button.setEnabled(False)
            self.down_button.setEnabled(False)

    def _step_state(self):
        self._capture()
        structure = []

        def remember(nodes):
            # 只记录列表结构，存留节点的后续参数编辑仍保留在节点对象上。
            structure.append((nodes, tuple(nodes)))
            for node in nodes:
                for key, _ in ACTIONS[node['action']].branches:
                    remember(node[key])

        remember(self._workflow['steps'])
        remember(self._cleanup_nodes)
        view = {}
        iterator = QTreeWidgetItemIterator(self.tree)
        while iterator.value() is not None:
            item = iterator.value()
            view[item.path] = (item.isExpanded(), item.isSelected())
            iterator += 1
        current = self.tree.currentItem()
        return {
            'structure': structure,
            'cleanup': self._cleanup_nodes,
            'had_cleanup': 'cleanup' in self._workflow,
            'view': view,
            'current': current.path if current is not None else None,
            'scroll': self.tree.verticalScrollBar().value(),
            'variable_items': tuple(self.variable_table.item(row, 0)
                for row in range(self.variable_table.rowCount())),
            'clipboard': self._step_clipboard,
        }

    def _remember_step_edit(self, label, state):
        if hasattr(self, "draft_indicator"):
            self.draft_indicator.mark()
        previous = {id(item) for item in state['variable_items']}
        state['created_variables'] = tuple(self.variable_table.item(row, 0)
            for row in range(self.variable_table.rowCount())
            if id(self.variable_table.item(row, 0)) not in previous)
        state['clipboard_after'] = self._step_clipboard
        self._undo_history.record(label, state)
        self._update_buttons()

    def _restore_step_state(self, state):
        self._capture()
        self._selected_node = None
        self._fields = {}
        for nodes, contents in state['structure']:
            nodes[:] = contents
        if state['had_cleanup'] or state['cleanup']:
            self._workflow['cleanup'] = state['cleanup']
        else:
            self._workflow.pop('cleanup', None)
        created = {id(item) for item in state['created_variables']}
        for row in range(self.variable_table.rowCount() - 1, -1, -1):
            if id(self.variable_table.item(row, 0)) in created:
                self.variable_table.removeRow(row)
        if self._step_clipboard is state['clipboard_after']:
            self._step_clipboard = state['clipboard']
        self._rebuild()
        blocked = self.tree.blockSignals(True)
        items = []
        current = None
        iterator = QTreeWidgetItemIterator(self.tree)
        while iterator.value() is not None:
            item = iterator.value()
            items.append(item)
            if item.path == state['current']:
                current = item
            iterator += 1
        self.tree.setCurrentItem(current)
        for item in items:
            expanded, selected = state['view'].get(item.path, (False, False))
            item.setExpanded(expanded)
            item.setSelected(selected)
        self.tree.blockSignals(blocked)
        self._selected_node = getattr(current, 'node', None)
        self._show_properties()
        self.tree.verticalScrollBar().setValue(state['scroll'])

    def undo_action(self):
        label = self._undo_history.undo()
        if label:
            self.status_label.setStyleSheet('')
            self.status_label.setText('已撤销：' + label)
        self._update_buttons()

    def _ask_action(self, as_child):
        item = self.tree.currentItem()
        parts=[];current=item;in_loop=False
        while current is not None:
            parts.append(current.text(0))
            node=getattr(current,"node",None)
            if node and node["action"] in LOOP_ACTIONS: in_loop=True
            current=current.parent()
        dialog = ActionPicker(" → ".join(reversed(parts)) or "流程末尾",in_loop,self)
        if dialog.exec()==QDialog.DialogCode.Accepted:
            self.add_action(dialog.selected_action,as_child)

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
        elif hasattr(item, "branch_nodes") and not (item.path == "cleanup" and not as_child):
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
        if nodes is self._cleanup_nodes:
            if kind not in {"source_output","source_modulation","analyzer_spectrum"}:
                self.status_label.setText("结束清理只允许关闭 RF、关闭调制和恢复频谱模式。")
                return
            if "enabled" in added: added["enabled"]=False
        before = self._step_state()
        identifier=uuid4().hex[:10]
        if kind == NOISE_FIGURE_ACTION:
            for field in NOISE_FIGURE_OUTPUTS:
                added[field] = added[field] + "_" + identifier
        else:
            if "target" in added: added["target"]="value_"+identifier
            if "frequency_target" in added: added["frequency_target"]="frequency_"+identifier
        if "column_key" in added: added["column_key"]="column_"+identifier
        if "variable" in added: added["variable"]="index_"+identifier
        if kind=="append":
            added["target"]="values_"+identifier
            self.add_variable(added["target"],[])
        if kind=="if":
            scope=workflow_scope(self._workflow,getattr(item,"path",""))
            candidate=next((key for key,info in reversed(list(scope.items())) if info.kind=="number"),None)
            added["condition"]=(candidate+" > 0") if candidate else "0 > 0"
        nodes.insert(index, added)
        self._rebuild(added)
        self.tabs.setCurrentIndex(0)
        self._remember_step_edit('新增步骤', before)

    def copy_action(self):
        self._capture()
        selected = self._selected_steps()
        if not selected:
            return
        if not self._can_copy_steps(selected):
            return
        self._step_clipboard = {'nodes': deepcopy([item.node for item in selected]), 'cut': False}
        self.status_label.setText(f'已复制 {len(selected)} 个步骤；选择位置后粘贴。')
        self._update_buttons()

    def _selected_steps(self):
        selected = []
        for item in self._items.values():
            if not item.isSelected():
                continue
            ancestor = item.parent()
            while ancestor is not None:
                if hasattr(ancestor, 'node') and ancestor.isSelected():
                    break
                ancestor = ancestor.parent()
            else:
                selected.append(item)
        return selected

    def _can_copy_steps(self, selected):
        if len({item.path.startswith('cleanup.') for item in selected}) > 1:
            self.status_label.setText('测试步骤与结束清理请分别复制或剪切。')
            return False
        return True

    def cut_action(self):
        self._capture()
        selected = self._selected_steps()
        if not selected:
            return
        if not self._can_copy_steps(selected):
            return
        before = self._step_state()
        self._step_clipboard = {'nodes': [item.node for item in selected], 'cut': True}
        self.delete_action(record_undo=False)
        self._remember_step_edit('剪切步骤', before)
        self.status_label.setText(f'已剪切 {len(selected)} 个步骤；选择位置后粘贴。')

    def paste_action(self):
        if not self._step_clipboard:
            return
        self._capture()
        item = self.tree.currentItem()
        if hasattr(item, 'branch_nodes'):
            nodes, index = item.branch_nodes, len(item.branch_nodes)
        elif hasattr(item, 'node'):
            nodes = item.nodes
            index = next(i for i, node in enumerate(nodes) if node is item.node) + 1
        else:
            nodes, index = self._workflow['steps'], len(self._workflow['steps'])
        clipboard = self._step_clipboard
        payload = clipboard['nodes']
        outputs = {'output', 'module_output', 'result'}
        finals = [node for node in walk_steps(payload) if node['action'] in outputs]
        if finals and (nodes is not self._workflow['steps'] or len(finals) != 1
                or payload[-1] is not finals[0]
                or any(node['action'] in outputs for node in walk_steps(self._workflow['steps']))):
            self.status_label.setText('最终结果只能位于流程末尾，且只能保留一个；本次未粘贴。')
            return
        if nodes is self._cleanup_nodes and any(node['action'] not in {'source_output', 'source_modulation', 'analyzer_spectrum'}
                or node.get('enabled', False) is not False for node in payload):
            self.status_label.setText('结束清理只允许关闭 RF、关闭调制和恢复频谱模式；本次未粘贴。')
            return
        ancestor = item.parent() if item is not None else None
        in_loop = False
        while ancestor is not None:
            in_loop = in_loop or getattr(ancestor, 'node', {}).get('action') in LOOP_ACTIONS
            ancestor = ancestor.parent()

        def outside_break(entries, inside):
            for entry in entries:
                if entry['action'] == 'break' and not inside:
                    return True
                for key, _ in ACTIONS[entry['action']].branches:
                    if outside_break(entry.get(key, []), inside or entry['action'] in LOOP_ACTIONS):
                        return True
            return False

        if outside_break(payload, in_loop):
            self.status_label.setText('退出循环只能粘贴到循环内部；本次未粘贴。')
            return
        if finals:
            index = len(nodes)
        elif nodes is self._workflow['steps'] and nodes and nodes[-1]['action'] in outputs:
            index = min(index, len(nodes) - 1)
        if clipboard['cut']:
            pasted, initial = payload, {}
        else:
            try:
                variables = self._initial_variables()
                draft = {**self._workflow, 'inputs': self._input_definitions()}
            except ConfigurationError as exc:
                self.status_label.setText(str(exc))
                return
            pasted, initial = clone_steps(payload, draft, variables)
        before = self._step_state()
        nodes[index:index] = pasted
        for key, value in initial.items():
            self.add_variable(key, value)
        if clipboard['cut']:
            self._step_clipboard = None
        self._rebuild(pasted[-1], selected_nodes=pasted)
        self.status_label.setText(f'已粘贴 {len(pasted)} 个步骤；右侧编辑当前步骤。')
        self._remember_step_edit('粘贴步骤', before)

    def delete_action(self, *, record_undo=True):
        self._capture()
        selected = self._selected_steps()
        if not selected:
            return
        before = self._step_state() if record_undo else None
        item = selected[0]
        index = next(i for i, node in enumerate(item.nodes) if node is item.node)
        nodes = item.nodes
        for entry in reversed(selected):
            position = next(i for i, node in enumerate(entry.nodes) if node is entry.node)
            entry.nodes.pop(position)
        nearby = nodes[min(index, len(nodes) - 1)] if nodes else nodes
        self._rebuild(nearby)
        if record_undo:
            self._remember_step_edit('删除步骤', before)

    def move_action(self, direction):
        selected = self._selected_steps()
        if len(selected) != 1 or self.tree.currentItem() is not selected[0]:
            return
        self._capture()
        item = self.tree.currentItem()
        if getattr(item, "node", None) is None:
            return
        index = next(i for i, node in enumerate(item.nodes) if node is item.node)
        target = index + direction
        if 0 <= target < len(item.nodes):
            before = self._step_state()
            item.nodes[index], item.nodes[target] = item.nodes[target], item.nodes[index]
            self._rebuild(item.node)
            self._remember_step_edit('移动步骤', before)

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

    def build_workflow(self, *, validate=True):
        self._capture()
        variables = self._initial_variables()
        workflow = deepcopy(self._workflow)
        if self._cleanup_nodes: workflow["cleanup"] = deepcopy(self._cleanup_nodes)
        workflow.update(name=self.name_edit.text().strip(), variables=variables,
                        max_steps=self.budget_spin.value(), timeout_seconds=self.timeout_spin.value())
        if "initialization" in workflow or self.initialization_combo.currentData() != "auto":
            workflow["initialization"] = self.initialization_combo.currentData()
        definitions = self._input_definitions()
        if definitions or "inputs" in workflow:
            workflow["inputs"] = definitions
        if validate:
            validate_workflow(workflow)
        return workflow

    def validate_flow(self):
        self._validated_workflow = None
        try:
            workflow = self.build_workflow(validate=False)
            run_with_progress(self, "正在校验流程，请稍候…", lambda: validate_workflow(workflow))
        except ConfigurationError as exc:
            self.status_label.setStyleSheet("color: #bd2525")
            self.status_label.setText(str(exc))
            if isinstance(exc, WorkflowValidationError) and exc.path in self._items:
                self.tree.setCurrentItem(self._items[exc.path])
                self.tabs.setCurrentIndex(0)
            return False
        self.status_label.setStyleSheet("color: #168047")
        self.status_label.setText(f"校验通过：{workflow['name']}；最大执行 {workflow['max_steps']} 步。")
        self._validated_workflow = workflow
        return True

    def save_workflow(self):
        if self.validate_flow():
            self.result_workflow = self._validated_workflow
            self.accept()

    def publish_method(self):
        if not self.validate_flow():
            return
        if self.method_library is None:
            from autotesting.infrastructure.yaml_method_repository import TestMethodLibrary
            self.method_library = TestMethodLibrary()
        try:
            workflow, method_id = self._validated_workflow, self.method_id
            self.saved_method = run_with_progress(self, "正在保存到方法库，请稍候…",
                lambda: self.method_library.publish(workflow, method_id))
            self.method_id = self.saved_method["id"]
            self.status_label.setText(f"已保存到方法库：{self.saved_method['name']} · v{self.saved_method['version']}；可在项目测试方法列表调用。")
        except (ConfigurationError, OSError) as exc:
            QMessageBox.warning(self, "方法未保存", str(exc))
