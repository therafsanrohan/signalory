"""System DNS inspection and dnspython-backed query execution."""

import ipaddress
import re
import time
from collections.abc import Sequence

import dns.exception
import dns.rcode
import dns.resolver

from isp_diagnostic.diagnostics.dns.models import DnsQueryRecord, DnsResolutionStatus

_DOMAIN_LABEL_RE = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?$")
_MAX_RAW_DETAIL_CHARS = 2048


def validate_dns_domain(domain: str) -> str:
    """Validate and normalize a domain name for DNS A/AAAA queries."""
    cleaned = domain.strip().rstrip(".")
    if not cleaned or len(cleaned) > 253:
        raise ValueError(f"Invalid domain name: {domain!r}")
    if cleaned.startswith("-"):
        raise ValueError(f"Domain cannot start with '-': {domain!r}")

    try:
        ipaddress.ip_address(cleaned)
        raise ValueError(f"Expected a domain name, got IP literal: {domain!r}")
    except ValueError as exc:
        if "Expected a domain name" in str(exc):
            raise

    labels = cleaned.split(".")
    if any(not _DOMAIN_LABEL_RE.match(label) for label in labels):
        raise ValueError(f"Invalid domain name syntax: {domain!r}")
    return cleaned


def inspect_system_resolvers() -> tuple[str, ...]:
    """Inspect system-configured DNS nameserver addresses without modifying settings."""
    try:
        resolver = dns.resolver.Resolver(configure=True)
        return tuple(str(ns) for ns in resolver.nameservers if str(ns).strip())
    except (dns.resolver.NoResolverConfiguration, OSError):
        return ()


def _classify_no_nameservers(exc: dns.resolver.NoNameservers) -> DnsResolutionStatus:
    """Classify dnspython NoNameservers error details into granular statuses."""
    errors = getattr(exc, "errors", None) or []
    detail_text = str(exc).upper()
    for entry in errors:
        # dnspython error tuples vary by version; inspect stringified rcode/exception.
        entry_upper = str(entry).upper()
        if "REFUSED" in entry_upper:
            return DnsResolutionStatus.REFUSED
        if "SERVFAIL" in entry_upper:
            return DnsResolutionStatus.SERVFAIL
        if any(tok in entry_upper for tok in ("ENETUNREACH", "EHOSTUNREACH", "NETWORK")):
            return DnsResolutionStatus.NETWORK_UNREACHABLE
    if "REFUSED" in detail_text:
        return DnsResolutionStatus.REFUSED
    if "SERVFAIL" in detail_text:
        return DnsResolutionStatus.SERVFAIL
    return DnsResolutionStatus.ERROR


def query_dns_record(
    *,
    nameservers: Sequence[str] | None,
    domain: str,
    record_type: str,
    timeout_seconds: float,
    resolver_id: str,
    resolver_label: str,
    query_iteration: int = 1,
) -> DnsQueryRecord:
    """Execute a single bounded DNS query using dnspython."""
    if record_type not in {"A", "AAAA"}:
        raise ValueError(f"Unsupported DNS record type: {record_type!r}")

    try:
        safe_domain = validate_dns_domain(domain)
    except ValueError as exc:
        return DnsQueryRecord(
            resolver_id=resolver_id,
            resolver_label=resolver_label,
            resolver_addresses=tuple(nameservers) if nameservers else (),
            domain=domain,
            record_type=record_type,
            status=DnsResolutionStatus.INVALID_DOMAIN,
            query_iteration=query_iteration,
            error_message=str(exc),
        )

    try:
        resolver = dns.resolver.Resolver(configure=(nameservers is None))
    except (dns.resolver.NoResolverConfiguration, OSError) as exc:
        return DnsQueryRecord(
            resolver_id=resolver_id,
            resolver_label=resolver_label,
            resolver_addresses=(),
            domain=safe_domain,
            record_type=record_type,
            status=DnsResolutionStatus.ERROR,
            query_iteration=query_iteration,
            error_message=f"System DNS resolver configuration unavailable: {exc}",
        )

    if nameservers is not None:
        resolver.nameservers = list(nameservers)
    configured_addrs = tuple(str(ns) for ns in resolver.nameservers)
    if not configured_addrs:
        return DnsQueryRecord(
            resolver_id=resolver_id,
            resolver_label=resolver_label,
            resolver_addresses=(),
            domain=safe_domain,
            record_type=record_type,
            status=DnsResolutionStatus.ERROR,
            query_iteration=query_iteration,
            error_message="No DNS nameservers configured for this resolver.",
        )

    resolver.timeout = timeout_seconds
    resolver.lifetime = timeout_seconds

    start = time.monotonic()
    try:
        answer = resolver.resolve(safe_domain, record_type)
        elapsed_ms = (time.monotonic() - start) * 1000.0
        records = tuple(sorted(rdata.to_text() for rdata in answer))
        raw_text = ""
        if getattr(answer, "response", None) is not None:
            raw_text = answer.response.to_text()[:_MAX_RAW_DETAIL_CHARS]
        return DnsQueryRecord(
            resolver_id=resolver_id,
            resolver_label=resolver_label,
            resolver_addresses=configured_addrs,
            domain=safe_domain,
            record_type=record_type,
            status=DnsResolutionStatus.SUCCESS,
            records=records,
            duration_ms=elapsed_ms,
            query_iteration=query_iteration,
            raw_details=raw_text,
        )
    except dns.resolver.NXDOMAIN as exc:
        elapsed_ms = (time.monotonic() - start) * 1000.0
        return DnsQueryRecord(
            resolver_id=resolver_id,
            resolver_label=resolver_label,
            resolver_addresses=configured_addrs,
            domain=safe_domain,
            record_type=record_type,
            status=DnsResolutionStatus.NXDOMAIN,
            duration_ms=elapsed_ms,
            query_iteration=query_iteration,
            error_message=str(exc),
        )
    except dns.resolver.NoAnswer as exc:
        elapsed_ms = (time.monotonic() - start) * 1000.0
        return DnsQueryRecord(
            resolver_id=resolver_id,
            resolver_label=resolver_label,
            resolver_addresses=configured_addrs,
            domain=safe_domain,
            record_type=record_type,
            status=DnsResolutionStatus.NO_ANSWER,
            duration_ms=elapsed_ms,
            query_iteration=query_iteration,
            error_message=str(exc),
        )
    except (dns.resolver.LifetimeTimeout, dns.exception.Timeout) as exc:
        elapsed_ms = (time.monotonic() - start) * 1000.0
        return DnsQueryRecord(
            resolver_id=resolver_id,
            resolver_label=resolver_label,
            resolver_addresses=configured_addrs,
            domain=safe_domain,
            record_type=record_type,
            status=DnsResolutionStatus.TIMEOUT,
            duration_ms=elapsed_ms,
            timed_out=True,
            query_iteration=query_iteration,
            error_message=str(exc),
        )
    except dns.resolver.NoNameservers as exc:
        elapsed_ms = (time.monotonic() - start) * 1000.0
        return DnsQueryRecord(
            resolver_id=resolver_id,
            resolver_label=resolver_label,
            resolver_addresses=configured_addrs,
            domain=safe_domain,
            record_type=record_type,
            status=_classify_no_nameservers(exc),
            duration_ms=elapsed_ms,
            query_iteration=query_iteration,
            error_message=str(exc),
        )
    except OSError as exc:
        elapsed_ms = (time.monotonic() - start) * 1000.0
        return DnsQueryRecord(
            resolver_id=resolver_id,
            resolver_label=resolver_label,
            resolver_addresses=configured_addrs,
            domain=safe_domain,
            record_type=record_type,
            status=DnsResolutionStatus.NETWORK_UNREACHABLE,
            duration_ms=elapsed_ms,
            query_iteration=query_iteration,
            error_message=str(exc),
        )
    except dns.exception.DNSException as exc:
        elapsed_ms = (time.monotonic() - start) * 1000.0
        return DnsQueryRecord(
            resolver_id=resolver_id,
            resolver_label=resolver_label,
            resolver_addresses=configured_addrs,
            domain=safe_domain,
            record_type=record_type,
            status=DnsResolutionStatus.ERROR,
            duration_ms=elapsed_ms,
            query_iteration=query_iteration,
            error_message=str(exc),
        )
