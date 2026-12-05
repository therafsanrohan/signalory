"""Environment, platform capability, and network interface domain models."""

from dataclasses import dataclass, field

from isp_diagnostic.domain.models.enums import PlatformType, TestStatus


@dataclass(frozen=True)
class CapabilityStatus:
    """Availability status of a native diagnostic command or capability."""

    name: str
    available: bool
    command_name: str
    executable_path: str | None = None
    version: str | None = None
    reason: str | None = None


@dataclass(frozen=True)
class NetworkInterfaceInfo:
    """Normalized description of a local network interface."""

    interface_id: str
    name: str
    ip_addresses: tuple[str, ...] = ()
    ipv4_addresses: tuple[str, ...] = ()
    ipv6_addresses: tuple[str, ...] = ()
    subnets: tuple[str, ...] = ()
    is_up: bool = False
    is_default: bool = False
    connection_type: str = "unknown"
    connection_state: str = "unknown"
    gateway_ip: str | None = None
    gateway_ipv4: str | None = None
    gateway_ipv6: str | None = None
    discovery_method: str = "unknown"


@dataclass(frozen=True)
class NetworkDiscoveryResult:
    """Structured outcome of interface and default gateway discovery."""

    status: TestStatus
    interfaces: tuple[NetworkInterfaceInfo, ...] = ()
    default_interface_id: str | None = None
    default_gateway_ipv4: str | None = None
    default_gateway_ipv6: str | None = None
    multiple_default_routes: bool = False
    vpn_detected: bool = False
    discovery_method: str = "unknown"
    warnings: tuple[str, ...] = ()
    raw_outputs: dict[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class EnvironmentInfo:
    """Normalized host and network environment snapshot."""

    platform: PlatformType
    os_version: str
    architecture: str
    app_version: str
    capabilities: dict[str, CapabilityStatus] = field(default_factory=dict)
    active_interfaces: tuple[NetworkInterfaceInfo, ...] = ()
    vpn_detected: bool = False
    proxy_detected: bool = False
