"""仪器扫描使用模拟 VISA 后端，不访问实际网络或设备。"""

import unittest
from unittest.mock import patch

from autotesting.application.instrument_connection_service import InstrumentConnectionService
from drivers.instrument_factory import SupportedInstrumentDriverFactory
from drivers.pyvisa_connector import PyVisaInstrumentConnector
from drivers.vxi11_discovery import NetworkDiscoveryResult


class DiscoveryResource:
    def __init__(self, identity):
        self.identity = identity
        self.commands = []
        self.closed = False

    def query(self, command):
        self.commands.append(command)
        if isinstance(self.identity, Exception):
            raise self.identity
        if command == "*IDN?":
            return self.identity
        raise TimeoutError("unsupported query")

    def close(self):
        self.closed = True


class DiscoveryManager:
    def __init__(self, resources):
        self.resources = resources
        self.open_calls = []
        self.queries = []

    def list_resources(self, query):
        self.queries.append(query)
        return tuple(self.resources)

    def open_resource(self, name, **kwargs):
        self.open_calls.append((name, kwargs))
        return self.resources[name]


class InstrumentDiscoveryTest(unittest.TestCase):
    def service(self, resources):
        self.manager = DiscoveryManager(resources)
        self.connector = PyVisaInstrumentConnector(
            timeout_ms=1000, resource_manager=self.manager,
            network_discoverer=lambda: NetworkDiscoveryResult(),
        )
        return InstrumentConnectionService(self.connector, SupportedInstrumentDriverFactory())

    def test_scan_classifies_known_models_and_keeps_unknown_unassigned(self):
        identities = ["Agilent,E8251A,SG1,1", "Keysight,N9020A,SA1,1",
                      "UNI-T,UDP3305S-E,PS1,1", "RIGOL,DP832,PS2,1", "OTHER,UNKNOWN,U1,1"]
        resources = {f"TCPIP0::192.168.1.{i}::inst0::INSTR": DiscoveryResource(identity)
                     for i, identity in enumerate(identities, 10)}
        service = self.service(resources)
        result = service.scan()
        self.assertEqual(["signal_source", "spectrum_analyzer", "power_supply", "power_supply", ""],
                         [item.instrument_id for item in result.instruments])
        self.assertEqual((), result.errors)
        self.assertTrue(all(resource.closed for resource in resources.values()))
        self.assertTrue(all(resource.commands == ["*IDN?"] for resource in list(resources.values())[:4]))
        self.assertIn("功能查询证据不足", result.instruments[-1].classification_note)
        self.assertTrue(all(not state.connected for state in service.states()))
        self.assertEqual({"timeout": 1000, "open_timeout": 1000}, self.manager.open_calls[0][1])

    def test_one_unresponsive_or_malformed_device_does_not_block_others(self):
        resources = {
            "TCPIP0::192.168.1.10::inst0::INSTR": DiscoveryResource(TimeoutError("timeout")),
            "TCPIP0::192.168.1.11::inst0::INSTR": DiscoveryResource("invalid"),
            "TCPIP0::192.168.1.12::inst0::INSTR": DiscoveryResource("RIGOL,DP832,PS1,1"),
        }
        result = self.service(resources).scan()
        self.assertEqual(["192.168.1.12"], [item.address for item in result.instruments])
        self.assertEqual(2, len(result.errors))
        self.assertTrue(all(resource.closed for resource in resources.values()))

    def test_scan_skips_connected_addresses_without_closing_active_session(self):
        resource = DiscoveryResource("Agilent,E8251A,SG1,1")
        service = self.service({"TCPIP0::192.168.1.10::inst0::INSTR": resource})
        service.connect("signal_source", "192.168.1.10")
        self.manager.open_calls.clear()
        result = service.scan()
        self.assertEqual([("192.168.1.10", "signal_source")],
                         [(item.address, item.instrument_id) for item in result.instruments])
        self.assertEqual([], self.manager.open_calls)
        self.assertFalse(resource.closed)
        self.assertTrue(service.state("signal_source").connected)

    def test_hostname_resolution_and_aliases_are_deduplicated(self):
        resource = DiscoveryResource("RIGOL,DP832,PS1,1")
        self.service({"TCPIP0::192.168.1.10::inst0::INSTR": resource})
        with patch.object(self.manager, "list_resources", return_value=(
            "TCPIP0::supply.local::inst0::INSTR", "TCPIP0::192.168.1.10::inst0::INSTR",
        )), patch("drivers.pyvisa_connector.gethostbyname", return_value="192.168.1.10"):
            result = self.connector.discover()
        self.assertEqual(1, len(result.instruments))
        self.assertEqual(1, len(self.manager.open_calls))

    def test_different_transport_is_reported_instead_of_filling_unusable_ip(self):
        service = self.service({"TCPIP0::192.168.1.10::hislip0::INSTR": None})
        result = service.scan()
        self.assertEqual((), result.instruments)
        self.assertIn("inst0", result.errors[0])
        self.assertEqual([], self.manager.open_calls)

    def test_enumeration_error_is_explained(self):
        self.service({})
        with patch.object(self.manager, "list_resources", side_effect=OSError("backend error")):
            result = self.connector.discover()
        self.assertIn("VISA 资源枚举失败", result.errors[0])

    def test_empty_visa_cache_still_discovers_both_actual_lan_models(self):
        resources = {
            "TCPIP0::192.168.1.5::inst0::INSTR": DiscoveryResource("Rohde&Schwarz,SMB100B,SG1,1"),
            "TCPIP0::192.168.1.16::inst0::INSTR": DiscoveryResource("Agilent Technologies, E4440A, SA1,1"),
        }
        service = self.service(resources)
        self.connector._network_discoverer = lambda: NetworkDiscoveryResult(("192.168.1.5", "192.168.1.16"))
        with patch.object(self.manager, "list_resources", return_value=()):
            result = service.scan()
        self.assertEqual(["signal_source", "spectrum_analyzer"], [item.instrument_id for item in result.instruments])
        self.assertEqual((), result.errors)
        self.assertTrue(all(resource.closed for resource in resources.values()))

    def test_enumeration_failure_does_not_block_active_network_discovery(self):
        service = self.service({"TCPIP0::192.168.1.5::inst0::INSTR": DiscoveryResource("Rohde&Schwarz,SMB100B,1,1")})
        self.connector._network_discoverer = lambda: NetworkDiscoveryResult(("192.168.1.5",))
        with patch.object(self.manager, "list_resources", side_effect=OSError("backend error")):
            result = service.scan()
        self.assertEqual("signal_source", result.instruments[0].instrument_id)
        self.assertIn("backend error", result.errors[0])

    def test_network_discovery_failure_preserves_visa_results(self):
        service = self.service({"TCPIP0::192.168.1.5::inst0::INSTR": DiscoveryResource("Rohde&Schwarz,SMB100B,1,1")})
        with patch.object(self.connector, "_network_discoverer", side_effect=OSError("network failure")):
            result = service.scan()
        self.assertEqual("signal_source", result.instruments[0].instrument_id)
        self.assertIn("network failure", result.errors[0])

    def test_visa_and_network_discovery_do_not_query_same_device_twice(self):
        service = self.service({"TCPIP0::192.168.1.5::inst0::INSTR": DiscoveryResource("Rohde&Schwarz,SMB100B,1,1")})
        self.connector._network_discoverer = lambda: NetworkDiscoveryResult(("192.168.1.5",))
        result = service.scan(("192.168.1.5",))
        self.assertEqual(1, len(result.instruments))
        self.assertEqual(1, len(self.manager.open_calls))

    def test_saved_addresses_are_queried_even_without_a_discovery_reply(self):
        resources = {
            "TCPIP0::169.254.232.233::inst0::INSTR": DiscoveryResource("Rohde&Schwarz,SMB100B,1,1"),
            "TCPIP0::169.254.232.231::inst0::INSTR": DiscoveryResource("Keysight,N9020A,1,1"),
        }
        service = self.service(resources)
        with patch.object(self.manager, "list_resources", return_value=()):
            result = service.scan((" 169.254.232.233 ", "", "169.254.232.231"))
        self.assertEqual(["signal_source", "spectrum_analyzer"],
                         [device.instrument_id for device in result.instruments])
        self.assertEqual((), result.errors)

    def test_known_models_skip_probes_and_unknown_probe_failure_keeps_identity_visible(self):
        service = self.service({
            "TCPIP0::192.168.1.5::inst0::INSTR": DiscoveryResource("Rohde&Schwarz,SMB100B,1,1"),
            "TCPIP0::192.168.1.20::inst0::INSTR": DiscoveryResource("OTHER,UNKNOWN,2,1"),
        })
        with patch.object(self.connector, "probe_type", side_effect=OSError("probe failed")) as probe:
            result = service.scan()
        probe.assert_called_once_with("192.168.1.20", "OTHER,UNKNOWN,2,1")
        self.assertEqual("signal_source", result.instruments[0].instrument_id)
        self.assertEqual("", result.instruments[1].instrument_id)
        self.assertEqual("OTHER,UNKNOWN,2,1", result.instruments[1].identity)
        self.assertIn("probe failed", result.instruments[1].classification_note)

    def test_unknown_model_uses_query_result_without_changing_identity_or_connecting(self):
        from autotesting.domain.instrument_discovery import InstrumentTypeProbeResult
        service = self.service({"TCPIP0::192.168.1.20::inst0::INSTR": DiscoveryResource("OTHER,SG-NEW,2,1")})
        with patch.object(self.connector, "probe_type", return_value=InstrumentTypeProbeResult(
            "signal_source", ("signal_source",), "通过功能查询识别为信号源",
        )):
            result = service.scan()
        self.assertEqual("signal_source", result.instruments[0].instrument_id)
        self.assertEqual("OTHER,SG-NEW,2,1", result.instruments[0].identity)
        self.assertIn("功能查询", result.instruments[0].classification_note)
        self.assertTrue(all(not state.connected for state in service.states()))
