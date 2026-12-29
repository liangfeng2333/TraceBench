"""噪声系数项目参数、工位设置和校准记录。"""

import json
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


def state_key(instrument_key, fixture_id, plan):
    return json.dumps([instrument_key, fixture_id, plan.lo_hz, plan.averages, plan.rf_hz], separators=(",", ":"))


@dataclass(frozen=True)
class SavedState:
    path: str
    timestamp: str
    receiver: tuple[str, ...]


@dataclass(frozen=True)
class StateSource:
    plan: NoiseFigurePlan
    path: str
    saved: SavedState | None
    use_plan: bool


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
    history: dict[str, tuple[SavedState, ...]] = field(default_factory=dict)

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
        history = {}
        if isinstance(data.get("history"), dict):
            for key, rows in data["history"].items():
                if not isinstance(key, str) or not isinstance(rows, (list, tuple)):
                    continue
                valid = []
                for row in rows:
                    if isinstance(row, SavedState):
                        row = vars(row)
                    try:
                        saved = SavedState(row["path"], row["timestamp"], tuple(row["receiver"]))
                        datetime.fromisoformat(saved.timestamp)
                        if isinstance(saved.path, str) and saved.path.lower().endswith(".state"):
                            valid.append(saved)
                    except (ValueError, KeyError, TypeError):
                        continue
                if valid:
                    history[key] = tuple(sorted(valid, key=lambda entry: entry.timestamp, reverse=True))
        return cls(**values, history=history)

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
    status: str = "CAL"

    def covers(self, analyzer, plan, fixture_id):
        return (self.instrument is getattr(analyzer, "raw", analyzer) and self.plan.covers(plan)
                and self.correction.fixture_id == fixture_id)


class NoiseFigureService:
    def __init__(self):
        self.settings = NoiseFigureSettings()
        self.calibrations = ()
        self._bound_instrument = None
        self._bound_key = None
        self.recall_errors = {}

    def bind_instrument(self, analyzer, key):
        self._bound_instrument = analyzer
        self._bound_key = key

    def _instrument_key(self, analyzer):
        raw = getattr(analyzer, "raw", analyzer)
        if raw is self._bound_instrument:
            return self._bound_key
        identity = getattr(raw, "_identity", None)
        if identity and identity.serial_number:
            return identity.raw.split(",", 3)[:3] if identity.raw else [
                identity.manufacturer, identity.model, identity.serial_number]
        return None

    def saved_source(self, analyzer, plan):
        identity = self._instrument_key(analyzer)
        if not identity or not self.supports_state_recall(analyzer):
            return None
        # 合并校准的频点组也可供其中的单个测试项使用。
        for manual, mapping in ((True, self.settings.state_paths), (False, self.settings.history)):
            choices = []
            for key, value in mapping.items():
                try:
                    device, fixture, lo, averages, frequencies = json.loads(key)
                    if device != identity or fixture != self.settings.fixture_id:
                        continue
                    group = NoiseFigurePlan(tuple(frequencies), lo, averages)
                    if group.covers(plan):
                        saved = None if manual else value[0]
                        choices.append(StateSource(group, value if manual else saved.path, saved,
                                                   manual and key in self.settings.state_plan_keys))
                except (TypeError, ValueError):
                    continue
            if choices:
                return max(choices, key=lambda row: (row.plan == plan, row.saved.timestamp if row.saved else ""))
        return None

    def prepare(self, analyzer, plan, front, rear):
        entry = self.calibration_for(analyzer, plan, self.settings.fixture_id)
        if entry and not entry.restorable and self.supports_state_recall(analyzer):
            self.calibrations = tuple(record for record in self.calibrations if record is not entry)
            entry = None
        source = None if entry else self.saved_source(analyzer, plan)
        manual = entry.state_path if entry else source and source.saved is None
        correction = (NoiseFigureCorrection(0, 0, None, None, None, self.settings.fixture_id) if manual
                      else self.settings.resolve(front, rear))
        if entry:
            return entry, correction, False
        instrument = getattr(analyzer, "raw", analyzer)
        if source:
            group, path, saved, use_plan = source.plan, source.path, source.saved, source.use_plan
            try:
                token = analyzer.load_noise_figure_state(group, path, use_state_plan=use_plan)
                if saved and saved.receiver != token.state.receiver_settings:
                    raise NoiseFigureCalibrationInvalid("自动保存的 State 接收机设置已变化，请核对校准文件")
            except InstrumentDriverError as exc:
                self.recall_errors[(id(instrument), correction.fixture_id, group)] = str(exc)
                raise
            actual = replace(group, rf_hz=token.state_plan[0], averages=token.state_plan[1]) if use_plan else None
            entry = NoiseFigureCalibration(instrument, group, correction, token,
                datetime.fromisoformat(saved.timestamp) if saved else datetime.now(), True,
                None if saved else path, actual, token.state.status)
        elif callable(getattr(analyzer, "prepare_uncalibrated_noise_figure", None)):
            token = analyzer.prepare_uncalibrated_noise_figure(plan, correction)
            entry = NoiseFigureCalibration(instrument, plan, correction, token, datetime.now(), status="无匹配校准")
        else:
            raise ConfigurationError("当前 NF 频点、接收机或工装没有匹配的校准，请打开「噪声校准」")
        self.calibrations += (entry,)
        return entry, correction, True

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
        save_state = len(plans) > 1 or bool(retained) or self.supports_state_recall(analyzer)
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
                                                  save_state or bool(state_path), state_path, state_plan,
                                                  getattr(getattr(token, "state", None), "status", "CAL")))
        automatic_states = tuple((entry.plan, entry.token) for entry in results if entry.restorable and not entry.state_path)
        if automatic_states:
            verify = self._driver_method(analyzer, "verify_noise_figure_calibrations")
            statuses = verify(automatic_states)
            if statuses:
                results = [replace(entry, status=statuses.get(entry.plan, entry.status)) for entry in results]
            identity = self._instrument_key(analyzer)
            if identity:
                history = dict(self.settings.history)
                for entry in results:
                    if entry.state_path:
                        continue
                    key = state_key(identity, correction.fixture_id, entry.plan)
                    saved = SavedState(entry.token.state_file, entry.completed_at.isoformat(),
                                       entry.token.state.receiver_settings)
                    history[key] = (saved, *history.get(key, ()))
                self.settings = replace(self.settings, history=history)
        return tuple(results)

    def measure(self, analyzer, plan, correction, check_cancelled, *, just_loaded=False):
        measure = self._driver_method(analyzer, "measure_noise_figure")
        calibration = self.calibration_for(analyzer, plan, correction.fixture_id)
        if calibration is None:
            raise ConfigurationError("当前 NF 频点、接收机或工装没有匹配的校准，请打开「噪声校准」")
        try:
            values = measure(calibration.plan, calibration.token, check_cancelled=check_cancelled,
                             correction=None if calibration.state_path else correction,
                             **({"just_loaded": True} if just_loaded else {}))
        except NoiseFigureCalibrationInvalid as exc:
            if calibration.restorable:
                self.recall_errors[(id(calibration.instrument), correction.fixture_id, calibration.plan)] = str(exc)
            self.calibrations = tuple(entry for entry in self.calibrations if entry is not calibration)
            raise
        self.recall_errors.pop((id(calibration.instrument), correction.fixture_id, calibration.plan), None)
        status = getattr(analyzer, "noise_figure_status", None) or "CAL"
        if not calibration.restorable and self.supports_state_recall(analyzer):
            status = f"无匹配校准 · {status}"
        self.calibrations = tuple(replace(entry, correction=correction, status=status) if entry is calibration else entry
                                  for entry in self.calibrations)
        if calibration.state_plan is not None:
            return values
        by_frequency = dict(zip(calibration.plan.rf_hz, values, strict=True))
        return tuple(by_frequency[frequency] for frequency in plan.rf_hz)
