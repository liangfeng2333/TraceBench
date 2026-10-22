"""PyVISA 连接器测试，不访问真实 VISA 后端或仪器。"""

import unittest

from drivers.pyvisa_connector import PyVisaConnectionError, PyVisaInstrumentConnector


class FakeVisaResource:
    def __init__(self, resource_name: str, timeout: int) -> None:
        self.resource_name = resource_name
        self.timeout = timeout
        self.closed = False
        self.commands = []

    def write(self, message: str) -> int:
        self.commands.append(message)
        return len(message)

    def read(self) -> str:
        return "FAKE,INSTRUMENT,1,0"

    def query(self, message: str) -> str:
        self.commands.append(message)
        return "FAKE,INSTRUMENT,1,0"

    def close(self) -> None:
        self.closed = True


class FakeVisaResourceManager:
    def __init__(self) -> None:
        self.open_calls = []
        self.fail = False

    def open_resource(self, resource_name: str, **kwargs):
        self.open_calls.append((resource_name, kwargs))
        if self.fail:
            raise RuntimeError("VISA resource not found")
        return FakeVisaResource(resource_name, kwargs["timeout"])


class PyVisaInstrumentConnectorTest(unittest.TestCase):
    def test_opens_tcpip_instr_resource_with_timeout(self) -> None:
        resource_manager = FakeVisaResourceManager()
        connector = PyVisaInstrumentConnector(
            timeout_ms=5000,
            resource_manager=resource_manager,
        )

        resource = connector.connect("192.168.0.20")

        self.assertEqual(
            [("TCPIP0::192.168.0.20::inst0::INSTR", {"timeout": 5000})],
            resource_manager.open_calls,
        )
        self.assertEqual("FAKE,INSTRUMENT,1,0", resource.query("*IDN?"))

    def test_rejects_invalid_or_ipv6_address_before_opening_resource(self) -> None:
        resource_manager = FakeVisaResourceManager()
        connector = PyVisaInstrumentConnector(resource_manager=resource_manager)

        for address in ("instrument.local", "2001:db8::1"):
            with self.subTest(address=address):
                with self.assertRaises(PyVisaConnectionError):
                    connector.connect(address)
        self.assertEqual([], resource_manager.open_calls)

    def test_wraps_open_resource_error(self) -> None:
        resource_manager = FakeVisaResourceManager()
        resource_manager.fail = True
        connector = PyVisaInstrumentConnector(resource_manager=resource_manager)

        with self.assertRaisesRegex(PyVisaConnectionError, "无法打开 VISA 资源"):
            connector.connect("192.168.0.30")

    def test_initializes_resource_manager_lazily_and_only_once(self) -> None:
        resource_manager = FakeVisaResourceManager()
        factory_calls = []

        def factory():
            factory_calls.append(True)
            return resource_manager

        connector = PyVisaInstrumentConnector(resource_manager_factory=factory)
        self.assertEqual([], factory_calls)

        connector.connect("192.168.0.20")
        connector.connect("192.168.0.21")
        self.assertEqual([True], factory_calls)


if __name__ == "__main__":
    unittest.main()
