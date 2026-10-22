"""通过 PyVISA 建立仪器会话。"""

from importlib import import_module
from ipaddress import IPv4Address
from typing import Any, Callable, Optional, Protocol


class PyVisaConnectionError(ConnectionError):
    """初始化 VISA 后端或打开仪器资源失败。"""


class VisaResource(Protocol):
    """测试执行流程会使用的 PyVISA 消息型资源接口。"""

    resource_name: str
    timeout: int

    def write(self, message: str) -> Any:
        ...

    def read(self) -> str:
        ...

    def query(self, message: str) -> str:
        ...

    def close(self) -> None:
        ...


class VisaResourceManager(Protocol):
    def open_resource(self, resource_name: str, **kwargs: Any) -> VisaResource:
        ...


class PyVisaInstrumentConnector:
    """将 IP 地址转换为 TCPIP INSTR 资源并交给 PyVISA 打开。"""

    def __init__(
        self,
        timeout_ms: int = 3000,
        resource_manager: Optional[VisaResourceManager] = None,
        resource_manager_factory: Optional[Callable[[], VisaResourceManager]] = None,
    ) -> None:
        if timeout_ms <= 0:
            raise ValueError("VISA 超时时间必须大于 0")
        self.timeout_ms = timeout_ms
        self._resource_manager = resource_manager
        self._owns_resource_manager = resource_manager is None
        self._resource_manager_factory = resource_manager_factory

    @staticmethod
    def build_resource_name(address: str) -> str:
        try:
            normalized_address = str(IPv4Address(address.strip()))
        except ValueError as exc:
            raise PyVisaConnectionError(f"无效的仪器 IP 地址: {address}") from exc
        return f"TCPIP0::{normalized_address}::inst0::INSTR"

    def connect(self, address: str) -> VisaResource:
        resource_name = self.build_resource_name(address)
        resource_manager = self._get_resource_manager()
        try:
            return resource_manager.open_resource(
                resource_name,
                timeout=self.timeout_ms,
            )
        except Exception as exc:
            raise PyVisaConnectionError(f"无法打开 VISA 资源 {resource_name}: {exc}") from exc

    def _get_resource_manager(self) -> VisaResourceManager:
        if self._resource_manager is not None:
            return self._resource_manager

        try:
            factory = self._resource_manager_factory or self._default_resource_manager_factory
            self._resource_manager = factory()
        except Exception as exc:
            raise PyVisaConnectionError(
                "无法初始化 VISA 后端，请确认已安装 PyVISA，以及与 Python 位数匹配的 "
                f"NI-VISA 或 Keysight IO Libraries: {exc}"
            ) from exc
        return self._resource_manager

    def close(self) -> None:
        """只释放本连接器创建的资源管理器，不接管外部注入对象。"""
        if self._owns_resource_manager and self._resource_manager is not None:
            self._resource_manager.close()
            self._resource_manager = None

    @staticmethod
    def _default_resource_manager_factory() -> VisaResourceManager:
        pyvisa = import_module("pyvisa")
        return pyvisa.ResourceManager()
