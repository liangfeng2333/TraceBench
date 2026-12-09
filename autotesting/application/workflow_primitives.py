"""测量记录、门限判定和依赖数据读取。"""

from dataclasses import replace
from string import Formatter

from autotesting.application.rf_test_steps import (
    StepParameters, TestExecutionError, _numeric_bounds,
    _limit_mode, _passes_bounds, _expected_bounds, numeric_result,
    power_channels, power_sample_point,
)
from autotesting.application.power_sampling import select_power_samples
from autotesting.application.workflow_modules import resolve_parameters
from autotesting.domain.models import ConfigurationError, POWER_SAMPLE_CHANNELS, TestItem
from autotesting.domain.test_results import MeasurementPoint, TestStatus




def bounds(parameters, index=-1):
    """通用标量或逐点门限，空配置表示仅记录。"""
    if "mode" in parameters:
        mode = parameters["mode"]
        if mode == "none":
            return "maximum", None, None
        parameters = {"LimitMode": mode, **({"LowerLimit": parameters["minimum"]} if mode in {"minimum", "inside", "outside"} else {}),
            **({"UpperLimit": parameters["maximum"]} if mode in {"maximum", "inside", "outside"} else {})}
        if mode in {"inside", "outside"}:
            parameters["idealValue"] = [parameters["LowerLimit"], parameters["UpperLimit"]]
    params = StepParameters(TestItem("limits", parameters))
    mode = _limit_mode(params, "maximum")
    if not any(key in parameters for key in ("idealValue", "LowerLimit", "UpperLimit")):
        return mode, None, None
    if index >= 0 and "idealValue" in parameters:
        targets = parameters["idealValue"]
        # 标量上下限共用；列表按序选取，区间对也可供所有测量点共用。
        if mode in {"inside", "outside"}:
            if isinstance(targets, list) and targets and isinstance(targets[0], list):
                targets = targets[index]
        elif isinstance(targets, list):
            targets = targets[index]
        params = StepParameters(TestItem("limits", {**parameters, "idealValue": targets}))
    lower, upper = _numeric_bounds(params, mode)
    return mode, lower, upper


def margin(value, lower, upper, mode):
    if mode == "outside":
        return min(value - lower, upper - value)
    if lower is not None and upper is not None:
        return max(lower - value, value - upper)
    return value - upper if upper is not None else lower - value if lower is not None else 0


def metadata_values(mapping, variables):
    values = resolve_parameters(mapping, variables)
    return {key: (value["value"] if value["valid"] else None)
            if isinstance(value, dict) and set(value) == {"value", "valid"} else value
            for key, value in values.items()}


def measurement_label(template, variables, inputs):
    parts = []
    for literal, name, spec, conversion in Formatter().parse(template):
        parts.append(literal)
        if name is None:
            continue
        if name not in variables or conversion:
            raise ConfigurationError(f"测量名称引用无效变量: {name}")
        value = variables[name]
        if spec == "label":
            choices = next((entry.get("choices", []) for entry in inputs if entry["name"] == name), [])
            parts.append(next((entry["label"] for entry in choices if entry["value"] == value), str(value)))
        else:
            parts.append(format(value, spec))
    return ''.join(parts)




def primitive_action(runner, node, record):
    kind = node["action"]
    if kind == "read_parameter":
        points = runner.inputs[node["source"]]
        index = runner.number(node, "index")
        if index != int(index) or index < 0 or not isinstance(points, list):
            raise ConfigurationError("参数组需要列表和非负整数索引")
        value = runner.evaluate(node, "default")
        if points:
            if index >= len(points) or not isinstance(points[int(index)], dict):
                raise ConfigurationError("参数组索引越界或内容不是对象")
            value = points[int(index)].get(node["key"], value)
        runner.variables[node["target"]] = value
    elif kind == "collect":
        collect(runner, node, record)
    elif kind in {"channel_samples", "power_samples"}:
        channel = runner.number(node, "channel")
        if channel not in POWER_SAMPLE_CHANNELS:
            raise ConfigurationError("请选择 CH1、CH2、CH3、PARA（5）或跟踪总功耗（6）")
        runner.variables[node["target"]] = [sample["channels"][str(int(channel))] for sample in runner.power_sample_data]
    elif kind == "statistic_input":
        values = runner.evaluate(node, "source")
        mode = runner.inputs[node["parameter"]]
        if not isinstance(values, list) or not values:
            raise ConfigurationError("统计需要非空数值列表")
        runner.variables[node["target"]] = {"maximum": max, "minimum": min,
            "average": lambda v: sum(v) / len(v), "range": lambda v: max(v) - min(v), "sum": sum}[mode](values)
    elif kind == "sample":
        parameters = resolve_parameters(node["parameters"], runner.variables)
        index = runner.number(node, "index")
        if index != int(index) or index < -1:
            raise ConfigurationError("门限索引必须是 -1 或非负整数")
        index = int(index)
        mode, lower, upper = bounds(parameters, index)
        value = runner.number(node, "expression")
        metadata = metadata_values(node["metadata"], runner.variables)
        if node["display"]=="column":
            metadata["column_key"]=node["column_key"]
        elif node["display"]=="points":
            metadata["result_column_"+node["column_key"]]=runner.variables[node["column"]]
        if node["judge"]:
            metadata.update(minimum=lower, maximum=upper)
        if node["unit"] == "dBc/Hz":
            metadata.update(limit_mode=mode, lower_limit=lower, upper_limit=upper)
            metadata.pop("minimum", None)
            metadata.pop("maximum", None)
        label = measurement_label(node["label"], runner.variables, runner.workflow.get("inputs", [])) or runner.item.name
        if node["labels"]:
            labels = runner.inputs[node["labels"]]
            if labels:
                label = str(labels[index].get("name", f"增益点{index + 1}"))
        has_limits = lower is not None or upper is not None
        passed = _passes_bounds(value, lower, upper, mode) if node["judge"] and has_limits else None
        point = MeasurementPoint(label, value, node["unit"],
            (upper if upper is not None else lower) if node["judge"] else None, passed, metadata)
        runner.measurements.append(point)
        runner.context.record_measurement(point)
        runner.variables[node["target"]] = margin(value, lower, upper, mode)
        record["detail"] = f"{label} = {value} {node['unit']}"
    elif kind == "result":
        value = runner.number(node, "expression")
        parameters = resolve_parameters(node["parameters"], runner.variables)
        mode, lower, upper = bounds(parameters)
        result = numeric_result(runner.item, value, node["unit"], minimum=lower, maximum=upper, mode=mode,
            measurements=runner.measurements, metadata={**runner.collected_metadata,
                **metadata_values(node["metadata"], runner.variables)})
        if runner.power_sample_data:
            result = replace(result, metadata={**result.metadata, "channel_statistics_w": {
                str(int(point.metadata["channel"])): point.value for point in runner.measurements if "channel" in point.metadata}})
        if node["judgment"] == "numeric_and_columns":
            failures = [point.name for point in runner.measurements
                        if "column_key" in point.metadata and point.passed is False]
            primary_metadata = {**result.metadata, "primary_result_passed": result.passed}
            if failures:
                result = replace(result, status=TestStatus.FAILED, message=f"{result.message}；{'、'.join(failures)}不合格")
            result = replace(result, metadata=primary_metadata)
        elif node["judgment"] == "all":
            points = [point for point in runner.measurements if "column_key" not in point.metadata]
            judged = [point for point in points if point.passed is not None]
            status = TestStatus.MEASURED if not judged else TestStatus.PASSED if all(p.passed for p in judged) else TestStatus.FAILED
            result = replace(result, status=status,
                expected=[point.limit if point.metadata.get("lower_limit") is None or point.metadata.get("upper_limit") is None
                    else _expected_bounds(point.metadata["lower_limit"], point.metadata["upper_limit"])
                    for point in points] if node["unit"] == "dB margin" else result.expected)
        elif node["judgment"] == "last" and runner.measurements:
            indices = [i for i, point in enumerate(runner.measurements) if "column_key" not in point.metadata]
            if not indices:
                raise ConfigurationError("末点判定需要至少一个测量点")
            index = indices[-1]
            runner.measurements[index] = replace(runner.measurements[index], limit=upper if upper is not None else lower, passed=result.passed)
            result = replace(result, measurements=tuple(runner.measurements))
        runner.output_module = result
        runner.output = (value, node["unit"])
        record["detail"] = f"{value} {node['unit']}"


def collect(runner, node, record):
    """收集依赖测量或原始功耗采样；统计计算由后续流程步骤完成。"""
    parameters = resolve_parameters(node["parameters"], runner.variables)
    values, points, samples, invalid, dependencies = [], [], [], [], []
    params = TestItem(runner.item.item_id, parameters)
    power = node["kind"] == "power"
    point = power_sample_point(params) if power else ""
    channels = power_channels(params) if power and not (point and parameters.get("PowerChannels", []) == []) else []
    for reference in parameters["CalcItem"]:
        runner.check()
        result = replace(runner.context, results_by_id={**runner.context.results_by_id, **runner.module_results}).find_result(reference)
        if power:
            if result.item_id in dependencies:
                continue
            valid_rounds, invalid_rounds, issue = select_power_samples(result, channels, point)
            samples.extend({**sample, "item_id": result.item_id} for sample in valid_rounds)
            invalid.extend({**sample, "item_id": result.item_id} for sample in invalid_rounds)
            dependencies.append(result.item_id)
            if issue:
                runner.collected_metadata["invalid_power_samples"] = invalid
                raise TestExecutionError(f"依赖项 {reference}: {issue}")
        else:
            if result.status is TestStatus.ERROR or result.value is None:
                raise TestExecutionError(f"依赖项 {reference} 没有可用于计算的数值")
            selected = [point for point in result.measurements if not node["unit"] or point.unit == node["unit"]]
            if not selected:
                selected = [MeasurementPoint(result.name, result.value, result.unit or node["unit"])]
            points.extend(selected)
            values.extend(point.value for point in selected)
    if power:
        values = [sum(sample["channels"].values()) for sample in samples]
        reasons = dict.fromkeys(f"{sample['item_id']} CH{ch}: {reason}"
                                for sample in invalid for ch, reason in sample["errors"].items())
        summary = f"功耗采样 {len(samples)} 轮有效，{len(invalid)} 轮无效"
        if reasons:
            summary += "（" + "；".join(list(reasons)[:5]) + "）"
        sampled_channels = channels or sorted({int(channel) for sample in samples for channel in sample["channels"]})
        runner.collected_metadata.update(channels=sampled_channels, dependencies=dependencies,
            sample_count=len(samples), dependency_power_samples=samples,
            invalid_sample_count=len(invalid), invalid_power_samples=invalid, power_sample_summary=summary)
        runner.power_sample_data = samples
    else:
        runner.measurements.extend(points)
    runner.variables[node["target"]] = values
    record["detail"] = f"收集 {len(values)} 个数值"
