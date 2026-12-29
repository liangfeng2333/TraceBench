import json
import os
import unittest
from collections import deque
from dataclasses import asdict, replace
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication, QInputDialog, QMessageBox

from autotesting.application.config_service import ConfigService
from autotesting.application.instrument_connection_service import InstrumentConnectionState
from autotesting.application.method_templates import NOISE_FIGURE_METHOD, module_template
from autotesting.application.noise_figure import NoiseFigureSettings
from autotesting.application.rf_test_steps import TestExecutionError
from autotesting.application.test_execution_service import TestExecutionService
from autotesting.application.workflow_editing import clone_steps
from autotesting.application.workflow_noise_figure import NOISE_FIGURE_OUTPUTS, noise_figure_plans
from autotesting.application.workflow_schema import search_actions
from autotesting.application.workflow_test_step import validate_workflow, workflow_scope
from autotesting.domain.models import ConfigurationError, ProjectConfig, ProjectInfo, TestItem
from autotesting.domain.test_results import TestStatus
from autotesting.infrastructure.yaml_config_repository import YamlConfigRepository
from autotesting.presentation.windows.main_window import MainWindow
from autotesting.presentation.windows.noise_figure_window import NoiseFigureDialog
from autotesting.presentation.windows.workflow_editor_window import WorkflowEditorDialog
from drivers.instrument_factory import SupportedInstrumentDriverFactory
from drivers.keysight_n9030a import KeysightN9030A
from drivers.rohde_schwarz_fsv3030 import RohdeSchwarzFSV3030
from drivers.scpi_instrument import InstrumentDriverError, NoiseFigureCalibrationInvalid
from tests.qt_helpers import wait_until
from tests.test_instrument_drivers import FakeVisaResource


def nf_item(item_id="NF", frequencies=(10695, 10950), limit=1.1, lo_mhz=9750):
    return TestItem(item_id, {"steps": "testWorkflowSteps", "Workflow": module_template(NOISE_FIGURE_METHOD),
                             "WorkflowInputs": {"NFRFFrequenciesMHz": list(frequencies), "NFLOFrequencyMHz": lo_mhz,
                                                "NFAverages": 5, "NFLimitMode": "none" if limit is None else "maximum",
                                                **({"NFMaxDb": limit} if limit is not None else {})}})


class _Visa(FakeVisaResource):
    def query(self, command):
        if command == "*ESR?":
            self.queries.append(command)
            completed = getattr(self, "pending", False)
            self.pending = False
            return "1" if completed else "0"
        return super().query(command)

    def write(self, command):
        if command == "INIT;*OPC":
            self.pending = True
        header, _, value = command.partition(" ")
        if header.startswith("CORR:") and value:
            self.responses[f"{header}?"] = value
        return super().write(command)


class _KeysightVisa(_Visa):
    CONVERTER_CONFLICT = '-221,"Settings conflict;This Parameter is only avaiable when DUT is Conveter"'

    def __init__(self):
        super().__init__({
            "INST:SEL?": "NFIG", "FORM:DATA?": "ASC,8", "SYST:ERR?": '0,"No error"',
            "MMEM:CDIR?": r'"D:\Instrument"', "*OPC?": "1",
            "NFIG:MODE:FREQ:CONT?": "IF", "NFIG:CAL:STAT?": "1", "NFIG:CAL:COND?": "CAL",
            "FETC:NFIG:ARR:UNC:NFIG?": "2.1,2.4", "FETC:NFIG:ARR:UNC:GAIN?": "60,59",
            "FETC:NFIG:ARR:CORR:NFIG?": "0.7,1.3", "FETC:NFIG:ARR:CORR:GAIN?": "56,54",
        })
        self.errors = deque()
        self.rejected_commands = {}
        self.state_files = {}

    def add_manual_state(self, path, plan, **responses):
        self.state_files[path] = {
            **self.responses, "INST:SEL?": "NFIG", "NFIG:FREQ:MODE?": "LIST", "NFIG:MODE:FREQ:CONT?": "RF",
            "NFIG:FREQ:LIST:DATA?": ",".join(str(rf) for rf in plan.rf_hz),
            "NFIG:MODE:DUT?": "DOWN", "NFIG:MODE:DUT:LOSC?": "FIX", "NFIG:MODE:DOWN:LOSC:FREQ?": str(plan.lo_hz),
            "NFIG:MODE:DOWN:LOSC:OFFS?": "USB", "NFIG:AVER:STAT?": "1", "NFIG:AVER:COUN?": str(plan.averages),
            "NFIG:CORR:LOSS:BEF:MODE?": "FIX", "NFIG:CORR:LOSS:BEF:VAL?": "7.5", **responses,
        }

    def query(self, command):
        if command == "SYST:ERR?" and self.errors:
            self.queries.append(command)
            return self.errors.popleft()
        return super().query(command)

    def write(self, command):
        if command == "*CLS":
            self.errors.clear()
        if command in self.rejected_commands:
            self.errors.append(self.rejected_commands[command])
            return super().write(command)
        if command in {"NFIG:CAL:INIT;*OPC", "INIT:NFIG;*OPC"}:
            self.pending = True
        if command == "INST:SEL NFIG;*OPC":
            self.pending = True
            self.responses["INST:SEL?"] = "NFIGURE"
        header, _, value = command.partition(" ")
        if header == "MMEM:STOR:STAT":
            self.state_files[value.removesuffix(";*OPC").strip('"')] = self.responses.copy()
            self.pending = True
        elif header in {"MMEM:LOAD:STAT", "*RCL"}:
            state = self.state_files.get(int(value) if header == "*RCL" else value.strip('"'))
            if state is None:
                self.errors.append('-256,"File name not found"')
            else:
                self.responses = state.copy()
        # Downconverter has one list in the active frequency context.
        if header == "NFIG:MODE:DUT" and value == "AMPL":
            self.responses["NFIG:MODE:FREQ:CONT?"] = "RF"
        if header == "NFIG:MODE:FREQ:CONT" and self.responses.get("NFIG:MODE:DUT?") == "AMPL":
            self.errors.append(self.CONVERTER_CONFLICT)
            return super().write(command)
        if header.startswith("NFIG:CORR:") and value or header in {
            "NFIG:AVER:COUN", "NFIG:AVER:STAT", "NFIG:CAL:STAT",
            "NFIG:FREQ:LIST:DATA", "NFIG:FREQ:MODE", "NFIG:MODE:FREQ:CONT", "NFIG:MODE:DUT",
            "NFIG:MODE:DUT:LOSC", "NFIG:MODE:DOWN:LOSC:FREQ", "NFIG:MODE:DOWN:LOSC:OFFS",
        }:
            self.responses[f"{header}?"] = value
        return super().write(command)


class _Provider:
    def __init__(self, analyzer):
        self.analyzer = analyzer

    def spectrum_analyzer(self):
        return self.analyzer


class _Config:
    def list_test_items(self):
        return [nf_item()]


class NoiseFigureIntegrationTest(unittest.TestCase):
    def setUp(self):
        self.visa = _Visa({
            "INST:LIST?": "'SANALYZER','Spectrum','NOISE','Noise'", "INST:SEL?": "SAN",
            "FORM:DATA?": "REAL,32", "SYST:ERR?": '0,"No error"', "CORR:STAT?": "1",
            "CORR:SAVE?": r'"C:\Cal\2026-12-02_0900.dfl"',
            "FREQ:LIST:DATA?": "10695000000,9750000000,945000000,10950000000,9750000000,1200000000",
            "TRAC? TRACE1,CPHOT": "-136,-137", "TRAC? TRACE1,CPCOLD": "-146,-147",
            "TRAC? TRACE1,X": "1200000000,945000000",
            "TRAC? TRACE1,NOISE": "1.3,0.7", "TRAC? TRACE1,GAIN": "54,56",
        })
        self.driver = RohdeSchwarzFSV3030(self.visa)
        self.execution = TestExecutionService(_Config(), _Provider(self.driver))
        self.execution.set_front_attenuation_db(1.25)
        self.execution.set_analyzer_amplitude_offset_db(5)
        self.settings = NoiseFigureSettings(rear_db=2, cold_c=25, rear_c=26)
        self.execution.noise_figure.settings = self.settings

    def _calibrate(self):
        (_, plan), = noise_figure_plans(nf_item())
        correction = self.settings.resolve(1.25, 5)
        service = self.execution.noise_figure
        service.calibrations = (self.execution.calibrate_noise_figure(plan, correction),)

    def test_calibrates_and_reports_worst_nf_and_corresponding_gain(self):
        self._calibrate()
        result = self.execution.execute_test_item(nf_item())
        self.assertEqual(TestStatus.FAILED, result.status)
        self.assertEqual(1.3, result.value)
        self.assertEqual(54, result.metadata["gain_db_at_worst_nf"])
        self.assertEqual([0.7, 1.3], [point.value for point in result.measurements])
        self.assertEqual([56, 54], [point.metadata["gain_db"] for point in result.measurements])
        self.assertEqual([True, False], [point.passed for point in result.measurements])
        self.assertIn("CONF:MODE:DUT DOWN", self.visa.writes)
        self.assertIn("CORR:LOSS:INP:SPOT 1.25", self.visa.writes)
        self.assertIn("CORR:LOSS:OUTP:SPOT 2", self.visa.writes)
        self.assertIn("CORR:LOSS:OUTP:TEMP 299.15", self.visa.writes)
        self.assertEqual(2, self.visa.writes.count("INIT;*OPC"))
        self.assertEqual("FORM:DATA REAL,32", self.visa.writes[-1])
        self.assertNotIn("SYST:PRES", self.visa.writes)

    def test_uses_calibrated_union_for_a_subset(self):
        self._calibrate()
        result = self.execution.execute_test_item(nf_item(frequencies=(10695,)))
        self.assertEqual(TestStatus.PASSED, result.status)
        self.assertEqual(0.7, result.value)
        self.assertEqual(1, len(result.measurements))

    def test_rejects_changed_calibration_before_triggering(self):
        self._calibrate()
        self.visa.responses["CORR:STAT?"] = "0"
        with self.assertRaisesRegex(TestExecutionError, "重新校准"):
            self.execution.execute_test_item(nf_item())
        self.assertEqual(TestStatus.ERROR, self.execution.result("NF").status)
        self.assertEqual((), self.execution.noise_figure.calibrations)
        self.assertEqual(1, self.visa.writes.count("INIT;*OPC"))

    def test_changing_inherited_loss_reuses_valid_calibration(self):
        self._calibrate()
        initial_calibration, = self.execution.noise_figure.calibrations
        self.execution.set_front_attenuation_db(2.5)
        self.execution.set_analyzer_amplitude_offset_db(9)
        self.assertEqual(TestStatus.FAILED, self.execution.execute_test_item(nf_item()).status)
        self.assertIn("CORR:LOSS:INP:SPOT 2.5", self.visa.writes)
        self.assertEqual("2", self.visa.responses["CORR:LOSS:OUTP:SPOT?"])
        self.assertEqual(2, self.visa.writes.count("INIT;*OPC"))
        updated, = self.execution.noise_figure.calibrations
        self.assertEqual(initial_calibration.completed_at, updated.completed_at)

    def test_k30_rejects_invalid_calibration_after_writing_new_loss(self):
        self._calibrate()
        self.execution.set_front_attenuation_db(2.5)
        original_write = self.visa.write

        def invalidate_on_loss_change(command):
            if command == "CORR:LOSS:INP:SPOT 2.5":
                self.visa.responses["STAT:QUES:CORR:COND?"] = "1"
            return original_write(command)

        with patch.object(self.visa, "write", side_effect=invalidate_on_loss_change):
            with self.assertRaisesRegex(TestExecutionError, "校准数据无效"):
                self.execution.execute_test_item(nf_item())
        self.assertEqual(1, self.visa.writes.count("INIT;*OPC"))

    def test_k30_uses_internal_temperature_in_smart_noise_source_mode(self):
        self._calibrate()
        self.execution.noise_figure.settings = replace(self.settings, cold_from_source=True)
        self.visa.responses["CORR:ENR:TYPE?"] = "SMAR"
        self.visa.writes.clear()
        self.assertEqual(TestStatus.FAILED, self.execution.execute_test_item(nf_item()).status)
        self.assertFalse(any(command.startswith("CORR:TEMP ") for command in self.visa.writes))
        self.assertEqual(1, self.visa.writes.count("INIT;*OPC"))

    def test_changed_fixture_requires_matching_calibration(self):
        self._calibrate()
        self.execution.noise_figure.settings = replace(self.settings, fixture_id="另一个工装")
        with self.assertRaisesRegex(TestExecutionError, "工装没有匹配的校准"):
            self.execution.execute_test_item(nf_item())
        self.assertEqual(1, self.visa.writes.count("INIT;*OPC"))

    def test_missing_or_invalid_point_is_an_error(self):
        self._calibrate()
        self.visa.responses["TRAC? TRACE1,GAIN"] = "9.91e37"
        with self.assertRaisesRegex(TestExecutionError, "数据不完整或无效"):
            self.execution.execute_test_item(nf_item())
        result = self.execution.result("NF")
        self.assertEqual(TestStatus.ERROR, result.status)
        self.assertIsNone(result.value)

    def test_gain_workflow_presets_only_its_own_channel(self):
        self._calibrate()
        self.driver.preset_for_test()
        self.assertEqual(["INST:SEL SAN", "SYST:PRES:CHAN"], self.visa.writes[-2:])

    def test_dialog_retains_calibration_when_measurement_path_prompt_is_cancelled(self):
        application = QApplication.instance() or QApplication([])
        saved = []
        state = InstrumentConnectionState("spectrum_analyzer", "频谱仪", "192.0.2.1", True, "FSV3030")
        dialog = NoiseFigureDialog(None, self.execution, state, self.driver, [nf_item()], ("1.25", "5"), saved.append)
        try:
            dialog._front[1].setCurrentIndex(1)
            dialog._front[2].setValue(3.5)
            dialog._rear[1].setCurrentIndex(0)
            answers = iter((QMessageBox.StandardButton.Ok, QMessageBox.StandardButton.Cancel))

            def reply(box):
                self.assertEqual("确定", box.button(QMessageBox.StandardButton.Ok).text())
                self.assertEqual("取消", box.button(QMessageBox.StandardButton.Cancel).text())
                return next(answers)

            with patch.object(QMessageBox, "exec", reply), \
                    patch("autotesting.presentation.windows.noise_figure_window.run_with_progress",
                          side_effect=lambda _owner, _text, operation: operation()):
                dialog._calibrate()
            self.assertEqual(replace(self.settings, front_db=3.5, rear_db=None), saved[-1])
            self.assertIn("CORR:LOSS:OUTP:SPOT 5", self.visa.writes)
            self.assertEqual(1, len(self.execution.noise_figure.calibrations))
            self.assertIn("已校准", dialog._status.text())
            for _, mode, value in (dialog._cold, dialog._front_temp, dialog._rear_temp):
                mode.setCurrentIndex(mode.findData("source"))
                self.assertFalse(value.isEnabled())
            dialog._save()
            self.assertEqual(saved[-1], NoiseFigureSettings.from_mapping(vars(saved[-1])))
            self.assertTrue(saved[-1].cold_from_source and saved[-1].front_from_source and saved[-1].rear_from_source)
            self.assertEqual((None, None, None), (saved[-1].cold_c, saved[-1].front_c, saved[-1].rear_c))
        finally:
            dialog.close()
            dialog.deleteLater()
            application.processEvents()

    def test_main_window_highlights_noise_calibration_while_project_calibration_is_missing(self):
        application = QApplication.instance() or QApplication([])
        config_service = ConfigService(YamlConfigRepository())
        window = MainWindow(config_service, test_execution_service=self.execution)
        instrument_service = window.instrument_connection_service
        state = InstrumentConnectionState("spectrum_analyzer", "频谱仪", "192.0.2.1", True, "FSV3030")
        try:
            with patch.object(instrument_service, "state", return_value=state), \
                    patch.object(instrument_service, "session", return_value=self.driver):
                project = ProjectConfig(ProjectInfo("噪声系数测试"), [nf_item()])
                window.load_project_config(project)
                self.assertEqual("噪声校准", window._noise_button.text())
                self.assertEqual("primary", window._noise_button.property("uiRole"))
                self._calibrate()
                window._refresh_noise_calibration_button()
                self.assertEqual("", window._noise_button.property("uiRole"))
                self.execution.noise_figure.calibrations = ()
                window._complete_sequence("测量结束", "#CC0000")
                self.assertEqual("primary", window._noise_button.property("uiRole"))
        finally:
            window.close()
            wait_until(lambda: window._shutdown_complete)
            application.processEvents()

    def test_keysight_uses_native_list_calibration_and_corrected_results(self):
        visa = _KeysightVisa()
        driver = KeysightN9030A(visa)
        (_, plan), = noise_figure_plans(nf_item())
        correction = replace(self.settings, rear_in_calibration=True).resolve(1.25, 5)
        visa.errors.extend([visa.CONVERTER_CONFLICT] * 3)
        visa.rejected_commands["NFIG:MODE:LOSC:DUT:CONT OFF"] = '-221,"Settings conflict"'
        token = driver.calibrate_noise_figure(plan, correction)
        self.assertEqual(((0.7, 56.0), (1.3, 54.0)), driver.measure_noise_figure(plan, token, check_cancelled=lambda: None))
        self.assertEqual(["NFIG:FREQ:LIST:DATA 10695000000,10950000000"],
                         [command for command in visa.writes if command.startswith("NFIG:FREQ:LIST")])
        self.assertEqual("RF", visa.responses["NFIG:MODE:FREQ:CONT?"])
        self.assertIn("NFIG:MODE:LOSC:CONT OFF", visa.writes)
        self.assertNotIn("NFIG:MODE:LOSC:DUT:CONT OFF", visa.writes)
        self.assertIn("NFIG:MODE:DOWN:LOSC:OFFS USB", visa.writes)
        self.assertIn("NFIG:CORR:LOSS:BEF:VAL 1.25", visa.writes)
        self.assertIn("NFIG:CORR:LOSS:AFT:MODE OFF", visa.writes)
        self.assertIn("NFIG:CAL:INIT;*OPC", visa.writes)
        self.assertIn("INIT:NFIG;*OPC", visa.writes)
        self.assertFalse(any(command.startswith("FORM:DATA ") for command in visa.writes))
        visa.responses["NFIG:CAL:COND?"] = "UNCAL"
        values = driver.measure_noise_figure(plan, token, check_cancelled=lambda: None)
        self.assertEqual(((2.1, 60), (2.4, 59)), values)
        self.assertEqual("UNCAL", driver.noise_figure_status)

    def test_n9020b_runs_noise_workflow_after_switching_from_spectrum_mode(self):
        for catalog in ('"SA,PNOISE,NFIGURE"', '"SA", "PNOISE", "NFIG"'):
            with self.subTest(catalog=catalog):
                visa = _KeysightVisa()
                visa.responses.update({"*IDN?": "Keysight Technologies,N9020B,MY1,A.39.28",
                                       "INST:SEL?": "SA", "INST:CAT?": catalog})
                driver = SupportedInstrumentDriverFactory().create("spectrum_analyzer", visa)
                self.driver = driver
                self.execution = TestExecutionService(_Config(), _Provider(driver))
                self.execution.noise_figure.settings = self.settings
                self.assertTrue(self.execution.noise_figure.supports(driver))

                self._calibrate()
                result = self.execution.execute_test_item(nf_item())

                self.assertEqual(TestStatus.FAILED, result.status)
                self.assertEqual(1.3, result.value)
                self.assertEqual(54, result.metadata["gain_db_at_worst_nf"])
                self.assertIn("INST:SEL NFIG;*OPC", visa.writes)
                self.assertIn("NFIG:CAL:INIT;*OPC", visa.writes)

    def test_n9020b_with_no_noise_figure_application_reports_missing_license(self):
        visa = _KeysightVisa()
        visa.responses.update({"*IDN?": "Keysight Technologies,N9020B,MY1,A.39.28",
                               "INST:SEL?": "SA", "INST:CAT?": '"SA,PNOISE"'})
        driver = SupportedInstrumentDriverFactory().create("spectrum_analyzer", visa)
        (_, plan), = noise_figure_plans(nf_item())

        with self.assertRaisesRegex(InstrumentDriverError, "NF 许可证"):
            driver.calibrate_noise_figure(plan, self.settings.resolve(1.25, 5))

        self.assertEqual([], visa.writes)

    def test_fsw_with_k30_runs_calibration_and_noise_measurement(self):
        self.visa.responses["*IDN?"] = "Rohde&Schwarz,FSW26,1,6.40"
        driver = SupportedInstrumentDriverFactory().create("spectrum_analyzer", self.visa)
        (_, plan), = noise_figure_plans(nf_item())
        correction = self.settings.resolve(1.25, 5)

        calibration = driver.calibrate_noise_figure(plan, correction)
        values = driver.measure_noise_figure(plan, calibration, check_cancelled=lambda: None)

        self.assertEqual(((0.7, 56.0), (1.3, 54.0)), values)

    def test_keysight_identifies_rejected_calibration_command(self):
        visa = _KeysightVisa()
        driver = KeysightN9030A(visa)
        (_, plan), = noise_figure_plans(nf_item())
        visa.rejected_commands["NFIG:MODE:FREQ:CONT RF"] = visa.CONVERTER_CONFLICT
        with self.assertRaisesRegex(InstrumentDriverError, r"NFIG:MODE:FREQ:CONT.*-221"):
            driver.calibrate_noise_figure(plan, self.settings.resolve(1.25, 5))
        self.assertNotIn("NFIG:CAL:INIT;*OPC", visa.writes)

    def test_keysight_checks_active_range_after_transient_frequency_messages(self):
        (_, plan), = noise_figure_plans(nf_item())
        correction = self.settings.resolve(1.25, 5)
        scenarios = (
            ("0", (), None),
            ("32", (), "频率配置完成后仍越界"),
            ("0", ('-222,"Data out of range"',), r"NFIG:MODE:DOWN:LOSC:FREQ.*-222"),
        )
        for signal_status, further_errors, failure in scenarios:
            with self.subTest(signal_status=signal_status, further_errors=further_errors):
                visa = _KeysightVisa()
                visa.responses["STAT:QUES:INT:SIGN:COND?"] = signal_status
                driver = KeysightN9030A(visa)
                original_write = visa.write

                def write(command):
                    written = original_write(command)
                    if command.startswith("NFIG:MODE:DOWN:LOSC:FREQ "):
                        visa.errors.extend(('+213,"Freq Out of Range - DETECTED; DUT IF"',
                                            '+1213,"Freq Out of Range - CLEARED"', *further_errors))
                    return written

                with patch.object(visa, "write", side_effect=write):
                    if failure is None:
                        driver.calibrate_noise_figure(plan, correction)
                        self.assertIn("STAT:QUES:INT:SIGN:COND?", visa.queries)
                        self.assertIn("NFIG:CAL:INIT;*OPC", visa.writes)
                    else:
                        with self.assertRaisesRegex(InstrumentDriverError, failure):
                            driver.calibrate_noise_figure(plan, correction)
                        self.assertNotIn("NFIG:CAL:INIT;*OPC", visa.writes)

    def test_n9020b_distinguishes_cleared_and_active_insufficient_data_at_sideband_setup(self):
        (_, plan), = noise_figure_plans(nf_item())
        correction = self.settings.resolve(1.25, 5)
        scenarios = (
            ('+1147,"Insufficient Data - CLEARED"', None),
            ('+147,"Insufficient Data; ENR table empty"', r"LOSC:OFFS.*ENR table empty"),
        )
        for event, failure in scenarios:
            with self.subTest(event=event):
                visa = _KeysightVisa()
                visa.responses["*IDN?"] = "Keysight Technologies,N9020B,MY1,A.39.28"
                driver = SupportedInstrumentDriverFactory().create("spectrum_analyzer", visa)
                original_write = visa.write

                def write(command):
                    written = original_write(command)
                    if command == "NFIG:MODE:DOWN:LOSC:OFFS USB":
                        visa.errors.append(event)
                    return written

                with patch.object(visa, "write", side_effect=write):
                    if failure is None:
                        driver.calibrate_noise_figure(plan, correction)
                        self.assertIn("NFIG:CAL:INIT;*OPC", visa.writes)
                    else:
                        with self.assertRaisesRegex(InstrumentDriverError, failure):
                            driver.calibrate_noise_figure(plan, correction)
                        self.assertNotIn("NFIG:CAL:INIT;*OPC", visa.writes)

    def test_keysight_amplifier_uses_implicit_rf_context(self):
        visa = _KeysightVisa()
        driver = KeysightN9030A(visa)
        (_, plan), = noise_figure_plans(nf_item())
        driver.calibrate_noise_figure(replace(plan, lo_hz=0), self.settings.resolve(1.25, 5))
        self.assertNotIn("NFIG:MODE:FREQ:CONT RF", visa.writes)
        self.assertIn("NFIG:CAL:INIT;*OPC", visa.writes)

    def test_keysight_rejects_changed_frequency_context_list_or_lo_before_measurement(self):
        visa = _KeysightVisa()
        driver = KeysightN9030A(visa)
        (_, plan), = noise_figure_plans(nf_item())
        token = driver.calibrate_noise_figure(plan, self.settings.resolve(1.25, 5))
        for command, response, message in (
            ("NFIG:MODE:FREQ:CONT?", "IF", "仪器回读 IF"),
            ("NFIG:FREQ:LIST:DATA?", "945000000,1200000000", "项目 10695 MHz，仪器 945 MHz"),
            ("NFIG:MODE:DUT:LOSC?", "SWEP", "本振模式应为固定"),
            ("NFIG:MODE:DOWN:LOSC:FREQ?", "9800000000", "项目 9750 MHz，仪器 9800 MHz"),
            ("NFIG:MODE:DOWN:LOSC:OFFS?", "LSB", "边带应为 USB"),
        ):
            with self.subTest(command=command), patch.dict(visa.responses, {command: response}):
                with self.assertRaisesRegex(NoiseFigureCalibrationInvalid, message):
                    driver.measure_noise_figure(plan, token, check_cancelled=lambda: None)
        self.assertNotIn("INIT:NFIG;*OPC", visa.writes)

    def test_keysight_applies_changed_loss_temperature_and_sns_with_existing_calibration(self):
        visa = _KeysightVisa()
        visa.responses["NFIG:CORR:ENR:SNS:ATT?"] = "1"
        driver = KeysightN9030A(visa)
        (_, plan), = noise_figure_plans(nf_item())
        token = driver.calibrate_noise_figure(plan, self.settings.resolve(1.25, 5))
        correction = replace(self.settings, cold_from_source=True, rear_c=29, rear_db=4).resolve(2.5, 5)
        readings = driver.measure_noise_figure(plan, token, check_cancelled=lambda: None, correction=correction)
        self.assertEqual(((0.7, 56.0), (1.3, 54.0)), readings)
        self.assertEqual("ON", visa.responses["NFIG:CORR:TCOL:SNS?"])
        self.assertEqual("2.5", visa.responses["NFIG:CORR:LOSS:BEF:VAL?"])
        self.assertEqual("4", visa.responses["NFIG:CORR:LOSS:AFT:VAL?"])
        self.assertEqual("302.15", visa.responses["NFIG:CORR:TEMP:AFT?"])
        manual = replace(correction, cold_from_source=False, cold_k=300.15)
        driver.measure_noise_figure(plan, token, check_cancelled=lambda: None, correction=manual)
        self.assertEqual("OFF", visa.responses["NFIG:CORR:TCOL:SNS?"])
        self.assertEqual("300.15", visa.responses["NFIG:CORR:TCOL:USER:VAL?"])
        self.assertEqual(1, visa.writes.count("NFIG:CAL:INIT;*OPC"))

    def test_keysight_checks_both_calibration_statuses_after_new_compensation(self):
        for command, response, message in (
            ("NFIG:CAL:STAT?", "0", "Apply Cal OFF"),
            ("NFIG:CAL:COND?", "INTERPCAL", "INTERPCAL"),
        ):
            with self.subTest(command=command):
                visa = _KeysightVisa()
                driver = KeysightN9030A(visa)
                (_, plan), = noise_figure_plans(nf_item())
                correction = self.settings.resolve(1.25, 5)
                token = driver.calibrate_noise_figure(plan, correction)
                original_write = visa.write

                def invalidate_on_loss_change(written):
                    if written == "NFIG:CORR:LOSS:BEF:VAL 2.5":
                        visa.responses[command] = response
                    return original_write(written)

                with patch.object(visa, "write", side_effect=invalidate_on_loss_change):
                    driver.measure_noise_figure(plan, token, check_cancelled=lambda: None,
                                                correction=replace(correction, front_db=2.5))
                self.assertIn("INIT:NFIG;*OPC", visa.writes)
                self.assertIn(message, driver.noise_figure_status)

    def test_keysight_source_temperature_requires_connected_sns(self):
        visa = _KeysightVisa()
        driver = KeysightN9030A(visa)
        (_, plan), = noise_figure_plans(nf_item())
        correction = NoiseFigureSettings(cold_from_source=True).resolve(1.25, 5)
        with self.assertRaisesRegex(InstrumentDriverError, "未检测到智能噪声源"):
            driver.calibrate_noise_figure(plan, correction)
        self.assertNotIn("NFIG:CAL:INIT;*OPC", visa.writes)
        self.assertNotIn("NFIG:CORR:TCOL:SNS ON", visa.writes)

    def test_keysight_uses_one_sns_reading_for_both_links_and_restores_cold_settings(self):
        visa = _KeysightVisa()
        visa.responses.update({"NFIG:CORR:ENR:SNS:ATT?": "1", "NFIG:CORR:TCOL:SNS?": "0",
                               "NFIG:CORR:TCOL?": "USER", "NFIG:CORR:TCOL:USER:VAL?": "294.25",
                               "FETC:NFIG:ARR:TCOL?": "300.25,300.25"})
        driver = KeysightN9030A(visa)
        (_, plan), = noise_figure_plans(nf_item())
        correction = NoiseFigureSettings(front_from_source=True, rear_from_source=True).resolve(1.25, 5)
        driver.calibrate_noise_figure(plan, correction)
        self.assertEqual(1, visa.writes.count("INIT:NFIG;*OPC"))
        self.assertEqual(1, visa.queries.count("FETC:NFIG:ARR:TCOL?"))
        self.assertEqual("300.25", visa.responses["NFIG:CORR:TEMP:BEF?"])
        self.assertEqual("300.25", visa.responses["NFIG:CORR:TEMP:AFT?"])
        self.assertEqual("294.25", visa.responses["NFIG:CORR:TCOL:USER:VAL?"])
        self.assertEqual("USER", visa.responses["NFIG:CORR:TCOL?"])
        self.assertEqual("OFF", visa.responses["NFIG:CORR:TCOL:SNS?"])

    def test_k30_uses_sns_temperature_for_selected_link_only(self):
        self.visa.responses.update({"CORR:ENR:TYPE?": "SMAR", "CORR:TEMP?": "300.25"})
        (_, plan), = noise_figure_plans(nf_item())
        correction = NoiseFigureSettings(front_c=25, rear_from_source=True).resolve(1.25, 5)
        self.driver.calibrate_noise_figure(plan, correction)
        self.assertEqual("298.15", self.visa.responses["CORR:LOSS:INP:TEMP?"])
        self.assertEqual("300.25", self.visa.responses["CORR:LOSS:OUTP:TEMP?"])

    def test_keysight_calibrates_both_lnb_bands_in_one_dialog_operation(self):
        application = QApplication.instance() or QApplication([])
        visa = _KeysightVisa()
        driver = KeysightN9030A(visa)
        execution = TestExecutionService(_Config(), _Provider(driver))
        low = nf_item("NF1")
        high = nf_item("NF2", frequencies=(11700, 11800), lo_mhz=10600)
        state = InstrumentConnectionState("spectrum_analyzer", "频谱仪", "192.0.2.1", True, "N9030A")
        dialog = NoiseFigureDialog(None, execution, state, driver, [low, high], ("1.25", "5"), lambda _: None)
        try:
            self.assertEqual("全部频点组（2 组）", dialog._plans.currentText())
            with patch.object(QMessageBox, "exec", return_value=QMessageBox.StandardButton.Ok) as confirm, \
                    patch("autotesting.presentation.windows.noise_figure_window.run_with_progress",
                          side_effect=lambda _owner, _text, operation: operation()) as progress:
                dialog._calibrate()
            self.assertEqual(2, confirm.call_count)
            progress.assert_called_once()
            self.assertIn("已校准 2 组", dialog._status.text())
            records = execution.noise_figure.calibrations
            self.assertEqual([9.75e9, 10.6e9], [record.plan.lo_hz for record in records])
            self.assertEqual(2, len(visa.state_files))
            self.assertEqual(2, visa.writes.count("NFIG:CAL:INIT;*OPC"))
            execution.set_front_attenuation_db(3)
            for item, record in zip((low, high, low), (*records, records[0]), strict=True):
                result = execution.execute_test_item(item)
                self.assertEqual(TestStatus.FAILED, result.status)
                self.assertEqual(record.plan.lo_hz, float(visa.responses["NFIG:MODE:DOWN:LOSC:FREQ?"]))
                self.assertEqual("3", visa.responses["NFIG:CORR:LOSS:BEF:VAL?"])
                self.assertEqual(record.completed_at.isoformat(timespec="seconds"), result.metadata["nf_calibrated_at"])
            self.assertEqual(2, visa.writes.count("NFIG:CAL:INIT;*OPC"))
            self.assertEqual(3, visa.writes.count("INIT:NFIG;*OPC"))

            # 被仪器删除的高档文件只会使高档失效，低档可继续测量。
            del visa.state_files[records[1].token.state_file]
            with self.assertRaisesRegex(TestExecutionError, "10600 MHz 的校准恢复失败"):
                execution.execute_test_item(high)
            self.assertEqual(3, visa.writes.count("INIT:NFIG;*OPC"))
            self.assertEqual(TestStatus.FAILED, execution.execute_test_item(low).status)
            self.assertEqual([9.75e9], [record.plan.lo_hz for record in execution.noise_figure.calibrations])
        finally:
            dialog.close()
            dialog.deleteLater()
            application.processEvents()

    def test_all_frequency_groups_remain_visible_without_batch_capability(self):
        application = QApplication.instance() or QApplication([])
        items = [nf_item("NF1"), nf_item("NF2", frequencies=(11700, 11800), lo_mhz=10600)]
        for connected, instrument in ((False, None), (True, self.driver)):
            with self.subTest(connected=connected):
                state = InstrumentConnectionState("spectrum_analyzer", "频谱仪", "", connected)
                dialog = NoiseFigureDialog(None, self.execution, state, instrument, items, ("1.25", "5"), lambda _: None)
                try:
                    self.assertEqual(3, dialog._plans.count())
                    self.assertEqual("全部频点组（2 组）", dialog._plans.itemText(0))
                    self.assertEqual(1 if connected else 0, dialog._plans.currentIndex())
                    dialog._plans.setCurrentIndex(0)
                    self.assertFalse(dialog._calibrate_button.isEnabled())
                    reason = "只支持逐组校准" if connected else "请先连接频谱仪"
                    self.assertIn(reason, dialog._status.text())
                    dialog._plans.setCurrentIndex(1)
                    self.assertEqual(connected, dialog._calibrate_button.isEnabled())
                finally:
                    dialog.close()
                    dialog.deleteLater()
                    application.processEvents()

    def test_browses_and_reuses_distinct_manual_state_files_for_frequency_groups(self):
        application = QApplication.instance() or QApplication([])
        visa = _KeysightVisa()
        visa.responses["*IDN?"] = "Keysight Technologies,N9020B,MY1,A.39.28"
        driver = SupportedInstrumentDriverFactory().create("spectrum_analyzer", visa)
        execution = TestExecutionService(_Config(), _Provider(driver))
        items = [nf_item("Low"), nf_item("High", frequencies=(11700, 11800), lo_mhz=10600)]
        low_path, high_path = r"D:\Instrument\Low, LNB.state", r"D:\Instrument\High.state"
        for item, path in zip(items, (low_path, high_path), strict=True):
            (_, plan), = noise_figure_plans(item)
            visa.add_manual_state(path, plan)
        visa.responses['MMEM:CAT? "D:\\Instrument"'] = (
            '1000,5000,"[Archive],,","Low, LNB.state,,100","High.state,,200","notes.txt,,10"'
        )
        visa.responses["INST:SEL?"] = "SA"
        state = InstrumentConnectionState("spectrum_analyzer", "频谱仪", "192.0.2.1", True, "N9020B", visa.responses["*IDN?"])
        saved = []
        dialog = NoiseFigureDialog(None, execution, state, driver, items, ("", ""), saved.append)
        try:
            dialog._plans.setCurrentIndex(1)
            with patch.object(QInputDialog, "getText", return_value=("", True)), \
                    patch.object(QInputDialog, "getItem", return_value=(low_path, True)) as choose, \
                    patch("autotesting.presentation.windows.noise_figure_window.run_with_progress",
                          side_effect=lambda _owner, _text, operation: operation()):
                dialog._browse_state()
                self.assertEqual([high_path, low_path], choose.call_args.args[3])
                dialog._plans.setCurrentIndex(2)
                self.assertEqual("", dialog._state_path.text())
                dialog._state_path.setText(high_path)
                dialog._plans.setCurrentIndex(0)
                self.assertEqual("载入 State", dialog._calibrate_button.text())
                self.assertTrue(dialog._calibrate_button.isEnabled())
                dialog._calibrate()
            self.assertIn("已校准 2 组", dialog._status.text())
            self.assertEqual({low_path, high_path}, set(NoiseFigureSettings.from_mapping(vars(saved[-1])).state_paths.values()))
            for item, path in zip((items[1], items[0], items[1]), (high_path, low_path, high_path), strict=True):
                result = execution.execute_test_item(item)
                self.assertEqual((TestStatus.FAILED, 1.3), (result.status, result.value))
                self.assertEqual(path, result.metadata["nf_state_file"])
                self.assertIsNone(result.metadata["nf_applied_front_loss_db"])
                self.assertEqual("7.5", visa.responses["NFIG:CORR:LOSS:BEF:VAL?"])
            self.assertNotIn("NFIG:CAL:INIT;*OPC", visa.writes)
            self.assertEqual(5, sum(command.startswith("MMEM:LOAD:STAT") for command in visa.writes))
        finally:
            dialog.close()
            dialog.deleteLater()
            application.processEvents()

    def test_keysight_single_group_history_survives_restart_and_warns_without_stopping(self):
        visa = _KeysightVisa()
        visa.responses["*IDN?"] = "Keysight Technologies,N9020B,MY1,A.39.28"

        def restart():
            driver = SupportedInstrumentDriverFactory().create("spectrum_analyzer", visa)
            return TestExecutionService(_Config(), _Provider(driver))

        execution = restart()
        (_, plan), = noise_figure_plans(nf_item())
        for _ in range(2):
            last = execution.calibrate_noise_figure(plan, self.settings.resolve(1, 2))
        saved = json.loads(json.dumps(asdict(execution.noise_figure.settings)))
        self.assertEqual(2, len(next(iter(saved["history"].values()))))
        path = last.token.state_file
        self.assertIn("LO9750_RF10695-10950_2P_AVG5_", path)
        execution = restart()
        execution.noise_figure.settings = NoiseFigureSettings.from_mapping(saved)
        visa.state_files[path]["NFIG:CAL:COND?"] = "UNCAL"
        result = execution.execute_test_item(nf_item(limit=5))
        self.assertEqual(TestStatus.MEASURED, result.status)
        self.assertEqual(2.4, result.value)
        self.assertEqual("UNCAL", result.metadata["nf_calibration_status"])
        self.assertEqual(path, result.metadata["nf_state_file"])
        self.assertEqual(last.completed_at.isoformat(timespec="seconds"), result.metadata["nf_calibrated_at"])
        self.assertTrue(all(point.passed is None for point in result.measurements))
        visa.state_files[path]["NFIG:CAL:COND?"] = "CAL"
        self.assertEqual(TestStatus.PASSED, execution.execute_test_item(nf_item(limit=5)).status)
        self.assertEqual(2, visa.writes.count("NFIG:CAL:INIT;*OPC"))

    def test_manual_register_reloads_after_restart_and_updates_warning_light(self):
        application = QApplication.instance() or QApplication([])
        visa = _KeysightVisa()
        driver = KeysightN9030A(visa)
        execution = TestExecutionService(_Config(), _Provider(driver))
        item = nf_item(limit=5)
        (_, plan), = noise_figure_plans(item)
        visa.add_manual_state(1, plan, **{"NFIG:CAL:STAT?": "0"})
        window = MainWindow(ConfigService(YamlConfigRepository()), test_execution_service=execution)
        instruments = window.instrument_connection_service
        state = InstrumentConnectionState("spectrum_analyzer", "频谱仪", "192.0.2.1", True, "N9030A")
        try:
            with patch.object(instruments, "state", return_value=state), patch.object(instruments, "session", return_value=driver):
                window.load_project_config(ProjectConfig(ProjectInfo("噪声系数测试"), [item]))
                dialog = NoiseFigureDialog(window, execution, state, driver, [item], ("1", "2"), lambda _: None)
                dialog._state_path.setText("1")
                dialog._save()
                dialog.close()
                self.assertFalse(execution.noise_figure.calibrations)
                result = execution.execute_test_item(item)
                self.assertEqual(TestStatus.MEASURED, result.status)
                self.assertEqual(1, result.metadata["nf_state_register"])
                self.assertEqual(1, visa.writes.count("*RCL 1"))
                window._refresh_noise_calibration_button()
                self.assertIn("Apply Cal OFF", window._noise_button.toolTip())
                self.assertIn("#bc2525", window._noise_button.styleSheet())
                visa.state_files[1]["NFIG:CAL:STAT?"] = "1"
                visa.state_files[1]["NFIG:CAL:COND?"] = "INTERPCAL"
                self.assertEqual(TestStatus.MEASURED, execution.execute_test_item(item).status)
                window._refresh_noise_calibration_button()
                self.assertIn("#facc15", window._noise_button.styleSheet())
                visa.state_files[1]["NFIG:CAL:COND?"] = "CAL"
                self.assertEqual(TestStatus.PASSED, execution.execute_test_item(item).status)
                window._refresh_noise_calibration_button()
                self.assertIn("#147449", window._noise_button.styleSheet())
        finally:
            window.close()
            wait_until(lambda: window._shutdown_complete)
            application.processEvents()

    def test_keysight_without_matching_state_measures_without_calibration(self):
        visa = _KeysightVisa()
        execution = TestExecutionService(_Config(), _Provider(KeysightN9030A(visa)))
        result = execution.execute_test_item(nf_item())
        self.assertEqual(TestStatus.MEASURED, result.status)
        self.assertIsNone(result.metadata["nf_calibrated_at"])
        self.assertIn("Apply Cal OFF", result.message)
        self.assertNotIn("NFIG:CAL:INIT;*OPC", visa.writes)

    def test_manual_state_must_match_the_plan(self):
        (_, plan), = noise_figure_plans(nf_item())
        path = r"D:\Instrument\Saved.state"
        for command, response, message in (
            ("INST:SEL?", "SA", "Noise Figure 模式"),
            ("NFIG:FREQ:LIST:DATA?", "10700000000,10950000000", "RF 频点与项目不一致"),
            ("NFIG:MODE:DOWN:LOSC:FREQ?", "10600000000", "本振频率与项目不一致"),
            ("NFIG:AVER:COUN?", "10", "平均次数与项目"),
        ):
            with self.subTest(command=command):
                visa = _KeysightVisa()
                driver = KeysightN9030A(visa)
                visa.add_manual_state(path, plan, **{command: response})
                with self.assertRaisesRegex(NoiseFigureCalibrationInvalid, message):
                    driver.load_noise_figure_state(plan, path)

    def test_register_recall_measures_twenty_one_if_sweep_points_for_the_project(self):
        application = QApplication.instance() or QApplication([])
        visa = _KeysightVisa()
        driver = KeysightN9030A(visa)
        execution = TestExecutionService(_Config(), _Provider(driver))
        item = nf_item("Low", frequencies=tuple(range(10700, 11701, 50)))
        (_, plan), = noise_figure_plans(item)
        visa.add_manual_state(1, plan, **{
            "NFIG:FREQ:MODE?": "SWEP", "NFIG:MODE:FREQ:CONT?": "IF",
            "NFIG:FREQ:STAR?": "950000000", "NFIG:FREQ:STOP?": "1950000000", "NFIG:SWE:POIN?": "21",
            "FETC:NFIG:ARR:CORR:NFIG?": ",".join(str(index / 10) for index in range(21)),
            "FETC:NFIG:ARR:CORR:GAIN?": ",".join(str(60 - index) for index in range(21)),
        })
        state = InstrumentConnectionState("spectrum_analyzer", "频谱仪", "192.0.2.1", True, "N9030A")
        dialog = NoiseFigureDialog(None, execution, state, driver, [item], ("", ""), lambda _: None)
        try:
            dialog._state_path.setText("Register 1")
            with patch("autotesting.presentation.windows.noise_figure_window.run_with_progress",
                       side_effect=lambda _owner, _text, operation: operation()):
                dialog._calibrate()
            self.assertIn("已校准 1 组", dialog._status.text())
            result = execution.execute_test_item(item)
            self.assertEqual(21, len(result.measurements))
            self.assertEqual(2, result.value)
            self.assertEqual(40, result.metadata["gain_db_at_worst_nf"])
            self.assertEqual(1, result.metadata["nf_state_register"])
            self.assertEqual(2, visa.writes.count("*RCL 1"))
            self.assertNotIn("NFIG:CAL:INIT;*OPC", visa.writes)

            subset = replace(plan, rf_hz=plan.rf_hz[::2])
            token = driver.load_noise_figure_state(subset, "1")
            readings = driver.measure_noise_figure(subset, token, check_cancelled=lambda: None)
            self.assertEqual(tuple((index / 10, 60 - index) for index in range(0, 21, 2)), readings)
            with self.assertRaisesRegex(NoiseFigureCalibrationInvalid, "扫频未包含项目 RF 频点"):
                driver.load_noise_figure_state(replace(plan, rf_hz=(10.725e9,)), "1")
            with self.assertRaisesRegex(InstrumentDriverError, "寄存器编号"):
                driver.load_noise_figure_state(plan, "129")
        finally:
            dialog.close()
            dialog.deleteLater()
            application.processEvents()

    def test_state_plan_option_uses_all_saved_if_points_and_the_saved_average_count(self):
        application = QApplication.instance() or QApplication([])
        visa = _KeysightVisa()
        driver = KeysightN9030A(visa)
        execution = TestExecutionService(_Config(), _Provider(driver))
        item = nf_item("High", frequencies=tuple(range(11700, 12701, 50)), lo_mhz=10600)
        (_, plan), = noise_figure_plans(item)
        visa.add_manual_state(2, plan, **{
            "NFIG:FREQ:MODE?": "SWEP", "NFIG:MODE:FREQ:CONT?": "IF", "NFIG:AVER:COUN?": "7",
            "NFIG:FREQ:STAR?": "1100000000", "NFIG:FREQ:STOP?": "2100000000", "NFIG:SWE:POIN?": "11",
            "FETC:NFIG:ARR:CORR:NFIG?": ",".join(str(index / 5) for index in range(11)),
            "FETC:NFIG:ARR:CORR:GAIN?": ",".join(str(60 - index) for index in range(11)),
        })
        state = InstrumentConnectionState("spectrum_analyzer", "频谱仪", "192.0.2.1", True, "N9030A")
        saved = []
        dialog = NoiseFigureDialog(None, execution, state, driver, [item], ("", ""), saved.append)
        try:
            self.assertFalse(dialog._use_state_plan.isEnabled())
            dialog._state_path.setText("2")
            self.assertFalse(dialog._use_state_plan.isChecked())
            dialog._use_state_plan.setChecked(True)
            with patch("autotesting.presentation.windows.noise_figure_window.run_with_progress",
                       side_effect=lambda _owner, _text, operation: operation()):
                dialog._calibrate()

            self.assertIn("11 点  ·  平均 7 次", dialog._range.text())
            result = execution.execute_test_item(item)
            self.assertEqual(TestStatus.FAILED, result.status)
            self.assertEqual(7, result.metadata["nf_averages"])
            self.assertEqual(2, result.metadata["nf_state_register"])
            self.assertEqual(2.0, result.value)
            self.assertEqual(50, result.metadata["gain_db_at_worst_nf"])
            self.assertEqual(12.7e9, result.metadata["frequency_hz"])
            self.assertEqual([freq * 1e6 for freq in range(11700, 12701, 100)],
                             [point.metadata["frequency_hz"] for point in result.measurements])
            self.assertEqual([freq * 1e6 for freq in range(1100, 2101, 100)],
                             [point.metadata["if_frequency_hz"] for point in result.measurements])
            self.assertFalse(any(command.startswith(("NFIG:FREQ:", "NFIG:AVER:")) for command in visa.writes))

            execution.noise_figure.settings = NoiseFigureSettings.from_mapping(vars(saved[-1]))
            reopened = NoiseFigureDialog(None, execution, state, driver, [item], ("", ""), saved.append)
            self.addCleanup(reopened.deleteLater)
            self.assertTrue(reopened._use_state_plan.isChecked())
            reopened._use_state_plan.setChecked(False)
            reopened._save()
            self.assertIn("待载入", reopened._status.text())
            self.assertIsNone(execution.noise_figure.calibration_for(driver, plan, ""))
        finally:
            dialog.close()
            dialog.deleteLater()
            application.processEvents()

    def test_state_plan_uses_the_saved_rf_list_and_treats_disabled_averaging_as_one(self):
        visa = _KeysightVisa()
        driver = KeysightN9030A(visa)
        (_, plan), = noise_figure_plans(nf_item())
        visa.add_manual_state(1, plan, **{
            "NFIG:FREQ:LIST:DATA?": "10800000000,11000000000,11200000000",
            "NFIG:AVER:STAT?": "0", "NFIG:AVER:COUN?": "20",
        })
        token = driver.load_noise_figure_state(plan, "1", use_state_plan=True)
        self.assertEqual(((10.8e9, 11e9, 11.2e9), 1), token.state_plan)
        visa.state_files[1]["NFIG:FREQ:LIST:DATA?"] = "10800000000,11000000000"
        with self.assertRaisesRegex(NoiseFigureCalibrationInvalid, "设置已变化"):
            driver.measure_noise_figure(plan, token, check_cancelled=lambda: None)
        self.assertNotIn("INIT:NFIG;*OPC", visa.writes)

    def test_keysight_batch_does_not_confirm_measurement_if_second_calibration_fails(self):
        application = QApplication.instance() or QApplication([])
        visa = _KeysightVisa()
        visa.rejected_commands["NFIG:MODE:DOWN:LOSC:FREQ 10600000000"] = '-221,"Settings conflict"'
        driver = KeysightN9030A(visa)
        execution = TestExecutionService(_Config(), _Provider(driver))
        low = nf_item("NF1")
        high = nf_item("NF2", frequencies=(11700, 11800), lo_mhz=10600)
        state = InstrumentConnectionState("spectrum_analyzer", "频谱仪", "192.0.2.1", True, "N9030A")
        dialog = NoiseFigureDialog(None, execution, state, driver, [low, high], ("1.25", "5"), lambda _: None)
        try:
            with patch.object(QMessageBox, "exec", return_value=QMessageBox.StandardButton.Ok) as confirm, \
                    patch("autotesting.presentation.windows.noise_figure_window.run_with_progress",
                          side_effect=lambda _owner, _text, operation: operation()):
                dialog._calibrate()
            confirm.assert_called_once()
            self.assertEqual(1, visa.writes.count("NFIG:CAL:INIT;*OPC"))
            self.assertEqual((), execution.noise_figure.calibrations)
            self.assertIn("本振 10600 MHz 校准失败", dialog._status.text())
        finally:
            dialog.close()
            dialog.deleteLater()
            application.processEvents()

    def test_workflow_can_use_all_four_aligned_result_lists(self):
        self._calibrate()
        item = nf_item(limit=None)
        workflow = item.parameters["Workflow"]
        outputs = workflow["steps"][0]
        self.assertIn(outputs["action"], dict(search_actions("噪声系数", "频谱仪")))
        scope = workflow_scope(workflow, "2")
        self.assertTrue(all(scope[outputs[key]].kind == "list" for key in NOISE_FIGURE_OUTPUTS))
        copied, _ = clone_steps(workflow["steps"], workflow, {})
        self.assertTrue(all(copied[0][key] != outputs[key] for key in NOISE_FIGURE_OUTPUTS))
        workflow["steps"][-1]["expression"] = "min(nfGains)"
        result = self.execution.execute_test_item(item)
        self.assertEqual(TestStatus.MEASURED, result.status)
        self.assertEqual(54, result.value)
        self.assertEqual([945e6, 1200e6], [point.metadata["if_frequency_hz"] for point in result.measurements])

    def test_runtime_frequency_cannot_bypass_preflight_calibration(self):
        item = nf_item()
        workflow = item.parameters["Workflow"]
        workflow["variables"]["runtime_frequencies"] = [10695]
        workflow["steps"][0]["rf_frequencies"] = "runtime_frequencies"
        with self.assertRaisesRegex(ConfigurationError, "固定值或流程输入"):
            validate_workflow(workflow, item.parameters["WorkflowInputs"])

    def test_calibration_dialog_discovers_nf_action_in_workflow_group(self):
        application = QApplication.instance() or QApplication([])
        item = nf_item(frequencies=(10695,))
        workflow = item.parameters["Workflow"]
        action = workflow["steps"][0]
        workflow["steps"][0] = {"action": "group", "label": "低频段", "body": [action]}
        state = InstrumentConnectionState("spectrum_analyzer", "频谱仪", "192.0.2.1", True, "FSV3030")
        dialog = NoiseFigureDialog(None, self.execution, state, self.driver,
                                   [item, nf_item("NF2", frequencies=(10950,))], ("1.25", "5"), lambda _: None)
        try:
            self.assertEqual(1, dialog._plans.count())
            self.assertEqual((10.695e9, 10.95e9), dialog._plans.currentData().rf_hz)
        finally:
            dialog.close()
            dialog.deleteLater()
            application.processEvents()

    def test_workflow_editor_round_trips_noise_figure_action_and_rule(self):
        application = QApplication.instance() or QApplication([])
        workflow = module_template(NOISE_FIGURE_METHOD)
        editor = WorkflowEditorDialog(workflow)
        try:
            editor.tree.setCurrentItem(editor._items["1"])
            saved = editor.build_workflow()
            self.assertEqual(workflow["steps"][0], saved["steps"][0])
            editor.tree.setCurrentItem(editor._items["2"])
            self.assertEqual(workflow["steps"][1], editor.build_workflow()["steps"][1])
        finally:
            editor.close()
            editor.deleteLater()
            application.processEvents()

    def test_legacy_yaml_is_read_as_a_workflow_with_the_same_parameters(self):
        previous = """project: {name: LNB}
testProgress:
- NF:
    name: 保留名称
    steps: testNoiseFigure
    NFRFFrequenciesMHz: ['10695', 10950]
    NFLOFrequencyMHz: '9750'
    NFAverages: 5.0
    idealValue: 1.1
    DefaultSelected: false
"""
        with TemporaryDirectory() as directory:
            path = Path(directory) / "project.yaml"
            path.write_text(previous, encoding="utf-8")
            item = YamlConfigRepository().load(path).get_test_item("NF")
            self.assertEqual(previous, path.read_text(encoding="utf-8"))
        self.assertEqual("testWorkflowSteps", item.step)
        self.assertEqual("保留名称", item.name)
        self.assertFalse(item.default_selected)
        self.assertNotIn("testNoiseFigure", self.execution.available_steps)
        validate_workflow(item.parameters["Workflow"], item.parameters["WorkflowInputs"])
        self.assertEqual((10.695e9, 10.95e9), noise_figure_plans(item)[0][1].rf_hz)
