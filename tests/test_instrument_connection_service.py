"""仪器连接服务测试，不访问真实硬件。"""

import unittest
from unittest.mock import patch

from autotesting.application.instrument_connection_service import (
    InstrumentConnectionError,
    InstrumentConnectionService,
)


class FakeSession:
    def __init__(self, address: str) -> None:
        self.address = address
        self.closed = False

    def close(self) -> None:
        self.closed = True

    def write(self, message: str) -> int:
        return len(message)

    def read(self) -> str:
        return "response"

    def query(self, message: str) -> str:
        return f"response to {message}"


class FakeConnector:
    def __init__(self) -> None:
        self.connect_calls = []
        self.sessions = []
        self.failed_addresses = set()

    def connect(self, address: str) -> FakeSession:
        self.connect_calls.append(address)
        if address in self.failed_addresses:
            raise OSError("connection refused")
        session = FakeSession(address)
        self.sessions.append(session)
        return session


class InstrumentConnectionServiceTest(unittest.TestCase):
    def setUp(self) -> None:
        self.connector = FakeConnector()
        self.service = InstrumentConnectionService(self.connector)

    def test_connects_and_only_explicit_disconnect_closes_session(self) -> None:
        state = self.service.connect("signal_source", " 192.168.1.10 ")

        self.assertTrue(state.connected)
        self.assertEqual("192.168.1.10", state.address)
        self.assertFalse(self.connector.sessions[0].closed)

        disconnected = self.service.disconnect("signal_source")
        self.assertFalse(disconnected.connected)
        self.assertEqual("192.168.1.10", disconnected.address)
        self.assertTrue(self.connector.sessions[0].closed)

    def test_repeated_connect_does_not_replace_live_session(self) -> None:
        self.service.connect("spectrum_analyzer", "192.168.1.20")
        self.service.connect("spectrum_analyzer", "192.168.1.20")

        self.assertEqual(["192.168.1.20"], self.connector.connect_calls)
        with self.assertRaisesRegex(InstrumentConnectionError, "请先点击断开"):
            self.service.connect("spectrum_analyzer", "192.168.1.21")
        self.assertFalse(self.connector.sessions[0].closed)

    def test_failed_disconnect_releases_session_and_allows_new_connection(self) -> None:
        self.service.connect("signal_source", "192.168.1.10")
        old_session = self.service.session("signal_source")
        with patch.object(old_session, "close", side_effect=OSError("close failed")):
            with self.assertRaisesRegex(InstrumentConnectionError, "close failed"):
                self.service.disconnect("signal_source")
        self.assertFalse(self.service.state("signal_source").connected)
        with self.assertRaisesRegex(InstrumentConnectionError, "尚未连接"):
            self.service.session("signal_source")
        self.assertTrue(self.service.connect("signal_source", "192.168.1.11").connected)
        self.assertIsNot(old_session, self.service.session("signal_source"))

    def test_rejects_invalid_ip_without_calling_connector(self) -> None:
        with self.assertRaisesRegex(InstrumentConnectionError, "IP 地址格式不正确"):
            self.service.connect("power_supply", "instrument.local")
        self.assertEqual([], self.connector.connect_calls)

    def test_failed_connection_remains_disconnected(self) -> None:
        self.connector.failed_addresses.add("192.168.1.30")
        with self.assertRaisesRegex(InstrumentConnectionError, "连接 192.168.1.30 失败"):
            self.service.connect("power_supply", "192.168.1.30")
        self.assertFalse(self.service.state("power_supply").connected)

    def test_exposes_connected_session_for_test_commands(self) -> None:
        self.service.connect("signal_source", "192.168.1.10")

        session = self.service.session("signal_source")
        self.assertEqual("response to *IDN?", session.query("*IDN?"))

    def test_shutdown_turns_outputs_off_and_closes_all_sessions(self) -> None:
        class SignalSession(FakeSession):
            def __init__(self, address):
                super().__init__(address)
                self.outputs = []

            def set_output(self, enabled):
                self.outputs.append(enabled)

            def set_modulation_output(self, enabled):
                self.outputs.append(("modulation", enabled))

            def close(self):
                output_states_when_closing.append(list(power.outputs))
                super().close()

        class PowerSession(FakeSession):
            CHANNEL_LIMITS = {1: (30, 3), 2: (30, 3)}

            def __init__(self, address):
                super().__init__(address)
                self.outputs = []

            def set_output(self, channel, enabled):
                self.outputs.append((channel, enabled))

        source = SignalSession("source")
        power = PowerSession("power")
        output_states_when_closing = []
        self.service._sessions.update(signal_source=source, power_supply=power)
        self.assertEqual([], self.service.shutdown())
        self.assertEqual([False, ("modulation", False)], source.outputs)
        self.assertEqual([(1, False), (2, False)], power.outputs)
        self.assertEqual([power.outputs], output_states_when_closing)
        self.assertTrue(source.closed)
        self.assertTrue(power.closed)


if __name__ == "__main__":
    unittest.main()
