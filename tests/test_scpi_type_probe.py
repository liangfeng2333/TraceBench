"""功能查询分类、冲突与会话隔离；不访问真实仪器。"""

import unittest

from drivers.pyvisa_connector import PyVisaInstrumentConnector
from drivers.scpi_type_probe import ProbeSessionError, probe_instrument_type


class ProbeResource:
    def __init__(self, identity, settings):
        self.identity = identity
        self.settings = settings
        self.commands = []
        self.closed = False

    def query(self, command):
        self.commands.append(command)
        if command == "*IDN?":
            return self.identity
        value = self.settings.get(command, TimeoutError("unsupported query"))
        if isinstance(value, Exception):
            raise value
        return value

    def close(self):
        self.closed = True


class ProbeManager:
    def __init__(self, settings):
        self.settings = settings
        self.sessions = []
        self.open_calls = []

    def list_resources(self, query):
        return ("TCPIP0::192.168.1.10::inst0::INSTR",)

    def open_resource(self, name, **kwargs):
        resource = ProbeResource("OTHER,UNKNOWN,1,1", self.settings)
        self.sessions.append(resource)
        self.open_calls.append((name, kwargs))
        return resource


class ScpiTypeProbeTest(unittest.TestCase):
    def classify(self, responses):
        self.queries = []
        def query(command):
            self.queries.append(command)
            value = responses.get(command, TimeoutError("unsupported query"))
            if isinstance(value, Exception):
                raise value
            return value
        return probe_instrument_type(query)

    def test_unknown_models_can_be_classified_by_complete_query_groups(self):
        cases = (
            ("signal_source", {"SOUR:FREQ?": "1.4e9", "SOUR:POW?": "-40"}),
            ("signal_source", {"SOUR:FREQ:CW?": "1.4e9", "SOUR:POW:LEV:IMM:AMPL?": "-40"}),
            ("spectrum_analyzer", {"SENS:FREQ:CENT?": "1.4e9", "SENS:FREQ:SPAN?": "1e6",
                                   "DISP:WIND:TRAC:Y:RLEV?": "-20"}),
            ("spectrum_analyzer", {"FREQ:CENT?": "0", "FREQ:SPAN?": "0", "DISP:TRAC:Y:RLEV?": "-20"}),
            ("power_supply", {"VOLT?": "-5", "CURR?": "0"}),
            ("power_supply", {"SOUR:VOLT?": "12", "SOUR:CURR?": "1"}),
            ("power_supply", {"SOUR1:VOLT?": "12", "SOUR1:CURR?": "1"}),
        )
        for role, responses in cases:
            with self.subTest(role=role, responses=responses):
                result = self.classify(responses)
                self.assertEqual(role, result.instrument_id)
                self.assertEqual((role,), result.matched_roles)
                self.assertTrue(all(command.endswith("?") for command in self.queries))

    def test_partial_or_invalid_evidence_never_assigns_type(self):
        cases = ({}, {"SOUR:FREQ?": "1e9"}, {"SENS:FREQ:CENT?": "1e9", "SENS:FREQ:SPAN?": "1e6"},
                 {"VOLT?": "12"}, {"VOLT?": "12", "CURR?": "-1"},
                 {"SOUR:FREQ?": "0", "SOUR:POW?": "-40"})
        for responses in cases:
            with self.subTest(responses=responses):
                result = self.classify(responses)
                self.assertEqual("", result.instrument_id)
                self.assertIn("证据不足", result.note)
        for invalid in ("nan", "inf", "-inf", "9.9e37", "-9.91e37", "", "ERROR", "1,2", "100 Hz"):
            with self.subTest(invalid=invalid):
                result = self.classify({"SOUR:FREQ?": "1e9", "SOUR:POW?": invalid})
                self.assertEqual("", result.instrument_id)

    def test_multiple_types_are_left_for_manual_choice(self):
        result = self.classify({"SOUR:FREQ?": "1e9", "SOUR:POW?": "-40", "VOLT?": "12", "CURR?": "1"})
        self.assertEqual("", result.instrument_id)
        self.assertEqual(("signal_source", "power_supply"), result.matched_roles)
        self.assertIn("同时匹配", result.note)

    def test_session_identity_failure_aborts_even_after_a_positive_match(self):
        result = self.classify({"SOUR:FREQ?": "1e9", "SOUR:POW?": "-40",
                                "SENS:FREQ:CENT?": ProbeSessionError("stale response")})
        self.assertEqual("", result.instrument_id)
        self.assertIn("stale response", result.note)
        self.assertNotIn("VOLT?", self.queries)

    def test_each_query_gets_a_fresh_session_and_timeouts_do_not_poison_next_query(self):
        manager = ProbeManager({"SOUR1:VOLT?": "12", "SOUR1:CURR?": "1"})
        connector = PyVisaInstrumentConnector(timeout_ms=3000, resource_manager=manager)
        result = connector.probe_type("192.168.1.10", "OTHER,UNKNOWN,1,1")
        self.assertEqual("power_supply", result.instrument_id)
        self.assertTrue(all(resource.closed for resource in manager.sessions))
        self.assertTrue(all(len([command for command in resource.commands if command != "*IDN?"]) == 1
                            for resource in manager.sessions))
        self.assertTrue(all(kwargs == {"timeout": 500, "open_timeout": 500} for _, kwargs in manager.open_calls))
        self.assertEqual(["*IDN?", "SOUR1:CURR?", "*IDN?"], manager.sessions[-1].commands)

    def test_stale_identity_cannot_be_mistaken_for_a_setting_response(self):
        manager = ProbeManager({"SOUR:FREQ?": "1e9", "SOUR:POW?": "-40"})
        connector = PyVisaInstrumentConnector(resource_manager=manager)
        result = connector.probe_type("192.168.1.10", "OTHER,DIFFERENT,1,1")
        self.assertEqual("", result.instrument_id)
        self.assertIn("身份", result.note)
        self.assertEqual(1, len(manager.sessions))
        self.assertEqual(["*IDN?"], manager.sessions[0].commands)
        self.assertTrue(manager.sessions[0].closed)

    def test_identity_is_checked_again_after_each_successful_setting_query(self):
        class StaleAfterQuery(ProbeManager):
            def open_resource(self, name, **kwargs):
                resource = super().open_resource(name, **kwargs)
                original_query = resource.query
                def query(command):
                    if command == "*IDN?" and len(resource.commands) >= 2:
                        return "123"
                    return original_query(command)
                resource.query = query
                return resource
        manager = StaleAfterQuery({"SOUR:FREQ?": "1e9"})
        result = PyVisaInstrumentConnector(resource_manager=manager).probe_type("192.168.1.10", "OTHER,UNKNOWN,1,1")
        self.assertEqual("", result.instrument_id)
        self.assertIn("身份", result.note)
        self.assertTrue(manager.sessions[0].closed)
        self.assertEqual(1, len(manager.sessions))

    def test_open_and_close_errors_stop_inference(self):
        class BrokenOpen:
            def open_resource(self, name, **kwargs):
                raise OSError("open failed")
        result = PyVisaInstrumentConnector(resource_manager=BrokenOpen()).probe_type("192.168.1.10", "OTHER,UNKNOWN,1,1")
        self.assertEqual("", result.instrument_id)
        self.assertIn("open failed", result.note)

        class BrokenClose(ProbeManager):
            def open_resource(self, name, **kwargs):
                resource = super().open_resource(name, **kwargs)
                def close():
                    raise OSError("close failed")
                resource.close = close
                return resource
        result = PyVisaInstrumentConnector(resource_manager=BrokenClose({"SOUR:FREQ?": "1e9"})).probe_type(
            "192.168.1.10", "OTHER,UNKNOWN,1,1")
        self.assertEqual("", result.instrument_id)
        self.assertIn("close failed", result.note)
