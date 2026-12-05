"""Deterministic unit and fixture tests for traceroute command builders, parsers, and execution."""

from collections.abc import Sequence
from pathlib import Path

from isp_diagnostic.application.cancellation import ThreadSafeCancellationToken
from isp_diagnostic.diagnostics.routes import (
    AddressFamily,
    TracerouteTest,
    analyze_route,
    parse_macos_traceroute,
    parse_windows_tracert,
)
from isp_diagnostic.domain.models.enums import PlatformType, TestStatus
from isp_diagnostic.domain.models.environment import EnvironmentInfo
from isp_diagnostic.domain.protocols import CancellationToken, ProcessExecutionResult
from isp_diagnostic.platforms.macos.adapter import MacOSPlatformAdapter
from isp_diagnostic.platforms.windows.adapter import WindowsPlatformAdapter

_FIXTURES_DIR = Path(__file__).resolve().parents[1] / "platform_fixtures"


class _StubRunner:
    def __init__(self, result: ProcessExecutionResult) -> None:
        self._result = result
        self.last_args: list[str] | None = None

    def run(
        self,
        args: Sequence[str],
        *,
        timeout_seconds: float,
        max_output_bytes: int = 1_048_576,
        cancel_token: CancellationToken | None = None,
    ) -> ProcessExecutionResult:
        del timeout_seconds, max_output_bytes
        self.last_args = list(args)
        if cancel_token is not None and cancel_token.is_cancelled():
            return ProcessExecutionResult(
                command=tuple(args),
                exit_code=None,
                stdout="",
                stderr="",
                cancelled=True,
            )
        return self._result


def _env(platform: PlatformType = PlatformType.MACOS) -> EnvironmentInfo:
    return EnvironmentInfo(
        platform=platform,
        os_version="test-os",
        architecture="arm64",
        app_version="0.1.0",
    )


def test_command_builders_exact_flags_and_ordering() -> None:
    mac = MacOSPlatformAdapter()
    assert mac.build_traceroute_command(
        "example.com", max_hops=15, timeout_seconds=3.0, probes_per_hop=2
    ) == ["traceroute", "-n", "-m", "15", "-q", "2", "-w", "3", "example.com"]
    assert mac.build_traceroute_command(
        "2001:db8::1", max_hops=15, timeout_seconds=3.0, probes_per_hop=2
    ) == ["traceroute6", "-n", "-m", "15", "-q", "2", "-w", "3", "2001:db8::1"]

    win = WindowsPlatformAdapter()
    assert win.build_traceroute_command(
        "example.com", max_hops=20, timeout_seconds=2.5, probes_per_hop=3
    ) == ["tracert", "-d", "-h", "20", "-w", "2500", "example.com"]
    assert win.build_traceroute_command(
        "2001:db8::1", max_hops=20, timeout_seconds=2.5, probes_per_hop=3
    ) == ["tracert", "-6", "-d", "-h", "20", "-w", "2500", "2001:db8::1"]


def test_parse_macos_ipv4_fixture() -> None:
    raw = (_FIXTURES_DIR / "macos" / "traceroute_ipv4.txt").read_text(encoding="utf-8")
    resolved_ip, family, hops, warnings = parse_macos_traceroute(
        raw, destination="example.com", probes_per_hop=3
    )
    assert resolved_ip == "93.184.216.34"
    assert family == AddressFamily.IPV4
    assert warnings == []
    assert len(hops) == 5
    assert hops[1].responded_probes == 0
    assert hops[1].unanswered_probes == 3
    assert hops[2].rtts_ms == (8.12, 9.34)
    assert hops[2].unanswered_probes == 1
    assert hops[3].unreachable_markers == ("!H",)
    assert hops[4].ip_address == "93.184.216.34"


def test_parse_macos_ipv6_fixture() -> None:
    raw = (_FIXTURES_DIR / "macos" / "traceroute_ipv6.txt").read_text(encoding="utf-8")
    resolved_ip, family, hops, warnings = parse_macos_traceroute(
        raw, destination="2001:db8::1", probes_per_hop=3
    )
    assert resolved_ip == "2001:db8::1"
    assert family == AddressFamily.IPV6
    assert warnings == []
    assert len(hops) == 3
    assert hops[0].ip_address == "fe80::1%en0"
    assert hops[2].ip_address == "2001:db8::1"


def test_parse_windows_ipv4_and_ipv6_fixtures() -> None:
    raw4 = (_FIXTURES_DIR / "windows" / "tracert_ipv4.txt").read_text(encoding="utf-8")
    resolved4, fam4, hops4, warn4 = parse_windows_tracert(raw4, destination="example.com")
    assert resolved4 == "93.184.216.34"
    assert fam4 == AddressFamily.IPV4
    assert warn4 == []
    assert len(hops4) == 4
    assert hops4[0].rtts_ms == (0.5, 0.5, 1.0)
    assert hops4[1].unanswered_probes == 3
    assert hops4[2].unanswered_probes == 1

    raw6 = (_FIXTURES_DIR / "windows" / "tracert_ipv6.txt").read_text(encoding="utf-8")
    resolved6, fam6, hops6, warn6 = parse_windows_tracert(raw6, destination="2001:db8::1")
    assert resolved6 == "2001:db8::1"
    assert fam6 == AddressFamily.IPV6
    assert warn6 == []
    assert len(hops6) == 3
    assert hops6[2].ip_address == "2001:db8::1"


def test_parse_malformed_and_empty_output() -> None:
    _, _, hops_empty, warn_empty = parse_macos_traceroute("", destination="example.com")
    assert hops_empty == []
    assert warn_empty == []

    _, _, hops_bad, warn_bad = parse_macos_traceroute(
        "garbage banner\nnot a hop line\n", destination="example.com"
    )
    assert hops_bad == []
    assert len(warn_bad) == 1


def test_route_analysis_conservative_interpretation() -> None:
    raw = (_FIXTURES_DIR / "macos" / "traceroute_ipv4.txt").read_text(encoding="utf-8")
    resolved_ip, _, hops, _ = parse_macos_traceroute(raw, destination="example.com")
    analysis = analyze_route(
        hops,
        destination="example.com",
        resolved_ip=resolved_ip,
        max_hops=20,
        timed_out=False,
        truncated=False,
    )
    assert analysis.destination_reached is True
    assert analysis.intermediate_timeouts_present is True
    assert analysis.later_hop_responded_after_timeout is True
    assert analysis.unreachable_indications_present is True
    assert any("do not prove packet loss" in lim for lim in analysis.limitations)


def test_execution_success_timeout_truncation_and_errors() -> None:
    raw = (_FIXTURES_DIR / "macos" / "traceroute_ipv4.txt").read_text(encoding="utf-8")
    runner_ok = _StubRunner(
        ProcessExecutionResult(command=("traceroute",), exit_code=0, stdout=raw, stderr="")
    )
    res_ok = TracerouteTest(
        destination="example.com", adapter=MacOSPlatformAdapter(runner=runner_ok), runner=runner_ok
    ).execute(run_id="r1", environment=_env(PlatformType.MACOS))
    assert res_ok.status == TestStatus.SUCCESS
    assert res_ok.raw_output is not None

    runner_to = _StubRunner(
        ProcessExecutionResult(
            command=("traceroute",), exit_code=None, stdout=raw, stderr="", timed_out=True
        )
    )
    res_to = TracerouteTest(
        destination="example.com", adapter=MacOSPlatformAdapter(runner=runner_to), runner=runner_to
    ).execute(run_id="r1", environment=_env(PlatformType.MACOS))
    assert res_to.status == TestStatus.WARNING

    runner_trunc = _StubRunner(
        ProcessExecutionResult(
            command=("traceroute",), exit_code=0, stdout=raw, stderr="", truncated=True
        )
    )
    res_trunc = TracerouteTest(
        destination="example.com",
        adapter=MacOSPlatformAdapter(runner=runner_trunc),
        runner=runner_trunc,
    ).execute(run_id="r1", environment=_env(PlatformType.MACOS))
    assert res_trunc.status == TestStatus.WARNING

    runner_missing = _StubRunner(
        ProcessExecutionResult(
            command=("traceroute",),
            exit_code=None,
            stdout="",
            stderr="",
            error_message="traceroute not found",
        )
    )
    res_missing = TracerouteTest(
        destination="example.com",
        adapter=MacOSPlatformAdapter(runner=runner_missing),
        runner=runner_missing,
    ).execute(run_id="r1", environment=_env(PlatformType.MACOS))
    assert res_missing.status == TestStatus.UNSUPPORTED

    runner_nz = _StubRunner(
        ProcessExecutionResult(command=("traceroute",), exit_code=1, stdout="", stderr="err")
    )
    res_nz = TracerouteTest(
        destination="example.com", adapter=MacOSPlatformAdapter(runner=runner_nz), runner=runner_nz
    ).execute(run_id="r1", environment=_env(PlatformType.MACOS))
    assert res_nz.status == TestStatus.FAILED


def test_execution_invalid_destination_unsupported_and_cancelled() -> None:
    runner = _StubRunner(
        ProcessExecutionResult(command=("traceroute",), exit_code=0, stdout="", stderr="")
    )
    res_bad = TracerouteTest(
        destination="bad;cmd", adapter=MacOSPlatformAdapter(runner=runner), runner=runner
    ).execute(run_id="r1", environment=_env(PlatformType.MACOS))
    assert res_bad.status == TestStatus.FAILED
    assert res_bad.error_code == "invalid_destination"

    res_unsup = TracerouteTest(
        destination="example.com", adapter=MacOSPlatformAdapter(runner=runner), runner=runner
    ).execute(run_id="r1", environment=_env(PlatformType.LINUX))
    assert res_unsup.status == TestStatus.UNSUPPORTED

    token = ThreadSafeCancellationToken()
    token.cancel()
    res_cancel = TracerouteTest(
        destination="example.com", adapter=MacOSPlatformAdapter(runner=runner), runner=runner
    ).execute(run_id="r1", environment=_env(PlatformType.MACOS), cancel_token=token)
    assert res_cancel.status == TestStatus.CANCELLED
