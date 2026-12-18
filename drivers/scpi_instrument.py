"""PyVISA SCPI 仪器驱动的公共基础设施。"""

import math
import threading
import time
from dataclasses import dataclass
from typing import Callable, List, Optional, Sequence

from drivers.pyvisa_connector import VisaResource


class InstrumentDriverError(RuntimeError):
    """仪器身份、参数或 SCPI 通信错误。"""


class ScpiOperationStatusError(InstrumentDriverError):
    """仪器在等待操作完成时报告了 ESR 错误。"""

    def __init__(self, label: str, status: int, system_error: str = "") -> None:
        self.status = status
        self.system_error_code = system_error.partition(",")[0].strip().removeprefix("+")
        detail = f"{label}失败（ESR={status}），仪器报告错误"
        if self.system_error_code and self.system_error_code != "0":
            detail += f"（SYST:ERR? {system_error}）"
        super().__init__(detail)


class NoiseFigureCalibrationInvalid(InstrumentDriverError):
    """当前接收链路的噪声系数校准已失效。"""


class PhaseNoiseDataNotReady(InstrumentDriverError):
    """仪器确认了查询，但相噪迹线暂未给出有效读数。"""


class SpectrumMarkerDataNotReady(InstrumentDriverError):
    """仪器响应了频谱标记查询，但读数不可用。"""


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
        return self._parse_float_response(command, response)

    def _parse_float_response(self, command: str, response: str) -> float:
        try:
            return float(response)
        except ValueError as exc:
            raise InstrumentDriverError(
                f"{self.MODEL} 返回的不是数值 [{command}]: {response}"
            ) from exc

    def _query_spectrum_marker(self, prefix: str) -> SpectrumMarker:
        values = []
        for axis, label in (("X", "频率"), ("Y", "电平")):
            command = f"{prefix}:{axis}?"
            response = self.query(command)
            value = self._parse_float_response(command, response)
            # 未就绪的迹线可能返回 9.91E37 等超范围占位值。
            if not math.isfinite(value) or abs(value) > 1e15:
                model = self._identity.model if self._identity is not None else self.MODEL
                raise SpectrumMarkerDataNotReady(
                    f"{model} 频谱标记{label}读数无效 [{command}]: {response!r}"
                )
            values.append(value)
        return SpectrumMarker(*values)

    def query_values(self, command: str) -> List[float]:
        return parse_float_list(self.query(command))

    def reset(self) -> None:
        self.write("*RST")

    def clear_status(self) -> None:
        self.write("*CLS")

    def wait_for_operation_complete(self) -> bool:
        return parse_boolean(self.query("*OPC?"))

    def _wait_for_scpi_operation(
        self, command: str, label: str, timeout_seconds: float,
        check_cancelled: Optional[Callable[[], None]] = None, *, read_system_error: bool = False,
    ) -> None:
        timeout = require_range(f"{label}超时(s)", timeout_seconds, 0.001, 3600.0)
        with self._io_lock:
            deadline = time.monotonic() + timeout
            previous_timeout = self._resource.timeout

            def check_remaining():
                if check_cancelled is not None:
                    check_cancelled()
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise InstrumentDriverError(f"{label}超时（{timeout:g} s），未收到仪器完成确认")
                self._resource.timeout = max(1, math.floor(remaining * 1000))
                return remaining

            def event_status():
                check_remaining()
                response = self.query("*ESR?")
                check_remaining()
                try:
                    status = int(response)
                except ValueError as exc:
                    raise InstrumentDriverError(f"{label}状态响应异常: {response}") from exc
                if not 0 <= status <= 255:
                    raise InstrumentDriverError(f"{label}状态响应异常: {response}")
                return status

            try:
                # ESR 为读后清零：先清掉上一次的 OPC，再等待本次操作的完成事件。
                # 使用 *OPC 而非阻塞的 *OPC?，避免超时后留下迟到的完成响应。
                event_status()
                check_remaining()
                self.write(f"{command};*OPC")
                while True:
                    status = event_status()
                    if status & 0x3C:
                        system_error = ""
                        if read_system_error and status & 1:
                            try:
                                check_remaining()
                                system_error = self.system_error()
                            except InstrumentDriverError:
                                # 诊断查询失败时保留原始 ESR。
                                pass
                        raise ScpiOperationStatusError(label, status, system_error)
                    if status & 1:
                        return
                    time.sleep(min(0.05, check_remaining()))
            except InstrumentDriverError as exc:
                cause = exc.__cause__
                if isinstance(cause, TimeoutError) or getattr(cause, "error_code", None) == -1073807339:
                    raise InstrumentDriverError(f"{label}通信超时（上限 {timeout:g} s），未收到仪器完成确认") from exc
                raise
            finally:
                self._resource.timeout = previous_timeout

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
