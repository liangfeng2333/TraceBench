"""按会话跟踪已成功应用的仪器配置；计算步骤不会使状态失效。"""

from threading import RLock

from autotesting.application.instrument_test_session import InstrumentTestSession
from drivers.scpi_instrument import PhaseNoiseDataNotReady, SpectrumMarkerDataNotReady


class InstrumentStateManager:
    def __init__(self, provider, wait=None):
        self.provider = provider
        self.wait = wait
        self._proxies = {}
        self.events = []
        self.touched = set()
        self._force_pending = False
        self._forced_this_item = set()
        self._lock = RLock()
        self.test_session = InstrumentTestSession()

    def begin_test_session(self):
        self.test_session.begin()

    def finish_test_session(self):
        try:
            return self.test_session.finish()
        finally:
            self.invalidate(reason="测试结束，已归还面板操作")

    def begin_item(self, policy="auto"):
        self.events = []
        self.touched = set()
        self._force_pending = policy == "always"
        self._forced_this_item = set()

    def invalidate(self, instrument_ids=None, reason="状态不确定"):
        with self._lock:
            for key in (list(self._proxies) if instrument_ids is None else instrument_ids):
                if key in self._proxies:
                    self._proxies[key].invalidate(reason)

    def _get(self, key):
        with self._lock:
            self.touched.add(key)
            try:
                raw = getattr(self.provider, key)()
            except Exception:
                self.invalidate([key], "连接不可用")
                raise
            previous = self._proxies.get(key)
            if previous is None or previous.raw is not raw:
                previous = _TrackedInstrument(self, key, raw)
                self._proxies[key] = previous
            if self._force_pending and key not in self._forced_this_item:
                previous.invalidate("强制初始化")
                self._forced_this_item.add(key)
            self.test_session.prepare(key, raw)
            return previous

    def signal_source(self):
        return self._get("signal_source")

    def spectrum_analyzer(self):
        return self._get("spectrum_analyzer")

    def power_supply(self):
        return self._get("power_supply")


class _TrackedInstrument:
    # 只缓存明确为幂等配置的操作。采集、触发和查询始终实际执行。
    SETTERS = {"set_frequency_hz", "set_power_dbm", "set_output", "set_modulation_output",
               "set_center_frequency_hz", "set_span_hz", "set_reference_level_dbm", "set_scale_db_per_division",
               "set_amplitude_offset_db", "set_resolution_bandwidth_hz", "set_video_bandwidth_hz",
               "set_continuous_sweep", "set_phase_noise_decade_table", "set_phase_noise_averaging",
               "set_voltage"}
    TRACE_OPERATIONS = {"set_trace_display", "set_trace_update", "restart_trace", "copy_trace"}

    def __init__(self, manager, key, raw):
        self.manager, self.key, self.raw = manager, key, raw
        self._lock = RLock()
        self.cache = {}
        self.ready = key == "power_supply"
        self.reason = "首次使用或重新连接"

    def invalidate(self, reason):
        with self._lock:
            self.cache.clear()
            self.ready = self.key == "power_supply"
            self.reason = reason
            invalidate_axes = getattr(self.raw, "invalidate_trace_axes", None)
            if self.key == "spectrum_analyzer" and callable(invalidate_axes):
                invalidate_axes()

    def _event(self, operation, reused=False):
        self.manager.events.append({"instrument": self.key, "operation": operation,
                                    "reused": reused, "reason": self.reason})

    def preset(self):
        with self._lock:
            if self.ready:
                self._event("preset", True)
                return False
            try:
                if getattr(type(self.raw), "preset_for_test", None) is None:
                    self.raw.preset()
                else:
                    self.raw.preset_for_test()
                self.manager.test_session.suspend(self.raw)
            except Exception:
                self.invalidate("复位失败")
                raise
            self.cache.clear()
            self.ready = True
            self._event("preset")
            self.reason = "已知配置"
            return True

    def _initialize(self):
        if not self.ready:
            if self.preset() and self.manager.wait is not None:
                self.manager.wait(.8)

    def __getattr__(self, name):
        member = getattr(self.raw, name)
        if not callable(member):
            return member

        def invoke(*args, **kwargs):
            with self._lock:
                try:
                    if name == "set_power_mode":
                        try:
                            return member(*args, **kwargs)
                        finally:
                            self.invalidate("电源模式配置")
                    if name in {"calibrate_noise_figure", "load_noise_figure_state", "measure_noise_figure",
                                "verify_noise_figure_calibrations", "prepare_uncalibrated_noise_figure"}:
                        # NF 校准和噪声源数据由仪器的 NF 应用持有，避免自动预置。
                        try:
                            return member(*args, **kwargs)
                        finally:
                            self.invalidate("噪声系数模式操作")
                    if name in {"write", "query", "read"}:
                        # 原始指令可能改变模式或测量状态；指令序列执行期间不插入复位。
                        self.invalidate("原始 SCPI 指令")
                        result = member(*args, **kwargs)
                        if name == "write" and args:
                            command = str(args[0]).strip().upper().lstrip(":")
                            if "?" not in command and command.startswith(("*RST", "SYST:PRES", "SYSTEM:PRESET", "INST:SEL", "INSTRUMENT:SELECT")):
                                self.manager.test_session.suspend(self.raw)
                        return result
                    closing_output = name in {"set_output", "set_modulation_output"} and args and args[-1] is False
                    if name in self.TRACE_OPERATIONS | {"read_spectrum_trace"} and self.reason != "强制初始化":
                        # 用户明确操作当前迹线时继承仪器现状，避免首次访问预置掉参考线。
                        self.ready = True
                    if name == "read_marker_frequency_hz":
                        # 偏移以现场 Marker 为准，预置会清除基准。
                        self.ready = True
                    # 截图必须保留仪器当前画面，不能为了首次访问先执行预置。
                    if not closing_output and name != "screenshot":
                        self._initialize()
                    channel = args[0] if self.key == "power_supply" and name in self.SETTERS else None
                    cache_key = (name, channel)
                    signature = (args, tuple(sorted(kwargs.items())))
                    if name in self.TRACE_OPERATIONS:
                        # 清除、复制每次都执行；复制和迹线类型命令会联动更新/显示状态。
                        result = member(*args, **kwargs)
                        self._event(name)
                        return result
                    if name in self.SETTERS:
                        if self.cache.get(cache_key) == signature:
                            self._event(name, True)
                            return False
                        result = member(*args, **kwargs)
                        self.cache[cache_key] = signature
                        self._event(name)
                        return result
                    if name in {"select_spectrum_analyzer", "select_phase_noise"}:
                        if self.cache.get("mode") == name:
                            self._event(name, True)
                            return False
                        member(*args, **kwargs)
                        self.manager.test_session.suspend(self.raw)
                        self.cache.clear()
                        self.cache["mode"] = name
                        self._event(name)
                        return True
                    if name == "configure_cw":
                        frequency, power = args
                        if ("set_frequency_hz", None) in self.cache and ("set_power_dbm", None) in self.cache:
                            self.set_output(False)
                            frequency_changed = self.set_frequency_hz(frequency) is not False
                            power_changed = self.set_power_dbm(power) is not False
                            return frequency_changed or power_changed
                        result = member(*args, **kwargs)
                        for setter, value in (("set_frequency_hz", frequency), ("set_power_dbm", power), ("set_output", False)):
                            self.cache[(setter, None)] = ((value,), ())
                        return result
                    if name == "configure_frequency_sweep":
                        # 扫频改变频率模式和功率，后续定频步骤不能复用扫频前的缓存。
                        self.cache.clear()
                        result = member(*args, **kwargs)
                        self._event(name)
                        return result
                    if name in {"set_frequency_range_hz", "configure_input", "set_detector", "set_trace_mode", "configure_sweep"}:
                        # 新的组合配置会影响中心频率、频宽、RBW 等自动耦合参数。
                        self.cache.clear()
                        result = member(*args, **kwargs)
                        self._event(name)
                        return result
                    if name == "configure_multitone_arb":
                        if self.cache.get(name) == signature:
                            changed = self.set_modulation_output(True)
                            return changed is not False
                        member(*args, **kwargs)
                        self.cache[name] = signature
                        self.cache[("set_modulation_output", None)] = ((True,), ())
                        return True
                    if name == "configure_phase_noise_log_plot":
                        if self.cache.get(name) == signature:
                            return False
                        member(*args, **kwargs)
                        mode = self.cache.get("mode")
                        self.cache.clear()
                        self.cache.update({"mode": mode, name: signature})
                        return True
                    if name in {"peak_marker", "minimum_marker"}:
                        marker = args[0] if args else kwargs.get("marker", 1)
                        if self.cache.get(("marker", marker)) != "normal":
                            self.raw.reset_marker_mode(marker)
                            self.cache[("marker", marker)] = "normal"
                    result = member(*args, **kwargs)
                    if name == "reset":
                        self.invalidate("仪器复位")
                        self.manager.test_session.suspend(self.raw)
                    if name in {"delta_marker_at_offset", "noise_marker_at", "reset_marker_mode", "frequency_marker_at"}:
                        marker = kwargs.get("marker", args[1] if len(args) > 1 else args[0] if name == "reset_marker_mode" and args else 1)
                        self.cache[("marker", marker)] = "normal" if name in {"reset_marker_mode", "frequency_marker_at"} else name
                    if name == "single_sweep":
                        self.cache.pop(("set_continuous_sweep", None), None)
                    return result
                except (PhaseNoiseDataNotReady, SpectrumMarkerDataNotReady):
                    # 读数未就绪不代表配置丢失；保留模式和标记，供流程重读。
                    raise
                except Exception:
                    self.invalidate("仪器操作失败")
                    raise
        return invoke
