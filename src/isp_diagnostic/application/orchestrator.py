"""Application-level DiagnosticOrchestrator (GUI-independent)."""

import logging
import time
import uuid
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import datetime

from isp_diagnostic import __version__
from isp_diagnostic.app.config import AppSettings
from isp_diagnostic.application.findings import FindingRecord, FindingsEngine
from isp_diagnostic.diagnostics.bufferbloat import BufferbloatTest
from isp_diagnostic.diagnostics.connectivity import InternetConnectivityTest
from isp_diagnostic.diagnostics.dns import DnsComparisonTest
from isp_diagnostic.diagnostics.gateway import GatewayReachabilityTest
from isp_diagnostic.diagnostics.isp import IspAndCgnatTest, WanIpEvidence
from isp_diagnostic.diagnostics.routes import TracerouteTest
from isp_diagnostic.diagnostics.throughput import ThroughputLimits, ThroughputTest
from isp_diagnostic.domain.models.diagnostic import ConsentFlags, TestResult, utc_now
from isp_diagnostic.domain.models.enums import DiagnosticMode, RunStatus, TestStatus
from isp_diagnostic.domain.models.environment import EnvironmentInfo, NetworkDiscoveryResult
from isp_diagnostic.domain.protocols import (
    CancellationToken,
    DiagnosticTest,
    PlatformAdapter,
    ProcessRunnerProtocol,
)
from isp_diagnostic.infrastructure.process import SafeProcessRunner
from isp_diagnostic.platforms.base.detector import collect_environment_info, get_platform_adapter

EXECUTION_ORDER: tuple[str, ...] = (
    "network_discovery",
    "gateway_reachability",
    "internet_connectivity",
    "dns_comparison",
    "traceroute",
    "isp_and_cgnat",
    "throughput",
    "bufferbloat",
)

QUICK_MODE_TESTS: frozenset[str] = frozenset(
    {
        "network_discovery",
        "gateway_reachability",
        "internet_connectivity",
        "dns_comparison",
        "isp_and_cgnat",
    }
)


@dataclass(frozen=True)
class ProgressEvent:
    """Typed progress update emitted during a diagnostic session."""

    diagnostic_id: str
    status: TestStatus
    progress_percent: float
    stage: str
    timestamp: datetime
    warning: str | None = None
    completed_tests: int = 0
    total_tests: int = 0
    elapsed_seconds: float = 0.0
    is_running: bool = False


@dataclass(frozen=True)
class DiagnosticSessionResult:
    """Complete typed result of an orchestrated diagnostic session."""

    session_id: str
    mode: DiagnosticMode
    started_at: datetime
    finished_at: datetime
    duration_ms: float
    overall_status: RunStatus
    environment: EnvironmentInfo
    discovery: NetworkDiscoveryResult | None
    results: dict[str, TestResult]
    findings: tuple[FindingRecord, ...]
    warnings: tuple[str, ...]
    skipped: dict[str, str]
    cancelled: bool
    app_version: str = __version__


ProgressCallback = Callable[[ProgressEvent], None]


class DiagnosticOrchestrator:
    """Coordinates diagnostic modules in a safe, deterministic order."""

    def __init__(
        self,
        *,
        settings: AppSettings | None = None,
        adapter: PlatformAdapter | None = None,
        runner: ProcessRunnerProtocol | None = None,
        findings_engine: FindingsEngine | None = None,
    ) -> None:
        self._settings = settings if settings is not None else AppSettings()
        self._adapter = adapter
        self._runner: ProcessRunnerProtocol = runner if runner is not None else SafeProcessRunner()
        self._findings_engine = findings_engine if findings_engine is not None else FindingsEngine()

    def run_session(
        self,
        *,
        mode: DiagnosticMode = DiagnosticMode.QUICK,
        consent_flags: ConsentFlags | None = None,
        selected_tests: Sequence[str] | None = None,
        wan_evidence: WanIpEvidence | None = None,
        cancel_token: CancellationToken | None = None,
        on_progress: ProgressCallback | None = None,
        environment: EnvironmentInfo | None = None,
    ) -> DiagnosticSessionResult:
        """Execute a diagnostic session without blocking or persisting state."""
        session_id = f"sess-{uuid.uuid4().hex[:12]}"
        started_at = utc_now()
        t0 = time.monotonic()
        consent = consent_flags if consent_flags is not None else ConsentFlags()

        env = environment if environment is not None else collect_environment_info()
        adapter = self._adapter if self._adapter is not None else get_platform_adapter(env.platform)

        if selected_tests is not None:
            requested = set(selected_tests)
        elif mode == DiagnosticMode.QUICK:
            requested = set(QUICK_MODE_TESTS)
        else:
            requested = set(EXECUTION_ORDER)

        plan = [name for name in EXECUTION_ORDER if name in requested]
        total_steps = max(1, len(plan))
        logger = logging.getLogger("isp_diagnostic")
        logger.info(
            "Orchestrator starting session %s (mode=%s, plan=%s)",
            session_id,
            mode.value,
            ",".join(plan),
        )

        results: dict[str, TestResult] = {}
        skipped: dict[str, str] = {}
        warnings: list[str] = []
        discovery: NetworkDiscoveryResult | None = None
        cancelled = False

        def _emit(
            diag_id: str,
            status: TestStatus,
            completed: int,
            stage: str,
            warn: str | None = None,
            *,
            is_running: bool = False,
        ) -> None:
            if on_progress is not None:
                on_progress(
                    ProgressEvent(
                        diagnostic_id=diag_id,
                        status=status,
                        progress_percent=round((completed / total_steps) * 100.0, 1),
                        stage=stage,
                        timestamp=utc_now(),
                        warning=warn,
                        completed_tests=completed,
                        total_tests=total_steps,
                        elapsed_seconds=round(time.monotonic() - t0, 1),
                        is_running=is_running,
                    )
                )

        for idx, diag_id in enumerate(plan, start=1):
            if cancel_token is not None and cancel_token.is_cancelled():
                cancelled = True
                skipped[diag_id] = "Cancelled before execution."
                _emit(diag_id, TestStatus.CANCELLED, idx, f"Cancelled: {diag_id}")
                continue

            _emit(
                diag_id,
                TestStatus.INCONCLUSIVE,
                idx - 1,
                f"Running {diag_id}...",
                is_running=True,
            )

            if diag_id == "network_discovery":
                try:
                    discovery = adapter.discover_network(cancel_token=cancel_token)
                    if discovery.status == TestStatus.CANCELLED:
                        cancelled = True
                    _emit(diag_id, discovery.status, idx, "Network discovery complete")
                except Exception as exc:
                    warnings.append(f"network_discovery failed: {exc}")
                    _emit(diag_id, TestStatus.FAILED, idx, "Network discovery failed", str(exc))
                continue

            test_obj: DiagnosticTest | None = None
            if diag_id == "gateway_reachability":
                if discovery is None:
                    discovery = NetworkDiscoveryResult(status=TestStatus.INCONCLUSIVE)
                test_obj = GatewayReachabilityTest(
                    discovery=discovery,
                    adapter=adapter,
                    runner=self._runner,
                    probe_count=5,
                    timeout_seconds=self._settings.ping_timeout_seconds,
                )
            elif diag_id == "internet_connectivity":
                test_obj = InternetConnectivityTest(
                    targets=self._settings.latency_targets,
                    adapter=adapter,
                    runner=self._runner,
                    probe_count=self._settings.ping_count,
                    timeout_seconds=self._settings.ping_timeout_seconds,
                )
            elif diag_id == "dns_comparison":
                test_obj = DnsComparisonTest(
                    domains=self._settings.dns_test_domains,
                    timeout_seconds=self._settings.http_timeout_seconds,
                )
            elif diag_id == "traceroute":
                test_obj = TracerouteTest(
                    destination=self._settings.latency_targets[0],
                    adapter=adapter,
                    runner=self._runner,
                    max_hops=self._settings.traceroute_max_hops,
                    probes_per_hop=self._settings.traceroute_probes_per_hop,
                    per_probe_timeout_seconds=self._settings.traceroute_timeout_seconds,
                )
            elif diag_id == "isp_and_cgnat":
                test_obj = IspAndCgnatTest(
                    consent_flags=consent,
                    wan_evidence=wan_evidence,
                )
            elif diag_id == "throughput":
                test_obj = ThroughputTest(
                    consent_flags=consent,
                    limits=ThroughputLimits(),
                )
            elif diag_id == "bufferbloat":
                test_obj = BufferbloatTest(
                    consent_flags=consent,
                    latency_target=self._settings.latency_targets[0],
                    adapter=adapter,
                    runner=self._runner,
                )

            if test_obj is None:
                continue

            try:
                res = test_obj.execute(
                    run_id=session_id,
                    environment=env,
                    cancel_token=cancel_token,
                )
            except Exception as exc:
                res = TestResult(
                    test_id=f"err-{uuid.uuid4().hex[:8]}",
                    run_id=session_id,
                    test_type=diag_id,
                    status=TestStatus.FAILED,
                    error_code="unexpected_exception",
                    error_message=str(exc),
                )
                warnings.append(f"{diag_id} raised an unexpected error: {exc}")

            results[diag_id] = res
            if res.status == TestStatus.CANCELLED:
                cancelled = True
                stage_text = f"Cancelled {diag_id}"
            elif res.status == TestStatus.SKIPPED:
                skipped[diag_id] = res.error_message or "Skipped."
                stage_text = f"Skipped {diag_id}"
            elif res.status == TestStatus.FAILED:
                stage_text = f"Failed {diag_id}"
            else:
                stage_text = f"Completed {diag_id}"

            _emit(diag_id, res.status, idx, stage_text, res.error_message)

        findings = self._findings_engine.analyze(results=results, discovery=discovery)
        overall_status = _compute_overall_status(results, cancelled=cancelled)
        logger.info(
            "Orchestrator finished session %s (status=%s, results=%d, findings=%d, warnings=%d)",
            session_id,
            overall_status.value,
            len(results),
            len(findings),
            len(warnings),
        )

        return DiagnosticSessionResult(
            session_id=session_id,
            mode=mode,
            started_at=started_at,
            finished_at=utc_now(),
            duration_ms=(time.monotonic() - t0) * 1000.0,
            overall_status=overall_status,
            environment=env,
            discovery=discovery,
            results=results,
            findings=findings,
            warnings=tuple(warnings),
            skipped=skipped,
            cancelled=cancelled,
        )


def _compute_overall_status(
    results: dict[str, TestResult],
    *,
    cancelled: bool,
) -> RunStatus:
    if cancelled:
        return RunStatus.CANCELLED
    if not results:
        return RunStatus.PARTIAL
    statuses = {r.status for r in results.values()}
    if statuses == {TestStatus.FAILED}:
        return RunStatus.FAILED
    if TestStatus.FAILED in statuses:
        return RunStatus.PARTIAL
    if TestStatus.WARNING in statuses or TestStatus.INCONCLUSIVE in statuses:
        return RunStatus.COMPLETED_WITH_WARNINGS
    return RunStatus.COMPLETED
