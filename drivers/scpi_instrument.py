"""PyVISA SCPI 仪器驱动的公共基础设施。"""

import math
import threading
from dataclasses import dataclass
from typing import List, Optional, Sequence

from drivers.pyvisa_connector import VisaResource


class InstrumentDriverError(RuntimeError):
    """仪器身份、参数或 SCPI 通信错误。"""


@dataclass(frozen=True)
class InstrumentIdentity:
    manufacturer: str
    model: str
    serial_number: str = ""
    firmware_version: str = ""
    raw: str = ""

    @classmethod
    def parse(cls, response: str) -> "InstrumentIdentity":
        raw = str(response).strip()
        fields = [field.strip() for field in raw.split(",")]
        if len(fields) < 2 or not fields[0] or not fields[1]:
            raise InstrumentDriverError(f"无法解析仪器 *IDN? 响应: {raw or '<空>'}")
        fields.extend([""] * (4 - len(fields)))
        return cls(fields[0], fields[1], fields[2], fields[3], raw)


@dataclass(frozen=True)
class PowerMeasurement:
    voltage_v: float
    current_a: float
    power_w: float


@dataclass(frozen=True)
class SpectrumMarker:
    frequency_hz: float
    amplitude_dbm: float


def format_number(value: float) -> str:
    numeric_value = float(value)
    if not math.isfinite(numeric_value):
        raise InstrumentDriverError(f"仪器参数必须是有限数值: {value}")
    return format(numeric_value, ".12g")


def require_range(name: str, value: float, minimum: float, maximum: float) -> float:
    numeric_value = float(value)
    if not math.isfinite(numeric_value) or not minimum <= numeric_value <= maximum:
        raise InstrumentDriverError(
            f"{name}超出允许范围 {minimum}～{maximum}: {value}"
        )
    return numeric_value


def parse_boolean(response: str) -> bool:
    value = str(response).strip().upper()
    if value in {"1", "ON", "TRUE"}:
        return True
    if value in {"0", "OFF", "FALSE"}:
        return False
    raise InstrumentDriverError(f"无法解析仪器布尔响应: {response}")


def parse_float_list(response: str) -> List[float]:
    try:
        return [float(value.strip()) for value in str(response).strip().split(",") if value.strip()]
    except ValueError as exc:
        raise InstrumentDriverError(f"无法解析仪器数值响应: {response}") from exc


class ScpiInstrument:
    """序列化 VISA I/O，并提供所有型号通用的 IEEE 488.2/SCPI 操作。"""

    MODEL = "SCPI"

    def __init__(
        self,
        resource: VisaResource,
        identity: Optional[InstrumentIdentity] = None,
    ) -> None:
        self._resource = resource
        self._io_lock = threading.RLock()
        self._identity = identity

    @property
    def identity(self) -> InstrumentIdentity:
        if self._identity is None:
            self._identity = InstrumentIdentity.parse(self.query("*IDN?"))
        return self._identity

    @property
    def resource_name(self) -> str:
        return str(getattr(self._resource, "resource_name", ""))

    @property
    def raw_resource(self) -> VisaResource:
        """高级命令尚未封装时，可通过此属性访问原始 PyVISA 资源。"""
        return self._resource

    def write(self, command: str):
        with self._io_lock:
            try:
                return self._resource.write(command)
            except Exception as exc:
                raise InstrumentDriverError(
                    f"{self.MODEL} 写入 SCPI 指令失败 [{command}]: {exc}"
                ) from exc

    def read(self) -> str:
        with self._io_lock:
            try:
                return str(self._resource.read()).strip()
            except Exception as exc:
                raise InstrumentDriverError(f"{self.MODEL} 读取响应失败: {exc}") from exc

    def query(self, command: str) -> str:
        with self._io_lock:
            try:
                return str(self._resource.query(command)).strip()
            except Exception as exc:
                raise InstrumentDriverError(
                    f"{self.MODEL} 查询 SCPI 指令失败 [{command}]: {exc}"
                ) from exc

    def query_float(self, command: str) -> float:
        response = self.query(command)
        try:
            return float(response)
        except ValueError as exc:
            raise InstrumentDriverError(
                f"{self.MODEL} 返回的不是数值 [{command}]: {response}"
            ) from exc

    def query_values(self, command: str) -> List[float]:
        return parse_float_list(self.query(command))

    def reset(self) -> None:
        self.write("*RST")

    def clear_status(self) -> None:
        self.write("*CLS")

    def wait_for_operation_complete(self) -> bool:
        return parse_boolean(self.query("*OPC?"))

    def system_error(self) -> str:
        return self.query("SYST:ERR?")

    def drain_errors(self, maximum: int = 20) -> Sequence[str]:
        errors = []
        for _index in range(maximum):
            response = self.system_error()
            if response.lstrip().startswith(("0", "+0")):
                break
            errors.append(response)
        return tuple(errors)

    def get_auto_calibration_mode(self) -> Optional[str]:
        """无自动校准控制协议的型号返回 None，不发送探测指令。"""
        return None

    def return_to_local(self) -> None:
        """通过 VISA 恢复本地面板，不关闭会话或改变输出。"""
        from pyvisa.constants import RENLineOperation
        self._control_remote_state(RENLineOperation.deassert_gtl, "恢复 Local")

    def enter_remote(self) -> None:
        """Local 之后再次测试时重新启用远程控制。"""
        from pyvisa.constants import RENLineOperation
        self._control_remote_state(RENLineOperation.asrt_address, "进入远程控制")

    def _control_remote_state(self, mode, operation: str) -> None:
        with self._io_lock:
            control = getattr(self._resource, "control_ren", None)
            if not callable(control):
                raise InstrumentDriverError(f"{self.MODEL} 当前 VISA 会话不支持{operation}")
            try:
                control(mode)
            except Exception as exc:
                raise InstrumentDriverError(f"{self.MODEL} {operation}失败: {exc}") from exc

    def close(self) -> None:
        with self._io_lock:
            try:
                self._resource.close()
            except Exception as exc:
                raise InstrumentDriverError(f"关闭 {self.MODEL} VISA 会话失败: {exc}") from exc
