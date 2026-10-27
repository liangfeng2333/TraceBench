"""在活动 IPv4 网卡上只读查询 VXI-11 RPC 服务，不依赖 VISA 资源缓存。"""

import secrets
import socket
import struct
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
            if not address.is_link_local and not address.is_loopback and 0 <= prefix <= 32:
                interfaces.add(f"{address}/{prefix}")
    return tuple(sorted(interfaces))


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


def _discover_interface(interface: str, timeout: float) -> NetworkDiscoveryResult:
    local = IPv4Interface(interface)
    targets = {str(local.network.broadcast_address)} if local.network.prefixlen < 31 else set()
    errors = []
    # 广播被忽略的仪器仍可响应单播。限制在最多 1024 个地址的直连网段。
    if local.network.num_addresses <= 1024:
        targets.update(str(address) for address in local.network.hosts() if address != local.ip)
    else:
        errors.append(f"{local.network} 网段较大，仅广播发现；未发现的仪器可手动填写 IP")
    targets.discard(str(local.ip))
    transaction_id = secrets.randbits(32)
    request = _getport_request(transaction_id)
    found = set()
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.bind((str(local.ip), 0))
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        if hasattr(socket, "SIO_UDP_CONNRESET"):
            sock.ioctl(socket.SIO_UDP_CONNRESET, False)
        send_errors = set()
        for target in sorted(targets, key=IPv4Address):
            try:
                sock.sendto(request, (target, 111))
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


def discover_vxi11(timeout: float = 1.5) -> NetworkDiscoveryResult:
    """并行扫描所有活动直连 IPv4 网段；单个网卡失败不影响其他网卡。"""
    try:
        interfaces = _active_ipv4_interfaces()
    except Exception as exc:
        return NetworkDiscoveryResult(errors=(f"读取活动网卡失败：{exc}",))
    if not interfaces:
        return NetworkDiscoveryResult(errors=("未找到可扫描的活动 IPv4 网卡",))
    addresses = set()
    errors = []
    with ThreadPoolExecutor(max_workers=min(8, len(interfaces))) as executor:
        tasks = [(interface, executor.submit(_discover_interface, interface, timeout))
                 for interface in interfaces]
        for interface, task in tasks:
            try:
                result = task.result()
                addresses.update(result.addresses)
                errors.extend(result.errors)
            except Exception as exc:
                errors.append(f"{interface} 网络发现失败：{exc}")
    return NetworkDiscoveryResult(tuple(sorted(addresses, key=IPv4Address)), tuple(errors))
