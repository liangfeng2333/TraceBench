"""RIGOL DP832 三通道直流电源驱动。"""

from typing import Dict, Optional, Tuple

from autotesting.domain.models import TRACK_POWER_CHANNEL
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
    CHANNEL_LIMITS: Dict[int, Tuple[float, float]] = {
        1: (30.0, 3.0),
        2: (30.0, 3.0),
        3: (5.0, 3.0),
    }

    def __init__(
        self,
        resource: VisaResource,
        identity: Optional[InstrumentIdentity] = None,
    ) -> None:
        super().__init__(resource, identity)

    def set_voltage(self, channel: int, voltage_v: float) -> None:
        channel_number = self._validate_channel(channel)
        maximum_voltage, _maximum_current = self.CHANNEL_LIMITS[channel_number]
        voltage = require_range(
            f"DP832 CH{channel_number} 电压(V)", voltage_v, 0.0, maximum_voltage
        )
        self.write(f"SOUR{channel_number}:VOLT {format_number(voltage)}")

    def get_voltage_setpoint(self, channel: int) -> float:
        channel_number = self._validate_channel(channel)
        return self.query_float(f"SOUR{channel_number}:VOLT?")

    def set_current(self, channel: int, current_a: float) -> None:
        channel_number = self._validate_channel(channel)
        _maximum_voltage, maximum_current = self.CHANNEL_LIMITS[channel_number]
        current = require_range(
            f"DP832 CH{channel_number} 电流(A)", current_a, 0.0, maximum_current
        )
        self.write(f"SOUR{channel_number}:CURR {format_number(current)}")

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
        self.write(f"OUTP CH{channel_number},{'ON' if enabled else 'OFF'}")

    def is_output_enabled(self, channel: int) -> bool:
        if channel == TRACK_POWER_CHANNEL:
            with self._io_lock:
                self._require_tracking()
                return self.is_output_enabled(1) or self.is_output_enabled(2)
        channel_number = self._validate_channel(channel)
        return parse_boolean(self.query(f"OUTP? CH{channel_number}"))

    def _tracking_state(self) -> Tuple[bool, bool]:
        return (parse_boolean(self.query("OUTP:TRAC? CH1")),
                parse_boolean(self.query("OUTP:TRAC? CH2")))

    def _require_tracking(self) -> None:
        if not any(self._tracking_state()):
            raise InstrumentDriverError("DP832 当前未启用 CH1/CH2 跟踪")

    def set_power_mode(self, mode: str) -> None:
        if mode not in {"independent", "track"}:
            raise InstrumentDriverError("DP832 支持独立或跟踪模式")
        tracking = mode == "track"
        with self._io_lock:
            requested = (tracking, tracking)
            states = self._tracking_state()
            sync_mode = not tracking or self.query("SYST:TRACKM?").strip().upper() == "SYNC"
            sync_output = tracking and parse_boolean(self.query("SYST:ONOFFS?"))
            if states == requested and sync_mode and not sync_output:
                return
            self.set_output(1, False)
            self.set_output(2, False)
            if tracking and not sync_mode:
                self.write("SYST:TRACKM SYNC")
            if sync_output:
                self.write("SYST:ONOFFS OFF")
            if states != requested:
                for channel in (1, 2):
                    self.write(f"OUTP:TRAC CH{channel},{'ON' if tracking else 'OFF'}")
            if (self._tracking_state() != requested or (tracking and (
                    self.query("SYST:TRACKM?").strip().upper() != "SYNC"
                    or parse_boolean(self.query("SYST:ONOFFS?"))))):
                raise InstrumentDriverError("DP832 未切换到所请求的跟踪状态")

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
        maximum_voltage, _maximum_current = self.CHANNEL_LIMITS[channel_number]
        voltage = require_range(
            f"DP832 CH{channel_number} OVP(V)", voltage_v, 0.01, maximum_voltage * 1.1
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
