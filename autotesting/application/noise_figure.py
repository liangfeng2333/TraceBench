"""噪声系数项目参数、工位设置和校准记录。"""

import math
from dataclasses import dataclass, field, replace
from datetime import datetime

from autotesting.domain.models import ConfigurationError
from drivers.scpi_instrument import InstrumentDriverError, NoiseFigureCalibrationInvalid


MAX_NOISE_FIGURE_POINTS = 10001


def _number(value, label):
    try:
        number = float(value) if not isinstance(value, bool) else math.nan
    except (TypeError, ValueError):
        number = math.nan
    if not math.isfinite(number):
        raise ConfigurationError(f"{label}必须是有限数值")
    return number


@dataclass(frozen=True)
class NoiseFigurePlan:
    rf_hz: tuple[float, ...]
    lo_hz: float
    averages: int

    @property
    def if_hz(self):
        return tuple(abs(frequency - self.lo_hz) for frequency in self.rf_hz)

    @classmethod
    def from_values(cls, frequencies_mhz, lo_mhz, averages):
        if not isinstance(frequencies_mhz, (list, tuple)) or not 1 <= len(frequencies_mhz) <= MAX_NOISE_FIGURE_POINTS:
            raise ConfigurationError(f"NF RF 频点须填写 1～{MAX_NOISE_FIGURE_POINTS} 个频率（MHz）")
        frequencies = tuple(sorted(_number(value, "NF RF 频率") * 1e6 for value in frequencies_mhz))
        if not all(0 < value <= 100e9 for value in frequencies) or len(set(frequencies)) != len(frequencies):
            raise ConfigurationError("NF RF 频点必须大于 0、不超过 100 GHz，且互不重复")
        lo = _number(lo_mhz, "NF 本振频率") * 1e6
        if not 0 <= lo <= 100e9 or lo and frequencies[0] <= lo <= frequencies[-1]:
            raise ConfigurationError("NF 本振必须在 0～100 GHz，且测量频点须全部位于本振同一侧")
        averages = _number(averages, "NF 平均次数")
        if not averages.is_integer() or not 1 <= averages <= 32767:
            raise ConfigurationError("NF 平均次数必须为 1～32767 的整数")
        return cls(frequencies, lo, int(averages))

    def covers(self, other):
        return (self.lo_hz == other.lo_hz and self.averages == other.averages
                and set(other.rf_hz).issubset(self.rf_hz))


@dataclass(frozen=True)
class NoiseFigureSettings:
    front_db: float | None = None
    rear_db: float | None = None
    cold_c: float | None = None
    front_c: float | None = None
    rear_c: float | None = None
    front_in_calibration: bool = False
    rear_in_calibration: bool = False
    fixture_id: str = ""
    cold_from_source: bool = False
    front_from_source: bool = False
    rear_from_source: bool = False
    state_paths: dict[str, str] = field(default_factory=dict)
    state_plan_keys: tuple[str, ...] = ()

    @classmethod
    def from_mapping(cls, data):
        if not isinstance(data, dict):
            return cls()
        values = {}
        for key in ("front_db", "rear_db", "cold_c", "front_c", "rear_c"):
            value = data.get(key)
            if isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value):
                values[key] = float(value)
        for key in ("front_in_calibration", "rear_in_calibration", "cold_from_source", "front_from_source", "rear_from_source"):
            values[key] = data.get(key) is True
        if isinstance(data.get("fixture_id"), str):
            values["fixture_id"] = data["fixture_id"].strip()
        if isinstance(data.get("state_paths"), dict):
            values["state_paths"] = {key: path.strip() for key, path in data["state_paths"].items()
                                     if isinstance(key, str) and isinstance(path, str) and path.strip()}
        if isinstance(data.get("state_plan_keys"), (list, tuple)):
            paths = values.get("state_paths", {})
            values["state_plan_keys"] = tuple(dict.fromkeys(key for key in data["state_plan_keys"]
                                                            if isinstance(key, str) and key in paths))
        return cls(**values)

    def resolve(self, main_front, main_rear):
        front = self._loss("前级", self.front_db, main_front, self.front_in_calibration)
        rear = self._loss("后级", self.rear_db, main_rear, self.rear_in_calibration)
        return NoiseFigureCorrection(front, rear, None if self.cold_from_source else self._kelvin(self.cold_c),
                                     self._kelvin(self.front_c) if front and not self.front_from_source else None,
                                     self._kelvin(self.rear_c) if rear and not self.rear_from_source else None,
                                     self.fixture_id, self.cold_from_source,
                                     front_from_source=bool(front and self.front_from_source),
                                     rear_from_source=bool(rear and self.rear_from_source))

    @staticmethod
    def _loss(label, manual, inherited, included):
        if included:
            return 0.0
        value = _number(inherited if manual is None else manual, f"NF {label}损耗")
        if not 0 <= value <= 200:
            raise ConfigurationError(f"NF {label}须使用 0～200 dB 的实际损耗；可选择手动输入")
        return value

    @staticmethod
    def _kelvin(value):
        if value is None:
            return None
        kelvin = _number(value, "温度") + 273.15
        if kelvin <= 0:
            raise ConfigurationError("温度必须高于绝对零度")
        return kelvin


@dataclass(frozen=True)
class NoiseFigureCorrection:
    front_db: float
    rear_db: float
    cold_k: float | None
    front_k: float | None
    rear_k: float | None
    fixture_id: str = ""
    cold_from_source: bool = False
    front_from_source: bool = False
    rear_from_source: bool = False


@dataclass(frozen=True)
class NoiseFigureCalibration:
    instrument: object
    plan: NoiseFigurePlan
    correction: NoiseFigureCorrection
    token: object
    completed_at: datetime
    restorable: bool = False
    state_path: str | None = None
    state_plan: NoiseFigurePlan | None = None

    def covers(self, analyzer, plan, fixture_id):
        return (self.instrument is getattr(analyzer, "raw", analyzer) and self.plan.covers(plan)
                and self.correction.fixture_id == fixture_id)


class NoiseFigureService:
    def __init__(self):
        self.settings = NoiseFigureSettings()
        self.calibrations = ()

    @staticmethod
    def supports(analyzer):
        return (analyzer is not None and getattr(analyzer, "supports_noise_figure", True)
                and callable(getattr(analyzer, "calibrate_noise_figure", None))
                and callable(getattr(analyzer, "measure_noise_figure", None)))

    @staticmethod
    def supports_batch(analyzer):
        return bool(getattr(analyzer, "supports_noise_figure_batch", False))

    @classmethod
    def supports_state_recall(cls, analyzer):
        return cls.supports(analyzer) and callable(getattr(analyzer, "load_noise_figure_state", None))

    def calibration_for(self, analyzer, plan, fixture_id):
        return next((entry for entry in reversed(self.calibrations) if entry.covers(analyzer, plan, fixture_id)), None)

    @staticmethod
    def _driver_method(analyzer, name):
        method = getattr(analyzer, name, None)
        if not callable(method):
            raise ConfigurationError("当前频谱仪驱动不支持 NF 测量")
        return method

    def calibrate_groups(self, analyzer, plans, correction, *, state_paths=None, use_state_plans=()):
        if not plans:
            raise ConfigurationError("没有可校准的 NF 频点组")
        if len(plans) > 1 and not self.supports_batch(analyzer):
            raise ConfigurationError("当前频谱仪驱动只支持逐组校准")
        state_paths = state_paths or {}
        if state_paths and not self.supports_state_recall(analyzer):
            raise ConfigurationError("当前频谱仪驱动不支持载入 NF State")
        instrument = getattr(analyzer, "raw", analyzer)
        retained = tuple(entry for entry in self.calibrations if entry.restorable and entry.instrument is instrument
                         and entry.correction.fixture_id == correction.fixture_id and entry.plan not in plans)
        self.calibrations = retained
        save_state = len(plans) > 1 or bool(retained)
        options = {"save_state": True} if save_state else {}
        calibrate = self._driver_method(analyzer, "calibrate_noise_figure")
        results = []
        for plan in plans:
            state_path = state_paths.get(plan)
            use_state_plan = bool(state_path) and plan in use_state_plans
            try:
                if state_path:
                    recall_options = {"use_state_plan": True} if use_state_plan else {}
                    token = analyzer.load_noise_figure_state(plan, state_path, **recall_options)
                else:
                    token = calibrate(plan, correction, **options)
            except InstrumentDriverError as exc:
                if len(plans) == 1:
                    raise
                action = "载入 State" if state_path else "校准"
                raise InstrumentDriverError(f"本振 {plan.lo_hz / 1e6:g} MHz {action}失败：{exc}") from exc
            state_plan = None
            if use_state_plan:
                frequencies, averages = token.state_plan
                state_plan = replace(plan, rf_hz=frequencies, averages=averages)
            results.append(NoiseFigureCalibration(instrument, plan, correction, token, datetime.now(),
                                                  save_state or bool(state_path), state_path, state_plan))
        automatic_states = tuple((entry.plan, entry.token) for entry in results if entry.restorable and not entry.state_path)
        if automatic_states:
            verify = self._driver_method(analyzer, "verify_noise_figure_calibrations")
            verify(automatic_states)
        return tuple(results)

    def measure(self, analyzer, plan, correction, check_cancelled):
        measure = self._driver_method(analyzer, "measure_noise_figure")
        calibration = self.calibration_for(analyzer, plan, correction.fixture_id)
        if calibration is None:
            raise ConfigurationError("当前 NF 频点、接收机或工装没有匹配的校准，请打开「噪声校准」")
        try:
            values = measure(calibration.plan, calibration.token, check_cancelled=check_cancelled,
                             correction=None if calibration.state_path else correction)
        except NoiseFigureCalibrationInvalid:
            self.calibrations = tuple(entry for entry in self.calibrations if entry is not calibration)
            raise
        if not calibration.state_path:
            self.calibrations = tuple(replace(entry, correction=correction) if entry is calibration else entry
                                      for entry in self.calibrations)
        if calibration.state_plan is not None:
            return values
        by_frequency = dict(zip(calibration.plan.rf_hz, values, strict=True))
        return tuple(by_frequency[frequency] for frequency in plan.rf_hz)
