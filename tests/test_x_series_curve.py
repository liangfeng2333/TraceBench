"""N9030A A.14.54 实机协议回归：普通 SAN 曲线不查询不存在的横轴间隔。"""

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
    return FakeVisaResource({
        "*IDN?": "Agilent Technologies,N9030A,MY54170659,A.14.54",
        "UNIT:POW?": "DBM", "INST:SEL?": "SA", "CONF?": "SAN",
        "TRAC1:UPD?": "1", "SENS:FREQ:STAR?": "1.0000000E+07",
        "SENS:FREQ:STOP?": "4.3000000000E+10", "SENS:SWE:POIN?": "1001",
        "FORM:DATA?": "ASC,8",
        "TRAC:DATA? TRACE1": ",".join(str(-70 + i / 100) for i in range(1001)),
        "DISP:WIND:TRAC:X:SCAL:SPAC?": TimeoutError("Undefined header"),
    })


class XSeriesCurveTest(unittest.TestCase):
    def test_n9030a_workflow_reads_current_max_hold_curve_without_writes(self):
        visa = resource()
        driver = SupportedInstrumentDriverFactory().create("spectrum_analyzer", visa)
        manager = InstrumentStateManager(SimpleNamespace(spectrum_analyzer=lambda: driver))
        workflow = flow([action("analyzer_read_trace", seconds="0"),
                         action("result", expression="len(tracePowers)")], cleanup=[])
        result = WorkflowTestStep().execute(item(workflow), TestExecutionContext(manager))
        self.assertEqual(1001, result.value)
        curve = result.metadata["spectrum_traces"][0]
        self.assertEqual(10e6, curve["frequencies_hz"][0])
        self.assertEqual(43e9, curve["frequencies_hz"][-1])
        self.assertEqual(21.505e9, curve["frequencies_hz"][500])
        self.assertEqual(-60, curve["amplitudes_dbm"][-1])
        self.assertFalse(any("SPAC?" in command for command in visa.queries))
        self.assertEqual([], visa.writes)

    def test_non_spectrum_measurements_are_rejected_without_switching_instrument(self):
        for command, response in (("INST:SEL?", "PNOISE"), ("CONF?", "CHP")):
            with self.subTest(command=command, response=response):
                visa = resource()
                visa.responses[command] = response
                driver = SupportedInstrumentDriverFactory().create("spectrum_analyzer", visa)
                with self.assertRaisesRegex(InstrumentDriverError, "SA"):
                    driver.read_spectrum_trace()
                self.assertNotIn("TRAC:DATA? TRACE1", visa.queries)
                self.assertEqual([], visa.writes)


if __name__ == "__main__":
    unittest.main()
