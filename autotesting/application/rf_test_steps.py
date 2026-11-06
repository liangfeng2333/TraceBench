"""由 YAML ``steps`` 字段选择的射频测试步骤。

六种内置步骤保留参数校验和旧名称，测量由 ``templates/*.yaml`` 与流程引擎执行。
模板遵循 ``template/Unit1.pas`` 的仪器流程。自定义步骤只需在
``custom_test_steps.py`` 中定义一个带 ``@test_step`` 的函数，YAML 直接填写函数名。
"""

import importlib
import math
import time
from datetime import datetime
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Mapping, MutableMapping, Optional, Protocol, Sequence, Tuple

from autotesting.domain.models import TestItem
from autotesting.domain.test_results import MeasurementPoint, TestResult, TestStatus
from autotesting.application.ports import SerialCommandSender, WorkflowPrompt


MHZ = 1_000_000.0
POWER_STATISTICS = (
    ("最大值", "maximum"), ("最小值", "minimum"),
    ("平均值", "average"), ("极差", "range"),
)


class TestExecutionError(RuntimeError):
    """测试步骤无法正确执行。"""


class TestStepConfigurationError(TestExecutionError):
    """YAML 测试参数缺失或不合法。"""


class MissingTestInstrumentError(TestExecutionError):
    """测试步骤所需仪器尚未连接。"""


class MissingTestDependencyError(TestExecutionError):
    """计算依赖没有可用结果，当前项目无法计算。"""


class TestExecutionCancelled(TestExecutionError):
    """外部请求停止当前测试。"""


class SignalSource(Protocol):
    def preset(self) -> None: ...

    def configure_cw(self, frequency_hz: float, power_dbm: float) -> None: ...

    def set_frequency_hz(self, frequency_hz: float) -> None: ...

    def set_power_dbm(self, power_dbm: float) -> None: ...

    def set_output(self, enabled: bool) -> None: ...

    def set_modulation_output(self, enabled: bool) -> None: ...

    def configure_multitone_arb(self, spacing_hz: float, tone_count: int = 2) -> None: ...

    def configure_frequency_sweep(self, start_hz: float, stop_hz: float, power_dbm: float,
                                  points: int = 101, dwell_seconds: float = 0.01, *, spacing: str = "LIN",
                                  continuous: bool = True, start_immediately: bool = True) -> None: ...


class SpectrumAnalyzer(Protocol):
    def preset(self) -> None: ...

    def select_spectrum_analyzer(self) -> None: ...

    def select_phase_noise(self) -> None: ...

    def configure_phase_noise_log_plot(self) -> None: ...

    def set_phase_noise_decade_table(self, enabled: bool) -> None: ...

    def set_phase_noise_averaging(self, enabled: bool) -> None: ...

    def search_phase_noise_carrier(
        self, timeout_seconds: float = 18.0, *, check_cancelled: Optional[Callable[[], None]] = None,
    ) -> None: ...

    def phase_noise_marker_at(self, offset_hz: float, marker: int = 1) -> float: ...

    def position_phase_noise_marker(self, offset_hz: float, marker: int = 1) -> None: ...

    def read_phase_noise_marker(self, marker: int = 1) -> float: ...

    def set_center_frequency_hz(self, frequency_hz: float) -> None: ...

    def set_span_hz(self, span_hz: float) -> None: ...

    def set_reference_level_dbm(self, reference_level_dbm: float) -> None: ...

    def set_scale_db_per_division(self, db_per_division: float) -> None: ...

    def set_amplitude_offset_db(self, offset_db: float) -> None: ...

    def set_resolution_bandwidth_hz(self, bandwidth_hz: float, auto: bool = False) -> None: ...

    def set_video_bandwidth_hz(self, bandwidth_hz: float, auto: bool = False) -> None: ...

    def set_continuous_sweep(self, enabled: bool) -> None: ...

    def peak_marker(self, marker: int = 1): ...

    def minimum_marker(self, marker: int = 1): ...

    def read_marker_frequency_hz(self, marker: int = 1) -> float: ...

    def frequency_marker_at(self, frequency_hz: float, marker: int = 1): ...

    def delta_marker_at_offset(self, offset_hz: float, marker: int = 1) -> float: ...

    def reset_marker_mode(self, marker: int = 1) -> None: ...

    def set_frequency_range_hz(self, start_hz: float, stop_hz: float) -> None: ...

    def configure_input(self, attenuation_db: float, auto: bool = True, preamp: bool = False) -> None: ...

    def set_detector(self, trace: int, detector: str) -> None: ...

    def set_trace_mode(self, trace: int, mode: str, count: int = 10, clear: bool = True) -> None: ...

    def set_trace_display(self, trace: int, enabled: bool) -> None: ...

    def set_trace_update(self, trace: int, enabled: bool) -> None: ...

    def restart_trace(self, trace: int) -> None: ...

    def copy_trace(self, source: int, destination: int) -> None: ...

    def configure_sweep(self, points: int, seconds: float = 0.1, auto: bool = True) -> None: ...

    def read_spectrum_trace(self, trace: int = 1): ...

    def screenshot(self, timeout_seconds: float = 15, image_format: str = "auto"): ...


class PowerSupply(Protocol):
    def set_voltage(self, channel: int, voltage_v: float) -> None: ...

    def get_voltage_setpoint(self, channel: int) -> float: ...

    def set_current(self, channel: int, current_a: float) -> None: ...

    def get_current_setpoint(self, channel: int) -> float: ...

    def configure_channel(self, channel: int, voltage_v: float, current_a: float) -> None: ...

    def set_output(self, channel: int, enabled: bool) -> None: ...

    def is_output_enabled(self, channel: int) -> bool: ...

    def measure_voltage(self, channel: int) -> float: ...

    def measure_current(self, channel: int) -> float: ...

    def measure_power(self, channel: int) -> float: ...

    def measure_all(self, channel: int): ...

    def set_over_voltage_protection(
        self, channel: int, voltage_v: float, enabled: bool = True
    ) -> None: ...

    def set_over_current_protection(
        self, channel: int, current_a: float, enabled: bool = True
    ) -> None: ...


class InstrumentProvider(Protocol):
    def signal_source(self) -> SignalSource: ...

    def spectrum_analyzer(self) -> SpectrumAnalyzer: ...

    def power_supply(self) -> PowerSupply: ...


@dataclass
class TestExecutionContext:
    """步骤所需仪器、既有结果和可替换的等待/取消入口。"""

    instruments: InstrumentProvider
    results_by_id: MutableMapping[str, TestResult] = field(default_factory=dict)
    # 保留该字段以兼容旧调用；Delphi 双音法只使用一台带 ARB 的信号源。
    second_signal_source: Optional[SignalSource] = None
    analyzer_amplitude_offset_db: float = 0.0
    sleep: Callable[[float], None] = time.sleep
    is_cancelled: Callable[[], bool] = lambda: False
    measurement_delay_seconds: float = 0.0
    serial_command_sender: Optional[SerialCommandSender] = None
    on_workflow_event: Optional[Callable[[Dict[str, Any]], None]] = None
    deadline: Optional[float] = None
    on_measurement: Optional[Callable[[MeasurementPoint], None]] = None
    front_attenuation_db: float = 0.0
    pn: str = ""
    run_started_at: Optional[datetime] = None
    workflow_prompt: Optional[WorkflowPrompt] = None

    def record_measurement(self, point):
        if self.on_measurement is not None:
            self.on_measurement(point)

    def require_signal_source(self) -> SignalSource:
        try:
            return self.instruments.signal_source()
        except Exception as exc:
            raise MissingTestInstrumentError(f"信号源尚未连接或不可用: {exc}") from exc

    def require_spectrum_analyzer(self) -> SpectrumAnalyzer:
        try:
            return self.instruments.spectrum_analyzer()
        except Exception as exc:
            raise MissingTestInstrumentError(f"频谱仪尚未连接或不可用: {exc}") from exc

    def require_power_supply(self) -> PowerSupply:
        try:
            return self.instruments.power_supply()
        except Exception as exc:
            raise MissingTestInstrumentError(f"电源尚未连接或不可用: {exc}") from exc

    def check_cancelled(self) -> None:
        if self.is_cancelled():
            raise TestExecutionCancelled("测试已取消")
        if self.deadline is not None and time.monotonic() >= self.deadline:
            raise TestExecutionError("流程执行超时")

    def send_serial_commands(self, commands: Sequence[bytes], *, require_open: bool = False) -> None:
        self.check_cancelled()
        if require_open and self.serial_command_sender is None:
            raise TestExecutionError("串口未连接，请在主窗口打开串口")
        if self.serial_command_sender is not None:
            try:
                options = {"require_open": True} if require_open else {}
                self.serial_command_sender.send_commands(commands, is_cancelled=self.is_cancelled, **options)
            except Exception:
                self.check_cancelled()
                raise
        self.check_cancelled()

    def settle(self, seconds: float) -> None:
        """仪器指令发出后、读取测量值前的等待，叠加界面测试延时。"""
        self.sleep(seconds + self.measurement_delay_seconds)

    def preset_instruments(self, *instruments, seconds=0.0):
        changed = [instrument.preset() is not False for instrument in instruments]
        if any(changed) and seconds:
            self.sleep(seconds)

    def require_second_signal_source(self) -> SignalSource:
        """兼容旧扩展；内置 Delphi IMD 步骤不再需要第二台信号源。"""
        if self.second_signal_source is None:
            raise MissingTestInstrumentError("第二台信号源尚未注入")
        return self.second_signal_source

    def find_result(self, reference: str) -> TestResult:
        if reference in self.results_by_id:
            return self.results_by_id[reference]
        matches = [result for result in self.results_by_id.values() if result.name == reference]
        if not matches:
            raise TestExecutionError(f"计算依赖项尚无结果: {reference}")
        if len(matches) > 1:
            raise TestExecutionError(f"计算依赖项名称不唯一，请在 CalcItem 中使用测试项 ID: {reference}")
        return matches[0]


class TestStep(Protocol):
    def validate(self, item: TestItem) -> None: ...

    def execute(self, item: TestItem, context: TestExecutionContext) -> TestResult: ...


class TestStepRegistry:
    """把 YAML 中稳定的步骤名称映射到可调用实现。"""

    def __init__(self) -> None:
        self._steps: Dict[str, TestStep] = {}

    def register(self, name: str, step: TestStep) -> None:
        normalized = str(name).strip()
        if not normalized:
            raise ValueError("测试步骤名称不能为空")
        if normalized in self._steps:
            raise ValueError(f"测试步骤已注册: {normalized}")
        self._steps[normalized] = step

    def resolve(self, name: str) -> TestStep:
        try:
            return self._steps[str(name).strip()]
        except KeyError as exc:
            available = ", ".join(sorted(self._steps))
            raise TestStepConfigurationError(
                f"未注册测试步骤 {name!r}；当前可用步骤: {available}"
            ) from exc

    @property
    def names(self) -> Tuple[str, ...]:
        return tuple(self._steps)


class StepParameters:
    """自定义步骤也可直接使用的 YAML 参数读取与报错工具。"""

    def __init__(self, item: TestItem) -> None:
        self.item = item
        self.data = item.parameters

    def number(self, name: str, default: Optional[float] = None) -> float:
        if name not in self.data:
            if default is None:
                self._invalid(name, "缺少必填参数")
            return float(default)
        value = self.data[name]
        if isinstance(value, bool):
            self._invalid(name, "必须是数值")
        try:
            numeric = float(value)
        except (TypeError, ValueError):
            self._invalid(name, "必须是数值")
        if not math.isfinite(numeric):
            self._invalid(name, "必须是有限数值")
        return numeric

    def positive(self, name: str, default: Optional[float] = None) -> float:
        value = self.number(name, default)
        if value <= 0:
            self._invalid(name, "必须大于 0")
        return value

    def non_negative(self, name: str, default: Optional[float] = None) -> float:
        value = self.number(name, default)
        if value < 0:
            self._invalid(name, "不能小于 0")
        return value

    def number_list(self, name: str) -> List[float]:
        value = self.data.get(name)
        if not isinstance(value, (list, tuple)) or not value:
            self._invalid(name, "必须是非空数值列表")
        result = []
        for index, member in enumerate(value):
            if isinstance(member, bool):
                self._invalid(name, f"第 {index + 1} 项必须是数值")
            try:
                numeric = float(member)
            except (TypeError, ValueError):
                self._invalid(name, f"第 {index + 1} 项必须是数值")
            if not math.isfinite(numeric):
                self._invalid(name, f"第 {index + 1} 项必须是有限数值")
            result.append(numeric)
        return result

    def string_list(self, name: str) -> List[str]:
        value = self.data.get(name)
        if not isinstance(value, (list, tuple)) or not value:
            self._invalid(name, "必须是非空字符串列表")
        result = [str(member).strip() for member in value]
        if any(not member for member in result):
            self._invalid(name, "不能包含空名称")
        return result

    def mapping_list(self, name: str) -> List[Mapping[str, Any]]:
        value = self.data.get(name)
        if not isinstance(value, (list, tuple)) or not value:
            self._invalid(name, "必须是非空对象列表")
        if any(not isinstance(member, Mapping) for member in value):
            self._invalid(name, "每一项都必须是对象")
        return list(value)

    def text(self, name: str, default: Optional[str] = None) -> str:
        if name not in self.data:
            if default is None:
                self._invalid(name, "缺少必填参数")
            return str(default)
        value = str(self.data[name]).strip()
        if not value:
            self._invalid(name, "不能为空")
        return value

    def integer(self, name: str, default: Optional[int] = None) -> int:
        value = self.number(name, float(default) if default is not None else None)
        integer_value = int(value)
        if value != integer_value:
            self._invalid(name, "必须是整数")
        return integer_value

    def has(self, name: str) -> bool:
        return name in self.data

    def _invalid(self, name: str, reason: str) -> None:
        raise TestStepConfigurationError(
            f"测试项 {self.item.item_id} ({self.item.name}) 参数 {name} {reason}"
        )


# 兼容早期项目中可能存在的内部导入。
_Parameters = StepParameters


def _status(passed: Optional[bool]) -> TestStatus:
    if passed is None:
        return TestStatus.MEASURED
    return TestStatus.PASSED if passed else TestStatus.FAILED


def _limit_mode(parameters: StepParameters, default: str) -> str:
    mode = parameters.text("LimitMode", default).lower()
    if mode not in {"minimum", "maximum", "inside", "outside"}:
        parameters._invalid("LimitMode", "只能是 minimum、maximum、inside 或 outside")
    return mode


def _interval_targets(parameters: StepParameters, value: Any = None) -> Tuple[float, float]:
    """读取合格目标中的 [下限, 上限]，供之间/之外判定使用。"""
    pair = parameters.data.get("idealValue") if value is None else value
    if not isinstance(pair, (list, tuple)) or len(pair) != 2:
        parameters._invalid("idealValue", "目标之间/之外需要两个数值：下限, 上限")
    numbers = []
    for member in pair:
        if isinstance(member, bool):
            parameters._invalid("idealValue", "两个目标值必须是有限数值")
        try:
            number = float(member)
        except (TypeError, ValueError):
            parameters._invalid("idealValue", "两个目标值必须是有限数值")
        if not math.isfinite(number):
            parameters._invalid("idealValue", "两个目标值必须是有限数值")
        numbers.append(number)
    lower, upper = numbers
    if lower > upper:
        parameters._invalid("idealValue", "下限不能大于上限")
    return lower, upper


def _numeric_bounds(
    parameters: StepParameters,
    default_mode: str,
    *,
    default_lower: Optional[float] = None,
    default_upper: Optional[float] = None,
) -> Tuple[Optional[float], Optional[float]]:
    mode = _limit_mode(parameters, default_mode)
    if mode in {"inside", "outside"}:
        return _interval_targets(parameters)
    lower = parameters.number("LowerLimit") if parameters.has("LowerLimit") else default_lower
    upper = parameters.number("UpperLimit") if parameters.has("UpperLimit") else default_upper
    if parameters.has("idealValue"):
        ideal = parameters.number("idealValue")
        if mode == "minimum" and lower is None:
            lower = ideal
        if mode == "maximum" and upper is None:
            upper = ideal
    if lower is None and upper is None:
        parameters._invalid("idealValue", "缺少判定门限；也可配置 LowerLimit/UpperLimit")
    if lower is not None and upper is not None and lower > upper:
        parameters._invalid("LowerLimit", "不能大于 UpperLimit")
    return lower, upper


def _passes_bounds(value: float, lower: Optional[float], upper: Optional[float], mode: str = "inside") -> bool:
    if mode == "outside":
        return value < lower or value > upper
    return (lower is None or value >= lower) and (upper is None or value <= upper)


def _expected_bounds(lower: Optional[float], upper: Optional[float]):
    if lower is not None and upper is not None:
        return {"minimum": lower, "maximum": upper}
    return lower if lower is not None else upper


def _bounds_text(lower: Optional[float], upper: Optional[float], unit: str, mode: str = "inside") -> str:
    if lower is not None and upper is not None:
        if mode == "outside":
            return f"要求小于 {lower:.3f} 或大于 {upper:.3f} {unit}"
        return f"要求 {lower:.3f}～{upper:.3f} {unit}"
    if lower is not None:
        return f"最低要求 {lower:.3f} {unit}"
    return f"最大允许 {upper:.3f} {unit}"


def numeric_result(
    item: TestItem,
    value: float,
    unit: str = "",
    *,
    minimum: Optional[float] = None,
    maximum: Optional[float] = None,
    mode: str = "inside",
    name: Optional[str] = None,
    message: str = "",
    measurements: Sequence[MeasurementPoint] = (),
    metadata: Optional[Dict[str, Any]] = None,
) -> TestResult:
    """用一行调用创建自定义步骤的数值结果，并自动完成上下限判定。"""
    numeric_value = float(value)
    if not math.isfinite(numeric_value):
        raise TestExecutionError(f"测试步骤 {item.step} 返回了无效数值: {value}")
    if minimum is not None and maximum is not None and minimum > maximum:
        raise TestExecutionError("结果下限不能大于上限")
    if mode not in {"minimum", "maximum", "inside", "outside"}:
        raise TestExecutionError(f"不支持的结果判定方向: {mode}")
    if mode == "outside" and (minimum is None or maximum is None):
        raise TestExecutionError("目标之外判定需要同时设置下限和上限")
    passed = None if minimum is None and maximum is None else _passes_bounds(
        numeric_value, minimum, maximum, mode
    )
    points = tuple(measurements)
    if not points:
        points = (
            MeasurementPoint(
                name=name or item.name,
                value=numeric_value,
                unit=unit,
                limit=maximum if maximum is not None else minimum,
                passed=passed,
                metadata={"minimum": minimum, "maximum": maximum},
            ),
        )
    return TestResult(
        item_id=item.item_id,
        name=item.name,
        step_name=item.step,
        status=_status(passed),
        value=numeric_value,
        unit=unit,
        expected=_expected_bounds(minimum, maximum),
        measurements=points,
        message=message or f"{name or item.name}: {numeric_value:.3f} {unit}".rstrip(),
        metadata=dict(metadata or {}),
    )


def _validate_analyzer_parameters(parameters: StepParameters, center_parameter: str) -> None:
    parameters.positive(center_parameter)
    parameters.positive("SASpan")
    parameters.number("SARLEV")
    if parameters.has("SARBWHz"):
        parameters.positive("SARBWHz")
    if parameters.has("SAVBWHz"):
        parameters.positive("SAVBWHz")
    for key in ("SARBWAuto", "SAVBWAuto"):
        if parameters.has(key) and type(parameters.data[key]) is not bool:
            parameters._invalid(key, "必须是布尔值")


def _path_loss(parameters: StepParameters) -> float:
    return parameters.non_negative("SSPathLoss", 0.0)


def _gain_measurement_parameters(parameters: StepParameters) -> List[StepParameters]:
    if not parameters.has("GainPoints"):
        return [parameters]
    points = []
    for index, point in enumerate(parameters.mapping_list("GainPoints"), start=1):
        merged = dict(parameters.data)
        merged.update(point)
        merged["name"] = str(point.get("name", f"增益点{index}"))
        points.append(StepParameters(TestItem(parameters.item.item_id, merged)))
    return points


class GainTestStep:
    """按 Delphi 变频增益法设置输入/输出频率并读取 Peak Marker。"""

    def validate(self, item: TestItem) -> None:
        parameters = StepParameters(item)
        _numeric_bounds(parameters, "minimum")
        parameters.non_negative("PresetTime", 0.8)
        parameters.non_negative("SettlingTime", 0.6)
        for point in _gain_measurement_parameters(parameters):
            point.positive("SSFreq")
            point.number("SSPow")
            _path_loss(point)
            _validate_analyzer_parameters(point, "SAMidFreq")

    def execute(self, item: TestItem, context: TestExecutionContext) -> TestResult:
        from autotesting.application.template_test_step import execute_template
        self.validate(item)
        return execute_template(item, context, "testGainSteps")


class GainFlatnessTestStep:
    """计算 CalcItem 所有增益测量点的最大值与最小值之差。"""

    def validate(self, item: TestItem) -> None:
        parameters = StepParameters(item)
        references = parameters.string_list("CalcItem")
        if any(parameters.has(key) for key in ("idealValue", "LowerLimit", "UpperLimit", "LimitMode")):
            _numeric_bounds(parameters, "maximum")

    def execute(self, item: TestItem, context: TestExecutionContext) -> TestResult:
        from autotesting.application.template_test_step import execute_template
        self.validate(item)
        return execute_template(item, context, "testDeltSteps")


def power_channels(item: TestItem) -> List[int]:
    value = item.parameters.get("PowerChannels")
    if type(value) is int:
        value = [value]
    if (not isinstance(value, (list, tuple)) or not value
            or any(type(channel) is not int or channel not in (1, 2, 3) for channel in value)):
        StepParameters(item)._invalid("PowerChannels", "请选择至少一个电源通道（1～3）")
    return list(dict.fromkeys(value))


def power_sample_issue(result: TestResult, channels: Sequence[int]) -> str:
    if result.status is TestStatus.ERROR:
        return "依赖项测试报错"
    errors = result.metadata.get("power_sample_errors", {})
    for channel in channels:
        if str(channel) in errors:
            return f"CH{channel} 功耗采样失败: {errors[str(channel)]}"
    samples = result.metadata.get("power_samples", [])
    if not samples or any(
        any(str(channel) not in sample["channels"] for channel in channels) for sample in samples
    ):
        return "缺少所选通道的功耗采样，请重测依赖项"
    return ""


class PowerConsumptionTestStep:
    """统计依赖项测试期间所选通道的总功耗，并保留各通道和原始采样。"""

    def validate(self, item: TestItem) -> None:
        parameters = StepParameters(item)
        parameters.string_list("CalcItem")
        if parameters.text("PowerStatistic") not in dict(POWER_STATISTICS).values():
            parameters._invalid("PowerStatistic", "只能是 maximum、minimum、average 或 range")
        power_channels(item)
        if any(parameters.has(key) for key in ("idealValue", "LowerLimit", "UpperLimit", "LimitMode")):
            _numeric_bounds(parameters, "maximum")

    def execute(self, item: TestItem, context: TestExecutionContext) -> TestResult:
        from autotesting.application.template_test_step import execute_template
        self.validate(item)
        return execute_template(item, context, "testPowerConsumptionSteps")


def _phase_noise_bounds(parameters: StepParameters, count: int):
    mode = _limit_mode(parameters, "maximum")
    if mode in {"inside", "outside"}:
        targets = parameters.data.get("idealValue")
        if (isinstance(targets, (list, tuple)) and targets
                and all(isinstance(pair, (list, tuple)) for pair in targets)):
            if len(targets) != count:
                parameters._invalid("idealValue", "目标值对数量必须与 PNOffsetsHz 一致")
            return mode, [_interval_targets(parameters, pair) for pair in targets]
        return mode, [_interval_targets(parameters)] * count
    limits = parameters.number_list("idealValue")
    if len(limits) != count:
        parameters._invalid("PNOffsetsHz", "数量必须与 idealValue 一致")
    return mode, [(limit, None) if mode == "minimum" else (None, limit) for limit in limits]


class PhaseNoiseTestStep:
    """使用 N9020A PNOISE/Log Plot 应用搜索载波并读取各频偏点。"""

    def validate(self, item: TestItem) -> None:
        parameters = StepParameters(item)
        parameters.positive("SSFreq")
        parameters.number("SSPow")
        offsets = parameters.number_list("PNOffsetsHz")
        if any(offset <= 0 for offset in offsets):
            parameters._invalid("PNOffsetsHz", "所有偏移点都必须大于 0")
        if len(offsets) != len(set(offsets)):
            parameters._invalid("PNOffsetsHz", "偏移点不能重复")
        _phase_noise_bounds(parameters, len(offsets))
        _limit_mode(parameters, "maximum")
        parameters.non_negative("SettlingTime", 0.1)
        parameters.non_negative("PhaseNoiseApplicationTime", 0.1)
        parameters.non_negative("PhaseNoiseConfigTime", 0.2)
        parameters.positive("CarrierSearchTime", 18.0)
        parameters.non_negative("MarkerSettlingTime", 0.05)

    def execute(self, item: TestItem, context: TestExecutionContext) -> TestResult:
        from autotesting.application.template_test_step import execute_template
        self.validate(item)
        return execute_template(item, context, "testPNSteps")


class SaturationPowerTestStep:
    """按 Delphi 方法递增输入，输出增量不大于阈值时记录饱和输出功率。"""

    def validate(self, item: TestItem) -> None:
        parameters = StepParameters(item)
        parameters.positive("SSFreq")
        start = parameters.number("SSStartPow")
        stop = parameters.number("SSStopPow")
        step = parameters.positive("SSPowStep")
        parameters.positive("SaturationDeltaDb", 0.25)
        _numeric_bounds(parameters, "minimum")
        parameters.non_negative("PresetTime", 0.8)
        parameters.non_negative("SettlingTime", 0.1)
        _path_loss(parameters)
        _validate_analyzer_parameters(parameters, "SAMidFreq")
        if stop < start:
            parameters._invalid("SSStopPow", "不能小于 SSStartPow")
        if math.floor((stop - start) / step + 1e-9) + 1 > 1001:
            parameters._invalid("SSPowStep", "扫描点数不能超过 1001")

    def execute(self, item: TestItem, context: TestExecutionContext) -> TestResult:
        from autotesting.application.template_test_step import execute_template
        self.validate(item)
        return execute_template(item, context, "testPowerSteps")


# 旧类名保留，避免现有扩展代码导入失败。
OutputP1dBTestStep = SaturationPowerTestStep


class Imd3TestStep:
    """使用单台信号源内部 ARB 双音和频谱仪 Delta Marker 测量 IMD。"""

    def validate(self, item: TestItem) -> None:
        parameters = StepParameters(item)
        parameters.positive("SSFreq")
        start = parameters.number("SSStartPow")
        stop = parameters.number("SSStopPow", -10.0)
        parameters.positive("SSPowStep", 0.5)
        parameters.positive("ToneSpacingHz")
        parameters.number("IMDTargetPower", 36.0)
        _numeric_bounds(parameters, "maximum", default_lower=-35.0)
        parameters.non_negative("MultitoneSetupTime", 2.0)
        parameters.non_negative("SettlingTime", 0.1)
        _validate_analyzer_parameters(parameters, "SAMidFreq")
        if stop < start:
            parameters._invalid("SSStopPow", "不能小于 SSStartPow")

    def execute(self, item: TestItem, context: TestExecutionContext) -> TestResult:
        from autotesting.application.template_test_step import execute_template
        self.validate(item)
        return execute_template(item, context, "testIMDSteps")


StepFunction = Callable[[TestItem, TestExecutionContext], Any]


@dataclass(frozen=True)
class _DeclaredFunctionStep:
    name: str
    function: StepFunction
    required_parameters: Tuple[str, ...]


_DECLARED_FUNCTION_STEPS: Dict[str, _DeclaredFunctionStep] = {}


class FunctionTestStep:
    def __init__(self, declaration: _DeclaredFunctionStep) -> None:
        self._declaration = declaration

    def validate(self, item: TestItem) -> None:
        parameters = StepParameters(item)
        for name in self._declaration.required_parameters:
            if not parameters.has(name):
                parameters._invalid(name, "缺少自定义步骤要求的参数")
        if parameters.has("LimitMode") and _limit_mode(parameters, "minimum") in {"inside", "outside"}:
            _numeric_bounds(parameters, "minimum")

    def execute(self, item: TestItem, context: TestExecutionContext) -> TestResult:
        self.validate(item)
        result = self._declaration.function(item, context)
        if isinstance(result, TestResult):
            return result
        if isinstance(result, bool):
            return TestResult(
                item_id=item.item_id,
                name=item.name,
                step_name=item.step,
                status=TestStatus.PASSED if result else TestStatus.FAILED,
                message=f"自定义步骤 {self._declaration.name} 返回 {'通过' if result else '不通过'}",
            )
        unit = ""
        value = result
        if isinstance(result, tuple) and len(result) == 2:
            value, unit = result
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            parameters = StepParameters(item)
            if not unit:
                if parameters.has("Unit"):
                    unit = parameters.text("Unit")
                elif parameters.has("unit"):
                    unit = parameters.text("unit")
            lower = upper = None
            if any(parameters.has(name) for name in ("idealValue", "LowerLimit", "UpperLimit", "LimitMode")):
                lower, upper = _numeric_bounds(parameters, "minimum")
            return numeric_result(
                item,
                value,
                str(unit),
                minimum=lower,
                maximum=upper,
                mode=_limit_mode(parameters, "minimum"),
            )
        raise TestExecutionError(
            f"自定义步骤 {self._declaration.name} 应返回数值、(数值, 单位)、bool 或 TestResult，"
            f"实际为 {type(result).__name__}"
        )


def test_step(function_or_name=None, *, required_parameters: Sequence[str] = ()):
    """声明一个可由 YAML 函数名直接调用的测试步骤。

    支持 ``@test_step``、``@test_step()`` 和 ``@test_step("yamlName")``。
    """

    def decorate(function: StepFunction, explicit_name: Optional[str] = None):
        name = str(explicit_name or function.__name__).strip()
        if not name:
            raise ValueError("自定义测试步骤名称不能为空")
        existing = _DECLARED_FUNCTION_STEPS.get(name)
        if existing is not None and existing.function is not function:
            raise ValueError(f"自定义测试步骤已声明: {name}")
        declaration = _DeclaredFunctionStep(
            name,
            function,
            tuple(str(parameter).strip() for parameter in required_parameters),
        )
        if any(not parameter for parameter in declaration.required_parameters):
            raise ValueError(f"自定义测试步骤 {name} 的必填参数名称不能为空")
        _DECLARED_FUNCTION_STEPS[name] = declaration
        return function

    if callable(function_or_name):
        return decorate(function_or_name)
    explicit_name = None if function_or_name is None else str(function_or_name)

    def decorator(function: StepFunction):
        return decorate(function, explicit_name)

    return decorator


def _load_custom_test_steps() -> None:
    importlib.import_module("autotesting.application.custom_test_steps")


def create_default_test_step_registry() -> TestStepRegistry:
    from autotesting.application.workflow_test_step import WorkflowTestStep

    registry = TestStepRegistry()
    registry.register("testGainSteps", GainTestStep())
    registry.register("testDeltSteps", GainFlatnessTestStep())
    registry.register("testPNSteps", PhaseNoiseTestStep())
    registry.register("testPowerSteps", SaturationPowerTestStep())
    registry.register("testIMDSteps", Imd3TestStep())
    registry.register("testPowerConsumptionSteps", PowerConsumptionTestStep())
    registry.register("testWorkflowSteps", WorkflowTestStep())
    _load_custom_test_steps()
    for declaration in _DECLARED_FUNCTION_STEPS.values():
        registry.register(declaration.name, FunctionTestStep(declaration))
    return registry
