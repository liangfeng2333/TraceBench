"""仪器发现结果；扫描读取身份和功能设置，不建立测试会话。"""

from dataclasses import dataclass
from typing import Tuple


@dataclass(frozen=True)
class DiscoveredInstrument:
    address: str
    identity: str
    instrument_id: str = ""
    classification_note: str = ""


@dataclass(frozen=True)
class InstrumentTypeProbeResult:
    instrument_id: str = ""
    matched_roles: Tuple[str, ...] = ()
    note: str = ""


@dataclass(frozen=True)
class InstrumentScanResult:
    instruments: Tuple[DiscoveredInstrument, ...] = ()
    errors: Tuple[str, ...] = ()
