"""Multi-target internet latency, probe-response loss, and jitter diagnostic module."""

import time
import uuid
from collections.abc import Callable, Sequence
from dataclasses import asdict
from typing import Any

from isp_diagnostic.diagnostics.connectivity.metrics import summarize_rtt_samples
from isp_diagnostic.diagnostics.connectivity.ping_parser import parse_ping_output
from isp_diagnostic.diagnostics.connectivity.tcp_probe import (
    TcpProbeResult,
    probe_tcp_reachability,
)
from isp_diagnostic.domain.models.diagnostic import Measurement, TestResult, utc_now
from isp_diagnostic.domain.models.enums import TestStatus
from isp_diagnostic.domain.models.environment import EnvironmentInfo
from isp_diagnostic.domain.protocols import (
    CancellationToken,
    PlatformAdapter,
    ProcessRunnerProtocol,
)

TcpProbeFn = Callable[..., TcpProbeResult]


class InternetConnectivityTest:
    """Measures multi-target ICMP latency, probe-response loss, jitter, and TCP reachability."""

    test_type: str = "internet_connectivity"

    def __init__(
        self,
        *,
        targets: Sequence[str],
        adapter: PlatformAdapter,
        runner: ProcessRunnerProtocol,
        probe_count: int = 10,
        timeout_seconds: float = 2.0,
        min_jitter_samples: int = 4,
        enable_tcp_crosscheck: bool = True,
        tcp_port: int = 443,
        tcp_probe_fn: TcpProbeFn = probe_tcp_reachability,
    ) -> None:
        if not targets:
            raise ValueError("At least one target must be configured.")
        self._targets = tuple(targets)
        self._adapter = adapter
        self._runner = runner
        self._probe_count = probe_count
        self._timeout_seconds = timeout_seconds
        self._min_jitter_samples = min_jitter_samples
        self._enable_tcp_crosscheck = enable_tcp_crosscheck
        self._tcp_port = tcp_port
        self._tcp_probe_fn = tcp_probe_fn

    def execute(
        self,
        *,
        run_id: str,
        environment: EnvironmentInfo,
        cancel_token: CancellationToken | None = None,
    ) -> TestResult:
        """Probe each configured target independently and aggregate without mixing targets."""
        del environment
        started_at = utc_now()
        t0 = time.monotonic()
        test_id = f"inet-{uuid.uuid4().hex[:8]}"

        if cancel_token is not None and cancel_token.is_cancelled():
            return TestResult(
                test_id=test_id,
                run_id=run_id,
                test_type=self.test_type,
                status=TestStatus.CANCELLED,
                started_at=started_at,
                finished_at=utc_now(),
                duration_ms=0.0,
            )

        target_records: dict[str, dict[str, Any]] = {}
        measurements: list[Measurement] = []
        raw_sections: list[str] = []
        limitations: list[str] = [
            "ICMP probe-response loss is not equivalent to definitive end-to-end "
            "application packet loss; some networks or endpoints deprioritize ICMP.",
            "Jitter is computed per target using Mean Absolute Difference (MAD) of "
            "consecutive valid RTT samples; timed-out probes are omitted.",
        ]
        if len(self._targets) < 2:
            limitations.append(
                "Only one target was configured; multi-target corroboration is recommended."
            )

        cmd_timeout = max(5.0, self._probe_count * self._timeout_seconds + 4.0)
        supported_count = 0
        icmp_any_received = 0
        icmp_all_clean = 0
        tcp_any_reachable = 0

        for target in self._targets:
            if cancel_token is not None and cancel_token.is_cancelled():
                return TestResult(
                    test_id=test_id,
                    run_id=run_id,
                    test_type=self.test_type,
                    status=TestStatus.CANCELLED,
                    started_at=started_at,
                    finished_at=utc_now(),
                    duration_ms=(time.monotonic() - t0) * 1000.0,
                    target=", ".join(self._targets),
                    raw_output="\n\n".join(raw_sections) if raw_sections else None,
                )

            try:
                cmd = self._adapter.build_ping_command(
                    target,
                    count=self._probe_count,
                    timeout_seconds=self._timeout_seconds,
                )
            except ValueError as exc:
                target_records[target] = {
                    "target": target,
                    "status": TestStatus.FAILED.value,
                    "error": str(exc),
                }
                continue

            proc_res = self._runner.run(
                cmd,
                timeout_seconds=cmd_timeout,
                cancel_token=cancel_token,
            )
            if proc_res.cancelled:
                return TestResult(
                    test_id=test_id,
                    run_id=run_id,
                    test_type=self.test_type,
                    status=TestStatus.CANCELLED,
                    started_at=started_at,
                    finished_at=utc_now(),
                    duration_ms=(time.monotonic() - t0) * 1000.0,
                    target=", ".join(self._targets),
                    raw_output="\n\n".join(raw_sections) if raw_sections else None,
                )

            raw_text = proc_res.stdout or proc_res.stderr
            raw_sections.append(f"[{target}] $ {' '.join(cmd)}\n{raw_text}".strip())

            tcp_res: TcpProbeResult | None = None
            if self._enable_tcp_crosscheck:
                tcp_res = self._tcp_probe_fn(
                    target,
                    port=self._tcp_port,
                    timeout_seconds=self._timeout_seconds,
                    cancel_token=cancel_token,
                )
                if tcp_res.reachable:
                    tcp_any_reachable += 1

            if proc_res.error_message is not None:
                target_records[target] = {
                    "target": target,
                    "status": TestStatus.UNSUPPORTED.value,
                    "error": proc_res.error_message,
                    "tcp_crosscheck": asdict(tcp_res) if tcp_res else None,
                }
                continue

            supported_count += 1
            parsed = parse_ping_output(proc_res.stdout)
            sent_count = parsed.sent if parsed.sent is not None else self._probe_count
            summary = summarize_rtt_samples(
                sent_count,
                parsed.rtts_ms,
                min_jitter_samples=self._min_jitter_samples,
            )

            if summary.received > 0:
                icmp_any_received += 1
            if summary.received == summary.sent and not proc_res.timed_out:
                icmp_all_clean += 1

            if summary.received > 0 and not summary.jitter_reliable:
                limitations.append(
                    f"Target {target}: only {summary.received} valid RTT samples collected; "
                    f"jitter estimate is unreliable below {self._min_jitter_samples} samples."
                )

            target_status = TestStatus.SUCCESS
            if summary.received == 0:
                target_status = (
                    TestStatus.WARNING
                    if (tcp_res is not None and tcp_res.reachable)
                    else TestStatus.FAILED
                )
            elif summary.loss_percent > 0 or proc_res.timed_out:
                target_status = TestStatus.WARNING

            target_records[target] = {
                "target": target,
                "status": target_status.value,
                "timed_out_process": proc_res.timed_out,
                "tcp_crosscheck": asdict(tcp_res) if tcp_res else None,
                **asdict(summary),
            }

            measurements.append(
                Measurement(
                    name=f"icmp_probe_loss:{target}",
                    value=round(summary.loss_percent, 2),
                    unit="%",
                    sample_count=summary.sent,
                    method="icmp_probe_response_loss",
                )
            )
            if summary.median_ms is not None:
                measurements.append(
                    Measurement(
                        name=f"icmp_rtt:{target}",
                        value=round(summary.median_ms, 3),
                        unit="ms",
                        sample_count=summary.received,
                        min_val=summary.min_ms,
                        median_val=summary.median_ms,
                        p95_val=summary.p95_ms,
                        max_val=summary.max_ms,
                        method="icmp_echo",
                    )
                )
            if summary.jitter_ms is not None:
                measurements.append(
                    Measurement(
                        name=f"icmp_jitter:{target}",
                        value=round(summary.jitter_ms, 3),
                        unit="ms",
                        sample_count=summary.jitter_sample_count,
                        method=summary.jitter_method,
                    )
                )
            if tcp_res is not None and tcp_res.latency_ms is not None:
                measurements.append(
                    Measurement(
                        name=f"tcp_handshake:{target}:{self._tcp_port}",
                        value=round(tcp_res.latency_ms, 3),
                        unit="ms",
                        sample_count=1,
                        method="tcp_connect",
                    )
                )

        total_targets = len(self._targets)
        if supported_count == 0 and tcp_any_reachable == 0:
            overall_status = TestStatus.UNSUPPORTED
        elif icmp_all_clean == total_targets:
            overall_status = TestStatus.SUCCESS
        elif icmp_any_received > 0 or tcp_any_reachable > 0:
            overall_status = TestStatus.WARNING
            if icmp_any_received == 0 and tcp_any_reachable > 0:
                limitations.append(
                    "No ICMP echo replies were received, but TCP/443 connections succeeded. "
                    "ICMP appears blocked or filtered rather than internet being offline."
                )
        elif not self._enable_tcp_crosscheck:
            overall_status = TestStatus.INCONCLUSIVE
        else:
            overall_status = TestStatus.FAILED

        return TestResult(
            test_id=test_id,
            run_id=run_id,
            test_type=self.test_type,
            status=overall_status,
            started_at=started_at,
            finished_at=utc_now(),
            duration_ms=(time.monotonic() - t0) * 1000.0,
            target=", ".join(self._targets),
            parameters={
                "targets": list(self._targets),
                "probe_count": self._probe_count,
                "timeout_seconds": self._timeout_seconds,
                "enable_tcp_crosscheck": self._enable_tcp_crosscheck,
                "tcp_port": self._tcp_port,
            },
            measurements=measurements,
            normalized_data={"targets": target_records},
            raw_output="\n\n".join(raw_sections) if raw_sections else None,
            tool_name="ping",
            limitations=limitations,
        )
