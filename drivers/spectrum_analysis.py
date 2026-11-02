"""X-Series/PSA 扫频配置、迹线读取及电脑端峰值搜索。采集保留扫描状态。"""

import math
from dataclasses import dataclass
from typing import List

from drivers.scpi_instrument import InstrumentDriverError, SpectrumMarker, format_number, parse_boolean, require_range
from drivers.instrument_screenshot import capture_screenshot
from drivers.instrument_profiles import spectrum_family


MAX_TRACE_POINTS = 20001
DETECTORS = {"POS", "NEG", "SAMP", "AVER", "NORM"}
TRACE_MODES = {"WRIT", "AVER", "MAXH", "MINH"}


def integer_parameter(name, value, minimum, maximum):
    result = require_range(name, value, minimum, maximum)
    if result != int(result):
        raise InstrumentDriverError(f"{name}必须为整数")
    return int(result)


@dataclass(frozen=True)
class SpectrumTrace:
    frequencies_hz: List[float]
    amplitudes_dbm: List[float]


def validate_trace(trace):
    frequencies, levels = trace.frequencies_hz, trace.amplitudes_dbm
    if not 2 <= len(frequencies) <= MAX_TRACE_POINTS or len(frequencies) != len(levels):
        raise InstrumentDriverError("频谱曲线的频率和电平点数必须一致，且为 2～20001 点")
    if any(not math.isfinite(value) for value in [*frequencies, *levels]):
        raise InstrumentDriverError("频谱曲线包含无效或无穷大数值")
    if frequencies[0] <= 0 or any(right <= left for left, right in zip(frequencies, frequencies[1:])):
        raise InstrumentDriverError("频谱曲线频率必须为正且严格递增")
    return trace


def trace_window(trace, start, stop):
    validate_trace(trace)
    if not math.isfinite(start) or not math.isfinite(stop) or start >= stop:
        raise InstrumentDriverError("搜索起始频率必须小于终止频率")
    tolerance = max(abs(start), abs(stop), 1) * 1e-12
    if start < trace.frequencies_hz[0] - tolerance or stop > trace.frequencies_hz[-1] + tolerance:
        raise InstrumentDriverError("搜索窗口必须完整位于当前扫描频段内，请先设置扫描范围")
    return [index for index, frequency in enumerate(trace.frequencies_hz)
            if start - tolerance <= frequency <= stop + tolerance]


def strongest_in_window(trace, frequency, width):
    if not math.isfinite(frequency) or not math.isfinite(width) or width <= 0:
        raise InstrumentDriverError("目标频率必须有限，搜索窗口宽度必须大于 0")
    indices = trace_window(trace, frequency - width / 2, frequency + width / 2)
    if not indices:
        raise InstrumentDriverError("搜索窗口内没有扫描点，请增加点数或扩大窗口")
    index = max(indices, key=lambda position: trace.amplitudes_dbm[position])
    return SpectrumMarker(trace.frequencies_hz[index], trace.amplitudes_dbm[index])


def find_trace_peaks(trace, start, stop, excluded, threshold, separation, count):
    """返回局部峰（平顶只取中点），按电平降序，并按真实频率抑制相邻重复峰。"""
    indices = set(trace_window(trace, start, stop))
    count = integer_parameter("最多保留峰数", count, 1, 1000)
    if not math.isfinite(threshold) or not math.isfinite(separation) or separation < 0:
        raise InstrumentDriverError("峰值门限必须有限，最小峰间距不能小于 0")
    if len(excluded) % 2 or any(not math.isfinite(value) for value in excluded):
        raise InstrumentDriverError("排除频段必须为有限数值的起止频率对")
    bands = list(zip(excluded[::2], excluded[1::2]))
    if any(left > right or left <= 0 for left, right in bands):
        raise InstrumentDriverError("排除频段起始频率必须为正且不大于终止频率")
    levels, frequencies = trace.amplitudes_dbm, trace.frequencies_hz
    candidates = []
    index = 0
    while index < len(levels):
        end = index
        while end + 1 < len(levels) and levels[end + 1] == levels[index]:
            end += 1
        position = (index + end) // 2
        left = levels[index - 1] if index else float("-inf")
        right = levels[end + 1] if end + 1 < len(levels) else float("-inf")
        if (position in indices and levels[position] > left and levels[position] > right
                and levels[position] >= threshold
                and not any(low <= frequencies[position] <= high for low, high in bands)):
            candidates.append(position)
        index = end + 1
    selected = []
    for position in sorted(candidates, key=lambda i: (-levels[i], frequencies[i])):
        if all(abs(frequencies[position] - peak.frequency_hz) >= separation for peak in selected):
            selected.append(SpectrumMarker(frequencies[position], levels[position]))
            if len(selected) == count:
                break
    return selected


class SpectrumAnalysisMixin:
    """由 KeysightN9020A 提供串行 I/O；不发起单次扫描或改变连续扫描状态。"""

    def invalidate_trace_axes(self):
        self._trace_axes_cache.clear()

    def _current_trace_axes(self):
        family = spectrum_family(self.identity)
        if self.query("INST:SEL?").upper() != "SA":
            raise InstrumentDriverError("完整频谱曲线读取需要普通 SA 模式")
        if family != "psa_esa" and self.query("CONF?").upper() != "SAN":
            raise InstrumentDriverError("完整频谱曲线读取需要 SA 应用的 Spectrum Analyzer（SAN）测量")
        start = self.query_float("SENS:FREQ:STAR?")
        stop = self.query_float("SENS:FREQ:STOP?")
        points = integer_parameter("实际扫描点数", self.query_float("SENS:SWE:POIN?"), 2, MAX_TRACE_POINTS)
        # 普通 SA/SAN 非零频宽曲线按频率等间隔排列。N9030A A.14.54
        # 不支持 DISP:WIND:TRAC:X:SCAL:SPAC?，不能用它判断频率轴。
        spacing = "LIN"
        if not 0 < start < stop or not math.isfinite(stop):
            raise InstrumentDriverError("曲线采集需要起止频率为正的非零频宽扫描")
        return start, stop, points, spacing

    def _trace_is_updating(self, trace):
        if spectrum_family(self.identity) == "psa_esa":
            if trace > 3:
                raise InstrumentDriverError("PSA/ESA 只支持读取 Trace 1～3")
            mode = self.query(f"TRAC{trace}:MODE?").upper()
            if mode.startswith(("WRIT", "MAXH", "MINH")):
                return True
            if mode.startswith(("VIEW", "BLAN")):
                return False
            raise InstrumentDriverError(f"无法识别 PSA/ESA 迹线模式: {mode}")
        return parse_boolean(self.query(f"TRAC{trace}:UPD?"))

    def set_trace_display(self, trace, enabled):
        trace = integer_parameter("迹线编号", trace, 1, 6)
        if type(enabled) is not bool:
            raise InstrumentDriverError("迹线显示需要开关值")
        self.write(f"TRAC{trace}:DISP {'ON' if enabled else 'OFF'}")

    def set_trace_update(self, trace, enabled):
        trace = integer_parameter("迹线编号", trace, 1, 6)
        if type(enabled) is not bool:
            raise InstrumentDriverError("迹线更新需要开关值")
        with self._io_lock:
            was_updating = parse_boolean(self.query(f"TRAC{trace}:UPD?"))
            self.write(f"TRAC{trace}:UPD {'ON' if enabled else 'OFF'}")
            if enabled:
                self._trace_axes_cache.pop(trace, None)
            elif was_updating:
                # 停止更新后锁定其轴；以后调节全局扫描范围不会改写参考线的频率。
                self._trace_axes_cache[trace] = self._current_trace_axes()

    def restart_trace(self, trace):
        trace = integer_parameter("迹线编号", trace, 1, 6)
        with self._io_lock:
            mode_response = self.query(f"TRAC{trace}:TYPE?").upper()
            mode = next((value for value in TRACE_MODES if mode_response.startswith(value)), None)
            if mode is None:
                raise InstrumentDriverError(f"无法重新累积未知迹线模式: {mode_response}")
            display = parse_boolean(self.query(f"TRAC{trace}:DISP?"))
            update = parse_boolean(self.query(f"TRAC{trace}:UPD?"))
            self._trace_axes_cache.pop(trace, None)
            # 再次设置同一类型会清除该迹线，并重新开始平均/保持计数。
            self.write(f"TRAC{trace}:TYPE {mode}")
            if not display:
                self.write(f"TRAC{trace}:DISP OFF")
            if not update:
                self.write(f"TRAC{trace}:UPD OFF")
                self._trace_axes_cache[trace] = self._current_trace_axes()

    def copy_trace(self, source, destination):
        source = integer_parameter("源迹线编号", source, 1, 6)
        destination = integer_parameter("目标迹线编号", destination, 1, 6)
        if source == destination:
            raise InstrumentDriverError("复制迹线的源和目标不能相同")
        with self._io_lock:
            updating = parse_boolean(self.query(f"TRAC{source}:UPD?"))
            axes = self._current_trace_axes() if updating else self._trace_axes_cache.get(source)
            self._trace_axes_cache.pop(destination, None)
            self.write(f"TRAC:COPY TRACE{source},TRACE{destination}")
            if updating and axes != self._current_trace_axes():
                raise InstrumentDriverError("复制期间扫描范围或点数发生变化，请重新复制")
            if axes is not None:
                self._trace_axes_cache[destination] = axes

    def set_frequency_range_hz(self, start_hz, stop_hz):
        start = require_range("扫描起始频率(Hz)", start_hz, 10, 50e9)
        stop = require_range("扫描终止频率(Hz)", stop_hz, 10, 50e9)
        if start >= stop:
            raise InstrumentDriverError("扫描起始频率必须小于终止频率")
        with self._io_lock:
            # 先扩展上界，避免新频段整体高于当前终点时被仪器耦合调整。
            old_stop = self.query_float("SENS:FREQ:STOP?")
            first, second = (("STOP", stop), ("STAR", start)) if start >= old_stop else (("STAR", start), ("STOP", stop))
            self.write(f"SENS:FREQ:{first[0]} {format_number(first[1])} HZ")
            self.write(f"SENS:FREQ:{second[0]} {format_number(second[1])} HZ")

    def configure_input(self, attenuation_db, auto=True, preamp=False):
        attenuation = require_range("输入衰减(dB)", attenuation_db, 0, 70)
        with self._io_lock:
            self.write(f"SENS:POW:ATT:AUTO {'ON' if auto else 'OFF'}")
            if not auto:
                self.write(f"SENS:POW:ATT {format_number(attenuation)} DB")
            self.write(f"SENS:POW:GAIN:STAT {'ON' if preamp else 'OFF'}")

    def set_detector(self, trace, detector):
        trace = integer_parameter("迹线编号", trace, 1, 6)
        if detector not in DETECTORS | {"AUTO"}:
            raise InstrumentDriverError("未知检波方式")
        with self._io_lock:
            self.write(f"SENS:DET{trace}:AUTO {'ON' if detector == 'AUTO' else 'OFF'}")
            if detector != "AUTO":
                self.write(f"SENS:DET{trace}:FUNC {detector}")

    def set_trace_mode(self, trace, mode, count=10, clear=True):
        trace = integer_parameter("迹线编号", trace, 1, 6)
        count = integer_parameter("平均 / 保持次数", count, 1, 10000)
        if mode not in TRACE_MODES:
            raise InstrumentDriverError("未知迹线模式")
        with self._io_lock:
            if mode != "WRIT" and self.query_float("SENS:AVER:COUN?") != count:
                self.write(f"SENS:AVER:COUN {count}")
            if clear or not self.query(f"TRAC{trace}:TYPE?").upper().startswith(mode):
                self._trace_axes_cache.pop(trace, None)
                self.write(f"TRAC{trace}:TYPE {mode}")

    def configure_sweep(self, points, seconds=0.1, auto=True):
        points = integer_parameter("扫描点数", points, 2, MAX_TRACE_POINTS)
        seconds = require_range("扫描时间(s)", seconds, 1e-6, 6000)
        with self._io_lock:
            self.write(f"SENS:SWE:POIN {points}")
            self.write(f"SENS:SWE:TIME:AUTO {'ON' if auto else 'OFF'}")
            if not auto:
                self.write(f"SENS:SWE:TIME {format_number(seconds)} S")

    def read_spectrum_trace(self, trace=1):
        trace = integer_parameter("迹线编号", trace, 1, 6)
        with self._io_lock:
            if self.query("UNIT:POW?").upper() != "DBM":
                raise InstrumentDriverError("读取频谱曲线需要 dBm 幅度单位，请先设置仪器单位")
            updating = self._trace_is_updating(trace)
            axes = self._current_trace_axes() if updating else self._trace_axes_cache.get(trace)
            if axes is None:
                raise InstrumentDriverError("无法确定已冻结迹线的原始频率轴，请先开启更新刷新后再通过流程冻结或复制")
            start, stop, points, spacing = axes
            previous_format = self.query("FORM:DATA?").upper()
            if not previous_format.startswith(("ASC", "REAL", "INT")) or any(char in previous_format for char in '\r\n;"'):
                raise InstrumentDriverError(f"无法识别当前数据传输格式: {previous_format}")
            changed_format = not previous_format.startswith("ASC")
            try:
                if changed_format:
                    self.write("FORM:DATA ASC")
                levels = self.trace_data_dbm(trace)
            finally:
                if changed_format:
                    self.write(f"FORM:DATA {previous_format}")
            after = self._current_trace_axes() if updating else self._trace_axes_cache.get(trace)
            if after != axes or len(levels) != points or self._trace_is_updating(trace) != updating:
                raise InstrumentDriverError("读取期间扫描范围或点数发生变化，请重新采集")
            self._trace_axes_cache[trace] = axes
            frequencies = [start + i * (stop - start) / (points - 1) for i in range(points)]
            frequencies[0], frequencies[-1] = start, stop
            return validate_trace(SpectrumTrace(frequencies, levels))

    def screenshot(self, timeout_seconds=15, image_format="auto"):
        return capture_screenshot(self, timeout_seconds, image_format)
