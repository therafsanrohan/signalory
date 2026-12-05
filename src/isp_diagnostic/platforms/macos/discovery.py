"""macOS network interface and default gateway discovery parsers."""

import ipaddress
import re
from dataclasses import dataclass, field

from isp_diagnostic.domain.models.enums import TestStatus
from isp_diagnostic.domain.models.environment import (
    NetworkDiscoveryResult,
    NetworkInterfaceInfo,
)

_IFCONFIG_HEADER_RE = re.compile(r"^([A-Za-z0-9_.-]+):\s+flags=\d+<([^>]*)>")
_INET4_RE = re.compile(
    r"^\s*inet\s+(\d+\.\d+\.\d+\.\d+)\s+netmask\s+(0x[0-9a-fA-F]+|\d+\.\d+\.\d+\.\d+)"
)
_INET6_RE = re.compile(r"^\s*inet6\s+([^\s]+)\s+prefixlen\s+(\d+)")
_STATUS_RE = re.compile(r"^\s*status:\s+(\S+)")
_MEDIA_RE = re.compile(r"^\s*media:\s+(.+)")


@dataclass
class _ParsedMacInterface:
    name: str
    flags: set[str] = field(default_factory=set)
    ipv4_addresses: list[str] = field(default_factory=list)
    ipv6_addresses: list[str] = field(default_factory=list)
    subnets: list[str] = field(default_factory=list)
    status: str | None = None
    media: str = ""


def _hex_or_dotted_netmask_to_cidr(ip_str: str, netmask_str: str) -> str | None:
    try:
        if netmask_str.startswith("0x"):
            mask_int = int(netmask_str, 16)
            mask_ip = str(ipaddress.IPv4Address(mask_int))
        else:
            mask_ip = netmask_str
        network = ipaddress.IPv4Network(f"{ip_str}/{mask_ip}", strict=False)
        return str(network)
    except ValueError:
        return None


def _ipv6_to_cidr(ip_str: str, prefixlen_str: str) -> str | None:
    clean_ip = ip_str.split("%", 1)[0]
    try:
        network = ipaddress.IPv6Network(f"{clean_ip}/{prefixlen_str}", strict=False)
        return str(network)
    except ValueError:
        return None


def parse_macos_hardware_ports(output: str) -> dict[str, tuple[str, str]]:
    """Parse `networksetup -listallhardwareports` into `{device: (port_name, type)}`."""
    mapping: dict[str, tuple[str, str]] = {}
    current_port: str | None = None

    for raw_line in output.splitlines():
        line = raw_line.strip()
        if line.startswith("Hardware Port:"):
            current_port = line.split(":", 1)[1].strip()
        elif line.startswith("Device:") and current_port is not None:
            device = line.split(":", 1)[1].strip()
            lower_port = current_port.lower()
            if "wi-fi" in lower_port or "airport" in lower_port or "wireless" in lower_port:
                conn_type = "wifi"
            elif "ethernet" in lower_port or "lan" in lower_port or "thunderbolt" in lower_port:
                conn_type = "ethernet"
            else:
                conn_type = "unknown"
            mapping[device] = (current_port, conn_type)
            current_port = None

    return mapping


def parse_macos_route_get(output: str) -> tuple[str | None, str | None]:
    """Parse `route -n get default` / `route -n get -inet6 default` -> `(gateway, interface)`."""
    gateway: str | None = None
    interface: str | None = None

    for raw_line in output.splitlines():
        line = raw_line.strip()
        if line.startswith("gateway:"):
            gateway = line.split(":", 1)[1].strip() or None
        elif line.startswith("interface:"):
            interface = line.split(":", 1)[1].strip() or None

    return gateway, interface


def parse_macos_netstat_default_routes(output: str) -> list[tuple[str, str]]:
    """Parse `netstat -rn` output for all `default` routes as `(gateway, interface)`."""
    routes: list[tuple[str, str]] = []
    for raw_line in output.splitlines():
        parts = raw_line.split()
        if len(parts) >= 4 and parts[0] == "default":
            gateway = parts[1]
            iface = parts[-1]
            routes.append((gateway, iface))
    return routes


def _classify_macos_interface(
    iface: _ParsedMacInterface,
    hardware_ports: dict[str, tuple[str, str]],
) -> tuple[str, str]:
    """Return `(display_name, connection_type)` for a macOS interface."""
    name = iface.name
    if "LOOPBACK" in iface.flags or name.startswith("lo"):
        return name, "loopback"
    if name.startswith(("utun", "tun", "tap", "ppp", "ipsec", "wg")):
        return f"VPN ({name})", "vpn"
    if name.startswith(("bridge", "awdl", "llw", "vmnet", "vboxnet", "anpi", "ap", "gif", "stf")):
        return name, "virtual"
    if name in hardware_ports:
        port_name, conn_type = hardware_ports[name]
        return f"{port_name} ({name})", conn_type
    lower_media = iface.media.lower()
    if "802.11" in lower_media or "wi-fi" in lower_media:
        return name, "wifi"
    if "baset" in lower_media or "ethernet" in lower_media:
        return name, "ethernet"
    return name, "unknown"


def parse_macos_ifconfig(output: str) -> list[_ParsedMacInterface]:
    """Parse `ifconfig` output into per-interface records."""
    interfaces: list[_ParsedMacInterface] = []
    current: _ParsedMacInterface | None = None

    for raw_line in output.splitlines():
        header_match = _IFCONFIG_HEADER_RE.match(raw_line)
        if header_match:
            current = _ParsedMacInterface(
                name=header_match.group(1),
                flags={f.strip() for f in header_match.group(2).split(",") if f.strip()},
            )
            interfaces.append(current)
            continue

        if current is None:
            continue

        inet4 = _INET4_RE.match(raw_line)
        if inet4:
            ip_addr, netmask = inet4.group(1), inet4.group(2)
            current.ipv4_addresses.append(ip_addr)
            cidr = _hex_or_dotted_netmask_to_cidr(ip_addr, netmask)
            if cidr and cidr not in current.subnets:
                current.subnets.append(cidr)
            continue

        inet6 = _INET6_RE.match(raw_line)
        if inet6:
            raw_ip6, prefixlen = inet6.group(1), inet6.group(2)
            clean_ip6 = raw_ip6.split("%", 1)[0]
            current.ipv6_addresses.append(clean_ip6)
            cidr6 = _ipv6_to_cidr(clean_ip6, prefixlen)
            if cidr6 and cidr6 not in current.subnets:
                current.subnets.append(cidr6)
            continue

        status_match = _STATUS_RE.match(raw_line)
        if status_match:
            current.status = status_match.group(1).lower()
            continue

        media_match = _MEDIA_RE.match(raw_line)
        if media_match:
            current.media = media_match.group(1).strip()

    return interfaces


def _has_routable_ip(ipv4_addrs: list[str], ipv6_addrs: list[str]) -> bool:
    for ip4 in ipv4_addrs:
        try:
            if not ipaddress.IPv4Address(ip4).is_link_local:
                return True
        except ValueError:
            pass
    for ip6 in ipv6_addrs:
        try:
            if not ipaddress.IPv6Address(ip6).is_link_local:
                return True
        except ValueError:
            pass
    return False


def build_macos_discovery_result(
    *,
    ifconfig_output: str,
    route4_output: str = "",
    route6_output: str = "",
    netstat_output: str = "",
    hardware_ports_output: str = "",
    raw_outputs: dict[str, str] | None = None,
    warnings: list[str] | None = None,
) -> NetworkDiscoveryResult:
    """Build a structured NetworkDiscoveryResult from macOS command outputs."""
    collected_warnings = list(warnings or [])
    parsed_ifaces = parse_macos_ifconfig(ifconfig_output)
    hardware_ports = parse_macos_hardware_ports(hardware_ports_output)

    gw4, default_if4 = parse_macos_route_get(route4_output)
    gw6, default_if6 = parse_macos_route_get(route6_output)
    default_routes = parse_macos_netstat_default_routes(netstat_output)
    multiple_defaults = len({(gw, iface) for gw, iface in default_routes}) > 1

    default_iface_id = default_if4 or default_if6
    if multiple_defaults:
        collected_warnings.append("Multiple IPv4 default routes were detected.")

    interfaces: list[NetworkInterfaceInfo] = []
    vpn_detected = False

    for item in parsed_ifaces:
        display_name, conn_type = _classify_macos_interface(item, hardware_ports)
        is_up = "UP" in item.flags
        is_default = item.name == default_iface_id

        if item.status == "inactive" or not is_up:
            conn_state = "disconnected"
        elif item.status == "active" or (is_up and (item.ipv4_addresses or item.ipv6_addresses)):
            conn_state = "connected"
        else:
            conn_state = "unknown"

        if conn_type == "vpn" and (
            is_default or _has_routable_ip(item.ipv4_addresses, item.ipv6_addresses)
        ):
            vpn_detected = True

        iface_gw4 = gw4 if item.name == default_if4 else None
        iface_gw6 = gw6 if item.name == default_if6 else None
        all_ips = tuple([*item.ipv4_addresses, *item.ipv6_addresses])

        interfaces.append(
            NetworkInterfaceInfo(
                interface_id=item.name,
                name=display_name,
                ip_addresses=all_ips,
                ipv4_addresses=tuple(item.ipv4_addresses),
                ipv6_addresses=tuple(item.ipv6_addresses),
                subnets=tuple(item.subnets),
                is_up=is_up,
                is_default=is_default,
                connection_type=conn_type,
                connection_state=conn_state,
                gateway_ip=iface_gw4 or iface_gw6,
                gateway_ipv4=iface_gw4,
                gateway_ipv6=iface_gw6,
                discovery_method="macos_ifconfig_route",
            )
        )

    if not interfaces:
        status = TestStatus.INCONCLUSIVE
        collected_warnings.append("No network interfaces could be parsed.")
    elif default_iface_id is None:
        status = TestStatus.INCONCLUSIVE
        collected_warnings.append("No active default route or gateway was detected.")
    elif multiple_defaults or collected_warnings:
        status = TestStatus.WARNING
    else:
        status = TestStatus.SUCCESS

    return NetworkDiscoveryResult(
        status=status,
        interfaces=tuple(interfaces),
        default_interface_id=default_iface_id,
        default_gateway_ipv4=gw4,
        default_gateway_ipv6=gw6,
        multiple_default_routes=multiple_defaults,
        vpn_detected=vpn_detected,
        discovery_method="macos_ifconfig_route",
        warnings=tuple(collected_warnings),
        raw_outputs=dict(raw_outputs or {}),
    )
