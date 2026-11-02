"""专用仪器步骤定义；字段直接对应表单，不暴露驱动方法或参数映射。"""

# label, device, driver method, fields: key/label/kind/default/unit/driver argument scale
INSTRUMENT_STEPS = {
    "source_preset": ("初始化信号源", "signal_source", "preset", []),
    "source_cw": ("配置信号源连续波", "signal_source", "configure_cw", [
        ("frequency", "频率", "expression", "1400", "MHz", 1e6), ("power", "功率", "expression", "-40", "dBm", 1)]),
    "source_frequency": ("设置信号源频率", "signal_source", "set_frequency_hz", [("value", "频率", "expression", "1400", "MHz", 1e6)]),
    "source_power": ("设置信号源功率", "signal_source", "set_power_dbm", [("value", "功率", "expression", "-40", "dBm", 1)]),
    "source_output": ("信号源 RF 输出", "signal_source", "set_output", [("enabled", "输出", "bool", True, "", 1)]),
    "source_modulation": ("信号源调制输出", "signal_source", "set_modulation_output", [("enabled", "调制", "bool", False, "", 1)]),
    "source_multitone": ("配置信号源双音", "signal_source", "configure_multitone_arb", [
        ("frequency", "中心频率", "expression", "1400", "MHz", 1e6), ("power", "初始功率", "expression", "-40", "dBm", 1),
        ("spacing", "双音间隔", "expression", "1000000", "Hz", 1)]),
    "analyzer_preset": ("初始化频谱仪", "spectrum_analyzer", "preset", []),
    "analyzer_spectrum": ("切换到频谱模式", "spectrum_analyzer", "select_spectrum_analyzer", []),
    "analyzer_phase_noise": ("切换到相噪模式", "spectrum_analyzer", "select_phase_noise", []),
    "analyzer_log_plot": ("配置相噪 Log Plot", "spectrum_analyzer", "configure_phase_noise_log_plot", []),
    "analyzer_decades": ("相噪频偏表开关", "spectrum_analyzer", "set_phase_noise_decade_table", [("enabled", "频偏表", "bool", True, "", 1)]),
    "analyzer_averaging": ("相噪平均开关", "spectrum_analyzer", "set_phase_noise_averaging", [("enabled", "平均", "bool", False, "", 1)]),
    "analyzer_carrier": ("搜索相噪载波", "spectrum_analyzer", "search_phase_noise_carrier", []),
    "analyzer_marker_position": ("设置相噪频偏", "spectrum_analyzer", "position_phase_noise_marker", [("value", "频偏", "expression", "1000", "Hz", 1)]),
    "analyzer_marker_read": ("采集相噪", "spectrum_analyzer", "read_phase_noise_marker", []),
    "analyzer_frequency": ("设置频谱仪中心频率", "spectrum_analyzer", "set_center_frequency_hz", [("value", "中心频率", "expression", "29000", "MHz", 1e6)]),
    "analyzer_span": ("设置频谱仪频宽", "spectrum_analyzer", "set_span_hz", [("value", "频宽", "expression", "5", "MHz", 1e6)]),
    "analyzer_reference": ("设置频谱仪参考电平", "spectrum_analyzer", "set_reference_level_dbm", [("value", "参考电平", "expression", "20", "dBm", 1)]),
    "analyzer_scale": ("设置频谱仪电平 Scale", "spectrum_analyzer", "set_scale_db_per_division", [
        ("value", "纵轴每格电平（0.1～20）", "expression", "10", "dB/div", 1)]),
    "analyzer_offset": ("设置频谱仪幅度补偿", "spectrum_analyzer", "set_amplitude_offset_db", [("value", "幅度补偿", "expression", "analyzerOffset", "dB", 1)]),
    "analyzer_continuous": ("频谱仪连续扫描", "spectrum_analyzer", "set_continuous_sweep", [("enabled", "连续扫描", "bool", True, "", 1)]),
    "analyzer_rbw": ("设置频谱仪 RBW", "spectrum_analyzer", "set_resolution_bandwidth_hz", [
        ("value", "分辨率带宽", "expression", "1000", "Hz", 1), ("auto", "自动带宽", "bool", True, "", 1)]),
    "analyzer_vbw": ("设置频谱仪 VBW", "spectrum_analyzer", "set_video_bandwidth_hz", [
        ("value", "视频带宽", "expression", "1000", "Hz", 1), ("auto", "自动带宽", "bool", True, "", 1)]),
    "analyzer_marker_reset": ("恢复普通标记", "spectrum_analyzer", "reset_marker_mode", []),
    "analyzer_peak": ("采集频谱仪峰值", "spectrum_analyzer", "peak_marker", []),
    "analyzer_delta": ("采集 Delta 差值", "spectrum_analyzer", "delta_marker_at_offset", [("value", "频率偏移", "expression", "1000000", "Hz", 1)]),
}
READINGS = {"analyzer_peak", "analyzer_delta", "analyzer_marker_read"}
WAITING = {"source_preset", "analyzer_preset", "source_multitone", "analyzer_phase_noise", "analyzer_log_plot"}


def execute_instrument(runner, node, record):
    from autotesting.application.workflow_expressions import numeric
    from autotesting.domain.models import ConfigurationError
    label, device_id, method, fields = INSTRUMENT_STEPS[node["action"]]
    arguments = []
    for key, _label, kind, _default, _unit, scale in fields:
        value = node[key]
        value = runner.evaluate(node, key) if kind == "expression" or isinstance(value, str) else value
        if kind == "bool":
            if type(value) is not bool:
                raise ConfigurationError(f"{_label} 必须为开关值")
        else:
            value = numeric(value)
            if node["action"] == "analyzer_scale" and not 0.1 <= value <= 20:
                raise ConfigurationError("频谱仪电平 Scale 必须在 0.1～20 dB/div 之间")
            if key in {"frequency", "spacing"} or node["action"] in {
                "source_frequency", "analyzer_frequency", "analyzer_span", "analyzer_rbw", "analyzer_vbw", "analyzer_marker_position"}:
                if value <= 0:
                    raise ConfigurationError(f"{_label} 必须大于 0")
            value *= scale
        arguments.append(value)
    seconds = runner.number(node, "seconds") if node["action"] in WAITING else 0
    if seconds < 0:
        raise ConfigurationError("等待时间不能小于 0")
    if node["action"] == "analyzer_carrier":
        timeout = runner.number(node, "seconds")
        if timeout != 0 and not 0.001 <= timeout <= 3600:
            raise ConfigurationError("载波搜索超时必须在 0.001～3600 秒之间")
        # 兼容旧流程中 seconds=0（搜索与固定等待拆分）的动作。
        timeout = timeout or 18.0
        runner.check()
        timeout = min(timeout, runner.deadline - runner.now())
        if timeout < 0.001:
            from autotesting.application.rf_test_steps import TestExecutionError
            raise TestExecutionError("流程执行即将超时，无法等待载波搜索完成")
        started = runner.now()
        device = runner.context.require_spectrum_analyzer()
        runner.touched_instruments.add(device_id)
        device.search_phase_noise_carrier(timeout_seconds=timeout, check_cancelled=runner.check)
        runner.check()
        record["detail"] = f"载波搜索完成，耗时 {runner.now() - started:.3f} s（超时上限 {timeout:g} s）"
        return
    device = getattr(runner.context, "require_" + device_id)()
    runner.touched_instruments.add(device_id)
    if device_id == "signal_source":
        runner.source_enabled = True
    if node["action"] == "analyzer_peak":
        device.set_amplitude_offset_db(runner.context.analyzer_amplitude_offset_db)
    if node["action"] == "source_multitone":
        device.configure_cw(arguments[0],arguments[1])
        arguments=arguments[2:]
        arguments.append(2)
    if node["action"] in {"analyzer_rbw", "analyzer_vbw"}:
        result = getattr(device, method)(arguments[0], auto=True) if arguments[1] else getattr(device, method)(arguments[0])
    else:
        result = getattr(device, method)(*arguments)
    if node["action"] == "source_output":
        runner.source_enabled = arguments[0]
    if node["action"] in READINGS:
        if node["action"] == "analyzer_peak":
            runner.variables[node["frequency_target"]] = numeric(result.frequency_hz)
            result = result.amplitude_dbm
        runner.variables[node["target"]] = numeric(result)
        record["detail"] = f"{label}: {result}"
    else:
        record["detail"] = label
    if method == "preset":
        runner.initialization_changed = getattr(runner,"initialization_changed",False) or result is not False
    changed = runner.initialization_changed if method == "preset" else result is not False
    if seconds and changed:
        runner.context.sleep(min(seconds, max(0., runner.deadline - runner.now())))
        runner.check()
        if method == "preset": runner.initialization_changed=False
