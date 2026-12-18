"""仪器连接状态及会话生命周期管理。"""

from dataclasses import dataclass, replace
from ipaddress import IPv4Address
from typing import TYPE_CHECKING, Dict, List, Optional, Protocol, Tuple, Union, cast

from autotesting.domain.instrument_discovery import DiscoveredInstrument, InstrumentScanResult, InstrumentTypeProbeResult

if TYPE_CHECKING:
    from autotesting.application.rf_test_steps import SpectrumAnalyzer
    from drivers.agilent_e8251a import AgilentE8251A
    from drivers.rigol_dp832 import RigolDP832
    from drivers.unit_udp3305s_e import UniTUDP3305SE


class InstrumentConnectionError(ConnectionError):
    """仪器连接操作无法完成。"""


class InstrumentSession(Protocol):
    """测试执行器可直接使用的消息型仪器会话接口。"""

    def write(self, message: str):
        ...

    def read(self) -> str:
        ...

    def query(self, message: str) -> str:
        ...

    def close(self) -> None:
        ...


class InstrumentConnector(Protocol):
    """由基础设施驱动实现的仪器连接入口。"""

    def connect(self, address: str) -> InstrumentSession:
        ...

    def discover(
        self, excluded_addresses: Tuple[str, ...] = (), known_addresses: Tuple[str, ...] = (),
    ) -> InstrumentScanResult:
        ...

    def probe_type(self, address: str, identity: str) -> InstrumentTypeProbeResult:
        ...


class InstrumentDriverFactory(Protocol):
    """将底层 VISA 会话包装成具体型号或兼容指令集驱动。"""

    def create(self, instrument_id: str, session: InstrumentSession) -> InstrumentSession:
        ...

    def identify_role(self, response: str) -> Optional[str]:
        ...


@dataclass(frozen=True)
class InstrumentDefinition:
    instrument_id: str
    display_name: str


@dataclass(frozen=True)
class InstrumentConnectionState:
    instrument_id: str
    display_name: str
    address: str
    connected: bool
    model_name: str = ""
    identity: str = ""
    command_profile: str = ""


INSTRUMENT_DEFINITIONS: Tuple[InstrumentDefinition, ...] = (
    InstrumentDefinition("signal_source", "信号源"),
    InstrumentDefinition("spectrum_analyzer", "频谱仪"),
    InstrumentDefinition("power_supply", "电源"),
)


class InstrumentConnectionService:
    """持有仪器会话；关闭连接窗口不会影响这里保存的连接。"""

    def __init__(
        self,
        connector: InstrumentConnector,
        driver_factory: Optional[InstrumentDriverFactory] = None,
    ) -> None:
        self._connector = connector
        self._driver_factory = driver_factory
        self._definitions = {
            definition.instrument_id: definition for definition in INSTRUMENT_DEFINITIONS
        }
        self._sessions: Dict[str, InstrumentSession] = {}
        self._addresses: Dict[str, str] = {}

    def state(self, instrument_id: str) -> InstrumentConnectionState:
        definition = self._get_definition(instrument_id)
        session = self._sessions.get(instrument_id)
        identity = getattr(session, "identity", None) if session is not None else None
        return InstrumentConnectionState(
            instrument_id=instrument_id,
            display_name=definition.display_name,
            address=self._addresses.get(instrument_id, ""),
            connected=session is not None,
            model_name=str(getattr(identity, "model", "")),
            identity=str(getattr(identity, "raw", "")),
            command_profile=type(session).__name__ if session is not None else "",
        )

    def states(self) -> Tuple[InstrumentConnectionState, ...]:
        return tuple(self.state(item.instrument_id) for item in INSTRUMENT_DEFINITIONS)

    def scan(self, known_addresses: Tuple[str, ...] = ()) -> InstrumentScanResult:
        if self._driver_factory is None:
            raise InstrumentConnectionError("未配置仪器类型识别器")
        connected = tuple(state for state in self.states() if state.connected)
        excluded = tuple(state.address for state in connected)
        result = self._connector.discover(excluded, known_addresses)
        # 已连接仪器也计入扫描结果，复用身份而不再打开或关闭其会话。
        instruments = [DiscoveredInstrument(state.address, state.identity, state.instrument_id)
                       for state in connected]
        errors = list(result.errors)
        for instrument in result.instruments:
            try:
                role = self._driver_factory.identify_role(instrument.identity)
                if role:
                    instruments.append(replace(instrument, instrument_id=role))
                else:
                    try:
                        probe = self._connector.probe_type(instrument.address, instrument.identity)
                        instruments.append(replace(instrument, instrument_id=probe.instrument_id,
                                                   classification_note=probe.note))
                    except Exception as exc:
                        instruments.append(replace(instrument, classification_note=f"功能查询失败，请手动选择类型：{exc}"))
            except Exception as exc:
                errors.append(f"{instrument.address}：{exc}")
        return InstrumentScanResult(tuple(instruments), tuple(errors))

    def connect(self, instrument_id: str, address: str) -> InstrumentConnectionState:
        definition = self._get_definition(instrument_id)
        normalized_address = self._normalize_address(address, definition.display_name)

        if instrument_id in self._sessions:
            current_address = self._addresses[instrument_id]
            if current_address == normalized_address:
                return self.state(instrument_id)
            raise InstrumentConnectionError(
                f"{definition.display_name}已连接到 {current_address}，请先点击断开"
            )

        try:
            raw_session = self._connector.connect(normalized_address)
            session = (
                self._driver_factory.create(instrument_id, raw_session)
                if self._driver_factory is not None
                else raw_session
            )
        except Exception as exc:
            raw_session_to_close = locals().get("raw_session")
            if raw_session_to_close is not None:
                try:
                    raw_session_to_close.close()
                except Exception:
                    pass
            raise InstrumentConnectionError(
                f"{definition.display_name}连接 {normalized_address} 失败: {exc}"
            ) from exc

        self._sessions[instrument_id] = session
        self._addresses[instrument_id] = normalized_address
        return self.state(instrument_id)

    def disconnect(self, instrument_id: str) -> InstrumentConnectionState:
        """尝试关闭并释放本地会话；关闭失败也允许重新填写地址和连接。"""
        definition = self._get_definition(instrument_id)
        session = self._sessions.get(instrument_id)
        if session is None:
            return self.state(instrument_id)

        try:
            session.close()
        except Exception as exc:
            raise InstrumentConnectionError(f"断开{definition.display_name}失败: {exc}") from exc
        finally:
            self._sessions.pop(instrument_id, None)
        return self.state(instrument_id)

    def shutdown(self) -> List[str]:
        """执行线程停止后调用；逐项尝试关闭输出和会话，单台故障不阻断其他清理。"""
        errors: List[str] = []

        def attempt(label, operation) -> None:
            try:
                operation()
            except Exception as exc:
                errors.append(f"{label}: {exc}")

        sessions = tuple(self._sessions.items())
        for instrument_id, session in sessions:
            label = self._definitions[instrument_id].display_name
            if instrument_id == "signal_source" and hasattr(session, "set_output"):
                attempt(f"关闭{label} RF 输出", lambda: session.set_output(False))
                if hasattr(session, "set_modulation_output"):
                    attempt(f"关闭{label}调制", lambda: session.set_modulation_output(False))
            if instrument_id == "power_supply" and hasattr(session, "set_output"):
                close_outputs = getattr(session, "shutdown_outputs", None)
                if close_outputs is not None:
                    attempt(f"关闭{label}全部输出", close_outputs)
                else:
                    for channel in getattr(session, "CHANNEL_LIMITS", {}):
                        attempt(f"关闭{label} CH{channel}", lambda ch=channel: session.set_output(ch, False))
        # 在释放任意网络会话前，先尝试关闭所有输出。
        for instrument_id, session in sessions:
            label = self._definitions[instrument_id].display_name
            attempt(f"释放{label}连接", session.close)
            self._sessions.pop(instrument_id, None)
        close_connector = getattr(self._connector, "close", None)
        if close_connector is not None:
            attempt("释放 VISA 资源管理器", close_connector)
        return errors

    def session(self, instrument_id: str) -> InstrumentSession:
        """供测试执行器取得已识别的具体型号或兼容指令集驱动。"""
        definition = self._get_definition(instrument_id)
        try:
            return self._sessions[instrument_id]
        except KeyError as exc:
            raise InstrumentConnectionError(f"{definition.display_name}尚未连接") from exc

    def signal_source(self) -> "AgilentE8251A":
        """取得使用 E8251A 兼容指令集的信号源驱动。"""
        return cast("AgilentE8251A", self.session("signal_source"))

    def spectrum_analyzer(self) -> "SpectrumAnalyzer":
        """取得当前连接的频谱仪驱动。"""
        return cast("SpectrumAnalyzer", self.session("spectrum_analyzer"))

    def power_supply(self) -> "Union[UniTUDP3305SE, RigolDP832]":
        """取得使用 UDP3305S-E 或 DP832 兼容指令集的电源驱动。"""
        return cast(
            "Union[UniTUDP3305SE, RigolDP832]",
            self.session("power_supply"),
        )

    def _get_definition(self, instrument_id: str) -> InstrumentDefinition:
        try:
            return self._definitions[instrument_id]
        except KeyError as exc:
            raise InstrumentConnectionError(f"未知仪器: {instrument_id}") from exc

    @staticmethod
    def _normalize_address(address: str, display_name: str) -> str:
        raw_address = str(address).strip()
        if not raw_address:
            raise InstrumentConnectionError(f"请输入{display_name}的 IP 地址")
        try:
            return str(IPv4Address(raw_address))
        except ValueError as exc:
            raise InstrumentConnectionError(
                f"{display_name}的 IP 地址格式不正确: {raw_address}"
            ) from exc
