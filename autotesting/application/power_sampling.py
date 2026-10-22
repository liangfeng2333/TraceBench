"""在依赖项执行期间采集电源功耗；采样故障不传递给原测试项。"""

import logging
import math
import time
from threading import Event, Thread
from typing import Callable, Sequence

from autotesting.application.rf_test_steps import PowerSupply


logger = logging.getLogger(__name__)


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
        values = {}
        for channel in self._channels:
            try:
                value = float(self._get_supply().measure_power(channel))
                if not math.isfinite(value) or value < 0:
                    raise ValueError(f"功耗读数无效: {value}")
                values[str(channel)] = value
            except Exception as exc:
                if str(channel) not in self.errors:
                    logger.warning("电源 CH%s 功耗采样失败，继续原测试项: %s", channel, exc)
                self.errors[str(channel)] = str(exc)
        self.samples.append({"elapsed_seconds": time.monotonic() - self._started_at, "channels": values})

    @property
    def metadata(self):
        if not self._channels:
            return {}
        return {"power_samples": self.samples, "power_sample_errors": self.errors,
                "power_sample_interval_seconds": self.INTERVAL_SECONDS}
