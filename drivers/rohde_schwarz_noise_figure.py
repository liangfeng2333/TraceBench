"""Rohde & Schwarz K30 噪声系数应用。"""

import csv
import math
from dataclasses import dataclass

from drivers.instrument_profiles import is_rohde_schwarz_k30_analyzer
from drivers.noise_figure_scpi import NoiseFigureScpi
from drivers.scpi_instrument import (
    InstrumentDriverError, NoiseFigureCalibrationInvalid, format_number, parse_boolean, require_range,
)


@dataclass(frozen=True)
class _K30Calibration:
    channel: str
    timestamp: str
    receiver_settings: tuple[str, ...]


class RohdeSchwarzNoiseFigure(NoiseFigureScpi):
    _noise_calibration_channel = None
    _nf_receiver_queries = ("INP:ATT?", "INP:GAIN:STAT?", "BAND:RES?", "BAND:RES:AUTO?",
                            "SWE:COUN?", "CORR:IREJ?", "DISP:TRAC:Y:RLEV:AUTO?")

    @property
    def supports_noise_figure(self):
        return self._identity is None or is_rohde_schwarz_k30_analyzer(self._identity)

    def _select_noise_channel(self, channel=None):
        if not self.supports_noise_figure:
            raise InstrumentDriverError("当前频谱仪型号没有受支持的 R&S K30 噪声系数驱动")
        fields = next(csv.reader([self.query("INST:LIST?")], skipinitialspace=True))
        fields = [field.strip().strip("\"'") for field in fields]
        names = {name for kind, name in zip(fields[::2], fields[1::2]) if kind.upper() == "NOISE"}
        if not names:
            raise InstrumentDriverError("请确认仪器已安装 K30 选件，打开 Noise Figure 通道并配置噪声源")
        if channel is None:
            active = self.query("INST:SEL?").strip().strip("\"'")
            if active in names:
                channel = active
            elif len(names) == 1:
                channel = next(iter(names))
            else:
                raise InstrumentDriverError("频谱仪有多个 K30 通道，请先在面板选中用于校准的通道")
        if channel not in names:
            raise InstrumentDriverError("已校准的 K30 通道已关闭，请重新校准")
        quoted_channel = channel.replace("'", "''")
        self.write(f"INST:SEL '{quoted_channel}'")
        return channel

    def _nf_frequencies(self, plan):
        count = len(plan.rf_hz)
        values = self._nf_values("FREQ:LIST:DATA?", 3 * count)
        reported = sorted(zip(values[::3], values[1::3], values[2::3]))
        for (rf, lo, intermediate), expected_rf, expected_if in zip(reported, plan.rf_hz, plan.if_hz):
            if (not math.isclose(rf, expected_rf, abs_tol=1, rel_tol=1e-10)
                    or not math.isclose(intermediate, expected_if, abs_tol=1, rel_tol=1e-10)
                    or plan.lo_hz and not math.isclose(lo, plan.lo_hz, abs_tol=1, rel_tol=1e-10)):
                raise InstrumentDriverError("仪器的 RF/LO/IF 频点与项目不一致，请检查 K30 变频配置")

    def _nf_fingerprint(self, plan):
        applied = parse_boolean(self.query("CORR:STAT?"))
        condition = self.query("STAT:QUES:CORR:COND?")
        self._nf_check_error("无法确认 K30 二级校正状态")
        try:
            flags = int(condition)
        except ValueError as exc:
            raise InstrumentDriverError(f"K30 校正状态回读无效：{condition}") from exc
        if not applied:
            raise InstrumentDriverError("K30 二级校正已关闭，请重新校准")
        if flags & 1:
            raise InstrumentDriverError("K30 校准数据无效，请重新校准")
        self._nf_frequencies(plan)
        timestamp = self.query("CORR:SAVE?").strip().strip("\"'")
        self._nf_check_error("无法确认 K30 校准数据")
        if not timestamp.casefold().endswith(".dfl"):
            raise InstrumentDriverError("K30 未报告可用校准数据")
        settings = tuple(self.query(command) for command in self._nf_receiver_queries)
        self._nf_check_error("无法确认 K30 接收机配置")
        return timestamp, settings

    def _nf_apply_correction(self, correction):
        link_from_source = correction.front_from_source or correction.rear_from_source
        source_temperature = None
        if correction.cold_from_source or link_from_source:
            # K30 在智能噪声源模式下自动采用噪声源报告的温度。
            source = self.query("CORR:ENR:TYPE?").strip().strip("\"'").upper()
            if source not in {"SMAR", "SMART"}:
                raise InstrumentDriverError("请先在 K30 选择已连接的智能噪声源（SNS）以读取内部温度")
            if link_from_source:
                (source_temperature,) = self._nf_values("CORR:TEMP?", 1)
                if source_temperature <= 0:
                    raise InstrumentDriverError(f"K30 返回无效的噪声源温度：{source_temperature:g} K")
        if not correction.cold_from_source and correction.cold_k is not None:
            kelvin = require_range("K30 噪声测量环境温度(K)", correction.cold_k, 278.15, 318.15)
            self._nf_set_number("CORR:TEMP", kelvin, self.write)
        front = source_temperature if correction.front_from_source else correction.front_k
        rear = source_temperature if correction.rear_from_source else correction.rear_k
        for side, loss, kelvin in (("INP", correction.front_db, front), ("OUTP", correction.rear_db, rear)):
            command = f"CORR:LOSS:{side}:MODE"
            if self.query(f"{command}?").strip().upper() != "SPOT":
                self.write(f"{command} SPOT")
            self._nf_set_number(f"CORR:LOSS:{side}:SPOT", loss, self.write)
            self._nf_set_number(f"CORR:LOSS:{side}:TEMP", kelvin, self.write)
        self._nf_check_error("K30 补偿配置被仪器拒绝")

    def calibrate_noise_figure(self, plan, correction):
        with self._io_lock:
            channel = self._select_noise_channel()
            with self._nf_ascii():
                self.write("INIT:CONT OFF")
                self.write("CONF:CONT AUTO")
                self.write(f"CONF:MODE:DUT {'DOWN' if plan.lo_hz else 'AMPL'}")
                if plan.lo_hz:
                    self.write("CONF:MODE:SYST:LO FIX")
                    self.write(f"CONF:MODE:SYST:LO:FREQ {format_number(plan.lo_hz)}")
                self.write("FREQ:TABL:DATA " + ",".join(format_number(frequency) for frequency in plan.rf_hz))
                self.write("CONF:LIST:SING")
                self.write(f"SWE:COUN {plan.averages}")
                self._nf_apply_correction(correction)
                self.write("CORR ON")
                self._nf_check_error("K30 校准配置被仪器拒绝")
                self._nf_frequencies(plan)
                self.write("CONF:CORR")
                try:
                    self._nf_wait("INIT", "K30 噪声系数校准")
                finally:
                    self.write("CONF:LIST:SING")
                self._nf_check_error("K30 噪声系数校准失败")
                count = len(plan.rf_hz)
                hot = self._nf_values("TRAC? TRACE1,CPHOT", count)
                cold = self._nf_values("TRAC? TRACE1,CPCOLD", count)
                if any(hot_power <= cold_power for hot_power, cold_power in zip(hot, cold)):
                    raise InstrumentDriverError("K30 校准冷热功率差无效，请检查噪声源与校准路径")
                timestamp, receiver = self._nf_fingerprint(plan)
                self._noise_calibration_channel = channel
                return _K30Calibration(channel, timestamp, receiver)

    def measure_noise_figure(self, plan, calibration, *, check_cancelled, correction=None):
        with self._io_lock:
            check_cancelled()
            try:
                self._select_noise_channel(calibration.channel)
            except InstrumentDriverError as exc:
                raise NoiseFigureCalibrationInvalid(str(exc)) from exc
            with self._nf_ascii():
                self.write("CONF:LIST:SING")
                self.write("INIT:CONT OFF")
                if correction is not None:
                    self._nf_apply_correction(correction)
                self._require_nf_calibration(plan, calibration)
                self._nf_wait("INIT", "K30 噪声系数测量", check_cancelled)
                self._nf_check_error("K30 噪声系数测量失败")
                self._require_nf_calibration(plan, calibration)
                count = len(plan.rf_hz)
                axis = self._nf_values("TRAC? TRACE1,X", count)
                noise = self._nf_values("TRAC? TRACE1,NOISE", count)
                gain = self._nf_values("TRAC? TRACE1,GAIN", count)
                return self._nf_ordered_readings(plan, axis, noise, gain)

    def _require_nf_calibration(self, plan, calibration):
        try:
            state = self._nf_fingerprint(plan)
        except InstrumentDriverError as exc:
            raise NoiseFigureCalibrationInvalid(str(exc)) from exc
        if state != (calibration.timestamp, calibration.receiver_settings):
            raise NoiseFigureCalibrationInvalid("K30 校准或接收机配置已变化，请重新校准")

    @staticmethod
    def _nf_ordered_readings(plan, axis, noise, gain):
        ordered = sorted(zip(axis, noise, gain))
        for expected_axis in (plan.rf_hz, plan.if_hz):
            indices = sorted(range(len(expected_axis)), key=expected_axis.__getitem__)
            if all(math.isclose(row[0], expected_axis[index], abs_tol=1, rel_tol=1e-10)
                   for index, row in zip(indices, ordered)):
                by_index = dict(zip(indices, ordered))
                return tuple(by_index[index][1:] for index in range(len(indices)))
        raise InstrumentDriverError("K30 实测频率与项目 RF/IF 频率不匹配")

    def preset_for_test(self):
        if self._noise_calibration_channel is None:
            self.preset()
            return
        with self._io_lock:
            self.select_spectrum_analyzer()
            self.write("SYST:PRES:CHAN")
