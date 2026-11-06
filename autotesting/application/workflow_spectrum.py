"""频谱流程步骤的参数校验、采集和本机文件保存。"""

import csv
import re
from pathlib import Path
from uuid import uuid4

from autotesting.application.workflow_expressions import checked_value, numeric
from autotesting.application.rf_test_steps import TestExecutionError
from autotesting.application.workflow_text import filename_parts, render_filename_prefix
from autotesting.domain.models import ConfigurationError
from autotesting.runtime_paths import data_directory
from drivers.spectrum_analysis import find_trace_peaks, strongest_in_window, validate_trace


def spectrum_outputs(node):
    kind = node["action"]
    if kind in {"analyzer_near_peak", "analyzer_frequency_point"}:
        return {"target": "number", "frequency_target": "number"}
    if kind in {"analyzer_find_peaks", "analyzer_read_trace"}:
        return {"target": "list", "frequency_target": "list"}
    return {}


def validate_spectrum_values(kind, values):
    """对已知常量及执行时值使用相同约束；草稿中的动态值留到运行时检查。"""
    def bounded(key, low, high, integer=False):
        if key not in values:
            return
        value = numeric(values[key])
        if not low <= value <= high or integer and value != int(value):
            raise ConfigurationError(f"{key} 必须为{'整数，且在' if integer else ''} {low:g}～{high:g} 之间")

    if "trace" in values:
        bounded("trace", 1, 6, True)
    if kind == "analyzer_trace_copy":
        bounded("source_trace", 1, 6, True)
        bounded("destination_trace", 1, 6, True)
        if {"source_trace", "destination_trace"} <= values.keys() and values["source_trace"] == values["destination_trace"]:
            raise ConfigurationError("复制迹线的源和目标不能相同")
    if kind in {"analyzer_frequency_range", "analyzer_find_peaks"}:
        bounded("start", 0.00001, 50000)
        bounded("stop", 0.00001, 50000)
        if {"start", "stop"} <= values.keys() and values["start"] >= values["stop"]:
            raise ConfigurationError("起始频率必须小于终止频率")
    if kind == "analyzer_input":
        bounded("attenuation", 0, 70)
    if kind == "source_sweep":
        bounded("start", 0.25, 20000)
        bounded("stop", 0.25, 20000)
        if {"start", "stop"} <= values.keys() and values["start"] >= values["stop"]:
            raise ConfigurationError("信号源扫频起始频率必须小于终止频率")
        bounded("points", 2, 1601, True)
        bounded("power", -136, 30)
        bounded("dwell", 0.001, 60)
        if "dwell" in values and abs(values["dwell"] * 1000 - round(values["dwell"] * 1000)) > 1e-7:
            raise ConfigurationError("驻留时间必须按 0.001 秒步进设置")
    if kind == "analyzer_trace_mode":
        bounded("count", 1, 10000, True)
    if kind == "analyzer_sweep":
        bounded("points", 2, 20001, True)
        bounded("seconds", 0.000001, 6000)
    elif kind == "analyzer_screenshot":
        bounded("seconds", 0.001, 3600)
    elif "seconds" in values:
        bounded("seconds", 0, 3600)
    if kind == "analyzer_near_peak":
        bounded("frequency", 0.00001, 50000)
        bounded("width", 0.000001, 50000)
    if kind == "analyzer_frequency_point":
        bounded("marker", 1, 12, True)
        if values["mode"] == "fixed":
            bounded("frequency", 0.00001, 50000)
        elif values["mode"] == "offset":
            bounded("frequency", -50000, 50000)
    if kind == "analyzer_find_peaks":
        bounded("separation", 0, 50000)
        bounded("threshold", -300, 100)
        bounded("count", 1, 1000, True)
        if "exclude" in values:
            bands = values["exclude"]
            checked_value(bands)
            if not isinstance(bands, list) or len(bands) % 2:
                raise ConfigurationError("排除频段需要 [起点, 终点, …] 成对填写")
            if any(not 0 < low <= high <= 50000 for low, high in zip(bands[::2], bands[1::2])):
                raise ConfigurationError("排除频段起点必须为正、不大于终点，且不超过 50000 MHz")
    if "prefix" in values:
        filename_parts(values["prefix"])
    if "directory" in values and "\x00" in values["directory"]:
        raise ConfigurationError("保存目录包含无效字符")


def _artifact_path(runner, node, extension):
    directory = Path(node["directory"]).expanduser() if node["directory"].strip() else data_directory() / "captures"
    if not directory.is_absolute():
        directory = data_directory() / directory
    directory.mkdir(parents=True, exist_ok=True)
    item_id = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", runner.item.item_id)[:50]
    stamp = runner.variables["timestamp"]
    prefix = render_filename_prefix(node["prefix"], runner.variables, runner.workflow.get("inputs", []))
    return directory.resolve() / f"{prefix}_{item_id}_{stamp}_{uuid4().hex[:8]}.{extension}"


def _save_artifact(runner, node, extension, write):
    runner.check()
    path = _artifact_path(runner, node, extension)
    created = False
    try:
        options = {"encoding": "utf-8-sig", "newline": ""} if extension == "csv" else {}
        with path.open("x" if extension == "csv" else "xb", **options) as stream:
            created = True
            write(stream)
        runner.artifacts.append({"step": runner.current_path, "type": extension, "path": str(path)})
    except Exception:
        if created:
            path.unlink(missing_ok=True)
        raise
    return path


def execute_spectrum(runner, node, record):
    from autotesting.application.workflow_schema import ACTIONS, FREQUENCY_POINT_MODES, spectrum_field_active

    kind = node["action"]
    values = {field.key: runner.evaluate(node, field.key) if field.kind == "expression" else node.get(field.key, field.default)
              for field in ACTIONS[kind].fields if spectrum_field_active(kind, field.key, node.get("mode"))}
    validate_spectrum_values(kind, values)
    if "prefix" in values:
        render_filename_prefix(values["prefix"], runner.variables, runner.workflow.get("inputs", []))
    runner.check()
    if kind == "source_sweep":
        device = runner.context.require_signal_source()
        runner.touched_instruments.add("signal_source")
        runner.source_enabled = True
        device.configure_frequency_sweep(values["start"] * 1e6, values["stop"] * 1e6, values["power"],
            int(values["points"]), values["dwell"], spacing=values["spacing"],
            continuous=values["continuous"], start_immediately=values["start_immediately"])
        record["detail"] = f"信号源扫频 {values['start']:g}～{values['stop']:g} MHz，{int(values['points'])} 点"
        runner.check()
        return
    device = runner.context.require_spectrum_analyzer()
    runner.touched_instruments.add("spectrum_analyzer")
    if kind in {"analyzer_trace_display", "analyzer_trace_update"}:
        method = "set_trace_display" if kind == "analyzer_trace_display" else "set_trace_update"
        getattr(device, method)(int(values["trace"]), values["enabled"])
        operation = "显示" if kind == "analyzer_trace_display" else "更新"
        record["detail"] = f"Trace {int(values['trace'])} {operation}{'开启' if values['enabled'] else '关闭'}"
    elif kind == "analyzer_trace_restart":
        device.restart_trace(int(values["trace"]))
        record["detail"] = f"Trace {int(values['trace'])} 重新累积，保留显示和更新开关"
    elif kind == "analyzer_trace_copy":
        device.copy_trace(int(values["source_trace"]), int(values["destination_trace"]))
        record["detail"] = f"Trace {int(values['source_trace'])} → Trace {int(values['destination_trace'])}，目标显示且冻结"
    elif kind == "analyzer_frequency_range":
        device.set_frequency_range_hz(values["start"] * 1e6, values["stop"] * 1e6)
    elif kind == "analyzer_input":
        device.configure_input(values["attenuation"], auto=values["auto"], preamp=values["preamp"])
    elif kind == "analyzer_detector":
        device.set_detector(int(values["trace"]), values["detector"])
    elif kind == "analyzer_trace_mode":
        device.set_trace_mode(int(values["trace"]), values["mode"], int(values["count"]), clear=values["clear"])
    elif kind == "analyzer_sweep":
        device.configure_sweep(int(values["points"]), values["seconds"], auto=values["auto"])
    elif kind == "analyzer_screenshot":
        timeout = min(values["seconds"], runner.deadline - runner.now())
        runner.check()
        screenshot = device.screenshot(timeout_seconds=timeout, image_format=values["format"])
        path = _save_artifact(runner, node, screenshot.extension, lambda stream: stream.write(screenshot.data))
        record["detail"] = f"截图已保存到电脑: {path}"
    elif kind == "analyzer_frequency_point":
        mode = values["mode"]
        marker = int(values["marker"])
        base_hz = device.read_marker_frequency_hz(marker) if mode == "offset" else 0
        device.set_amplitude_offset_db(runner.context.analyzer_amplitude_offset_db)
        if mode == "maximum":
            point = device.peak_marker(marker)
        elif mode == "minimum":
            point = device.minimum_marker(marker)
        else:
            point = device.frequency_marker_at(base_hz + values["frequency"] * 1e6, marker)
        frequency, level = numeric(point.frequency_hz), numeric(point.amplitude_dbm)
        runner.variables.update({node["target"]: level, node["frequency_target"]: frequency})
        label = next(label for label, key in FREQUENCY_POINT_MODES if key == mode)
        record["detail"] = f"Marker {marker} {label}，{frequency:.12g} Hz，{level:g} dBm"
        if mode == "offset":
            record["detail"] += f"（基准 {base_hz:.12g} Hz，偏移 {values['frequency']:+g} MHz）"
    else:
        # 连续扫描 + 可取消的刷新等待，不触发单次扫描或清除最大保持结果。
        if kind != "analyzer_read_trace":
            device.set_continuous_sweep(True)
            device.set_amplitude_offset_db(runner.context.analyzer_amplitude_offset_db)
        remaining_wait = values["seconds"]
        while remaining_wait > 0:
            runner.check()
            remaining_time = runner.deadline - runner.now()
            if remaining_time <= 0:
                raise TestExecutionError("流程执行超时：等待曲线刷新")
            duration = min(remaining_wait, 0.05, remaining_time)
            runner.context.sleep(duration)
            remaining_wait -= duration
        runner.check()
        trace = validate_trace(device.read_spectrum_trace(int(values["trace"])))
        runner.check()
        if kind == "analyzer_near_peak":
            peak = strongest_in_window(trace, values["frequency"] * 1e6, values["width"] * 1e6)
            runner.variables[node["target"]] = numeric(peak.amplitude_dbm)
            runner.variables[node["frequency_target"]] = numeric(peak.frequency_hz)
            record["detail"] = f"峰值 {peak.frequency_hz / 1e6:g} MHz: {peak.amplitude_dbm:g} dBm"
        elif kind == "analyzer_find_peaks":
            peaks = find_trace_peaks(trace, values["start"] * 1e6, values["stop"] * 1e6,
                [value * 1e6 for value in values["exclude"]], values["threshold"],
                values["separation"] * 1e6, values["count"])
            runner.variables[node["target"]] = checked_value([peak.amplitude_dbm for peak in peaks])
            runner.variables[node["frequency_target"]] = checked_value([peak.frequency_hz for peak in peaks])
            record["detail"] = f"找到 {len(peaks)} 个峰值（电平从高到低；频率单位 Hz，电平单位 dBm）"
        elif kind == "analyzer_read_trace":
            runner.variables[node["target"]] = checked_value(list(trace.amplitudes_dbm))
            runner.variables[node["frequency_target"]] = checked_value(list(trace.frequencies_hz))
            runner.spectrum_traces.append({"step": runner.current_path, "trace": int(values["trace"]),
                "label": node.get("title") or runner.item.name, "frequencies_hz": list(trace.frequencies_hz),
                "amplitudes_dbm": list(trace.amplitudes_dbm)})
            record["detail"] = f"读取 {len(trace.frequencies_hz)} 个频谱点，频率 Hz，电平 dBm"
            if values["save_csv"]:
                def write_csv(stream):
                    writer = csv.writer(stream)
                    writer.writerow(("频率(Hz)", "电平(dBm)"))
                    writer.writerows(zip(trace.frequencies_hz, trace.amplitudes_dbm))
                path = _save_artifact(runner, node, "csv", write_csv)
                record["detail"] += f"；曲线已保存到电脑: {path}"
    runner.check()
