"""项目配置和测试项的领域模型。"""

from copy import deepcopy
from dataclasses import dataclass, field
import math
import re
from typing import Any, Dict, List, Mapping, Optional, Tuple


class ConfigurationError(ValueError):
    """配置格式不正确或业务操作不合法。"""


SERIAL_COMMAND_KEYS = ("BeforeTestCommands", "AfterTestCommands")
BUTTON_TEST_IDS = ("B1", "B2", "B3", "B4", "B5")
# The project channel ID stays stable. The UDP3305S-E addresses PARA as SOUR6.
PARALLEL_POWER_CHANNEL = 5
PARALLEL_POWER_LIMITS = (math.inf, 10.0)  # PARA 电压上限由仪器处理
TRACK_POWER_CHANNEL = 6
DP832_CHANNEL_LIMITS = {1: (32.0, 3.0), 2: (32.0, 3.0), 3: (5.0, 3.0)}
POWER_CONTROL_CHANNELS = {1: "CH1", 2: "CH2", 3: "CH3", PARALLEL_POWER_CHANNEL: "PARA（CH1+CH2）"}
POWER_SAMPLE_CHANNELS = {**POWER_CONTROL_CHANNELS, TRACK_POWER_CHANNEL: "跟踪总功耗（CH1+CH2）"}
POWER_MODES = {"": "自动", "independent": "独立模式", "track": "DP832 同步跟踪", "parallel": "UDP3305S-E 并联 PARA"}
POWER_SETTING_KEYS = ("PowerConfigEnabled", "PowerOn", "PowerOff")
POWER_SAMPLE_CHANNEL_LABELS = {str(channel): label for channel, label in POWER_SAMPLE_CHANNELS.items()}


def normalize_power_mode(value):
    return "parallel" if value == "series" else value


def validate_power_sample_channels(channels) -> None:
    if (not isinstance(channels, (list, tuple)) or not channels
            or any(type(channel) is not int or channel not in POWER_SAMPLE_CHANNELS for channel in channels)):
        raise ConfigurationError("请选择至少一个功耗采样通道")
    combined = {PARALLEL_POWER_CHANNEL, TRACK_POWER_CHANNEL}.intersection(channels)
    if len(combined) > 1 or (combined and {1, 2}.intersection(channels)):
        raise ConfigurationError("PARA 或跟踪总功耗已包含 CH1 和 CH2，请只选择一种采集方式")


def parse_serial_commands(value: Any) -> Tuple[bytes, ...]:
    """每行或每个列表成员为一条十六进制指令，也支持分号分隔。"""
    if value is None:
        return ()
    lines = [value] if isinstance(value, str) else value
    if not isinstance(lines, (list, tuple)) or any(not isinstance(line, str) for line in lines):
        raise ConfigurationError("串口指令必须是十六进制文本或文本列表，例如 AA 03 01 EE")
    commands = []
    for line in lines:
        for command in re.split(r"[\r\n;；]+", line):
            command = command.strip()
            if not command:
                continue
            try:
                commands.append(bytes.fromhex(command))
            except ValueError as exc:
                raise ConfigurationError(f"串口指令不是完整的十六进制字节: {command}") from exc
    return tuple(commands)


@dataclass(frozen=True)
class PowerControl:
    """测试项前后的可选电源动作；电压单位为 V，限流单位为 A。"""

    enabled: bool = False
    channel: int = 1
    voltage: float = 0.0
    current: Optional[float] = None
    channels: Tuple["PowerControl", ...] = ()
    mode: str = ""

    @property
    def channel_controls(self) -> Tuple["PowerControl", ...]:
        return self.channels or (self,)

    @classmethod
    def from_mapping(cls, data: Mapping[str, Any]) -> "PowerControl":
        if not isinstance(data, dict):
            raise ConfigurationError("电源控制配置必须是对象")
        enabled = data.get("Enabled", False)
        channel = data.get("Channel", 1)
        voltage = data.get("Voltage", 0.0)
        current = data.get("Current")
        mode = normalize_power_mode(data.get("Mode", ""))
        if not isinstance(mode, str) or mode not in POWER_MODES:
            raise ConfigurationError("电源模式无效")
        if not isinstance(enabled, bool):
            raise ConfigurationError("电源控制 Enabled 必须是布尔值")
        if "Channels" in data:
            entries = data["Channels"]
            if not isinstance(entries, list) or not entries:
                raise ConfigurationError("电源控制至少选择一个通道")
            if any(not isinstance(entry, dict) or "Channels" in entry or "Mode" in entry for entry in entries):
                raise ConfigurationError("各电源通道必须分别配置 Channel、Voltage 和可选 Current")
            channels = tuple(cls.from_mapping(entry) for entry in entries)
            if len({entry.channel for entry in channels}) != len(channels):
                raise ConfigurationError("电源通道不能重复")
            return cls(enabled=enabled, channels=channels, mode=mode)
        if type(channel) is not int or channel not in POWER_CONTROL_CHANNELS:
            raise ConfigurationError("电源通道必须是 CH1、CH2、CH3 或 PARA")
        if (isinstance(voltage, bool) or not isinstance(voltage, (int, float))
                or not math.isfinite(voltage) or voltage < 0):
            raise ConfigurationError("电源电压必须是非负的有限数值（V）")
        if current is not None and (
                isinstance(current, bool) or not isinstance(current, (int, float))
                or not math.isfinite(current) or current < 0):
            raise ConfigurationError("电源限流必须是非负的有限数值（A）")
        return cls(enabled, channel, float(voltage), float(current) if current is not None else None, mode=mode)

    def to_mapping(self) -> Dict[str, Any]:
        result = {"Enabled": self.enabled}
        if self.mode:
            result["Mode"] = self.mode
        if self.channels:
            result["Channels"] = [
                {key: value for key, value in entry.to_mapping().items() if key != "Enabled"}
                for entry in self.channels]
            return result
        result.update(Channel=self.channel, Voltage=self.voltage)
        if self.current is not None:
            result["Current"] = self.current
        return result


def validate_power_settings(parameters) -> None:
    if "PowerConfigEnabled" in parameters and type(parameters["PowerConfigEnabled"]) is not bool:
        raise ConfigurationError("启用电源配置必须是布尔值")
    on = PowerControl.from_mapping(parameters.get("PowerOn", {}))
    off = PowerControl.from_mapping(parameters.get("PowerOff", {}))
    channels = {entry.channel: entry for entry in on.channel_controls}
    off_channels = {entry.channel for entry in off.channel_controls}
    for selected in (channels.keys(), off_channels):
        if PARALLEL_POWER_CHANNEL in selected and {1, 2}.intersection(selected):
            raise ConfigurationError("PARA 与 CH1、CH2 不能同时操作")
    if off.mode:
        raise ConfigurationError("电源模式应在测试前配置")
    parallel = PARALLEL_POWER_CHANNEL in channels
    if (on.mode == "parallel" and not parallel) or (parallel and on.mode in {"track", "independent"}):
        raise ConfigurationError("PARA 模式需要配置并联通道，可同时配置 CH3")
    if on.enabled and on.mode == "track":
        if not {1, 2} <= channels.keys() or channels[1].voltage != channels[2].voltage:
            raise ConfigurationError("同步跟踪需要同时选择 CH1、CH2，并设置相同电压")
    if on.mode == "track" or parallel:
        limits = (DP832_CHANNEL_LIMITS if on.mode == "track"
                  else {3: (6.0, 3.0), PARALLEL_POWER_CHANNEL: PARALLEL_POWER_LIMITS})
        for channel, entry in channels.items():
            voltage, current = limits[channel]
            if entry.voltage > voltage or (entry.current is not None and entry.current > current):
                if channel == PARALLEL_POWER_CHANNEL:
                    raise ConfigurationError("PARA 总限流不能超过 10 A")
                raise ConfigurationError(f"{POWER_CONTROL_CHANNELS[channel]} 超出 {voltage:g} V / {current:g} A 的范围")
    if on.enabled and off.enabled and ((parallel and {1, 2}.intersection(off_channels)) or (
            on.mode in {"independent", "track"} and PARALLEL_POWER_CHANNEL in off_channels)):
        raise ConfigurationError("测试后关闭的通道应与测试前配置的电源模式一致")


@dataclass(frozen=True)
class ProjectInfo:
    """被测项目的基本信息。"""

    name: str
    version: str = ""
    description: str = ""
    extra: Dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_mapping(cls, data: Mapping[str, Any]) -> "ProjectInfo":
        name = str(data.get("name", "")).strip()
        if not name:
            raise ConfigurationError("project.name 不能为空")
        extra = {key: deepcopy(value) for key, value in data.items() if key not in {"name", "version", "description"}}
        return cls(
            name=name,
            version=str(data.get("version", "")),
            description=str(data.get("description", "")),
            extra=extra,
        )

    def to_mapping(self) -> Dict[str, Any]:
        result = deepcopy(self.extra)
        result.update({"name": self.name, "version": self.version, "description": self.description})
        return result


@dataclass(frozen=True)
class TestItem:
    """单个测试项；parameters 保留不同测试类型各自的扩展参数。"""

    item_id: str
    parameters: Dict[str, Any]

    def __post_init__(self) -> None:
        if not self.item_id.strip():
            raise ConfigurationError("测试项 ID 不能为空")
        if not isinstance(self.parameters, dict):
            raise ConfigurationError(f"测试项 {self.item_id} 的参数必须是对象")
        for key in ("DefaultSelected", "PauseOnFailure"):
            if key in self.parameters and not isinstance(self.parameters[key], bool):
                raise ConfigurationError(f"测试项 {self.item_id} 的 {key} 必须是布尔值")
        if any(key in self.parameters for key in POWER_SETTING_KEYS):
            try:
                validate_power_settings(self.parameters)
            except ConfigurationError as exc:
                raise ConfigurationError(f"测试项 {self.item_id} 的电源配置: {exc}") from exc
        for key in SERIAL_COMMAND_KEYS:
            if key in self.parameters:
                try:
                    parse_serial_commands(self.parameters[key])
                except ConfigurationError as exc:
                    raise ConfigurationError(f"测试项 {self.item_id} 的 {key}: {exc}") from exc

    @property
    def name(self) -> str:
        return str(self.parameters.get("name", self.item_id))

    @property
    def step(self) -> str:
        return str(self.parameters.get("steps", ""))

    @property
    def is_button_test(self) -> bool:
        return self.item_id in BUTTON_TEST_IDS

    @property
    def default_selected(self) -> bool:
        return self.parameters.get("DefaultSelected", True)

    @property
    def pause_on_failure(self) -> bool:
        return self.parameters.get("PauseOnFailure", True)

    @property
    def power_on(self) -> PowerControl:
        return PowerControl.from_mapping(self.parameters.get("PowerOn", {}))

    @property
    def power_off(self) -> PowerControl:
        return PowerControl.from_mapping(self.parameters.get("PowerOff", {}))

    @property
    def power_config_enabled(self) -> bool:
        return self.parameters.get("PowerConfigEnabled", self.power_on.enabled or self.power_off.enabled)

    @classmethod
    def from_entry(cls, entry: Mapping[str, Any]) -> "TestItem":
        if len(entry) != 1:
            raise ConfigurationError("testProgress 中每一项必须且只能包含一个测试项 ID")
        item_id, parameters = next(iter(entry.items()))
        if not isinstance(parameters, dict):
            raise ConfigurationError(f"测试项 {item_id} 的参数必须是对象；请检查 YAML 缩进")
        return cls(str(item_id), deepcopy(parameters))

    def to_entry(self) -> Dict[str, Any]:
        return {self.item_id: deepcopy(self.parameters)}


@dataclass
class ProjectConfig:
    """完整项目配置，并提供与存储格式无关的测试项 CRUD。"""

    project: ProjectInfo
    test_items: List[TestItem] = field(default_factory=list)
    extra: Dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        ids = [item.item_id for item in self.test_items]
        duplicate_ids = sorted({item_id for item_id in ids if ids.count(item_id) > 1})
        if duplicate_ids:
            raise ConfigurationError(f"测试项 ID 不能重复: {', '.join(duplicate_ids)}")
        self._order_button_tests()

    def _order_button_tests(self) -> None:
        self.test_items.sort(key=lambda item: (item.is_button_test, item.item_id if item.is_button_test else ""))

    @classmethod
    def from_mapping(cls, data: Mapping[str, Any]) -> "ProjectConfig":
        project_data = data.get("project")
        if not isinstance(project_data, dict):
            raise ConfigurationError("缺少 project 配置对象")

        progress_data = data.get("testProgress", [])
        if not isinstance(progress_data, list):
            raise ConfigurationError("testProgress 必须是列表")

        extra = {key: deepcopy(value) for key, value in data.items() if key not in {"project", "testProgress"}}
        return cls(
            project=ProjectInfo.from_mapping(project_data),
            test_items=[TestItem.from_entry(entry) for entry in progress_data],
            extra=extra,
        )

    def to_mapping(self) -> Dict[str, Any]:
        result = deepcopy(self.extra)
        result["project"] = self.project.to_mapping()
        result["testProgress"] = [item.to_entry() for item in self.test_items]
        return result

    def get_test_item(self, item_id: str) -> TestItem:
        for item in self.test_items:
            if item.item_id == item_id:
                return TestItem(item.item_id, deepcopy(item.parameters))
        raise ConfigurationError(f"测试项不存在: {item_id}")

    def add_test_item(self, item: TestItem, position: Optional[int] = None) -> None:
        if any(existing.item_id == item.item_id for existing in self.test_items):
            raise ConfigurationError(f"测试项已存在: {item.item_id}")
        copied = TestItem(item.item_id, deepcopy(item.parameters))
        if position is None:
            self.test_items.append(copied)
            self._order_button_tests()
            return
        if position < 0 or position > len(self.test_items):
            raise ConfigurationError(f"测试项位置超出范围: {position}")
        self.test_items.insert(position, copied)
        self._order_button_tests()

    def update_test_item(self, item_id: str, replacement: TestItem) -> None:
        if replacement.item_id != item_id and any(item.item_id == replacement.item_id for item in self.test_items):
            raise ConfigurationError(f"测试项已存在: {replacement.item_id}")
        for index, item in enumerate(self.test_items):
            if item.item_id == item_id:
                self.test_items[index] = TestItem(replacement.item_id, deepcopy(replacement.parameters))
                self._order_button_tests()
                return
        raise ConfigurationError(f"测试项不存在: {item_id}")

    def delete_test_item(self, item_id: str) -> TestItem:
        for index, item in enumerate(self.test_items):
            if item.item_id == item_id:
                removed = self.test_items.pop(index)
                return TestItem(removed.item_id, deepcopy(removed.parameters))
        raise ConfigurationError(f"测试项不存在: {item_id}")
