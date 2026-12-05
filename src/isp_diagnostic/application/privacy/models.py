"""Domain-independent models for privacy inspection and selective redaction."""

from dataclasses import dataclass
from enum import StrEnum


class SensitiveDataType(StrEnum):
    """Categories of potentially sensitive diagnostic data."""

    PUBLIC_IPV4 = "public_ipv4"
    PRIVATE_IPV4 = "private_ipv4"
    IPV6 = "ipv6"
    MAC_ADDRESS = "mac_address"
    HOSTNAME = "hostname"
    SSID = "ssid"
    FILESYSTEM_PATH = "filesystem_path"
    SUBSCRIBER_ID = "subscriber_id"


@dataclass(frozen=True)
class PrivacyFinding:
    """A detected potentially sensitive value with source context."""

    finding_id: str
    data_type: SensitiveDataType
    value: str
    source_location: str
    suggested_replacement: str
    uncertain: bool = False
    default_redact: bool = True


@dataclass(frozen=True)
class RedactionDecision:
    """User approval or rejection for a specific PrivacyFinding."""

    finding_id: str
    redact: bool


@dataclass(frozen=True)
class PrivacyInspectionResult:
    """Complete privacy scan outcome for a session or text payload."""

    findings: tuple[PrivacyFinding, ...]
    original_text: str


@dataclass(frozen=True)
class RedactedReportData:
    """Sanitized report text produced without mutating original evidence."""

    redacted_text: str
    applied_count: int
    decisions: dict[str, bool]
    content_hash: str = ""
    redacted_hash: str = ""
    approved: bool = False
