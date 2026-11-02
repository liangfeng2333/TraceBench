"""PSA/ESA 曲线读取兼容与无复位采集回归。"""

import unittest
from types import SimpleNamespace

from autotesting.application.instrument_state import InstrumentStateManager
from autotesting.application.rf_test_steps import TestExecutionContext
from autotesting.application.workflow_test_step import WorkflowTestStep
from drivers.instrument_factory import SupportedInstrumentDriverFactory
from drivers.scpi_instrument import InstrumentDriverError
from tests.test_instrument_drivers import FakeVisaResource
from tests.test_workflow_test_step import action, flow, item


def resource():
    return FakeVisaResource({"*IDN?": "Agilent Technologies,E4440A,MY1,A.11.21", "UNIT:POW?": "DBM",
        "TRAC1:MODE?": "WRIT", "SENS:FREQ:STAR?": "10000000", "SENS:FREQ:STOP?": "26500000000",
        "SENS:SWE:POIN?": "601", "INST:SEL?": "SA", "FORM:DATA?": "ASC,+8",
        "TRAC:DATA? TRACE1": ",".join(str(-80 + index / 100) for index in range(601))})


class PSACurveTest(unittest.TestCase):
    def driver(self, visa):
        return SupportedInstrumentDriverFactory().create("spectrum_analyzer", visa)

    def test_reads_legacy_mode_and_linear_axis_without_x_series_queries(self):
        visa = resource()
        trace = self.driver(visa).read_spectrum_trace(1)
        self.assertEqual(601, len(trace.amplitudes_dbm))
        self.assertEqual(10e6, trace.frequencies_hz[0])
        self.assertEqual(26.5e9, trace.frequencies_hz[-1])
        self.assertEqual(-80, trace.amplitudes_dbm[0])
        self.assertEqual([], visa.writes)
        self.assertFalse(any("UPD?" in command or "SPAC?" in command for command in visa.queries))

    def test_binary_transfer_format_is_restored_after_success_and_failure(self):
        for fail in (False, True):
            visa = resource()
            visa.responses["FORM:DATA?"] = "REAL,32"
            if fail:
                visa.responses["TRAC:DATA? TRACE1"] = TimeoutError("trace read timeout")
                with self.assertRaises(InstrumentDriverError):
                    self.driver(visa).read_spectrum_trace(1)
            else:
                self.driver(visa).read_spectrum_trace(1)
            self.assertEqual(["FORM:DATA ASC", "FORM:DATA REAL,32"], visa.writes)

    def test_rejects_non_sa_mode_unknown_frozen_axis_and_unsupported_trace(self):
        visa = resource()
        visa.responses["INST:SEL?"] = "PNOISE"
        with self.assertRaisesRegex(InstrumentDriverError, "普通 SA"):
            self.driver(visa).read_spectrum_trace(1)
        visa = resource()
        visa.responses["TRAC1:MODE?"] = "VIEW"
        with self.assertRaisesRegex(InstrumentDriverError, "原始频率轴"):
            self.driver(visa).read_spectrum_trace(1)
        with self.assertRaisesRegex(InstrumentDriverError, "1～3"):
            self.driver(resource()).read_spectrum_trace(4)

    def test_workflow_reads_current_curve_without_preset_or_measurement_settings(self):
        visa = resource()
        driver = self.driver(visa)
        instruments = InstrumentStateManager(SimpleNamespace(spectrum_analyzer=lambda: driver))
        workflow = flow([action("analyzer_read_trace", seconds="0"), action("result", expression="len(tracePowers)")], cleanup=[])
        result = WorkflowTestStep().execute(item(workflow), TestExecutionContext(instruments, analyzer_amplitude_offset_db=10))
        self.assertEqual(601, result.value)
        self.assertEqual([], visa.writes)
        self.assertEqual(601, len(result.metadata["spectrum_traces"][0]["frequencies_hz"]))


if __name__ == "__main__":
    unittest.main()
