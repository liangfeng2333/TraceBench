"""通过模拟 VISA 会话核对 FSV3030 使用的 SCPI 协议。"""

import unittest
from unittest.mock import Mock

from drivers.rohde_schwarz_fsv3030 import RohdeSchwarzFSV3030
from drivers.scpi_instrument import InstrumentDriverError, PhaseNoiseDataNotReady, SpectrumMarker
from tests.test_instrument_drivers import FakeVisaResource


class RohdeSchwarzFSV3030Test(unittest.TestCase):
    def test_spectrum_configuration_and_delta_reuse_the_normal_marker(self) -> None:
        resource = FakeVisaResource({
            "CALC:MARK1:X?": "29000000000",
            "CALC:MARK1:Y?": "-32.5",
            "CALC:DELT1:Y?": "-27.5",
        })
        driver = RohdeSchwarzFSV3030(resource)

        driver.select_spectrum_analyzer()
        driver.set_center_frequency_hz(29e9)
        driver.set_reference_level_dbm(20)
        self.assertEqual(SpectrumMarker(29e9, -32.5), driver.peak_marker())
        self.assertEqual(-27.5, driver.delta_marker_at_offset(-5e6))
        self.assertEqual([
            "INST:SEL SAN",
            "SENS:FREQ:CENT 29000000000 HZ",
            "DISP:TRAC:Y:RLEV 20 DBM",
            "CALC:MARK1:STAT ON",
            "CALC:MARK1:MAX",
            "CALC:MARK1:STAT ON",
            "CALC:DELT1:STAT ON",
            "CALC:DELT1:X -5000000 HZ",
        ], resource.writes)

        with self.assertRaises(InstrumentDriverError):
            driver.set_center_frequency_hz(31e9)

    def test_trace_uses_the_instrument_axis_and_restores_transfer_format(self) -> None:
        resource = FakeVisaResource({
            "INST:SEL?": "SAN",
            "SENS:FREQ:SPAN?": "300",
            "UNIT:POW?": "DBM",
            "FORM:DATA?": "REAL,32",
            "TRAC:X? TRACE2": "100,200,400",
            "TRAC:DATA? TRACE2": "-90,-80,-70",
        })
        driver = RohdeSchwarzFSV3030(resource)

        trace = driver.read_spectrum_trace(2)
        self.assertEqual([100, 200, 400], trace.frequencies_hz)
        self.assertEqual([-90, -80, -70], trace.amplitudes_dbm)
        self.assertEqual(["FORM:DATA ASC", "FORM:DATA REAL,32"], resource.writes)

        resource.responses["TRAC:DATA? TRACE2"] = TimeoutError("trace timeout")
        with self.assertRaises(InstrumentDriverError):
            driver.read_spectrum_trace(2)
        self.assertEqual("FORM:DATA REAL,32", resource.writes[-1])

    def test_copies_trace_with_destination_first(self) -> None:
        resource = FakeVisaResource({"DISP:TRAC2:MODE?": "BLAN"})

        RohdeSchwarzFSV3030(resource).copy_trace(1, 2)

        self.assertEqual(["DISP:TRAC2:MODE VIEW", "TRAC:COPY TRACE2,TRACE1"], resource.writes)

    def test_phase_noise_waits_for_completed_sweep(self) -> None:
        resource = FakeVisaResource()
        resource.query = Mock(side_effect=["PNO", "0", "+1", "0", "1000", "-91.25"])
        driver = RohdeSchwarzFSV3030(resource)

        driver.select_phase_noise()
        driver.search_phase_noise_carrier()
        self.assertEqual(-91.25, driver.phase_noise_marker_at(1000))
        self.assertEqual([
            "INST:SEL PNO", "INIT:CONT OFF", "SENS:FREQ:TRAC ON", "SENS:POW:TRAC ON",
            "INIT:IMM;*OPC", "CALC:SNO1:STAT ON", "CALC:SNO1:X 1000 HZ",
        ], resource.writes)
        self.assertEqual(3000, resource.timeout)

    def test_k40_invalid_readings_and_option(self):
        resource = FakeVisaResource({"INST:SEL?": "SAN", "CALC:SNO2:X?": "100",
                                     "CALC:SNO2:Y?": "9.91E37"})
        driver = RohdeSchwarzFSV3030(resource)
        with self.assertRaisesRegex(InstrumentDriverError, "K40"):
            driver.select_phase_noise()
        with self.assertRaisesRegex(InstrumentDriverError, "1000"):
            driver.position_phase_noise_marker(1000, 2)
        with self.assertRaises(PhaseNoiseDataNotReady):
            driver.read_phase_noise_marker(2)

    def test_k40_phase_noise_workflow(self):
        from autotesting.application.method_templates import module_template
        from autotesting.application.rf_test_steps import TestExecutionContext
        from autotesting.application.workflow_test_step import WorkflowTestStep
        from tests.test_workflow_test_step import item
        from tests.test_workflow_methods import provider

        for legacy in (True, False):
            flow = module_template("testPNSteps")
            steps = flow["steps"][0]["body"]
            options = {}
            if legacy:
                steps.remove(next(n for n in steps if n["action"] == "if"))
                flow["inputs"] = [v for v in flow["inputs"] if v["name"] not in ("PNCarrierMHz", "PNCarrierDbm")]
            else:
                options = dict(PNCarrierMHz=1101, PNCarrierDbm=-29, SSFreq=11701, SSPow=-60)
            resource = FakeVisaResource()
            resource.query = Mock(side_effect=['"PNOISE"', '0', '1', '0', '100', '-65',
                                               '1000', '-75', '10000', '-85', '100000', '-95'])
            instruments = provider()
            instruments.spectrum_analyzer.return_value = RohdeSchwarzFSV3030(resource)
            result = WorkflowTestStep().execute(item(flow, WorkflowInputs=options), TestExecutionContext(instruments, sleep=lambda _: None))
            self.assertTrue(result.passed)
            self.assertEqual([-65, -75, -85, -95], [m.value for m in result.measurements])
            self.assertEqual(["SENS:FREQ:CENT " + ("1400000000" if legacy else "1101000000") + " HZ"],
                             [c for c in resource.writes if c.startswith("SENS:FREQ:CENT ")])
            queries = [c.args[0] for c in resource.query.call_args_list]
            self.assertEqual(4, queries.count("CALC:SNO1:Y?"))
            self.assertNotIn("CALC:SNO:DEC:X?", queries)
            self.assertIn("SENS:POW:RLEV -40" if legacy else "SENS:POW:RLEV -29", resource.writes)
            self.assertIn("SENS:FREQ:STAR 100 HZ", resource.writes)

    def test_k40_completed_sweep_without_carrier(self):
        visa = FakeVisaResource()
        visa.query = Mock(side_effect=["0", "1", "2"])
        with self.assertRaisesRegex(InstrumentDriverError, "未找到载波"):
            RohdeSchwarzFSV3030(visa).search_phase_noise_carrier()

    def test_png_capture_restores_print_settings_and_removes_temp_file(self) -> None:
        resource = FakeVisaResource()
        resource.query = Mock(side_effect=['"C:\\R_S\\INSTR\\USER"', "BMP", '"previous.bmp"', "0", "1"])
        png = b"\x89PNG\r\n\x1a\n\x00\x00\x00\x00IEND\xaeB\x60\x82"
        resource.query_binary_values = Mock(return_value=png)
        driver = RohdeSchwarzFSV3030(resource)

        self.assertEqual(png, driver.screenshot().data)

        remote = resource.writes[1].split(" ", 1)[1]
        resource.query_binary_values.assert_called_once_with(
            f"MMEM:DATA? {remote}", datatype="B", container=bytes, expect_termination=False,
        )
        self.assertEqual(
            ["HCOP:DEV:LANG PNG", f"MMEM:NAME {remote}", "HCOP:IMM;*OPC", f"MMEM:DEL {remote}",
             'MMEM:NAME "previous.bmp"', "HCOP:DEV:LANG BMP"],
            resource.writes,
        )
        self.assertEqual(3000, resource.timeout)
