"""结构化测试流程的预检和执行；无需脚本解释器或任意跳转。"""

import logging
import ast
import time
from datetime import datetime
from copy import deepcopy
from dataclasses import asdict, replace
from decimal import Decimal

from autotesting.application.rf_test_steps import (
    MHZ, MissingTestInstrumentError, StepParameters, TestExecutionCancelled, TestExecutionError, TestStepConfigurationError,
    _limit_mode, _numeric_bounds, numeric_result, power_channels,
)
from autotesting.application.power_sampling import read_power_sample
from autotesting.application.workflow_expressions import (
    Expression, FUNCTIONS, MAX_LIST_LENGTH, UNKNOWN, TEMPLATE_VARIABLE, ValueType, checked_value, merge_types, numeric,
    render_template, require_type, validate_template, value_type, variable_name,
)
from autotesting.application.workflow_schema import ACTIONS, LOOP_ACTIONS, SPECIAL_INSTRUMENT_ACTIONS, expression_kind, spectrum_field_active
from autotesting.application.workflow_serial_frame import compile_frame
from autotesting.application.workflow_spectrum import execute_spectrum, spectrum_outputs, validate_spectrum_values
from autotesting.application.workflow_text import (
    runtime_text_values, validate_filename_template, validate_message_template,
    render_message_template, workflow_runtime_text_defaults,
)
from autotesting.application.workflow_inputs import resolve_inputs
from autotesting.application.workflow_primitives import primitive_action, bounds
from autotesting.application.workflow_instruments import INSTRUMENT_STEPS, READINGS, execute_instrument
from autotesting.application.workflow_noise_figure import (
    NOISE_FIGURE_ACTION, NOISE_FIGURE_OUTPUTS, execute_noise_figure, noise_figure_plan,
)
from autotesting.application.workflow_tables import table_rows, table_spec
from autotesting.application.workflow_modules import (bindings, module_item, module_step, parameter_mapping,
    resolve_parameters, validate_parameter_types, walk_nodes, workflow_dependencies, workflow_columns)
from autotesting.domain.models import (
    ConfigurationError, POWER_CONTROL_CHANNELS, POWER_MODES, POWER_SAMPLE_CHANNEL_LABELS,
    TRACK_POWER_CHANNEL, TestItem, normalize_power_mode, parse_serial_commands,
)
from autotesting.domain.test_results import MeasurementPoint, TestStatus


logger = logging.getLogger(__name__)


class WorkflowValidationError(ConfigurationError):
    def __init__(self, path, message):
        self.path = path
        super().__init__(f"流程步骤 {path}: {message}" if path else message)


def validate_workflow(workflow, input_values=None, scopes=None):
    if not isinstance(workflow, dict):
        raise WorkflowValidationError("", "流程必须是对象")
    if not isinstance(workflow.get("name"), str) or not workflow["name"].strip():
        raise WorkflowValidationError("", "方法名称不能为空")
    variables = workflow.get("variables", {})
    if not isinstance(variables, dict) or len(variables) > 100:
        raise WorkflowValidationError("", "初始变量必须是对象，且最多 100 个")
    for key, value in variables.items():
        variable_name(key)
        checked_value(value)
    inputs = resolve_inputs(workflow, input_values)
    if set(inputs) & set(variables):
        raise WorkflowValidationError("", "输入参数不能与初始变量重名")
    budget = workflow.get("max_steps", 10000)
    timeout = workflow.get("timeout_seconds", 600)
    if type(budget) is not int or not 1 <= budget <= 100000:
        raise WorkflowValidationError("", "最大执行步数必须在 1～100000 之间")
    if type(timeout) is not int or not 1 <= timeout <= 3600:
        raise WorkflowValidationError("", "流程超时必须在 1～3600 秒之间")
    steps = workflow.get("steps")
    if not isinstance(steps, list) or not steps:
        raise WorkflowValidationError("", "请添加测试步骤，并在最后添加“输出最终结果”")
    total_nodes = 0
    module_targets = set()
    root_modules = {}
    record_keys = set()
    power_points = set()
    runtime_values = {"analyzerOffset": 0, "frontAttenuation": 0, "measurementDelay": 0,
                      **workflow_runtime_text_defaults(workflow, inputs)}
    if set(runtime_values) & (set(inputs) | set(variables)):
        raise WorkflowValidationError("", "内置运行参数为只读，输入和初始变量不能与其重名")
    initial_values = {**runtime_values, **inputs, **variables}
    if workflow.get("initialization", "auto") not in {"auto", "always"}:
        raise WorkflowValidationError("", "仪器初始化策略必须是 auto 或 always")

    def block(nodes, known, prefix="", loop_depth=0, depth=0):
        nonlocal total_nodes
        if not isinstance(nodes, list) or depth > 4:
            raise WorkflowValidationError(prefix, "子步骤必须为列表，嵌套最多 4 层")
        known = dict(known)
        for index, node in enumerate(nodes, 1):
            path = f"{prefix}.{index}" if prefix else str(index)
            try:
                if scopes is not None:
                    scopes[path] = dict(known)
                total_nodes += 1
                if total_nodes > 1000:
                    raise ConfigurationError("流程配置最多 1000 个步骤")
                if not isinstance(node, dict) or node.get("action") not in ACTIONS:
                    raise ConfigurationError("未知的流程动作")
                kind = node["action"]
                spec = ACTIONS[kind]
                permitted = {"action", "title", *(f.key for f in spec.fields), *(key for key, _ in spec.branches)}
                if "title" in node and (not isinstance(node["title"],str) or len(node["title"])>100):
                    raise ConfigurationError("步骤名称最多 100 个字符")
                if set(node) - permitted:
                    raise ConfigurationError(f"不支持的步骤参数: {', '.join(sorted(set(node) - permitted))}")
                expressions = {}
                for field in spec.fields:
                    # 旧截图步骤默认使用自动识别，不要求修改已保存的项目快照。
                    if kind == "analyzer_screenshot" and field.key == "format" and field.key not in node:
                        continue
                    if kind == "power_sample" and field.key == "skip_disabled" and field.key not in node:
                        continue
                    if field.optional and field.key not in node:
                        continue
                    if field.key not in node:
                        raise ConfigurationError(f"缺少参数: {field.label}")
                    if not spectrum_field_active(kind, field.key, node.get("mode")):
                        continue
                    value = node[field.key]
                    if kind == "power_mode" and field.key == "mode":
                        value = normalize_power_mode(value)
                    if field.kind == "expression":
                        info = Expression(value, known).infer(known)
                        require_type(info, expression_kind(kind, field.key))
                        parsed=Expression(value,known)
                        if all(part.id in {*inputs,*runtime_values,*FUNCTIONS} for part in ast.walk(parsed.node) if isinstance(part,ast.Name)):
                            constant=parsed.evaluate(initial_values)
                            info=ValueType(info.kind,info.empty,constant)
                            if kind == "analyzer_scale" and field.key == "value" and not 0.1 <= constant <= 20:
                                raise ConfigurationError("频谱仪电平 Scale 必须在 0.1～20 dB/div 之间")
                            if kind in INSTRUMENT_STEPS and (field.key in {"frequency","spacing"} or kind in {
                                "source_frequency","analyzer_frequency","analyzer_span","analyzer_rbw","analyzer_vbw","analyzer_marker_position"} and field.key=="value") and constant<=0:
                                raise ConfigurationError(f"{field.label} 必须大于 0")
                            if field.key=="seconds" and constant<0:
                                raise ConfigurationError("等待时间不能小于 0")
                            if kind == "analyzer_carrier" and field.key == "seconds" and constant != 0 and not 0.001 <= constant <= 3600:
                                raise ConfigurationError("载波搜索超时必须在 0.001～3600 秒之间")
                        expressions[field.key] = info
                    elif field.kind == "name":
                        variable_name(value)
                    elif field.kind == "channels":
                        for source in bindings(value):
                            require_type(Expression(source, known).infer(known), "list")
                        try:
                            channels = resolve_parameters(value, inputs)
                        except KeyError as exc:
                            raise ConfigurationError("采样通道必须使用固定值或流程输入参数") from exc
                        power_channels(TestItem("采样点", {"PowerChannels": channels}))
                    elif field.kind == "choice" and not any(type(value) is type(v) and value == v for _, v in field.choices):
                        if isinstance(value, str) and value.startswith("${") and value.endswith("}"):
                            info = Expression(value[2:-1], known).infer(known)
                            require_type(info, value_type(field.choices[0][1]).kind)
                        else:
                            raise ConfigurationError(f"{field.label} 的选项无效")
                    elif field.kind == "bool" and type(value) is not bool:
                        require_type(Expression(value, known).infer(known), "boolean")
                    elif field.kind == "text" and (not isinstance(value, str) or len(value) > 4096):
                        raise ConfigurationError(f"{field.label} 必须是最多 4096 字符的文本")
                    elif field.kind == "directory" and (not isinstance(value, str) or len(value) > 4096):
                        raise ConfigurationError("电脑保存目录必须为最多 4096 字符的文本")
                    elif field.kind == "commands":
                        if not parse_serial_commands(value):
                            raise ConfigurationError("请填写至少一条串口指令")
                    elif field.kind == "serial_frame":
                        compile_frame(value, known)
                    elif field.kind == "mapping":
                        mapping = parameter_mapping(value)
                        for source in bindings(mapping):
                            Expression(source, known).infer(known)
                if kind == "prompt":
                    validate_message_template(node["dialog_title"], known)
                    validate_message_template(node["message"], known)
                if (kind == "power_measure" and node["channel"] == TRACK_POWER_CHANNEL
                        and node["measurement"] in {"voltage", "current"}):
                    raise ConfigurationError("跟踪总功耗通道只能测量功率，电压和电流请分别选择 CH1 或 CH2")
                if kind == "power_sample":
                    point = node["point"].strip()
                    if not point or len(point) > 100:
                        raise ConfigurationError("功耗采样点名称须为 1～100 个字符")
                    if point in power_points:
                        raise ConfigurationError(f"功耗采样点名称重复: {point}")
                    power_points.add(point)
                    validate_power_sampling(expressions["count"].constant, expressions["interval"].constant)
                    if node.get("totals_target"):
                        target = variable_name(node["totals_target"])
                        if target in inputs or target in runtime_values:
                            raise ConfigurationError("输入参数只读，请使用独立的内部变量保存结果")
                        if target in known:
                            require_type(known[target], "list")
                        known[target] = ValueType("list")
                if kind == "result" and type(node.get("show_primary", False)) is not bool:
                    raise ConfigurationError("同时显示主结果列必须为开关值")
                outputs = {}
                if kind in SPECIAL_INSTRUMENT_ACTIONS:
                    constants = {key: info.constant for key, info in expressions.items() if info.constant is not UNKNOWN}
                    constants.update({field.key: node[field.key] for field in spec.fields if field.kind in {"text", "directory"}})
                    if kind == "analyzer_frequency_point":
                        constants["mode"] = node["mode"]
                    validate_spectrum_values(kind, constants)
                    if "prefix" in node:
                        validate_filename_template(node["prefix"], known)
                    outputs = spectrum_outputs(node)
                elif kind == NOISE_FIGURE_ACTION:
                    noise_figure_plan(node, inputs)
                    outputs = dict.fromkeys(NOISE_FIGURE_OUTPUTS, "list")
                if outputs:
                    names = [node[key] for key in outputs]
                    if len(names) != len(set(names)):
                        raise ConfigurationError("每个采集结果需要独立的结果变量")
                    for key, output_type in outputs.items():
                        name = node[key]
                        if name in {*inputs, *runtime_values}:
                            raise ConfigurationError("输入参数只读，请使用独立的内部变量保存结果")
                        if name in known and known[name].kind != output_type:
                            raise ConfigurationError(f"变量 {name} 不能改变类型")
                        known[name] = ValueType(output_type)
                if kind.startswith("scpi_"):
                    validate_template(node["command"], known)
                    for name in TEMPLATE_VARIABLE.findall(node["command"]):
                        require_type(known[name], "number")
                if kind == "append" and node["target"] not in known:
                    raise ConfigurationError(f"请先初始化列表变量: {node['target']}")
                if "target" in node and node["target"] in {*inputs, *runtime_values}:
                    raise ConfigurationError("输入参数只读，请使用独立的内部变量保存结果")
                if kind == "analyzer_peak":
                    name = node["frequency_target"]
                    if name in {*inputs, *runtime_values} or name == node["target"] or name in known and known[name].kind != "number":
                        raise ConfigurationError("峰值频率需要独立的数值结果")
                    known[name] = ValueType("number")
                if kind == "read_parameter":
                    if node["source"] not in inputs or not isinstance(inputs[node["source"]], list):
                        raise ConfigurationError("参数组必须引用列表输入")
                    for point in inputs[node["source"]]:
                        if not isinstance(point, dict):
                            raise ConfigurationError("测量点参数必须为对象")
                        if node["key"] in point:
                            require_type(value_type(point[node["key"]]), expressions["default"].kind)
                if kind == "statistic_input":
                    if inputs.get(node["parameter"]) not in {"maximum", "minimum", "average", "range", "sum"}:
                        raise ConfigurationError("统计方式输入参数无效")
                if kind in {"sample", "result"} or kind == NOISE_FIGURE_ACTION and "parameters" in node:
                    if kind=="sample" and node["display"] in {"column","points"}:
                        if node["column_key"] in record_keys:raise ConfigurationError("结果列编号不能重复")
                        record_keys.add(node["column_key"])
                        if node["display"]=="column" and loop_depth:raise ConfigurationError("循环内请选择按测量点展开结果列")
                        if node["display"]=="points":
                            if node["column"] not in known:raise ConfigurationError("请选择当前测量点的数值列")
                            require_type(known[node["column"]],"number")
                    for label in ("labels",):
                        if node.get(label) and node[label] not in inputs:
                            raise ConfigurationError("测量点名称必须引用输入参数组")
                    mapping = parameter_mapping(node["parameters"])
                    if not any(name not in inputs for source in bindings(mapping) for name in
                               (part.id for part in ast.walk(Expression(source, known).node) if isinstance(part, ast.Name) and part.id not in FUNCTIONS)):
                        params = resolve_parameters(mapping, initial_values)
                        # 逐点门限由参数校验动作检查数量和方向。
                        if not isinstance(params.get("idealValue"), list) or kind != "sample":
                            bounds(params)
                if kind == "append":
                    require_type(known[node["target"]], "list")
                    known[node["target"]] = ValueType("list", False)
                if kind == "statistic" and expressions["source"].empty is True:
                    raise ConfigurationError("统计需要非空数值列表")
                if kind == "wait" and expressions["seconds"].constant is not UNKNOWN and expressions["seconds"].constant < 0:
                    raise ConfigurationError("等待时间不能小于 0")
                if kind in LOOP_ACTIONS:
                    if node["variable"] in known:
                        raise ConfigurationError("循环变量不能覆盖已定义变量，请使用新名称")
                    if not node.get("body"):
                        raise ConfigurationError("循环体不能为空")
                    if kind == "for_each" and expressions["values"].empty is True:
                        raise ConfigurationError("遍历列表不能为空")
                    if kind == "repeat" and expressions["count"].constant is not UNKNOWN:
                        count = expressions["count"].constant
                        if count != int(count) or not 1 <= count <= budget:
                            raise ConfigurationError("循环次数必须为正整数，且不能超过最大执行步数")
                    if kind == "for_range":
                        start, stop, step = (expressions[key].constant for key in ("start", "stop", "step"))
                        if step is not UNKNOWN and step == 0:
                            raise ConfigurationError("循环步进不能为 0")
                        if all(value is not UNKNOWN for value in (start, stop, step)):
                            if (stop - start) * step < 0:
                                raise ConfigurationError("循环步进方向必须指向终止值")
                            count = int((Decimal(str(stop)) - Decimal(str(start))) / Decimal(str(step))) + 1
                            if count > budget:
                                raise ConfigurationError("范围循环次数超过最大执行步数")
                    inner = {**known, node["variable"]: ValueType("number")}
                    if kind == "for_table":
                        spec = table_spec(workflow, node["source"])
                        table_rows(workflow, inputs, node["source"], node["fallback"])
                        for column in spec["columns"]:
                            alias = node["variable"] + "_" + column["name"]
                            if alias in known:
                                raise ConfigurationError("测量点列名与已有结果冲突")
                            inner[alias] = ValueType(column["type"])
                    body_types = block(node["body"], inner,
                                       path + ".body", loop_depth + 1, depth + 1)
                    for name in known:
                        known[name] = merge_types(known[name], body_types[name])
                elif kind == "group":
                    known = block(node["body"], known, path + ".body", loop_depth, depth + 1)
                elif kind == "if":
                    yes = block(node.get("then", []), known, path + ".then", loop_depth, depth + 1)
                    no = block(node.get("else", []), known, path + ".else", loop_depth, depth + 1)
                    if not node.get("then") and not node.get("else"):
                        raise ConfigurationError("条件判断至少需要一个非空分支")
                    known.update({name: merge_types(yes[name], no[name]) for name in yes.keys() & no.keys()})
                elif kind == "break" and loop_depth == 0:
                    raise ConfigurationError("退出循环只能放在循环内部")
                elif kind in {"output", "module_output", "result"} and (prefix or index != len(nodes)):
                    raise ConfigurationError("输出最终结果必须是流程最外层的最后一步")
                if kind == "validate_parameters":
                    mapping = parameter_mapping(node["parameters"])
                    validate_parameter_types(mapping, known)
                    if all(all(part.id in inputs or part.id in FUNCTIONS for part in ast.walk(Expression(source, known).node)
                               if isinstance(part, ast.Name)) for source in bindings(mapping)):
                        module_step(node["method"]).validate(module_item({**node, "target": "validation"}, initial_values))
                if kind == "module":
                    if node["target"] in module_targets:
                        raise ConfigurationError("每个测试模块必须使用不同的结果变量")
                    module_targets.add(node["target"])
                    mapping = parameter_mapping(node["parameters"])
                    validate_parameter_types(mapping, known)
                    dynamic = False
                    for source in bindings(mapping):
                        parsed = Expression(source, known)
                        dynamic |= any(isinstance(part, ast.Name) and part.id not in inputs and part.id not in FUNCTIONS for part in ast.walk(parsed.node))
                    if not dynamic:
                        module_step(node["method"]).validate(module_item(node, initial_values))
                    if not prefix:
                        root_modules[node["target"]] = node
                if kind == "module_output" and node["source"] not in root_modules:
                    raise ConfigurationError("请选择本流程前面已执行的顶层测试模块结果")
                if kind == "record":
                    if prefix:
                        raise ConfigurationError("结果列放在最外层；循环采集值请先存入列表或使用完整测试模块")
                    if node["key"] in record_keys:
                        raise ConfigurationError("结果列 ID 不能重复")
                    record_keys.add(node["key"])
                    if (node["judge"] and expressions["minimum"].constant is not UNKNOWN and expressions["maximum"].constant is not UNKNOWN
                            and expressions["minimum"].constant > expressions["maximum"].constant):
                        raise ConfigurationError("结果列下限不能大于上限")
                if kind == "preset" and node["instrument"] == "power_supply":
                    raise ConfigurationError("电源不提供流程复位，请使用电压和输出动作")
                if kind in {"dependency_value", "dependency_values"} and not node["reference"].strip():
                    raise ConfigurationError("请填写依赖测试项 ID")
                if kind in {"set", "statistic", "analyzer_peak", "power_measure", "scpi_query", "module", "dependency_value", "dependency_values",
                            "read_parameter", "collect", "channel_samples", "power_samples", "statistic_input", "sample", *READINGS}:
                    info = expressions["expression"].variable() if kind == "set" else expressions["default"].variable() if kind == "read_parameter" else ValueType("number")
                    if kind in {"dependency_values", "collect", "channel_samples", "power_samples"}:
                        info = ValueType("list")
                    if info.kind in {"text", "references", "data"}:
                        raise ConfigurationError("内部计算变量只支持数值、布尔值和数值列表；文本输入用于模块参数")
                    if node["target"] in known and known[node["target"]].kind != info.kind:
                        raise ConfigurationError(f"变量 {node['target']} 不能改变类型")
                    known[node["target"]] = info
            except WorkflowValidationError:
                raise
            except (ConfigurationError, TestStepConfigurationError, TypeError, ValueError) as exc:
                raise WorkflowValidationError(path, str(exc)) from exc
        return known

    initial_types = {key: value_type(value) for key, value in initial_values.items()}
    for definition in workflow.get("inputs",[]):
        if definition["type"]=="table":initial_types[definition["name"]]=ValueType("data")
    for check in workflow.get("checks", []):
        condition = Expression(check["condition"], initial_values)
        require_type(condition.infer(initial_types), "boolean")
        if not condition.evaluate(initial_values):
            raise WorkflowValidationError("", check["message"])
    for definition in workflow.get("inputs", []):
        if definition["type"] == "table":
            table_rows(workflow, inputs, definition["name"])
    block(steps, initial_types)
    cleanup = workflow.get("cleanup", [])
    if not isinstance(cleanup, list) or len(cleanup) > 10:
        raise WorkflowValidationError("cleanup", "结束清理最多 10 项")
    for node in cleanup:
        if not isinstance(node, dict) or node.get("action") not in {"source_output", "source_modulation", "analyzer_spectrum"}:
            raise WorkflowValidationError("cleanup", "结束清理只允许关闭 RF、关闭调制或恢复频谱模式")
        if node["action"] != "analyzer_spectrum" and node.get("enabled") is not False:
            raise WorkflowValidationError("cleanup", "清理必须关闭输出")
    if cleanup:
        block(cleanup, initial_types, "cleanup")
    if steps[-1].get("action") not in {"output", "module_output", "result"}:
        raise WorkflowValidationError("", "流程最后一步必须为“输出最终结果”")
    temporary = TestItem("validation", {
        "steps": "testWorkflowSteps", "Workflow": workflow, "WorkflowInputs": input_values or {}})
    workflow_dependencies(temporary)
    workflow_columns(temporary)


def workflow_scope(workflow, selected_path):
    """为未完成的编辑草稿提供光标处变量；最终合法性仍由完整校验决定。"""
    known = {"analyzerOffset": ValueType("number"), "frontAttenuation": ValueType("number"),
             "measurementDelay": ValueType("number")}
    input_types = {}
    try:
        input_types = {key: value_type(value) for key, value in resolve_inputs(workflow).items()}
        input_types.update({spec["name"]: ValueType("data") for spec in workflow.get("inputs", [])
                            if spec["type"] == "table"})
    except ConfigurationError:
        pass
    known.update({key: ValueType("text") for key in workflow_runtime_text_defaults(workflow, input_types)})
    known.update(input_types)
    for key, value in workflow.get("variables", {}).items():
        try:
            known[key] = value_type(value)
        except ConfigurationError:
            pass
    found = None

    def visit(nodes, symbols, prefix="", depth=0):
        nonlocal found
        symbols = dict(symbols)
        if depth > 4:
            return symbols
        for index, node in enumerate(nodes[:1000], 1):
            path = f"{prefix}.{index}" if prefix else str(index)
            if path == selected_path:
                found = dict(symbols)
            kind = node.get("action")
            if kind in LOOP_ACTIONS:
                loop_symbols = {**symbols, node.get("variable", "index"): ValueType("number")}
                if kind == "for_table":
                    try:
                        for column in table_spec(workflow, node["source"])["columns"]:
                            loop_symbols[node["variable"] + "_" + column["name"]] = ValueType(column["type"])
                    except ConfigurationError:
                        pass
                inner = visit(node.get("body", []), loop_symbols, path + ".body", depth + 1)
                for name in symbols:
                    if name in inner and inner[name] != symbols[name]:
                        symbols[name] = ValueType(symbols[name].kind)
            elif kind == "group":
                symbols = visit(node.get("body", []), symbols, path + ".body", depth + 1)
            elif kind == "if":
                yes = visit(node.get("then", []), symbols, path + ".then", depth + 1)
                no = visit(node.get("else", []), symbols, path + ".else", depth + 1)
                for name in yes.keys() & no.keys():
                    symbols[name] = ValueType(yes[name].kind if yes[name].kind == no[name].kind else "unknown")
            elif kind in SPECIAL_INSTRUMENT_ACTIONS:
                for key, output_type in spectrum_outputs(node).items():
                    symbols[node.get(key, key)] = ValueType(output_type)
            elif kind == NOISE_FIGURE_ACTION:
                for key in NOISE_FIGURE_OUTPUTS:
                    symbols[node.get(key, key)] = ValueType("list")
            elif kind == "set":
                try:
                    info = Expression(node.get("expression", ""), symbols).infer(symbols).variable()
                except ConfigurationError:
                    info = ValueType("unknown")
                symbols[node.get("target", "value")] = info
            elif kind in {"statistic", "analyzer_peak", "power_measure", "scpi_query", "module", "dependency_value",
                          "sample", "statistic_input", *READINGS}:
                symbols[node.get("target", "value")] = ValueType("number")
                if kind == "analyzer_peak":
                    symbols[node.get("frequency_target", "markerFrequency")] = ValueType("number")
            elif kind == "read_parameter":
                try:
                    symbols[node["target"]] = Expression(node["default"], symbols).infer(symbols).variable()
                except ConfigurationError:
                    symbols[node["target"]] = ValueType("unknown")
            elif kind in {"dependency_values", "collect", "channel_samples", "power_samples"}:
                symbols[node.get("target", "value")] = ValueType("list")
            elif kind == "power_sample" and node.get("totals_target"):
                symbols[node["totals_target"]] = ValueType("list")
            elif kind == "append" and node.get("target") in symbols:
                symbols[node["target"]] = ValueType("list", False)
        return symbols

    visit(workflow.get("steps", []), known)
    return found if found is not None else known


def validate_power_sampling(count, interval):
    if count is not UNKNOWN and (not 1 <= count <= 100 or count != int(count)):
        raise ConfigurationError("采样次数必须为 1～100 的整数")
    if interval is not UNKNOWN and not 0 <= interval <= 60:
        raise ConfigurationError("采样间隔必须为 0～60 秒")


class _BreakLoop(Exception):
    pass


class WorkflowTestStep:
    def validate(self, item):
        from autotesting.application.method_templates import validate_method_reference
        validate_method_reference(item.parameters)
        validate_workflow(item.parameters.get("Workflow"), item.parameters.get("WorkflowInputs"))
        parameters = StepParameters(item)
        if any(parameters.has(key) for key in ("idealValue", "LowerLimit", "UpperLimit", "LimitMode")):
            if item.parameters["Workflow"]["steps"][-1]["action"] in {"module_output", "result"}:
                raise ConfigurationError("输出模块完整结果时，请在模块参数或流程输入中设置合格门限")
            _numeric_bounds(parameters, "maximum")

    def execute(self, item, context):
        try:
            self.validate(item)
        except ConfigurationError as exc:
            raise TestStepConfigurationError(str(exc)) from exc
        if context.run_started_at is None:
            context = replace(context, run_started_at=datetime.now())
        runner = _WorkflowRunner(item.parameters["Workflow"], context, item.parameters.get("WorkflowInputs"),
                                 item=item)
        runner.method_reference = deepcopy(item.parameters.get("WorkflowMethod"))
        try:
            value, unit = runner.execute()
            parameters = StepParameters(item)
            lower = upper = None
            if any(parameters.has(key) for key in ("idealValue", "LowerLimit", "UpperLimit", "LimitMode")):
                lower, upper = _numeric_bounds(parameters, "maximum")
            result = numeric_result(item, value, unit, minimum=lower, maximum=upper,
                                    mode=_limit_mode(parameters, "maximum"),
                                    measurements=runner.measurements, metadata=runner.metadata)
            if runner.output_module is not None:
                source = runner.output_module
                columns = tuple(point for point in runner.measurements if "column_key" in point.metadata)
                if runner.workflow["steps"][-1]["action"] == "result":
                    columns = ()  # 结构化输出已经包含本流程的结果列。
                result = replace(source, item_id=item.item_id, name=item.name, step_name=item.step,
                    measurements=source.measurements + columns,
                    metadata={**source.metadata, **runner.metadata})
            if "WorkflowMethod" in item.parameters:
                result = replace(result, metadata={**result.metadata, "workflow_method": deepcopy(item.parameters["WorkflowMethod"])})
            summaries = [runner.collected_metadata[key] for key in ("power_sample_summary", "nf_summary")
                         if key in runner.collected_metadata]
            if summaries:
                result = replace(result, message="；".join((result.message, *summaries)))
            if runner.failures:
                details = [message for message in runner.failures[:8] if message not in result.message]
                result = replace(result, status=TestStatus.FAILED,
                                 message=result.message + ("；" + "；".join(details) if details else ""))
            if runner.collected_metadata.get("nf_warnings") and not runner.failures and result.status is not TestStatus.ERROR:
                result = replace(result, status=TestStatus.MEASURED,
                                 message="噪声校准告警，仅记录测量值 · " + "，".join(runner.collected_metadata["nf_warnings"])
                                         + " · " + runner.collected_metadata["nf_summary"])
            runner.report("completed", force=True)
            return result
        except Exception as exc:
            state = "cancelled" if isinstance(exc, TestExecutionCancelled) else "error"
            if runner.trace and "cleanup" in runner.trace[-1]["step"] and runner.trace[-1]["status"] != state:
                runner.trace.append({"step": runner.current_path, "action": runner.current_action,
                    "label": "流程结束", "status": state, "detail": str(exc)})
            runner.report("cancelled" if isinstance(exc, TestExecutionCancelled) else "error", force=True)
            exc.workflow_metadata = runner.metadata
            exc.workflow_measurements = tuple(runner.measurements)
            raise


class _WorkflowRunner:
    def __init__(self, workflow, context, input_values=None, *, item=None):
        self.workflow = workflow
        self.context = context
        self.item = item
        self.inputs = resolve_inputs(workflow, input_values)
        text_values = runtime_text_values(item, context.pn, context.run_started_at)
        if "SN" not in workflow_runtime_text_defaults(workflow, self.inputs):
            text_values.pop("SN")
        self.variables = {"analyzerOffset": context.analyzer_amplitude_offset_db,
            "frontAttenuation": context.front_attenuation_db,
            "measurementDelay": context.measurement_delay_seconds,
            **text_values,
            **deepcopy(self.inputs), **deepcopy(workflow.get("variables", {}))}
        self.started = time.monotonic()
        self.deadline = self.started + workflow.get("timeout_seconds", 600)
        if context.deadline is not None:
            self.deadline = min(self.deadline, context.deadline)
        self.budget = workflow.get("max_steps", 10000)
        self.executed = 0
        self.trace = []
        self.measurements = []
        self.failures = []
        self.loops = {}
        self.expressions = {}
        self.output = None
        self.source_enabled = False
        self.current_path = ""
        self.current_action = ""
        self.loop_frames = {}
        self.last_report = float("-inf")
        self.current_loop_frames = {}
        self.module_results = {}
        self.output_module = None
        self.method_reference = None
        self.touched_instruments = set()
        self.collected_metadata = {}
        self.power_sample_data = []
        self.power_point_samples = {}
        self.spectrum_traces = []
        self.artifacts = []
        self.unavailable_instrument = None

    @property
    def metadata(self):
        return {**self.collected_metadata,
                **({"power_point_samples": self.power_point_samples} if self.power_point_samples else {}),
                "workflow_name": self.workflow["name"], "workflow_trace": self.trace,
                "workflow_method": self.method_reference,
                "workflow_inputs": deepcopy(self.inputs),
                "workflow_current_step": self.current_path,
                "workflow_loop_frames": deepcopy(self.current_loop_frames),
                "workflow_variables": deepcopy(self.variables), "workflow_failures": self.failures,
                "workflow_modules": {key: {"status": result.status.value, "value": result.value,
                    "unit": result.unit, "message": result.message, "metadata": result.metadata,
                    "measurements": [asdict(point) for point in result.measurements]} for key, result in self.module_results.items()},
                "workflow_executed_steps": self.executed,
                "unavailable_instrument": self.unavailable_instrument,
                "spectrum_traces": deepcopy(self.spectrum_traces), "artifacts": deepcopy(self.artifacts)}

    def report(self, state="running", *, force=False):
        callback = self.context.on_workflow_event
        if callback is None:
            return
        now = time.monotonic()
        if not force and now - self.last_report < .1:
            return
        self.last_report = now
        # 界面使用有限长度预览；完整数组仍保存在最终或中断记录中。
        variables = {key: deepcopy(value[:20] if isinstance(value, list) else value)
                     for key, value in list(self.variables.items())[:200]}
        event = {"state": state, "path": self.current_path,
                 "label": ACTIONS[self.current_action].label if self.current_action in ACTIONS else "",
                 "elapsed_seconds": now - self.started, "executed_steps": self.executed,
                 "loops": deepcopy(self.current_loop_frames), "variables": variables,
                 "list_lengths": {key: len(value) for key, value in self.variables.items() if isinstance(value, list)},
                 "trace": deepcopy(self.trace[-50:])}
        try:
            callback(event)
        except Exception as exc:
            logger.warning("更新流程执行界面失败，继续测试: %s", exc)

    def check(self):
        self.context.check_cancelled()
        if time.monotonic() >= self.deadline:
            raise TestExecutionError("流程执行超时")

    def evaluate(self, node, field):
        key = (node["action"], field, node[field])
        if key not in self.expressions:
            self.expressions[key] = Expression(node[field], self.variables)
        return self.expressions[key].evaluate(self.variables)

    def number(self, node, field):
        return numeric(self.evaluate(node, field))

    def now(self):
        return time.monotonic()

    def execute(self):
        error = None
        try:
            self.block(self.workflow["steps"])
        except Exception as exc:
            error = exc
            raise
        finally:
            cleanup_errors = []
            for index, node in enumerate(self.workflow.get("cleanup", []), 1):
                if INSTRUMENT_STEPS[node["action"]][1] not in self.touched_instruments:
                    continue
                record = {"step": f"cleanup.{index}", "action": node["action"], "label": ACTIONS[node["action"]].label,
                          "status": "completed", "detail": ""}
                self.trace.append(record)
                try:
                    execute_instrument(self, node, record)
                except Exception as exc:
                    record.update(status="error", detail=str(exc))
                    cleanup_errors.append(exc)
            try:
                self.close_rf()
            except Exception as exc:
                cleanup_errors.append(exc)
            if cleanup_errors:
                if error:
                    logger.warning("流程清理失败: %s", cleanup_errors[0])
                else:
                    raise cleanup_errors[0]
        return self.output

    def close_rf(self):
        if self.source_enabled:
            try:
                self.context.require_signal_source().set_output(False)
            except Exception as exc:
                self.trace.append({"step": "cleanup", "label": "关闭流程开启的 RF 输出",
                                   "status": "error", "detail": str(exc)})
                raise
            finally:
                self.source_enabled = False

    def block(self, nodes, prefix=""):
        for index, node in enumerate(nodes, 1):
            path = f"{prefix}.{index}" if prefix else str(index)
            self.current_path = path
            self.current_action = node["action"]
            self.current_loop_frames = deepcopy(self.loop_frames)
            self.check()
            if self.executed >= self.budget:
                raise TestExecutionError(f"流程步骤 {path} 超过最大执行步数 {self.budget}")
            self.executed += 1
            kind = node["action"]
            record = {"step": path, "action": kind, "label": ACTIONS[kind].label,
                      "elapsed_seconds": time.monotonic() - self.started,
                      "loops": dict(self.loops), "status": "running", "detail": ""}
            self.trace.append(record)
            self.report(force=kind in {"wait", "prompt", "serial", "serial_frame", "module", "preset", *INSTRUMENT_STEPS} or kind.startswith(("source_", "analyzer_", "power_", "scpi_")))
            logger.info("流程 %s 步骤 %s: %s", self.workflow["name"], path, record["label"])
            try:
                self.action(node, path, record)
                self.check()
                if record["status"] == "running":
                    record["status"] = "completed"
                self.report()
            except _BreakLoop:
                record["status"] = "break"
                raise
            except TestExecutionCancelled:
                record["status"] = "cancelled"
                raise
            except Exception as exc:
                detail = f"{exc}｜{record['detail']}" if kind == "serial_frame" and record["detail"] else str(exc)
                record.update(status="error", detail=detail)
                raise TestExecutionError(f"流程步骤 {path}（{record['label']}）: {exc}") from exc

    def action(self, node, path, record):
        kind = node["action"]
        for field in ACTIONS[kind].fields:
            value = node.get(field.key, field.default)
            if field.kind == "choice" and isinstance(value,str) and value.startswith("${"):
                selected = resolve_parameters(value,self.variables)
                if kind == "power_mode" and field.key == "mode":
                    selected = normalize_power_mode(selected)
                if not any(type(selected) is type(option) and selected==option for _,option in field.choices):
                    raise ConfigurationError(f"{field.label} 的选项无效")
                node = {**node,field.key:selected}
            elif field.kind == "bool" and isinstance(value,str):
                selected = self.evaluate(node,field.key)
                if type(selected) is not bool: raise ConfigurationError(f"{field.label} 需要开关值")
                node = {**node,field.key:selected}
        if kind == "group":
            self.block(node["body"], path + ".body")
        elif kind == "analyzer_configure":
            for action,field in (("analyzer_frequency","frequency"),("analyzer_span","span"),("analyzer_reference","reference")):
                execute_instrument(self,{"action":action,"value":node[field]},record)
        elif kind in INSTRUMENT_STEPS:
            execute_instrument(self, node, record)
        elif kind in SPECIAL_INSTRUMENT_ACTIONS:
            execute_spectrum(self, node, record)
        elif kind == NOISE_FIGURE_ACTION:
            execute_noise_figure(self, node, record)
        elif kind == "power_sample":
            self.sample_power(node, path, record)
        elif kind == "validate_parameters":
            module_step(node["method"]).validate(module_item({**node, "target": "validation"}, self.variables))
        elif kind == "require":
            if not self.evaluate(node, "condition"):
                raise ConfigurationError(node["message"])
        elif kind in {"read_parameter", "collect", "channel_samples", "power_samples", "sample", "result", "statistic_input"}:
            primitive_action(self, node, record)
        elif kind in LOOP_ACTIONS:
            self.loop(node, path, record)
        elif kind == "if":
            branch = "then" if bool(self.evaluate(node, "condition")) else "else"
            record["detail"] = "满足条件" if branch == "then" else "不满足条件"
            self.block(node.get(branch, []), path + "." + branch)
        elif kind == "break":
            raise _BreakLoop()
        elif kind == "set":
            value = deepcopy(self.evaluate(node, "expression"))
            self.variables[node["target"]] = value
            preview = f"{value[:8]}…（共 {len(value)} 项）" if isinstance(value, list) and len(value) > 8 else str(value)
            record["detail"] = f"{node['target']} = {preview}"
        elif kind == "append":
            values = self.variables[node["target"]]
            if not isinstance(values, list) or len(values) >= MAX_LIST_LENGTH:
                raise ConfigurationError(f"追加目标必须是少于 {MAX_LIST_LENGTH} 项的数值列表")
            value = self.number(node, "expression")
            values.append(value)
            record["detail"] = f"{node['target']} 追加 {value}，共 {len(values)} 项"
        elif kind == "statistic":
            values = self.evaluate(node, "source")
            if not isinstance(values, list) or not values:
                raise ConfigurationError("统计需要非空数值列表")
            mode = resolve_parameters(node["mode"], self.variables)
            value = {"maximum": max, "minimum": min, "average": lambda v: sum(v) / len(v),
                     "range": lambda v: max(v) - min(v), "sum": sum}[mode](values)
            self.variables[node["target"]] = checked_value(value)
            record["detail"] = f"{node['target']} = {value}（{len(values)} 项）"
        elif kind == "prompt":
            title = render_message_template(node["dialog_title"], self.variables, self.workflow.get("inputs", []))
            message = render_message_template(node["message"], self.variables, self.workflow.get("inputs", []))
            if self.context.workflow_prompt is None:
                raise TestExecutionError("当前执行环境未配置弹窗提示界面")
            record["detail"] = f"{title}：{message}"
            self.context.workflow_prompt.show_prompt(title, message, check_cancelled=self.check)
            record["detail"] += "（已确认）"
        elif kind == "wait":
            seconds = self.number(node, "seconds")
            if seconds < 0:
                raise ConfigurationError("等待时间不能小于 0")
            remaining = max(0., self.deadline - time.monotonic())
            self.context.sleep(min(seconds, remaining))
            if seconds > remaining:
                raise TestExecutionError("流程执行超时：等待时间超过流程剩余时长")
            record["detail"] = f"等待 {seconds} 秒"
        elif kind == "serial":
            commands = parse_serial_commands(node["commands"])
            self.context.send_serial_commands(commands)
            record["detail"] = "；".join(command.hex(" ").upper() for command in commands)
        elif kind == "serial_frame":
            plan = compile_frame(node["frame"], {name: ValueType("unknown") for name in self.variables})
            payload, fields = plan.render(self.variables)
            details = f"HEX {payload.hex(' ').upper()}" + (f"｜{fields}" if fields else "")
            record["detail"] = f"待发送 {details}"
            self.context.send_serial_commands((payload,), require_open=True)
            record["detail"] = f"已发送 {details}"
        elif kind == "fail":
            message = node["message"] or "流程标记不合格"
            if message not in self.failures:
                self.failures.append(message)
            record["detail"] = message
        elif kind == "stop":
            raise TestExecutionCancelled(node["message"])
        elif kind == "output":
            value = self.number(node, "expression")
            self.output = (value, node["unit"])
            record["detail"] = f"最终结果 {value} {node['unit']}"
        elif kind == "module_output":
            self.output_module = self.module_results[node["source"]]
            self.output = (self.output_module.value, self.output_module.unit)
            record["detail"] = self.output_module.message
        elif kind == "module":
            self.execute_module(node, record)
        elif kind in {"dependency_value", "dependency_values"}:
            result = replace(self.context, results_by_id={**self.context.results_by_id, **self.module_results}).find_result(node["reference"])
            if result.status is TestStatus.ERROR or result.value is None:
                raise ConfigurationError("依赖项没有有效结果")
            value = result.value if kind == "dependency_value" else [point.value for point in result.measurements if not node["unit"] or point.unit == node["unit"]]
            self.variables[node["target"]] = checked_value(value)
            record["detail"] = f"{node['target']} = {value}"
        elif kind == "record":
            value = self.number(node, "expression")
            lower, upper = self.number(node, "minimum"), self.number(node, "maximum")
            if node["judge"] and lower > upper:
                raise ConfigurationError("结果列下限不能大于上限")
            passed = lower <= value <= upper if node["judge"] else None
            self.measurements.append(MeasurementPoint(node["label"] or node["key"], value, node["unit"],
                upper if node["judge"] else None, passed, {"column_key": node["key"], "minimum": lower, "maximum": upper}))
            if passed is False:
                self.failures.append(f"{node['label'] or node['key']} 超出合格范围")
            record["detail"] = f"{node['key']} = {value} {node['unit']}"
        else:
            self.instrument_action(node, path, record)

    def sample_power(self, node, path, record):
        count, interval = self.number(node, "count"), self.number(node, "interval")
        validate_power_sampling(count, interval)
        channels = power_channels(TestItem(self.item.item_id, {"PowerChannels":
            resolve_parameters(node["channels"], self.inputs)}))
        skip_disabled = node.get("skip_disabled", False)
        if type(skip_disabled) is not bool:
            skip_disabled = bool(self.evaluate(node, "skip_disabled"))
        point = node["point"].strip()
        samples = self.power_point_samples.setdefault(point, [])
        errors = {}
        target = node.get("totals_target")
        valid_totals = []
        valid = 0
        for index in range(int(count)):
            if index:
                self.context.sleep(min(interval, max(0., self.deadline - time.monotonic())))
            sample = read_power_sample(self.context.require_power_supply, channels, self.started, check=self.check,
                                       skip_disabled=skip_disabled)
            samples.append({**sample, "point": point, "step": path,
                            "loops": deepcopy(self.loop_frames), "sample_index": index + 1})
            if not sample["errors"]:
                valid += 1
                if target:
                    valid_totals.append(sum(sample["channels"].values()))
            errors.update(sample["errors"])
            self.check()
        if target:
            self.variables[target] = valid_totals
        record["detail"] = f"{point}：{valid} 轮有效，{int(count) - valid} 轮无效"
        if errors:
            record["status"] = "warning"
            record["detail"] += "；" + "；".join(f"{POWER_SAMPLE_CHANNEL_LABELS[channel]}: {error}"
                                                for channel, error in errors.items())
            logger.warning("功耗采样 %s: %s", self.item.item_id, record["detail"])

    def execute_module(self, node, record):
        from autotesting.application.power_sampling import PowerSampler
        from autotesting.application.rf_test_steps import power_channels
        module = module_item(node, self.variables)
        # 为本流程后续功耗模块记录依赖模块执行期间的采样。
        channels = set()
        for consumer in walk_nodes(self.workflow):
            if (consumer["action"] == "module" and consumer["method"] == "testPowerConsumptionSteps"
                    or consumer["action"] == "collect" and consumer["kind"] == "power"):
                params = parameter_mapping(consumer["parameters"])
                values = {**self.inputs, **self.workflow.get("variables", {})}
                references = resolve_parameters(params.get("CalcItem", []), values)
                if module.item_id in references:
                    selected = resolve_parameters(params.get("PowerChannels", []), values)
                    channels.update(power_channels(TestItem("channels", {"PowerChannels": selected})))
        sampler = PowerSampler(self.context.require_power_supply, sorted(channels))
        def wait(seconds):
            self.check()
            self.context.sleep(min(seconds, max(0.0, self.deadline - time.monotonic())))
            self.check()
        partial_start = len(self.measurements)
        def measured(point):
            self.measurements.append(replace(point, metadata={**point.metadata, "module": node["target"]}))
            record["detail"] = f"{point.name} = {point.value} {point.unit}"
            self.report()
        context = replace(self.context, results_by_id={**self.context.results_by_id, **self.module_results},
                          sleep=wait, deadline=self.deadline, on_measurement=measured)
        completed = False
        try:
            sampler.start()
            result = module_step(node["method"]).execute(module, context)
            completed = result.status is not TestStatus.ERROR
        finally:
            sampler.stop(completed=completed)
        result = replace(result, metadata={**result.metadata, **sampler.metadata})
        self.module_results[node["target"]] = result
        self.variables[node["target"]] = numeric(result.value)
        self.measurements[partial_start:] = [replace(point, metadata={**point.metadata, "module": node["target"]}) for point in result.measurements]
        if result.status is TestStatus.FAILED:
            if result.message not in self.failures:
                self.failures.append(result.message)
        record["detail"] = result.message

    def loop(self, node, path, record):
        kind = node["action"]
        if kind == "for_table":
            values = table_rows(self.workflow, self.inputs, node["source"], node["fallback"])
        elif kind == "for_each":
            values = self.evaluate(node, "values")
            if not isinstance(values, list) or not values:
                raise ConfigurationError("遍历列表不能为空")
        elif kind == "repeat":
            count = self.number(node, "count")
            if count != int(count) or not 1 <= count <= self.budget:
                raise ConfigurationError("循环次数必须为正整数，且不能超过最大执行步数")
            values = range(int(count))
        else:
            start, stop, step = (self.number(node, field) for field in ("start", "stop", "step"))
            if step == 0 or (stop - start) * step < 0:
                raise ConfigurationError("循环步进不能为 0，且方向必须指向终止值")
            count = int((Decimal(str(stop)) - Decimal(str(start))) / Decimal(str(step))) + 1
            if count > self.budget:
                raise ConfigurationError("范围循环次数超过最大执行步数")
            values = [checked_value(float(Decimal(str(start)) + i * Decimal(str(step)))) for i in range(count)]
            if node.get("include_stop") and values[-1] != stop:
                values.append(stop)
        if len(values) > self.budget:
            raise ConfigurationError("循环次数超过最大执行步数")
        variable = node["variable"]
        record["detail"] = f"预计 {len(values)} 次；循环变量 {variable}"
        try:
            for index, value in enumerate(values, 1):
                self.check()
                self.variables[variable] = index - 1 if kind == "for_table" else value
                if kind == "for_table":
                    self.variables.update({variable + "_" + key: member for key, member in value.items()})
                self.loops[variable] = index - 1 if kind == "for_table" else value
                self.loop_frames[variable] = {"index": index, "count": len(values), "value": value}
                try:
                    self.block(node["body"], path + ".body")
                except _BreakLoop:
                    record["detail"] += f"；在 {variable} = {value} 时退出"
                    break
        finally:
            self.variables.pop(variable, None)
            if kind == "for_table":
                for column in table_spec(self.workflow, node["source"])["columns"]:
                    self.variables.pop(variable + "_" + column["name"], None)
            self.loops.pop(variable, None)
            self.loop_frames.pop(variable, None)

    def capture(self, node, path, record, value, unit):
        value = numeric(value)
        self.variables[node["target"]] = value
        self.measurements.append(MeasurementPoint(node["target"], value, unit,
            metadata={"step": path, "loops": dict(self.loops)}))
        record["detail"] = f"{node['target']} = {value} {unit}"

    def instrument_action(self, node, path, record):
        kind = node["action"]
        if kind == "preset":
            instrument = {"signal_source": self.context.require_signal_source,
                "spectrum_analyzer": self.context.require_spectrum_analyzer, "power_supply": self.context.require_power_supply}[node["instrument"]]()
            if node["instrument"] == "power_supply":
                raise ConfigurationError("电源不支持流程复位，请使用电压和输出动作")
            invalidate = getattr(instrument, "invalidate", None)
            if invalidate:
                invalidate("流程明确要求复位")
            instrument.preset()
            record["detail"] = "已强制复位"
            return
        if kind in {"analyzer_rbw", "analyzer_vbw"}:
            analyzer = self.context.require_spectrum_analyzer()
            operation = analyzer.set_resolution_bandwidth_hz if kind == "analyzer_rbw" else analyzer.set_video_bandwidth_hz
            operation(self.number(node, "value"), auto=node["auto"])
            return
        if kind == "source_modulation":
            self.context.require_signal_source().set_modulation_output(node["enabled"])
            return
        if kind.startswith("scpi_"):
            command = render_template(node["command"], self.variables)
            if node["instrument"] == "power_supply":
                supply = self.power_supply(record, reading=kind == "scpi_query")
                if supply is None:
                    return
            else:
                supply = {"signal_source": self.context.require_signal_source,
                          "spectrum_analyzer": self.context.require_spectrum_analyzer}[node["instrument"]]()
            if kind == "scpi_write":
                supply.write(command)
                record["detail"] = command
            else:
                self.capture(node, path, record, float(supply.query(command).strip()), node["unit"])
            return
        if kind.startswith("source_"):
            source = self.context.require_signal_source()
            if kind == "source_output":
                if node["enabled"]:
                    self.source_enabled = True
                source.set_output(node["enabled"])
                self.source_enabled = node["enabled"]
                record["detail"] = "开启 RF" if node["enabled"] else "关闭 RF"
            else:
                value = self.number(node, "value")
                if kind == "source_frequency":
                    source.set_frequency_hz(value * MHZ)
                else:
                    source.set_power_dbm(value)
                record["detail"] = str(value)
            return
        if kind.startswith("analyzer_"):
            analyzer = self.context.require_spectrum_analyzer()
            if kind == "analyzer_peak":
                analyzer.set_amplitude_offset_db(self.context.analyzer_amplitude_offset_db)
                self.capture(node, path, record, analyzer.peak_marker().amplitude_dbm, "dBm")
            else:
                value = self.number(node, "value")
                operation = {"analyzer_frequency": analyzer.set_center_frequency_hz,
                             "analyzer_span": analyzer.set_span_hz,
                             "analyzer_reference": analyzer.set_reference_level_dbm}[kind]
                operation(value if kind == "analyzer_reference" else value * MHZ)
                record["detail"] = str(value)
            return
        if kind == "power_measure":
            supply = self.power_supply(record, reading=True)
            mode = node["measurement"]
            if node["channel"] == TRACK_POWER_CHANNEL and mode != "power":
                raise ConfigurationError("跟踪总功耗通道只能测量功率")
            value = getattr(supply, "measure_" + mode)(node["channel"])
            self.capture(node, path, record, value, {"power": "W", "voltage": "V", "current": "A"}[mode])
            return
        # 电源控制与项目基本信息中的电源动作保持同一容错规则。
        value = self.number(node, "value") if kind in {"power_voltage", "power_current"} else None
        try:
            supply = self.context.require_power_supply()
            if kind == "power_mode":
                mode = normalize_power_mode(node["mode"])
                supply.set_power_mode(mode)
                record["detail"] = POWER_MODES[mode]
                return
            if kind == "power_voltage":
                supply.set_voltage(node["channel"], value)
            elif kind == "power_current":
                supply.set_current(node["channel"], value)
            else:
                supply.set_output(node["channel"], node["enabled"])
            record["detail"] = POWER_CONTROL_CHANNELS[node["channel"]]
        except Exception as exc:
            record.update(status="warning", detail=f"电源操作失败，继续测试: {exc}")
            logger.warning(record["detail"])

    def power_supply(self, record, *, reading=False):
        try:
            return self.context.require_power_supply()
        except MissingTestInstrumentError as exc:
            if reading:
                # 没有真实读数时保留错误结果，由主窗口继续下一测试项。
                self.unavailable_instrument = "power_supply"
                raise
            record.update(status="warning", detail=f"电源未连接，跳过此步骤，继续测试: {exc}")
            logger.warning(record["detail"])
