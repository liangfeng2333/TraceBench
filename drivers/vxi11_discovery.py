"""在活动 IPv4 网卡上只读查询 VXI-11 RPC 服务，不依赖 VISA 资源缓存。"""

import secrets
import socket
import struct
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from ipaddress import IPv4Address, IPv4Interface
from typing import Tuple


@dataclass(frozen=True)
class NetworkDiscoveryResult:
    addresses: Tuple[str, ...] = ()
    errors: Tuple[str, ...] = ()


def _active_ipv4_interfaces() -> Tuple[str, ...]:
    # 使用已随应用安装的 QtNetwork 读取网卡，避免解析本地化 ipconfig 文本。
    from PySide6.QtNetwork import QAbstractSocket, QNetworkInterface

    interfaces = set()
    flags = QNetworkInterface.InterfaceFlag
    for adapter in QNetworkInterface.allInterfaces():
        if not adapter.flags() & flags.IsUp or adapter.flags() & flags.IsLoopBack:
            continue
        for entry in adapter.addressEntries():
            if entry.ip().protocol() != QAbstractSocket.NetworkLayerProtocol.IPv4Protocol:
                continue
            address = IPv4Address(entry.ip().toString())
            prefix = entry.prefixLength()
            if not address.is_loopback and not address.is_unspecified and 0 <= prefix <= 32:
                interfaces.add(f"{address}/{prefix}")
    return tuple(sorted(interfaces))


def _windows_ipv4_neighbors() -> Tuple[IPv4Address, ...]:
    """读取 Windows ARP 表中的单播邻居，供大型直连网段定向查询。"""
    if sys.platform != "win32":
        return ()

    import ctypes

    class Neighbor(ctypes.Structure):
        _fields_ = [
            ("interface_index", ctypes.c_uint32),
            ("physical_length", ctypes.c_uint32),
            ("physical_address", ctypes.c_ubyte * 8),
            ("address", ctypes.c_uint32),
            ("entry_type", ctypes.c_uint32),
        ]

    read_table = ctypes.windll.iphlpapi.GetIpNetTable
    size = ctypes.c_uint32()
    # ERROR_INSUFFICIENT_BUFFER 返回所需空间。表增长时按新大小重试一次。
    if read_table(None, ctypes.byref(size), False) != 122:
        return ()
    for _ in range(2):
        buffer = ctypes.create_string_buffer(size.value)
        status = read_table(buffer, ctypes.byref(size), False)
        if status == 0:
            count = ctypes.c_uint32.from_buffer(buffer).value
            rows = (Neighbor * count).from_buffer(buffer, ctypes.sizeof(ctypes.c_uint32))
            return tuple(IPv4Address(struct.pack("=I", row.address)) for row in rows
                         if row.entry_type in (3, 4) and row.physical_length
                         and not (row.physical_address[0] & 1))
        if status != 122:
            break
    return ()


def _getport_request(transaction_id: int) -> bytes:
    # ONC RPC v2 / portmapper v2 GETPORT，VXI-11 DEVICE_CORE(395183) v1 / TCP。
    return struct.pack("!14I", transaction_id, 0, 2, 100000, 2, 3,
                       0, 0, 0, 0, 395183, 1, socket.IPPROTO_TCP, 0)


def _valid_getport_reply(data: bytes, transaction_id: int) -> bool:
    if len(data) < 28:
        return False
    if struct.unpack_from("!3I", data) != (transaction_id, 1, 0):
        return False
    verifier_length = struct.unpack_from("!I", data, 16)[0]
    result_offset = 20 + ((verifier_length + 3) // 4) * 4
    if result_offset + 8 > len(data):
        return False
    status, port = struct.unpack_from("!2I", data, result_offset)
    return status == 0 and 0 < port <= 65535


def _discover_interface(
    interface: str, timeout: float, neighbors: Tuple[IPv4Address, ...] = (),
) -> NetworkDiscoveryResult:
    local = IPv4Interface(interface)
    broadcast = [local.network.broadcast_address] if local.network.prefixlen < 31 else []
    if local.ip.is_link_local:
        # 部分仪器在链路本地地址上仅响应 255.255.255.255 的发现请求。
        broadcast.append(IPv4Address("255.255.255.255"))
    errors = []
    # 小网段逐地址查询，大网段仅对操作系统已知的邻居做定向查询。
    if local.network.num_addresses <= 1024:
        unicast = set(local.network.hosts())
    else:
        unicast = {address for address in neighbors if address in local.network}
        unicast.difference_update((local.network.network_address, local.network.broadcast_address))
    unicast.discard(local.ip)
    targets = broadcast + sorted(unicast)[:1024]
    transaction_id = secrets.randbits(32)
    request = _getport_request(transaction_id)
    found = set()
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.bind((str(local.ip), 0))
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        if hasattr(socket, "SIO_UDP_CONNRESET"):
            sock.ioctl(socket.SIO_UDP_CONNRESET, False)
        send_errors = set()
        for target in targets:
            try:
                sock.sendto(request, (str(target), 111))
            except OSError as exc:
                send_errors.add(str(exc))
        errors.extend(f"{interface} 发送发现请求失败：{error}" for error in sorted(send_errors))
        deadline = time.monotonic() + timeout
        while (remaining := deadline - time.monotonic()) > 0:
            sock.settimeout(remaining)
            try:
                data, (address, port) = sock.recvfrom(4096)
            except socket.timeout:
                break
            except ConnectionResetError:
                continue
            if (port == 111 and IPv4Address(address) in local.network and address != str(local.ip)
                    and _valid_getport_reply(data, transaction_id)):
                found.add(address)
    return NetworkDiscoveryResult(tuple(sorted(found, key=IPv4Address)), tuple(errors))


def discover_vxi11(timeout: float = 1.0) -> NetworkDiscoveryResult:
    """并行扫描所有活动直连 IPv4 网段；单个网卡失败不影响其他网卡。"""
    try:
        interfaces = _active_ipv4_interfaces()
    except Exception as exc:
        return NetworkDiscoveryResult(errors=(f"读取活动网卡失败：{exc}",))
    if not interfaces:
        return NetworkDiscoveryResult(errors=("未找到可扫描的活动 IPv4 网卡",))
    addresses = set()
    errors = []
    neighbors = _windows_ipv4_neighbors() if any(IPv4Interface(item).network.num_addresses > 1024
                                                 for item in interfaces) else ()
    with ThreadPoolExecutor(max_workers=min(8, len(interfaces))) as executor:
        tasks = [(interface, executor.submit(_discover_interface, interface, timeout, neighbors))
                 for interface in interfaces]
        for interface, task in tasks:
            try:
                result = task.result()
                addresses.update(result.addresses)
                errors.extend(result.errors)
            except Exception as exc:
                errors.append(f"{interface} 网络发现失败：{exc}")
    return NetworkDiscoveryResult(tuple(sorted(addresses, key=IPv4Address)), tuple(errors))
