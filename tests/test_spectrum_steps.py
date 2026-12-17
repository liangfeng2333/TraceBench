"""频谱步骤的仪器协议、数据语义、文件落盘和编辑器集成。"""

import base64
import csv
import os
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from autotesting.application.instrument_state import InstrumentStateManager
from autotesting.application.rf_test_steps import TestExecutionCancelled, TestExecutionContext, TestExecutionError
from autotesting.application.workflow_editing import clone_steps
from autotesting.application.workflow_schema import ACTIONS, SPECIAL_INSTRUMENT_ACTIONS, new_action, search_actions
from autotesting.application.workflow_test_step import WorkflowTestStep, validate_workflow, workflow_scope
from autotesting.domain.models import ConfigurationError
from drivers.agilent_e8251a import AgilentE8251A
from drivers.keysight_n9020a import KeysightN9020A
from drivers.scpi_instrument import InstrumentDriverError
from drivers.spectrum_analysis import SpectrumTrace, find_trace_peaks, strongest_in_window
from tests.test_instrument_drivers import FakeVisaResource
from tests.test_workflow_test_step import action, flow, item


PNG = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jRZkAAAAASUVORK5CYII=")
LEVELS = [-100., -60., -100., -40., -40., -100., -10., -100., -50., -100., -100.]


def resource():
    result = FakeVisaResource({
        "*IDN?": "Keysight Technologies,N9020A,MY1,A.01",
        "MMEM:CDIR?": '"D:\\Users\\Instrument\\Documents"',
        "UNIT:POW?": "DBM", "SENS:FREQ:STAR?": "1000000000", "SENS:FREQ:STOP?": "2000000000",
        "SENS:SWE:POIN?": "11", "INST:SEL?": "SA", "CONF?": "SAN",
        "TRAC:DATA? TRACE1": ",".join(map(str, LEVELS)), "SENS:AVER:COUN?": "10", "TRAC1:TYPE?": "MAXH",
        "TRAC1:UPD?": "1", "TRAC1:DISP?": "1",
        "FORM:DATA?": "ASC,8",
    })
    result.query_binary_values = Mock(return_value=PNG)
    return result


class SpectrumDriverTest(unittest.TestCase):
    def test_vertical_scale_sets_log_spacing_without_changing_reference(self):
        visa = resource()
        driver = KeysightN9020A(visa)
        for value in (0.1, 1, 5, 10, 20):
            driver.set_scale_db_per_division(value)
        self.assertEqual([command for value in (0.1, 1, 5, 10, 20) for command in (
            "DISP:WIND:TRAC:Y:SPAC LOG", f"DISP:WIND:TRAC:Y:PDIV {value:g} DB")], visa.writes)
        for value in (0, -1, 0.09, 20.01, float("nan"), float("inf")):
            visa.writes.clear()
            with self.subTest(value=value), self.assertRaises(InstrumentDriverError):
                driver.set_scale_db_per_division(value)
            self.assertEqual([], visa.writes)

    def test_vertical_scale_cache_reapplies_after_mode_change(self):
        visa = resource()
        analyzer = KeysightN9020A(visa)
        manager = InstrumentStateManager(SimpleNamespace(spectrum_analyzer=lambda: analyzer))
        tracked = manager.spectrum_analyzer()
        tracked.set_scale_db_per_division(5)
        tracked.set_scale_db_per_division(5)
        self.assertEqual(1, visa.writes.count("DISP:WIND:TRAC:Y:PDIV 5 DB"))
        tracked.select_phase_noise()
        tracked.select_spectrum_analyzer()
        tracked.set_scale_db_per_division(5)
        self.assertEqual(2, visa.writes.count("DISP:WIND:TRAC:Y:PDIV 5 DB"))

    def test_configuration_commands_do_not_switch_to_single_sweep(self):
        visa = resource()
        driver = KeysightN9020A(visa)
        driver.set_frequency_range_hz(3e9, 4e9)
        driver.configure_input(20, auto=False, preamp=True)
        driver.set_detector(2, "POS")
        driver.set_trace_mode(1, "MAXH", 10, clear=True)
        driver.configure_sweep(20001, 0.5, auto=False)
        self.assertEqual(["SENS:FREQ:STOP 4000000000 HZ", "SENS:FREQ:STAR 3000000000 HZ"], visa.writes[:2])
        for command in ("SENS:POW:ATT:AUTO OFF", "SENS:POW:ATT 20 DB", "SENS:POW:GAIN:STAT ON",
                        "SENS:DET2:AUTO OFF", "SENS:DET2:FUNC POS", "TRAC1:TYPE MAXH",
                        "SENS:SWE:POIN 20001", "SENS:SWE:TIME 0.5 S"):
            self.assertIn(command, visa.writes)
        self.assertFalse(any("INIT" in command for command in visa.writes))

    def test_trace_mode_without_clear_preserves_accumulation(self):
        visa = resource()
        driver = KeysightN9020A(visa)
        driver.set_trace_mode(1, "MAXH", 10, clear=False)
        self.assertEqual([], visa.writes)
        driver.set_trace_mode(1, "AVER", 5, clear=False)
        self.assertEqual(["SENS:AVER:COUN 5", "TRAC1:TYPE AVER"], visa.writes)

    def test_invalid_configuration_rejected_before_io(self):
        for operation in (
            lambda driver: driver.set_frequency_range_hz(2e9, 1e9),
            lambda driver: driver.configure_input(-1),
            lambda driver: driver.set_detector(1.5, "POS"),
            lambda driver: driver.set_detector(1, "bad"),
            lambda driver: driver.set_trace_mode(1, "MAXH", 2.5),
            lambda driver: driver.configure_sweep(20002),
            lambda driver: driver.configure_sweep(1001, float("nan")),
        ):
            visa = resource()
            with self.subTest(operation=operation), self.assertRaises(InstrumentDriverError):
                operation(KeysightN9020A(visa))
            self.assertEqual([], visa.writes)

    def test_reads_standard_sa_frequency_axis_without_unsupported_spacing_query(self):
        visa = resource()
        trace = KeysightN9020A(visa).read_spectrum_trace()
        self.assertEqual([1e9 + i * 1e8 for i in range(11)], trace.frequencies_hz)
        self.assertEqual(LEVELS, trace.amplitudes_dbm)
        self.assertFalse(any("SPAC?" in command for command in visa.queries))
        visa.responses.update({"SENS:SWE:POIN?": "3", "SENS:FREQ:STOP?": "10000000000",
            "TRAC:DATA? TRACE1": "-10,-20,-30"})
        trace = KeysightN9020A(visa).read_spectrum_trace()
        self.assertEqual(5.5e9, trace.frequencies_hz[1])
        self.assertEqual(1e9, trace.frequencies_hz[0])
        self.assertEqual(10e9, trace.frequencies_hz[-1])

    def test_rejects_wrong_units_invalid_trace_or_changed_axes(self):
        for updates in ({"UNIT:POW?": "DBUV"}, {"TRAC:DATA? TRACE1": "-10,nan,-20"},
                        {"SENS:SWE:POIN?": "12"}, {"SENS:FREQ:STOP?": "0"},
                        {"INST:SEL?": "PNOISE"}, {"CONF?": "CHP"}):
            visa = resource()
            visa.responses.update(updates)
            with self.subTest(updates=updates), self.assertRaises(InstrumentDriverError):
                KeysightN9020A(visa).read_spectrum_trace()
        visa = resource()
        query = visa.query
        calls = 0
        def changing(command):
            nonlocal calls
            if command == "SENS:FREQ:STOP?":
                calls += 1
                return "3000000000" if calls == 2 else "2000000000"
            return query(command)
        visa.query = changing
        with self.assertRaisesRegex(InstrumentDriverError, "发生变化"):
            KeysightN9020A(visa).read_spectrum_trace()

    def test_png_binary_transfer_checks_completeness_and_restores_timeout(self):
        visa = resource()
        driver = KeysightN9020A(visa)
        self.assertEqual(PNG, driver.screenshot(5).data)
        store = visa.writes[0].removeprefix("MMEM:STOR:SCR ")
        visa.query_binary_values.assert_called_once_with("MMEM:DATA? " + store, datatype="B", container=bytes, expect_termination=False)
        self.assertEqual(3000, visa.timeout)
        for response in (PNG[:-4], b"not png"):
            visa.query_binary_values.return_value = response
            with self.assertRaises(InstrumentDriverError):
                driver.screenshot()
            self.assertEqual(3000, visa.timeout)
        visa.query_binary_values.side_effect = TimeoutError("timeout")
        with self.assertRaisesRegex(InstrumentDriverError, "传输失败"):
            driver.screenshot()
        self.assertEqual(3000, visa.timeout)

    def test_sweep_configuration_then_fixed_frequency_restores_mode_and_cache(self):
        visa = FakeVisaResource()
        driver = AgilentE8251A(visa)
        manager = InstrumentStateManager(SimpleNamespace(signal_source=lambda: driver))
        source = manager.signal_source()
        source.set_frequency_hz(1e9)
        source.configure_frequency_sweep(1e9, 2e9, -40, 101, 0.01, spacing="LOG")
        self.assertIn("SOUR:LIST:TYPE STEP", visa.writes)
        self.assertIn("SOUR:SWE:SPAC LOG", visa.writes)
        self.assertIn("SOUR:FREQ:MODE LIST", visa.writes)
        self.assertIn("INIT:CONT ON", visa.writes)
        self.assertNotIn("OUTP:STAT ON", visa.writes)
        source.set_frequency_hz(1e9)
        self.assertEqual(["ABOR", "INIT:CONT OFF", "SOUR:FREQ:MODE CW", "SOUR:FREQ:CW 1000000000 HZ"], visa.writes[-4:])

    def test_source_sweep_validation_and_configuration_without_start(self):
        visa = FakeVisaResource()
        driver = AgilentE8251A(visa)
        for points, dwell in ((1, 0.01), (1602, 0.01), (10, 0), (2.5, 1)):
            with self.assertRaises(InstrumentDriverError):
                driver.configure_frequency_sweep(1e9, 2e9, -40, points, dwell)
        self.assertEqual([], visa.writes)
        driver.configure_frequency_sweep(1e9, 2e9, -30, continuous=False, start_immediately=False)
        self.assertNotIn("INIT:IMM", visa.writes)
        self.assertNotIn("INIT:CONT ON", visa.writes)

    def test_screenshot_of_current_display_does_not_preset_instrument(self):
        visa = resource()
        analyzer = KeysightN9020A(visa)
        manager = InstrumentStateManager(SimpleNamespace(spectrum_analyzer=lambda: analyzer))
        self.assertEqual(PNG, manager.spectrum_analyzer().screenshot().data)
        self.assertFalse(any("PRES" in command for command in visa.writes))
        self.assertFalse(manager.spectrum_analyzer().ready)


class SpectrumPeakTest(unittest.TestCase):
    def setUp(self):
        self.trace = SpectrumTrace([1e9 + i * 1e8 for i in range(11)], LEVELS)

    def test_excludes_carrier_merges_flat_tops_and_sorts_by_level(self):
        peaks = find_trace_peaks(self.trace, 1e9, 2e9, [1.55e9, 1.65e9], -80, 0, 10)
        self.assertEqual([-40, -50, -60], [peak.amplitude_dbm for peak in peaks])
        self.assertEqual([1.3e9, 1.8e9, 1.1e9], [peak.frequency_hz for peak in peaks])
        separated = find_trace_peaks(self.trace, 1e9, 2e9, [], -80, 3e8, 10)
        self.assertEqual([-10, -40], [peak.amplitude_dbm for peak in separated])

    def test_empty_results_window_coverage_and_near_peak(self):
        self.assertEqual([], find_trace_peaks(self.trace, 1e9, 2e9, [], 0, 0, 10))
        peak = strongest_in_window(self.trace, 1.6e9, 2e8)
        self.assertEqual((1.6e9, -10), (peak.frequency_hz, peak.amplitude_dbm))
        with self.assertRaisesRegex(InstrumentDriverError, "完整位于"):
            strongest_in_window(self.trace, 2e9, 2e8)
        with self.assertRaisesRegex(InstrumentDriverError, "没有扫描点"):
            strongest_in_window(self.trace, 1.65e9, 1e6)


class SpectrumWorkflowTest(unittest.TestCase):
    def test_vertical_scale_uses_parameter_and_rejects_invalid_values(self):
        visa = resource()
        workflow = flow([action("analyzer_scale", value="scale"), action("result")], inputs=[
            {"name": "scale", "label": "纵轴刻度", "type": "number", "default": 5}])
        WorkflowTestStep().execute(item(workflow), self.context(visa))
        self.assertIn("DISP:WIND:TRAC:Y:PDIV 5 DB", visa.writes)
        for value in ("0", "0.09", "20.1", "True"):
            with self.subTest(value=value), self.assertRaises(ConfigurationError):
                validate_workflow(flow([action("analyzer_scale", value=value), action("result")]))
        workflow["inputs"][0]["default"] = 25
        with self.assertRaises(ConfigurationError):
            validate_workflow(workflow)
        dynamic = flow([action("set", target="scale", expression="0"),
            action("analyzer_scale", value="scale"), action("result")])
        validate_workflow(dynamic)
        visa.writes.clear()
        with self.assertRaisesRegex(TestExecutionError, "Scale"):
            WorkflowTestStep().execute(item(dynamic), self.context(visa))
        self.assertFalse(any("PDIV" in command for command in visa.writes))

    def context(self, visa=None, **kwargs):
        analyzer = KeysightN9020A(visa or resource())
        provider = SimpleNamespace(spectrum_analyzer=lambda: analyzer)
        return TestExecutionContext(provider, sleep=lambda seconds: None, **kwargs)

    def test_frequency_point_maximum_minimum_and_fixed(self):
        for mode, expected_command in (("maximum", "CALC:MARK1:MAX"), ("minimum", "CALC:MARK1:MIN"),
                                       ("fixed", "CALC:MARK1:X 1500000000 HZ")):
            with self.subTest(mode=mode):
                visa = resource()
                visa.responses.update({"CALC:MARK1:X?": "1500000010", "CALC:MARK1:Y?": "-32.5"})
                step = action("analyzer_frequency_point", mode=mode,
                              frequency="1500" if mode == "fixed" else "unused_variable")
                workflow = flow([step, action("result", expression="pointPower")], cleanup=[])
                result = WorkflowTestStep().execute(item(workflow), self.context(visa, analyzer_amplitude_offset_db=5))
                self.assertIn(expected_command, visa.writes)
                self.assertIn("DISP:WIND:TRAC:Y:RLEV:OFFS 5 DB", visa.writes)
                self.assertEqual(1500000010, result.metadata["workflow_variables"]["pointFrequency"])
                self.assertEqual(-32.5, result.value)

    def test_frequency_point_offset_preserves_existing_marker_and_resolves_delta_reference(self):
        for mode in ("POS", "DELT", "OFF"):
            with self.subTest(mode=mode):
                visa = resource()
                visa.responses.update({
                    "CALC:MARK2:MODE?": mode, "CALC:MARK2:X?": "-1000000" if mode == "DELT" else "1499000000",
                    "CALC:MARK2:REF?": "3", "CALC:MARK3:MODE?": "FIX", "CALC:MARK3:X?": "1500000000",
                    "CALC:MARK2:Y?": "-40",
                })
                write = visa.write

                def move_marker(command):
                    if command == "CALC:MARK2:X 1494000000 HZ":
                        visa.responses["CALC:MARK2:X?"] = "1494000000"
                    return write(command)

                analyzer = KeysightN9020A(visa)
                state = InstrumentStateManager(SimpleNamespace(spectrum_analyzer=lambda: analyzer))
                context = TestExecutionContext(state)
                workflow = flow([action("analyzer_frequency_point", mode="offset", marker="2", frequency="-5"),
                                 action("result", expression="pointFrequency")], cleanup=[])
                with patch.object(visa, "write", side_effect=move_marker):
                    if mode == "OFF":
                        with self.assertRaisesRegex(TestExecutionError, "请先设置标记"):
                            WorkflowTestStep().execute(item(workflow), context)
                        self.assertEqual([], visa.writes)
                        continue
                    result = WorkflowTestStep().execute(item(workflow), context)
                self.assertNotIn("SYST:PRES", visa.writes)
                self.assertNotIn("CALC:MARK2:MAX", visa.writes)
                self.assertIn("CALC:MARK2:X 1494000000 HZ", visa.writes)
                self.assertIn("基准 1499000000 Hz", result.metadata["workflow_trace"][0]["detail"])
                self.assertEqual(1494000000, result.value)

    def test_frequency_point_rejects_out_of_span_and_invalid_marker(self):
        visa = resource()
        step = action("analyzer_frequency_point", mode="fixed", frequency="999")
        workflow = flow([step, action("result")], cleanup=[])
        with self.assertRaisesRegex(TestExecutionError, "当前非零扫描范围"):
            WorkflowTestStep().execute(item(workflow), self.context(visa))
        self.assertFalse(any(command.startswith("CALC:MARK") for command in visa.writes))
        step["marker"] = "1.5"
        with self.assertRaisesRegex(ConfigurationError, "marker"):
            validate_workflow(workflow)

    def test_all_analyzer_actions_execute_and_persist_curve_and_files(self):
        with tempfile.TemporaryDirectory() as directory:
            steps = [action(kind) for kind in (
                "analyzer_frequency_range", "analyzer_input", "analyzer_detector", "analyzer_trace_mode", "analyzer_sweep")]
            steps += [action("analyzer_near_peak", frequency="1600", width="200", seconds="0"),
                action("analyzer_find_peaks", exclude="[1550, 1650]", seconds="0"),
                action("analyzer_read_trace", save_csv=True, directory=directory, seconds="0"),
                action("analyzer_screenshot", directory=directory), action("result", expression="max(tracePowers)")]
            result = WorkflowTestStep().execute(item(flow(steps)), self.context())
            variables = result.metadata["workflow_variables"]
            self.assertEqual(-10, result.value)
            self.assertEqual([-40, -50, -60], variables["peakPowers"])
            self.assertEqual(1.6e9, variables["peakFrequency"])
            self.assertEqual(LEVELS, variables["tracePowers"])
            self.assertEqual(11, len(variables["frequencies"]))
            self.assertEqual(1, len(result.metadata["spectrum_traces"]))
            files = result.metadata["artifacts"]
            self.assertEqual(["csv", "png"], [entry["type"] for entry in files])
            self.assertEqual(PNG, Path(files[1]["path"]).read_bytes())
            with Path(files[0]["path"]).open(encoding="utf-8-sig", newline="") as stream:
                rows = list(csv.reader(stream))
            self.assertEqual(["频率(Hz)", "电平(dBm)"], rows[0])
            self.assertEqual(12, len(rows))
            self.assertTrue(all(Path(entry["path"]).parent == Path(directory) for entry in files))

    def test_default_directory_and_same_prefix_do_not_overwrite(self):
        with tempfile.TemporaryDirectory() as directory, patch(
                "autotesting.application.workflow_spectrum.data_directory", return_value=Path(directory)):
            workflow = flow([action("analyzer_screenshot"), action("analyzer_screenshot"), action("result")])
            result = WorkflowTestStep().execute(item(workflow), self.context())
            paths = [Path(entry["path"]) for entry in result.metadata["artifacts"]]
            self.assertNotEqual(paths[0], paths[1])
            self.assertEqual(Path(directory) / "captures", paths[0].parent)
            self.assertTrue(all(path.read_bytes() == PNG for path in paths))

    def test_invalid_values_and_output_aliasing_rejected(self):
        invalid = [action("analyzer_frequency_range", start="2000", stop="1000"),
            action("analyzer_input", attenuation="-1"), action("analyzer_detector", trace="1.5"),
            action("analyzer_sweep", points="20002"), action("analyzer_trace_mode", count="0"),
            action("analyzer_find_peaks", exclude="[1500]"), action("analyzer_find_peaks", exclude="[1600, 1500]"),
            action("analyzer_find_peaks", separation="-1"), action("analyzer_screenshot", seconds="0"),
            action("analyzer_screenshot", prefix="../outside"),
            action("analyzer_read_trace", frequency_target="tracePowers"),
            action("source_sweep", points="1"), action("source_sweep", start="1000", stop="1000")]
        for node in invalid:
            with self.subTest(node=node), self.assertRaises(ConfigurationError):
                validate_workflow(flow([node, action("result")]))
        with self.assertRaisesRegex(ConfigurationError, "只读"):
            validate_workflow(flow([action("analyzer_read_trace", frequency_target="analyzerOffset"), action("result")]))

    def test_dynamic_values_checked_at_runtime(self):
        workflow = flow([action("set", target="points", expression="1"),
            action("analyzer_sweep", points="points"), action("result")])
        validate_workflow(workflow)
        with self.assertRaises(TestExecutionError):
            WorkflowTestStep().execute(item(workflow), self.context())

    def test_result_scope_copy_and_large_curves(self):
        node = action("analyzer_read_trace")
        workflow = flow([node, action("result", expression="len(tracePowers)")])
        symbols = workflow_scope(workflow, "2")
        self.assertEqual("list", symbols["tracePowers"].kind)
        self.assertEqual("list", symbols["frequencies"].kind)
        copied, _ = clone_steps(workflow["steps"], workflow, {})
        self.assertNotEqual("tracePowers", copied[0]["target"])
        self.assertIn(copied[0]["target"], copied[1]["expression"])
        self.assertNotEqual("frequencies", copied[0]["frequency_target"])
        context = self.context()
        context.instruments.spectrum_analyzer().read_spectrum_trace = Mock(return_value=SpectrumTrace(
            [1e9 + i for i in range(20001)], [-30.] * 20001))
        result = WorkflowTestStep().execute(item(workflow), context)
        self.assertEqual(20001, result.value)

    def test_cancellation_during_refresh_prevents_capture_and_save(self):
        cancelled = False
        context = self.context(is_cancelled=lambda: cancelled)
        context.instruments.spectrum_analyzer().read_spectrum_trace = Mock()
        def sleep(seconds):
            nonlocal cancelled
            cancelled = True
        context.sleep = sleep
        with self.assertRaises(TestExecutionCancelled):
            WorkflowTestStep().execute(item(flow([action("analyzer_read_trace"), action("result")])), context)
        context.instruments.spectrum_analyzer().read_spectrum_trace.assert_not_called()

    def test_source_sweep_workflow_calls_driver_and_cleans_rf(self):
        visa = FakeVisaResource()
        source = AgilentE8251A(visa)
        context = TestExecutionContext(SimpleNamespace(signal_source=lambda: source))
        result = WorkflowTestStep().execute(item(flow([action("source_sweep"), action("result") ])), context)
        self.assertEqual(0, result.value)
        self.assertIn("SOUR:FREQ:MODE LIST", visa.writes)
        self.assertIn("OUTP:STAT OFF", visa.writes)
        self.assertNotIn("OUTP:STAT ON", visa.writes)


class SpectrumEditorTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication
        cls.app = QApplication.instance() or QApplication([])

    def test_actions_are_available_and_roundtrip_through_real_editor(self):
        from autotesting.presentation.windows.workflow_editor_window import WorkflowEditorDialog
        available = {key for key, _ in search_actions()}
        self.assertTrue(SPECIAL_INSTRUMENT_ACTIONS <= available)
        for kind in sorted(SPECIAL_INSTRUMENT_ACTIONS | {"analyzer_scale"}):
            with self.subTest(kind=kind):
                dialog = WorkflowEditorDialog(flow([action("result")]))
                self.addCleanup(dialog.close)
                dialog.add_action(kind)
                draft = dialog.build_workflow()
                validate_workflow(draft)
                node = next(node for node in draft["steps"] if node["action"] == kind)
                self.assertEqual(set(new_action(kind)), set(node))
                if "directory" in dialog._fields:
                    dialog._fields["directory"].setText("D:/测试截图")
                    self.assertEqual("D:/测试截图", dialog.build_workflow()["steps"][0]["directory"])
                if kind == "analyzer_scale":
                    self.assertIn("analyzer_scale", {key for key, _ in search_actions("Scale", "频谱仪")})
                    dialog._fields["value"].setText("5")
                    self.assertEqual("dB/div", dialog._fields["value"].unit.currentText())
                    self.assertEqual("5", dialog.build_workflow()["steps"][0]["value"])

    def test_frequency_point_editor_exposes_only_the_active_frequency_input(self):
        from autotesting.presentation.windows.workflow_editor_window import WorkflowEditorDialog
        dialog = WorkflowEditorDialog(flow([action("analyzer_frequency_point"), action("result")]))
        self.addCleanup(dialog.close)
        self.assertFalse(dialog.form.isRowVisible(dialog._fields["frequency"]))

        modes = dialog._fields["mode"]
        modes.setCurrentIndex(modes.findData("offset"))
        self.assertIs(modes, dialog._fields["mode"])
        frequency = dialog._fields["frequency"]
        self.assertTrue(dialog.form.isRowVisible(frequency))
        self.assertIn("偏移", dialog.form.labelForField(frequency).text())
        frequency.setText("-5")
        saved = dialog.build_workflow()["steps"][0]
        self.assertEqual(("offset", "-5"), (saved["mode"], saved["frequency"]))

    def test_curve_viewer_displays_saved_frequency_axis(self):
        from autotesting.presentation.windows.spectrum_results_widget import SpectrumResultsWidget
        widget = SpectrumResultsWidget([{"step": "1", "label": "测试", "frequencies_hz": [1e9, 2e9],
            "amplitudes_dbm": [-30, -20]}], [])
        self.addCleanup(widget.close)
        self.assertEqual(2, widget.series.count())
        self.assertEqual(1000, widget.series.at(0).x())
        self.assertEqual(2000, widget.x_axis.max())
        self.assertEqual("电平（dBm）", widget.y_axis.titleText())


if __name__ == "__main__":
    unittest.main()
