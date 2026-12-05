"""Traceroute diagnostic test module executed via SafeProcessRunner."""

import time
import uuid
from dataclasses import asdict

from isp_diagnostic.diagnostics.routes.analysis import analyze_route
from isp_diagnostic.diagnostics.routes.models import AddressFamily, TracerouteResult
from isp_diagnostic.diagnostics.routes.parser import (
    parse_macos_traceroute,
    parse_windows_tracert,
)
from isp_diagnostic.domain.models.diagnostic import Measurement, TestResult, utc_now
from isp_diagnostic.domain.models.enums import PlatformType, TestStatus
from isp_diagnostic.domain.models.environment import EnvironmentInfo
from isp_diagnostic.domain.protocols import (
    CancellationToken,
    PlatformAdapter,
    ProcessRunnerProtocol,
)


class TracerouteTest:
    """Executes native traceroute/tracert via SafeProcessRunner and parses hops."""

    test_type: str = "traceroute"

    def __init__(
        self,
        *,
        destination: str,
        adapter: PlatformAdapter,
        runner: ProcessRunnerProtocol,
        max_hops: int = 20,
        probes_per_hop: int = 3,
        per_probe_timeout_seconds: float = 3.0,
        overall_timeout_seconds: float = 45.0,
    ) -> None:
        self._destination = destination
        self._adapter = adapter
        self._runner = runner
        self._max_hops = max_hops
        self._probes_per_hop = probes_per_hop
        self._per_probe_timeout_seconds = per_probe_timeout_seconds
        self._overall_timeout_seconds = overall_timeout_seconds

    def execute(
        self,
        *,
        run_id: str,
        environment: EnvironmentInfo,
        cancel_token: CancellationToken | None = None,
    ) -> TestResult:
        """Run traceroute and return a normalized TestResult with raw output preserved."""
        started_at = utc_now()
        t0 = time.monotonic()
        test_id = f"trace-{uuid.uuid4().hex[:8]}"

        if cancel_token is not None and cancel_token.is_cancelled():
            return TestResult(
                test_id=test_id,
                run_id=run_id,
                test_type=self.test_type,
                status=TestStatus.CANCELLED,
                started_at=started_at,
                finished_at=utc_now(),
                duration_ms=0.0,
                target=self._destination,
            )

        if environment.platform not in {PlatformType.MACOS, PlatformType.WINDOWS}:
            return TestResult(
                test_id=test_id,
                run_id=run_id,
                test_type=self.test_type,
                status=TestStatus.UNSUPPORTED,
                started_at=started_at,
                finished_at=utc_now(),
                duration_ms=(time.monotonic() - t0) * 1000.0,
                target=self._destination,
                error_code="unsupported_platform",
                error_message=f"Traceroute is not supported on {environment.platform.value}.",
            )

        try:
            cmd = self._adapter.build_traceroute_command(
                self._destination,
                max_hops=self._max_hops,
                timeout_seconds=self._per_probe_timeout_seconds,
                probes_per_hop=self._probes_per_hop,
            )
        except ValueError as exc:
            return TestResult(
                test_id=test_id,
                run_id=run_id,
                test_type=self.test_type,
                status=TestStatus.FAILED,
                started_at=started_at,
                finished_at=utc_now(),
                duration_ms=(time.monotonic() - t0) * 1000.0,
                target=self._destination,
                error_code="invalid_destination",
                error_message=str(exc),
            )

        proc_res = self._runner.run(
            cmd,
            timeout_seconds=self._overall_timeout_seconds,
            cancel_token=cancel_token,
        )
        duration_ms = (time.monotonic() - t0) * 1000.0
        raw_combined = proc_res.stdout
        if proc_res.stderr.strip():
            raw_combined = f"{proc_res.stdout}\n[stderr]\n{proc_res.stderr}".strip()

        if proc_res.cancelled:
            return TestResult(
                test_id=test_id,
                run_id=run_id,
                test_type=self.test_type,
                status=TestStatus.CANCELLED,
                started_at=started_at,
                finished_at=utc_now(),
                duration_ms=duration_ms,
                target=self._destination,
                raw_output=raw_combined or None,
                tool_name=cmd[0],
            )

        if proc_res.error_message is not None:
            return TestResult(
                test_id=test_id,
                run_id=run_id,
                test_type=self.test_type,
                status=TestStatus.UNSUPPORTED,
                started_at=started_at,
                finished_at=utc_now(),
                duration_ms=duration_ms,
                target=self._destination,
                raw_output=raw_combined or None,
                error_code="command_unavailable",
                error_message=proc_res.error_message,
                tool_name=cmd[0],
            )

        if environment.platform == PlatformType.WINDOWS:
            resolved_ip, family, hops, parse_warnings = parse_windows_tracert(
                proc_res.stdout,
                destination=self._destination,
                probes_per_hop=self._probes_per_hop,
            )
        else:
            resolved_ip, family, hops, parse_warnings = parse_macos_traceroute(
                proc_res.stdout,
                destination=self._destination,
                probes_per_hop=self._probes_per_hop,
            )

        analysis = analyze_route(
            hops,
            destination=self._destination,
            resolved_ip=resolved_ip,
            max_hops=self._max_hops,
            timed_out=proc_res.timed_out,
            truncated=proc_res.truncated,
        )

        warnings = list(parse_warnings)
        if proc_res.exit_code not in (0, None):
            warnings.append(f"Traceroute exited with non-zero code {proc_res.exit_code}.")

        if not hops:
            status = (
                TestStatus.FAILED
                if proc_res.exit_code not in (0, None)
                else TestStatus.INCONCLUSIVE
            )
        elif (
            proc_res.timed_out or proc_res.truncated or not analysis.destination_reached or warnings
        ):
            status = TestStatus.WARNING
        else:
            status = TestStatus.SUCCESS

        route_result = TracerouteResult(
            destination=self._destination,
            resolved_ip=resolved_ip,
            address_family=family if hops or resolved_ip else AddressFamily.UNKNOWN,
            hops=tuple(hops),
            max_hops=self._max_hops,
            probes_per_hop=self._probes_per_hop,
            duration_ms=duration_ms,
            status=status,
            raw_stdout=proc_res.stdout,
            raw_stderr=proc_res.stderr,
            truncated=proc_res.truncated,
            timed_out=proc_res.timed_out,
            cancelled=proc_res.cancelled,
            warnings=tuple(warnings),
            analysis=analysis,
        )

        measurements = [
            Measurement(
                name="traceroute_hop_count",
                value=len(hops),
                unit="hops",
                sample_count=1,
                method=cmd[0],
            )
        ]

        return TestResult(
            test_id=test_id,
            run_id=run_id,
            test_type=self.test_type,
            status=status,
            started_at=started_at,
            finished_at=utc_now(),
            duration_ms=duration_ms,
            target=self._destination,
            parameters={
                "max_hops": self._max_hops,
                "probes_per_hop": self._probes_per_hop,
                "per_probe_timeout_seconds": self._per_probe_timeout_seconds,
                "overall_timeout_seconds": self._overall_timeout_seconds,
            },
            measurements=measurements,
            normalized_data=asdict(route_result),
            raw_output=raw_combined or None,
            tool_name=cmd[0],
            limitations=list(analysis.limitations),
        )
