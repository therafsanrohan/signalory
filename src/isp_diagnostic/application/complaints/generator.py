"""Evidence-based English and Bangla ISP complaint generator."""

from isp_diagnostic.application.complaints.models import (
    ComplaintUserDetails,
    GeneratedComplaint,
)
from isp_diagnostic.application.orchestrator import DiagnosticSessionResult
from isp_diagnostic.domain.models.enums import TestStatus

_FINDING_TO_CATEGORY: dict[str, str] = {
    "internet_targets_unreachable": "frequent_disconnections",
    "gateway_latency_elevated": "high_latency",
    "high_idle_latency": "high_latency",
    "internet_partial_or_icmp_filtered": "suspected_packet_loss",
    "dns_system_resolver_issues": "dns_issues",
    "dns_resolver_differences": "dns_issues",
    "low_measured_throughput": "slow_throughput",
    "high_download_bufferbloat": "high_bufferbloat",
    "high_upload_bufferbloat": "high_bufferbloat",
    "cgnat_detected_or_likely": "suspected_cgnat",
}


def _extract_direct_measurements(session: DiagnosticSessionResult) -> list[str]:
    lines: list[str] = []
    for diag_id, res in session.results.items():
        if res.status in {TestStatus.SKIPPED, TestStatus.CANCELLED, TestStatus.UNSUPPORTED}:
            continue
        for m in res.measurements:
            if m.value is not None:
                lines.append(
                    f"- [{diag_id}] {m.name}: {m.value} {m.unit} "
                    f"(samples={m.sample_count}, method={m.method})"
                )
    return lines


def _extract_inconclusive_notes(session: DiagnosticSessionResult) -> list[str]:
    notes: list[str] = []
    for diag_id, res in session.results.items():
        if res.status in {TestStatus.INCONCLUSIVE, TestStatus.SKIPPED, TestStatus.UNSUPPORTED}:
            reason = res.error_message or res.status.value
            notes.append(f"- {diag_id}: {res.status.value} ({reason})")
    return notes


def generate_isp_complaint(
    session: DiagnosticSessionResult,
    *,
    language: str = "en",
    user_details: ComplaintUserDetails | None = None,
) -> GeneratedComplaint:
    """Generate an editable, evidence-based ISP complaint in English or Bangla."""
    details = user_details if user_details is not None else ComplaintUserDetails()
    lang = language if language in {"en", "bn"} else "en"
    timestamp_str = session.started_at.strftime("%Y-%m-%d %H:%M:%S UTC")

    categories_list: list[str] = []
    for f in session.findings:
        cat = _FINDING_TO_CATEGORY.get(f.finding_id)
        if cat and cat not in categories_list:
            categories_list.append(cat)

    measurements = _extract_direct_measurements(session)
    inconclusive = _extract_inconclusive_notes(session)
    actionable_findings = [
        f for f in session.findings if f.finding_id != "insufficient_diagnostic_evidence"
    ]
    has_evidence = bool(measurements or actionable_findings)

    isp_label = details.isp_name.strip() or (
        "ISP Support Team" if lang == "en" else "আইএসপি সাপোর্ট টিম"
    )

    if lang == "bn":
        subject = f"ব্রডব্যান্ড সংযোগ সমস্যা সংক্রান্ত অনুরোধ ({timestamp_str})"
        greeting = f"প্রিয় {isp_label},"
        if not has_evidence:
            summary = (
                "আমি আমার ইন্টারনেট সংযোগ পরীক্ষা করেছি, তবে পর্যাপ্ত পরিমাপযোগ্য প্রমাণ পাওয়া যায়নি। "
                "অনুগ্রহ করে নিচের সীমাবদ্ধতাগুলো দেখুন:"
            )
        else:
            summary = (
                f"{timestamp_str} তারিখে পরিচালিত নেটওয়ার্ক ডায়াগনস্টিক পরীক্ষায় "
                "নিম্নলিখিত পর্যবেক্ষণসমূহ পাওয়া গেছে:"
            )
        sections = [
            f"বিষয়: {subject}",
            "",
            greeting,
            "",
            summary,
        ]
        if details.additional_notes.strip():
            sections.extend(["", f"ব্যবহারকারীর বিবরণ: {details.additional_notes.strip()}"])
        if measurements:
            sections.extend(["", "সরাসরি পরিমাপকৃত তথ্য (Direct Measurements):", *measurements])
        if actionable_findings:
            sections.extend(["", "সম্ভাব্য কারণ ও বিশ্লেষণ (Interpretations / Suspected Causes):"])
            for f in actionable_findings:
                sections.append(f"- {f.title} (confidence={f.confidence.value}): {f.explanation}")
        if inconclusive:
            sections.extend(
                ["", "অমীমাংসিত বা বাদ দেওয়া পরীক্ষা (Inconclusive / Skipped):", *inconclusive]
            )
        sections.extend(
            [
                "",
                "অনুরোধ: অনুগ্রহ করে আমার লাইনের সিগন্যাল, রাউটিং এবং গেটওয়ে অবস্থা পরীক্ষা করে জানান।",
                "",
                "ধন্যবাদান্তে,",
                details.customer_name.strip() or "[আপনার নাম]",
            ]
        )
    else:
        subject = f"Broadband Connectivity Investigation Request ({timestamp_str})"
        greeting = f"Dear {isp_label},"
        if not has_evidence:
            summary = (
                "I ran a local network diagnostic, but insufficient actionable measurements "
                "were collected to confirm a specific issue. Please see the notes below:"
            )
        else:
            summary = (
                f"During a network diagnostic session on {timestamp_str}, "
                "the following measurements and observations were recorded:"
            )
        sections = [
            f"Subject: {subject}",
            "",
            greeting,
            "",
            summary,
        ]
        if details.additional_notes.strip():
            sections.extend(
                ["", f"Observed Symptoms (User Notes): {details.additional_notes.strip()}"]
            )
        if measurements:
            sections.extend(["", "Direct Measurements:", *measurements])
        if actionable_findings:
            sections.extend(["", "Diagnostic Interpretations / Suspected Causes:"])
            for f in actionable_findings:
                sections.append(f"- {f.title} (confidence={f.confidence.value}): {f.explanation}")
                if f.limitations:
                    sections.append(f"  Note: {f.limitations[0]}")
        if inconclusive:
            sections.extend(["", "Inconclusive or Skipped Observations:", *inconclusive])
        sections.extend(
            [
                "",
                "Requested Investigation: Please inspect the subscriber line, routing path, "
                "and gateway/DNS health from your end.",
                "",
                "Sincerely,",
                details.customer_name.strip() or "[Your Name]",
            ]
        )

    if details.account_reference.strip():
        sections.append(f"Account/Subscriber ID: {details.account_reference.strip()}")
    if details.contact_info.strip():
        sections.append(f"Contact: {details.contact_info.strip()}")

    return GeneratedComplaint(
        language=lang,
        subject=subject,
        body="\n".join(sections),
        categories=tuple(categories_list),
        has_actionable_evidence=has_evidence,
    )
