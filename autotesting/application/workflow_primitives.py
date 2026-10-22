"""可编排的仪器原子操作、测量记录和依赖数据读取。"""

from dataclasses import replace
from string import Formatter

from autotesting.application.rf_test_steps import (
    StepParameters, TestExecutionError, _numeric_bounds,
    _limit_mode, _passes_bounds, _expected_bounds, numeric_result,
    power_channels, power_sample_issue,
)
from autotesting.application.workflow_modules import resolve_parameters
from autotesting.domain.models import ConfigurationError, TestItem
from autotesting.domain.test_results import MeasurementPoint, TestStatus


# 仅开放明确的驱动方法；参数名及类型用于编辑器预检和运行时复核。
OPERATIONS = {
    "source_preset": ("信号源初始化", "signal_source", "preset", {}),
    "analyzer_preset": ("频谱仪初始化", "spectrum_analyzer", "preset", {}),
    "source_cw": ("配置连续波", "signal_source", "configure_cw", {"frequency_hz": "number", "power_dbm": "number"}),
    "source_frequency": ("设置输入频率", "signal_source", "set_frequency_hz", {"frequency_hz": "number"}),
    "source_power": ("设置输入功率", "signal_source", "set_power_dbm", {"power_dbm": "number"}),
    "source_output": ("设置 RF 输出", "signal_source", "set_output", {"enabled": "boolean"}),
    "source_modulation": ("设置调制输出", "signal_source", "set_modulation_output", {"enabled": "boolean"}),
    "source_multitone": ("配置多音 ARB", "signal_source", "configure_multitone_arb", {"spacing_hz": "number", "tone_count": "number"}),
    "analyzer_spectrum": ("切换频谱模式", "spectrum_analyzer", "select_spectrum_analyzer", {}),
    "analyzer_phase_noise": ("切换相噪模式", "spectrum_analyzer", "select_phase_noise", {}),
    "analyzer_log_plot": ("配置 Log Plot", "spectrum_analyzer", "configure_phase_noise_log_plot", {}),
    "analyzer_decades": ("设置频偏表", "spectrum_analyzer", "set_phase_noise_decade_table", {"enabled": "boolean"}),
    "analyzer_averaging": ("设置相噪平均", "spectrum_analyzer", "set_phase_noise_averaging", {"enabled": "boolean"}),
    "analyzer_carrier": ("搜索载波", "spectrum_analyzer", "search_phase_noise_carrier", {}),
    "analyzer_marker_position": ("定位相噪标记", "spectrum_analyzer", "position_phase_noise_marker", {"offset_hz": "number"}),
    "analyzer_marker_read": ("读取相噪标记", "spectrum_analyzer", "read_phase_noise_marker", {}),
    "analyzer_frequency": ("设置中心频率", "spectrum_analyzer", "set_center_frequency_hz", {"frequency_hz": "number"}),
    "analyzer_span": ("设置频宽", "spectrum_analyzer", "set_span_hz", {"span_hz": "number"}),
    "analyzer_reference": ("设置参考电平", "spectrum_analyzer", "set_reference_level_dbm", {"reference_level_dbm": "number"}),
    "analyzer_offset": ("设置幅度补偿", "spectrum_analyzer", "set_amplitude_offset_db", {"offset_db": "number"}),
    "analyzer_continuous": ("设置连续扫描", "spectrum_analyzer", "set_continuous_sweep", {"enabled": "boolean"}),
    "analyzer_rbw": ("设置 RBW", "spectrum_analyzer", "set_resolution_bandwidth_hz", {"bandwidth_hz": "number", "auto": "boolean"}),
    "analyzer_vbw": ("设置 VBW", "spectrum_analyzer", "set_video_bandwidth_hz", {"bandwidth_hz": "number", "auto": "boolean"}),
    "analyzer_marker_reset": ("恢复普通标记", "spectrum_analyzer", "reset_marker_mode", {}),
    "analyzer_peak": ("读取峰值标记", "spectrum_analyzer", "peak_marker", {}),
    "analyzer_delta": ("读取 Delta 标记", "spectrum_analyzer", "delta_marker_at_offset", {"offset_hz": "number"}),
}


def bounds(parameters, index=-1):
    """通用标量或逐点门限，空配置表示仅记录。"""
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


def instrument_call(runner, node, record):
    _, instrument, method, fields = OPERATIONS[node["operation"]]
    arguments = resolve_parameters(node["parameters"], runner.variables)
    if set(arguments) != set(fields):
        raise ConfigurationError(f"仪器操作 {node['operation']} 参数必须为 {', '.join(fields)}")
    for key, kind in fields.items():
        value = arguments[key]
        if (kind == "boolean" and type(value) is not bool or
                kind == "number" and type(value) not in (int, float)):
            raise ConfigurationError(f"仪器参数 {key} 类型不正确")
        if key in {"frequency_hz", "span_hz", "bandwidth_hz", "spacing_hz", "tone_count"} and value <= 0:
            raise ConfigurationError(f"仪器参数 {key} 必须大于 0")
        if key == "tone_count" and value != int(value):
            raise ConfigurationError("音调数量必须是正整数")
    device = getattr(runner.context, "require_" + instrument)()
    runner.touched_instruments.add(instrument)
    if instrument == "signal_source":
        runner.source_enabled = True  # 配置失败或输出指令报错也需要执行 RF 清理。
    if method in {"set_resolution_bandwidth_hz", "set_video_bandwidth_hz"}:
        result = getattr(device, method)(arguments["bandwidth_hz"], auto=True) if arguments["auto"] else getattr(device, method)(arguments["bandwidth_hz"])
    else:
        result = getattr(device, method)(*(arguments[key] for key in fields))
    if method == "set_output" and instrument == "signal_source":
        runner.source_enabled = arguments["enabled"]
    if method == "peak_marker":
        runner.variables[node["frequency_target"]] = result.frequency_hz
        value = result.amplitude_dbm
    elif method in {"read_phase_noise_marker", "delta_marker_at_offset"}:
        value = result
    else:
        value = int(result is not False)
    runner.variables[node["target"]] = value
    record["detail"] = f"{node['operation']}: {value}"


def primitive_action(runner, node, record):
    kind = node["action"]
    if kind == "instrument_call":
        instrument_call(runner, node, record)
    elif kind == "read_parameter":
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
    elif kind == "channel_samples":
        channel = runner.number(node, "channel")
        if channel != int(channel) or channel not in (1, 2, 3):
            raise ConfigurationError("电源通道必须为 1～3")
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
        passed = _passes_bounds(value, lower, upper, mode) if node["judge"] else None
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
        if node["judgment"] == "all":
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
    values, points, samples, dependencies = [], [], [], []
    channels = power_channels(TestItem("channels", parameters)) if node["kind"] == "power" else []
    for reference in parameters["CalcItem"]:
        runner.check()
        result = replace(runner.context, results_by_id={**runner.context.results_by_id, **runner.module_results}).find_result(reference)
        if node["kind"] == "power":
            if result.item_id in dependencies:
                continue
            issue = power_sample_issue(result, channels)
            if issue:
                raise TestExecutionError(f"依赖项 {reference}: {issue}")
            dependencies.append(result.item_id)
            samples.extend({"item_id": result.item_id, "elapsed_seconds": sample["elapsed_seconds"],
                "channels": {str(ch): sample["channels"][str(ch)] for ch in channels}}
                for sample in result.metadata["power_samples"])
        else:
            if result.status is TestStatus.ERROR or result.value is None:
                raise TestExecutionError(f"依赖项 {reference} 没有可用于计算的数值")
            selected = [point for point in result.measurements if not node["unit"] or point.unit == node["unit"]]
            if not selected:
                selected = [MeasurementPoint(result.name, result.value, result.unit or node["unit"])]
            points.extend(selected)
            values.extend(point.value for point in selected)
    if channels:
        values = [sum(sample["channels"].values()) for sample in samples]
        runner.collected_metadata.update(channels=channels, dependencies=dependencies,
            sample_count=len(samples), dependency_power_samples=samples)
        runner.power_sample_data = samples
    else:
        runner.measurements.extend(points)
    runner.variables[node["target"]] = values
    record["detail"] = f"收集 {len(values)} 个数值"
