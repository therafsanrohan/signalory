"""Windows network interface and default gateway discovery parsers."""

import ipaddress
import re
from dataclasses import dataclass, field

from isp_diagnostic.domain.models.enums import TestStatus
from isp_diagnostic.domain.models.environment import (
    NetworkDiscoveryResult,
    NetworkInterfaceInfo,
)

_ADAPTER_HEADER_RE = re.compile(r"^([A-Za-z0-9 ()_-]+?\s+adapter\s+.+?):\s*$")
_KV_RE = re.compile(r"^\s+([^:\n]+?)\s*(?:\.\s*)+\s*:\s*(.*)$")
_IPV4_ROUTE_RE = re.compile(
    r"^\s*0\.0\.0\.0\s+0\.0\.0\.0\s+(\S+)\s+(\d+\.\d+\.\d+\.\d+)\s+(\d+)\s*$"
)
_IPV6_ROUTE_RE = re.compile(r"^\s*\d+\s+\d+\s+::/0\s+(\S+)\s*$")


@dataclass
class _ParsedWindowsAdapter:
    header: str
    adapter_name: str
    description: str = ""
    media_disconnected: bool = False
    ipv4_addresses: list[str] = field(default_factory=list)
    subnet_masks: list[str] = field(default_factory=list)
    ipv6_addresses: list[str] = field(default_factory=list)
    gateways: list[str] = field(default_factory=list)


def _clean_ip_value(raw: str) -> str:
    # Strip suffixes like "(Preferred)" or "(Tentative)" and zone IDs like "%14"
    cleaned = re.sub(r"\([^)]*\)", "", raw).strip()
    return cleaned.split("%", 1)[0].strip()


def _classify_windows_adapter(header: str, description: str) -> str:
    combined = f"{header} {description}".lower()
    if "loopback" in combined:
        return "loopback"
    if any(
        kw in combined
        for kw in (
            "vpn",
            "wireguard",
            "openvpn",
            "tap-windows",
            "cisco anyconnect",
            "globalprotect",
            "fortinet",
            "tailscale",
            "zerotier",
            "ppp adapter",
            "tunnel",
        )
    ):
        return "vpn"
    if any(
        kw in combined
        for kw in ("vethernet", "hyper-v", "vmware", "virtualbox", "bluetooth", "virtual")
    ):
        return "virtual"
    if any(kw in combined for kw in ("wi-fi", "wifi", "wireless", "wlan", "802.11")):
        return "wifi"
    if any(kw in combined for kw in ("ethernet", "gigabit", "realtek", "intel(r)", "lan")):
        return "ethernet"
    return "unknown"


def parse_windows_ipconfig(output: str) -> list[_ParsedWindowsAdapter]:
    """Parse `ipconfig /all` output into per-adapter records."""
    adapters: list[_ParsedWindowsAdapter] = []
    current: _ParsedWindowsAdapter | None = None
    last_key: str | None = None

    for raw_line in output.splitlines():
        header_match = _ADAPTER_HEADER_RE.match(raw_line)
        if header_match:
            header = header_match.group(1).strip()
            adapter_name = header.split("adapter", 1)[-1].strip()
            current = _ParsedWindowsAdapter(header=header, adapter_name=adapter_name)
            adapters.append(current)
            last_key = None
            continue

        if current is None:
            continue

        kv_match = _KV_RE.match(raw_line)
        if kv_match:
            key = kv_match.group(1).strip().lower()
            value = kv_match.group(2).strip()
            last_key = key

            if key == "media state" and "disconnected" in value.lower():
                current.media_disconnected = True
            elif key == "description":
                current.description = value
            elif key.startswith("ipv4 address"):
                ip_val = _clean_ip_value(value)
                if ip_val:
                    current.ipv4_addresses.append(ip_val)
            elif key == "subnet mask":
                mask_val = _clean_ip_value(value)
                if mask_val:
                    current.subnet_masks.append(mask_val)
            elif "ipv6 address" in key:
                ip6_val = _clean_ip_value(value)
                if ip6_val:
                    current.ipv6_addresses.append(ip6_val)
            elif key == "default gateway" and value:
                gw_val = _clean_ip_value(value)
                if gw_val:
                    current.gateways.append(gw_val)
            continue

        # Continuation line for multi-value fields such as Default Gateway
        stripped = raw_line.strip()
        if stripped and last_key == "default gateway":
            gw_val = _clean_ip_value(stripped)
            if gw_val:
                current.gateways.append(gw_val)

    return adapters


def parse_windows_route_print(
    output: str,
) -> tuple[list[tuple[str, str, int]], list[str]]:
    """Parse `route print` for IPv4 `(gateway, iface_ip, metric)` and IPv6 gateways."""
    ipv4_defaults: list[tuple[str, str, int]] = []
    ipv6_gateways: list[str] = []

    for raw_line in output.splitlines():
        m4 = _IPV4_ROUTE_RE.match(raw_line)
        if m4:
            gw, iface_ip, metric_str = m4.group(1), m4.group(2), m4.group(3)
            if gw != "On-link":
                ipv4_defaults.append((gw, iface_ip, int(metric_str)))
            continue

        m6 = _IPV6_ROUTE_RE.match(raw_line)
        if m6:
            gw6 = _clean_ip_value(m6.group(1))
            if gw6 and gw6 != "On-link":
                ipv6_gateways.append(gw6)

    ipv4_defaults.sort(key=lambda item: item[2])
    return ipv4_defaults, ipv6_gateways


def _split_gateways(gateways: list[str]) -> tuple[str | None, str | None]:
    gw4: str | None = None
    gw6: str | None = None
    for gw in gateways:
        try:
            addr = ipaddress.ip_address(gw)
        except ValueError:
            continue
        if addr.version == 4 and gw4 is None:
            gw4 = gw
        elif addr.version == 6 and gw6 is None:
            gw6 = gw
    return gw4, gw6


def build_windows_discovery_result(
    *,
    ipconfig_output: str,
    route_output: str = "",
    raw_outputs: dict[str, str] | None = None,
    warnings: list[str] | None = None,
) -> NetworkDiscoveryResult:
    """Build a structured NetworkDiscoveryResult from Windows command outputs."""
    collected_warnings = list(warnings or [])
    parsed_adapters = parse_windows_ipconfig(ipconfig_output)
    ipv4_routes, ipv6_routes = parse_windows_route_print(route_output)

    multiple_defaults = len({(gw, iface_ip) for gw, iface_ip, _ in ipv4_routes}) > 1
    if multiple_defaults:
        collected_warnings.append("Multiple IPv4 default routes were detected.")

    primary_route_gw4: str | None = ipv4_routes[0][0] if ipv4_routes else None
    primary_route_iface_ip: str | None = ipv4_routes[0][1] if ipv4_routes else None

    default_iface_id: str | None = None
    default_gw4: str | None = primary_route_gw4
    default_gw6: str | None = ipv6_routes[0] if ipv6_routes else None
    vpn_detected = False
    interfaces: list[NetworkInterfaceInfo] = []

    # First pass: determine which adapter owns the default route
    for item in parsed_adapters:
        if primary_route_iface_ip and primary_route_iface_ip in item.ipv4_addresses:
            default_iface_id = item.adapter_name
            break

    if default_iface_id is None:
        for item in parsed_adapters:
            if not item.media_disconnected and item.gateways:
                default_iface_id = item.adapter_name
                gw4, gw6 = _split_gateways(item.gateways)
                default_gw4 = default_gw4 or gw4
                default_gw6 = default_gw6 or gw6
                break

    for item in parsed_adapters:
        conn_type = _classify_windows_adapter(item.header, item.description)
        is_up = not item.media_disconnected and bool(item.ipv4_addresses or item.ipv6_addresses)
        conn_state = (
            "disconnected" if item.media_disconnected else ("connected" if is_up else "unknown")
        )
        is_default = item.adapter_name == default_iface_id

        if conn_type == "vpn" and conn_state == "connected":
            vpn_detected = True

        subnets: list[str] = []
        for idx, ip4 in enumerate(item.ipv4_addresses):
            if idx < len(item.subnet_masks):
                try:
                    net = ipaddress.IPv4Network(f"{ip4}/{item.subnet_masks[idx]}", strict=False)
                    subnets.append(str(net))
                except ValueError:
                    pass

        gw4, gw6 = _split_gateways(item.gateways)
        if is_default:
            gw4 = gw4 or default_gw4
            gw6 = gw6 or default_gw6

        all_ips = tuple([*item.ipv4_addresses, *item.ipv6_addresses])
        display_name = (
            f"{item.adapter_name} - {item.description}" if item.description else item.adapter_name
        )

        interfaces.append(
            NetworkInterfaceInfo(
                interface_id=item.adapter_name,
                name=display_name,
                ip_addresses=all_ips,
                ipv4_addresses=tuple(item.ipv4_addresses),
                ipv6_addresses=tuple(item.ipv6_addresses),
                subnets=tuple(subnets),
                is_up=is_up,
                is_default=is_default,
                connection_type=conn_type,
                connection_state=conn_state,
                gateway_ip=gw4 or gw6,
                gateway_ipv4=gw4,
                gateway_ipv6=gw6,
                discovery_method="windows_ipconfig_route",
            )
        )

    if not interfaces:
        status = TestStatus.INCONCLUSIVE
        collected_warnings.append("No network adapters could be parsed.")
    elif default_iface_id is None or (default_gw4 is None and default_gw6 is None):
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
        default_gateway_ipv4=default_gw4,
        default_gateway_ipv6=default_gw6,
        multiple_default_routes=multiple_defaults,
        vpn_detected=vpn_detected,
        discovery_method="windows_ipconfig_route",
        warnings=tuple(collected_warnings),
        raw_outputs=dict(raw_outputs or {}),
    )
