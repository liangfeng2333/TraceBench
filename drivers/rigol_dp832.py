"""RIGOL DP832 三通道直流电源驱动。"""

from typing import Optional

from autotesting.domain.models import DP832_CHANNEL_LIMITS, TRACK_POWER_CHANNEL
from drivers.pyvisa_connector import VisaResource
from drivers.scpi_instrument import (
    InstrumentDriverError,
    InstrumentIdentity,
    PowerMeasurement,
    ScpiInstrument,
    format_number,
    parse_boolean,
    require_range,
)


class RigolDP832(ScpiInstrument):
    MODEL = "DP832"
    CHANNEL_LIMITS = DP832_CHANNEL_LIMITS
    _OVP_VOLTAGE_LIMITS = {1: 33.0, 2: 33.0, 3: 5.5}

    def __init__(
        self,
        resource: VisaResource,
        identity: Optional[InstrumentIdentity] = None,
    ) -> None:
        super().__init__(resource, identity)
        self._tracking: Optional[bool] = None

    def write(self, command: str):
        # 原始 SCPI、复位及远程/本地交接均可能改变跟踪状态。
        with self._io_lock:
            self._tracking = None
            return super().write(command)

    def enter_remote(self) -> None:
        # DP832 的 VXI-11 device_remote/device_local 可能返回 8（不支持）。
        self.write(":SYSTem:REMote")

    def return_to_local(self) -> None:
        # 归还面板后不再查询错误队列，避免重新进入远控。
        self.write(":SYSTem:LOCal")

    def _check_errors(self, context: str) -> None:
        try:
            errors = self.drain_errors()
        except InstrumentDriverError as exc:
            raise InstrumentDriverError(f"DP832 {context}，读取错误队列失败: {exc}") from exc
        if errors:
            raise InstrumentDriverError(f"DP832 {context}，SYST:ERR? 返回 {', '.join(errors)}")

    def _write_checked(self, command: str) -> None:
        with self._io_lock:
            super().write(command)
            self._check_errors(f"执行 [{command}] 后")

    def set_voltage(self, channel: int, voltage_v: float) -> None:
        channel_number = self._validate_channel(channel)
        maximum_voltage, _maximum_current = self.CHANNEL_LIMITS[channel_number]
        voltage = require_range(
            f"DP832 CH{channel_number} 电压(V)", voltage_v, 0.0, maximum_voltage
        )
        with self._io_lock:
            self._write_checked(f"SOUR{channel_number}:VOLT {format_number(voltage)}")
            if self._tracking and channel_number in (1, 2):
                first = self.get_voltage_setpoint(1)
                second = self.get_voltage_setpoint(2)
                if first != second or abs(first - voltage) > 0.001:
                    self._tracking = None
                    raise InstrumentDriverError(
                        f"DP832 跟踪设定值不符，目标 {voltage:g} V，CH1 {first:g} V，CH2 {second:g} V"
                    )

    def get_voltage_setpoint(self, channel: int) -> float:
        channel_number = self._validate_channel(channel)
        return self.query_float(f"SOUR{channel_number}:VOLT?")

    def set_current(self, channel: int, current_a: float) -> None:
        channel_number = self._validate_channel(channel)
        _maximum_voltage, maximum_current = self.CHANNEL_LIMITS[channel_number]
        current = require_range(
            f"DP832 CH{channel_number} 电流(A)", current_a, 0.0, maximum_current
        )
        self._write_checked(f"SOUR{channel_number}:CURR {format_number(current)}")

    def get_current_setpoint(self, channel: int) -> float:
        channel_number = self._validate_channel(channel)
        return self.query_float(f"SOUR{channel_number}:CURR?")

    def configure_channel(self, channel: int, voltage_v: float, current_a: float) -> None:
        """配置电压和限流；为安全起见不会自动打开输出。"""
        with self._io_lock:
            self.set_output(channel, False)
            self.set_voltage(channel, voltage_v)
            self.set_current(channel, current_a)

    def set_output(self, channel: int, enabled: bool) -> None:
        channel_number = self._validate_channel(channel)
        self._write_checked(f"OUTP CH{channel_number},{'ON' if enabled else 'OFF'}")

    def is_output_enabled(self, channel: int) -> bool:
        if channel == TRACK_POWER_CHANNEL:
            with self._io_lock:
                self._require_tracking()
                return self.is_output_enabled(1) or self.is_output_enabled(2)
        channel_number = self._validate_channel(channel)
        return parse_boolean(self.query(f"OUTP? CH{channel_number}"))

    def _require_tracking(self) -> None:
        if not self._tracking:
            raise InstrumentDriverError("DP832 本次远控尚未确认跟踪，请先设置同步跟踪模式")

    def set_power_mode(self, mode: str) -> None:
        if mode not in {"independent", "track"}:
            raise InstrumentDriverError("DP832 支持独立或跟踪模式")
        tracking = mode == "track"
        with self._io_lock:
            self._check_errors("切换模式前已有仪器错误")
            # 固件 00.01.14 的 OUTP:TRAC? 超时并产生 -410。仅复用本次远控成功写入的状态。
            sync_mode = not tracking or self.query("SYST:TRACKM?").strip().upper() == "SYNC"
            sync_output = tracking and parse_boolean(self.query("SYST:ONOFFS?"))
            if self._tracking is tracking and sync_mode and not sync_output:
                return
            self._tracking = None
            self.set_output(1, False)
            self.set_output(2, False)
            if tracking and not sync_mode:
                self._write_checked("SYST:TRACKM SYNC")
            if sync_output:
                self._write_checked("SYST:ONOFFS OFF")
            for channel in (1, 2):
                self._write_checked(f"OUTP:TRAC CH{channel},{'ON' if tracking else 'OFF'}")
            if tracking:
                mode_reply = self.query("SYST:TRACKM?")
                if mode_reply.strip().upper() != "SYNC":
                    raise InstrumentDriverError(f"DP832 SYST:TRACKM? 返回 {mode_reply!r}，预期 SYNC")
                output_reply = self.query("SYST:ONOFFS?")
                if parse_boolean(output_reply):
                    raise InstrumentDriverError(f"DP832 SYST:ONOFFS? 返回 {output_reply!r}，预期 OFF")
            self._tracking = tracking

    def measure_voltage(self, channel: int) -> float:
        channel_number = self._validate_channel(channel)
        return self.query_float(f"MEAS:VOLT? CH{channel_number}")

    def measure_current(self, channel: int) -> float:
        channel_number = self._validate_channel(channel)
        return self.query_float(f"MEAS:CURR? CH{channel_number}")

    def measure_power(self, channel: int) -> float:
        if channel == TRACK_POWER_CHANNEL:
            with self._io_lock:
                self._require_tracking()
                return self.measure_power(1) + self.measure_power(2)
        channel_number = self._validate_channel(channel)
        return self.query_float(f"MEAS:POWE? CH{channel_number}")

    def measure_all(self, channel: int) -> PowerMeasurement:
        channel_number = self._validate_channel(channel)
        values = self.query_values(f"MEAS:ALL? CH{channel_number}")
        if len(values) != 3:
            raise InstrumentDriverError(f"DP832 MEAS:ALL? 返回字段数量错误: {values}")
        return PowerMeasurement(values[0], values[1], values[2])

    def set_over_voltage_protection(
        self, channel: int, voltage_v: float, enabled: bool = True
    ) -> None:
        channel_number = self._validate_channel(channel)
        voltage = require_range(
            f"DP832 CH{channel_number} OVP(V)", voltage_v, 0.01, self._OVP_VOLTAGE_LIMITS[channel_number]
        )
        with self._io_lock:
            self.write(f"SOUR{channel_number}:VOLT:PROT {format_number(voltage)}")
            self.write(f"SOUR{channel_number}:VOLT:PROT:STAT {'ON' if enabled else 'OFF'}")

    def set_over_current_protection(
        self, channel: int, current_a: float, enabled: bool = True
    ) -> None:
        channel_number = self._validate_channel(channel)
        _maximum_voltage, maximum_current = self.CHANNEL_LIMITS[channel_number]
        current = require_range(
            f"DP832 CH{channel_number} OCP(A)", current_a, 0.001, maximum_current * 1.1
        )
        with self._io_lock:
            self.write(f"SOUR{channel_number}:CURR:PROT {format_number(current)}")
            self.write(f"SOUR{channel_number}:CURR:PROT:STAT {'ON' if enabled else 'OFF'}")

    @classmethod
    def _validate_channel(cls, channel: int) -> int:
        channel_number = int(channel)
        if channel_number not in cls.CHANNEL_LIMITS:
            raise InstrumentDriverError(f"DP832 通道必须是 1、2 或 3: {channel}")
        return channel_number
