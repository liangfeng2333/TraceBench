"""在依赖项执行期间采集电源功耗；采样故障不传递给原测试项。"""

import logging
import math
import time
from threading import Event, Thread
from typing import Callable, Sequence

from autotesting.application.rf_test_steps import PowerSupply, TestExecutionCancelled
from autotesting.domain.models import PARALLEL_POWER_CHANNEL, POWER_SAMPLE_CHANNEL_LABELS, TRACK_POWER_CHANNEL
from autotesting.domain.test_results import TestStatus


logger = logging.getLogger(__name__)


def read_power_sample(get_supply, channels, started_at, *, check=None, skip_disabled=False):
    """读取一轮通道数据，保留每个失败通道的原因。"""
    values, errors, disabled = {}, {}, []
    for channel in channels:
        if check is not None:
            check()
        try:
            supply = get_supply()
            # 按仪器选择读数来源，统计和错误仍按项目配置的通道编号索引。
            sources = (channel,)
            if channel in (PARALLEL_POWER_CHANNEL, TRACK_POWER_CHANNEL):
                model = getattr(supply, "MODEL", "")
                if model == "DP832":
                    sources = (1, 2)
                elif model == "UDP3305S-E":
                    sources = (PARALLEL_POWER_CHANNEL,)
            readings = []
            for source in sources:
                if skip_disabled and not supply.is_output_enabled(source):
                    continue
                value = float(supply.measure_power(source))
                if not math.isfinite(value) or value < 0:
                    raise ValueError(f"功耗读数无效: {value}")
                readings.append(value)
            if not readings:
                disabled.append(channel)
            values[str(channel)] = math.fsum(readings)
        except Exception as exc:
            if check is not None and isinstance(exc, TestExecutionCancelled):
                raise
            errors[str(channel)] = str(exc) or type(exc).__name__
    return {"elapsed_seconds": time.monotonic() - started_at, "channels": values, "errors": errors,
            **({"configured_channels": list(channels), "disabled_channels": disabled} if skip_disabled else {})}


def select_power_samples(result, channels, point=""):
    """按统计项所选通道筛选完整轮次。"""
    if result.status is TestStatus.ERROR:
        return [], [], "依赖项测试报错"
    if point:
        samples = result.metadata.get("power_point_samples", {}).get(point, [])
        if not samples:
            return [], [], f"未取得功耗采样点「{point}」的读数"
    else:
        samples = result.metadata.get("power_samples", [])
    selected = [str(channel) for channel in channels]
    valid, invalid = [], []
    for sample in samples:
        required = selected or [str(channel) for channel in sample.get("configured_channels", sample["channels"])]
        if required and all(channel in sample["channels"] for channel in required):
            valid.append({**{key: value for key, value in sample.items() if key != "errors"},
                          "channels": {channel: sample["channels"][channel] for channel in required}})
        else:
            errors = {channel: sample.get("errors", {}).get(channel, "未取得读数")
                      for channel in required if channel not in sample["channels"]}
            invalid.append({**sample, "errors": errors})
    if valid:
        return valid, invalid, ""
    errors = result.metadata.get("power_sample_errors", {}) if not point else {}
    if invalid:
        errors = {**errors, **{key: value for sample in invalid for key, value in sample["errors"].items()}}
    details = "；".join(f"{POWER_SAMPLE_CHANNEL_LABELS.get(channel, f'CH{channel}')}: {errors[channel]}"
                       for channel in (selected or sorted(errors)) if channel in errors)
    label = f"「{point}」" if point else ""
    return valid, invalid, (f"{label}功耗采样失败（0 轮有效，{len(invalid)} 轮无效）: {details}"
                            if details else "缺少所选通道的功耗采样，请重测依赖项")


class PowerSampler:
    INTERVAL_SECONDS = 0.1

    def __init__(self, get_supply: Callable[[], PowerSupply], channels: Sequence[int]) -> None:
        self._get_supply = get_supply
        self._channels = tuple(channels)
        self._stop = Event()
        self._thread = None
        self._started_at = 0.0
        self.samples = []
        self.errors = {}

    def start(self) -> None:
        if not self._channels:
            return
        self._started_at = time.monotonic()
        self._sample()
        self._thread = Thread(target=self._run, name="power-sampler", daemon=True)
        self._thread.start()

    def stop(self, *, completed: bool) -> None:
        if self._thread is None:
            return
        self._stop.set()
        self._thread.join()
        if completed:
            self._sample()

    def _run(self) -> None:
        while not self._stop.wait(self.INTERVAL_SECONDS):
            self._sample()

    def _sample(self) -> None:
        sample = read_power_sample(self._get_supply, self._channels, self._started_at)
        for channel, error in sample["errors"].items():
            if channel not in self.errors:
                logger.warning("电源 %s 功耗采样失败，继续原测试项: %s",
                               POWER_SAMPLE_CHANNEL_LABELS.get(channel, f"CH{channel}"), error)
        self.errors.update(sample["errors"])
        self.samples.append(sample)

    @property
    def metadata(self):
        if not self._channels:
            return {}
        return {"power_samples": self.samples, "power_sample_errors": self.errors,
                "power_sample_interval_seconds": self.INTERVAL_SECONDS}
