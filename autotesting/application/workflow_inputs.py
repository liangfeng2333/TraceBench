"""流程输入参数的声明、默认值、范围和测试项覆盖值。"""

from copy import deepcopy

import yaml

from autotesting.application.workflow_expressions import checked_value, numeric, variable_name
from autotesting.domain.models import ConfigurationError


INPUT_TYPES = (("数值", "number"), ("整数", "integer"), ("布尔值", "boolean"), ("数值列表", "list"),
               ("文本", "text"), ("测试项 ID 列表", "references"), ("测量点表格", "table"), ("结构化参数", "data"))


def validate_data(value, depth=0, budget=None):
    budget = [10000] if budget is None else budget
    budget[0] -= 1
    if budget[0] < 0:
        raise ConfigurationError("结构化参数最多 10000 个值")
    if depth > 4:
        raise ConfigurationError("结构化参数最多嵌套 4 层")
    if isinstance(value, dict):
        if len(value) > 100 or any(not isinstance(key, str) for key in value):
            raise ConfigurationError("结构化参数对象最多 100 个文本键")
        for member in value.values():
            validate_data(member, depth + 1, budget)
    elif isinstance(value, list):
        if len(value) > 1000:
            raise ConfigurationError("结构化参数列表最多 1000 项")
        for member in value:
            validate_data(member, depth + 1, budget)
    elif isinstance(value, str):
        if len(value) > 4096:
            raise ConfigurationError("参数文本过长")
    else:
        checked_value(value)


def validate_input_value(spec, value):
    name = spec["name"]
    kind = spec["type"]
    if kind in {"data", "table"}:
        validate_data(value)
    elif kind not in {"text", "references"}:
        checked_value(value)
    valid = {"number": type(value) in (int, float), "integer": type(value) is int,
             "boolean": type(value) is bool, "list": isinstance(value, list),
             "text": isinstance(value, str) and len(value) <= 4096,
             "references": isinstance(value, list) and len(value) <= 1000 and all(isinstance(v, str) and 0 < len(v) <= 100 for v in value),
             "data": True, "table": isinstance(value, list) and all(isinstance(row, dict) for row in value)}[kind]
    if not valid:
        label = dict((key, label) for label, key in INPUT_TYPES)[kind]
        raise ConfigurationError(f"输入参数 {name} 必须是{label}")
    if kind == "table":
        columns = spec.get("columns", [])
        if not columns or not isinstance(columns, list) or len(columns) > 30:
            raise ConfigurationError(f"测量点表 {name} 必须声明 1～30 个列")
        names = [variable_name(column["name"]) for column in columns]
        if len(names) != len(set(names)):
            raise ConfigurationError("测量点表列名称不能重复")
        for row in value:
            if set(row) - set(names):
                raise ConfigurationError(f"测量点表 {name} 存在未知列")
            for column in columns:
                if column["name"] in row:
                    validate_input_value(column, row[column["name"]])
        for column in columns:
            if column.get("unique"):
                members = [row[column["name"]] for row in value if column["name"] in row]
                if len(members) != len(set(members)):
                    raise ConfigurationError(f"{column.get('label', column['name'])} 不能重复")
    if kind in {"number", "integer"}:
        if "minimum" in spec and value < spec["minimum"]:
            raise ConfigurationError(f"输入参数 {name} 不能小于 {spec['minimum']}")
        if "maximum" in spec and value > spec["maximum"]:
            raise ConfigurationError(f"输入参数 {name} 不能大于 {spec['maximum']}")
    if "choices" in spec and not any(isinstance(choice, dict) and choice.get("value") == value for choice in spec["choices"]):
        raise ConfigurationError(f"输入参数 {name} 必须使用列表中的可选值")
    if spec.get("control") == "channels" and (not isinstance(value, list) or not value or any(type(v) is not int or v not in (1, 2, 3) for v in value)):
        raise ConfigurationError(f"输入参数 {name} 至少选择一个 1～3 通道")
    return deepcopy(value)


def input_specs(workflow):
    definitions = workflow.get("inputs", [])
    if not isinstance(definitions, list) or len(definitions) > 100:
        raise ConfigurationError("流程输入参数必须是列表，最多 100 个")
    names = set()
    for spec in definitions:
        if not isinstance(spec, dict):
            raise ConfigurationError("每个输入参数必须是对象")
        name = variable_name(spec.get("name"))
        if name in names:
            raise ConfigurationError(f"输入参数名重复: {name}")
        names.add(name)
        if not isinstance(spec.get("type"), str) or spec["type"] not in dict((key, label) for label, key in INPUT_TYPES):
            raise ConfigurationError(f"输入参数 {name} 的类型无效")
        for field in ("label", "unit"):
            if field in spec and (not isinstance(spec[field], str) or len(spec[field]) > 100):
                raise ConfigurationError(f"输入参数 {name} 的名称或单位过长或不是文本")
        for bound in ("minimum", "maximum"):
            if bound in spec:
                if spec["type"] not in {"number", "integer"}:
                    raise ConfigurationError(f"输入参数 {name} 只有数值和整数可以设置范围")
                numeric(spec[bound])
        if "minimum" in spec and "maximum" in spec and spec["minimum"] > spec["maximum"]:
            raise ConfigurationError(f"输入参数 {name} 的下限不能大于上限")
        if "default" not in spec:
            raise ConfigurationError(f"输入参数 {name} 缺少默认值")
        if "choices" in spec:
            choices = spec["choices"]
            if not isinstance(choices, list) or not choices or len(choices) > 100:
                raise ConfigurationError("参数选项必须为非空列表，最多 100 项")
            for choice in choices:
                if not isinstance(choice, dict) or not isinstance(choice.get("label"), str) or "value" not in choice:
                    raise ConfigurationError("参数选项缺少名称或值")
                validate_input_value({key: value for key, value in spec.items() if key != "choices"}, choice["value"])
            if not any(choice["value"] == spec["default"] for choice in choices):
                raise ConfigurationError("参数默认值必须属于可选值")
        validate_input_value(spec, spec["default"])
        if "advanced" in spec and type(spec["advanced"]) is not bool:
            raise ConfigurationError("高级参数标志必须为布尔值")
        if spec.get("control", "") not in {"", "channels", "table"}:
            raise ConfigurationError("未知参数控件")
        if spec.get("control") == "channels" and (spec["type"] != "list" or any(type(v) is not int or v not in (1, 2, 3) for v in spec["default"])):
            raise ConfigurationError("电源通道控件必须使用 1～3 的数值列表")
    return definitions


def resolve_inputs(workflow, overrides=None):
    specs = input_specs(workflow)
    overrides = {} if overrides is None else overrides
    if not isinstance(overrides, dict):
        raise ConfigurationError("流程输入值必须是对象")
    names = {spec["name"] for spec in specs}
    unknown = set(overrides) - names
    if unknown:
        raise ConfigurationError("未声明的输入参数: " + ", ".join(str(name) for name in unknown))
    return {spec["name"]: validate_input_value(spec, overrides.get(spec["name"], spec["default"])) for spec in specs}


def parse_input_text(spec, value):
    """仅供表单调用；执行器和 YAML 预检仍要求实际类型正确。"""
    if isinstance(value, str):
        try:
            if spec["type"] in {"number", "integer"}:
                value = float(value)
                if spec["type"] == "integer":
                    if not value.is_integer():
                        raise ValueError("需要整数")
                    value = int(value)
            elif spec["type"] != "text":
                value = yaml.safe_load(value)
        except (yaml.YAMLError, ValueError, OverflowError) as exc:
            raise ConfigurationError(f"输入参数 {spec['name']} 的值格式错误") from exc
    return validate_input_value(spec, value)


def parse_input_form(workflow, values):
    if not isinstance(values, dict):
        raise ConfigurationError("流程输入值必须是对象")
    specs = input_specs(workflow)
    result = {spec["name"]: parse_input_text(spec, values[spec["name"]]) for spec in specs if spec["name"] in values}
    unknown = set(values) - {spec["name"] for spec in specs}
    if unknown:
        raise ConfigurationError("存在未声明的流程输入值")
    resolve_inputs(workflow, result)
    return result
