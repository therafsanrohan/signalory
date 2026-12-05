"""Domain-independent data models for DNS resolution and resolver comparison."""

from dataclasses import dataclass
from enum import StrEnum


class DnsResolutionStatus(StrEnum):
    """Granular outcome of a single DNS query."""

    SUCCESS = "success"
    NO_ANSWER = "no_answer"
    NXDOMAIN = "nxdomain"
    SERVFAIL = "servfail"
    REFUSED = "refused"
    TIMEOUT = "timeout"
    NETWORK_UNREACHABLE = "network_unreachable"
    INVALID_DOMAIN = "invalid_domain"
    ERROR = "error"


@dataclass(frozen=True)
class ResolverTarget:
    """Configuration for a DNS resolver included in comparison."""

    resolver_id: str
    label: str
    nameservers: tuple[str, ...] | None = None  # None means system-configured resolver


@dataclass(frozen=True)
class DnsQueryRecord:
    """Result of a single DNS query to a specific resolver."""

    resolver_id: str
    resolver_label: str
    resolver_addresses: tuple[str, ...]
    domain: str
    record_type: str
    status: DnsResolutionStatus
    records: tuple[str, ...] = ()
    duration_ms: float = 0.0
    timed_out: bool = False
    query_iteration: int = 1
    error_message: str | None = None
    raw_details: str = ""


@dataclass(frozen=True)
class ResolverSummary:
    """Aggregated statistics for one resolver across all queried domains."""

    resolver_id: str
    resolver_label: str
    resolver_addresses: tuple[str, ...]
    total_queries: int
    success_count: int
    no_answer_count: int
    failure_count: int
    timeout_count: int
    success_rate_percent: float
    min_ms: float | None = None
    median_ms: float | None = None
    mean_ms: float | None = None
    max_ms: float | None = None
