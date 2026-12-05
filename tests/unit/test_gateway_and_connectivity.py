"""Deterministic tests for GatewayReachabilityTest and InternetConnectivityTest."""

from collections.abc import Sequence

from isp_diagnostic.application.cancellation import ThreadSafeCancellationToken
from isp_diagnostic.diagnostics.connectivity import InternetConnectivityTest, TcpProbeResult
from isp_diagnostic.diagnostics.gateway import GatewayReachabilityTest
from isp_diagnostic.domain.models.enums import PlatformType, TestStatus
from isp_diagnostic.domain.models.environment import (
    EnvironmentInfo,
    NetworkDiscoveryResult,
)
from isp_diagnostic.domain.protocols import CancellationToken, ProcessExecutionResult
from isp_diagnostic.platforms.macos.adapter import MacOSPlatformAdapter


class _MockRunner:
    def __init__(self, responses: dict[str, ProcessExecutionResult]) -> None:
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
        target = args[-1]
        if cancel_token is not None and cancel_token.is_cancelled():
            return ProcessExecutionResult(
                command=tuple(args),
                exit_code=None,
                stdout="",
                stderr="",
                cancelled=True,
            )
        return self._responses[target]


def _dummy_env() -> EnvironmentInfo:
    return EnvironmentInfo(
        platform=PlatformType.MACOS,
        os_version="macOS-15.0",
        architecture="arm64",
        app_version="0.1.0",
    )


def _mac_ping_ok(target: str, rtts: Sequence[float]) -> ProcessExecutionResult:
    lines = [f"PING {target} ({target}): 56 data bytes"]
    for idx, rtt in enumerate(rtts):
        lines.append(f"64 bytes from {target}: icmp_seq={idx} ttl=64 time={rtt:.3f} ms")
    lines.append(f"--- {target} ping statistics ---")
    lines.append(f"{len(rtts)} packets transmitted, {len(rtts)} packets received, 0.0% packet loss")
    return ProcessExecutionResult(
        command=("ping", target),
        exit_code=0,
        stdout="\n".join(lines),
        stderr="",
    )


def _mac_ping_none(target: str, count: int, *, timed_out: bool = False) -> ProcessExecutionResult:
    stdout = (
        f"PING {target} ({target}): 56 data bytes\n"
        f"--- {target} ping statistics ---\n"
        f"{count} packets transmitted, 0 packets received, 100.0% packet loss\n"
    )
    return ProcessExecutionResult(
        command=("ping", target),
        exit_code=None if timed_out else 2,
        stdout=stdout,
        stderr="",
        timed_out=timed_out,
    )


def test_gateway_reachable_ipv4_and_ipv6() -> None:
    discovery = NetworkDiscoveryResult(
        status=TestStatus.SUCCESS,
        default_interface_id="en0",
        default_gateway_ipv4="192.168.10.1",
        default_gateway_ipv6="fe80::1%en0",
    )
    runner = _MockRunner(
        {
            "192.168.10.1": _mac_ping_ok("192.168.10.1", [1.5, 2.0, 1.8, 2.2, 1.9]),
            "fe80::1%en0": _mac_ping_ok("fe80::1%en0", [1.4, 1.6, 1.5, 1.7, 1.6]),
        }
    )
    test = GatewayReachabilityTest(
        discovery=discovery,
        adapter=MacOSPlatformAdapter(runner=runner),
        runner=runner,
        probe_count=5,
    )
    res = test.execute(run_id="run-1", environment=_dummy_env())
    assert res.status == TestStatus.SUCCESS
    assert res.normalized_data["gateways"]["ipv4"]["loss_percent"] == 0.0
    assert res.normalized_data["gateways"]["ipv6"]["loss_percent"] == 0.0


def test_gateway_unreachable_returns_inconclusive() -> None:
    discovery = NetworkDiscoveryResult(
        status=TestStatus.SUCCESS,
        default_interface_id="en0",
        default_gateway_ipv4="10.0.0.1",
    )
    runner = _MockRunner({"10.0.0.1": _mac_ping_none("10.0.0.1", 5)})
    test = GatewayReachabilityTest(
        discovery=discovery,
        adapter=MacOSPlatformAdapter(runner=runner),
        runner=runner,
        probe_count=5,
    )
    res = test.execute(run_id="run-1", environment=_dummy_env())
    assert res.status == TestStatus.INCONCLUSIVE
    assert "not prove the router is faulty" in res.limitations[0]


def test_missing_gateway_returns_inconclusive() -> None:
    discovery = NetworkDiscoveryResult(status=TestStatus.INCONCLUSIVE)
    runner = _MockRunner({})
    test = GatewayReachabilityTest(
        discovery=discovery,
        adapter=MacOSPlatformAdapter(runner=runner),
        runner=runner,
    )
    res = test.execute(run_id="run-1", environment=_dummy_env())
    assert res.status == TestStatus.INCONCLUSIVE
    assert res.error_code == "missing_gateway"


def test_internet_multi_target_success_keeps_targets_separate() -> None:
    runner = _MockRunner(
        {
            "1.1.1.1": _mac_ping_ok("1.1.1.1", [10.0, 12.0, 11.0, 13.0]),
            "8.8.8.8": _mac_ping_ok("8.8.8.8", [20.0, 24.0, 22.0, 26.0]),
        }
    )
    test = InternetConnectivityTest(
        targets=("1.1.1.1", "8.8.8.8"),
        adapter=MacOSPlatformAdapter(runner=runner),
        runner=runner,
        probe_count=4,
        tcp_probe_fn=lambda t, **_kw: TcpProbeResult(
            target=t, port=443, reachable=True, latency_ms=15.0
        ),
    )
    res = test.execute(run_id="run-1", environment=_dummy_env())
    assert res.status == TestStatus.SUCCESS
    t1 = res.normalized_data["targets"]["1.1.1.1"]
    t2 = res.normalized_data["targets"]["8.8.8.8"]
    assert t1["median_ms"] == 11.5
    assert t2["median_ms"] == 23.0
    assert t1["jitter_ms"] != t2["jitter_ms"]


def test_internet_partial_target_failure_returns_warning() -> None:
    runner = _MockRunner(
        {
            "1.1.1.1": _mac_ping_ok("1.1.1.1", [10.0, 11.0, 10.5, 11.5]),
            "8.8.8.8": _mac_ping_none("8.8.8.8", 4, timed_out=True),
        }
    )
    test = InternetConnectivityTest(
        targets=("1.1.1.1", "8.8.8.8"),
        adapter=MacOSPlatformAdapter(runner=runner),
        runner=runner,
        probe_count=4,
        tcp_probe_fn=lambda t, **_kw: TcpProbeResult(
            target=t,
            port=443,
            reachable=(t == "1.1.1.1"),
            latency_ms=12.0 if t == "1.1.1.1" else None,
        ),
    )
    res = test.execute(run_id="run-1", environment=_dummy_env())
    assert res.status == TestStatus.WARNING
    assert res.normalized_data["targets"]["1.1.1.1"]["status"] == TestStatus.SUCCESS.value
    assert res.normalized_data["targets"]["8.8.8.8"]["status"] == TestStatus.FAILED.value


def test_internet_icmp_blocked_but_tcp_reachable_returns_warning() -> None:
    runner = _MockRunner(
        {
            "1.1.1.1": _mac_ping_none("1.1.1.1", 4),
            "8.8.8.8": _mac_ping_none("8.8.8.8", 4),
        }
    )
    test = InternetConnectivityTest(
        targets=("1.1.1.1", "8.8.8.8"),
        adapter=MacOSPlatformAdapter(runner=runner),
        runner=runner,
        probe_count=4,
        tcp_probe_fn=lambda t, **_kw: TcpProbeResult(
            target=t, port=443, reachable=True, latency_ms=18.0
        ),
    )
    res = test.execute(run_id="run-1", environment=_dummy_env())
    assert res.status == TestStatus.WARNING
    assert any("ICMP appears blocked or filtered" in lim for lim in res.limitations)


def test_internet_all_icmp_and_tcp_fail_returns_failed() -> None:
    runner = _MockRunner(
        {
            "1.1.1.1": _mac_ping_none("1.1.1.1", 4),
            "8.8.8.8": _mac_ping_none("8.8.8.8", 4),
        }
    )
    test = InternetConnectivityTest(
        targets=("1.1.1.1", "8.8.8.8"),
        adapter=MacOSPlatformAdapter(runner=runner),
        runner=runner,
        probe_count=4,
        tcp_probe_fn=lambda t, **_kw: TcpProbeResult(
            target=t, port=443, reachable=False, error_message="timed out"
        ),
    )
    res = test.execute(run_id="run-1", environment=_dummy_env())
    assert res.status == TestStatus.FAILED


def test_internet_insufficient_jitter_samples_flagged() -> None:
    runner = _MockRunner(
        {
            "1.1.1.1": _mac_ping_ok("1.1.1.1", [10.0, 12.0]),
            "8.8.8.8": _mac_ping_ok("8.8.8.8", [20.0, 21.0, 22.0, 23.0]),
        }
    )
    test = InternetConnectivityTest(
        targets=("1.1.1.1", "8.8.8.8"),
        adapter=MacOSPlatformAdapter(runner=runner),
        runner=runner,
        probe_count=4,
        min_jitter_samples=4,
        enable_tcp_crosscheck=False,
    )
    res = test.execute(run_id="run-1", environment=_dummy_env())
    assert res.normalized_data["targets"]["1.1.1.1"]["jitter_reliable"] is False
    assert res.normalized_data["targets"]["8.8.8.8"]["jitter_reliable"] is True
    assert any("unreliable below 4 samples" in lim for lim in res.limitations)


def test_internet_unsupported_when_ping_missing() -> None:
    runner = _MockRunner(
        {
            "1.1.1.1": ProcessExecutionResult(
                command=("ping", "1.1.1.1"),
                exit_code=None,
                stdout="",
                stderr="",
                error_message="ping not found",
            ),
            "8.8.8.8": ProcessExecutionResult(
                command=("ping", "8.8.8.8"),
                exit_code=None,
                stdout="",
                stderr="",
                error_message="ping not found",
            ),
        }
    )
    test = InternetConnectivityTest(
        targets=("1.1.1.1", "8.8.8.8"),
        adapter=MacOSPlatformAdapter(runner=runner),
        runner=runner,
        enable_tcp_crosscheck=False,
    )
    res = test.execute(run_id="run-1", environment=_dummy_env())
    assert res.status == TestStatus.UNSUPPORTED


def test_internet_cancellation() -> None:
    token = ThreadSafeCancellationToken()
    token.cancel()
    test = InternetConnectivityTest(
        targets=("1.1.1.1", "8.8.8.8"),
        adapter=MacOSPlatformAdapter(runner=_MockRunner({})),
        runner=_MockRunner({}),
    )
    res = test.execute(run_id="run-1", environment=_dummy_env(), cancel_token=token)
    assert res.status == TestStatus.CANCELLED
