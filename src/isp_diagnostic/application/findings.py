"""Evidence-linked Findings Engine (pure interpretation, no network execution)."""

from dataclasses import dataclass
from typing import Any

from isp_diagnostic.domain.models.diagnostic import TestResult
from isp_diagnostic.domain.models.enums import Confidence, Severity, TestStatus
from isp_diagnostic.domain.models.environment import NetworkDiscoveryResult


@dataclass(frozen=True)
class FindingRecord:
    """Evidence-linked diagnostic finding with explicit limitations."""

    finding_id: str
    title: str
    explanation: str
    severity: Severity
    confidence: Confidence
    supporting_evidence: tuple[str, ...]
    contradictory_evidence: tuple[str, ...]
    recommended_action: str
    limitations: tuple[str, ...]
    related_diagnostics: tuple[str, ...]


class FindingsEngine:
    """Interprets collected TestResult evidence into conservative, linked findings."""

    def analyze(
        self,
        *,
        results: dict[str, TestResult],
        discovery: NetworkDiscoveryResult | None = None,
    ) -> tuple[FindingRecord, ...]:
        """Generate deduplicated, evidence-linked findings from session results."""
        findings: list[FindingRecord] = []

        gw_res = results.get("gateway_reachability")
        inet_res = results.get("internet_connectivity")
        dns_res = results.get("dns_comparison")
        trace_res = results.get("traceroute")
        isp_res = results.get("isp_and_cgnat")
        tp_res = results.get("throughput")
        bb_res = results.get("bufferbloat")

        gw_unreachable = False
        if gw_res is not None:
            if gw_res.status == TestStatus.INCONCLUSIVE and gw_res.error_code == "missing_gateway":
                findings.append(
                    FindingRecord(
                        finding_id="gateway_missing",
                        title="Default gateway not discovered",
                        explanation="No default gateway was found on active interfaces.",
                        severity=Severity.HIGH,
                        confidence=Confidence.HIGH,
                        supporting_evidence=(f"test:{gw_res.test_id}:missing_gateway",),
                        contradictory_evidence=(),
                        recommended_action="Check Wi-Fi or Ethernet connection and router DHCP.",
                        limitations=("Cannot test local router reachability without a gateway.",),
                        related_diagnostics=("network_discovery", "gateway_reachability"),
                    )
                )
            elif gw_res.status == TestStatus.INCONCLUSIVE:
                gw_unreachable = True
                contradictory: list[str] = []
                if inet_res is not None and inet_res.status in {
                    TestStatus.SUCCESS,
                    TestStatus.WARNING,
                }:
                    contradictory.append(f"test:{inet_res.test_id}:internet_reachable")
                findings.append(
                    FindingRecord(
                        finding_id="gateway_no_icmp_response",
                        title="No ICMP response from local gateway",
                        explanation=(
                            "The default gateway did not reply to ICMP echo probes. "
                            "If external targets are reachable, the router likely filters ICMP."
                        ),
                        severity=Severity.LOW if contradictory else Severity.MEDIUM,
                        confidence=Confidence.LOW,
                        supporting_evidence=(f"test:{gw_res.test_id}:0_responses",),
                        contradictory_evidence=tuple(contradictory),
                        recommended_action="Verify router ICMP settings or test over Ethernet.",
                        limitations=(
                            "Missing gateway ICMP replies do not prove the router is faulty.",
                        ),
                        related_diagnostics=("gateway_reachability", "internet_connectivity"),
                    )
                )
            else:
                gw_v4 = gw_res.normalized_data.get("gateways", {}).get("ipv4", {})
                med = gw_v4.get("median_ms")
                if isinstance(med, (int, float)) and med >= 20.0:
                    findings.append(
                        FindingRecord(
                            finding_id="gateway_latency_elevated",
                            title="Elevated local gateway latency",
                            explanation=(
                                f"Median latency to the local gateway was {med:.1f} ms, "
                                "which may indicate Wi-Fi interference or local congestion."
                            ),
                            severity=Severity.MEDIUM,
                            confidence=Confidence.MEDIUM,
                            supporting_evidence=(f"test:{gw_res.test_id}:gateway_ipv4_rtt={med}",),
                            contradictory_evidence=(),
                            recommended_action="Repeat the test over Ethernet to isolate Wi-Fi.",
                            limitations=(
                                "Gateway latency alone cannot isolate Wi-Fi vs router CPU.",
                            ),
                            related_diagnostics=("gateway_reachability",),
                        )
                    )

        if inet_res is not None:
            if inet_res.status == TestStatus.FAILED:
                findings.append(
                    FindingRecord(
                        finding_id="internet_targets_unreachable",
                        title="External internet targets unreachable",
                        explanation=(
                            "All configured external targets failed both ICMP and TCP/443 probes."
                        ),
                        severity=Severity.HIGH,
                        confidence=Confidence.HIGH,
                        supporting_evidence=(f"test:{inet_res.test_id}:all_targets_failed",),
                        contradictory_evidence=(),
                        recommended_action=(
                            "Check modem/ONT link lights and contact ISP if local link is up."
                        ),
                        limitations=(
                            "Cannot independently distinguish an ISP outage from a local "
                            "firewall blocking all outbound probes."
                            if gw_unreachable
                            else "Does not prove ISP fault without checking modem/ONT status.",
                        ),
                        related_diagnostics=("internet_connectivity", "gateway_reachability"),
                    )
                )
            elif inet_res.status == TestStatus.WARNING:
                findings.append(
                    FindingRecord(
                        finding_id="internet_partial_or_icmp_filtered",
                        title="Partial target failure or ICMP filtering",
                        explanation=(
                            "Some probes failed or ICMP was filtered while TCP/443 succeeded."
                        ),
                        severity=Severity.LOW,
                        confidence=Confidence.MEDIUM,
                        supporting_evidence=(f"test:{inet_res.test_id}:warning",),
                        contradictory_evidence=(),
                        recommended_action="Inspect per-target details in the raw results.",
                        limitations=(
                            "ICMP probe-response loss is not definitive application packet loss.",
                        ),
                        related_diagnostics=("internet_connectivity",),
                    )
                )

        if dns_res is not None:
            summaries = dns_res.normalized_data.get("resolver_summaries", [])
            sys_sum = next((s for s in summaries if s.get("resolver_id") == "system"), None)
            pub_ok = any(
                s.get("resolver_id") != "system" and s.get("success_count", 0) > 0
                for s in summaries
            )
            if sys_sum and sys_sum.get("failure_count", 0) > 0 and pub_ok:
                findings.append(
                    FindingRecord(
                        finding_id="dns_system_resolver_issues",
                        title="System DNS resolver failures while public DNS succeeded",
                        explanation=(
                            "The system-configured DNS resolver had failures while public "
                            "comparison resolvers succeeded."
                        ),
                        severity=Severity.MEDIUM,
                        confidence=Confidence.MEDIUM,
                        supporting_evidence=(f"test:{dns_res.test_id}:system_dns_failures",),
                        contradictory_evidence=(),
                        recommended_action="Review router/ISP DNS settings or test again.",
                        limitations=("Does not automatically prove ISP DNS blocking.",),
                        related_diagnostics=("dns_comparison",),
                    )
                )
            elif dns_res.normalized_data.get("inconsistencies"):
                findings.append(
                    FindingRecord(
                        finding_id="dns_resolver_differences",
                        title="DNS resolver comparison differences",
                        explanation="Different resolvers returned different IP sets.",
                        severity=Severity.INFO,
                        confidence=Confidence.LOW,
                        supporting_evidence=(f"test:{dns_res.test_id}:inconsistencies",),
                        contradictory_evidence=(),
                        recommended_action="Compare returned records; CDN/GeoDNS may explain this.",
                        limitations=("CDN/GeoDNS routing commonly returns different IPs.",),
                        related_diagnostics=("dns_comparison",),
                    )
                )

        if trace_res is not None and trace_res.normalized_data:
            analysis = trace_res.normalized_data.get("analysis") or {}
            if analysis and not analysis.get("destination_reached", True):
                findings.append(
                    FindingRecord(
                        finding_id="traceroute_destination_not_reached",
                        title="Traceroute did not reach destination within hop limit",
                        explanation=(
                            "The destination did not reply within the configured hop limit."
                        ),
                        severity=Severity.LOW,
                        confidence=Confidence.LOW,
                        supporting_evidence=(f"test:{trace_res.test_id}:not_reached",),
                        contradictory_evidence=(
                            (f"test:{inet_res.test_id}:reachable",)
                            if inet_res and inet_res.status == TestStatus.SUCCESS
                            else ()
                        ),
                        recommended_action="Inspect raw traceroute hops.",
                        limitations=(
                            "Final non-responsive hops do not prove the destination is offline.",
                        ),
                        related_diagnostics=("traceroute",),
                    )
                )
            if analysis.get("intermediate_timeouts_present"):
                findings.append(
                    FindingRecord(
                        finding_id="traceroute_intermediate_timeouts",
                        title="Intermediate traceroute hops did not respond",
                        explanation=(
                            "One or more intermediate routers did not reply to traceroute probes."
                        ),
                        severity=Severity.INFO,
                        confidence=Confidence.HIGH,
                        supporting_evidence=(f"test:{trace_res.test_id}:intermediate_timeouts",),
                        contradictory_evidence=(),
                        recommended_action=(
                            "No action needed if later hops and destination respond."
                        ),
                        limitations=(
                            "Intermediate timeouts do not prove packet loss or a routing fault.",
                        ),
                        related_diagnostics=("traceroute",),
                    )
                )

        if isp_res is not None and isp_res.status in {TestStatus.SUCCESS, TestStatus.WARNING}:
            cgnat = isp_res.normalized_data.get("cgnat") or {}
            cls_val = cgnat.get("classification")
            if cls_val in {"confirmed", "likely"}:
                findings.append(
                    FindingRecord(
                        finding_id="cgnat_detected_or_likely",
                        title="CGNAT confirmed"
                        if cls_val == "confirmed"
                        else "Upstream NAT / CGNAT likely",
                        explanation="; ".join(cgnat.get("evidence", ())),
                        severity=Severity.INFO if cls_val == "likely" else Severity.LOW,
                        confidence=Confidence.HIGH if cls_val == "confirmed" else Confidence.MEDIUM,
                        supporting_evidence=(f"test:{isp_res.test_id}:cgnat={cls_val}",),
                        contradictory_evidence=(),
                        recommended_action="Contact ISP if you require inbound port forwarding.",
                        limitations=tuple(cgnat.get("limitations", ())),
                        related_diagnostics=("isp_and_cgnat",),
                    )
                )

        if tp_res is not None and tp_res.status in {TestStatus.SUCCESS, TestStatus.WARNING}:
            dl_mbps = (tp_res.normalized_data.get("download") or {}).get("mbps")
            if isinstance(dl_mbps, (int, float)) and dl_mbps < 5.0:
                findings.append(
                    FindingRecord(
                        finding_id="low_measured_throughput",
                        title="Low measured download throughput",
                        explanation=(
                            f"Measured single-stream download throughput was {dl_mbps:.2f} Mbps."
                        ),
                        severity=Severity.MEDIUM,
                        confidence=Confidence.MEDIUM,
                        supporting_evidence=(f"test:{tp_res.test_id}:dl_mbps={dl_mbps}",),
                        contradictory_evidence=(),
                        recommended_action="Test over Ethernet and close background downloads.",
                        limitations=(
                            "Low single-stream throughput does not alone prove ISP under-delivery.",
                        ),
                        related_diagnostics=("throughput",),
                    )
                )

        if bb_res is not None and bb_res.normalized_data:
            data: dict[str, Any] = bb_res.normalized_data
            idle_med = (data.get("idle") or {}).get("median_ms")
            dl_inc = data.get("download_increase_ms")
            ul_inc = data.get("upload_increase_ms")
            if isinstance(idle_med, (int, float)) and idle_med >= 80.0:
                findings.append(
                    FindingRecord(
                        finding_id="high_idle_latency",
                        title="High idle baseline latency",
                        explanation=f"Idle median latency was {idle_med:.1f} ms before load.",
                        severity=Severity.MEDIUM,
                        confidence=Confidence.MEDIUM,
                        supporting_evidence=(f"test:{bb_res.test_id}:idle_median={idle_med}",),
                        contradictory_evidence=(),
                        recommended_action="Check background traffic or routing path.",
                        limitations=(
                            "High idle latency is distinct from load-induced bufferbloat.",
                        ),
                        related_diagnostics=("bufferbloat",),
                    )
                )
            if isinstance(dl_inc, (int, float)) and dl_inc >= 50.0:
                findings.append(
                    FindingRecord(
                        finding_id="high_download_bufferbloat",
                        title="Elevated latency under download load",
                        explanation=f"Median latency increased by {dl_inc:.1f} ms during download.",
                        severity=Severity.MEDIUM,
                        confidence=Confidence.MEDIUM,
                        supporting_evidence=(f"test:{bb_res.test_id}:dl_increase={dl_inc}",),
                        contradictory_evidence=(),
                        recommended_action="Enable SQM/QoS on router if available.",
                        limitations=tuple(data.get("limitations", ())),
                        related_diagnostics=("bufferbloat",),
                    )
                )
            if isinstance(ul_inc, (int, float)) and ul_inc >= 50.0:
                findings.append(
                    FindingRecord(
                        finding_id="high_upload_bufferbloat",
                        title="Elevated latency under upload load",
                        explanation=f"Median latency increased by {ul_inc:.1f} ms during upload.",
                        severity=Severity.MEDIUM,
                        confidence=Confidence.MEDIUM,
                        supporting_evidence=(f"test:{bb_res.test_id}:ul_increase={ul_inc}",),
                        contradictory_evidence=(),
                        recommended_action="Enable SQM/QoS on router if available.",
                        limitations=tuple(data.get("limitations", ())),
                        related_diagnostics=("bufferbloat",),
                    )
                )

        if not findings and (
            not results
            or all(
                r.status in {TestStatus.SKIPPED, TestStatus.INCONCLUSIVE, TestStatus.UNSUPPORTED}
                for r in results.values()
            )
        ):
            findings.append(
                FindingRecord(
                    finding_id="insufficient_diagnostic_evidence",
                    title="Insufficient diagnostic evidence",
                    explanation=(
                        "Too few diagnostics completed with actionable measurements "
                        "to draw conclusions."
                    ),
                    severity=Severity.INFO,
                    confidence=Confidence.LOW,
                    supporting_evidence=tuple(
                        f"test:{r.test_id}:{r.status.value}" for r in results.values()
                    ),
                    contradictory_evidence=(),
                    recommended_action=(
                        "Run a Quick or Full Diagnosis with required permissions/consent."
                    ),
                    limitations=("Skipped or inconclusive tests cannot establish network health.",),
                    related_diagnostics=tuple(results.keys())
                    if results
                    else (("network_discovery",) if discovery else ()),
                )
            )

        return tuple(findings)
