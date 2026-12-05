"""Models for evidence-based ISP complaint generation."""

from dataclasses import dataclass


@dataclass(frozen=True)
class ComplaintUserDetails:
    """Optional user-provided subscriber details (never fabricated)."""

    isp_name: str = ""
    customer_name: str = ""
    account_reference: str = ""
    contact_info: str = ""
    additional_notes: str = ""


@dataclass(frozen=True)
class GeneratedComplaint:
    """Structured, editable ISP support complaint."""

    language: str
    subject: str
    body: str
    categories: tuple[str, ...]
    has_actionable_evidence: bool
