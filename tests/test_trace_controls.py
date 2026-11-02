"""迹线控制、冻结参考线的频率轴和多曲线叠加。"""

import os
import re
import unittest
from copy import deepcopy
from types import SimpleNamespace

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from autotesting.application.instrument_state import InstrumentStateManager
from autotesting.application.rf_test_steps import TestExecutionContext, TestExecutionError
from autotesting.application.workflow_test_step import WorkflowTestStep, validate_workflow
from autotesting.domain.models import ConfigurationError
from drivers.keysight_n9020a import KeysightN9020A
from drivers.scpi_instrument import InstrumentDriverError
from tests.test_instrument_drivers import FakeVisaResource
from tests.test_spectrum_steps import LEVELS, resource
from tests.test_workflow_test_step import action, flow, item


class TraceResource(FakeVisaResource):
    def __init__(self):
        super().__init__(resource().responses)
        for trace in range(1, 7):
            self.responses.update({f"TRAC{trace}:UPD?": "1", f"TRAC{trace}:DISP?": "1",
                f"TRAC{trace}:TYPE?": "MAXH", f"TRAC:DATA? TRACE{trace}": ",".join(map(str, LEVELS))})

    def write(self, command):
        result = super().write(command)
        switch = re.fullmatch(r"TRAC([1-6]):(DISP|UPD) (ON|OFF)", command)
        if switch:
            trace, kind, state = switch.groups()
            self.responses[f"TRAC{trace}:{kind}?"] = "1" if state == "ON" else "0"
        mode = re.fullmatch(r"TRAC([1-6]):TYPE (\w+)", command)
        if mode:
            trace, kind = mode.groups()
            self.responses.update({f"TRAC{trace}:TYPE?": kind, f"TRAC{trace}:DISP?": "1", f"TRAC{trace}:UPD?": "1"})
        copy = re.fullmatch(r"TRAC:COPY TRACE([1-6]),TRACE([1-6])", command)
        if copy:
            source, destination = copy.groups()
            self.responses.update({f"TRAC{destination}:UPD?": "0", f"TRAC{destination}:DISP?": "1",
                f"TRAC:DATA? TRACE{destination}": self.responses[f"TRAC:DATA? TRACE{source}"]})
        frequency = re.fullmatch(r"SENS:FREQ:(STAR|STOP) ([0-9.eE+-]+) HZ", command)
        if frequency:
            self.responses[f"SENS:FREQ:{frequency[1]}?"] = frequency[2]
        return result


class TraceControlDriverTest(unittest.TestCase):
    def setUp(self):
        self.visa = TraceResource()
        self.driver = KeysightN9020A(self.visa)

    def test_display_and_update_are_independent(self):
        self.driver.set_trace_display(1, False)
        self.assertEqual("1", self.visa.responses["TRAC1:UPD?"])
        self.driver.set_trace_update(1, False)
        self.assertEqual("0", self.visa.responses["TRAC1:DISP?"])
        self.driver.set_trace_display(1, True)
        self.assertEqual("0", self.visa.responses["TRAC1:UPD?"])
        self.driver.set_trace_update(1, True)
        self.assertEqual("1", self.visa.responses["TRAC1:DISP?"])
        self.assertFalse(any("INIT" in command for command in self.visa.writes))

    def test_restart_always_executes_and_restores_hidden_frozen_state(self):
        self.driver.set_trace_display(1, False)
        self.driver.set_trace_update(1, False)
        self.driver.restart_trace(1)
        self.driver.restart_trace(1)
        self.assertEqual(2, self.visa.writes.count("TRAC1:TYPE MAXH"))
        self.assertEqual("0", self.visa.responses["TRAC1:UPD?"])
        self.assertEqual("0", self.visa.responses["TRAC1:DISP?"])
        self.assertEqual("MAXH", self.visa.responses["TRAC1:TYPE?"])

    def test_copy_freezes_destination_and_preserves_source(self):
        self.driver.copy_trace(1, 3)
        self.assertIn("TRAC:COPY TRACE1,TRACE3", self.visa.writes)
        self.assertEqual("0", self.visa.responses["TRAC3:UPD?"])
        self.assertEqual("1", self.visa.responses["TRAC3:DISP?"])
        self.assertEqual("1", self.visa.responses["TRAC1:UPD?"])
        self.assertEqual(LEVELS, self.driver.read_spectrum_trace(3).amplitudes_dbm)

    def test_frozen_and_copied_axes_survive_changes_to_global_scan_range(self):
        self.driver.set_trace_update(1, False)
        self.driver.copy_trace(1, 2)
        self.driver.set_frequency_range_hz(3e9, 4e9)
        self.visa.responses["SENS:SWE:POIN?"] = "101"
        for trace in (1, 2):
            spectrum = self.driver.read_spectrum_trace(trace)
            self.assertEqual(1e9, spectrum.frequencies_hz[0])
            self.assertEqual(2e9, spectrum.frequencies_hz[-1])
            self.assertEqual(11, len(spectrum.frequencies_hz))
        self.driver.set_trace_update(1, True)
        self.visa.responses.update({"SENS:SWE:POIN?": "3", "TRAC:DATA? TRACE1": "-10,-20,-30"})
        spectrum = self.driver.read_spectrum_trace(1)
        self.assertEqual([3e9, 3.5e9, 4e9], spectrum.frequencies_hz)

    def test_unknown_frozen_axis_is_rejected_instead_of_using_current_axis(self):
        self.visa.responses["TRAC2:UPD?"] = "0"
        with self.assertRaisesRegex(InstrumentDriverError, "原始频率轴"):
            self.driver.read_spectrum_trace(2)
        self.driver.set_trace_update(1, False)
        self.driver.invalidate_trace_axes()
        with self.assertRaises(InstrumentDriverError):
            self.driver.read_spectrum_trace(1)

    def test_invalid_control_parameters_fail_before_writing(self):
        for operation in (
            lambda: self.driver.set_trace_display(0, True), lambda: self.driver.set_trace_display(1, "ON"),
            lambda: self.driver.set_trace_update(7, False), lambda: self.driver.set_trace_update(1.5, True),
            lambda: self.driver.restart_trace(0), lambda: self.driver.copy_trace(1, 1),
            lambda: self.driver.copy_trace(1, 7), lambda: self.driver.copy_trace(1.5, 2),
        ):
            with self.subTest(operation=operation), self.assertRaises(InstrumentDriverError):
                operation()
        self.assertEqual([], self.visa.writes)

    def test_current_trace_operations_do_not_preset_or_get_cached(self):
        manager = InstrumentStateManager(SimpleNamespace(spectrum_analyzer=lambda: self.driver))
        tracked = manager.spectrum_analyzer()
        tracked.set_trace_update(1, False)
        tracked.copy_trace(1, 2)
        tracked.copy_trace(1, 2)
        tracked.set_continuous_sweep(True)
        tracked.read_spectrum_trace(2)
        self.assertNotIn("SYST:PRES", self.visa.writes)
        self.assertEqual(2, self.visa.writes.count("TRAC:COPY TRACE1,TRACE2"))
        self.assertEqual(2, sum(entry["operation"] == "copy_trace" for entry in manager.events))

    def test_forced_initialization_still_presets_before_trace_control(self):
        manager = InstrumentStateManager(SimpleNamespace(spectrum_analyzer=lambda: self.driver))
        manager.begin_item("always")
        manager.spectrum_analyzer().set_trace_display(1, False)
        self.assertEqual("SYST:PRES", self.visa.writes[0])


class TraceControlWorkflowTest(unittest.TestCase):
    def test_control_steps_capture_reference_without_resetting_it(self):
        visa = TraceResource()
        driver = KeysightN9020A(visa)
        manager = InstrumentStateManager(SimpleNamespace(spectrum_analyzer=lambda: driver))
        steps = [action("analyzer_trace_display", enabled=False), action("analyzer_trace_update", enabled=False),
            action("analyzer_trace_copy"), action("analyzer_read_trace", trace="2", seconds="0"),
            action("analyzer_trace_update", enabled=True), action("analyzer_trace_restart"),
            action("result", expression="len(tracePowers)")]
        result = WorkflowTestStep().execute(item(flow(steps)), TestExecutionContext(manager, sleep=lambda _seconds: None))
        self.assertEqual(11, result.value)
        self.assertEqual(2, result.metadata["spectrum_traces"][0]["trace"])
        self.assertEqual("0", visa.responses["TRAC1:DISP?"])
        self.assertEqual("1", visa.responses["TRAC1:UPD?"])
        self.assertEqual("0", visa.responses["TRAC2:UPD?"])
        self.assertNotIn("SYST:PRES", visa.writes)
        details = " ".join(entry.get("detail", "") for entry in result.metadata["workflow_trace"])
        self.assertIn("目标显示且冻结", details)

    def test_trace_numbers_and_same_source_destination_are_validated(self):
        for node in (action("analyzer_trace_display", trace="0"), action("analyzer_trace_update", trace="7"),
                     action("analyzer_trace_restart", trace="2.5"), action("analyzer_trace_copy", source_trace="2", destination_trace="2"),
                     action("analyzer_trace_copy", destination_trace="7")):
            with self.subTest(node=node), self.assertRaises(ConfigurationError):
                validate_workflow(flow([node, action("result")]))
        workflow = flow([action("set", target="number", expression="1"),
            action("analyzer_trace_copy", source_trace="number", destination_trace="number"), action("result")])
        validate_workflow(workflow)
        with self.assertRaisesRegex(TestExecutionError, "不能相同"):
            WorkflowTestStep().execute(item(workflow), TestExecutionContext(None))


class TraceOverlayTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication
        cls.app = QApplication.instance() or QApplication([])

    def test_overlay_uses_original_axes_and_selected_curves(self):
        from PySide6.QtCore import Qt
        from autotesting.presentation.windows.spectrum_results_widget import SpectrumResultsWidget
        traces = [{"step": "1", "trace": 1, "label": "实时", "frequencies_hz": [1e9, 2e9], "amplitudes_dbm": [-30, -20]},
                  {"step": "2", "trace": 2, "label": "参考", "frequencies_hz": [0.5e9, 1e9, 1.5e9], "amplitudes_dbm": [-80, -60, -70]}]
        original = deepcopy(traces)
        widget = SpectrumResultsWidget(traces, [])
        self.addCleanup(widget.close)
        self.assertEqual(1, len(widget.chart.series()))
        widget.overlay_toggle.setChecked(True)
        self.assertEqual([2, 3], [series.count() for series in widget.chart.series()])
        self.assertEqual(500, widget.x_axis.min())
        self.assertEqual(2000, widget.x_axis.max())
        self.assertLess(widget.y_axis.min(), -80)
        self.assertTrue(widget.chart.legend().isVisible())
        self.assertNotEqual(widget.chart.series()[0].color(), widget.chart.series()[1].color())
        widget.trace_list.item(0).setCheckState(Qt.CheckState.Unchecked)
        self.assertEqual(1, len(widget.chart.series()))
        self.assertEqual(1500, widget.x_axis.max())
        widget.trace_list.item(1).setCheckState(Qt.CheckState.Unchecked)
        self.assertEqual(0, len(widget.chart.series()))
        widget.reset.click()
        widget.overlay_toggle.setChecked(False)
        widget.selector.setCurrentIndex(1)
        self.assertEqual(3, widget.series.count())
        self.assertEqual(traces, original)


if __name__ == "__main__":
    unittest.main()
