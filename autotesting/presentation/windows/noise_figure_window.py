"""主界面的噪声系数工位配置和校准对话框。"""

import ntpath
from dataclasses import replace

from PySide6.QtCore import QSignalBlocker
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox, QFormLayout,
    QGroupBox, QHBoxLayout, QInputDialog, QLabel, QLineEdit, QMessageBox, QPushButton, QVBoxLayout, QWidget,
)

from autotesting.application.noise_figure import MAX_NOISE_FIGURE_POINTS, NoiseFigureCorrection, NoiseFigureSettings, state_key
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
        self._state_supported = self._connected and self._service.supports_state_recall(instrument)
        self._instrument_key = (instrument_state.identity.split(",", 3)[:3] if instrument_state.identity
                                else [instrument_state.model_name, instrument_state.address])
        if self._state_supported:
            self._service.bind_instrument(instrument, self._instrument_key)
        self._save_settings = save_settings
        self._failure = ""

        layout = QVBoxLayout(self)
        compensation = QGroupBox("NF 损耗补偿", self)
        form = QFormLayout(compensation)
        settings = self._service.settings
        self._state_paths = dict(settings.state_paths)
        self._state_plan_keys = set(settings.state_plan_keys)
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
        state_row = QWidget(calibration)
        state_layout = QHBoxLayout(state_row)
        state_layout.setContentsMargins(0, 0, 0, 0)
        self._state_path = QLineEdit(state_row)
        self._state_path.setObjectName("noiseCalibrationStatePath")
        self._state_path.setClearButtonEnabled(True)
        self._state_path.setToolTip("填写仪器 Recall State 的编号（如 1、Register 1），或选择仪器上的 .state 文件。")
        self._browse_state_button = QPushButton("浏览仪器…", state_row)
        self._browse_state_button.clicked.connect(self._browse_state)
        state_layout.addWidget(self._state_path, 1)
        state_layout.addWidget(self._browse_state_button)
        self._history_button = QPushButton("历史…", state_row)
        self._history_button.clicked.connect(self._choose_history)
        state_layout.addWidget(self._history_button)
        self._use_state_plan = QCheckBox("使用 State 的频点和平均次数", calibration)
        self._use_state_plan.setObjectName("useNoiseCalibrationStatePlan")
        self._use_state_plan.setToolTip("按 State 实际测得的频点输出和判定，仍核对本振、边带和校准状态。")
        identity = " · ".join(part for part in (instrument_state.model_name, instrument_state.address) if part)
        form.addRow("频谱仪", QLabel(identity if self._connected else "未连接", calibration))
        form.addRow("工装编号", self._fixture)
        form.addRow("校准频点组", self._plans)
        form.addRow("State 编号或文件", state_row)
        form.setRowVisible(state_row, self._state_supported)
        form.addRow("", self._use_state_plan)
        form.setRowVisible(self._use_state_plan, self._state_supported)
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

        self._plans.currentIndexChanged.connect(self._show_state_path)
        self._fixture.textChanged.connect(self._show_state_path)
        self._state_path.textChanged.connect(self._set_state_path)
        self._use_state_plan.toggled.connect(self._set_use_state_plan)
        for _, mode, value, included in (self._front, self._rear):
            mode.currentIndexChanged.connect(self._refresh)
            value.valueChanged.connect(self._refresh)
            included.toggled.connect(self._refresh)
        for _, mode, value in (self._cold, self._front_temp, self._rear_temp):
            mode.currentIndexChanged.connect(self._refresh)
            value.valueChanged.connect(self._refresh)
        self._show_state_path()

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

    def _state_key(self, plan, fixture_id=None):
        if fixture_id is None:
            fixture_id = self._fixture.text().strip()
        return state_key(self._instrument_key, fixture_id, plan)

    def _choose_history(self):
        plan, = self._selected_plans()
        rows = self._service.settings.history.get(self._state_key(plan), ())
        labels = [f"{row.timestamp[:19].replace('T', ' ')}  ·  {ntpath.basename(row.path)}" for row in rows]
        selected, ok = QInputDialog.getItem(self, "历史校准", "选定后按手动 State 载入，清空路径恢复自动选择",
                                            labels, 0, False)
        if ok:
            self._state_path.setText(rows[labels.index(selected)].path)

    def _selected_state_paths(self, plans):
        if not self._state_supported:
            return {}
        return {plan: path for plan in plans if (path := self._state_paths.get(self._state_key(plan)))}

    def _show_state_path(self):
        plans = self._selected_plans()
        paths = self._selected_state_paths(plans)
        editable = self._state_supported and len(plans) == 1
        self._state_path.setEnabled(editable)
        self._browse_state_button.setEnabled(editable)
        with QSignalBlocker(self._state_path):
            self._state_path.setText(paths.get(plans[0], "") if editable else "")
            self._state_path.setPlaceholderText("例如 1 或仪器上的 .state 路径，留空自动校准" if editable else
                                                f"已指定 {len(paths)} / {len(plans)} 组 · 选择单组设置")
        self._failure = ""
        self._refresh()

    def _set_state_path(self, path):
        plans = self._selected_plans()
        if len(plans) == 1 and self._state_supported:
            key = self._state_key(plans[0])
            if path.strip():
                self._state_paths[key] = path.strip()
            else:
                self._state_paths.pop(key, None)
                self._state_plan_keys.discard(key)
        self._failure = ""
        self._refresh()

    def _set_use_state_plan(self, checked):
        plans = self._selected_plans()
        if len(plans) == 1:
            key = self._state_key(plans[0])
            if checked:
                self._state_plan_keys.add(key)
            else:
                self._state_plan_keys.discard(key)
        self._failure = ""
        self._refresh()

    def _browse_state(self):
        directory, accepted = QInputDialog.getText(self, "浏览仪器 State",
                                                  "仪器上的保存目录（留空使用仪器当前目录）",
                                                  text=ntpath.dirname(self._state_path.text()))
        if not accepted:
            return
        try:
            folder, paths = run_with_progress(self, "正在读取仪器上的 State 文件…",
                                              lambda: self._instrument.list_noise_figure_states(directory.strip()))
        except Exception as exc:
            QMessageBox.warning(self, "读取仪器 State 目录失败", str(exc))
            return
        if not paths:
            QMessageBox.information(self, "浏览仪器 State", f"{folder} 中没有 .state 文件。请输入仪器上的保存目录。")
            return
        path, accepted = QInputDialog.getItem(self, "选择校准 State", f"仪器目录  {folder}", list(paths), 0, False)
        if accepted:
            self._state_path.setText(path)

    def _settings(self):
        def manual(row):
            return row[2].value() if row[1].currentData() is True else None

        return NoiseFigureSettings(front_db=manual(self._front), rear_db=manual(self._rear), cold_c=manual(self._cold),
                                   front_c=manual(self._front_temp), rear_c=manual(self._rear_temp),
                                   front_in_calibration=self._front[3].isChecked(), rear_in_calibration=self._rear[3].isChecked(),
                                   fixture_id=self._fixture.text().strip(),
                                   cold_from_source=self._cold[1].currentData() == "source",
                                   front_from_source=self._front_temp[1].currentData() == "source",
                                   rear_from_source=self._rear_temp[1].currentData() == "source",
                                   history=self._service.settings.history,
                                   state_paths=dict(self._state_paths), state_plan_keys=tuple(sorted(self._state_plan_keys)))

    def _correction(self, settings, *, all_state=False):
        if all_state:
            return NoiseFigureCorrection(0, 0, None, None, None, settings.fixture_id)
        return settings.resolve(*self._main_losses)

    def _refresh(self):
        plans = self._selected_plans()
        state_paths = self._selected_state_paths(plans)
        use_state_plans = {plan for plan in state_paths if self._state_key(plan) in self._state_plan_keys}
        self._use_state_plan.setEnabled(len(plans) == 1 and bool(state_paths))
        with QSignalBlocker(self._use_state_plan):
            self._use_state_plan.setChecked(len(plans) == 1 and bool(use_state_plans))
        history = self._service.settings.history
        self._history_button.setEnabled(len(plans) == 1 and bool(history.get(self._state_key(plans[0]))))
        all_state = bool(plans) and len(state_paths) == len(plans)
        self._calibrate_button.setText("载入 State" if all_state else "应用校准" if state_paths else "开始校准")
        can_calibrate_selection = len(plans) == 1 or (bool(plans) and self._batch_supported)
        self._calibrate_button.setEnabled(self._connected and self._supported and can_calibrate_selection)
        matches = {}
        coverage = []
        for plan in plans:
            entry = self._service.calibration_for(self._instrument, plan, self._fixture.text().strip())
            use_state_plan = plan in use_state_plans
            if entry and entry.state_path == state_paths.get(plan) and (entry.state_plan is not None) == use_state_plan:
                matches[plan] = entry
            if use_state_plan and plan not in matches:
                coverage.append(f"LO {plan.lo_hz / 1e6:g} MHz  ·  载入后读取 State 的频点和平均次数")
            else:
                measured = matches[plan].state_plan if use_state_plan else plan
                label = (f"LO {measured.lo_hz / 1e6:g} MHz  ·  RF {min(measured.rf_hz) / 1e6:g}–{max(measured.rf_hz) / 1e6:g} MHz  ·  "
                         f"IF {min(measured.if_hz) / 1e6:g}–{max(measured.if_hz) / 1e6:g} MHz  ·  {len(measured.rf_hz)} 点")
                coverage.append(f"{label}  ·  平均 {measured.averages} 次" if use_state_plan else label)
        self._range.setText("\n".join(coverage) or "—")
        try:
            correction = self._correction(self._settings(), all_state=all_state)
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
            valid = tuple(matches.values())
            warnings = [f"LO {entry.plan.lo_hz / 1e6:g} MHz · {entry.status}" for entry in valid if entry.status != "CAL"]
            pending = [f"LO {plan.lo_hz / 1e6:g} MHz · {history[self._state_key(plan)][0].timestamp[:19].replace('T', ' ')}"
                       for plan in plans if plan not in matches and plan not in state_paths and history.get(self._state_key(plan))]
            if warnings:
                self._status.setText("校准告警，仅供参考：" + "，".join(warnings))
            elif pending:
                self._status.setText("开测时自动恢复：" + "，".join(pending))
            elif not valid:
                self._status.setText("所选 State 待载入核对" if state_paths else "当前频点组或工装未校准")
            elif len(valid) != len(plans):
                self._status.setText(f"已校准 {len(valid)} / {len(plans)} 组")
            else:
                completed = max(entry.completed_at for entry in valid)
                if all(entry.state_path for entry in valid):
                    check = "开测时 Recall State，沿用仪器补偿"
                elif any(not entry.state_path and entry.correction != correction for entry in valid):
                    check = "开测时应用新补偿并核对校准"
                else:
                    check = "开测时核对"
                label = "载入时间 " if all(entry.state_path for entry in valid) else ""
                self._status.setText(f"已校准 {len(valid)} 组 · {label}{completed:%Y-%m-%d %H:%M:%S} · {check}")

    def _save(self):
        settings = self._settings()
        previous = self._service.settings
        changed = set(previous.state_plan_keys).symmetric_difference(settings.state_plan_keys)
        changed.update(key for key in previous.state_paths.keys() | settings.state_paths.keys()
                       if previous.state_paths.get(key) != settings.state_paths.get(key))
        if changed:
            self._service.calibrations = tuple(entry for entry in self._service.calibrations if
                                               entry.instrument is not self._instrument or
                                               self._state_key(entry.plan, entry.correction.fixture_id) not in changed)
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
        state_paths = self._selected_state_paths(plans)
        use_state_plans = {plan for plan in state_paths if self._state_key(plan) in self._state_plan_keys}
        automatic_count = len(plans) - len(state_paths)
        if automatic_count:
            instruction = "请将工装置于校准位，确认噪声源经校准路径接到频谱仪，且 DUT 已旁路。"
            if len(plans) > 1:
                instruction += f"其中 {automatic_count} 组将自动校准，完成前请保持工装在校准位。"
            if not self._confirm_path("确认校准路径", instruction):
                return
        self._save()
        correction = self._correction(self._service.settings, all_state=not automatic_count)
        self._failure = ""
        self._status.setText("校准中…" if automatic_count else "正在载入 State…")
        try:
            result = run_with_progress(self, "正在应用噪声系数校准…", lambda:
                                       self._execution.calibrate_noise_figure_groups(plans, correction, state_paths=state_paths,
                                                                                     use_state_plans=use_state_plans))
        except Exception as exc:
            self._failure = f"校准失败：{exc}"
            self._refresh()
            return
        self._service.calibrations += result
        if automatic_count and self._state_supported:
            self._save_settings(self._service.settings)
        self._refresh()
        if automatic_count:
            self._confirm_path("确认测量路径", "校准结果已保存。测量前请将工装恢复到测量位，并确认 DUT 路径已接通。")
