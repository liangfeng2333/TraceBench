"""UNI-T UDP3305S-E 三路可编程直流电源驱动。"""

import time
from typing import Dict, Optional, Tuple

from autotesting.domain.models import PARALLEL_POWER_CHANNEL, PARALLEL_POWER_LIMITS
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
        1: (33.0, 5.0),
        2: (33.0, 5.0),
        3: (6.0, 3.0),
    }
    _OVP_VOLTAGE_LIMITS = {1: 30.0, 2: 30.0, 3: 6.0}

    def __init__(
        self,
        resource: VisaResource,
        identity: Optional[InstrumentIdentity] = None,
    ) -> None:
        super().__init__(resource, identity)

    def select_channel(self, channel: int) -> None:
        channel_number = self._validate_channel(channel)
        self.write(f"INST CH{channel_number}")

    def _work_mode(self) -> str:
        return self.query("SOUR:MODE?").strip().upper()

    def get_power_mode(self) -> str:
        mode = self._work_mode()
        try:
            return {"NORMAL": "independent", "SER": "series", "PARA": "parallel"}[mode]
        except KeyError as exc:
            raise InstrumentDriverError(f"无法识别 UDP3305S-E 当前模式: {mode}") from exc

    def set_power_mode(self, mode: str, *, preserve_outputs: bool = False) -> None:
        if mode not in {"independent", "parallel"}:
            raise InstrumentDriverError("UDP3305S-E 支持独立或 PARA 模式配置")
        target = "PARA" if mode == "parallel" else "NORMAL"
        with self._io_lock:
            current = self._work_mode()
            if current == target:
                return
            if current not in {"NORMAL", "SER", "PARA"}:
                raise InstrumentDriverError(f"无法识别 UDP3305S-E 当前模式: {current}")
            for channel in (("CH1", "CH2") if current == "NORMAL" else (current,)):
                if preserve_outputs:
                    if parse_boolean(self.query(f"OUTP? {channel}")):
                        raise InstrumentDriverError(
                            f"{channel} 正在供电，已保持输出。请核对接线并关闭输出后再切换到 {target}"
                        )
                else:
                    self.write(f"OUTP {channel},OFF")
            self.write(f"SOUR:MODE {target}")
            time.sleep(0.5)
            actual = self._work_mode()
            if actual != target:
                raise InstrumentDriverError(f"UDP3305S-E 未切换到 {target} 模式，SOUR:MODE? 返回 {actual!r}")

    def shutdown_outputs(self) -> None:
        with self._io_lock:
            self.write("OUTP ALL,OFF")

    def enter_remote(self) -> None:
        """该型号直接接受 SCPI，不实现 VXI-11 device_remote；保留键盘锁状态。"""

    def return_to_local(self) -> None:
        """该型号无 VXI-11 device_local 操作，不将键盘锁开关冒充 Local。"""

    def set_voltage(self, channel: int, voltage_v: float) -> None:
        if channel == PARALLEL_POWER_CHANNEL:
            voltage = require_range("UDP3305S-E PARA 电压(V)", voltage_v, 0.0, PARALLEL_POWER_LIMITS[0])
            self._write_parallel(f"SOUR6:VOLT {format_number(voltage)}")
            return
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
        if channel == PARALLEL_POWER_CHANNEL:
            return self._query_parallel("SOUR6:VOLT?", numeric=True)
        channel_number = self._validate_channel(channel)
        with self._io_lock:
            self.select_channel(channel_number)
            return self.query_float(f"SOUR{channel_number}:VOLT?")

    def set_current(self, channel: int, current_a: float) -> None:
        if channel == PARALLEL_POWER_CHANNEL:
            current = require_range("UDP3305S-E PARA 电流(A)", current_a, 0.0, PARALLEL_POWER_LIMITS[1])
            self._write_parallel(f"SOUR6:CURR {format_number(current)}")
            return
        channel_number = self._validate_channel(channel)
        _maximum_voltage, maximum_current = self.CHANNEL_LIMITS[channel_number]
        current = require_range(
            f"UDP3305S-E CH{channel_number} 电流(A)", current_a, 0.0, maximum_current
        )
        with self._io_lock:
            self.select_channel(channel_number)
            self.write(f"SOUR{channel_number}:CURR {format_number(current)}")

    def get_current_setpoint(self, channel: int) -> float:
        if channel == PARALLEL_POWER_CHANNEL:
            return self._query_parallel("SOUR6:CURR?", numeric=True)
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
        if channel == PARALLEL_POWER_CHANNEL:
            self._write_parallel(f"OUTP PARA,{'ON' if enabled else 'OFF'}")
            return
        channel_number = self._validate_channel(channel)
        with self._io_lock:
            # CH1/CH2 cannot be selected in PARA mode. An unaddressed OUTP could
            # otherwise act on the previously selected PARA output.
            self.write(f"OUTP CH{channel_number},{'ON' if enabled else 'OFF'}")

    def is_output_enabled(self, channel: int) -> bool:
        if channel == PARALLEL_POWER_CHANNEL:
            return parse_boolean(self._query_parallel("OUTP? PARA"))
        channel_number = self._validate_channel(channel)
        return parse_boolean(self.query(f"OUTP? CH{channel_number}"))

    def measure_voltage(self, channel: int) -> float:
        if channel == PARALLEL_POWER_CHANNEL:
            return self._query_parallel("MEAS:VOLT? PARA", numeric=True)
        return self._channel_query_float(channel, "MEAS:VOLT?")

    def measure_current(self, channel: int) -> float:
        if channel == PARALLEL_POWER_CHANNEL:
            return self._query_parallel("MEAS:CURR? PARA", numeric=True)
        return self._channel_query_float(channel, "MEAS:CURR?")

    def measure_power(self, channel: int) -> float:
        if channel == PARALLEL_POWER_CHANNEL:
            return self._query_parallel("MEAS:POWE? PARA", numeric=True)
        channel_number = self._validate_channel(channel)
        if channel_number == 3:
            # UDP3000S 编程手册只为 CH1/CH2 声明 MEAS:POWE?，CH3 用实测 V×I。
            return self.measure_voltage(channel_number) * self.measure_current(channel_number)
        return self._channel_query_float(channel_number, "MEAS:POWE?")

    def _query_parallel(self, command: str, *, numeric: bool = False):
        with self._io_lock:
            self._require_parallel()
            return self.query_float(command) if numeric else self.query(command)

    def _write_parallel(self, command: str) -> None:
        with self._io_lock:
            self._require_parallel()
            self.write(command)

    def _require_parallel(self) -> None:
        if self._work_mode() != "PARA":
            raise InstrumentDriverError("电源当前未处于 CH1+CH2 的 PARA 模式")

    def measure_all(self, channel: int) -> PowerMeasurement:
        if channel == PARALLEL_POWER_CHANNEL:
            with self._io_lock:
                self._require_parallel()
                values = self.query_values("MEAS:ALL? PARA")
                if len(values) != 3:
                    raise InstrumentDriverError(f"UDP3305S-E PARA 测量字段数量错误: {values}")
                return PowerMeasurement(*values)
        channel_number = self._validate_channel(channel)
        with self._io_lock:
            voltage = self.measure_voltage(channel_number)
            current = self.measure_current(channel_number)
            power = (
                self.measure_power(channel_number)
                if channel_number in {1, 2}
                else voltage * current
            )
        return PowerMeasurement(voltage, current, power)

    def set_over_voltage_protection(
        self, channel: int, voltage_v: float, enabled: bool = True
    ) -> None:
        channel_number = self._validate_channel(channel)
        voltage = require_range(
            f"UDP3305S-E CH{channel_number} OVP(V)", voltage_v, 0.01, self._OVP_VOLTAGE_LIMITS[channel_number]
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
        return self.query_float(f"{command} CH{channel_number}")

    @classmethod
    def _validate_channel(cls, channel: int) -> int:
        channel_number = int(channel)
        if channel_number not in cls.CHANNEL_LIMITS:
            raise InstrumentDriverError(
                f"UDP3305S-E 可编程通道必须是 1、2 或 3: {channel}"
            )
        return channel_number
