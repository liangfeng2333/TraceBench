"""用多项只读设置查询辅助判断未知仪器类型，不将单条响应作为类型依据。"""

import math
from typing import Callable

from autotesting.domain.instrument_discovery import InstrumentTypeProbeResult


class ProbeSessionError(ConnectionError):
    """会话身份或通信状态不可靠，停止本台设备的自动分类。"""


_ROLE_NAMES = {
    "signal_source": "信号源",
    "spectrum_analyzer": "频谱仪",
    "power_supply": "电源",
}

# 每个候选指令组必须全部成功；同类提供多个常见 SCPI 写法。
# 数值下限为 None 表示允许负值（例如 dBm、电源双极性电压）。
_PROFILES = {
    "signal_source": (
        (("SOUR:FREQ?", 0.0, False), ("SOUR:POW?", None, True)),
        (("SOUR:FREQ:CW?", 0.0, False), ("SOUR:POW:LEV:IMM:AMPL?", None, True)),
    ),
    "spectrum_analyzer": (
        (("SENS:FREQ:CENT?", 0.0, True), ("SENS:FREQ:SPAN?", 0.0, True),
         ("DISP:WIND:TRAC:Y:RLEV?", None, True)),
        (("FREQ:CENT?", 0.0, True), ("FREQ:SPAN?", 0.0, True),
         ("DISP:TRAC:Y:RLEV?", None, True)),
    ),
    "power_supply": (
        (("VOLT?", None, True), ("CURR?", 0.0, True)),
        (("SOUR:VOLT?", None, True), ("SOUR:CURR?", 0.0, True)),
        (("SOUR1:VOLT?", None, True), ("SOUR1:CURR?", 0.0, True)),
    ),
}


def probe_instrument_type(query: Callable[[str], str]) -> InstrumentTypeProbeResult:
    """仅唯一匹配完整查询组时分类；通信失步时放弃整台设备的推断。"""
    matches = []
    responses = {}

    def valid(command, minimum, inclusive):
        if command not in responses:
            try:
                value = float(str(query(command)).strip())
            except ProbeSessionError:
                raise
            except Exception:
                value = None
            responses[command] = value
        value = responses[command]
        # SCPI 常见的 9.9E37 无穷大/无效测量标志也不算有效设置值。
        if value is None or not math.isfinite(value) or abs(value) >= 1e30:
            return False
        return minimum is None or (value >= minimum if inclusive else value > minimum)

    try:
        for role, profiles in _PROFILES.items():
            if any(all(valid(*field) for field in profile) for profile in profiles):
                matches.append(role)
    except ProbeSessionError as exc:
        return InstrumentTypeProbeResult(note=f"查询通信状态无法确认，未自动分类：{exc}")

    if len(matches) == 1:
        role = matches[0]
        return InstrumentTypeProbeResult(role, tuple(matches), f"通过功能查询识别为{_ROLE_NAMES[role]}")
    if matches:
        names = "、".join(_ROLE_NAMES[role] for role in matches)
        return InstrumentTypeProbeResult(matched_roles=tuple(matches), note=f"查询同时匹配{names}，请手动选择类型")
    return InstrumentTypeProbeResult(note="功能查询证据不足，请手动选择类型")
