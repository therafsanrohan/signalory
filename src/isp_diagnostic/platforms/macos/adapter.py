"""macOS platform adapter."""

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
from isp_diagnostic.platforms.macos.discovery import build_macos_discovery_result

_MACOS_COMMANDS: dict[str, str] = {
    "ping": "ping",
    "ping6": "ping6",
    "traceroute": "traceroute",
    "traceroute6": "traceroute6",
    "route": "route",
    "ifconfig": "ifconfig",
    "netstat": "netstat",
    "networksetup": "networksetup",
    "scutil": "scutil",
    "dig": "dig",
}


class MacOSPlatformAdapter:
    """Platform adapter for macOS native diagnostic utilities."""

    def __init__(self, runner: ProcessRunnerProtocol | None = None) -> None:
        self._runner: ProcessRunnerProtocol = runner if runner is not None else SafeProcessRunner()

    def detect_capabilities(self) -> dict[str, CapabilityStatus]:
        """Detect available macOS diagnostic utilities."""
        return {
            cap_name: probe_command_capability(cap_name, cmd)
            for cap_name, cmd in _MACOS_COMMANDS.items()
        }

    def discover_interfaces(self) -> tuple[NetworkInterfaceInfo, ...]:
        """Discover active network interfaces and default route/gateway."""
        return self.discover_network().interfaces

    def discover_network(
        self,
        cancel_token: CancellationToken | None = None,
    ) -> NetworkDiscoveryResult:
        """Discover macOS interfaces, default routes, and gateways via SafeProcessRunner."""
        if cancel_token is not None and cancel_token.is_cancelled():
            return NetworkDiscoveryResult(
                status=TestStatus.CANCELLED,
                discovery_method="macos_ifconfig_route",
            )

        raw_outputs: dict[str, str] = {}
        warnings: list[str] = []

        ifconfig_res = self._runner.run(
            ["ifconfig"],
            timeout_seconds=5.0,
            cancel_token=cancel_token,
        )
        if ifconfig_res.cancelled:
            return NetworkDiscoveryResult(
                status=TestStatus.CANCELLED,
                discovery_method="macos_ifconfig_route",
                raw_outputs=raw_outputs,
            )
        if ifconfig_res.error_message is not None or ifconfig_res.exit_code != 0:
            return NetworkDiscoveryResult(
                status=TestStatus.UNSUPPORTED
                if ifconfig_res.error_message
                else TestStatus.INCONCLUSIVE,
                discovery_method="macos_ifconfig_route",
                warnings=(ifconfig_res.error_message or "ifconfig failed.",),
                raw_outputs={"ifconfig": ifconfig_res.stdout or ifconfig_res.stderr},
            )
        raw_outputs["ifconfig"] = ifconfig_res.stdout

        route4_res = self._runner.run(
            ["route", "-n", "get", "default"],
            timeout_seconds=5.0,
            cancel_token=cancel_token,
        )
        if route4_res.cancelled:
            return NetworkDiscoveryResult(
                status=TestStatus.CANCELLED,
                discovery_method="macos_ifconfig_route",
                raw_outputs=raw_outputs,
            )
        raw_outputs["route_v4"] = route4_res.stdout or route4_res.stderr

        route6_res = self._runner.run(
            ["route", "-n", "get", "-inet6", "default"],
            timeout_seconds=5.0,
            cancel_token=cancel_token,
        )
        if route6_res.cancelled:
            return NetworkDiscoveryResult(
                status=TestStatus.CANCELLED,
                discovery_method="macos_ifconfig_route",
                raw_outputs=raw_outputs,
            )
        raw_outputs["route_v6"] = route6_res.stdout or route6_res.stderr

        netstat_res = self._runner.run(
            ["netstat", "-rn", "-f", "inet"],
            timeout_seconds=5.0,
            cancel_token=cancel_token,
        )
        if netstat_res.cancelled:
            return NetworkDiscoveryResult(
                status=TestStatus.CANCELLED,
                discovery_method="macos_ifconfig_route",
                raw_outputs=raw_outputs,
            )
        raw_outputs["netstat_v4"] = netstat_res.stdout or netstat_res.stderr

        hw_res = self._runner.run(
            ["networksetup", "-listallhardwareports"],
            timeout_seconds=5.0,
            cancel_token=cancel_token,
        )
        if hw_res.cancelled:
            return NetworkDiscoveryResult(
                status=TestStatus.CANCELLED,
                discovery_method="macos_ifconfig_route",
                raw_outputs=raw_outputs,
            )
        if hw_res.exit_code == 0 and hw_res.stdout.strip():
            raw_outputs["networksetup"] = hw_res.stdout
        else:
            warnings.append("Hardware port labels unavailable from networksetup.")

        return build_macos_discovery_result(
            ifconfig_output=ifconfig_res.stdout,
            route4_output=route4_res.stdout if route4_res.exit_code == 0 else "",
            route6_output=route6_res.stdout if route6_res.exit_code == 0 else "",
            netstat_output=netstat_res.stdout if netstat_res.exit_code == 0 else "",
            hardware_ports_output=hw_res.stdout if hw_res.exit_code == 0 else "",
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
        """Build a macOS `ping` or `ping6` argument array without shell interpolation."""
        safe_target = validate_target(target)
        bounded_count = max(1, min(count, 100))
        if is_ipv6_target(safe_target):
            return ["ping6", "-n", "-c", str(bounded_count), safe_target]
        timeout_ms = max(500, min(int(timeout_seconds * 1000), 30_000))
        return ["ping", "-n", "-c", str(bounded_count), "-W", str(timeout_ms), safe_target]

    def build_traceroute_command(
        self,
        target: str,
        *,
        max_hops: int,
        timeout_seconds: float,
        probes_per_hop: int = 3,
    ) -> list[str]:
        """Build a macOS `traceroute` or `traceroute6` argument array without shell."""
        safe_target = validate_target(target)
        bounded_hops = max(1, min(max_hops, 64))
        bounded_probes = max(1, min(probes_per_hop, 5))
        wait_secs = max(1, min(round(timeout_seconds), 15))
        binary = "traceroute6" if is_ipv6_target(safe_target) else "traceroute"
        return [
            binary,
            "-n",
            "-m",
            str(bounded_hops),
            "-q",
            str(bounded_probes),
            "-w",
            str(wait_secs),
            safe_target,
        ]
