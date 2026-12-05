"""Gateway reachability and latency diagnostic module."""

import time
import uuid
from dataclasses import asdict
from typing import Any

from isp_diagnostic.diagnostics.connectivity.metrics import summarize_rtt_samples
from isp_diagnostic.diagnostics.connectivity.ping_parser import parse_ping_output
from isp_diagnostic.domain.models.diagnostic import Measurement, TestResult, utc_now
from isp_diagnostic.domain.models.enums import TestStatus
from isp_diagnostic.domain.models.environment import EnvironmentInfo, NetworkDiscoveryResult
from isp_diagnostic.domain.protocols import (
    CancellationToken,
    PlatformAdapter,
    ProcessRunnerProtocol,
)
from isp_diagnostic.platforms.base.capabilities import is_ipv6_target


class GatewayReachabilityTest:
    """Probes the discovered default gateway(s) without hardcoded assumptions."""

    test_type: str = "gateway_reachability"

    def __init__(
        self,
        *,
        discovery: NetworkDiscoveryResult,
        adapter: PlatformAdapter,
        runner: ProcessRunnerProtocol,
        probe_count: int = 5,
        timeout_seconds: float = 2.0,
        min_jitter_samples: int = 4,
    ) -> None:
        self._discovery = discovery
        self._adapter = adapter
        self._runner = runner
        self._probe_count = probe_count
        self._timeout_seconds = timeout_seconds
        self._min_jitter_samples = min_jitter_samples

    def execute(
        self,
        *,
        run_id: str,
        environment: EnvironmentInfo,
        cancel_token: CancellationToken | None = None,
    ) -> TestResult:
        """Execute gateway reachability probes for discovered IPv4/IPv6 gateways."""
        del environment
        started_at = utc_now()
        t0 = time.monotonic()
        test_id = f"gw-{uuid.uuid4().hex[:8]}"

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

        targets: list[tuple[str, str]] = []
        if self._discovery.default_gateway_ipv4:
            targets.append(("ipv4", self._discovery.default_gateway_ipv4))
        if self._discovery.default_gateway_ipv6:
            targets.append(("ipv6", self._discovery.default_gateway_ipv6))

        if not targets:
            return TestResult(
                test_id=test_id,
                run_id=run_id,
                test_type=self.test_type,
                status=TestStatus.INCONCLUSIVE,
                started_at=started_at,
                finished_at=utc_now(),
                duration_ms=(time.monotonic() - t0) * 1000.0,
                error_code="missing_gateway",
                error_message="No default gateway was discovered on active interfaces.",
                limitations=[
                    "Gateway reachability cannot be tested without a discovered default gateway.",
                ],
            )

        per_family: dict[str, dict[str, Any]] = {}
        measurements: list[Measurement] = []
        raw_sections: list[str] = []
        limitations: list[str] = [
            "A missing gateway ICMP reply does not prove the router is faulty; "
            "some routers rate-limit or filter ICMP echo requests.",
        ]

        any_supported = False
        any_received = False
        any_partial_loss = False
        all_timed_out = True

        # Overall process timeout allows all probes + brief overhead.
        cmd_timeout = max(5.0, self._probe_count * self._timeout_seconds + 3.0)

        for family, gw in targets:
            if cancel_token is not None and cancel_token.is_cancelled():
                return TestResult(
                    test_id=test_id,
                    run_id=run_id,
                    test_type=self.test_type,
                    status=TestStatus.CANCELLED,
                    started_at=started_at,
                    finished_at=utc_now(),
                    duration_ms=(time.monotonic() - t0) * 1000.0,
                    target=targets[0][1],
                    raw_output="\n\n".join(raw_sections) if raw_sections else None,
                )

            try:
                cmd = self._adapter.build_ping_command(
                    gw,
                    count=self._probe_count,
                    timeout_seconds=self._timeout_seconds,
                )
            except ValueError as exc:
                per_family[family] = {"gateway": gw, "status": "failed", "error": str(exc)}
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
                    target=targets[0][1],
                    raw_output="\n\n".join(raw_sections) if raw_sections else None,
                )

            raw_text = proc_res.stdout or proc_res.stderr
            raw_sections.append(f"[{family}:{gw}] $ {' '.join(cmd)}\n{raw_text}".strip())

            if proc_res.error_message is not None:
                per_family[family] = {
                    "gateway": gw,
                    "status": TestStatus.UNSUPPORTED.value,
                    "error": proc_res.error_message,
                }
                continue

            any_supported = True
            parsed = parse_ping_output(proc_res.stdout)
            sent_count = parsed.sent if parsed.sent is not None else self._probe_count
            summary = summarize_rtt_samples(
                sent_count,
                parsed.rtts_ms,
                min_jitter_samples=self._min_jitter_samples,
            )
            if parsed.sub_ms_estimated:
                limitations.append(
                    f"Gateway ({gw}) reported sub-millisecond '<1ms' RTT; "
                    "0.5 ms was used as a bounded estimate."
                )

            if summary.received > 0:
                any_received = True
            if 0 < summary.received < summary.sent:
                any_partial_loss = True
            if not proc_res.timed_out:
                all_timed_out = False

            per_family[family] = {
                "gateway": gw,
                "ipv6": is_ipv6_target(gw),
                "timed_out_process": proc_res.timed_out,
                **asdict(summary),
            }

            measurements.append(
                Measurement(
                    name=f"gateway_{family}_probe_loss",
                    value=round(summary.loss_percent, 2),
                    unit="%",
                    sample_count=summary.sent,
                    method="icmp_probe_response_loss",
                )
            )
            if summary.median_ms is not None:
                measurements.append(
                    Measurement(
                        name=f"gateway_{family}_rtt",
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
                        name=f"gateway_{family}_jitter",
                        value=round(summary.jitter_ms, 3),
                        unit="ms",
                        sample_count=summary.jitter_sample_count,
                        method=summary.jitter_method,
                    )
                )

        if not any_supported:
            status = TestStatus.UNSUPPORTED
        elif not any_received:
            status = TestStatus.INCONCLUSIVE
            if all_timed_out:
                limitations.append("Gateway ping command timed out before completing.")
        elif any_partial_loss:
            status = TestStatus.WARNING
        else:
            status = TestStatus.SUCCESS

        return TestResult(
            test_id=test_id,
            run_id=run_id,
            test_type=self.test_type,
            status=status,
            started_at=started_at,
            finished_at=utc_now(),
            duration_ms=(time.monotonic() - t0) * 1000.0,
            target=targets[0][1],
            parameters={
                "probe_count": self._probe_count,
                "timeout_seconds": self._timeout_seconds,
                "gateways": [gw for _, gw in targets],
            },
            measurements=measurements,
            normalized_data={"gateways": per_family},
            raw_output="\n\n".join(raw_sections) if raw_sections else None,
            tool_name="ping",
            limitations=limitations,
        )
