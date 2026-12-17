"""依据连接角色和 *IDN? 响应选择兼容的 SCPI 指令集驱动。"""

from typing import Dict, Mapping, Optional, Sequence, Tuple, Type

from drivers.agilent_e8251a import AgilentE8251A
from drivers.instrument_profiles import (
    is_keysight_noise_figure_analyzer, is_rohde_schwarz, is_rohde_schwarz_k30_analyzer,
    is_rohde_schwarz_spectrum_analyzer,
)
from drivers.keysight_n9020a import KeysightN9020A
from drivers.keysight_n9030a import KeysightN9030A
from drivers.pyvisa_connector import VisaResource
from drivers.rigol_dp832 import RigolDP832
from drivers.rohde_schwarz_fsv3030 import RohdeSchwarzFSV3030
from drivers.scpi_instrument import InstrumentDriverError, InstrumentIdentity, ScpiInstrument
from drivers.unit_udp3305s_e import UniTUDP3305SE


class UnsupportedInstrumentError(InstrumentDriverError):
    """连接角色未知，无法确定应使用哪套控制指令。"""


class SupportedInstrumentDriverFactory:
    """优先匹配专属型号；没有专属驱动时使用连接角色的兼容指令集。

    连接窗口中勾选的角色代表用户选择的控制协议。型号识别只用于选择更具体的
    驱动和保留真实设备信息，不再作为拒绝连接的白名单。
    """

    _ROLE_DRIVERS: Dict[str, Sequence[Type[ScpiInstrument]]] = {
        "signal_source": (AgilentE8251A,),
        "spectrum_analyzer": (RohdeSchwarzFSV3030, KeysightN9020A, KeysightN9030A),
        "power_supply": (UniTUDP3305SE, RigolDP832),
    }

    _DEFAULT_ROLE_DRIVERS: Dict[str, Type[ScpiInstrument]] = {
        "signal_source": AgilentE8251A,
        "spectrum_analyzer": KeysightN9020A,
        "power_supply": RigolDP832,
    }

    _DISCOVERY_MODEL_ROLES = {
        "SMB100B": "signal_source",
        "E4440A": "spectrum_analyzer",
    }

    _POWER_SUPPLY_MANUFACTURER_DRIVERS: Tuple[
        Tuple[Tuple[str, ...], Type[ScpiInstrument]], ...
    ] = (
        (("RIGOL",), RigolDP832),
        (("UNI-T", "UNIT", "UNI-TREND", "UNI TREND"), UniTUDP3305SE),
    )

    def __init__(
        self,
        fallback_drivers: Optional[Mapping[str, Type[ScpiInstrument]]] = None,
    ) -> None:
        self._fallback_drivers = dict(self._DEFAULT_ROLE_DRIVERS)
        if fallback_drivers:
            for role, driver_class in fallback_drivers.items():
                if role not in self._ROLE_DRIVERS:
                    raise UnsupportedInstrumentError(f"未知仪器角色: {role}")
                if not issubclass(driver_class, ScpiInstrument):
                    raise TypeError(f"{role} 的兼容驱动必须继承 ScpiInstrument")
                self._fallback_drivers[role] = driver_class

    def create(self, instrument_id: str, resource: VisaResource) -> ScpiInstrument:
        try:
            identity = InstrumentIdentity.parse(str(resource.query("*IDN?")))
        except InstrumentDriverError:
            raise
        except Exception as exc:
            raise InstrumentDriverError(f"读取仪器 *IDN? 失败: {exc}") from exc

        drivers = self._ROLE_DRIVERS.get(instrument_id)
        if drivers is None:
            raise UnsupportedInstrumentError(f"未知仪器角色: {instrument_id}")
        if instrument_id == "spectrum_analyzer" and is_rohde_schwarz(identity.manufacturer):
            return RohdeSchwarzFSV3030(resource, identity)

        normalized_model = self._normalize_model(identity.model)
        for driver_class in drivers:
            if normalized_model == self._normalize_model(driver_class.MODEL):
                return driver_class(resource, identity)

        fallback_driver = self._select_fallback_driver(instrument_id, identity)
        return fallback_driver(resource, identity)

    def identify_role(self, response: str) -> Optional[str]:
        """只用明确的型号映射分类；兼容驱动不能作为未知设备的类型依据。"""
        identity = InstrumentIdentity.parse(response)
        normalized_model = self._normalize_model(identity.model)
        for role, drivers in self._ROLE_DRIVERS.items():
            if any(normalized_model == self._normalize_model(driver.MODEL) for driver in drivers):
                return role
        if (is_rohde_schwarz_spectrum_analyzer(identity) or is_rohde_schwarz_k30_analyzer(identity)
                or is_keysight_noise_figure_analyzer(identity)):
            return "spectrum_analyzer"
        return self._DISCOVERY_MODEL_ROLES.get(normalized_model)

    def _select_fallback_driver(
        self,
        instrument_id: str,
        identity: InstrumentIdentity,
    ) -> Type[ScpiInstrument]:
        if instrument_id == "power_supply":
            manufacturer = identity.manufacturer.strip().upper()
            for aliases, driver_class in self._POWER_SUPPLY_MANUFACTURER_DRIVERS:
                if any(alias in manufacturer for alias in aliases):
                    return driver_class
        return self._fallback_drivers[instrument_id]

    @staticmethod
    def _normalize_model(model: str) -> str:
        return str(model).strip().upper().replace(" ", "")
