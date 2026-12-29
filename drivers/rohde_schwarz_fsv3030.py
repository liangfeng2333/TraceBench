"""Rohde & Schwarz FSV3030 信号与频谱分析仪驱动。"""

import math
import re
from typing import Callable, List, Optional

from drivers.instrument_screenshot import capture_rohde_schwarz_screenshot
from drivers.pyvisa_connector import VisaResource
from drivers.rohde_schwarz_noise_figure import RohdeSchwarzNoiseFigure
from drivers.scpi_instrument import (
    InstrumentDriverError,
    InstrumentIdentity,
    PhaseNoiseDataNotReady,
    ScpiInstrument,
    SpectrumMarker,
    format_number,
    parse_boolean,
    require_range,
)
from drivers.spectrum_analysis import MAX_TRACE_POINTS, SpectrumTrace, integer_parameter, validate_trace


_TRACE_MODES = ("WRIT", "AVER", "MAXH", "MINH", "VIEW", "BLAN")
_DETECTORS = {"POS": "POS", "NEG": "NEG", "SAMP": "SAMP", "AVER": "AVER", "NORM": "APE"}


class RohdeSchwarzFSV3030(RohdeSchwarzNoiseFigure, ScpiInstrument):
    MODEL = "FSV3030"
    requires_phase_noise_center = True
    _LEVEL = "DISP:TRAC:Y:RLEV"

    def __init__(self, resource: VisaResource, identity: Optional[InstrumentIdentity] = None) -> None:
        super().__init__(resource, identity)
        self._previous_trace_modes: dict[str, str] = {}

    @property
    def _maximum_frequency(self) -> float:
        # 其他使用兼容指令集的 R&S 型号由仪器按自身频率范围限制。
        model = self.MODEL if self._identity is None else self._identity.model.upper().replace("-", "")
        return 30e9 if model in {"FSV3030", "FSVA3030", "FSV30", "FSVA30"} else math.inf

    def preset(self) -> None:
        with self._io_lock:
            self.invalidate_trace_axes()
            self.write("SYST:PRES")
            self._noise_calibration_channel = None

    def select_spectrum_analyzer(self) -> None:
        with self._io_lock:
            self.invalidate_trace_axes()
            self.write("INST:SEL SAN")

    def select_phase_noise(self) -> None:
        with self._io_lock:
            self.invalidate_trace_axes()
            self.write("INST:SEL PNO")
            if self.query("INST:SEL?").strip('"').upper() not in {"PNO", "PNOISE"}:
                raise InstrumentDriverError("无法切换到相噪应用，请检查仪器的 K40 选件")

    def configure_phase_noise_log_plot(self) -> None:
        # K40 的相噪图本身使用对数频偏轴。选择标准测量配置。
        self.write("SENS:SWE:MODE NORM")

    def set_phase_noise_carrier_frequency_hz(self, frequency_hz: float) -> None:
        self.set_center_frequency_hz(frequency_hz)

    def set_phase_noise_decade_table(self, enabled: bool) -> None:
        with self._io_lock:
            self.write(f"CALC:SNO:DEC {'ON' if enabled else 'OFF'}")

    def configure_phase_noise_offsets(self, offsets, carrier_dbm=None) -> None:
        if not offsets:
            return
        if carrier_dbm is not None:
            # 初始搜索电平，随后由 K40 根据实测载波跟踪。
            self.write(f"SENS:POW:RLEV {format_number(carrier_dbm)}")
        low = require_range("最小相噪频偏(Hz)", min(offsets), 1, 1e9)
        high = require_range("最大相噪频偏(Hz)", max(offsets), 1, 1e9)
        with self._io_lock:
            self.write(f"SENS:FREQ:STAR {format_number(min(low, 100))} HZ")
            self.write(f"SENS:FREQ:STOP {format_number(max(high, 1e6))} HZ")

    def set_phase_noise_averaging(self, enabled: bool) -> None:
        with self._io_lock:
            self.write(f"SENS:SWE:MODE {'AVER' if enabled else 'FAST'}")
            if not enabled:
                self.write("SENS:LIST:SWE:COUN 1")
                self.write("SENS:SWE:COUN 1")

    def search_phase_noise_carrier(
        self, timeout_seconds: float = 18.0, *,
        check_cancelled: Optional[Callable[[], None]] = None,
    ) -> None:
        with self._io_lock:
            if check_cancelled is not None:
                check_cancelled()
            self.set_continuous_sweep(False)
            self.write("SENS:FREQ:TRAC ON")
            self.write("SENS:POW:TRAC ON")
            self._wait_for_scpi_operation("INIT:IMM", f"{self.MODEL} 相噪扫描", timeout_seconds, check_cancelled)
            status = int(self.query_float("STAT:QUES:PNO:COND?"))
            if status & 7:
                reason = "未找到载波" if status & 2 else ("载波验证失败" if status & 4 else "无活动迹线")
                raise InstrumentDriverError(
                    f"K40 {reason}（状态 {status}），请检查载波频率、输入电平和参考功率")


    def phase_noise_marker_at(self, offset_hz: float, marker: int = 1) -> float:
        with self._io_lock:
            self.position_phase_noise_marker(offset_hz, marker)
            return self.read_phase_noise_marker(marker)

    @staticmethod
    def _spot_noise(marker: int) -> str:
        # FSV3-K40 手册 8.16.4，普通 MARK 读数不等同于 Spot Noise。
        return f"CALC:SNO{integer_parameter('相噪标记编号', marker, 1, 5)}"

    def position_phase_noise_marker(self, offset_hz: float, marker: int = 1) -> None:
        command = self._spot_noise(marker)
        offset = require_range("相噪频偏(Hz)", offset_hz, 1, 1e9)
        with self._io_lock:
            self.write(f"{command}:STAT ON")
            self.write(f"{command}:X {format_number(offset)} HZ")
            actual = self.query_float(f"{command}:X?")
            if not math.isclose(actual, offset, rel_tol=1e-6):
                raise InstrumentDriverError(
                    f"K40 实际频偏 {actual:g} Hz 与请求的 {offset:g} Hz 不符，请检查扫描范围")

    def read_phase_noise_marker(self, marker: int = 1) -> float:
        command = f"{self._spot_noise(marker)}:Y?"
        value = self.query_float(command)
        if not math.isfinite(value) or abs(value) >= 9.9e37:
            raise PhaseNoiseDataNotReady(f"K40 相噪数据未就绪 [{command}]: {value:g}")
        return require_range("相噪测量结果(dBc/Hz)", value, -1e30, 1e30)

    def set_center_frequency_hz(self, frequency_hz: float) -> None:
        value = require_range("中心频率(Hz)", frequency_hz, 10, self._maximum_frequency)
        self.write(f"SENS:FREQ:CENT {format_number(value)} HZ")

    def get_center_frequency_hz(self) -> float:
        return self.query_float("SENS:FREQ:CENT?")

    def set_span_hz(self, span_hz: float) -> None:
        value = require_range("频宽(Hz)", span_hz, 0, self._maximum_frequency)
        if 0 < value < 10:
            raise InstrumentDriverError("非零频宽至少为 10 Hz")
        self.write(f"SENS:FREQ:SPAN {format_number(value)} HZ")

    def get_span_hz(self) -> float:
        return self.query_float("SENS:FREQ:SPAN?")

    def set_frequency_range_hz(self, start_hz: float, stop_hz: float) -> None:
        start = require_range("起始频率(Hz)", start_hz, 10, self._maximum_frequency)
        stop = require_range("终止频率(Hz)", stop_hz, 10, self._maximum_frequency)
        if stop - start < 10:
            raise InstrumentDriverError("扫描区间至少需要 10 Hz 频宽")
        with self._io_lock:
            old_stop = self.query_float("SENS:FREQ:STOP?")
            limits = (("STAR", start), ("STOP", stop))
            if old_stop - start < 10:
                limits = limits[::-1]
            for name, value in limits:
                self.write(f"SENS:FREQ:{name} {format_number(value)} HZ")

    def set_reference_level_dbm(self, reference_level_dbm: float) -> None:
        value = require_range("参考电平(dBm)", reference_level_dbm, -170, 50)
        self.write(f"{self._LEVEL} {format_number(value)} DBM")

    def get_reference_level_dbm(self) -> float:
        return self.query_float(f"{self._LEVEL}?")

    def set_scale_db_per_division(self, db_per_division: float) -> None:
        scale = require_range("电平刻度(dB/div)", db_per_division, 0.1, 20)
        with self._io_lock:
            self.write("DISP:TRAC:Y:SPAC LOG")
            self.write(f"DISP:TRAC:Y {format_number(10 * scale)} DB")

    def set_amplitude_offset_db(self, offset_db: float) -> None:
        value = require_range("参考电平偏置(dB)", offset_db, -200, 200)
        self.write(f"{self._LEVEL}:OFFS {format_number(value)} DB")

    def get_amplitude_offset_db(self) -> float:
        return self.query_float(f"{self._LEVEL}:OFFS?")

    def set_resolution_bandwidth_hz(self, bandwidth_hz: float, auto: bool = False) -> None:
        self._set_bandwidth("RES", bandwidth_hz, auto)

    def set_video_bandwidth_hz(self, bandwidth_hz: float, auto: bool = False) -> None:
        self._set_bandwidth("VID", bandwidth_hz, auto)

    def _set_bandwidth(self, kind: str, bandwidth_hz: float, auto: bool) -> None:
        command = f"SENS:BAND:{kind}"
        if auto:
            self.write(f"{command}:AUTO ON")
        else:
            value = require_range("带宽(Hz)", bandwidth_hz, 1, math.inf)
            self.write(f"{command} {format_number(value)} HZ")

    def set_continuous_sweep(self, enabled: bool) -> None:
        self.write(f"INIT:CONT {'ON' if enabled else 'OFF'}")

    def single_sweep(self) -> None:
        with self._io_lock:
            self.set_continuous_sweep(False)
            if not parse_boolean(self.query("INIT:IMM;*OPC?")):
                raise InstrumentDriverError("FSV3030 单次扫频未完成")

    def configure_sweep(self, points: int, seconds: float = 0.1, auto: bool = True) -> None:
        points = integer_parameter("扫描点数", points, 2, MAX_TRACE_POINTS)
        seconds = require_range("扫描时间(s)", seconds, 1e-6, 6000)
        with self._io_lock:
            self.write(f"SENS:SWE:POIN {points}")
            if auto:
                self.write("SENS:SWE:TIME:AUTO ON")
            else:
                self.write(f"SENS:SWE:TIME {format_number(seconds)} S")

    def configure_input(self, attenuation_db: float, auto: bool = True, preamp: bool = False) -> None:
        attenuation = require_range("输入衰减(dB)", attenuation_db, 0, 70)
        with self._io_lock:
            if auto:
                self.write("INP:ATT:AUTO ON")
            else:
                self.write(f"INP:ATT {format_number(attenuation)} DB")
            self.write(f"INP:GAIN:STAT {'ON' if preamp else 'OFF'}")

    def set_detector(self, trace: int, detector: str) -> None:
        trace = integer_parameter("迹线编号", trace, 1, 6)
        command = f"SENS:DET{trace}:FUNC"
        if detector == "AUTO":
            self.write(f"{command}:AUTO ON")
        elif detector in _DETECTORS:
            self.write(f"{command} {_DETECTORS[detector]}")
        else:
            raise InstrumentDriverError("未知检波方式")

    def peak_marker(self, marker: int = 1) -> SpectrumMarker:
        return self._search_marker(marker, "MAX")

    def minimum_marker(self, marker: int = 1) -> SpectrumMarker:
        return self._search_marker(marker, "MIN")

    def _search_marker(self, marker: int, search: str) -> SpectrumMarker:
        command = self._marker(marker)
        with self._io_lock:
            self.write(f"{command}:STAT ON")
            self.write(f"{command}:{search}")
            return self._read_marker(command)

    def _read_marker(self, command: str) -> SpectrumMarker:
        return self._query_spectrum_marker(command)

    def read_marker_frequency_hz(self, marker: int = 1) -> float:
        command = self._marker(marker)
        with self._io_lock:
            if not parse_boolean(self.query(f"{command}:STAT?")):
                command = command.replace(":MARK", ":DELT")
                if not parse_boolean(self.query(f"{command}:STAT?")):
                    raise InstrumentDriverError(f"Marker {marker} 未启用")
            return require_range("Marker 频率(Hz)", self.query_float(f"{command}:X?"), 10, math.inf)

    def frequency_marker_at(self, frequency_hz: float, marker: int = 1) -> SpectrumMarker:
        command = self._marker(marker)
        value = require_range("Marker 频率(Hz)", frequency_hz, 10, self._maximum_frequency)
        with self._io_lock:
            start = self.query_float("SENS:FREQ:STAR?")
            stop = self.query_float("SENS:FREQ:STOP?")
            if not start < stop or not start <= value <= stop:
                raise InstrumentDriverError(f"目标频率 {value:g} Hz 须位于当前非零扫描范围 {start:g}～{stop:g} Hz 内")
            self.write(f"{command}:X {format_number(value)} HZ")
            return self._read_marker(command)

    def marker_at(self, frequency_hz: float, marker: int = 1) -> SpectrumMarker:
        return self.frequency_marker_at(frequency_hz, marker)

    def noise_marker_at(self, frequency_hz: float, marker: int = 1) -> SpectrumMarker:
        """返回归一化至 1 Hz 带宽的噪声密度（dBm/Hz）。"""
        command = self._marker(marker)
        with self._io_lock:
            position = self.frequency_marker_at(frequency_hz, marker)
            self.write(f"{command}:FUNC:NOIS ON")
            return SpectrumMarker(position.frequency_hz, self.query_float(f"{command}:FUNC:NOIS:RES?"))

    def delta_marker_at_offset(self, offset_hz: float, marker: int = 1) -> float:
        reference = self._marker(marker)
        delta = self._delta_marker(marker)
        maximum = self._maximum_frequency
        value = require_range("Delta Marker 偏移(Hz)", offset_hz, -maximum, maximum)
        with self._io_lock:
            self.write(f"{reference}:STAT ON")
            self.write(f"{delta}:STAT ON")
            if marker != 1:
                self.write(f"{delta}:MREF {int(marker)}")
            self.write(f"{delta}:X {format_number(value)} HZ")
            return self.query_float(f"{delta}:Y?")

    def reset_marker_mode(self, marker: int = 1) -> None:
        with self._io_lock:
            self.write(f"{self._delta_marker(marker)}:STAT OFF")
            self.write(f"{self._marker(marker)}:STAT OFF")

    @staticmethod
    def _marker(marker: int) -> str:
        return f"CALC:MARK{integer_parameter('Marker 编号', marker, 1, 16)}"

    @staticmethod
    def _delta_marker(marker: int) -> str:
        number = integer_parameter("Marker 编号", marker, 1, 16)
        # Delta 1 固定引用 Marker 1。其他 Delta 与同号普通 Marker 共用位置。
        if number == 1:
            return "CALC:DELT1"
        delta = 2 if number == 16 else number + 1
        return f"CALC:DELT{delta}"

    def invalidate_trace_axes(self) -> None:
        # TRAC:X? 独立返回坐标，仅需清除冻结前的模式记录。
        with self._io_lock:
            self._previous_trace_modes.clear()

    @staticmethod
    def _trace_command(trace: int) -> str:
        return f"DISP:TRAC{integer_parameter('迹线编号', trace, 1, 6)}"

    def _trace_mode(self, command: str) -> str:
        response = self.query(f"{command}:MODE?").upper()
        for mode in _TRACE_MODES:
            if response.startswith(mode):
                return mode
        raise InstrumentDriverError(f"无法识别 R&S 迹线模式: {response!r}")

    def set_trace_display(self, trace: int, enabled: bool) -> None:
        self.write(f"{self._trace_command(trace)}:STAT {'ON' if enabled else 'OFF'}")

    def set_trace_update(self, trace: int, enabled: bool) -> None:
        command = self._trace_command(trace)
        with self._io_lock:
            mode = self._trace_mode(command)
            if enabled and mode in {"VIEW", "BLAN"}:
                self.write(f"{command}:MODE {self._previous_trace_modes.get(command, 'WRIT')}")
            elif not enabled and mode not in {"VIEW", "BLAN"}:
                self.write(f"{command}:MODE VIEW")
                self._previous_trace_modes[command] = mode

    def set_trace_mode(self, trace: int, mode: str, count: int = 10, clear: bool = True) -> None:
        command = self._trace_command(trace)
        count = integer_parameter("平均 / 保持次数", count, 1, 10000)
        if mode not in _TRACE_MODES[:4]:
            raise InstrumentDriverError("未知迹线模式")
        with self._io_lock:
            if mode != "WRIT" and self.query_float("SENS:SWE:COUN?") != count:
                self.write(f"SENS:SWE:COUN {count}")
            if clear or self._trace_mode(command) != mode:
                self.write(f"{command}:MODE {mode}")
                self._previous_trace_modes.pop(command, None)

    def restart_trace(self, trace: int) -> None:
        command = self._trace_command(trace)
        with self._io_lock:
            mode = self._trace_mode(command)
            if mode not in {"VIEW", "BLAN"}:
                visible = parse_boolean(self.query(f"{command}:STAT?"))
                self.write(f"{command}:MODE {mode}")
                if not visible:
                    self.set_trace_display(trace, False)

    def copy_trace(self, source: int, destination: int) -> None:
        source = integer_parameter("源迹线编号", source, 1, 6)
        destination = integer_parameter("目标迹线编号", destination, 1, 6)
        if source == destination:
            raise InstrumentDriverError("复制迹线的源和目标不能相同")
        with self._io_lock:
            command = self._trace_command(destination)
            mode = self._trace_mode(command)
            self.write(f"{command}:MODE VIEW")
            # R&S TRAC:COPY 的目标在前，源在后。
            self.write(f"TRAC:COPY TRACE{destination},TRACE{source}")
            if mode not in {"BLAN", "VIEW"}:
                self._previous_trace_modes[command] = mode

    def trace_data_dbm(self, trace: int = 1) -> List[float]:
        trace = integer_parameter("迹线编号", trace, 1, 6)
        return self.query_values(f"TRAC:DATA? TRACE{trace}")

    def read_spectrum_trace(self, trace: int = 1) -> SpectrumTrace:
        trace = integer_parameter("迹线编号", trace, 1, 6)
        with self._io_lock:
            if self.query("INST:SEL?").upper() != "SAN" or self.get_span_hz() <= 0:
                raise InstrumentDriverError("频谱曲线读取需要 Spectrum（SAN）模式和非零频宽")
            if self.query("UNIT:POW?").upper() != "DBM":
                raise InstrumentDriverError("频谱曲线读取需要 dBm 幅度单位")
            previous = self.query("FORM:DATA?").upper()
            if not re.fullmatch(r"ASC(?:II)?|REAL(?:,\s*(?:32|64))?", previous):
                raise InstrumentDriverError(f"无法识别仪器数据传输格式: {previous!r}")
            axis = f"TRAC:X? TRACE{trace}"
            use_ascii = not previous.startswith("ASC")
            try:
                if use_ascii:
                    self.write("FORM:DATA ASC")
                frequencies = self.query_values(axis)
                amplitudes = self.trace_data_dbm(trace)
                if frequencies != self.query_values(axis):
                    raise InstrumentDriverError("读取期间频率轴发生变化，请重新采集")
            finally:
                if use_ascii:
                    self.write(f"FORM:DATA {previous}")
            return validate_trace(SpectrumTrace(frequencies, amplitudes))

    def screenshot(self, timeout_seconds: float = 15, image_format: str = "auto"):
        return capture_rohde_schwarz_screenshot(self, timeout_seconds, image_format)
