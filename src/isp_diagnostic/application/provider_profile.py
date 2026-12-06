"""Automatic Network Provider Profile builder from consent-gated ISP/ASN evidence."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from isp_diagnostic.domain.models.enums import TestStatus

if TYPE_CHECKING:
    from isp_diagnostic.application.orchestrator import DiagnosticSessionResult


@dataclass(frozen=True)
class NetworkProviderProfile:
    """Structured network provider profile distinguishing operator from retail ISP."""

    retail_isp: str | None
    network_operator: str | None
    asn: int | None
    public_ip: str | None
    ip_family: str | None
    classification: str  # "Broadband / Operator" | "Mobile Carrier" | "VPN / Hosting" | "Unknown"
    lookup_source: str | None
    confidence: str  # "High" | "Medium" | "Low"
    verification_status: str  # "Confirmed" | "Inferred" | "Unavailable"
    limitations: tuple[str, ...]


def build_provider_profile(session: DiagnosticSessionResult) -> NetworkProviderProfile:
    """Build a NetworkProviderProfile from session results without inventing data."""
    isp_res = session.results.get("isp_and_cgnat")
    if isp_res is None or isp_res.status == TestStatus.SKIPPED:
        reason = (
            isp_res.error_message
            if isp_res is not None and isp_res.error_message
            else "External IP lookup consent was not granted or test did not run."
        )
        return NetworkProviderProfile(
            retail_isp=None,
            network_operator=None,
            asn=None,
            public_ip=None,
            ip_family=None,
            classification="Unknown",
            lookup_source=None,
            confidence="Low",
            verification_status="Unavailable",
            limitations=(reason,),
        )

    data = isp_res.normalized_data
    public_ip = data.get("public_ip")
    ip_family = data.get("ip_family")
    asn = data.get("asn")
    asn_org = data.get("asn_org") or data.get("isp_name")
    lookup_source = data.get("provider_name")

    if not public_ip and not asn_org:
        return NetworkProviderProfile(
            retail_isp=None,
            network_operator=None,
            asn=asn if isinstance(asn, int) else None,
            public_ip=None,
            ip_family=ip_family if isinstance(ip_family, str) else None,
            classification="Unknown",
            lookup_source=lookup_source if isinstance(lookup_source, str) else None,
            confidence="Low",
            verification_status="Unavailable",
            limitations=("Public IP and ASN metadata were unavailable.",),
        )

    org_lower = str(asn_org or "").lower()
    if any(k in org_lower for k in ("vpn", "proxy", "hosting", "cloud", "digitalocean", "aws")):
        classification = "VPN / Hosting"
    elif any(
        k in org_lower
        for k in (
            "mobile",
            "cellular",
            "lte",
            "4g",
            "5g",
            "grameenphone",
            "robi",
            "banglalink",
            "teletalk",
        )
    ):
        classification = "Mobile Carrier"
    elif asn_org:
        classification = "Broadband / Operator"
    else:
        classification = "Unknown"

    limitations: list[str] = [
        "ASN organization identifies the network operator; retail ISP may differ for resellers."
    ]
    if isp_res.status != TestStatus.SUCCESS:
        limitations.append(f"ISP/CGNAT check finished with status: {isp_res.status.value}.")

    return NetworkProviderProfile(
        retail_isp=None,
        network_operator=str(asn_org) if asn_org else None,
        asn=asn if isinstance(asn, int) else None,
        public_ip=str(public_ip) if public_ip else None,
        ip_family=str(ip_family) if ip_family else None,
        classification=classification,
        lookup_source=str(lookup_source) if lookup_source else None,
        confidence="Medium" if (public_ip and asn_org) else "Low",
        verification_status="Inferred" if asn_org else "Unavailable",
        limitations=tuple(limitations),
    )
