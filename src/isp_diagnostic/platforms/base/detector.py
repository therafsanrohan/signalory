"""OS detection and platform adapter selection."""

import platform

from isp_diagnostic import __version__
from isp_diagnostic.domain.models.enums import PlatformType
from isp_diagnostic.domain.models.environment import EnvironmentInfo, NetworkInterfaceInfo
from isp_diagnostic.domain.protocols import PlatformAdapter


def detect_platform(system_name: str | None = None) -> PlatformType:
    """Map the OS name to a supported PlatformType."""
    name = (system_name if system_name is not None else platform.system()).strip().lower()
    if name == "darwin":
        return PlatformType.MACOS
    if name == "windows":
        return PlatformType.WINDOWS
    if name == "linux":
        return PlatformType.LINUX
    return PlatformType.UNKNOWN


def get_platform_adapter(platform_type: PlatformType | None = None) -> PlatformAdapter:
    """Return the PlatformAdapter for the given or detected platform."""
    target = platform_type if platform_type is not None else detect_platform()
    if target == PlatformType.MACOS:
        from isp_diagnostic.platforms.macos.adapter import MacOSPlatformAdapter

        return MacOSPlatformAdapter()
    if target == PlatformType.WINDOWS:
        from isp_diagnostic.platforms.windows.adapter import WindowsPlatformAdapter

        return WindowsPlatformAdapter()
    raise NotImplementedError(f"Platform adapter is not yet implemented for {target.value}.")


def collect_environment_info() -> EnvironmentInfo:
    """Collect host platform, version, architecture, and command capabilities."""
    detected = detect_platform()
    capabilities = {}
    active_interfaces: tuple[NetworkInterfaceInfo, ...] = ()
    vpn_detected = False
    if detected in {PlatformType.MACOS, PlatformType.WINDOWS}:
        adapter = get_platform_adapter(detected)
        capabilities = adapter.detect_capabilities()
        discovery = adapter.discover_network()
        active_interfaces = tuple(iface for iface in discovery.interfaces if iface.is_up)
        vpn_detected = discovery.vpn_detected

    return EnvironmentInfo(
        platform=detected,
        os_version=platform.platform(),
        architecture=platform.machine() or "unknown",
        app_version=__version__,
        capabilities=capabilities,
        active_interfaces=active_interfaces,
        vpn_detected=vpn_detected,
    )
