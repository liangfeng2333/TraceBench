"""Keysight X 系列噪声系数应用（N9069A、N9069C 和 9069EM0E）。"""

import math
import ntpath
from dataclasses import dataclass
from uuid import uuid4

from drivers.instrument_profiles import is_keysight_noise_figure_analyzer
from drivers.noise_figure_scpi import NoiseFigureScpi
from drivers.scpi_instrument import (
    InstrumentDriverError, NoiseFigureCalibrationInvalid, format_number, parse_boolean,
)


@dataclass(frozen=True)
class _KeysightNFCalibration:
    state: tuple[str, tuple[str, ...]]
    state_file: str | None


class KeysightNoiseFigure(NoiseFigureScpi):
    _noise_figure_calibrated = False
    _active_nf_state_file = None
    noise_figure_max_points = 501
    _nf_modes = {"NFIG", "NFIGURE"}
    _nf_receiver_queries = (
        "NFIG:BAND:RES?", "NFIG:BAND:RES:AUTO?", "NFIG:AVER:COUN?", "NFIG:AVER:STAT?",
        "NFIG:MODE:DUT?",
    )

    @property
    def supports_noise_figure(self):
        return self._identity is None or is_keysight_noise_figure_analyzer(self._identity)

    @property
    def supports_noise_figure_batch(self):
        return self.supports_noise_figure

    def _select_noise_figure(self):
        if not self.supports_noise_figure:
            raise InstrumentDriverError("当前频谱仪型号没有受支持的 Keysight 噪声系数驱动")
        mode = self.query("INST:SEL?").strip().upper().strip("\"'")
        if mode in self._nf_modes:
            return
        # 不同固件会给整个列表或每个应用名称加引号。
        installed = {entry.strip(" \t\"'") for entry in self.query("INST:CAT?").upper().split(",")}
        if self._nf_modes.isdisjoint(installed):
            raise InstrumentDriverError("仪器未列出 Noise Figure 应用，请确认已安装并启用适用的 NF 许可证")
        self.invalidate_trace_axes()
        self._wait_for_scpi_operation("INST:SEL NFIG", "切换 Keysight 噪声系数应用", 30)
        mode = self.query("INST:SEL?").strip().upper().strip("\"'")
        if mode not in self._nf_modes:
            raise InstrumentDriverError(f"无法进入 Keysight NF 模式，仪器当前模式为 {mode!r}")

    @staticmethod
    def _nf_sideband(plan):
        return "USB" if plan.rf_hz[0] > plan.lo_hz else "LSB"

    def _nf_check_frequencies(self, plan):
        mode = self.query("NFIG:FREQ:MODE?").strip().upper().strip("\"'")
        if mode != "LIST":
            raise InstrumentDriverError("Keysight NF 已切出列表频率模式")
        context = self.query("NFIG:MODE:FREQ:CONT?").strip().upper().strip("\"'")
        if context != "RF":
            raise InstrumentDriverError(f"Keysight NF 频率口径应为 RF，仪器回读 {context}")
        frequencies = self._nf_values("NFIG:FREQ:LIST:DATA?", len(plan.rf_hz))
        for index, (observed, wanted) in enumerate(zip(frequencies, plan.rf_hz, strict=True), start=1):
            if not math.isclose(observed, wanted, abs_tol=1, rel_tol=1e-10):
                raise InstrumentDriverError(
                    f"Keysight NF 的第 {index} 个 RF 频点与项目不一致："
                    f"项目 {wanted / 1e6:.12g} MHz，仪器 {observed / 1e6:.12g} MHz"
                )
        if plan.lo_hz:
            lo_mode = self.query("NFIG:MODE:DUT:LOSC?").strip().upper().strip("\"'")
            if lo_mode not in {"FIX", "FIXED"}:
                raise InstrumentDriverError(f"Keysight NF 本振模式应为固定，仪器回读 {lo_mode}")
            (lo_hz,) = self._nf_values("NFIG:MODE:DOWN:LOSC:FREQ?", 1)
            if not math.isclose(lo_hz, plan.lo_hz, abs_tol=1, rel_tol=1e-10):
                raise InstrumentDriverError(
                    "Keysight NF 本振频率与项目不一致："
                    f"项目 {plan.lo_hz / 1e6:.12g} MHz，仪器 {lo_hz / 1e6:.12g} MHz"
                )
            expected_sideband = self._nf_sideband(plan)
            sideband = self.query("NFIG:MODE:DOWN:LOSC:OFFS?").strip().upper().strip("\"'")
            if sideband != expected_sideband:
                raise InstrumentDriverError(f"Keysight NF 边带应为 {expected_sideband}，仪器回读 {sideband}")

    def _nf_calibration_state(self, plan):
        applied = parse_boolean(self.query("NFIG:CAL:STAT?"))
        status = self.query("NFIG:CAL:COND?").strip().upper().strip("\"'")
        if not applied:
            raise InstrumentDriverError(f"Keysight NF 未应用用户校准（{status}，Apply Cal OFF），请核对校准")
        if status != "CAL":
            raise InstrumentDriverError(f"Keysight NF 校准状态为 {status}，请重新校准")
        self._nf_check_frequencies(plan)
        settings = tuple(self.query(command) for command in self._nf_receiver_queries)
        self._nf_check_error("无法确认 Keysight NF 校准设置")
        return status, settings

    def _nf_write_setting(self, command):
        self.write(command)
        self._nf_check_error(f"Keysight NF 配置被仪器拒绝 [{command.split(' ', 1)[0]}]")

    def _nf_check_frequency_setup_errors(self, label):
        maximum = 20
        errors = self.drain_errors(maximum)
        for error in errors:
            code = error.partition(",")[0].strip()
            # 更换本振和频点期间，旧设置可能触发越界及其解除事件。
            if code not in {"213", "+213", "1213", "+1213"}:
                raise InstrumentDriverError(f"{label}：{error}")
        if len(errors) == maximum:
            raise InstrumentDriverError(f"{label}：频率状态消息过多，无法确认配置")

    def _nf_configure_frequencies(self, plan):
        def configure(command):
            self.write(command)
            self._nf_check_frequency_setup_errors(f"Keysight NF 配置被仪器拒绝 [{command.split(' ', 1)[0]}]")

        configure("NFIG:FREQ:MODE SWEP")
        configure(f"NFIG:MODE:DUT {'DOWN' if plan.lo_hz else 'AMPL'}")
        if plan.lo_hz:
            configure("NFIG:MODE:DUT:LOSC FIX")
            # A.14.16 的独立 DUT 控制命令返回 -221，兼容命令可关闭外部本振控制。
            configure("NFIG:MODE:LOSC:CONT OFF")
            configure(f"NFIG:MODE:DOWN:LOSC:OFFS {self._nf_sideband(plan)}")
            configure("NFIG:MODE:FREQ:CONT RF")
            configure(f"NFIG:MODE:DOWN:LOSC:FREQ {format_number(plan.lo_hz)}")
        # DOWN 和 AMPL 共用当前频率口径的一张表，先写入频点再切 LIST。
        configure("NFIG:FREQ:LIST:DATA " + ",".join(format_number(value) for value in plan.rf_hz))
        configure("NFIG:FREQ:MODE LIST")
        self._nf_check_frequencies(plan)
        condition = self.query("STAT:QUES:INT:SIGN:COND?")
        self._nf_check_frequency_setup_errors("无法确认 Keysight NF 频率设置")
        try:
            signal_status = int(condition)
        except ValueError as exc:
            raise InstrumentDriverError(f"Keysight NF 返回无效的信号状态：{condition}") from exc
        # Signal Integrity 第 5 位表示当前仍有频率越界（213）。
        if signal_status & (1 << 5):
            raise InstrumentDriverError("Keysight NF 频率配置完成后仍越界，请检查 RF、IF 和本振频率")

    def _nf_read_source_temperature(self, plan, check_cancelled):
        configure = self._nf_write_setting
        automatic = parse_boolean(self.query("NFIG:CORR:TCOL:SNS?"))
        # A.14.16 的 USER:SET 实测保留原手动值，使用新扫频的 Tcold 结果读取 SNS。
        if not automatic:
            configure("NFIG:CORR:TCOL:SNS ON")
        try:
            self._nf_wait("INIT:NFIG", "读取 Keysight NF 智能噪声源温度", check_cancelled)
            self._nf_check_error("Keysight NF 噪声源温度扫频失败")
            temperature = self._nf_values("FETC:NFIG:ARR:TCOL?", len(plan.rf_hz))[0]
        finally:
            if not automatic:
                configure("NFIG:CORR:TCOL:SNS OFF")
        if temperature <= 0:
            raise InstrumentDriverError(f"Keysight NF 返回无效的噪声源温度：{temperature:g} K")
        return temperature

    def _nf_apply_correction(self, plan, correction, check_cancelled=None):
        configure = self._nf_write_setting
        link_from_source = correction.front_from_source or correction.rear_from_source
        if correction.cold_from_source or link_from_source:
            attached = parse_boolean(self.query("NFIG:CORR:ENR:SNS:ATT?"))
            if not attached:
                raise InstrumentDriverError("Keysight NF 未检测到智能噪声源（SNS），无法读取噪声源内部温度")
        if correction.cold_from_source:
            if not parse_boolean(self.query("NFIG:CORR:TCOL:SNS?")):
                configure("NFIG:CORR:TCOL:SNS ON")
        source_temperature = self._nf_read_source_temperature(plan, check_cancelled) if link_from_source else None
        if not correction.cold_from_source and correction.cold_k is not None:
            if parse_boolean(self.query("NFIG:CORR:TCOL:SNS?")):
                configure("NFIG:CORR:TCOL:SNS OFF")
            if self.query("NFIG:CORR:TCOL?").strip().upper() != "USER":
                configure("NFIG:CORR:TCOL USER")
            self._nf_set_number("NFIG:CORR:TCOL:USER:VAL", correction.cold_k, configure)
        front = source_temperature if correction.front_from_source else correction.front_k
        rear = source_temperature if correction.rear_from_source else correction.rear_k
        for side, loss, kelvin in (("BEF", correction.front_db, front), ("AFT", correction.rear_db, rear)):
            command = f"NFIG:CORR:LOSS:{side}:MODE"
            mode = self.query(f"{command}?").strip().upper()
            if loss:
                if mode not in {"FIX", "FIXED"}:
                    configure(f"{command} FIX")
                self._nf_set_number(f"NFIG:CORR:LOSS:{side}:VAL", loss, configure)
                self._nf_set_number(f"NFIG:CORR:TEMP:{side}", kelvin, configure)
            elif mode != "OFF":
                configure(f"{command} OFF")
        self._nf_check_error("无法确认 Keysight NF 补偿设置")

    def _nf_save_state(self):
        directory = self.query("MMEM:CDIR?").strip().strip('"')
        if not ntpath.isabs(directory) or any(char in directory for char in '\r\n"'):
            raise InstrumentDriverError("Keysight NF 返回无效的校准文件目录")
        path = ntpath.join(directory, f"TraceBench_NF_{uuid4().hex}.state")
        self._wait_for_scpi_operation(f'MMEM:STOR:STAT "{path}"', "保存 Keysight NF 校准状态", 30)
        self._nf_check_error("保存 Keysight NF 校准状态失败")
        return path

    def _nf_recall_calibration(self, plan, calibration):
        self._active_nf_state_file = None
        resource = self.raw_resource
        timeout = resource.timeout
        try:
            resource.timeout = 30000
            self.write(f'MMEM:LOAD:STAT "{calibration.state_file}"')
            # Recall 会清除 SCPI 缓冲区，完成确认需单独发送。
            if not self.wait_for_operation_complete():
                raise InstrumentDriverError("Keysight NF 未确认校准状态恢复完成")
            self._nf_check_error("恢复 Keysight NF 校准状态失败")
            with self._nf_ascii():
                self._require_nf_calibration(plan, calibration)
        except InstrumentDriverError as exc:
            raise NoiseFigureCalibrationInvalid(f"本振 {plan.lo_hz / 1e6:g} MHz 的校准恢复失败：{exc}") from exc
        finally:
            resource.timeout = timeout
        self._active_nf_state_file = calibration.state_file

    def verify_noise_figure_calibrations(self, calibrations):
        with self._io_lock:
            for plan, calibration in reversed(calibrations):
                self._nf_recall_calibration(plan, calibration)

    def calibrate_noise_figure(self, plan, correction, *, save_state=False):
        if len(plan.rf_hz) > self.noise_figure_max_points:
            raise InstrumentDriverError(f"Keysight NF 频率列表最多支持 {self.noise_figure_max_points} 点")

        configure = self._nf_write_setting
        with self._io_lock:
            self._select_noise_figure()
            self._active_nf_state_file = None
            # 清理上一次操作留下的仪器错误，逐条检查本次校准配置。
            self.clear_status()
            with self._nf_ascii():
                self._nf_check_error("Keysight NF 数据传输格式设置失败 [FORM:DATA]")
                configure("INIT:CONT OFF")
                self._nf_configure_frequencies(plan)
                configure("NFIG:AVER:STAT ON")
                configure(f"NFIG:AVER:COUN {plan.averages}")
                self._nf_apply_correction(plan, correction)
                configure("NFIG:CAL:TYPE USER")
                self._nf_wait("NFIG:CAL:INIT", "Keysight NF 用户校准")
                self._nf_check_error("Keysight NF 用户校准失败")
                configure("NFIG:CAL:STAT ON")
                state = self._nf_calibration_state(plan)
            path = self._nf_save_state() if save_state else None
            self._noise_figure_calibrated = True
            self._active_nf_state_file = path
            return _KeysightNFCalibration(state, path)

    def _require_nf_calibration(self, plan, calibration):
        try:
            state = self._nf_calibration_state(plan)
        except InstrumentDriverError as exc:
            raise NoiseFigureCalibrationInvalid(str(exc)) from exc
        if state != calibration.state:
            raise NoiseFigureCalibrationInvalid("Keysight NF 校准状态或测量设置已变化，请重新校准")

    def measure_noise_figure(self, plan, calibration, *, check_cancelled, correction=None):
        with self._io_lock:
            check_cancelled()
            self._select_noise_figure()
            if calibration.state_file and calibration.state_file != self._active_nf_state_file:
                self._nf_recall_calibration(plan, calibration)
                check_cancelled()
            with self._nf_ascii():
                self.write("INIT:CONT OFF")
                if correction is not None:
                    if correction.front_from_source or correction.rear_from_source:
                        self._require_nf_calibration(plan, calibration)
                    self._nf_apply_correction(plan, correction, check_cancelled)
                self._require_nf_calibration(plan, calibration)
                self._nf_wait("INIT:NFIG", "Keysight NF 噪声系数测量", check_cancelled)
                self._nf_check_error("Keysight NF 噪声系数测量失败")
                self._require_nf_calibration(plan, calibration)
                count = len(plan.rf_hz)
                noise = self._nf_values("FETC:NFIG:ARR:CORR:NFIG?", count)
                gain = self._nf_values("FETC:NFIG:ARR:CORR:GAIN?", count)
                return tuple(zip(noise, gain, strict=True))

    def preset_for_test(self):
        if not self._noise_figure_calibrated:
            self.preset()
            return
        with self._io_lock:
            self.select_spectrum_analyzer()
            self.write("CONF:SAN")
