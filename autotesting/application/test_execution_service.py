"""按项目 YAML 顺序调度已注册的射频测试步骤。"""

import logging
import math
import time
from datetime import datetime
from collections import OrderedDict
from copy import deepcopy
from dataclasses import replace
from threading import Event
from typing import Callable, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

from autotesting.application.config_service import ConfigService
from autotesting.application.instrument_connection_service import InstrumentConnectionService
from autotesting.application.rf_test_steps import (
    SignalSource,
    TestExecutionContext,
    TestExecutionCancelled,
    MissingTestDependencyError,
    TestStepRegistry,
    create_default_test_step_registry,
)
from autotesting.application.power_sampling import PowerSampler, select_power_samples
from autotesting.application.instrument_state import InstrumentStateManager
from autotesting.application.noise_figure import NoiseFigureService
from autotesting.application.workflow_modules import walk_nodes, workflow_dependencies
from autotesting.application.ports import SerialCommandSender, WorkflowPrompt
from autotesting.domain.models import (
    ConfigurationError, DP832_CHANNEL_LIMITS, PARALLEL_POWER_LIMITS, PARALLEL_POWER_CHANNEL, POWER_CONTROL_CHANNELS, PowerControl,
    ProjectConfig, TestItem, parse_serial_commands,
)
from autotesting.domain.test_results import TestResult, TestStatus


logger = logging.getLogger(__name__)


class TestExecutionService:
    """把配置中的 ``steps`` 名称解析并执行，保存同一轮测试的依赖结果。"""

    def __init__(
        self,
        config_service: ConfigService,
        instruments: InstrumentConnectionService,
        registry: Optional[TestStepRegistry] = None,
        second_signal_source: Optional[SignalSource] = None,
        sleep: Optional[Callable[[float], None]] = None,
        is_cancelled: Optional[Callable[[], bool]] = None,
        serial_command_sender: Optional[SerialCommandSender] = None,
    ) -> None:
        self._config_service = config_service
        self._instruments = InstrumentStateManager(instruments, self._wait)
        self._registry = registry or create_default_test_step_registry()
        self._second_signal_source = second_signal_source
        self._sleep = sleep
        self._is_cancelled = is_cancelled
        self._serial_command_sender = serial_command_sender
        self._workflow_prompt: Optional[WorkflowPrompt] = None
        self._cancel_event = Event()
        self._analyzer_amplitude_offset_db = 0.0
        self._front_attenuation_db = 0.0
        self._measurement_delay_seconds = 0.0
        self._results: "OrderedDict[str, TestResult]" = OrderedDict()
        self.noise_figure = NoiseFigureService()

    @property
    def available_steps(self) -> Tuple[str, ...]:
        return self._registry.names

    @property
    def results(self) -> Dict[str, TestResult]:
        return dict(self._results)

    def clear_results(self) -> None:
        self._results.clear()

    def begin_test_session(self) -> None:
        self._instruments.begin_test_session()

    def finish_test_session(self) -> List[str]:
        """忽略测试取消标志，逐台恢复校准及 Local，然后清除配置缓存。"""
        return self._instruments.finish_test_session()

    def calibrate_noise_figure(self, plan, correction):
        return self.calibrate_noise_figure_groups((plan,), correction)[0]

    def calibrate_noise_figure_groups(self, plans, correction, *, state_paths=None, use_state_plans=()):
        self.begin_test_session()
        try:
            analyzer = self._instruments.spectrum_analyzer()
            return self.noise_figure.calibrate_groups(analyzer, plans, correction, state_paths=state_paths,
                                                      use_state_plans=use_state_plans)
        finally:
            for warning in self.finish_test_session():
                logger.warning("NF 校准后归还仪器：%s", warning)

    def set_serial_command_sender(self, sender: SerialCommandSender) -> None:
        self._serial_command_sender = sender

    def request_cancel(self) -> None:
        """可由界面线程调用，唤醒正在等待的测试线程。"""
        self._cancel_event.set()

    def set_workflow_prompt(self, prompt: WorkflowPrompt) -> None:
        self._workflow_prompt = prompt

    def reset_cancellation(self) -> None:
        """只在上一任务完成、准备启动下一轮时重置。"""
        self._cancel_event.clear()

    def _cancelled(self) -> bool:
        return self._cancel_event.is_set() or bool(self._is_cancelled and self._is_cancelled())

    def _check_cancelled(self) -> None:
        if self._cancelled():
            raise TestExecutionCancelled("测试已取消")

    def _wait(self, seconds: float) -> None:
        self._check_cancelled()
        if self._sleep is not None:
            self._sleep(seconds)
        else:
            deadline = time.monotonic() + seconds
            while True:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    break
                self._cancel_event.wait(min(remaining, 0.05))
                self._check_cancelled()
        self._check_cancelled()

    @property
    def analyzer_amplitude_offset_db(self) -> float:
        return self._analyzer_amplitude_offset_db

    def set_analyzer_amplitude_offset_db(self, offset_db: float) -> None:
        """设置后续测试写入频谱仪的后级衰减补偿。"""
        value = float(offset_db)
        if not math.isfinite(value) or not -200.0 <= value <= 200.0:
            raise ValueError(f"后级衰减补偿必须在 -200～200 dB 范围内: {offset_db}")
        self._analyzer_amplitude_offset_db = value

    @property
    def front_attenuation_db(self) -> float:
        return self._front_attenuation_db

    def set_front_attenuation_db(self, attenuation_db: float) -> None:
        """设置增益测量使用的前级衰减补偿。"""
        value = float(attenuation_db)
        if not math.isfinite(value) or not -200.0 <= value <= 200.0:
            raise ValueError(f"前级衰减补偿必须在 -200～200 dB 范围内: {attenuation_db}")
        self._front_attenuation_db = value

    @property
    def measurement_delay_seconds(self) -> float:
        return self._measurement_delay_seconds

    def set_measurement_delay_seconds(self, seconds: float) -> None:
        """设置额外测量稳定等待，精度为 0.01 秒。"""
        value = float(seconds)
        if not math.isfinite(value) or not 0.0 <= value <= 5.0:
            raise ValueError("测试延时必须在 0～5 秒范围内")
        centiseconds = round(value * 100)
        if not math.isclose(value * 100, centiseconds, abs_tol=1e-9):
            raise ValueError("测试延时最多保留两位小数")
        self._measurement_delay_seconds = centiseconds / 100.0

    def result(self, item_id: str) -> TestResult:
        try:
            return self._results[item_id]
        except KeyError as exc:
            raise ConfigurationError(f"测试项尚无执行结果: {item_id}") from exc

    def calculate_power_results(self, source_id: str, *, pn="") -> Dict[str, TestResult]:
        """仅用本轮缓存计算相关功耗单元格，不执行测试项的电源、串口或仪器动作。"""
        from autotesting.application.rf_test_steps import PowerConsumptionTestStep
        from autotesting.application.workflow_test_step import WorkflowTestStep

        items = self._config_service.list_test_items()
        updates = {}
        for item, dependencies in self._related_power_items(source_id, items):
            try:
                if not self._can_calculate_power_automatically(item):
                    continue
                self._validate_dependencies(dependencies, items, self._results)
                step = PowerConsumptionTestStep() if item.step == "testPowerConsumptionSteps" else WorkflowTestStep()
                context = TestExecutionContext(instruments=None, results_by_id=deepcopy(self._results),
                                                pn=str(pn), run_started_at=datetime.now(),
                                                is_cancelled=self._cancelled, deadline=time.monotonic() + 2)
                result = step.execute(item, context)
                updates[item.item_id] = replace(result, metadata={**result.metadata, "automatic_power_update": True})
            except TestExecutionCancelled:
                return {}
            except MissingTestDependencyError:
                continue
            except Exception as exc:
                logger.warning("自动更新功耗 %s 失败: %s", item.item_id, exc)
        return updates

    def pending_power_results(self, source_id: str, updates: Mapping[str, TestResult]) -> Dict[str, str]:
        """提供本次源项执行后仍不能自动更新的功耗项及原因。"""
        items = self._config_service.list_test_items()
        pending = {}
        for item, dependencies in self._related_power_items(source_id, items):
            if item.item_id in updates:
                continue
            try:
                self._validate_dependencies(dependencies, items, self._results)
            except MissingTestDependencyError as exc:
                pending[item.item_id] = str(exc)
            else:
                pending[item.item_id] = ("功耗统计未完成" if self._can_calculate_power_automatically(item)
                                         else "依赖项已重测，请重新执行功耗项")
        return pending

    @staticmethod
    def _can_calculate_power_automatically(item):
        if item.step == "testPowerConsumptionSteps":
            return True
        workflow = item.parameters["Workflow"]
        if workflow.get("cleanup"):
            return False
        pure_actions = {
            "group", "set", "if", "for_each", "for_range", "for_table", "repeat", "break",
            "append", "statistic", "statistic_input", "collect", "channel_samples", "power_samples",
            "sample", "result", "output", "record", "guard", "dependency_value", "dependency_values",
        }
        nodes = list(walk_nodes(workflow))
        return (all(node["action"] in pure_actions for node in nodes)
                and any(node["action"] == "collect" and node["kind"] == "power" for node in nodes))

    def _related_power_items(self, source_id, items):
        for item in items:
            if (item.is_button_test or item.item_id == source_id
                    or item.step not in {"testPowerConsumptionSteps", "testWorkflowSteps"}):
                continue
            try:
                dependencies = workflow_dependencies(item)
                if any(dep.needs_power and self._resolve_dependency(dep.reference, items).item_id == source_id
                       for dep in dependencies):
                    yield item, dependencies
            except Exception as exc:
                logger.warning("读取功耗依赖 %s 失败: %s", item.item_id, exc)

    def execute_item(self, item_id: str, *, on_workflow_event=None, pn="") -> TestResult:
        item = self._config_service.get_test_item(item_id)
        return self.execute_test_item(item, on_workflow_event=on_workflow_event, pn=pn)

    def validate_configuration(
        self, item_ids: Optional[Iterable[str]] = None, *, config: Optional[ProjectConfig] = None,
    ) -> Dict[str, str]:
        """只校验步骤名和 YAML 参数，不访问仪器、不发送任何 SCPI 指令。"""
        all_items = config.test_items if config is not None else self._config_service.list_test_items()
        configured_items = self._select_configured_items(item_ids, all_items)
        return self._validate_plan(configured_items, all_items, {})

    def validate_execution_plan(
        self, item_ids: Iterable[str], *, allow_missing_dependencies: bool = False,
    ) -> Dict[str, str]:
        """校验执行计划；可将缺少依赖的检查推迟到对应项目实际执行时。"""
        all_items = self._config_service.list_test_items()
        return self._validate_plan(
            self._select_configured_items(item_ids, all_items), all_items, self._results,
            allow_missing_dependencies=allow_missing_dependencies,
        )

    def _validate_plan(
        self, items: Sequence[TestItem], all_items: Sequence[TestItem],
        cached: Mapping[str, TestResult],
        *, allow_missing_dependencies: bool = False,
    ) -> Dict[str, str]:
        issues: Dict[str, str] = {}
        positions = {item.item_id: index for index, item in enumerate(items)}
        for index, item in enumerate(items):
            try:
                if not item.step:
                    raise ConfigurationError(f"测试项 {item.item_id} 未配置 steps")
                self._registry.resolve(item.step).validate(item)
                policy = item.parameters.get("InstrumentInitialization", item.parameters.get("Workflow", {}).get("initialization", "auto"))
                if policy not in {"auto", "always"}:
                    raise ConfigurationError("仪器初始化策略必须是 auto 或 always")
                dependencies = workflow_dependencies(item)
                if not allow_missing_dependencies:
                    self._validate_dependencies(dependencies, all_items, cached,
                                                positions=positions, index=index, issues=issues)
            except Exception as exc:
                issues[item.item_id] = str(exc)
        return issues

    def _validate_dependencies(self, dependencies, all_items, cached, *, positions=None, index=0, issues=()):
        positions = positions or {}
        for request in dependencies:
            reference, channels, point = request.reference, request.channels, request.power_point
            try:
                dependency = self._resolve_dependency(reference, all_items)
            except ConfigurationError as exc:
                raise MissingTestDependencyError(str(exc)) from exc
            if dependency.is_button_test:
                raise MissingTestDependencyError(f"按钮测试项 {dependency.item_id} 不保存结果，不能作为依赖项")
            if point:
                from autotesting.application.workflow_inputs import resolve_inputs
                from autotesting.application.workflow_modules import resolve_parameters

                workflow = dependency.parameters.get("Workflow", {}) if dependency.step == "testWorkflowSteps" else {}
                sample = next((node for node in walk_nodes(workflow) if node["action"] == "power_sample"
                               and node["point"].strip() == point), None)
                if sample is None:
                    raise MissingTestDependencyError(f"依赖项 {reference} 未配置功耗采样点「{point}」")
                configured_channels = resolve_parameters(sample["channels"],
                    resolve_inputs(workflow, dependency.parameters.get("WorkflowInputs")))
                if type(configured_channels) is int:
                    configured_channels = [configured_channels]
                if not set(channels).issubset(configured_channels):
                    raise MissingTestDependencyError(f"依赖项 {reference} 的采样点「{point}」未覆盖所选通道")
            if dependency.item_id in positions:
                if positions[dependency.item_id] >= index:
                    raise MissingTestDependencyError(f"依赖项 {reference} 必须在前面执行")
                if dependency.item_id in issues:
                    raise MissingTestDependencyError(f"依赖项 {reference} 的配置无效")
            else:
                result = cached.get(dependency.item_id)
                if result is None or result.status is TestStatus.ERROR:
                    raise MissingTestDependencyError(f"依赖项 {reference} 本轮没有有效结果")
                if request.needs_power:
                    _, _, issue = select_power_samples(result, channels, point)
                    if issue:
                        error = MissingTestDependencyError(f"依赖项 {reference}: {issue}")
                        error.waiting_for_power_sample = bool(point)
                        raise error
                elif result.value is None:
                    raise MissingTestDependencyError(f"依赖项 {reference} 没有有效数值")

    @staticmethod
    def _resolve_dependency(reference: str, items: Sequence[TestItem]) -> TestItem:
        matches = [item for item in items if item.item_id == reference]
        if not matches:
            matches = [item for item in items if item.name == reference]
        if len(matches) != 1:
            raise ConfigurationError(f"依赖项不存在或名称不唯一: {reference}；请使用测试项 ID")
        return matches[0]

    def execute_test_item(self, item: TestItem, *, on_workflow_event=None, pn="") -> TestResult:
        # 重测立即使旧结果及依赖它的计算结果失效。
        if not item.is_button_test:
            self._invalidate_results_from(item)
        self._instruments.begin_item(item.parameters.get("InstrumentInitialization", item.parameters.get("Workflow", {}).get("initialization", "auto")))
        sampler = PowerSampler(lambda: self._instruments.power_supply(), [] if item.is_button_test else self._sampling_channels(item))
        context_arguments = {
            "instruments": self._instruments,
            "results_by_id": deepcopy(self._results) if item.is_button_test else self._results,
            "second_signal_source": self._second_signal_source,
            "analyzer_amplitude_offset_db": self._analyzer_amplitude_offset_db,
            "front_attenuation_db": self._front_attenuation_db,
            "measurement_delay_seconds": self._measurement_delay_seconds,
            "sleep": self._wait,
            "is_cancelled": self._cancelled,
            "serial_command_sender": self._serial_command_sender,
            "on_workflow_event": on_workflow_event,
            "workflow_prompt": self._workflow_prompt,
            "noise_figure": self.noise_figure,
            "pn": str(pn),
            "run_started_at": datetime.now(),
        }
        result = None
        try:
            self._check_cancelled()
            if not item.step:
                raise ConfigurationError(f"测试项 {item.item_id} 未配置 steps")
            step = self._registry.resolve(item.step)
            self._validate_dependencies(workflow_dependencies(item),
                                        self._config_service.list_test_items(), self._results)
            power_off = self._control_power(item, item.power_on, enabled=True)
            self._check_cancelled()
            self._send_serial_commands(item, "BeforeTestCommands")
            completed = False
            try:
                sampler.start()
                self._check_cancelled()
                result = step.execute(item, TestExecutionContext(**context_arguments))
                self._check_cancelled()
                completed = result.status is not TestStatus.ERROR
            finally:
                sampler.stop(completed=completed)
            self._check_cancelled()
            result = replace(result, metadata={**result.metadata, **sampler.metadata})
            if completed:
                self._send_serial_commands(item, "AfterTestCommands")
                self._control_power(item, power_off, enabled=False)
        except Exception as exc:
            self._instruments.invalidate(self._instruments.touched, "测试报错或取消")
            failed_result = replace(
                TestResult.error_result(item.item_id, item.name, item.step, str(exc)),
                metadata={**(result.metadata if result is not None else {}),
                          **getattr(exc, "workflow_metadata", {}), **sampler.metadata,
                          **({"missing_dependencies": [str(exc)]} if isinstance(exc, MissingTestDependencyError) else {}),
                          "instrument_actions": list(self._instruments.events)},
                measurements=getattr(exc, "workflow_measurements", result.measurements if result is not None else ()),
            )
            if not item.is_button_test:
                self._results[item.item_id] = failed_result
            if isinstance(exc, MissingTestDependencyError):
                exc.workflow_metadata = failed_result.metadata
                logger.warning("测试项 %s 缺少依赖，跳过并继续后续测试: %s", item.item_id, exc)
            raise
        result = replace(result, metadata={**result.metadata, "instrument_actions": list(self._instruments.events)})
        if not item.is_button_test:
            self._results[item.item_id] = result
        return result

    def _send_serial_commands(self, item: TestItem, key: str) -> None:
        self._check_cancelled()
        if self._serial_command_sender is None:
            return
        commands = parse_serial_commands(item.parameters.get(key))
        if commands:
            try:
                self._serial_command_sender.send_commands(commands, is_cancelled=self._cancelled)
            except Exception as exc:
                self._check_cancelled()
                raise RuntimeError(f"测试项 {item.item_id} 的 {key} 发送失败: {exc}") from exc
        self._check_cancelled()

    def _sampling_channels(self, item: TestItem) -> List[int]:
        channels = set()
        all_items = self._config_service.list_test_items()
        for consumer in all_items:
            try:
                for dep in workflow_dependencies(consumer):
                    if dep.channels and not dep.power_point and self._resolve_dependency(dep.reference, all_items).item_id == item.item_id:
                        channels.update(dep.channels)
            except (ValueError, TypeError, RuntimeError):
                # 无效功耗配置由预检报告，不影响被依赖的原测试项。
                continue
        return sorted(channels)

    @staticmethod
    def _power_plan(model, on: PowerControl, off: PowerControl):
        channels = {entry.channel: entry for entry in on.channel_controls}
        mode = on.mode
        para = PARALLEL_POWER_CHANNEL
        if not mode:
            if para in channels:
                mode = "parallel"
                if model == "DP832":
                    mode = "track"
                    pair = channels.pop(para)
                    limit = None if pair.current is None else pair.current / 2
                    for ch in (1, 2):
                        channels[ch] = replace(pair, channel=ch, current=limit)
            elif model in ("DP832", "UDP3305S-E") and channels.keys() & {1, 2}:
                mode = "independent"
                if {1, 2} <= channels.keys() and channels[1].voltage == channels[2].voltage:
                    if model == "DP832":
                        mode = "track"
                    else:
                        mode = "parallel"
                        first, second = channels.pop(1), channels.pop(2)
                        if (first.current is None) != (second.current is None):
                            raise ConfigurationError("自动并联要求 CH1、CH2 限流同时填写或同时留空")
                        total = None if first.current is None else first.current + second.current
                        channels[para] = replace(first, channel=para, current=total)
        if mode in ("parallel", "track"):
            limits = DP832_CHANNEL_LIMITS if mode == "track" else {para: PARALLEL_POWER_LIMITS, 3: (6, 3)}
            for ch, entry in channels.items():
                volts, amps = limits[ch]
                if entry.voltage > volts or (entry.current is not None and entry.current > amps):
                    if ch == para:
                        raise ConfigurationError("PARA 总限流不能超过 10 A")
                    raise ConfigurationError(f"{model} {POWER_CONTROL_CHANNELS[ch]} 超出 {volts:g} V / {amps:g} A 上限")
            if off.enabled:
                outputs = []
                for entry in off.channel_controls:
                    if mode == "parallel" and entry.channel in (1, 2):
                        if not any(x.channel == para for x in outputs):
                            outputs.append(replace(entry, channel=para))
                    elif mode == "track" and entry.channel == para:
                        outputs.extend(replace(entry, channel=ch) for ch in (1, 2))
                    else:
                        outputs.append(entry)
                off = replace(off, channels=tuple(outputs))
        return mode, tuple(channels.values()), off

    def _control_power(self, item: TestItem, control: PowerControl, *, enabled: bool) -> PowerControl:
        off = item.power_off
        if not control.enabled or not item.power_config_enabled:
            return off
        channels = control.channel_controls
        mode = control.mode
        try:
            supply = self._instruments.power_supply()
        except ConnectionError as exc:
            logger.info("测试项 %s 电源未连接，跳过电源配置: %s", item.item_id, exc)
            # 本项未接管电源，结束时也不操作中途接入的设备。
            return PowerControl()
        except Exception as exc:
            selected = {c.channel for c in channels}
            if enabled and (mode or PARALLEL_POWER_CHANNEL in selected or {1, 2} <= selected):
                raise RuntimeError(f"测试前获取电源失败: {exc}") from exc
            logger.warning("测试项 %s 获取电源失败，继续测试: %s", item.item_id, exc)
            return off
        if enabled:
            model = getattr(supply, "MODEL", "")
            mode, channels, off = self._power_plan(model, control, off)
            if mode:
                try:
                    if model == "UDP3305S-E":
                        supply.set_power_mode(mode, preserve_outputs=True)
                    else:
                        supply.set_power_mode(mode)
                except Exception as exc:
                    raise RuntimeError(f"{model} 切换电源模式 {mode} 失败: {exc}") from exc
        ready = []
        for channel in channels:
            try:
                if enabled:
                    if mode != "track" or channel.channel != 2:
                        supply.set_voltage(channel.channel, channel.voltage)
                    if channel.current is not None:
                        supply.set_current(channel.channel, channel.current)
                ready.append(channel.channel)
            except Exception as exc:
                if mode:
                    raise RuntimeError(f"配置电源 {POWER_CONTROL_CHANNELS[channel.channel]} 失败: {exc}") from exc
                logger.warning("测试项 %s 配置电源 %s 失败，继续测试: %s",
                               item.item_id, POWER_CONTROL_CHANNELS[channel.channel], exc)
        attempted = []
        for channel in ready:
            try:
                if enabled:
                    if supply.is_output_enabled(channel) is True:
                        continue
                    attempted.append(channel)
                supply.set_output(channel, enabled)
            except Exception as exc:
                if enabled and mode:
                    for paired in attempted:
                        try:
                            supply.set_output(paired, False)
                        except Exception as rollback_exc:
                            logger.warning("关闭电源 %s 失败: %s", POWER_CONTROL_CHANNELS[paired], rollback_exc)
                    raise RuntimeError(f"开启电源 {POWER_CONTROL_CHANNELS[channel]} 失败: {exc}") from exc
                logger.warning("测试项 %s 控制电源 %s 失败: %s", item.item_id, POWER_CONTROL_CHANNELS[channel], exc)
        return off

    def _invalidate_results_from(self, item: TestItem) -> None:
        self.invalidate_results_for_items((item,))

    def invalidate_results_for_items(self, items: Sequence[TestItem]) -> None:
        invalid_ids = {item.item_id for item in items}
        invalid_names = {item.name for item in items}
        if not invalid_ids or not self._results:
            return
        candidates = self._config_service.list_test_items()
        changed = True
        while changed:
            changed = False
            for candidate in candidates:
                if candidate.item_id in invalid_ids:
                    continue
                try:
                    references = [dep.reference for dep in workflow_dependencies(candidate)]
                except (ConfigurationError, TypeError, KeyError):
                    continue
                if any(reference in invalid_ids or reference in invalid_names for reference in references):
                    invalid_ids.add(candidate.item_id)
                    invalid_names.add(candidate.name)
                    changed = True
        for item_id in invalid_ids:
            self._results.pop(item_id, None)

    def execute_items(
        self,
        item_ids: Optional[Iterable[str]] = None,
        continue_on_error: bool = False,
    ) -> List[TestResult]:
        selected_items = self._select_configured_items(item_ids)
        if item_ids is None:
            selected_items = [item for item in selected_items if not item.is_button_test]
        elif any(item.is_button_test for item in selected_items):
            raise ConfigurationError("按钮测试项只能通过对应按钮单独执行")
        issues = self.validate_execution_plan(
            (item.item_id for item in selected_items), allow_missing_dependencies=True,
        )
        if issues:
            raise ConfigurationError("；".join(f"{key}: {message}" for key, message in issues.items()))

        results = []
        for item in selected_items:
            try:
                result = self.execute_test_item(item)
            except TestExecutionCancelled:
                raise
            except MissingTestDependencyError:
                result = self._results[item.item_id]
            except Exception as exc:
                if not continue_on_error:
                    raise
                result = self._results.get(item.item_id) or TestResult.error_result(item.item_id, item.name, item.step, str(exc))
                self._results[item.item_id] = result
            results.append(result)
        return results

    def _select_configured_items(
        self,
        item_ids: Optional[Iterable[str]],
        configured_items: Optional[Sequence[TestItem]] = None,
    ) -> List[TestItem]:
        configured_items = list(configured_items) if configured_items is not None else self._config_service.list_test_items()
        if item_ids is None:
            return configured_items
        requested = list(dict.fromkeys(item_ids))
        items_by_id = {item.item_id: item for item in configured_items}
        unknown = sorted(set(requested).difference(items_by_id))
        if unknown:
            raise ConfigurationError(f"项目中不存在测试项: {', '.join(unknown)}")
        return [items_by_id[item_id] for item_id in requested]
