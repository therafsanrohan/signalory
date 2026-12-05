"""Consent-gated Public IP, ISP/ASN enrichment, and CGNAT diagnostic test."""

import time
import uuid
from dataclasses import asdict

from isp_diagnostic.diagnostics.isp.cgnat import assess_cgnat
from isp_diagnostic.diagnostics.isp.models import (
    IspEnrichmentResult,
    WanIpEvidence,
)
from isp_diagnostic.diagnostics.isp.provider_lookup import (
    IspLookupProvider,
    lookup_isp_metadata,
)
from isp_diagnostic.diagnostics.isp.public_ip import (
    PublicIpProvider,
    discover_public_ip,
)
from isp_diagnostic.domain.models.diagnostic import ConsentFlags, TestResult, utc_now
from isp_diagnostic.domain.models.enums import TestStatus
from isp_diagnostic.domain.models.environment import EnvironmentInfo
from isp_diagnostic.domain.protocols import CancellationToken


class IspAndCgnatTest:
    """Runs consent-gated public IP, ISP/ASN lookup, and CGNAT assessment."""

    test_type: str = "isp_and_cgnat"

    def __init__(
        self,
        *,
        consent_flags: ConsentFlags,
        wan_evidence: WanIpEvidence | None = None,
        public_ip_provider: PublicIpProvider | None = None,
        isp_provider: IspLookupProvider | None = None,
    ) -> None:
        self._consent_flags = consent_flags
        self._wan_evidence = wan_evidence if wan_evidence is not None else WanIpEvidence()
        self._public_ip_provider = public_ip_provider
        self._isp_provider = isp_provider

    def execute(
        self,
        *,
        run_id: str,
        environment: EnvironmentInfo,
        cancel_token: CancellationToken | None = None,
    ) -> TestResult:
        """Execute consent-gated external lookups and CGNAT assessment."""
        del environment
        started_at = utc_now()
        t0 = time.monotonic()
        test_id = f"isp-{uuid.uuid4().hex[:8]}"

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

        public_ip_res = discover_public_ip(
            consent_granted=self._consent_flags.external_ip_lookup,
            provider=self._public_ip_provider,
            cancel_token=cancel_token,
        )

        if public_ip_res.status == TestStatus.SKIPPED:
            return TestResult(
                test_id=test_id,
                run_id=run_id,
                test_type=self.test_type,
                status=TestStatus.SKIPPED,
                started_at=started_at,
                finished_at=utc_now(),
                duration_ms=(time.monotonic() - t0) * 1000.0,
                error_code="consent_not_granted",
                error_message=public_ip_res.error_message,
                normalized_data={
                    "public_ip": asdict(public_ip_res),
                    "isp_enrichment": None,
                    "cgnat": None,
                },
                limitations=[
                    "External public IP and ISP/ASN lookups require explicit user consent."
                ],
            )

        if public_ip_res.status == TestStatus.CANCELLED:
            return TestResult(
                test_id=test_id,
                run_id=run_id,
                test_type=self.test_type,
                status=TestStatus.CANCELLED,
                started_at=started_at,
                finished_at=utc_now(),
                duration_ms=(time.monotonic() - t0) * 1000.0,
            )

        isp_res: IspEnrichmentResult | None = None
        if public_ip_res.status == TestStatus.SUCCESS and public_ip_res.ip_address:
            isp_res = lookup_isp_metadata(
                public_ip=public_ip_res.ip_address,
                consent_granted=self._consent_flags.external_ip_lookup,
                provider=self._isp_provider,
                cancel_token=cancel_token,
            )
            if isp_res.status == TestStatus.CANCELLED:
                return TestResult(
                    test_id=test_id,
                    run_id=run_id,
                    test_type=self.test_type,
                    status=TestStatus.CANCELLED,
                    started_at=started_at,
                    finished_at=utc_now(),
                    duration_ms=(time.monotonic() - t0) * 1000.0,
                )

        cgnat_res = assess_cgnat(
            wan_evidence=self._wan_evidence,
            public_ip_result=public_ip_res,
        )

        if public_ip_res.status != TestStatus.SUCCESS:
            overall_status = TestStatus.FAILED
        elif isp_res is not None and isp_res.status != TestStatus.SUCCESS:
            overall_status = TestStatus.WARNING
        else:
            overall_status = TestStatus.SUCCESS

        return TestResult(
            test_id=test_id,
            run_id=run_id,
            test_type=self.test_type,
            status=overall_status,
            started_at=started_at,
            finished_at=utc_now(),
            duration_ms=(time.monotonic() - t0) * 1000.0,
            target=public_ip_res.provider_name,
            normalized_data={
                "public_ip": asdict(public_ip_res),
                "isp_enrichment": asdict(isp_res) if isp_res is not None else None,
                "wan_evidence": asdict(self._wan_evidence),
                "cgnat": asdict(cgnat_res),
            },
            limitations=list(cgnat_res.limitations),
        )
