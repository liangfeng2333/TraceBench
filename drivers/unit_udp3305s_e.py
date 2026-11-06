"""UNI-T UDP3305S-E 三路可编程直流电源驱动。"""

from typing import Dict, Optional, Tuple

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


class UniTUDP3305SE(ScpiInstrument):
    MODEL = "UDP3305S-E"
    # CH4 是固定 5 V USB 输出，不作为可编程通道暴露。
    CHANNEL_LIMITS: Dict[int, Tuple[float, float]] = {
        1: (30.0, 5.0),
        2: (30.0, 5.0),
        3: (6.0, 3.0),
    }

    def __init__(
        self,
        resource: VisaResource,
        identity: Optional[InstrumentIdentity] = None,
    ) -> None:
        super().__init__(resource, identity)

    def select_channel(self, channel: int) -> None:
        channel_number = self._validate_channel(channel)
        self.write(f"INST CH{channel_number}")

    def enter_remote(self) -> None:
        """该型号直接接受 SCPI，不实现 VXI-11 device_remote；保留键盘锁状态。"""

    def return_to_local(self) -> None:
        """该型号无 VXI-11 device_local 操作，不将键盘锁开关冒充 Local。"""

    def set_voltage(self, channel: int, voltage_v: float) -> None:
        channel_number = self._validate_channel(channel)
        maximum_voltage, _maximum_current = self.CHANNEL_LIMITS[channel_number]
        voltage = require_range(
            f"UDP3305S-E CH{channel_number} 电压(V)", voltage_v, 0.0, maximum_voltage
        )
        with self._io_lock:
            self.select_channel(channel_number)
            # 此系列省略 SOURce 的通道编号会固定寻址 CH1，不能依赖 INST。
            self.write(f"SOUR{channel_number}:VOLT {format_number(voltage)}")

    def get_voltage_setpoint(self, channel: int) -> float:
        channel_number = self._validate_channel(channel)
        with self._io_lock:
            self.select_channel(channel_number)
            return self.query_float(f"SOUR{channel_number}:VOLT?")

    def set_current(self, channel: int, current_a: float) -> None:
        channel_number = self._validate_channel(channel)
        _maximum_voltage, maximum_current = self.CHANNEL_LIMITS[channel_number]
        current = require_range(
            f"UDP3305S-E CH{channel_number} 电流(A)", current_a, 0.0, maximum_current
        )
        with self._io_lock:
            self.select_channel(channel_number)
            self.write(f"SOUR{channel_number}:CURR {format_number(current)}")

    def get_current_setpoint(self, channel: int) -> float:
        channel_number = self._validate_channel(channel)
        with self._io_lock:
            self.select_channel(channel_number)
            return self.query_float(f"SOUR{channel_number}:CURR?")

    def configure_channel(self, channel: int, voltage_v: float, current_a: float) -> None:
        """配置电压和限流；为安全起见不会自动打开输出。"""
        with self._io_lock:
            self.set_output(channel, False)
            self.set_voltage(channel, voltage_v)
            self.set_current(channel, current_a)

    def set_output(self, channel: int, enabled: bool) -> None:
        channel_number = self._validate_channel(channel)
        with self._io_lock:
            self.select_channel(channel_number)
            self.write(f"OUTP {'ON' if enabled else 'OFF'}")

    def is_output_enabled(self, channel: int) -> bool:
        channel_number = self._validate_channel(channel)
        with self._io_lock:
            self.select_channel(channel_number)
            return parse_boolean(self.query("OUTP?"))

    def measure_voltage(self, channel: int) -> float:
        return self._channel_query_float(channel, "MEAS:VOLT?")

    def measure_current(self, channel: int) -> float:
        return self._channel_query_float(channel, "MEAS:CURR?")

    def measure_power(self, channel: int) -> float:
        channel_number = self._validate_channel(channel)
        if channel_number == 3:
            # UDP3000S 编程手册只为 CH1/CH2 声明 MEAS:POWE?，CH3 用实测 V×I。
            return self.measure_voltage(channel_number) * self.measure_current(channel_number)
        return self._channel_query_float(channel_number, "MEAS:POWE?")

    def measure_all(self, channel: int) -> PowerMeasurement:
        channel_number = self._validate_channel(channel)
        with self._io_lock:
            self.select_channel(channel_number)
            voltage = self.query_float("MEAS:VOLT?")
            current = self.query_float("MEAS:CURR?")
            power = (
                self.query_float("MEAS:POWE?")
                if channel_number in {1, 2}
                else voltage * current
            )
        return PowerMeasurement(voltage, current, power)

    def set_over_voltage_protection(
        self, channel: int, voltage_v: float, enabled: bool = True
    ) -> None:
        channel_number = self._validate_channel(channel)
        maximum_voltage, _maximum_current = self.CHANNEL_LIMITS[channel_number]
        voltage = require_range(
            f"UDP3305S-E CH{channel_number} OVP(V)", voltage_v, 0.01, maximum_voltage
        )
        with self._io_lock:
            self.select_channel(channel_number)
            self.write(f"OVP:SET CH{channel_number},{format_number(voltage)}")
            self.write(f"OVP:STAT {'ON' if enabled else 'OFF'}")

    def set_over_current_protection(
        self, channel: int, current_a: float, enabled: bool = True
    ) -> None:
        channel_number = self._validate_channel(channel)
        _maximum_voltage, maximum_current = self.CHANNEL_LIMITS[channel_number]
        current = require_range(
            f"UDP3305S-E CH{channel_number} OCP(A)", current_a, 0.001, maximum_current
        )
        with self._io_lock:
            self.select_channel(channel_number)
            self.write(f"OCP:SET CH{channel_number},{format_number(current)}")
            self.write(f"OCP:STAT {'ON' if enabled else 'OFF'}")

    def _channel_query_float(self, channel: int, command: str) -> float:
        channel_number = self._validate_channel(channel)
        with self._io_lock:
            self.select_channel(channel_number)
            return self.query_float(command)

    @classmethod
    def _validate_channel(cls, channel: int) -> int:
        channel_number = int(channel)
        if channel_number not in cls.CHANNEL_LIMITS:
            raise InstrumentDriverError(
                f"UDP3305S-E 可编程通道必须是 1、2 或 3: {channel}"
            )
        return channel_number
