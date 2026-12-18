"""Agilent/Keysight N9020A MXA 信号分析仪驱动。"""

import math
import re
import time
from typing import Callable, List, Optional

from drivers.instrument_profiles import spectrum_family
from drivers.keysight_noise_figure import KeysightNoiseFigure
from drivers.pyvisa_connector import VisaResource
from drivers.spectrum_analysis import SpectrumAnalysisMixin, integer_parameter
from drivers.scpi_instrument import (
    InstrumentDriverError,
    InstrumentIdentity,
    PhaseNoiseDataNotReady,
    ScpiInstrument,
    ScpiOperationStatusError,
    SpectrumMarker,
    format_number,
    require_range,
)


_MISSING_CARRIER = 1 << 4
_CARRIER_INPUT_HINT = "请检查待测件供电、信号源 RF 输出及频谱仪 RF 输入"
_CARRIER_RETRY_DELAY = 1.0


class KeysightN9020A(KeysightNoiseFigure, SpectrumAnalysisMixin, ScpiInstrument):
    MODEL = "N9020A"

    def __init__(
        self,
        resource: VisaResource,
        identity: Optional[InstrumentIdentity] = None,
    ) -> None:
        super().__init__(resource, identity)
        self._trace_axes_cache = {}

    def select_spectrum_analyzer(self) -> None:
        self.write("INST:SEL SA")

    def get_auto_calibration_mode(self) -> Optional[str]:
        if self._identity is not None and spectrum_family(self._identity) is None:
            return None
        value = self.query("CAL:AUTO?").strip().upper()
        value = {"0": "OFF", "1": "ON"}.get(value, value)
        if not re.fullmatch(r"[A-Z][A-Z0-9_]*", value):
            raise InstrumentDriverError(f"无法读取 {self.MODEL} 自动校准模式: {value!r}")
        return value

    def set_auto_calibration_mode(self, mode: str) -> None:
        value = str(mode).strip().upper()
        if not re.fullmatch(r"[A-Z][A-Z0-9_]*", value):
            raise InstrumentDriverError(f"无效的自动校准模式: {mode!r}")
        self.write(f"CAL:AUTO {value}")

    def select_phase_noise(self) -> None:
        """切换到 N9068A/PNOISE 相位噪声应用。"""
        self.invalidate_trace_axes()
        self.write("INST:SEL PNOISE")

    def preset(self) -> None:
        self.invalidate_trace_axes()
        self.write("SYST:PRES")
        self._noise_figure_calibrated = False

    def configure_phase_noise_log_plot(self) -> None:
        self.write("CONF:LPL")

    def set_phase_noise_carrier_frequency_hz(self, frequency_hz: float) -> None:
        frequency = require_range("N9020A 载波频率(Hz)", frequency_hz, 10, 50e9)
        self.write(f"SENS:FREQ:CARR {format_number(frequency)} HZ")

    def set_phase_noise_decade_table(self, enabled: bool) -> None:
        self.write(f"CALC:LPLOT:DECADE:TABLE {'ON' if enabled else 'OFF'}")

    def set_phase_noise_averaging(self, enabled: bool) -> None:
        self.write(f"SENS:LPLOT:AVER {'ON' if enabled else 'OFF'}")

    def search_phase_noise_carrier(
        self, timeout_seconds: float = 18.0, *,
        check_cancelled: Optional[Callable[[], None]] = None,
    ) -> None:
        """搜索载波，轮询 OPC 完成事件；超时或状态异常时停止流程。"""
        with self._io_lock:
            # 已识别的 X 系列支持该事件寄存器；不向未知兼容机型发送额外命令。
            check_signal = self._identity is not None and spectrum_family(self._identity) == "x_series"
            model = self._identity.model if self._identity is not None else self.MODEL
            label = f"{model} 载波搜索"
            if model.upper() == "N9020B" and check_signal:
                self._search_n9020b_phase_noise_carrier(label, timeout_seconds, check_cancelled)
                return
            if check_signal:
                require_range("载波搜索超时(s)", timeout_seconds, 0.001, 3600.0)
                if check_cancelled is not None:
                    check_cancelled()
                self._phase_noise_signal_status("EVEN")  # 读后清零，只检查本次搜索产生的事件。
            self._wait_for_scpi_operation("FREQ:CARR:SEAR", label, timeout_seconds, check_cancelled)
            if check_signal and self._phase_noise_signal_status("EVEN") & _MISSING_CARRIER:
                raise InstrumentDriverError(f"相噪载波缺失或不正确，{_CARRIER_INPUT_HINT}")
            if self._identity is not None and self._identity.model.upper() == "N9010A":
                carrier = self.query_float("SENS:FREQ:CARR?")
                # EXA 实测无 RF 时可能回落到 10 MHz，且不再报告新的载波缺失事件。
                if math.isclose(carrier, 10e6, rel_tol=0, abs_tol=1):
                    raise InstrumentDriverError(
                        "N9010A 自动搜索落在 10 MHz，无法确认相噪载波；请检查待测件输出和 RF 接线"
                    )

    def _search_n9020b_phase_noise_carrier(self, label, timeout_seconds, check_cancelled) -> None:
        timeout = require_range("载波搜索超时(s)", timeout_seconds, 0.001, 3600.0)
        deadline = time.monotonic() + timeout
        previous_timeout = self._resource.timeout

        def remaining() -> float:
            if check_cancelled is not None:
                check_cancelled()
            seconds = deadline - time.monotonic()
            if seconds < 0.001:
                raise InstrumentDriverError(f"{label}超时（{timeout:g} s），未收到仪器完成确认")
            self._resource.timeout = math.floor(seconds * 1000)
            return seconds

        def signal_status(register: str) -> int:
            remaining()
            return self._phase_noise_signal_status(register)

        try:
            for attempt in range(2):
                signal_status("EVEN")
                error = None
                try:
                    self._wait_for_scpi_operation(
                        "FREQ:CARR:SEAR", label, remaining(), check_cancelled, read_system_error=True,
                    )
                except ScpiOperationStatusError as exc:
                    if exc.status != 9:
                        raise
                    error = exc
                    missing = False
                    if exc.system_error_code in {"0", "211"}:
                        try:
                            missing = (signal_status("EVEN") & _MISSING_CARRIER
                                       or signal_status("COND") & _MISSING_CARRIER)
                        except InstrumentDriverError:
                            # 未确认载波缺失时保留原始仪器错误。
                            pass
                    if not missing:
                        raise InstrumentDriverError(f"{error}，{_CARRIER_INPUT_HINT}") from error
                else:
                    # 重搜后载波缺失状态可能持续置位，没有产生新的事件。
                    if not (signal_status("EVEN") & _MISSING_CARRIER
                            or attempt and signal_status("COND") & _MISSING_CARRIER):
                        return

                # 载波刚恢复时给待测件时间稳定，最多重搜一次。
                retry_at = time.monotonic() + _CARRIER_RETRY_DELAY
                if attempt or retry_at + 0.001 >= deadline:
                    detail = f"{error}，" if error is not None else ""
                    raise InstrumentDriverError(f"{detail}相噪载波缺失或不正确，{_CARRIER_INPUT_HINT}") from error
                while (delay := retry_at - time.monotonic()) > 0:
                    if check_cancelled is not None:
                        check_cancelled()
                    time.sleep(min(0.05, delay))
        finally:
            self._resource.timeout = previous_timeout

    def _phase_noise_signal_status(self, register: str) -> int:
        response = self.query(f"STAT:QUES:INT:SIGN:{register}?")
        try:
            return int(response)
        except ValueError as exc:
            raise InstrumentDriverError(f"相噪载波状态响应异常: {response!r}") from exc

    def phase_noise_marker_at(self, offset_hz: float, marker: int = 1) -> float:
        """读取 Log Plot 指定频偏处的相噪值，单位为 dBc/Hz。"""
        self.position_phase_noise_marker(offset_hz, marker)
        return self.read_phase_noise_marker(marker)

    def position_phase_noise_marker(self, offset_hz: float, marker: int = 1) -> None:
        """把 Log Plot Marker 移到指定频偏，不立即查询。"""
        marker_number = self._validate_marker(marker)
        offset = require_range("N9020A 相噪 Marker 偏移(Hz)", offset_hz, 1.0, 1_000_000_000.0)
        with self._io_lock:
            self.write(f"CALC:LPL:MARK{marker_number}:MODE POSITION")
            self.write(f"CALC:LPL:MARK{marker_number}:X {format_number(offset)} HZ")

    def read_phase_noise_marker(self, marker: int = 1) -> float:
        marker_number = self._validate_marker(marker)
        command = f"CALC:LPL:MARK{marker_number}:Y?"
        value = self.query_float(command)
        if value in {9.91e37, -1.797693135e308}:
            raise PhaseNoiseDataNotReady(f"{self.MODEL} 相噪数据未就绪 [{command}]: {value:g}")
        if not math.isfinite(value) or abs(value) > 1e15:
            raise InstrumentDriverError(f"{self.MODEL} 相噪读数无效 [{command}]: {value:g}")
        return value

    def set_center_frequency_hz(self, frequency_hz: float) -> None:
        frequency = require_range("N9020A 中心频率(Hz)", frequency_hz, 10.0, 50000000000.0)
        self.write(f"SENS:FREQ:CENT {format_number(frequency)} HZ")

    def get_center_frequency_hz(self) -> float:
        return self.query_float("SENS:FREQ:CENT?")

    def set_span_hz(self, span_hz: float) -> None:
        span = require_range("N9020A Span(Hz)", span_hz, 0.0, 50000000000.0)
        self.write(f"SENS:FREQ:SPAN {format_number(span)} HZ")

    def get_span_hz(self) -> float:
        return self.query_float("SENS:FREQ:SPAN?")

    def set_reference_level_dbm(self, reference_level_dbm: float) -> None:
        level = require_range("N9020A 参考电平(dBm)", reference_level_dbm, -170.0, 50.0)
        self.write(f"DISP:WIND:TRAC:Y:RLEV {format_number(level)} DBM")

    def get_reference_level_dbm(self) -> float:
        return self.query_float("DISP:WIND:TRAC:Y:RLEV?")

    def set_scale_db_per_division(self, db_per_division: float) -> None:
        """设置对数纵轴刻度，保留当前参考电平。"""
        scale = require_range("N9020A 电平 Scale(dB/div)", db_per_division, 0.1, 20.0)
        with self._io_lock:
            self.write("DISP:WIND:TRAC:Y:SPAC LOG")
            self.write(f"DISP:WIND:TRAC:Y:PDIV {format_number(scale)} DB")

    def set_amplitude_offset_db(self, offset_db: float) -> None:
        """设置参考电平偏置，使显示值和 Marker 值包含外部衰减补偿。"""
        offset = require_range("N9020A 衰减补偿(dB)", offset_db, -200.0, 200.0)
        self.write(f"DISP:WIND:TRAC:Y:RLEV:OFFS {format_number(offset)} DB")

    def get_amplitude_offset_db(self) -> float:
        return self.query_float("DISP:WIND:TRAC:Y:RLEV:OFFS?")

    def set_resolution_bandwidth_hz(self, bandwidth_hz: float, auto: bool = False) -> None:
        if auto:
            self.write("SENS:BAND:RES:AUTO ON")
            return
        bandwidth = require_range("N9020A RBW(Hz)", bandwidth_hz, 1.0, 8000000.0)
        self.write("SENS:BAND:RES:AUTO OFF")
        self.write(f"SENS:BAND:RES {format_number(bandwidth)} HZ")

    def set_video_bandwidth_hz(self, bandwidth_hz: float, auto: bool = False) -> None:
        if auto:
            self.write("SENS:BAND:VID:AUTO ON")
            return
        bandwidth = require_range("N9020A VBW(Hz)", bandwidth_hz, 1.0, 50000000.0)
        self.write("SENS:BAND:VID:AUTO OFF")
        self.write(f"SENS:BAND:VID {format_number(bandwidth)} HZ")

    def set_continuous_sweep(self, enabled: bool) -> None:
        self.write(f"INIT:CONT {'ON' if enabled else 'OFF'}")

    def single_sweep(self) -> None:
        """执行一次扫频并等待仪器完成。"""
        with self._io_lock:
            self.set_continuous_sweep(False)
            response = self.query("INIT:IMM;*OPC?")
            if response not in {"1", "+1"}:
                raise InstrumentDriverError(f"N9020A 单次扫频未完成: {response}")

    def peak_marker(self, marker: int = 1) -> SpectrumMarker:
        return self._search_marker(marker, "MAX")

    def minimum_marker(self, marker: int = 1) -> SpectrumMarker:
        return self._search_marker(marker, "MIN")

    def _search_marker(self, marker: int, search: str) -> SpectrumMarker:
        marker_number = self._validate_marker(marker)
        with self._io_lock:
            self.write(f"CALC:MARK{marker_number}:STAT ON")
            self.write(f"CALC:MARK{marker_number}:{search}")
            return self._read_marker(marker_number)

    def _read_marker(self, marker: int) -> SpectrumMarker:
        return self._query_spectrum_marker(f"CALC:MARK{marker}")

    def read_marker_frequency_hz(self, marker: int = 1) -> float:
        """读取现有标记的绝对频率。Delta 模式的 X 值需要加上参考标记的频率。"""
        marker_number = self._validate_marker(marker)
        visited = set()
        frequency = 0.0
        with self._io_lock:
            while marker_number not in visited:
                visited.add(marker_number)
                prefix = f"CALC:MARK{marker_number}"
                mode = self.query(f"{prefix}:MODE?").upper()
                if not mode.startswith(("POS", "FIX", "DELT")):
                    raise InstrumentDriverError(f"Marker {marker_number} 没有可用的频率，请先设置标记（模式 {mode}）")
                frequency += self.query_float(f"{prefix}:X?")
                if not mode.startswith("DELT"):
                    return require_range("当前 Marker 绝对频率(Hz)", frequency, 10, 50e9)
                marker_number = integer_parameter("参考 Marker 编号", self.query_float(f"{prefix}:REF?"), 1, 12)
        raise InstrumentDriverError("Delta Marker 的参考标记形成循环，无法确定绝对频率")

    def frequency_marker_at(self, frequency_hz: float, marker: int = 1) -> SpectrumMarker:
        """将标记移到扫描范围内的绝对频率，并读回实际频率和电平。"""
        marker_number = self._validate_marker(marker)
        frequency = require_range("Marker 目标频率(Hz)", frequency_hz, 10, 50e9)
        with self._io_lock:
            start = self.query_float("SENS:FREQ:STAR?")
            stop = self.query_float("SENS:FREQ:STOP?")
            if not start < stop or not start <= frequency <= stop:
                raise InstrumentDriverError(f"目标频率 {frequency:g} Hz 须位于当前非零扫描范围 {start:g}～{stop:g} Hz 内")
            self.reset_marker_mode(marker_number)
            self.write(f"CALC:MARK{marker_number}:MODE POS")
            self.write(f"CALC:MARK{marker_number}:X {format_number(frequency)} HZ")
            return self._read_marker(marker_number)

    def reset_marker_mode(self, marker: int = 1) -> None:
        """退出 Delta 等 Marker 模式，恢复普通峰值搜索。"""
        marker_number = self._validate_marker(marker)
        self.write(f"CALC:MARK{marker_number}:MODE OFF")

    def marker_at(self, frequency_hz: float, marker: int = 1) -> SpectrumMarker:
        marker_number = self._validate_marker(marker)
        frequency = require_range("N9020A Marker 频率(Hz)", frequency_hz, 10.0, 50000000000.0)
        with self._io_lock:
            self.write(f"CALC:MARK{marker_number}:STAT ON")
            self.write(f"CALC:MARK{marker_number}:X {format_number(frequency)} HZ")
            amplitude = self.query_float(f"CALC:MARK{marker_number}:Y?")
        return SpectrumMarker(frequency, amplitude)

    def noise_marker_at(self, frequency_hz: float, marker: int = 1) -> SpectrumMarker:
        """读取归一化到 1 Hz 带宽的噪声密度，返回值单位为 dBm/Hz。

        返回类型沿用 ``SpectrumMarker``；其中 ``amplitude_dbm`` 字段在本方法中
        表示 dBm/Hz。该命令属于 N9020A 标准频谱分析模式，不依赖 N9068A 相噪应用。
        """
        marker_number = self._validate_marker(marker)
        frequency = require_range("N9020A Noise Marker 频率(Hz)", frequency_hz, 10.0, 50000000000.0)
        with self._io_lock:
            self.write(f"CALC:MARK{marker_number}:STAT ON")
            self.write(f"CALC:MARK{marker_number}:X {format_number(frequency)} HZ")
            self.write(f"CALC:MARK{marker_number}:FUNC NOIS")
            amplitude = self.query_float(f"CALC:MARK{marker_number}:Y?")
        return SpectrumMarker(frequency, amplitude)

    def delta_marker_at_offset(self, offset_hz: float, marker: int = 1) -> float:
        """以当前 Marker 为参考，在相对频偏处读取 Delta Marker 电平。"""
        marker_number = self._validate_marker(marker)
        offset = require_range(
            "N9020A Delta Marker 偏移(Hz)",
            offset_hz,
            -50_000_000_000.0,
            50_000_000_000.0,
        )
        with self._io_lock:
            self.write(f"CALC:MARK{marker_number}:MODE DELT")
            self.write(f"CALC:MARK{marker_number}:X {format_number(offset)} HZ")
            return self.query_float(f"CALC:MARK{marker_number}:Y?")

    def trace_data_dbm(self, trace: int = 1) -> List[float]:
        if not 1 <= int(trace) <= 6:
            raise InstrumentDriverError(f"N9020A Trace 编号必须在 1～6 之间: {trace}")
        return self.query_values(f"TRAC:DATA? TRACE{int(trace)}")

    @staticmethod
    def _validate_marker(marker: int) -> int:
        marker_number = int(marker)
        if not 1 <= marker_number <= 12:
            raise InstrumentDriverError(f"N9020A Marker 编号必须在 1～12 之间: {marker}")
        return marker_number
