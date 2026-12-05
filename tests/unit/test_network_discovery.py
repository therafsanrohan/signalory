"""Unit and fixture tests for macOS and Windows interface and gateway discovery."""

import json
from collections.abc import Sequence
from pathlib import Path

from isp_diagnostic.application.cancellation import ThreadSafeCancellationToken
from isp_diagnostic.domain.models.enums import TestStatus
from isp_diagnostic.domain.protocols import CancellationToken, ProcessExecutionResult
from isp_diagnostic.platforms.macos.adapter import MacOSPlatformAdapter
from isp_diagnostic.platforms.windows.adapter import WindowsPlatformAdapter

_FIXTURES_DIR = Path(__file__).resolve().parents[1] / "platform_fixtures"


class _StubRunner:
    """Deterministic stub ProcessRunnerProtocol returning fixture outputs."""

    def __init__(self, responses: dict[tuple[str, ...], ProcessExecutionResult]) -> None:
        self._responses = responses

    def run(
        self,
        args: Sequence[str],
        *,
        timeout_seconds: float,
        max_output_bytes: int = 1_048_576,
        cancel_token: CancellationToken | None = None,
    ) -> ProcessExecutionResult:
        del timeout_seconds, max_output_bytes
        key = tuple(args)
        if cancel_token is not None and cancel_token.is_cancelled():
            return ProcessExecutionResult(
                command=key,
                exit_code=None,
                stdout="",
                stderr="",
                cancelled=True,
            )
        return self._responses.get(
            key,
            ProcessExecutionResult(command=key, exit_code=1, stdout="", stderr="not mocked"),
        )


def _load_fixture(platform_dir: str, name: str) -> dict[str, str]:
    path = _FIXTURES_DIR / platform_dir / f"{name}.json"
    return json.loads(path.read_text(encoding="utf-8"))  # type: ignore[no-any-return]


def _make_macos_adapter(fixture: dict[str, str]) -> MacOSPlatformAdapter:
    responses = {
        ("ifconfig",): ProcessExecutionResult(
            command=("ifconfig",), exit_code=0, stdout=fixture["ifconfig"], stderr=""
        ),
        ("route", "-n", "get", "default"): ProcessExecutionResult(
            command=("route", "-n", "get", "default"),
            exit_code=0 if fixture["route_v4"] else 1,
            stdout=fixture["route_v4"],
            stderr="" if fixture["route_v4"] else "route: not in table",
        ),
        ("route", "-n", "get", "-inet6", "default"): ProcessExecutionResult(
            command=("route", "-n", "get", "-inet6", "default"),
            exit_code=0 if fixture["route_v6"] else 1,
            stdout=fixture["route_v6"],
            stderr="" if fixture["route_v6"] else "route: not in table",
        ),
        ("netstat", "-rn", "-f", "inet"): ProcessExecutionResult(
            command=("netstat", "-rn", "-f", "inet"),
            exit_code=0,
            stdout=fixture["netstat_v4"],
            stderr="",
        ),
        ("networksetup", "-listallhardwareports"): ProcessExecutionResult(
            command=("networksetup", "-listallhardwareports"),
            exit_code=0,
            stdout=fixture["networksetup"],
            stderr="",
        ),
    }
    return MacOSPlatformAdapter(runner=_StubRunner(responses))


def _make_windows_adapter(fixture: dict[str, str]) -> WindowsPlatformAdapter:
    responses = {
        ("ipconfig", "/all"): ProcessExecutionResult(
            command=("ipconfig", "/all"),
            exit_code=0,
            stdout=fixture["ipconfig"],
            stderr="",
        ),
        ("route", "print"): ProcessExecutionResult(
            command=("route", "print"),
            exit_code=0,
            stdout=fixture["route_print"],
            stderr="",
        ),
    }
    return WindowsPlatformAdapter(runner=_StubRunner(responses))


def test_macos_wifi_connected_fixture() -> None:
    adapter = _make_macos_adapter(_load_fixture("macos", "wifi_connected"))
    result = adapter.discover_network()

    assert result.status == TestStatus.SUCCESS
    assert result.default_interface_id == "en0"
    assert result.default_gateway_ipv4 == "192.168.10.1"
    assert result.default_gateway_ipv6 == "fe80::1%en0"
    assert result.multiple_default_routes is False
    assert result.vpn_detected is False

    by_id = {iface.interface_id: iface for iface in result.interfaces}
    assert by_id["lo0"].connection_type == "loopback"
    en0 = by_id["en0"]
    assert en0.is_default is True
    assert en0.is_up is True
    assert en0.connection_type == "wifi"
    assert en0.connection_state == "connected"
    assert en0.ipv4_addresses == ("192.168.10.42",)
    assert "2001:db8:1::42" in en0.ipv6_addresses
    assert "192.168.10.0/24" in en0.subnets
    assert en0.gateway_ipv4 == "192.168.10.1"
    assert en0.gateway_ipv6 == "fe80::1%en0"


def test_macos_ethernet_connected_fixture() -> None:
    adapter = _make_macos_adapter(_load_fixture("macos", "ethernet_connected"))
    result = adapter.discover_network()

    assert result.status == TestStatus.SUCCESS
    assert result.default_interface_id == "en5"
    assert result.default_gateway_ipv4 == "10.20.30.1"

    by_id = {iface.interface_id: iface for iface in result.interfaces}
    assert by_id["en0"].connection_state == "disconnected"
    assert by_id["en5"].connection_type == "ethernet"
    assert by_id["en5"].connection_state == "connected"
    assert by_id["en5"].is_default is True
    assert "10.20.30.0/24" in by_id["en5"].subnets


def test_macos_vpn_active_fixture() -> None:
    adapter = _make_macos_adapter(_load_fixture("macos", "vpn_active"))
    result = adapter.discover_network()

    assert result.status == TestStatus.WARNING
    assert result.default_interface_id == "utun3"
    assert result.default_gateway_ipv4 == "10.8.0.1"
    assert result.vpn_detected is True
    assert result.multiple_default_routes is True

    by_id = {iface.interface_id: iface for iface in result.interfaces}
    assert by_id["utun3"].connection_type == "vpn"
    assert by_id["utun3"].is_default is True


def test_macos_disconnected_fixture() -> None:
    adapter = _make_macos_adapter(_load_fixture("macos", "disconnected"))
    result = adapter.discover_network()

    assert result.status == TestStatus.INCONCLUSIVE
    assert result.default_interface_id is None
    assert result.default_gateway_ipv4 is None
    by_id = {iface.interface_id: iface for iface in result.interfaces}
    assert by_id["en0"].connection_state == "disconnected"
    assert by_id["en5"].connection_state == "disconnected"


def test_windows_wifi_connected_fixture() -> None:
    adapter = _make_windows_adapter(_load_fixture("windows", "wifi_connected"))
    result = adapter.discover_network()

    assert result.status == TestStatus.SUCCESS
    assert result.default_interface_id == "Wi-Fi"
    assert result.default_gateway_ipv4 == "192.168.1.1"
    assert result.default_gateway_ipv6 == "fe80::1"
    assert result.multiple_default_routes is False

    by_id = {iface.interface_id: iface for iface in result.interfaces}
    assert by_id["Ethernet"].connection_state == "disconnected"
    wifi = by_id["Wi-Fi"]
    assert wifi.is_default is True
    assert wifi.connection_type == "wifi"
    assert wifi.connection_state == "connected"
    assert wifi.ipv4_addresses == ("192.168.1.25",)
    assert "2001:db8:20::15" in wifi.ipv6_addresses
    assert "192.168.1.0/24" in wifi.subnets


def test_windows_ethernet_connected_fixture() -> None:
    adapter = _make_windows_adapter(_load_fixture("windows", "ethernet_connected"))
    result = adapter.discover_network()

    assert result.status == TestStatus.SUCCESS
    assert result.default_interface_id == "Ethernet"
    assert result.default_gateway_ipv4 == "172.16.40.1"

    by_id = {iface.interface_id: iface for iface in result.interfaces}
    assert by_id["Ethernet"].connection_type == "ethernet"
    assert "172.16.40.0/22" in by_id["Ethernet"].subnets
    assert by_id["Wi-Fi"].connection_state == "disconnected"


def test_windows_multiple_interfaces_fixture() -> None:
    adapter = _make_windows_adapter(_load_fixture("windows", "multiple_interfaces"))
    result = adapter.discover_network()

    assert result.status == TestStatus.WARNING
    assert result.default_interface_id == "Ethernet"
    assert result.default_gateway_ipv4 == "10.10.0.1"
    assert result.multiple_default_routes is True
    assert result.vpn_detected is True

    by_id = {iface.interface_id: iface for iface in result.interfaces}
    assert by_id["Ethernet"].is_default is True
    assert by_id["Wi-Fi"].connection_type == "wifi"
    assert by_id["WireGuard Tunnel"].connection_type == "vpn"
    assert by_id["vEthernet (Default Switch)"].connection_type == "virtual"


def test_missing_command_returns_unsupported() -> None:
    runner = _StubRunner(
        {
            ("ifconfig",): ProcessExecutionResult(
                command=("ifconfig",),
                exit_code=None,
                stdout="",
                stderr="",
                error_message="Failed to launch 'ifconfig': No such file",
            )
        }
    )
    adapter = MacOSPlatformAdapter(runner=runner)
    result = adapter.discover_network()
    assert result.status == TestStatus.UNSUPPORTED
    assert result.interfaces == ()


def test_discovery_cancellation_returns_cancelled() -> None:
    token = ThreadSafeCancellationToken()
    token.cancel()
    adapter = WindowsPlatformAdapter(runner=_StubRunner({}))
    result = adapter.discover_network(cancel_token=token)
    assert result.status == TestStatus.CANCELLED
