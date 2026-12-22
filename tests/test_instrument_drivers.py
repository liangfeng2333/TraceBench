"""四种仪器驱动的 SCPI 命令测试，不访问真实硬件。"""

import unittest
from unittest.mock import Mock, patch

from autotesting.domain.models import PARALLEL_POWER_CHANNEL, TRACK_POWER_CHANNEL
from drivers.agilent_e8251a import AgilentE8251A
from drivers.keysight_n9020a import KeysightN9020A
from drivers.rigol_dp832 import RigolDP832
from drivers.scpi_instrument import InstrumentDriverError, InstrumentIdentity
from drivers.unit_udp3305s_e import UniTUDP3305SE


class FakeVisaResource:
    def __init__(self, responses=None) -> None:
        self.resource_name = "TCPIP0::192.168.1.2::inst0::INSTR"
        self.timeout = 3000
        self.responses = dict(responses or {})
        self.writes = []
        self.queries = []
        self.closed = False
        self.ren_operations = []

    def write(self, command: str) -> int:
        self.writes.append(command)
        return len(command)

    def read(self) -> str:
        return "response"

    def query(self, command: str) -> str:
        self.queries.append(command)
        response = self.responses.get(command, "0")
        if isinstance(response, Exception):
            raise response
        return str(response)

    def close(self) -> None:
        self.closed = True

    def control_ren(self, mode):
        self.ren_operations.append(mode)


class AgilentE8251ATest(unittest.TestCase):
    def test_configures_cw_safely_and_controls_rf_output(self) -> None:
        resource = FakeVisaResource({"OUTP:STAT?": "1"})
        driver = AgilentE8251A(resource)

        driver.configure_cw(1.4e9, -40)
        driver.set_output(True)

        self.assertEqual(
            [
                "OUTP:STAT OFF",
                "SOUR:FREQ:CW 1400000000 HZ",
                "SOUR:POW:LEV:IMM:AMPL -40 DBM",
                "OUTP:STAT ON",
            ],
            resource.writes,
        )
        self.assertTrue(driver.is_output_enabled())

    def test_rejects_non_finite_power(self) -> None:
        with self.assertRaises(InstrumentDriverError):
            AgilentE8251A(FakeVisaResource()).set_power_dbm(float("nan"))

    def test_configures_delphi_compatible_internal_multitone(self) -> None:
        resource = FakeVisaResource()
        driver = AgilentE8251A(resource)

        driver.preset()
        driver.configure_multitone_arb(5e6, 2)

        self.assertEqual(
            [
                "SYST:PRES",
                "OUTP:MOD ON",
                "SOUR:RAD:MTON:ARB ON",
                "SOUR:RAD:MTON:ARB:SETUP:TABLE:FSP 5000000 HZ",
                "SOUR:RAD:MTON:ARB:SETUP:TABLE:NTONES 2",
            ],
            resource.writes,
        )


class KeysightN9020ATest(unittest.TestCase):
    def test_configures_analyzer_and_reads_peak_marker(self) -> None:
        resource = FakeVisaResource(
            {
                "INIT:IMM;*OPC?": "1",
                "CALC:MARK1:X?": "2.9E10",
                "CALC:MARK1:Y?": "-32.5",
            }
        )
        driver = KeysightN9020A(resource)

        driver.select_spectrum_analyzer()
        driver.set_center_frequency_hz(29e9)
        driver.set_span_hz(5e6)
        driver.set_reference_level_dbm(35)
        driver.single_sweep()
        marker = driver.peak_marker()

        self.assertEqual(29e9, marker.frequency_hz)
        self.assertEqual(-32.5, marker.amplitude_dbm)
        self.assertIn("INST:SEL SA", resource.writes)
        self.assertIn("SENS:FREQ:CENT 29000000000 HZ", resource.writes)
        self.assertIn("SENS:FREQ:SPAN 5000000 HZ", resource.writes)
        self.assertIn("DISP:WIND:TRAC:Y:RLEV 35 DBM", resource.writes)
        self.assertIn("INIT:CONT OFF", resource.writes)
        self.assertIn("CALC:MARK1:MAX", resource.writes)

    def test_reads_ascii_trace(self) -> None:
        resource = FakeVisaResource({"TRAC:DATA? TRACE1": "-90,-80.5,-91"})
        self.assertEqual(
            [-90.0, -80.5, -91.0],
            KeysightN9020A(resource).trace_data_dbm(),
        )

    def test_sets_analyzer_amplitude_offset_for_external_attenuation(self) -> None:
        resource = FakeVisaResource({"DISP:WIND:TRAC:Y:RLEV:OFFS?": "20"})
        driver = KeysightN9020A(resource)

        driver.set_amplitude_offset_db(20)

        self.assertIn("DISP:WIND:TRAC:Y:RLEV:OFFS 20 DB", resource.writes)
        self.assertEqual(20.0, driver.get_amplitude_offset_db())

    def test_reads_noise_marker_density(self) -> None:
        resource = FakeVisaResource({"CALC:MARK2:Y?": "-118.5"})

        marker = KeysightN9020A(resource).noise_marker_at(29_001_000_000, marker=2)

        self.assertEqual(-118.5, marker.amplitude_dbm)
        self.assertIn("CALC:MARK2:X 29001000000 HZ", resource.writes)
        self.assertIn("CALC:MARK2:FUNC NOIS", resource.writes)

    def test_controls_phase_noise_log_plot_and_reads_offset_marker(self) -> None:
        resource = FakeVisaResource({"CALC:LPL:MARK1:Y?": "-83.25", "*ESR?": "1"})
        driver = KeysightN9020A(resource)

        driver.select_phase_noise()
        driver.configure_phase_noise_log_plot()
        driver.set_phase_noise_decade_table(True)
        driver.set_phase_noise_averaging(False)
        driver.search_phase_noise_carrier()
        value = driver.phase_noise_marker_at(10_000)

        self.assertEqual(-83.25, value)
        self.assertIn("INST:SEL PNOISE", resource.writes)
        self.assertIn("CONF:LPL", resource.writes)
        self.assertIn("FREQ:CARR:SEAR;*OPC", resource.writes)
        self.assertIn("CALC:LPL:MARK1:X 10000 HZ", resource.writes)

    def test_carrier_search_clears_stale_completion_and_waits_for_current_search(self):
        resource = FakeVisaResource()
        resource.query = Mock(side_effect=["1", "0", "+1"])
        with patch("drivers.scpi_instrument.time.sleep") as sleep:
            KeysightN9020A(resource).search_phase_noise_carrier(timeout_seconds=0.5)
        self.assertEqual(["FREQ:CARR:SEAR;*OPC"], resource.writes)
        self.assertEqual(3, resource.query.call_count)
        self.assertEqual([(("*ESR?",), {})] * 3, resource.query.call_args_list)
        sleep.assert_called_once()
        self.assertEqual(3000, resource.timeout)

    def test_carrier_search_rejects_new_missing_carrier_event_even_with_opc(self):
        identity = InstrumentIdentity.parse("Agilent Technologies,N9010A,EXA1,A.17.05")
        for events, fails in ((("16", "0"), False), (("0", "16"), True)):
            with self.subTest(events=events):
                resource = FakeVisaResource()
                resource.query = Mock(side_effect=[events[0], "0", "1", events[1], "9.51E+08"])
                driver = KeysightN9020A(resource, identity)
                if fails:
                    with self.assertRaisesRegex(InstrumentDriverError, "载波缺失或不正确"):
                        driver.search_phase_noise_carrier()
                else:
                    driver.search_phase_noise_carrier()
                self.assertEqual(3000, resource.timeout)

    def test_n9020b_retries_carrier_search_after_confirmed_missing_signal(self):
        identity = InstrumentIdentity.parse("Keysight Technologies,N9020B,MXA1,A.39.28")
        resource = FakeVisaResource()
        resource.query = Mock(side_effect=["0", "0", "9", '+0,"No error"', "16", "0", "0", "1", "0", "0"])
        clock = [0.0]

        def advance(seconds):
            clock[0] += seconds

        with patch("drivers.keysight_n9020a.time.monotonic", side_effect=lambda: clock[0]), \
                patch("drivers.keysight_n9020a.time.sleep", side_effect=advance):
            KeysightN9020A(resource, identity).search_phase_noise_carrier(timeout_seconds=2)

        self.assertEqual(1, clock[0])
        self.assertEqual(["FREQ:CARR:SEAR;*OPC"] * 2, resource.writes)
        self.assertEqual(["STAT:QUES:INT:SIGN:EVEN?", "*ESR?", "*ESR?", "SYST:ERR?",
                          "STAT:QUES:INT:SIGN:EVEN?", "STAT:QUES:INT:SIGN:EVEN?", "*ESR?", "*ESR?",
                          "STAT:QUES:INT:SIGN:EVEN?", "STAT:QUES:INT:SIGN:COND?"],
                         [call.args[0] for call in resource.query.call_args_list])
        self.assertEqual(3000, resource.timeout)

    def test_n9020b_rejects_persistent_missing_carrier_after_retry(self):
        identity = InstrumentIdentity.parse("Keysight Technologies,N9020B,MXA1,A.39.28")
        resource = FakeVisaResource()
        resource.query = Mock(side_effect=["0", "0", "9", '+0,"No error"', "0", "16", "0", "0", "1", "0", "16"])
        clock = [0.0]

        def advance(seconds):
            clock[0] += seconds

        with patch("drivers.keysight_n9020a.time.monotonic", side_effect=lambda: clock[0]), \
                patch("drivers.keysight_n9020a.time.sleep", side_effect=advance):
            with self.assertRaisesRegex(InstrumentDriverError, "载波缺失.*待测件供电"):
                KeysightN9020A(resource, identity).search_phase_noise_carrier(timeout_seconds=2)
        self.assertEqual(["FREQ:CARR:SEAR;*OPC"] * 2, resource.writes)
        self.assertEqual(3000, resource.timeout)

    def test_n9020b_reports_esr_and_instrument_error_without_retrying(self):
        identity = InstrumentIdentity.parse("Keysight Technologies,N9020B,MXA1,A.39.28")
        resource = FakeVisaResource()
        resource.query = Mock(side_effect=["0", "0", "9", '-310,"System error"'])
        with self.assertRaisesRegex(InstrumentDriverError, r"N9020B.*ESR=9.*-310.*待测件供电"):
            KeysightN9020A(resource, identity).search_phase_noise_carrier()
        self.assertEqual(["FREQ:CARR:SEAR;*OPC"], resource.writes)
        self.assertEqual(3000, resource.timeout)

    def test_n9020b_rejects_missing_carrier_when_there_is_no_time_to_retry(self):
        identity = InstrumentIdentity.parse("Keysight Technologies,N9020B,MXA1,A.39.28")
        resource = FakeVisaResource()
        resource.query = Mock(side_effect=["0", "0", "9", '+0,"No error"', "0", "16"])
        with patch("drivers.keysight_n9020a.time.sleep") as sleep:
            with self.assertRaisesRegex(InstrumentDriverError, r"ESR=9.*载波缺失.*待测件供电"):
                KeysightN9020A(resource, identity).search_phase_noise_carrier(timeout_seconds=0.5)
        sleep.assert_not_called()
        self.assertEqual(["FREQ:CARR:SEAR;*OPC"], resource.writes)
        self.assertEqual(3000, resource.timeout)

    def test_n9020b_cancellation_during_retry_wait_stops_search(self):
        identity = InstrumentIdentity.parse("Keysight Technologies,N9020B,MXA1,A.39.28")
        resource = FakeVisaResource()
        resource.query = Mock(side_effect=["0", "0", "9", '+0,"No error"', "16"])
        sleep = Mock()

        def check_cancelled():
            if sleep.called:
                raise RuntimeError("测试已取消")

        with patch("drivers.keysight_n9020a.time.sleep", sleep):
            with self.assertRaisesRegex(RuntimeError, "测试已取消"):
                KeysightN9020A(resource, identity).search_phase_noise_carrier(check_cancelled=check_cancelled)
        self.assertEqual(["FREQ:CARR:SEAR;*OPC"], resource.writes)
        self.assertEqual(3000, resource.timeout)

    def test_exa_rejects_ambiguous_10_mhz_auto_search_result_without_an_event(self):
        resource = FakeVisaResource()
        resource.query = Mock(side_effect=["0", "0", "1", "0", "1.0000001E+07"])
        identity = InstrumentIdentity.parse("Agilent Technologies,N9010A,EXA1,A.17.05")
        with self.assertRaisesRegex(InstrumentDriverError, "10 MHz.*无法确认相噪载波"):
            KeysightN9020A(resource, identity).search_phase_noise_carrier()

    def test_carrier_search_times_out_and_restores_visa_timeout(self):
        resource = FakeVisaResource({"*ESR?": "0"})
        clock = [0.0]
        def advance(seconds):
            clock[0] += seconds
        with patch("drivers.scpi_instrument.time.monotonic", side_effect=lambda: clock[0]), \
                patch("drivers.scpi_instrument.time.sleep", side_effect=advance):
            with self.assertRaisesRegex(InstrumentDriverError, "载波搜索超时.*0.1 s"):
                KeysightN9020A(resource).search_phase_noise_carrier(timeout_seconds=0.1)
        self.assertEqual(0.1, clock[0])
        self.assertEqual(3000, resource.timeout)
        self.assertNotIn("*OPC?", resource.queries)

    def test_carrier_search_rejects_invalid_and_error_status_even_with_opc_set(self):
        for response in ("bad", "256", "-1", "33", "5", "9", "17"):
            with self.subTest(response=response):
                resource = FakeVisaResource()
                resource.query = Mock(side_effect=["0", response])
                with self.assertRaisesRegex(InstrumentDriverError, "状态响应异常|仪器报告"):
                    KeysightN9020A(resource).search_phase_noise_carrier()
                self.assertEqual(3000, resource.timeout)

    def test_carrier_search_reports_visa_timeout_and_other_io_errors(self):
        from pyvisa.errors import VisaIOError
        for error in (TimeoutError("timeout"), VisaIOError(-1073807339), RuntimeError("连接断开")):
            with self.subTest(error=type(error).__name__):
                resource = FakeVisaResource()
                observed_timeouts = []
                def query(command):
                    observed_timeouts.append(resource.timeout)
                    if len(observed_timeouts) == 1:
                        return "0"
                    raise error
                resource.query = query
                with self.assertRaisesRegex(InstrumentDriverError, "载波搜索通信超时|连接断开"):
                    KeysightN9020A(resource).search_phase_noise_carrier(timeout_seconds=0.5)
                self.assertTrue(all(0 < value <= 500 for value in observed_timeouts))
                self.assertEqual(3000, resource.timeout)

    def test_carrier_search_honors_cancellation_and_restores_timeout(self):
        resource = FakeVisaResource()
        check = Mock(side_effect=[None, None, None, RuntimeError("测试已取消")])
        with self.assertRaisesRegex(RuntimeError, "测试已取消"):
            KeysightN9020A(resource).search_phase_noise_carrier(check_cancelled=check)
        self.assertEqual(3000, resource.timeout)

    def test_carrier_search_restores_timeout_if_start_command_fails(self):
        resource = FakeVisaResource()
        resource.write = Mock(side_effect=RuntimeError('写入失败'))
        with self.assertRaisesRegex(InstrumentDriverError, '写入失败'):
            KeysightN9020A(resource).search_phase_noise_carrier()
        self.assertEqual(3000, resource.timeout)

    def test_carrier_search_rejects_invalid_timeout_before_io(self):
        for timeout in (0, -1, float("inf"), float("nan"), 3601, 0.0001):
            with self.subTest(timeout=timeout):
                resource = FakeVisaResource()
                with self.assertRaises(InstrumentDriverError):
                    KeysightN9020A(resource).search_phase_noise_carrier(timeout_seconds=timeout)
                self.assertEqual([], resource.writes)
                self.assertEqual([], resource.queries)

    def test_reads_delta_marker_at_relative_offset(self) -> None:
        resource = FakeVisaResource({"CALC:MARK1:Y?": "-27.5"})

        value = KeysightN9020A(resource).delta_marker_at_offset(-5e6)

        self.assertEqual(-27.5, value)
        self.assertIn("CALC:MARK1:MODE DELT", resource.writes)
        self.assertIn("CALC:MARK1:X -5000000 HZ", resource.writes)

        KeysightN9020A(resource).reset_marker_mode()
        self.assertIn("CALC:MARK1:MODE OFF", resource.writes)


class RigolDP832Test(unittest.TestCase):
    def test_remote_local_uses_scpi_without_vxi11_or_output_changes(self):
        resource = FakeVisaResource()
        driver = RigolDP832(resource)
        driver.enter_remote()
        driver.return_to_local()
        self.assertEqual([":SYSTem:REMote", ":SYSTem:LOCal"], resource.writes)
        self.assertEqual([], resource.ren_operations)
        self.assertEqual([], resource.queries)


    def test_remote_error_after_write_includes_command_and_stops_sequence(self):
        resource = FakeVisaResource()
        resource.query = Mock(side_effect=['-222,"Data out of range"', '0,"No error"'])
        driver = RigolDP832(resource)
        with self.assertRaisesRegex(InstrumentDriverError, "SOUR1:VOLT 32.*-222"):
            driver.set_voltage(1, 32)
        self.assertEqual(["SOUR1:VOLT 32"], resource.writes)

    def test_existing_error_is_reported_before_mode_change(self):
        resource = FakeVisaResource()
        resource.query = Mock(side_effect=['-113,"Undefined header"', '0,"No error"'])
        with self.assertRaisesRegex(InstrumentDriverError, "切换模式前.*-113"):
            RigolDP832(resource).set_power_mode("track")
        self.assertEqual([], resource.writes)


    def test_switches_to_synchronous_tracking_and_samples_combined_power(self):
        resource = FakeVisaResource({"MEAS:POWE? CH1": "12.5", "MEAS:POWE? CH2": "15.5",
                                     "SYST:TRACKM?": "INDE", "SYST:ONOFFS?": "ON"})
        def write(command):
            resource.writes.append(command)
            if command == "SYST:TRACKM SYNC":
                resource.responses["SYST:TRACKM?"] = "SYNC"
            if command == "SYST:ONOFFS OFF":
                resource.responses["SYST:ONOFFS?"] = "OFF"
            return len(command)
        resource.write = write
        driver = RigolDP832(resource)
        driver.set_power_mode("track")
        driver.set_power_mode("track")
        self.assertEqual(["SYST:TRACKM SYNC", "SYST:ONOFFS OFF",
                          "OUTP:TRAC CH1,ON", "OUTP:TRAC CH2,ON"], resource.writes)
        self.assertEqual(28.0, driver.measure_power(TRACK_POWER_CHANNEL))
        driver.set_power_mode("independent")
        with self.assertRaisesRegex(InstrumentDriverError, "跟踪"):
            driver.measure_power(TRACK_POWER_CHANNEL)
        self.assertEqual(["OUTP:TRAC CH1,OFF", "OUTP:TRAC CH2,OFF"], resource.writes[-2:])

        self.assertFalse(any("TRAC?" in cmd for cmd in resource.queries))

    def test_tracking_voltage_mismatch_stops_before_output(self):
        resource = FakeVisaResource({"SYST:TRACKM?": "SYNC", "SOUR1:VOLT?": "32", "SOUR2:VOLT?": "18",
                                     "OUTP:TRAC? CH1": TimeoutError("-410")})
        driver = RigolDP832(resource)
        driver.set_power_mode("track")
        with self.assertRaisesRegex(InstrumentDriverError, "CH2 18"):
            driver.set_voltage(1, 32)
        self.assertNotIn("OUTP CH1,ON", resource.writes)

    def test_para_samples_on_dp832_keep_project_key_and_skip_disabled_outputs(self):
        from autotesting.application.power_sampling import read_power_sample

        resource = FakeVisaResource({"OUTP? CH1": "ON", "OUTP? CH2": "ON",
                                     "MEAS:POWE? CH1": "12.5", "MEAS:POWE? CH2": "15.5"})
        driver = RigolDP832(resource)
        for state1, state2, total in (("ON", "ON", 28), ("OFF", "ON", 15.5), ("OFF", "OFF", 0)):
            resource.responses.update({"OUTP? CH1": state1, "OUTP? CH2": state2})
            for _ in range(3):
                sample = read_power_sample(lambda: driver, [5], 0, skip_disabled=True)
                self.assertEqual({}, sample["errors"])
                self.assertEqual({"5": total}, sample["channels"])
                self.assertEqual([5] if total == 0 else [], sample["disabled_channels"])
        resource.responses["MEAS:POWE? CH2"] = TimeoutError("CH2 timeout")
        failed = read_power_sample(lambda: driver, [5], 0)
        self.assertIn("CH2 timeout", failed["errors"]["5"])
        self.assertEqual({}, failed["channels"])
        self.assertEqual([], resource.writes)

    def test_tracking_sample_on_udp_uses_parallel_reading_once(self):
        from autotesting.application.power_sampling import read_power_sample

        resource = FakeVisaResource({"SOUR:MODE?": "PARA", "OUTP? PARA": "ON", "MEAS:POWE? PARA": "28"})
        driver = UniTUDP3305SE(resource)
        sample = read_power_sample(lambda: driver, [TRACK_POWER_CHANNEL], 0, skip_disabled=True)
        self.assertEqual({str(TRACK_POWER_CHANNEL): 28}, sample["channels"])
        self.assertEqual(1, resource.queries.count("MEAS:POWE? PARA"))
        self.assertEqual([], resource.writes)

    def test_power_sampling_reads_both_tracked_channels_individually(self) -> None:
        from autotesting.application.power_sampling import read_power_sample

        resource = FakeVisaResource({
            "OUTP? CH1": "ON", "OUTP? CH2": "ON",
            "MEAS:POWE? CH1": "12.5", "MEAS:POWE? CH2": "15.5",
        })
        driver = RigolDP832(resource)
        sample = read_power_sample(lambda: driver, [1, 2], 0, skip_disabled=True)
        self.assertEqual({"1": 12.5, "2": 15.5}, sample["channels"])
        self.assertEqual(28, sum(sample["channels"].values()))
        self.assertEqual({}, sample["errors"])
        self.assertEqual(["OUTP? CH1", "MEAS:POWE? CH1", "OUTP? CH2", "MEAS:POWE? CH2"], resource.queries)
        self.assertEqual([], resource.writes)

    def test_configures_channel_safely_and_measures_all(self) -> None:
        resource = FakeVisaResource({"MEAS:ALL? CH1": "12.0,0.5,6.0"})
        driver = RigolDP832(resource)

        driver.configure_channel(1, 12.0, 1.5)
        driver.set_output(1, True)
        measurement = driver.measure_all(1)

        self.assertEqual(
            ["OUTP CH1,OFF", "SOUR1:VOLT 12", "SOUR1:CURR 1.5", "OUTP CH1,ON"],
            resource.writes,
        )
        self.assertEqual(12.0, measurement.voltage_v)
        self.assertEqual(0.5, measurement.current_a)
        self.assertEqual(6.0, measurement.power_w)

    def test_validates_dp832_channel_limits(self) -> None:
        resource = FakeVisaResource()
        driver = RigolDP832(resource)
        for channel in (1, 2):
            driver.set_voltage(channel, 32.0)
            with self.assertRaisesRegex(InstrumentDriverError, r"～32\.0:"):
                driver.set_voltage(channel, 32.01)
            with self.assertRaisesRegex(InstrumentDriverError, "OVP"):
                driver.set_over_voltage_protection(channel, 33.01)
        with self.assertRaises(InstrumentDriverError):
            driver.set_voltage(3, 6.0)
        with self.assertRaises(InstrumentDriverError):
            driver.set_current(1, 4.0)
        self.assertEqual(["SOUR1:VOLT 32", "SOUR2:VOLT 32"], resource.writes)


class UniTUDP3305SETest(unittest.TestCase):
    def test_validates_independent_channel_voltage_limits(self):
        resource = FakeVisaResource()
        driver = UniTUDP3305SE(resource)
        for channel in (1, 2):
            driver.set_voltage(channel, 32.0)
            driver.set_voltage(channel, 33.0)
            with self.assertRaisesRegex(InstrumentDriverError, r"～33\.0:"):
                driver.set_voltage(channel, 33.01)
            with self.assertRaisesRegex(InstrumentDriverError, "OVP"):
                driver.set_over_voltage_protection(channel, 30.01)
        self.assertEqual([
            "INST CH1", "SOUR1:VOLT 32", "INST CH1", "SOUR1:VOLT 33",
            "INST CH2", "SOUR2:VOLT 32", "INST CH2", "SOUR2:VOLT 33",
        ], resource.writes)

    def test_configures_parallel_output_and_reads_voltage_current_and_power(self):
        resource = FakeVisaResource({"SOUR:MODE?": "NORMAL", "MEAS:ALL? PARA": "28.0,0.5,14.0",
                                     "MEAS:VOLT? PARA": "28.0", "MEAS:CURR? PARA": "0.5"})
        def write(command):
            resource.writes.append(command)
            if command.startswith("SOUR:MODE "):
                resource.responses["SOUR:MODE?"] = command.split()[1]
            return len(command)
        resource.write = write
        driver = UniTUDP3305SE(resource)
        with patch("drivers.unit_udp3305s_e.time.sleep") as wait:
            driver.set_power_mode("parallel")
            driver.set_power_mode("parallel")
        wait.assert_called_once_with(0.5)
        channel = PARALLEL_POWER_CHANNEL
        driver.set_voltage(channel, 28.0)
        driver.set_current(channel, 0.75)
        driver.set_output(channel, True)
        self.assertEqual(["OUTP CH1,OFF", "OUTP CH2,OFF", "SOUR:MODE PARA", "SOUR6:VOLT 28",
                          "SOUR6:CURR 0.75", "OUTP PARA,ON"], resource.writes)
        self.assertEqual(28.0, driver.measure_voltage(channel))
        self.assertEqual(0.5, driver.measure_current(channel))
        self.assertEqual(14.0, driver.measure_all(channel).power_w)
        with patch("drivers.unit_udp3305s_e.time.sleep"):
            driver.set_power_mode("independent")
        self.assertEqual(["OUTP PARA,OFF", "SOUR:MODE NORMAL"], resource.writes[-2:])

    def test_addresses_output_and_readings_to_the_requested_channel(self) -> None:
        resource = FakeVisaResource(
            {
                "MEAS:VOLT? CH3": "5.0",
                "MEAS:CURR? CH3": "0.2",
                "MEAS:POWE? CH3": "1.0",
            }
        )
        driver = UniTUDP3305SE(resource)

        driver.configure_channel(3, 5.0, 1.0)
        driver.set_output(3, True)
        measurement = driver.measure_all(3)

        self.assertEqual(
            [
                "OUTP CH3,OFF",
                "INST CH3",
                "SOUR3:VOLT 5",
                "INST CH3",
                "SOUR3:CURR 1",
                "OUTP CH3,ON",
            ],
            resource.writes,
        )
        self.assertEqual(5.0, measurement.voltage_v)
        self.assertEqual(0.2, measurement.current_a)
        self.assertEqual(1.0, measurement.power_w)
        self.assertEqual(["MEAS:VOLT? CH3", "MEAS:CURR? CH3"], resource.queries)

    def test_reads_parallel_power_without_selecting_or_switching_the_output(self) -> None:
        resource = FakeVisaResource({"SOUR:MODE?": "PARA", "OUTP? PARA": "ON", "MEAS:POWE? PARA": "26.40"})
        driver = UniTUDP3305SE(resource)
        self.assertTrue(driver.is_output_enabled(PARALLEL_POWER_CHANNEL))
        self.assertEqual(26.4, driver.measure_power(PARALLEL_POWER_CHANNEL))
        self.assertEqual(["SOUR:MODE?", "OUTP? PARA", "SOUR:MODE?", "MEAS:POWE? PARA"], resource.queries)
        self.assertEqual([], resource.writes)

        normal = FakeVisaResource({"SOUR:MODE?": "NORMAL"})
        with self.assertRaisesRegex(InstrumentDriverError, "PARA"):
            UniTUDP3305SE(normal).measure_power(PARALLEL_POWER_CHANNEL)
        self.assertEqual(["SOUR:MODE?"], normal.queries)

    def test_turns_off_existing_ser_output_before_switching_and_checks_parallel_limits(self):
        resource = FakeVisaResource()
        resource.query = Mock(side_effect=["SER", "PARA", "PARA", "PARA"])
        driver = UniTUDP3305SE(resource)
        channel = PARALLEL_POWER_CHANNEL
        with patch("drivers.unit_udp3305s_e.time.sleep"):
            driver.set_power_mode("parallel")
        driver.set_voltage(channel, 32)
        with self.assertRaises(InstrumentDriverError):
            driver.set_current(channel, 10.01)
        driver.set_current(channel, 10)
        self.assertEqual(["OUTP SER,OFF", "SOUR:MODE PARA", "SOUR6:VOLT 32", "SOUR6:CURR 10"], resource.writes)

    def test_computes_channel_three_power_from_voltage_and_current(self) -> None:
        resource = FakeVisaResource({"MEAS:VOLT? CH3": "5.0", "MEAS:CURR? CH3": "0.2"})
        measurement = UniTUDP3305SE(resource).measure_all(3)

        self.assertEqual(1.0, measurement.power_w)
        self.assertNotIn("MEAS:POWE? CH3", resource.queries)

    def test_channel_setpoints_explicitly_address_source_number(self) -> None:
        resource = FakeVisaResource({'SOUR1:VOLT?': '28', 'SOUR3:VOLT?': '5',
                                     'SOUR1:CURR?': '4', 'SOUR3:CURR?': '1'})
        driver = UniTUDP3305SE(resource)
        self.assertEqual(28, driver.get_voltage_setpoint(1))
        self.assertEqual(5, driver.get_voltage_setpoint(3))
        self.assertEqual(4, driver.get_current_setpoint(1))
        self.assertEqual(1, driver.get_current_setpoint(3))
        self.assertNotIn('SOUR:VOLT?', resource.queries)
        self.assertNotIn('SOUR:CURR?', resource.queries)

    def test_remote_local_keeps_keyboard_lock_and_output_unchanged(self) -> None:
        resource = FakeVisaResource()
        driver = UniTUDP3305SE(resource)
        driver.enter_remote()
        driver.return_to_local()
        self.assertEqual([], resource.writes)

    def test_does_not_expose_fixed_usb_channel_four(self) -> None:
        with self.assertRaisesRegex(InstrumentDriverError, "1、2 或 3"):
            UniTUDP3305SE(FakeVisaResource()).set_output(4, True)


class InstrumentIdentityTest(unittest.TestCase):
    def test_parses_standard_idn_response(self) -> None:
        identity = InstrumentIdentity.parse("Agilent Technologies,E8251A,US123,A.01")
        self.assertEqual("E8251A", identity.model)
        self.assertEqual("US123", identity.serial_number)


if __name__ == "__main__":
    unittest.main()
