"""Evidence-based CGNAT assessment comparing router WAN IP and public IP."""

import ipaddress

from isp_diagnostic.diagnostics.isp.models import (
    CgnatAssessment,
    CgnatStatus,
    PublicIpResult,
    WanIpEvidence,
    WanIpSource,
)
from isp_diagnostic.domain.models.enums import Confidence, TestStatus

_RFC6598_CGNAT_NET = ipaddress.IPv4Network("100.64.0.0/10")


def assess_cgnat(
    *,
    wan_evidence: WanIpEvidence,
    public_ip_result: PublicIpResult,
) -> CgnatAssessment:
    """Assess CGNAT likelihood using WAN IP and externally observed public IP."""
    base_limitations = (
        "Public IP alone or traceroute private hops cannot confirm CGNAT.",
        "CGNAT assessment applies to IPv4 address translation; IPv6 privacy "
        "addresses are not CGNAT.",
    )

    if wan_evidence.source == WanIpSource.UNAVAILABLE or not wan_evidence.wan_ip:
        return CgnatAssessment(
            classification=CgnatStatus.INCONCLUSIVE,
            confidence=Confidence.LOW,
            evidence=("Router WAN IP evidence is unavailable.",),
            limitations=base_limitations,
            wan_ip=None,
            public_ip=public_ip_result.ip_address,
        )

    if public_ip_result.status != TestStatus.SUCCESS or not public_ip_result.ip_address:
        return CgnatAssessment(
            classification=CgnatStatus.INCONCLUSIVE,
            confidence=Confidence.LOW,
            evidence=("Externally observed public IP is unavailable.",),
            limitations=base_limitations,
            wan_ip=wan_evidence.wan_ip,
            public_ip=None,
        )

    try:
        wan_addr = ipaddress.ip_address(wan_evidence.wan_ip.strip())
    except ValueError:
        return CgnatAssessment(
            classification=CgnatStatus.INCONCLUSIVE,
            confidence=Confidence.LOW,
            evidence=(f"Provided WAN IP is invalid: {wan_evidence.wan_ip!r}.",),
            limitations=base_limitations,
            wan_ip=wan_evidence.wan_ip,
            public_ip=public_ip_result.ip_address,
        )

    try:
        pub_addr = ipaddress.ip_address(public_ip_result.ip_address.strip())
    except ValueError:
        return CgnatAssessment(
            classification=CgnatStatus.INCONCLUSIVE,
            confidence=Confidence.LOW,
            evidence=(f"Observed public IP is invalid: {public_ip_result.ip_address!r}.",),
            limitations=base_limitations,
            wan_ip=str(wan_addr),
            public_ip=public_ip_result.ip_address,
        )

    if wan_addr.version == 6 or pub_addr.version == 6:
        return CgnatAssessment(
            classification=CgnatStatus.INCONCLUSIVE,
            confidence=Confidence.LOW,
            evidence=(
                "IPv6-only or mixed IPv4/IPv6 evidence cannot be used for IPv4 CGNAT comparison.",
            ),
            limitations=base_limitations,
            wan_ip=str(wan_addr),
            public_ip=str(pub_addr),
        )

    assert isinstance(wan_addr, ipaddress.IPv4Address)
    assert isinstance(pub_addr, ipaddress.IPv4Address)

    if wan_addr in _RFC6598_CGNAT_NET and wan_addr != pub_addr:
        return CgnatAssessment(
            classification=CgnatStatus.CONFIRMED,
            confidence=Confidence.HIGH,
            evidence=(
                f"Router WAN IP ({wan_addr}) is in RFC 6598 shared space (100.64.0.0/10) "
                f"and differs from observed public IP ({pub_addr}).",
            ),
            limitations=base_limitations,
            wan_ip=str(wan_addr),
            public_ip=str(pub_addr),
        )

    if wan_addr.is_private and wan_addr not in _RFC6598_CGNAT_NET and wan_addr != pub_addr:
        return CgnatAssessment(
            classification=CgnatStatus.LIKELY,
            confidence=Confidence.MEDIUM,
            evidence=(
                f"Router WAN IP ({wan_addr}) is in RFC 1918 private space and differs "
                f"from observed public IP ({pub_addr}).",
            ),
            limitations=(
                "Private WAN addressing indicates upstream NAT, but does not "
                "independently prove ISP CGNAT rather than double NAT or a local "
                "upstream router.",
                *base_limitations,
            ),
            wan_ip=str(wan_addr),
            public_ip=str(pub_addr),
        )

    if wan_addr.is_global and wan_addr == pub_addr:
        return CgnatAssessment(
            classification=CgnatStatus.NOT_DETECTED,
            confidence=Confidence.HIGH,
            evidence=(
                f"Router WAN IP ({wan_addr}) is globally routable and matches "
                f"observed public IP ({pub_addr}).",
            ),
            limitations=(
                "CGNAT was not detected by WAN/public IP comparison; this does not "
                "rule out other ISP traffic policies or port restrictions.",
                *base_limitations,
            ),
            wan_ip=str(wan_addr),
            public_ip=str(pub_addr),
        )

    return CgnatAssessment(
        classification=CgnatStatus.INCONCLUSIVE,
        confidence=Confidence.LOW,
        evidence=(
            f"WAN IP ({wan_addr}) and public IP ({pub_addr}) comparison is "
            "conflicting or outside standard CGNAT/public patterns.",
        ),
        limitations=base_limitations,
        wan_ip=str(wan_addr),
        public_ip=str(pub_addr),
    )
