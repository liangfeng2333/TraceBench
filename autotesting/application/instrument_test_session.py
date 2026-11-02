"""跨测试项保存校准配置，暂停或结束后归还仪器面板。"""

from dataclasses import dataclass
import logging
from typing import Optional


@dataclass
class _Instrument:
    role: str
    driver: object
    calibration_mode: Optional[str] = None
    captured: bool = False
    suspended: bool = False
    remote_entered: bool = False


class InstrumentTestSession:
    def __init__(self):
        self.active = False
        self.instruments = {}
        self.warnings = []

    def _warn(self, message):
        if message not in self.warnings:
            self.warnings.append(message)
            logging.getLogger(__name__).warning(message)

    def begin(self):
        # 恢复失败的校准快照保留，不能在下一轮被 OFF 覆盖。
        self.active = True
        for entry in self.instruments.values():
            entry.suspended = False
            entry.remote_entered = False

    @staticmethod
    def _method(driver, name):
        # 不把动态代理（例如测试 Mock）生成的属性误判为驱动能力。
        return getattr(driver, name) if callable(getattr(type(driver), name, None)) else None

    def prepare(self, role, driver):
        if not self.active:
            return
        key = id(driver)
        label = {"spectrum_analyzer": "频谱仪", "signal_source": "信号源", "power_supply": "电源"}.get(role, role)
        entry = self.instruments.setdefault(key, _Instrument(label, driver))
        if not entry.remote_entered:
            entry.remote_entered = True
            remote = self._method(driver, "enter_remote")
            if remote:
                try:
                    remote()
                except Exception as exc:
                    self._warn(f"{entry.role} 进入远程控制失败，继续测试: {exc}")
        if entry.captured:
            if not entry.suspended:
                entry.suspended = self.suspend(driver)
            return
        getter = self._method(driver, "get_auto_calibration_mode")
        entry.captured = True
        if getter:
            try:
                entry.calibration_mode = getter()
            except Exception as exc:
                self._warn(f"{entry.role} 读取自动校准配置失败，继续测试: {exc}")
                return
        entry.suspended = self.suspend(driver)

    def suspend(self, driver):
        entry = self.instruments.get(id(driver)) if self.active else None
        if entry is None or entry.calibration_mode is None:
            return True
        try:
            if driver.get_auto_calibration_mode() != "OFF":
                driver.set_auto_calibration_mode("OFF")
                if driver.get_auto_calibration_mode() != "OFF":
                    raise RuntimeError("回读的自动校准模式不是 OFF")
            return True
        except Exception as exc:
            self._warn(f"{entry.role} 关闭自动校准失败，继续测试: {exc}")
            return False

    def finish(self):
        errors, pending = list(self.warnings), {}
        self.warnings.clear()
        entries = list(self.instruments.items())
        # 完成所有校准写入和回读后，Local 必须是最后一次仪器操作。
        for key, entry in entries:
            if entry.calibration_mode is not None:
                try:
                    entry.driver.set_auto_calibration_mode(entry.calibration_mode)
                    if entry.driver.get_auto_calibration_mode() != entry.calibration_mode:
                        raise RuntimeError("恢复后的校准模式与原值不一致")
                except Exception as exc:
                    errors.append(f"{entry.role} 恢复自动校准失败: {exc}")
                    entry.captured = True
                    pending[key] = entry
        for _key, entry in entries:
            local = self._method(entry.driver, "return_to_local")
            if local:
                try:
                    local()
                except Exception as exc:
                    errors.append(f"{entry.role} 恢复 Local 失败: {exc}")
        self.instruments = pending
        self.active = False
        return errors
