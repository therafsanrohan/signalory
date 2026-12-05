"""Domain-independent models for traceroute hops, results, and conservative analysis."""

from dataclasses import dataclass
from enum import StrEnum

from isp_diagnostic.domain.models.enums import TestStatus


class AddressFamily(StrEnum):
    """IP address family observed in traceroute."""

    IPV4 = "ipv4"
    IPV6 = "ipv6"
    UNKNOWN = "unknown"


@dataclass(frozen=True)
class TracerouteHop:
    """Normalized representation of a single traceroute hop."""

    hop_number: int
    ip_address: str | None = None
    hostname: str | None = None
    rtts_ms: tuple[float, ...] = ()
    responded_probes: int = 0
    unanswered_probes: int = 0
    unreachable_markers: tuple[str, ...] = ()
    raw_line: str = ""


@dataclass(frozen=True)
class TracerouteAnalysis:
    """Conservative route interpretation with explicit limitations."""

    destination_reached: bool
    max_hops_reached: bool
    intermediate_timeouts_present: bool
    later_hop_responded_after_timeout: bool
    unreachable_indications_present: bool
    summary_statements: tuple[str, ...] = ()
    limitations: tuple[str, ...] = ()


@dataclass(frozen=True)
class TracerouteResult:
    """Structured outcome of a traceroute execution."""

    destination: str
    resolved_ip: str | None
    address_family: AddressFamily
    hops: tuple[TracerouteHop, ...]
    max_hops: int
    probes_per_hop: int
    duration_ms: float
    status: TestStatus
    raw_stdout: str
    raw_stderr: str
    truncated: bool = False
    timed_out: bool = False
    cancelled: bool = False
    warnings: tuple[str, ...] = ()
    analysis: TracerouteAnalysis | None = None
