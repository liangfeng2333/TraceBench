"""通过 PyVISA 建立仪器会话。"""

from concurrent.futures import ThreadPoolExecutor
from ipaddress import IPv4Address
from socket import gethostbyname
from typing import Any, Callable, Optional, Protocol, Sequence, Tuple

from autotesting.domain.instrument_discovery import DiscoveredInstrument, InstrumentScanResult, InstrumentTypeProbeResult
from drivers.scpi_type_probe import ProbeSessionError, probe_instrument_type
from drivers.vxi11_discovery import NetworkDiscoveryResult, discover_vxi11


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

    def query_binary_values(self, message: str, **kwargs: Any) -> Any:
        ...

    def close(self) -> None:
        ...


class VisaResourceManager(Protocol):
    def list_resources(self, query: str) -> Tuple[str, ...]:
        ...

    def open_resource(self, resource_name: str, **kwargs: Any) -> VisaResource:
        ...


class PyVisaInstrumentConnector:
    """将 IP 地址转换为 TCPIP INSTR 资源并交给 PyVISA 打开。"""

    def __init__(
        self,
        timeout_ms: int = 3000,
        resource_manager: Optional[VisaResourceManager] = None,
        resource_manager_factory: Optional[Callable[[], VisaResourceManager]] = None,
        network_discoverer: Optional[Callable[[], NetworkDiscoveryResult]] = None,
    ) -> None:
        if timeout_ms <= 0:
            raise ValueError("VISA 超时时间必须大于 0")
        self.timeout_ms = timeout_ms
        self._resource_manager = resource_manager
        self._owns_resource_manager = resource_manager is None
        self._resource_manager_factory = resource_manager_factory
        # 内置后端的 VXI-11 枚举会重复广播，主动发现已覆盖当前支持的 inst0。
        self._enumerate_resources = resource_manager is not None or resource_manager_factory is not None
        self._network_discoverer = network_discoverer or discover_vxi11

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

    def discover(
        self, excluded_addresses: Sequence[str] = (), known_addresses: Sequence[str] = (),
    ) -> InstrumentScanResult:
        """并行验证已填写的 IP 和网络发现的候选设备。"""
        manager = self._get_resource_manager()
        errors = []
        instruments = []
        seen = set(excluded_addresses)

        with ThreadPoolExecutor(max_workers=8) as executor:
            network_task = executor.submit(self._network_discoverer)
            visa_task = (executor.submit(manager.list_resources, "TCPIP?*::INSTR")
                         if self._enumerate_resources else None)
            probes = []

            def enqueue(address: str) -> None:
                if address not in seen:
                    seen.add(address)
                    probes.append(executor.submit(self._identify_address, manager, address))

            for address in known_addresses:
                try:
                    address = str(IPv4Address(address.strip()))
                except ValueError:
                    continue
                enqueue(address)

            if visa_task is not None:
                try:
                    resource_names = visa_task.result()
                except Exception as exc:
                    resource_names = ()
                    errors.append(f"VISA 资源枚举失败，已尝试主动网络发现：{exc}")
                for resource_name in resource_names:
                    try:
                        address = self._address_from_resource(resource_name)
                        if address is not None:
                            enqueue(address)
                    except Exception as exc:
                        errors.append(f"{resource_name}：{exc}")
            try:
                network = network_task.result()
                errors.extend(network.errors)
                for address in network.addresses:
                    enqueue(address)
            except Exception as exc:
                errors.append(f"主动网络发现失败：{exc}")

            for probe in probes:
                result = probe.result()
                instruments.extend(result.instruments)
                errors.extend(result.errors)
        return InstrumentScanResult(tuple(instruments), tuple(errors))

    @staticmethod
    def _address_from_resource(resource_name: str) -> Optional[str]:
        parts = resource_name.split("::")
        if (len(parts) not in (3, 4) or not parts[0].upper().startswith("TCPIP")
                or parts[-1].upper() != "INSTR"):
            return None
        if len(parts) == 4 and parts[2].lower() != "inst0":
            raise ValueError("当前 IP 连接方式仅支持 inst0")
        try:
            return str(IPv4Address(parts[1]))
        except ValueError:
            return str(IPv4Address(gethostbyname(parts[1])))

    def _identify_address(self, manager: VisaResourceManager, address: str) -> InstrumentScanResult:
        resource = None
        instruments = ()
        errors = []
        try:
            resource = manager.open_resource(
                self.build_resource_name(address),
                timeout=self.timeout_ms,
                open_timeout=min(self.timeout_ms, 1000),
            )
            identity = str(resource.query("*IDN?")).strip()
            instruments = (DiscoveredInstrument(address, identity),)
        except Exception as exc:
            errors.append(f"{address}：{exc}")
        finally:
            if resource is not None:
                try:
                    resource.close()
                except Exception as exc:
                    errors.append(f"释放扫描会话 {address} 失败：{exc}")
        return InstrumentScanResult(instruments, tuple(errors))

    def probe_type(self, address: str, identity: str) -> InstrumentTypeProbeResult:
        """每条功能查询独立建连，并用前后身份查询检查响应是否失步。"""
        resource_name = self.build_resource_name(address)
        manager = self._get_resource_manager()
        timeout = min(self.timeout_ms, 500)
        expected = tuple(field.strip() for field in identity.split(","))

        def check_identity(resource):
            try:
                actual = tuple(field.strip() for field in str(resource.query("*IDN?")).strip().split(","))
                if actual != expected:
                    raise ValueError("身份响应与扫描结果不一致")
            except Exception as exc:
                raise ProbeSessionError(f"无法核对仪器身份：{exc}") from exc

        def query(command):
            resource = None
            try:
                try:
                    resource = manager.open_resource(resource_name, timeout=timeout, open_timeout=timeout)
                except Exception as exc:
                    raise ProbeSessionError(f"无法打开查询会话：{exc}") from exc
                check_identity(resource)
                value = str(resource.query(command))
                check_identity(resource)
                return value
            finally:
                # 不使用 *CLS、*RST 或模式/通道切换，也不清除用户原有的错误队列。
                if resource is not None:
                    try:
                        resource.close()
                    except Exception as exc:
                        raise ProbeSessionError(f"释放查询会话失败：{exc}") from exc

        return probe_instrument_type(query)

    def _get_resource_manager(self) -> VisaResourceManager:
        if self._resource_manager is not None:
            return self._resource_manager

        try:
            factory = self._resource_manager_factory or self._default_resource_manager_factory
            self._resource_manager = factory()
        except Exception as exc:
            raise PyVisaConnectionError(
                f"无法初始化内置网络通信后端，请检查 PyVISA / PyVISA-py 是否完整：{exc}"
            ) from exc
        return self._resource_manager

    def close(self) -> None:
        """只释放本连接器创建的资源管理器，不接管外部注入对象。"""
        if self._owns_resource_manager and self._resource_manager is not None:
            self._resource_manager.close()
            self._resource_manager = None

    @staticmethod
    def _default_resource_manager_factory() -> VisaResourceManager:
        from drivers.python_visa_backend import PythonNetworkResourceManager
        # 显式选择随程序分发的网络实现，不探测或加载本机厂商 VISA DLL。
        return PythonNetworkResourceManager()
