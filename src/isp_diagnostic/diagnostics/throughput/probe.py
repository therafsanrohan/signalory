"""Consent-gated throughput diagnostic test."""

import time
import uuid
from dataclasses import asdict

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
from isp_diagnostic.domain.protocols import CancellationToken


class ThroughputTest:
    """Runs consent-gated, bounded download and upload throughput measurements."""

    test_type: str = "throughput"

    def __init__(
        self,
        *,
        consent_flags: ConsentFlags,
        limits: ThroughputLimits | None = None,
        provider: ThroughputProvider | None = None,
    ) -> None:
        self._consent_flags = consent_flags
        self._limits = limits if limits is not None else ThroughputLimits()
        self._provider: ThroughputProvider = (
            provider if provider is not None else CloudflareThroughputProvider()
        )

    def execute(
        self,
        *,
        run_id: str,
        environment: EnvironmentInfo,
        cancel_token: CancellationToken | None = None,
    ) -> TestResult:
        """Execute download and upload throughput tests if user consent is granted."""
        del environment
        started_at = utc_now()
        t0 = time.monotonic()
        test_id = f"tp-{uuid.uuid4().hex[:8]}"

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

        if not self._consent_flags.throughput_test:
            return TestResult(
                test_id=test_id,
                run_id=run_id,
                test_type=self.test_type,
                status=TestStatus.SKIPPED,
                started_at=started_at,
                finished_at=utc_now(),
                duration_ms=(time.monotonic() - t0) * 1000.0,
                error_code="consent_not_granted",
                error_message="User consent not granted for throughput testing.",
                limitations=[
                    "Throughput testing requires explicit user consent because it "
                    "consumes bandwidth and exposes the public IP to the provider."
                ],
            )

        dl = self._provider.measure_download(limits=self._limits, cancel_token=cancel_token)
        if dl.status == TestStatus.CANCELLED:
            return TestResult(
                test_id=test_id,
                run_id=run_id,
                test_type=self.test_type,
                status=TestStatus.CANCELLED,
                started_at=started_at,
                finished_at=utc_now(),
                duration_ms=(time.monotonic() - t0) * 1000.0,
                normalized_data={"download": asdict(dl), "upload": None},
                tool_name=self._provider.provider_name,
            )

        ul = self._provider.measure_upload(limits=self._limits, cancel_token=cancel_token)
        if ul.status == TestStatus.CANCELLED:
            return TestResult(
                test_id=test_id,
                run_id=run_id,
                test_type=self.test_type,
                status=TestStatus.CANCELLED,
                started_at=started_at,
                finished_at=utc_now(),
                duration_ms=(time.monotonic() - t0) * 1000.0,
                normalized_data={"download": asdict(dl), "upload": asdict(ul)},
                tool_name=self._provider.provider_name,
            )

        measurements: list[Measurement] = []
        if dl.mbps is not None:
            measurements.append(
                Measurement(
                    name="download_throughput",
                    value=dl.mbps,
                    unit="Mbps",
                    sample_count=1,
                    method=f"{self._provider.provider_name}_http_get",
                )
            )
        if ul.mbps is not None:
            measurements.append(
                Measurement(
                    name="upload_throughput",
                    value=ul.mbps,
                    unit="Mbps",
                    sample_count=1,
                    method=f"{self._provider.provider_name}_http_post",
                )
            )

        if dl.status == TestStatus.FAILED and ul.status == TestStatus.FAILED:
            overall = TestStatus.FAILED
        elif (
            dl.status in {TestStatus.FAILED, TestStatus.WARNING}
            or ul.status in {TestStatus.FAILED, TestStatus.WARNING}
            or dl.partial
            or ul.partial
        ):
            overall = TestStatus.WARNING
        else:
            overall = TestStatus.SUCCESS

        return TestResult(
            test_id=test_id,
            run_id=run_id,
            test_type=self.test_type,
            status=overall,
            started_at=started_at,
            finished_at=utc_now(),
            duration_ms=(time.monotonic() - t0) * 1000.0,
            target=self._provider.provider_name,
            parameters=asdict(self._limits),
            measurements=measurements,
            normalized_data={"download": asdict(dl), "upload": asdict(ul)},
            tool_name=self._provider.provider_name,
            limitations=[
                "Throughput measurements reflect conditions during the test window "
                "using a single-stream HTTPS provider and do not guarantee maximum ISP plan speed."
            ],
        )
