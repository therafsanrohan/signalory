"""Explainable Network Health Assessment and Diagnostic Outcome intelligence."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import TYPE_CHECKING

from isp_diagnostic.domain.models.enums import TestStatus

if TYPE_CHECKING:
    from isp_diagnostic.application.orchestrator import DiagnosticSessionResult


class DiagnosticOutcome(StrEnum):
    """What a diagnostic measurement discovered (distinct from execution status)."""

    HEALTHY = "healthy"
    DEGRADED = "degraded"
    UNREACHABLE = "unreachable"
    WARNING = "warning"
    INCONCLUSIVE = "inconclusive"
    NOT_APPLICABLE = "not_applicable"


@dataclass(frozen=True)
class NetworkHealthAssessment:
    """Explainable qualitative network health assessment."""

    grade: str  # "Healthy" | "Degraded" | "Unreachable" | "Insufficient Evidence"
    confidence: str  # "High" | "Medium" | "Low"
    factors: tuple[str, ...]
    limitations: tuple[str, ...]
    next_actions: tuple[str, ...]


def assess_network_health(session: DiagnosticSessionResult) -> NetworkHealthAssessment:
    """Compute an explainable NetworkHealthAssessment from available session evidence."""
    factors: list[str] = []
    limitations: list[str] = []
    next_actions: list[str] = []

    gw = session.results.get("gateway_reachability")
    inet = session.results.get("internet_connectivity")
    dns = session.results.get("dns_comparison")
    cgnat = session.results.get("isp_and_cgnat")
    tp = session.results.get("throughput")
    bb = session.results.get("bufferbloat")

    for test_id, reason in session.skipped.items():
        limitations.append(f"{test_id}: {reason}")

    has_gw = gw is not None and gw.status in {
        TestStatus.SUCCESS,
        TestStatus.WARNING,
        TestStatus.FAILED,
    }
    has_inet = inet is not None and inet.status in {
        TestStatus.SUCCESS,
        TestStatus.WARNING,
        TestStatus.FAILED,
    }

    if not has_gw and not has_inet:
        next_actions.append("Run Quick Diagnosis to measure gateway and internet reachability.")
        return NetworkHealthAssessment(
            grade="Insufficient Evidence",
            confidence="Low",
            factors=("No gateway or internet reachability measurements available.",),
            limitations=tuple(limitations) or ("Core reachability tests did not produce results.",),
            next_actions=tuple(next_actions),
        )

    degraded = False
    unreachable = False

    if gw is not None:
        if gw.status == TestStatus.FAILED:
            unreachable = True
            factors.append("Local gateway is unreachable.")
            next_actions.append("Check Wi-Fi/Ethernet link and router power.")
        elif gw.status == TestStatus.WARNING:
            degraded = True
            factors.append("Local gateway shows elevated latency or packet loss.")
            next_actions.append("Compare wired vs wireless connectivity.")
        elif gw.status == TestStatus.SUCCESS:
            factors.append("Local gateway is reachable.")

    if inet is not None:
        if inet.status == TestStatus.FAILED:
            unreachable = True
            factors.append("External internet targets are unreachable.")
        elif inet.status == TestStatus.WARNING:
            degraded = True
            factors.append(
                "External internet targets show elevated latency, jitter, or packet loss."
            )
        elif inet.status == TestStatus.SUCCESS:
            factors.append("External internet targets are reachable.")

    if dns is not None:
        if dns.status == TestStatus.WARNING:
            degraded = True
            factors.append("DNS comparison detected resolver inconsistencies or slow responses.")
        elif dns.status == TestStatus.SUCCESS:
            factors.append("DNS resolution is consistent across tested resolvers.")

    if bb is not None and bb.status == TestStatus.WARNING:
        degraded = True
        factors.append("Bufferbloat detected under load.")

    if tp is not None and tp.status == TestStatus.SKIPPED:
        next_actions.append("Grant throughput consent to measure download/upload speed.")

    if cgnat is not None and cgnat.status == TestStatus.INCONCLUSIVE:
        next_actions.append("Provide router WAN IP to confirm or rule out CGNAT.")

    if unreachable:
        grade = "Unreachable"
    elif degraded:
        grade = "Degraded"
    else:
        grade = "Healthy"

    evidence_count = sum(
        1 for r in (gw, inet, dns, tp, bb) if r is not None and r.status != TestStatus.SKIPPED
    )
    confidence = "High" if evidence_count >= 3 else "Medium"

    return NetworkHealthAssessment(
        grade=grade,
        confidence=confidence,
        factors=tuple(factors),
        limitations=tuple(limitations),
        next_actions=tuple(next_actions),
    )
