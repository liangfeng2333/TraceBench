"""主界面的噪声系数工位配置和校准对话框。"""

from dataclasses import replace

from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox, QFormLayout,
    QGroupBox, QHBoxLayout, QLabel, QLineEdit, QMessageBox, QVBoxLayout, QWidget,
)

from autotesting.application.noise_figure import MAX_NOISE_FIGURE_POINTS, NoiseFigureSettings
from autotesting.application.workflow_noise_figure import noise_figure_plans
from autotesting.domain.models import ConfigurationError
from autotesting.presentation.theme import set_role
from autotesting.presentation.windows.operation_progress import run_with_progress


class NoiseFigureDialog(QDialog):
    def __init__(self, parent, execution, instrument_state, instrument, items, main_losses, save_settings):
        super().__init__(parent)
        self.setWindowTitle("噪声系数配置")
        self.setMinimumWidth(500)
        self._execution = execution
        self._service = execution.noise_figure
        self._main_losses = main_losses
        self._instrument = instrument
        self._connected = instrument_state.connected
        self._supported = self._service.supports(instrument)
        self._batch_supported = self._service.supports_batch(instrument)
        self._save_settings = save_settings
        self._failure = ""

        layout = QVBoxLayout(self)
        compensation = QGroupBox("NF 损耗补偿", self)
        form = QFormLayout(compensation)
        settings = self._service.settings
        self._front = self._loss_row(compensation, settings.front_db, main_losses[0], settings.front_in_calibration)
        self._rear = self._loss_row(compensation, settings.rear_db, main_losses[1], settings.rear_in_calibration)
        form.addRow("前级衰减", self._front[0])
        form.addRow("后级衰减", self._rear[0])
        layout.addWidget(compensation)

        temperatures = QGroupBox("温度", self)
        form = QFormLayout(temperatures)
        self._cold = self._temperature_row(temperatures, settings.cold_c, settings.cold_from_source)
        self._front_temp = self._temperature_row(temperatures, settings.front_c, settings.front_from_source)
        self._rear_temp = self._temperature_row(temperatures, settings.rear_c, settings.rear_from_source)
        form.addRow("噪声源冷态温度", self._cold[0])
        form.addRow("前级链路温度", self._front_temp[0])
        form.addRow("后级链路温度", self._rear_temp[0])
        layout.addWidget(temperatures)

        calibration = QGroupBox("系统校准", self)
        form = QFormLayout(calibration)
        self._plans = QComboBox(calibration)
        self._plans.setObjectName("noiseCalibrationPlan")
        self._populate_plans(items)
        self._range = QLabel(calibration)
        self._range.setWordWrap(True)
        self._status = QLabel(calibration)
        self._status.setWordWrap(True)
        self._status.setObjectName("noiseCalibrationStatus")
        self._fixture = QLineEdit(settings.fixture_id, calibration)
        self._fixture.setPlaceholderText("可选，用于区分不同工装的校准")
        identity = " · ".join(part for part in (instrument_state.model_name, instrument_state.address) if part)
        form.addRow("频谱仪", QLabel(identity if self._connected else "未连接", calibration))
        form.addRow("工装编号", self._fixture)
        form.addRow("校准频点组", self._plans)
        form.addRow("频率覆盖", self._range)
        form.addRow("校准状态", self._status)
        layout.addWidget(calibration)

        buttons = QDialogButtonBox(self)
        save = buttons.addButton("保存设置", QDialogButtonBox.ButtonRole.ApplyRole)
        self._calibrate_button = buttons.addButton("开始校准", QDialogButtonBox.ButtonRole.ActionRole)
        self._calibrate_button.setObjectName("startNoiseCalibration")
        set_role(self._calibrate_button, "accent")
        close = buttons.addButton("关闭", QDialogButtonBox.ButtonRole.RejectRole)
        save.clicked.connect(self._save)
        self._calibrate_button.clicked.connect(self._calibrate)
        close.clicked.connect(self.reject)
        layout.addWidget(buttons)

        self._plans.currentIndexChanged.connect(self._refresh)
        self._fixture.textChanged.connect(self._refresh)
        for _, mode, value, included in (self._front, self._rear):
            mode.currentIndexChanged.connect(self._refresh)
            value.valueChanged.connect(self._refresh)
            included.toggled.connect(self._refresh)
        for _, mode, value in (self._cold, self._front_temp, self._rear_temp):
            mode.currentIndexChanged.connect(self._refresh)
            value.valueChanged.connect(self._refresh)
        self._refresh()

    @staticmethod
    def _value_row(parent, original, default_label, minimum, maximum, suffix):
        row = QWidget(parent)
        layout = QHBoxLayout(row)
        layout.setContentsMargins(0, 0, 0, 0)
        mode = QComboBox(row)
        mode.addItem(default_label, False)
        mode.addItem("手动输入", True)
        value = QDoubleSpinBox(row)
        value.setRange(minimum, maximum)
        value.setSuffix(suffix)
        value.setDecimals(2)
        value.setValue(original if original is not None else (0 if suffix == " dB" else 25))
        mode.setCurrentIndex(0 if original is None else 1)
        value.setEnabled(mode.currentData())
        mode.currentIndexChanged.connect(lambda: value.setEnabled(mode.currentData() is True))
        layout.addWidget(mode)
        layout.addWidget(value)
        return row, mode, value

    @classmethod
    def _loss_row(cls, parent, original, main_value, included):
        row, mode, value = cls._value_row(parent, original, f"复用主界面（{main_value} dB）", 0, 200, " dB")
        checkbox = QCheckBox("已计入系统校准", row)
        checkbox.setChecked(included)
        checkbox.setToolTip("本段损耗在校准参考面以内时选中，NF 测量时不再单独应用此损耗")
        row.layout().addWidget(checkbox)
        return row, mode, value, checkbox

    @classmethod
    def _temperature_row(cls, parent, original, from_source):
        row, mode, value = cls._value_row(parent, original, "沿用仪器", -273.14, 250, " °C")
        mode.addItem("噪声源内部读取", "source")
        if from_source:
            mode.setCurrentIndex(mode.findData("source"))
        return row, mode, value

    def _populate_plans(self, items):
        groups = {}
        max_points = getattr(self._instrument, "noise_figure_max_points", MAX_NOISE_FIGURE_POINTS)
        for item in items:
            try:
                plans = noise_figure_plans(item)
            except ConfigurationError as exc:
                self._plans.addItem(f"{item.name} · {exc}")
                continue
            for name, plan in plans:
                if len(plan.rf_hz) > max_points:
                    self._plans.addItem(f"{name} · 当前仪器最多支持 {max_points} 点")
                    continue
                side = plan.rf_hz[0] > plan.lo_hz
                key = plan.lo_hz, plan.averages, side
                groups.setdefault(key, []).append((name, plan))
        for group in groups.values():
            frequencies = tuple(sorted({rf for _, plan in group for rf in plan.rf_hz}))
            if len(frequencies) <= max_points:
                name = "、".join(name for name, _ in group)
                self._plans.addItem(name, replace(group[0][1], rf_hz=frequencies))
            else:
                for name, plan in group:
                    self._plans.addItem(name, plan)
        selectable = [(i, self._plans.itemData(i)) for i in range(self._plans.count()) if self._plans.itemData(i) is not None]
        if len(selectable) > 1:
            self._plans.insertItem(0, f"全部频点组（{len(selectable)} 组）", tuple(plan for _, plan in selectable))
            default_index = 0 if not self._connected or self._batch_supported else selectable[0][0] + 1
            self._plans.setCurrentIndex(default_index)
        elif selectable:
            self._plans.setCurrentIndex(selectable[0][0])
        elif not self._plans.count():
            self._plans.addItem("当前项目没有噪声系数采集动作")

    def _selected_plans(self):
        selected = self._plans.currentData()
        if selected is None:
            return ()
        return selected if isinstance(selected, tuple) else (selected,)

    def _settings(self):
        def manual(row):
            return row[2].value() if row[1].currentData() is True else None

        return NoiseFigureSettings(front_db=manual(self._front), rear_db=manual(self._rear), cold_c=manual(self._cold),
                                   front_c=manual(self._front_temp), rear_c=manual(self._rear_temp),
                                   front_in_calibration=self._front[3].isChecked(), rear_in_calibration=self._rear[3].isChecked(),
                                   fixture_id=self._fixture.text().strip(),
                                   cold_from_source=self._cold[1].currentData() == "source",
                                   front_from_source=self._front_temp[1].currentData() == "source",
                                   rear_from_source=self._rear_temp[1].currentData() == "source")

    def _correction(self, settings):
        return settings.resolve(*self._main_losses)

    def _refresh(self):
        plans = self._selected_plans()
        can_calibrate_selection = len(plans) == 1 or (bool(plans) and self._batch_supported)
        self._calibrate_button.setEnabled(self._connected and self._supported and can_calibrate_selection)
        self._range.setText("\n".join(
            f"LO {plan.lo_hz / 1e6:g} MHz  ·  RF {min(plan.rf_hz) / 1e6:g}–{max(plan.rf_hz) / 1e6:g} MHz  ·  "
            f"IF {min(plan.if_hz) / 1e6:g}–{max(plan.if_hz) / 1e6:g} MHz  ·  {len(plan.rf_hz)} 点"
            for plan in plans) or "—")
        try:
            correction = self._correction(self._settings())
        except ConfigurationError as exc:
            self._status.setText(str(exc))
            self._calibrate_button.setEnabled(False)
            return
        if not self._connected:
            self._status.setText("请先连接频谱仪")
        elif not self._supported:
            self._status.setText("当前频谱仪驱动不支持 NF")
        elif len(plans) > 1 and not self._batch_supported:
            self._status.setText("当前频谱仪驱动只支持逐组校准，请选择单个频点组")
        elif self._failure:
            self._status.setText(self._failure)
        else:
            matches = [self._service.calibration_for(self._instrument, plan, correction.fixture_id) for plan in plans]
            valid = [entry for entry in matches if entry is not None]
            if not valid:
                self._status.setText("当前频点组或工装未校准")
            elif len(valid) != len(matches):
                self._status.setText(f"已校准 {len(valid)} / {len(matches)} 组")
            else:
                completed = max(entry.completed_at for entry in valid)
                check = "开测时核对" if all(entry.correction == correction for entry in valid) else "开测时应用新补偿并核对校准"
                self._status.setText(f"已校准 {len(valid)} 组 · {completed:%Y-%m-%d %H:%M:%S} · {check}")

    def _save(self):
        settings = self._settings()
        self._service.settings = settings
        self._save_settings(settings)
        self._refresh()

    def _confirm_path(self, title, message):
        ok = QMessageBox.StandardButton.Ok
        cancel = QMessageBox.StandardButton.Cancel
        box = QMessageBox(QMessageBox.Icon.Question, title, message, ok | cancel, self)
        box.button(ok).setText("确定")
        box.button(cancel).setText("取消")
        box.setDefaultButton(cancel)
        return box.exec() == ok

    def _calibrate(self):
        plans = self._selected_plans()
        if not self._calibrate_button.isEnabled() or not plans:
            return
        instruction = "请将工装置于校准位，确认噪声源经校准路径接到频谱仪，且 DUT 已旁路。"
        if len(plans) > 1:
            instruction += f"程序将依次校准 {len(plans)} 组，完成前请保持工装在校准位。"
        if not self._confirm_path("确认校准路径", instruction):
            return
        self._save()
        correction = self._correction(self._service.settings)
        self._failure = ""
        self._status.setText("校准中…")
        try:
            result = run_with_progress(self, "正在执行噪声系数校准…",
                                       lambda: self._execution.calibrate_noise_figure_groups(plans, correction))
        except Exception as exc:
            self._service.calibrations = ()
            self._failure = f"校准失败：{exc}"
            self._refresh()
            return
        self._service.calibrations += result
        self._refresh()
        self._confirm_path("确认测量路径", "校准结果已保存。测量前请将工装恢复到测量位，并确认 DUT 路径已接通。")
