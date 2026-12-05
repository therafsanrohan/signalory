"""Privacy scanner for structured diagnostic sessions and raw text."""

import ipaddress
import re

from isp_diagnostic.application.orchestrator import DiagnosticSessionResult
from isp_diagnostic.application.privacy.models import (
    PrivacyFinding,
    PrivacyInspectionResult,
    SensitiveDataType,
)

_IPV4_CANDIDATE_RE = re.compile(r"(?<![\d.])(\d{1,3}(?:\.\d{1,3}){3})(?![\d.])")
_IPV6_CANDIDATE_RE = re.compile(r"(?<![A-Za-z0-9:])([0-9A-Fa-f:]{2,39})(?![A-Za-z0-9:])")
_MAC_RE = re.compile(r"\b(?:[0-9A-Fa-f]{2}[:-]){5}[0-9A-Fa-f]{2}\b")
_PATH_RE = re.compile(r"(?:[A-Za-z]:\\[^\s'\"]+|/(?:Users|home|var|tmp|opt)/[^\s'\"]+)")


def inspect_text(
    text: str,
    *,
    source_location: str = "raw_text",
    known_ssids: tuple[str, ...] = (),
    known_hostnames: tuple[str, ...] = (),
    subscriber_ids: tuple[str, ...] = (),
) -> list[PrivacyFinding]:
    """Scan `text` for sensitive values while minimizing false positives."""
    findings: list[PrivacyFinding] = []
    seen_values: dict[tuple[SensitiveDataType, str], str] = {}
    counters: dict[SensitiveDataType, int] = {}

    def _add(
        dtype: SensitiveDataType,
        val: str,
        *,
        uncertain: bool = False,
        default_redact: bool = True,
    ) -> None:
        key = (dtype, val)
        if key in seen_values:
            return
        idx = counters.get(dtype, 0) + 1
        counters[dtype] = idx
        marker = f"[REDACTED_{dtype.value.upper()}_{idx}]"
        seen_values[key] = marker
        findings.append(
            PrivacyFinding(
                finding_id=f"priv-{dtype.value}-{idx}",
                data_type=dtype,
                value=val,
                source_location=source_location,
                suggested_replacement=marker,
                uncertain=uncertain,
                default_redact=default_redact,
            )
        )

    for m in _MAC_RE.finditer(text):
        _add(SensitiveDataType.MAC_ADDRESS, m.group(0))

    for m in _PATH_RE.finditer(text):
        _add(SensitiveDataType.FILESYSTEM_PATH, m.group(0))

    for m in _IPV4_CANDIDATE_RE.finditer(text):
        candidate = m.group(1)
        try:
            addr = ipaddress.IPv4Address(candidate)
        except ValueError:
            continue
        dtype = (
            SensitiveDataType.PRIVATE_IPV4
            if (addr.is_private or addr.is_loopback or addr.is_link_local)
            else SensitiveDataType.PUBLIC_IPV4
        )
        _add(dtype, candidate, default_redact=(dtype == SensitiveDataType.PUBLIC_IPV4))

    for m in _IPV6_CANDIDATE_RE.finditer(text):
        candidate = m.group(1)
        if ":" not in candidate or candidate.count(":") < 2:
            continue
        try:
            ipaddress.IPv6Address(candidate)
        except ValueError:
            continue
        _add(SensitiveDataType.IPV6, candidate)

    for ssid in known_ssids:
        if ssid and ssid in text:
            _add(SensitiveDataType.SSID, ssid)

    for host in known_hostnames:
        if host and host in text:
            _add(SensitiveDataType.HOSTNAME, host, uncertain=True)

    for sub_id in subscriber_ids:
        if sub_id and sub_id in text:
            _add(SensitiveDataType.SUBSCRIBER_ID, sub_id)

    return findings


def inspect_session(
    session: DiagnosticSessionResult,
    *,
    complaint_text: str = "",
    subscriber_ids: tuple[str, ...] = (),
) -> PrivacyInspectionResult:
    """Inspect a DiagnosticSessionResult and optional complaint text."""
    parts: list[str] = []
    if complaint_text:
        parts.append(complaint_text)
    for diag_id, res in session.results.items():
        if res.raw_output:
            parts.append(f"=== {diag_id} ===\n{res.raw_output}")

    combined = "\n\n".join(parts)
    findings = inspect_text(combined, source_location="session", subscriber_ids=subscriber_ids)
    return PrivacyInspectionResult(findings=tuple(findings), original_text=combined)
