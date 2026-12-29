"""Keysight X 系列噪声系数应用（N9069A、N9069C 和 9069EM0E）。"""

import csv
import math
import ntpath
import re
from dataclasses import dataclass, field
from datetime import datetime
from uuid import uuid4

from drivers.instrument_profiles import is_keysight_noise_figure_analyzer
from drivers.noise_figure_scpi import NoiseFigureScpi
from drivers.scpi_instrument import (
    InstrumentDriverError, NoiseFigureCalibrationInvalid, format_number, parse_boolean,
)


@dataclass(frozen=True)
class _KeysightNFState:
    receiver_settings: tuple[str, ...]
    rf_hz: tuple[float, ...]
    project_indices: tuple[int, ...]
    status: str = field(compare=False)


@dataclass(frozen=True)
class _KeysightNFCalibration:
    state: _KeysightNFState
    state_file: str | None
    manual: bool = False
    register: int | None = None
    state_plan: tuple[tuple[float, ...], int] | None = None


class KeysightNoiseFigure(NoiseFigureScpi):
    _noise_figure_calibrated = False
    noise_figure_status = None
    noise_figure_max_points = 501
    _nf_max_sweep_points = 1301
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

    def _nf_check_frequencies(self, plan, *, allow_sweep=False, use_state_plan=False):
        mode = self.query("NFIG:FREQ:MODE?").strip().upper().strip("\"'")
        swept = allow_sweep and mode in {"SWEP", "SWEPT"}
        fixed = use_state_plan and mode in {"FIX", "FIXED"}
        if mode != "LIST" and not (swept or fixed):
            if use_state_plan:
                raise InstrumentDriverError(f"State 的 NF 频率模式无法读取：{mode}")
            raise InstrumentDriverError("Keysight NF 已切出列表频率模式")
        context = self.query("NFIG:MODE:FREQ:CONT?").strip().upper().strip("\"'")
        if context != "RF" and not ((swept or use_state_plan) and context == "IF" and plan.lo_hz):
            raise InstrumentDriverError(f"Keysight NF 频率口径应为 RF，仪器回读 {context}")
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
            if sideband != "USB" and (swept or context == "IF" and not fixed):
                raise InstrumentDriverError("下边带 State 请使用 RF 列表，确保 NF 和增益按项目频点对应")
        offset = plan.lo_hz if context == "IF" else 0
        if swept:
            frequencies, step = self._nf_sweep_frequencies(offset)
            if not use_state_plan:
                return frequencies, self._nf_sweep_indices(plan, frequencies, step)
        elif fixed:
            (frequency,) = self._nf_values("NFIG:FREQ:FIX?", 1)
            if context == "IF":
                frequency = offset + (frequency if self._nf_sideband(plan) == "USB" else -frequency)
            frequencies = (frequency,)
        else:
            frequencies = self._nf_values("NFIG:FREQ:LIST:DATA?", None if use_state_plan else len(plan.rf_hz))
            if offset:
                frequencies = tuple(offset + frequency for frequency in frequencies)

        if use_state_plan:
            if (not all(0 < rf <= 100e9 for rf in frequencies) or len(set(frequencies)) != len(frequencies)
                    or (plan.lo_hz and any(rf == plan.lo_hz or (rf > plan.lo_hz) != (plan.rf_hz[0] > plan.lo_hz)
                                           for rf in frequencies))):
                raise InstrumentDriverError("State 的 RF 频点无效、重复或超出项目边带")
            return frequencies, tuple(range(len(frequencies)))
        for index, (observed, wanted) in enumerate(zip(frequencies, plan.rf_hz, strict=True), start=1):
            if not math.isclose(observed, wanted, abs_tol=1, rel_tol=1e-10):
                raise InstrumentDriverError(
                    f"Keysight NF 的第 {index} 个 RF 频点与项目不一致："
                    f"项目 {wanted / 1e6:.12g} MHz，仪器 {observed / 1e6:.12g} MHz"
                )
        return frequencies, tuple(range(len(frequencies)))

    def _nf_sweep_frequencies(self, offset):
        (start,) = self._nf_values("NFIG:FREQ:STAR?", 1)
        (stop,) = self._nf_values("NFIG:FREQ:STOP?", 1)
        (points,) = self._nf_values("NFIG:SWE:POIN?", 1)
        if not points.is_integer() or not 2 <= points <= self._nf_max_sweep_points or not 0 < start < stop:
            raise InstrumentDriverError("State 扫频的起止频率或点数无效")
        first_rf = start + offset
        step = (stop - start) / (points - 1)
        frequencies = tuple(first_rf + index * step for index in range(int(points)))
        return frequencies, step

    @staticmethod
    def _nf_sweep_indices(plan, frequencies, step):
        indices = tuple(round((wanted - frequencies[0]) / step) for wanted in plan.rf_hz)
        for index, wanted in zip(indices, plan.rf_hz, strict=True):
            if not 0 <= index < len(frequencies) or not math.isclose(frequencies[index], wanted, abs_tol=1, rel_tol=1e-10):
                raise InstrumentDriverError(f"State 扫频未包含项目 RF 频点 {wanted / 1e6:.12g} MHz")
        if len(set(indices)) != len(indices):
            raise InstrumentDriverError("多个项目 RF 频点对应 State 中同一个扫频点")
        return indices

    def _nf_calibration_state(self, plan, *, allow_sweep=False, use_state_plan=False):
        applied = parse_boolean(self.query("NFIG:CAL:STAT?"))
        status = self.query("NFIG:CAL:COND?").strip().upper().strip("\"'")
        if not status:
            raise InstrumentDriverError("Keysight NF 校准状态回读为空")
        if not applied:
            status += " · Apply Cal OFF"
        frequencies, indices = self._nf_check_frequencies(plan, allow_sweep=allow_sweep, use_state_plan=use_state_plan)
        settings = tuple(self.query(command) for command in self._nf_receiver_queries)
        self._nf_check_error("无法确认 Keysight NF 校准设置")
        return _KeysightNFState(settings, frequencies, indices, status)

    def _nf_write_setting(self, command):
        self.write(command)
        self._nf_check_error(f"Keysight NF 配置被仪器拒绝 [{command.split(' ', 1)[0]}]")

    def _nf_check_frequency_setup_errors(self, label):
        maximum = 20
        errors = self.drain_errors(maximum)
        for error in errors:
            code = error.partition(",")[0].strip()
            # 更换本振和频点期间可能出现暂态越界，1147 表示数据不足状态已解除。
            if code.removeprefix("+") not in {"213", "1213", "1147"}:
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

    def _nf_save_state(self, plan):
        directory = self.query("MMEM:CDIR?").strip().strip('"')
        if not ntpath.isabs(directory) or any(char in directory for char in '\r\n"'):
            raise InstrumentDriverError("Keysight NF 返回无效的校准文件目录")
        name = (f"TraceBench_NF_LO{plan.lo_hz / 1e6:g}_RF{plan.rf_hz[0] / 1e6:g}-{plan.rf_hz[-1] / 1e6:g}"
                f"_{len(plan.rf_hz)}P_AVG{plan.averages}_{datetime.now():%Y%m%d_%H%M%S}_{uuid4().hex[:8]}.state")
        path = ntpath.join(directory, name)
        self._wait_for_scpi_operation(f'MMEM:STOR:STAT "{path}"', "保存 Keysight NF 校准状态", 30)
        self._nf_check_error("保存 Keysight NF 校准状态失败")
        return path

    @staticmethod
    def _nf_instrument_path(path):
        drive, tail = ntpath.splitdrive(path)
        if (len(drive) != 2 or not drive[0].isascii() or not drive[0].isalpha() or drive[1] != ":"
                or not tail.startswith(("\\", "/")) or any(ord(char) < 32 or char in '\"*?<>|:' for char in tail)):
            raise InstrumentDriverError("请填写仪器上的完整路径，例如 D:\\NF\\Low.state")
        return ntpath.normpath(path)

    def list_noise_figure_states(self, directory=""):
        with self._io_lock:
            if not directory:
                directory = self.query("MMEM:CDIR?").strip('"')
            directory = self._nf_instrument_path(directory)
            response = self.query(f'MMEM:CAT? "{directory}"')
            self._nf_check_error("无法读取仪器 State 目录")
            try:
                capacity, available, *entries = next(csv.reader([response]))
                int(capacity)
                int(available)
            except (ValueError, csv.Error) as exc:
                raise InstrumentDriverError("仪器返回了无法识别的 State 文件列表") from exc
            files = []
            for entry in entries:
                name, *_ = entry.rsplit(",", 2)
                if name == ntpath.basename(name) and name.casefold().endswith(".state"):
                    files.append(ntpath.join(directory, name))
            return directory, tuple(sorted(files, key=str.casefold))

    def _nf_read_recalled_state(self, plan, path, *, register=None, manual=False, use_state_plan=False):
        resource = self.raw_resource
        timeout = resource.timeout
        try:
            resource.timeout = 30000
            self.invalidate_trace_axes()
            command = f"*RCL {register}" if register is not None else f'MMEM:LOAD:STAT "{path}"'
            self.write(command)
            # Recall 会清除 SCPI 缓冲区，完成确认需单独发送。
            if not self.wait_for_operation_complete():
                raise InstrumentDriverError("Keysight NF 未确认校准状态恢复完成")
            self._nf_check_error("恢复 Keysight NF 校准状态失败")
            if self.query("INST:SEL?").upper().strip("\"'") not in self._nf_modes:
                raise InstrumentDriverError("所选 State 未恢复到 Noise Figure 模式")
            self._nf_write_setting("INIT:CONT OFF")
            with self._nf_ascii():
                return self._nf_calibration_state(plan, allow_sweep=manual, use_state_plan=use_state_plan)
        except InstrumentDriverError as exc:
            raise NoiseFigureCalibrationInvalid(f"本振 {plan.lo_hz / 1e6:g} MHz 的校准恢复失败：{exc}") from exc
        finally:
            resource.timeout = timeout

    def load_noise_figure_state(self, plan, source, *, use_state_plan=False):
        if not self.supports_noise_figure:
            raise InstrumentDriverError("当前频谱仪不支持 Keysight NF State")
        source = source.strip()
        match = re.fullmatch(r"(?:register\s*)?([0-9]+)", source, flags=re.IGNORECASE)
        register = None
        path = None
        if match:
            digits = match[1].lstrip("0")
            if not 1 <= len(digits) <= 3 or not 1 <= int(digits) <= 128:
                raise InstrumentDriverError("State 寄存器编号须为 1～128")
            register = int(digits)
        else:
            path = self._nf_instrument_path(source)
            if not path.casefold().endswith(".state"):
                raise InstrumentDriverError("请选择从 Noise Figure 模式保存的 .state 文件")
        with self._io_lock:
            state = self._nf_read_recalled_state(plan, path, register=register, manual=True, use_state_plan=use_state_plan)
            _, _, average_count, average_enabled, dut_mode = state.receiver_settings
            expected_dut = {"DOWN", "DOWNCONV"} if plan.lo_hz else {"AMPL", "AMPLIFIER"}
            if dut_mode.upper().strip("\"'") not in expected_dut:
                raise NoiseFigureCalibrationInvalid("State 中的 DUT 类型与项目不一致")
            try:
                saved_averages = float(average_count) if parse_boolean(average_enabled) else 1.0
            except ValueError as exc:
                raise NoiseFigureCalibrationInvalid(f"State 平均次数回读无效：{average_count}") from exc
            if not saved_averages.is_integer() or not 1 <= saved_averages <= 32767:
                raise NoiseFigureCalibrationInvalid(f"State 平均次数回读无效：{average_count}")
            if not use_state_plan and saved_averages != plan.averages:
                raise NoiseFigureCalibrationInvalid(f"State 中的平均次数与项目的 {plan.averages} 次不一致")
            self._noise_figure_calibrated = True
            state_plan = (state.rf_hz, int(saved_averages)) if use_state_plan else None
            return _KeysightNFCalibration(state, path, manual=True, register=register, state_plan=state_plan)

    def _nf_recall_calibration(self, plan, calibration):
        state = self._nf_read_recalled_state(plan, calibration.state_file, register=calibration.register,
                                             manual=calibration.manual, use_state_plan=calibration.state_plan is not None)
        if state != calibration.state:
            raise NoiseFigureCalibrationInvalid(f"本振 {plan.lo_hz / 1e6:g} MHz 的 State 校准设置已变化，请重新载入")

        return state.status

    def verify_noise_figure_calibrations(self, calibrations):
        with self._io_lock:
            return {plan: self._nf_recall_calibration(plan, calibration) for plan, calibration in reversed(calibrations)}

    def calibrate_noise_figure(self, plan, correction, *, save_state=False):
        return self._nf_prepare(plan, correction, calibrate=True, save_state=save_state)

    def prepare_uncalibrated_noise_figure(self, plan, correction):
        return self._nf_prepare(plan, correction, calibrate=False, save_state=False)

    def _nf_prepare(self, plan, correction, *, calibrate, save_state):
        if len(plan.rf_hz) > self.noise_figure_max_points:
            raise InstrumentDriverError(f"Keysight NF 频率列表最多支持 {self.noise_figure_max_points} 点")

        configure = self._nf_write_setting
        with self._io_lock:
            self._select_noise_figure()
            # 清理上一次操作留下的仪器错误，逐条检查本次校准配置。
            self.clear_status()
            with self._nf_ascii():
                self._nf_check_error("Keysight NF 数据传输格式设置失败 [FORM:DATA]")
                configure("INIT:CONT OFF")
                self._nf_configure_frequencies(plan)
                configure("NFIG:AVER:STAT ON")
                configure(f"NFIG:AVER:COUN {plan.averages}")
                self._nf_apply_correction(plan, correction)
                if calibrate:
                    configure("NFIG:CAL:TYPE USER")
                    self._nf_wait("NFIG:CAL:INIT", "Keysight NF 用户校准")
                    self._nf_check_error("Keysight NF 用户校准失败")
                configure("NFIG:CAL:STAT ON" if calibrate else "NFIG:CAL:STAT OFF")
                state = self._nf_calibration_state(plan)
                if calibrate and state.status != "CAL":
                    raise InstrumentDriverError(f"Keysight NF 校准未成功（{state.status}），未保存 State")
            path = self._nf_save_state(plan) if save_state else None
            self._noise_figure_calibrated = True
            return _KeysightNFCalibration(state, path)

    def _require_nf_calibration(self, plan, calibration):
        try:
            state = self._nf_calibration_state(plan, allow_sweep=calibration.manual,
                                               use_state_plan=calibration.state_plan is not None)
        except InstrumentDriverError as exc:
            raise NoiseFigureCalibrationInvalid(str(exc)) from exc
        if state != calibration.state:
            raise NoiseFigureCalibrationInvalid("Keysight NF 校准状态或测量设置已变化，请重新校准")

        return state.status

    def measure_noise_figure(self, plan, calibration, *, check_cancelled, correction=None, just_loaded=False):
        with self._io_lock:
            check_cancelled()
            recalled = calibration.state.status if just_loaded else "CAL"
            if not just_loaded and (calibration.manual or calibration.state_file):
                recalled = self._nf_recall_calibration(plan, calibration)
                check_cancelled()
            else:
                self._select_noise_figure()
            with self._nf_ascii():
                self.write("INIT:CONT OFF")
                if correction is not None:
                    if correction.front_from_source or correction.rear_from_source:
                        self._require_nf_calibration(plan, calibration)
                    self._nf_apply_correction(plan, correction, check_cancelled)
                before = self._require_nf_calibration(plan, calibration)
                self._nf_wait("INIT:NFIG", "Keysight NF 噪声系数测量", check_cancelled)
                self._nf_check_error("Keysight NF 噪声系数测量失败")
                after = self._require_nf_calibration(plan, calibration)
                # 扫频中状态变化也保留告警。未应用校准时读取未经接收机修正的数据。
                statuses = (recalled, before, after)
                uncorrected = next((value for value in statuses if value not in {"CAL", "~CAL", "INTERPCAL"}), None)
                self.noise_figure_status = uncorrected or next((value for value in statuses if value != "CAL"), "CAL")
                kind = "UNC" if uncorrected else "CORR"
                count = len(calibration.state.rf_hz)
                noise = self._nf_values(f"FETC:NFIG:ARR:{kind}:NFIG?", count)
                gain = self._nf_values(f"FETC:NFIG:ARR:{kind}:GAIN?", count)
                return tuple((noise[index], gain[index]) for index in calibration.state.project_indices)

    def preset_for_test(self):
        if not self._noise_figure_calibrated:
            self.preset()
            return
        with self._io_lock:
            self.select_spectrum_analyzer()
            self.write("CONF:SAN")
