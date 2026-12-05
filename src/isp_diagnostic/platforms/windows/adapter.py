"""Windows platform adapter."""

from isp_diagnostic.domain.models.enums import TestStatus
from isp_diagnostic.domain.models.environment import (
    CapabilityStatus,
    NetworkDiscoveryResult,
    NetworkInterfaceInfo,
)
from isp_diagnostic.domain.protocols import CancellationToken, ProcessRunnerProtocol
from isp_diagnostic.infrastructure.process import SafeProcessRunner
from isp_diagnostic.platforms.base.capabilities import (
    is_ipv6_target,
    probe_command_capability,
    validate_target,
)
from isp_diagnostic.platforms.windows.discovery import build_windows_discovery_result

_WINDOWS_COMMANDS: dict[str, str] = {
    "ping": "ping",
    "traceroute": "tracert",
    "ipconfig": "ipconfig",
    "route": "route",
    "nslookup": "nslookup",
    "powershell": "powershell",
}


class WindowsPlatformAdapter:
    """Platform adapter for Windows native diagnostic utilities."""

    def __init__(self, runner: ProcessRunnerProtocol | None = None) -> None:
        self._runner: ProcessRunnerProtocol = runner if runner is not None else SafeProcessRunner()

    def detect_capabilities(self) -> dict[str, CapabilityStatus]:
        """Detect available Windows diagnostic utilities."""
        return {
            cap_name: probe_command_capability(cap_name, cmd)
            for cap_name, cmd in _WINDOWS_COMMANDS.items()
        }

    def discover_interfaces(self) -> tuple[NetworkInterfaceInfo, ...]:
        """Discover active network interfaces and default route/gateway."""
        return self.discover_network().interfaces

    def discover_network(
        self,
        cancel_token: CancellationToken | None = None,
    ) -> NetworkDiscoveryResult:
        """Discover Windows interfaces, default routes, and gateways via SafeProcessRunner."""
        if cancel_token is not None and cancel_token.is_cancelled():
            return NetworkDiscoveryResult(
                status=TestStatus.CANCELLED,
                discovery_method="windows_ipconfig_route",
            )

        raw_outputs: dict[str, str] = {}
        warnings: list[str] = []

        ipconfig_res = self._runner.run(
            ["ipconfig", "/all"],
            timeout_seconds=5.0,
            cancel_token=cancel_token,
        )
        if ipconfig_res.cancelled:
            return NetworkDiscoveryResult(
                status=TestStatus.CANCELLED,
                discovery_method="windows_ipconfig_route",
                raw_outputs=raw_outputs,
            )
        if ipconfig_res.error_message is not None or ipconfig_res.exit_code != 0:
            return NetworkDiscoveryResult(
                status=TestStatus.UNSUPPORTED
                if ipconfig_res.error_message
                else TestStatus.INCONCLUSIVE,
                discovery_method="windows_ipconfig_route",
                warnings=(ipconfig_res.error_message or "ipconfig /all failed.",),
                raw_outputs={"ipconfig": ipconfig_res.stdout or ipconfig_res.stderr},
            )
        raw_outputs["ipconfig"] = ipconfig_res.stdout

        route_res = self._runner.run(
            ["route", "print"],
            timeout_seconds=5.0,
            cancel_token=cancel_token,
        )
        if route_res.cancelled:
            return NetworkDiscoveryResult(
                status=TestStatus.CANCELLED,
                discovery_method="windows_ipconfig_route",
                raw_outputs=raw_outputs,
            )
        if route_res.exit_code == 0 and route_res.stdout.strip():
            raw_outputs["route_print"] = route_res.stdout
        else:
            warnings.append("route print output unavailable; using ipconfig gateways only.")

        return build_windows_discovery_result(
            ipconfig_output=ipconfig_res.stdout,
            route_output=route_res.stdout if route_res.exit_code == 0 else "",
            raw_outputs=raw_outputs,
            warnings=warnings,
        )

    def build_ping_command(
        self,
        target: str,
        *,
        count: int,
        timeout_seconds: float,
    ) -> list[str]:
        """Build a Windows `ping` argument array without shell interpolation."""
        safe_target = validate_target(target)
        bounded_count = max(1, min(count, 100))
        timeout_ms = max(500, min(int(timeout_seconds * 1000), 30_000))
        if is_ipv6_target(safe_target):
            return ["ping", "-6", "-n", str(bounded_count), "-w", str(timeout_ms), safe_target]
        return ["ping", "-n", str(bounded_count), "-w", str(timeout_ms), safe_target]

    def build_traceroute_command(
        self,
        target: str,
        *,
        max_hops: int,
        timeout_seconds: float,
        probes_per_hop: int = 3,
    ) -> list[str]:
        """Build a Windows `tracert` argument array without shell interpolation."""
        del probes_per_hop  # Windows tracert sends 3 probes per hop natively.
        safe_target = validate_target(target)
        bounded_hops = max(1, min(max_hops, 64))
        timeout_ms = max(500, min(int(timeout_seconds * 1000), 15_000))
        if is_ipv6_target(safe_target):
            return [
                "tracert",
                "-6",
                "-d",
                "-h",
                str(bounded_hops),
                "-w",
                str(timeout_ms),
                safe_target,
            ]
        return ["tracert", "-d", "-h", str(bounded_hops), "-w", str(timeout_ms), safe_target]
