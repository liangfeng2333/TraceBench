"""Agilent E8251A PSG 模拟信号源驱动。"""

from typing import Optional

from drivers.pyvisa_connector import VisaResource
from drivers.scpi_instrument import (
    InstrumentDriverError,
    InstrumentIdentity,
    ScpiInstrument,
    format_number,
    parse_boolean,
    require_range,
)


class AgilentE8251A(ScpiInstrument):
    MODEL = "E8251A"

    def __init__(
        self,
        resource: VisaResource,
        identity: Optional[InstrumentIdentity] = None,
    ) -> None:
        super().__init__(resource, identity)
        self._sweep_active = False

    def preset(self) -> None:
        """恢复信号源预置状态，与原 Delphi 程序的 ``SYST:PRES`` 一致。"""
        self.write("SYST:PRES")
        self._sweep_active = False

    def set_frequency_hz(self, frequency_hz: float) -> None:
        frequency = require_range("E8251A 频率(Hz)", frequency_hz, 250000.0, 20000000000.0)
        with self._io_lock:
            if self._sweep_active:
                self.write("ABOR")
                self.write("INIT:CONT OFF")
                self.write("SOUR:FREQ:MODE CW")
                self._sweep_active = False
            self.write(f"SOUR:FREQ:CW {format_number(frequency)} HZ")

    def get_frequency_hz(self) -> float:
        return self.query_float("SOUR:FREQ:CW?")

    def set_power_dbm(self, power_dbm: float) -> None:
        power = require_range("E8251A 功率(dBm)", power_dbm, -136.0, 30.0)
        self.write(f"SOUR:POW:LEV:IMM:AMPL {format_number(power)} DBM")

    def get_power_dbm(self) -> float:
        return self.query_float("SOUR:POW:LEV:IMM:AMPL?")

    def set_output(self, enabled: bool) -> None:
        self.write(f"OUTP:STAT {'ON' if enabled else 'OFF'}")

    def set_modulation_output(self, enabled: bool) -> None:
        self.write(f"OUTP:MOD {'ON' if enabled else 'OFF'}")

    def is_output_enabled(self) -> bool:
        return parse_boolean(self.query("OUTP:STAT?"))

    def configure_cw(self, frequency_hz: float, power_dbm: float) -> None:
        """配置连续波频率和功率；为安全起见不会自动打开 RF 输出。"""
        with self._io_lock:
            self.set_output(False)
            self.set_frequency_hz(frequency_hz)
            self.set_power_dbm(power_dbm)

    def configure_multitone_arb(self, spacing_hz: float, tone_count: int = 2) -> None:
        """启用内部 ARB 多音，供 Delphi 测法中的单信号源双音测试使用。"""
        spacing = require_range("E8251A 多音间隔(Hz)", spacing_hz, 1.0, 1_000_000_000.0)
        tones = int(tone_count)
        if tones != tone_count or not 2 <= tones <= 64:
            raise InstrumentDriverError(f"E8251A 多音数量必须是 2～64 的整数: {tone_count}")
        with self._io_lock:
            self.set_modulation_output(True)
            self.write("SOUR:RAD:MTON:ARB ON")
            self.write(
                "SOUR:RAD:MTON:ARB:SETUP:TABLE:FSP "
                f"{format_number(spacing)} HZ"
            )
            self.write(f"SOUR:RAD:MTON:ARB:SETUP:TABLE:NTONES {tones}")

    def configure_frequency_sweep(self, start_hz, stop_hz, power_dbm, points=101, dwell_seconds=0.01,
                                  *, spacing="LIN", continuous=True, start_immediately=True):
        """配置 PSG 内部步进扫频，不改变 RF 输出开关。"""
        from drivers.spectrum_analysis import integer_parameter

        start = require_range("E8251A 扫频起点(Hz)", start_hz, 250000, 20e9)
        stop = require_range("E8251A 扫频终点(Hz)", stop_hz, 250000, 20e9)
        power = require_range("E8251A 扫频功率(dBm)", power_dbm, -136, 30)
        points = integer_parameter("E8251A 扫频点数", points, 2, 1601)
        dwell = require_range("E8251A 每点驻留时间(s)", dwell_seconds, 0.001, 60)
        if start >= stop or spacing not in {"LIN", "LOG"}:
            raise InstrumentDriverError("扫频起始频率必须小于终止频率，间隔必须为 LIN 或 LOG")
        if not abs(dwell * 1000 - round(dwell * 1000)) <= 1e-7:
            raise InstrumentDriverError("驻留时间必须按 0.001 秒步进设置")
        with self._io_lock:
            # 即便配置中途失败，下次设频也必须显式恢复定频模式。
            self._sweep_active = True
            self.write("ABOR")
            self.write("INIT:CONT OFF")
            self.write("SOUR:FREQ:MODE CW")
            self.write("SOUR:POW:MODE FIX")
            self.write("SOUR:LIST:TYPE STEP")
            self.write("SOUR:LIST:MODE AUTO")
            self.write(f"SOUR:FREQ:STAR {format_number(start)} HZ")
            self.write(f"SOUR:FREQ:STOP {format_number(stop)} HZ")
            self.set_power_dbm(power)
            self.write(f"SOUR:SWE:POIN {points}")
            self.write(f"SOUR:SWE:DWEL {format_number(dwell)} S")
            self.write(f"SOUR:SWE:SPAC {spacing}")
            self.write("SOUR:LIST:TRIG:SOUR IMM")
            self.write("TRIG:SOUR IMM")
            self.write("SOUR:FREQ:MODE LIST")
            # 未要求启动时保持已配置且停止的状态，避免连续开关直接发起扫描。
            if start_immediately:
                self.write(f"INIT:CONT {'ON' if continuous else 'OFF'}")
                self.write("INIT:IMM")
