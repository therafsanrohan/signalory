"""Domain-independent models for public IP discovery, ISP/ASN lookup, and CGNAT."""

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum

from isp_diagnostic.domain.models.enums import Confidence, TestStatus


class CgnatStatus(StrEnum):
    """Evidence-based CGNAT assessment classification."""

    CONFIRMED = "confirmed"
    LIKELY = "likely"
    NOT_DETECTED = "not_detected"
    INCONCLUSIVE = "inconclusive"


class WanIpSource(StrEnum):
    """Provenance of router WAN IP evidence."""

    UNAVAILABLE = "unavailable"
    USER_PROVIDED = "user_provided"
    ROUTER_INTEGRATION = "router_integration"


@dataclass(frozen=True)
class PublicIpResult:
    """Result of consent-gated external public IP discovery."""

    ip_address: str | None
    ip_family: str
    provider_name: str
    provider_url: str
    timestamp: datetime
    status: TestStatus
    error_message: str | None = None


@dataclass(frozen=True)
class IspEnrichmentResult:
    """Result of external ISP and ASN metadata lookup."""

    isp_name: str | None
    asn: int | None
    asn_org: str | None
    country_code: str | None
    provider_name: str
    provider_url: str
    timestamp: datetime
    status: TestStatus
    error_message: str | None = None


@dataclass(frozen=True)
class WanIpEvidence:
    """Router WAN IP evidence supplied by user or authorized router integration."""

    wan_ip: str | None = None
    source: WanIpSource = WanIpSource.UNAVAILABLE
    notes: str = ""


@dataclass(frozen=True)
class CgnatAssessment:
    """Evidence-linked CGNAT assessment with explicit limitations."""

    classification: CgnatStatus
    confidence: Confidence
    evidence: tuple[str, ...]
    limitations: tuple[str, ...]
    wan_ip: str | None = None
    public_ip: str | None = None
