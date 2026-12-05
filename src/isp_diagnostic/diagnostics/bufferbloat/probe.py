"""Sequential 3-phase bufferbloat diagnostic test (idle, download load, upload load)."""

import time
import uuid
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict

from isp_diagnostic.diagnostics.bufferbloat.analysis import analyze_bufferbloat
from isp_diagnostic.diagnostics.bufferbloat.models import (
    BufferbloatClassification,
    PhaseLatencyResult,
)
from isp_diagnostic.diagnostics.connectivity.metrics import summarize_rtt_samples
from isp_diagnostic.diagnostics.connectivity.ping_parser import parse_ping_output
from isp_diagnostic.diagnostics.throughput.models import ThroughputLimits
from isp_diagnostic.diagnostics.throughput.provider import (
    CloudflareThroughputProvider,
    ThroughputProvider,
)
from isp_diagnostic.domain.models.diagnostic import (
    ConsentFlags,
    Measurement,
    TestResult,
    utc_now,
)
from isp_diagnostic.domain.models.enums import TestStatus
from isp_diagnostic.domain.models.environment import EnvironmentInfo
from isp_diagnostic.domain.protocols import (
    CancellationToken,
    PlatformAdapter,
    ProcessRunnerProtocol,
)

LatencySamplerFn = Callable[..., tuple[float, ...]]


def _default_ping_sampler(
    *,
    target: str,
    count: int,
    timeout_seconds: float,
    adapter: PlatformAdapter,
    runner: ProcessRunnerProtocol,
    cancel_token: CancellationToken | None,
) -> tuple[float, ...]:
    cmd = adapter.build_ping_command(target, count=count, timeout_seconds=timeout_seconds)
    res = runner.run(
        cmd,
        timeout_seconds=max(5.0, count * timeout_seconds + 3.0),
        cancel_token=cancel_token,
    )
    if res.cancelled or res.error_message is not None:
        return ()
    return parse_ping_output(res.stdout).rtts_ms


def _build_phase_result(
    *,
    phase: str,
    target: str,
    rtts_ms: tuple[float, ...],
    bytes_transferred: int = 0,
    load_duration_seconds: float = 0.0,
    error_message: str | None = None,
) -> PhaseLatencyResult:
    valid_rtts = tuple(r for r in rtts_ms if r >= 0.0)
    if not valid_rtts:
        return PhaseLatencyResult(
            phase=phase,
            target=target,
            rtts_ms=(),
            valid_sample_count=0,
            median_ms=None,
            p95_ms=None,
            jitter_ms=None,
            bytes_transferred=bytes_transferred,
            load_duration_seconds=load_duration_seconds,
            error_message=error_message,
        )
    summary = summarize_rtt_samples(len(valid_rtts), valid_rtts)
    return PhaseLatencyResult(
        phase=phase,
        target=target,
        rtts_ms=valid_rtts,
        valid_sample_count=summary.received,
        median_ms=round(summary.median_ms, 3) if summary.median_ms is not None else None,
        p95_ms=round(summary.p95_ms, 3) if summary.p95_ms is not None else None,
        jitter_ms=round(summary.jitter_ms, 3) if summary.jitter_ms is not None else None,
        bytes_transferred=bytes_transferred,
        load_duration_seconds=load_duration_seconds,
        error_message=error_message,
    )


class BufferbloatTest:
    """Measures idle, download-load, and upload-load latency sequentially."""

    test_type: str = "bufferbloat"

    def __init__(
        self,
        *,
        consent_flags: ConsentFlags,
        latency_target: str = "1.1.1.1",
        target_type: str = "external_icmp",
        adapter: PlatformAdapter,
        runner: ProcessRunnerProtocol,
        provider: ThroughputProvider | None = None,
        limits: ThroughputLimits | None = None,
        probes_per_phase: int = 5,
        probe_timeout_seconds: float = 2.0,
        recovery_interval_seconds: float = 0.5,
        min_samples_per_phase: int = 3,
        latency_sampler: LatencySamplerFn | None = None,
    ) -> None:
        self._consent_flags = consent_flags
        self._latency_target = latency_target
        self._target_type = target_type
        self._adapter = adapter
        self._runner = runner
        self._provider: ThroughputProvider = (
            provider if provider is not None else CloudflareThroughputProvider()
        )
        self._limits = limits if limits is not None else ThroughputLimits()
        self._probes_per_phase = probes_per_phase
        self._probe_timeout_seconds = probe_timeout_seconds
        self._recovery_interval_seconds = max(0.0, recovery_interval_seconds)
        self._min_samples_per_phase = min_samples_per_phase
        self._latency_sampler = latency_sampler

    def _sample_latency(self, cancel_token: CancellationToken | None) -> tuple[float, ...]:
        if self._latency_sampler is not None:
            return self._latency_sampler(
                target=self._latency_target,
                count=self._probes_per_phase,
                timeout_seconds=self._probe_timeout_seconds,
                cancel_token=cancel_token,
            )
        return _default_ping_sampler(
            target=self._latency_target,
            count=self._probes_per_phase,
            timeout_seconds=self._probe_timeout_seconds,
            adapter=self._adapter,
            runner=self._runner,
            cancel_token=cancel_token,
        )

    def _wait_recovery(self, cancel_token: CancellationToken | None) -> bool:
        """Wait for recovery interval; return False if cancelled during wait."""
        if self._recovery_interval_seconds <= 0:
            return not (cancel_token is not None and cancel_token.is_cancelled())
        deadline = time.monotonic() + self._recovery_interval_seconds
        while time.monotonic() < deadline:
            if cancel_token is not None and cancel_token.is_cancelled():
                return False
            time.sleep(min(0.05, max(0.0, deadline - time.monotonic())))
        return True

    def execute(
        self,
        *,
        run_id: str,
        environment: EnvironmentInfo,
        cancel_token: CancellationToken | None = None,
    ) -> TestResult:
        """Execute sequential idle, download-load, and upload-load latency phases."""
        del environment
        started_at = utc_now()
        t0 = time.monotonic()
        test_id = f"bb-{uuid.uuid4().hex[:8]}"

        if cancel_token is not None and cancel_token.is_cancelled():
            return TestResult(
                test_id=test_id,
                run_id=run_id,
                test_type=self.test_type,
                status=TestStatus.CANCELLED,
                started_at=started_at,
                finished_at=utc_now(),
                duration_ms=0.0,
                target=self._latency_target,
            )

        if not self._consent_flags.throughput_test:
            return TestResult(
                test_id=test_id,
                run_id=run_id,
                test_type=self.test_type,
                status=TestStatus.SKIPPED,
                started_at=started_at,
                finished_at=utc_now(),
                duration_ms=(time.monotonic() - t0) * 1000.0,
                target=self._latency_target,
                error_code="consent_not_granted",
                error_message="User consent not granted for loaded latency (bufferbloat) test.",
            )

        # Phase A: Idle baseline
        idle_rtts = self._sample_latency(cancel_token)
        if cancel_token is not None and cancel_token.is_cancelled():
            return TestResult(
                test_id=test_id,
                run_id=run_id,
                test_type=self.test_type,
                status=TestStatus.CANCELLED,
                started_at=started_at,
                finished_at=utc_now(),
                duration_ms=(time.monotonic() - t0) * 1000.0,
                target=self._latency_target,
            )
        idle_phase = _build_phase_result(
            phase="idle", target=self._latency_target, rtts_ms=idle_rtts
        )

        # Phase B: Download load + concurrent latency sampling
        with ThreadPoolExecutor(max_workers=2) as pool:
            dl_future = pool.submit(
                self._provider.measure_download,
                limits=self._limits,
                cancel_token=cancel_token,
            )
            dl_rtts_future = pool.submit(self._sample_latency, cancel_token)
            dl_transfer = dl_future.result()
            dl_rtts = dl_rtts_future.result()

        if cancel_token is not None and cancel_token.is_cancelled():
            return TestResult(
                test_id=test_id,
                run_id=run_id,
                test_type=self.test_type,
                status=TestStatus.CANCELLED,
                started_at=started_at,
                finished_at=utc_now(),
                duration_ms=(time.monotonic() - t0) * 1000.0,
                target=self._latency_target,
            )
        dl_phase = _build_phase_result(
            phase="download_load",
            target=self._latency_target,
            rtts_ms=dl_rtts,
            bytes_transferred=dl_transfer.bytes_transferred,
            load_duration_seconds=dl_transfer.elapsed_seconds,
            error_message=dl_transfer.error_message,
        )

        # Recovery interval between download and upload load phases
        if not self._wait_recovery(cancel_token):
            return TestResult(
                test_id=test_id,
                run_id=run_id,
                test_type=self.test_type,
                status=TestStatus.CANCELLED,
                started_at=started_at,
                finished_at=utc_now(),
                duration_ms=(time.monotonic() - t0) * 1000.0,
                target=self._latency_target,
            )

        # Phase C: Upload load + concurrent latency sampling
        with ThreadPoolExecutor(max_workers=2) as pool:
            ul_future = pool.submit(
                self._provider.measure_upload,
                limits=self._limits,
                cancel_token=cancel_token,
            )
            ul_rtts_future = pool.submit(self._sample_latency, cancel_token)
            ul_transfer = ul_future.result()
            ul_rtts = ul_rtts_future.result()

        if cancel_token is not None and cancel_token.is_cancelled():
            return TestResult(
                test_id=test_id,
                run_id=run_id,
                test_type=self.test_type,
                status=TestStatus.CANCELLED,
                started_at=started_at,
                finished_at=utc_now(),
                duration_ms=(time.monotonic() - t0) * 1000.0,
                target=self._latency_target,
            )
        ul_phase = _build_phase_result(
            phase="upload_load",
            target=self._latency_target,
            rtts_ms=ul_rtts,
            bytes_transferred=ul_transfer.bytes_transferred,
            load_duration_seconds=ul_transfer.elapsed_seconds,
            error_message=ul_transfer.error_message,
        )

        bb_result = analyze_bufferbloat(
            target=self._latency_target,
            target_type=self._target_type,
            idle=idle_phase,
            download_load=dl_phase,
            upload_load=ul_phase,
            min_samples_per_phase=self._min_samples_per_phase,
        )

        measurements: list[Measurement] = []
        if idle_phase.median_ms is not None:
            measurements.append(
                Measurement(
                    name="bufferbloat_idle_median",
                    value=idle_phase.median_ms,
                    unit="ms",
                    sample_count=idle_phase.valid_sample_count,
                    method=self._target_type,
                )
            )
        if bb_result.download_increase_ms is not None:
            measurements.append(
                Measurement(
                    name="bufferbloat_download_increase",
                    value=bb_result.download_increase_ms,
                    unit="ms",
                    sample_count=dl_phase.valid_sample_count,
                    method=self._target_type,
                )
            )
        if bb_result.upload_increase_ms is not None:
            measurements.append(
                Measurement(
                    name="bufferbloat_upload_increase",
                    value=bb_result.upload_increase_ms,
                    unit="ms",
                    sample_count=ul_phase.valid_sample_count,
                    method=self._target_type,
                )
            )

        if bb_result.classification == BufferbloatClassification.INCONCLUSIVE:
            status = TestStatus.INCONCLUSIVE
        elif bb_result.classification in {
            BufferbloatClassification.HIGH,
            BufferbloatClassification.SEVERE,
        }:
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
            target=self._latency_target,
            parameters={
                "target": self._latency_target,
                "target_type": self._target_type,
                "probes_per_phase": self._probes_per_phase,
                "recovery_interval_seconds": self._recovery_interval_seconds,
            },
            measurements=measurements,
            normalized_data=asdict(bb_result),
            tool_name=self._provider.provider_name,
            limitations=list(bb_result.limitations),
        )
