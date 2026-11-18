"""完整方法的兼容调用、参数绑定、依赖和结果列声明。"""

import re
import math
from copy import deepcopy
from dataclasses import dataclass

import yaml

from autotesting.application.workflow_expressions import Expression
from autotesting.domain.models import ConfigurationError, TestItem


MODULES = (("增益测量", "testGainSteps"), ("增益平坦度", "testDeltSteps"),
           ("相位噪声", "testPNSteps"), ("饱和功率", "testPowerSteps"),
           ("IMD3", "testIMDSteps"), ("功耗统计", "testPowerConsumptionSteps"))
BINDING = re.compile(r"^\$\{(.+)\}$", re.S)


@dataclass(frozen=True)
class WorkflowDependency:
    reference: str
    channels: tuple = ()
    power_point: str = ""

    @property
    def needs_power(self):
        return bool(self.channels or self.power_point)


def module_step(method):
    from autotesting.application.rf_test_steps import (GainTestStep, GainFlatnessTestStep, PhaseNoiseTestStep,
        SaturationPowerTestStep, Imd3TestStep, PowerConsumptionTestStep)
    implementations = dict(zip((key for _, key in MODULES), (GainTestStep, GainFlatnessTestStep, PhaseNoiseTestStep,
        SaturationPowerTestStep, Imd3TestStep, PowerConsumptionTestStep)))
    if method not in implementations:
        raise ConfigurationError("未知测试模块")
    return implementations[method]()


def parameter_mapping(value):
    from autotesting.application.workflow_inputs import validate_data
    if isinstance(value, str):
        try:
            value = yaml.safe_load(value)
        except yaml.YAMLError as exc:
            raise ConfigurationError("模块参数格式错误") from exc
    if not isinstance(value, dict) or any(not isinstance(key, str) for key in value):
        raise ConfigurationError("模块参数必须是参数名与参数值组成的对象")
    validate_data(value)
    if any(key in value for key in ("steps", "name", "Workflow", "PowerOn", "PowerOff", "BeforeTestCommands", "AfterTestCommands")):
        raise ConfigurationError("模块参数只填写测量参数，电源和串口动作请在流程中设置")
    return value


def validate_parameter_types(mapping, symbols):
    expected = {"CalcItem": {"references", "list"}, "PowerChannels": {"list"}, "PowerSamplePoint": {"text"},
        "PNOffsetsHz": {"list"},
        "idealValue": {"number", "list", "data"}, "LowerLimit": {"number"}, "UpperLimit": {"number"},
        "LimitMode": {"text"}, "PowerStatistic": {"text"}, "GainPoints": {"data", "list"},
        "SARBWAuto": {"boolean"}, "SAVBWAuto": {"boolean"}}
    numeric_names = {"SSFreq", "SSPow", "SAMidFreq", "SASpan", "SARLEV", "SSPathLoss", "PresetTime", "SettlingTime",
        "SSStartPow", "SSStopPow", "SSPowStep", "SaturationDeltaDb", "ToneSpacingHz", "IMDTargetPower", "MultitoneSetupTime",
        "PhaseNoiseApplicationTime", "PhaseNoiseConfigTime", "CarrierSearchTime", "MarkerSettlingTime", "SARBWHz", "SAVBWHz"}
    expected.update({name: {"number"} for name in numeric_names})
    for key, value in mapping.items():
        if isinstance(value, str) and BINDING.fullmatch(value):
            info = Expression(BINDING.fullmatch(value)[1], symbols).infer(symbols)
            if key in expected and info.kind not in expected[key]:
                raise ConfigurationError(f"模块参数 {key} 的绑定类型不正确")


def bindings(value):
    if isinstance(value, dict):
        for member in value.values():
            yield from bindings(member)
    elif isinstance(value, list):
        for member in value:
            yield from bindings(member)
    elif isinstance(value, str) and BINDING.fullmatch(value):
        yield BINDING.fullmatch(value)[1]


def resolve_parameters(value, variables):
    if isinstance(value, dict):
        if set(value) == {"table", "column"}:
            table = variables.get(value["table"])
            if not isinstance(table, list) or not table:
                raise ConfigurationError("结果列对应的测量点表不能为空")
            return [row[value["column"]] for row in table]
        return {key: resolve_parameters(member, variables) for key, member in value.items()}
    if isinstance(value, list):
        return [resolve_parameters(member, variables) for member in value]
    if isinstance(value, str) and BINDING.fullmatch(value):
        expression = BINDING.fullmatch(value)[1].strip()
        return deepcopy(variables[expression] if expression in variables else Expression(expression, variables).evaluate(variables))
    return deepcopy(value)


def module_item(node, variables):
    parameters = resolve_parameters(parameter_mapping(node["parameters"]), variables)
    if parameters.get("GainPoints") == []:
        parameters.pop("GainPoints")
    return TestItem(node["target"], {**parameters, "name": node["target"], "steps": node["method"]})


def walk_nodes(workflow):
    from autotesting.application.workflow_schema import ACTIONS
    def visit(nodes):
        for node in nodes:
            yield node
            for key, _ in ACTIONS[node["action"]].branches:
                yield from visit(node.get(key, []))
    return visit(workflow.get("steps", []))


def workflow_dependencies(item):
    """返回外部依赖项及其所需的功耗通道、采样点。"""
    from autotesting.application.workflow_inputs import resolve_inputs
    from autotesting.application.rf_test_steps import power_channels, power_sample_point
    if item.step != "testWorkflowSteps":
        if item.step == "testPowerConsumptionSteps":
            return [WorkflowDependency(ref, tuple(power_channels(item)), power_sample_point(item))
                    for ref in item.parameters.get("CalcItem", [])]
        if item.step == "testDeltSteps":
            return [WorkflowDependency(ref) for ref in item.parameters.get("CalcItem", [])]
        return []
    workflow = item.parameters["Workflow"]
    values = resolve_inputs(workflow, item.parameters.get("WorkflowInputs"))
    dependencies = []
    internal_targets = {node["target"] for node in walk_nodes(workflow) if node["action"] == "module"}
    from autotesting.application.workflow_schema import ACTIONS

    def visit(nodes, available):
        available = set(available)
        for node in nodes:
            references, selected, point = [], (), ""
            if node["action"] in {"module", "collect"}:
                mapping = parameter_mapping(node["parameters"])
                if node["action"] == "collect" or node["method"] in {"testDeltSteps", "testPowerConsumptionSteps"}:
                    try:
                        references = resolve_parameters(mapping.get("CalcItem", []), values)
                        channels = resolve_parameters(mapping.get("PowerChannels", []), values)
                        point_value = resolve_parameters(mapping.get("PowerSamplePoint", ""), values)
                    except (KeyError, ConfigurationError) as exc:
                        raise ConfigurationError("依赖项、功耗通道和采样点必须使用固定值或输入参数") from exc
                    if not isinstance(references, list) or not references or any(not isinstance(ref, str) or not ref for ref in references):
                        raise ConfigurationError("模块 CalcItem 必须是非空测试项 ID 列表")
                    needs_power = node["kind"] == "power" if node["action"] == "collect" else node["method"] == "testPowerConsumptionSteps"
                    if needs_power:
                        params = TestItem(item.item_id, {"PowerChannels": channels, "PowerSamplePoint": point_value})
                        point = power_sample_point(params)
                        selected = () if point and channels == [] else tuple(power_channels(params))
            elif node["action"] in {"dependency_value", "dependency_values"}:
                references = [node["reference"]]
            for reference in references:
                if reference in internal_targets:
                    if reference not in available:
                        raise ConfigurationError(f"模块依赖 {reference} 必须在同一执行路径中先完成")
                    if point:
                        raise ConfigurationError(f"模块依赖 {reference} 只支持全程功耗采样")
                else:
                    dependencies.append(WorkflowDependency(reference, selected, point))
            if node["action"] == "module":
                available.add(node["target"])
            for key, _ in ACTIONS[node["action"]].branches:
                visit(node.get(key, []), available)

    visit(workflow["steps"], set())
    return dependencies


def workflow_columns(item):
    """在执行前确定输出列；相噪模块保留每个频偏点，其余输出可声明具名列。"""
    from autotesting.application.workflow_inputs import resolve_inputs
    if item.step != "testWorkflowSteps":
        return []
    workflow = item.parameters["Workflow"]
    output = workflow["steps"][-1]
    columns = [(node["key"], node["label"] or node["key"], "column_key", node["key"])
               for node in walk_nodes(workflow) if node["action"] == "record"]
    values = resolve_inputs(workflow, item.parameters.get("WorkflowInputs"))
    from autotesting.application.workflow_tables import table_rows, table_spec
    def sample_columns(nodes,parents=()):
        result=[]
        for node in nodes:
            if node["action"]=="sample" and node.get("display")=="column":
                label = node["label"].replace("{item_name}", item.name) or item.name
                result.append((node["column_key"],label,"column_key",node["column_key"]))
            elif node["action"]=="sample" and node.get("display")=="points":
                loop=next((parent for parent in reversed(parents) if parent["action"]=="for_table" and node["column"].startswith(parent["variable"]+"_")),None)
                if loop is None:raise ConfigurationError("按测量点展开结果列需要放在表格循环内，并选择当前行的数值列")
                key=node["column"][len(loop["variable"])+1:]
                rows=table_rows(workflow,values,loop["source"],loop["fallback"])
                entries=[row[key] for row in rows]
                if not entries or any(type(value) not in (int,float) for value in entries) or len(entries)!=len(set(entries)):
                    raise ConfigurationError("结果列依据必须是非空、不重复的数值列")
                for value in entries:
                    label=(f"{value/1e6:g}MHz" if value>=1e6 else f"{value/1000:g}kHz" if value>=1000 else f"{value:g}Hz") if key=="offset_hz" else f"{value:g}"
                    result.append((f"{node['column_key']}:{float(value):g}",f"{item.name}_{label}","result_column_"+node["column_key"],float(value)))
            from autotesting.application.workflow_schema import ACTIONS
            for branch,_ in ACTIONS[node["action"]].branches:
                result.extend(sample_columns(node.get(branch,[]),(*parents,node)))
        return result
    columns=sample_columns(workflow["steps"])+columns
    if output["action"] == "result":
        values = resolve_inputs(workflow, item.parameters.get("WorkflowInputs"))
        for key, expression in parameter_mapping(output.get("columns", {})).items():
            try:
                entries = resolve_parameters(expression, values)
            except (KeyError, ConfigurationError) as exc:
                raise ConfigurationError("结果列必须使用固定值或输入参数") from exc
            if (not isinstance(entries, list) or not entries or any(type(value) not in (int, float) or
                    not math.isfinite(value) or key == "offset_hz" and value <= 0 for value in entries)
                    or len(set(entries)) != len(entries)):
                raise ConfigurationError("结果列必须为非空、不重复的数值列表；频偏点必须大于 0")
            def display(value):
                return f"{value / 1e6:g}MHz" if value >= 1e6 else f"{value / 1000:g}kHz" if value >= 1000 else f"{value:g}Hz"
            columns = [(f"pn:{float(value):g}" if key == "offset_hz" else f"{key}:{float(value):g}",
                f"{item.name}_{display(value) if key == 'offset_hz' else f'{value:g}'}", key, float(value))
                for value in entries] + columns
        return columns
    if output["action"] == "module_output":
        node = next((node for node in walk_nodes(workflow) if node["action"] == "module" and node["target"] == output["source"]), None)
        if node and node["method"] == "testPNSteps":
            variables = resolve_inputs(workflow, item.parameters.get("WorkflowInputs"))
            params = parameter_mapping(node["parameters"])
            try:
                offsets = resolve_parameters(params["PNOffsetsHz"], variables)
            except (KeyError, ConfigurationError) as exc:
                raise ConfigurationError("多列相噪输出的频偏点必须使用固定值或输入参数") from exc
            if (not isinstance(offsets, list) or not offsets or any(type(x) not in (int, float) or not math.isfinite(x) or x <= 0 for x in offsets)
                    or len(set(offsets)) != len(offsets)):
                raise ConfigurationError("相噪频偏点必须为正数列表")
            def label(offset):
                return f"{offset / 1e6:g}MHz" if offset >= 1e6 else f"{offset / 1000:g}kHz" if offset >= 1000 else f"{offset:g}Hz"
            return [(f"pn:{float(offset):g}", f"{item.name}_{label(offset)}", "offset_hz", float(offset)) for offset in offsets] + columns
    return columns
