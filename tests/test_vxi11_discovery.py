"""VXI-11 主动发现协议、多网卡与单播回退测试，不使用真实网络。"""

import socket
import struct
import unittest
from ipaddress import IPv4Address
from unittest.mock import MagicMock, patch

from drivers.vxi11_discovery import (
    NetworkDiscoveryResult, _active_ipv4_interfaces, _discover_interface, _getport_request,
    _valid_getport_reply, discover_vxi11,
)


def reply(xid=42, port=1026):
    return struct.pack("!7I", xid, 1, 0, 0, 0, 0, port)


class Vxi11DiscoveryTest(unittest.TestCase):
    def test_rpc_request_queries_only_vxi11_tcp_service(self):
        self.assertEqual((42, 0, 2, 100000, 2, 3, 0, 0, 0, 0, 395183, 1, 6, 0),
                         struct.unpack("!14I", _getport_request(42)))

    def test_reply_requires_matching_successful_transaction_and_valid_port(self):
        self.assertTrue(_valid_getport_reply(reply(), 42))
        for data in (b"", reply(xid=43), reply(port=0), reply(port=65536),
                     struct.pack("!7I", 42, 1, 1, 0, 0, 0, 1026),
                     struct.pack("!7I", 42, 1, 0, 0, 0, 1, 1026),
                     struct.pack("!7I", 42, 1, 0, 0, 400, 0, 1026)):
            with self.subTest(data=data):
                self.assertFalse(_valid_getport_reply(data, 42))
        # RPC verifier 的长度需要按 XDR 规则向上对齐。
        padded = struct.pack("!5I", 42, 1, 0, 0, 1) + b"x\0\0\0" + struct.pack("!2I", 0, 1026)
        self.assertTrue(_valid_getport_reply(padded, 42))

    def test_subnet_unicast_discovers_devices_that_do_not_answer_broadcast(self):
        sock = MagicMock()
        sock.__enter__.return_value = sock
        sock.recvfrom.side_effect = [
            (reply(), ("192.168.1.5", 111)),
            (reply(), ("192.168.1.16", 111)),
            (reply(), ("192.168.1.16", 111)),
            (reply(), ("192.168.0.50", 111)),  # 其他网段的响应不能混入。
            socket.timeout(),
        ]
        with patch("drivers.vxi11_discovery.socket.socket", return_value=sock), patch(
            "drivers.vxi11_discovery.secrets.randbits", return_value=42,
        ):
            result = _discover_interface("192.168.1.1/24", 1.5)
        self.assertEqual(("192.168.1.5", "192.168.1.16"), result.addresses)
        sock.bind.assert_called_once_with(("192.168.1.1", 0))
        targets = {call.args[1] for call in sock.sendto.call_args_list}
        self.assertIn(("192.168.1.255", 111), targets)
        self.assertIn(("192.168.1.5", 111), targets)
        self.assertIn(("192.168.1.16", 111), targets)
        self.assertNotIn(("192.168.1.1", 111), targets)
        self.assertEqual(254, len(targets))
        sock.__exit__.assert_called_once()

    def test_active_adapter_keeps_link_local_address(self):
        from PySide6.QtNetwork import QHostAddress, QNetworkAddressEntry, QNetworkInterface

        entry = QNetworkAddressEntry()
        entry.setIp(QHostAddress("169.254.232.254"))
        entry.setPrefixLength(16)
        adapter = MagicMock()
        adapter.flags.return_value = QNetworkInterface.InterfaceFlag.IsUp
        adapter.addressEntries.return_value = [entry]
        with patch.object(QNetworkInterface, "allInterfaces", return_value=[adapter]):
            self.assertEqual(("169.254.232.254/16",), _active_ipv4_interfaces())

    def test_link_local_subnet_queries_broadcast_and_known_neighbors_only(self):
        sock = MagicMock()
        sock.__enter__.return_value = sock
        sock.recvfrom.side_effect = [(reply(), ("169.254.232.232", 111)), socket.timeout()]
        neighbors = tuple(map(IPv4Address, (
            "169.254.232.232", "169.254.232.254", "192.168.1.1", "169.254.255.255",
        )))
        with patch("drivers.vxi11_discovery.socket.socket", return_value=sock), patch(
            "drivers.vxi11_discovery.secrets.randbits", return_value=42,
        ):
            result = _discover_interface("169.254.232.254/16", 1.0, neighbors)
        self.assertEqual(NetworkDiscoveryResult(("169.254.232.232",)), result)
        self.assertEqual([("169.254.255.255", 111), ("255.255.255.255", 111), ("169.254.232.232", 111)],
                         [call.args[1] for call in sock.sendto.call_args_list])

    def test_multinic_failure_does_not_hide_devices_on_instrument_network(self):
        def scan(interface, timeout, neighbors):
            if interface.startswith("192.168.1."):
                return NetworkDiscoveryResult(("192.168.1.5", "192.168.1.16"))
            raise OSError("WiFi unavailable")

        with patch("drivers.vxi11_discovery._active_ipv4_interfaces", return_value=(
            "192.168.0.108/24", "192.168.1.1/24",
        )), patch("drivers.vxi11_discovery._discover_interface", side_effect=scan):
            result = discover_vxi11()
        self.assertEqual(("192.168.1.5", "192.168.1.16"), result.addresses)
        self.assertIn("WiFi unavailable", result.errors[0])

    def test_no_active_adapter_reports_reason(self):
        with patch("drivers.vxi11_discovery._active_ipv4_interfaces", return_value=()):
            result = discover_vxi11()
        self.assertEqual((), result.addresses)
        self.assertIn("活动 IPv4 网卡", result.errors[0])
