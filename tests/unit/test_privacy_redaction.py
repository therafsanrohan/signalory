"""Deterministic unit tests for privacy inspection, preview, and selective redaction."""

from isp_diagnostic.application.privacy import (
    SensitiveDataType,
    apply_redactions,
    inspect_text,
)


def test_detects_public_private_ipv4_ipv6_mac_and_paths() -> None:
    sample = (
        "Public: 93.184.216.34, Private: 192.168.1.10, "
        "IPv6: 2001:db8::1, MAC: aa:bb:cc:dd:ee:ff, "
        "Path: /Users/alice/report.txt"
    )
    findings = inspect_text(sample)
    types = {f.data_type for f in findings}
    assert SensitiveDataType.PUBLIC_IPV4 in types
    assert SensitiveDataType.PRIVATE_IPV4 in types
    assert SensitiveDataType.IPV6 in types
    assert SensitiveDataType.MAC_ADDRESS in types
    assert SensitiveDataType.FILESYSTEM_PATH in types


def test_avoids_false_positives_on_versions_and_invalid_ips() -> None:
    sample = "Version 0.1.0, RTT 12.345 ms, invalid 999.999.999.999, port 443"
    findings = inspect_text(sample)
    assert findings == []


def test_selective_and_rejected_redactions_and_bangla_text() -> None:
    sample = "আমার পাবলিক আইপি 93.184.216.34 এবং লোকাল 192.168.1.1 (93.184.216.34)।"
    findings = inspect_text(sample)
    assert len(findings) == 2

    pub_finding = next(f for f in findings if f.data_type == SensitiveDataType.PUBLIC_IPV4)
    priv_finding = next(f for f in findings if f.data_type == SensitiveDataType.PRIVATE_IPV4)

    # Reject public IP redaction, approve private IP redaction
    from isp_diagnostic.application.privacy.models import PrivacyInspectionResult

    inspection = PrivacyInspectionResult(findings=tuple(findings), original_text=sample)
    redacted = apply_redactions(
        inspection,
        decisions={pub_finding.finding_id: False, priv_finding.finding_id: True},
    )
    assert "93.184.216.34" in redacted.redacted_text
    assert "192.168.1.1" not in redacted.redacted_text
    assert priv_finding.suggested_replacement in redacted.redacted_text
    # Original text remains immutable
    assert "192.168.1.1" in inspection.original_text
