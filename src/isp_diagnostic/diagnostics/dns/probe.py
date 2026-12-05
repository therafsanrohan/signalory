"""DNS resolution and resolver comparison diagnostic module."""

import statistics
import time
import uuid
from collections.abc import Callable, Sequence
from dataclasses import asdict
from typing import Any

from isp_diagnostic.diagnostics.dns.models import (
    DnsQueryRecord,
    DnsResolutionStatus,
    ResolverSummary,
    ResolverTarget,
)
from isp_diagnostic.diagnostics.dns.resolver import (
    inspect_system_resolvers,
    query_dns_record,
)
from isp_diagnostic.domain.models.diagnostic import Measurement, TestResult, utc_now
from isp_diagnostic.domain.models.enums import TestStatus
from isp_diagnostic.domain.models.environment import EnvironmentInfo
from isp_diagnostic.domain.protocols import CancellationToken

DnsQueryFn = Callable[..., DnsQueryRecord]
SystemInspectorFn = Callable[[], tuple[str, ...]]

_FAILURE_STATUSES = frozenset(
    {
        DnsResolutionStatus.NXDOMAIN,
        DnsResolutionStatus.SERVFAIL,
        DnsResolutionStatus.REFUSED,
        DnsResolutionStatus.TIMEOUT,
        DnsResolutionStatus.NETWORK_UNREACHABLE,
        DnsResolutionStatus.INVALID_DOMAIN,
        DnsResolutionStatus.ERROR,
    }
)


def default_dns_resolvers() -> tuple[ResolverTarget, ...]:
    """Return the default resolver comparison set (system, Cloudflare, Google)."""
    return (
        ResolverTarget(resolver_id="system", label="System DNS", nameservers=None),
        ResolverTarget(
            resolver_id="1.1.1.1", label="Cloudflare DNS (1.1.1.1)", nameservers=("1.1.1.1",)
        ),
        ResolverTarget(
            resolver_id="8.8.8.8", label="Google Public DNS (8.8.8.8)", nameservers=("8.8.8.8",)
        ),
    )


def _summarize_resolver(
    target: ResolverTarget,
    resolved_addresses: tuple[str, ...],
    records: Sequence[DnsQueryRecord],
) -> ResolverSummary:
    total = len(records)
    success_count = sum(1 for r in records if r.status == DnsResolutionStatus.SUCCESS)
    no_answer_count = sum(1 for r in records if r.status == DnsResolutionStatus.NO_ANSWER)
    timeout_count = sum(1 for r in records if r.status == DnsResolutionStatus.TIMEOUT)
    failure_count = sum(1 for r in records if r.status in _FAILURE_STATUSES)

    valid_durations = [
        r.duration_ms
        for r in records
        if r.status in {DnsResolutionStatus.SUCCESS, DnsResolutionStatus.NO_ANSWER}
    ]
    non_failure_count = success_count + no_answer_count
    success_rate = (non_failure_count / total * 100.0) if total > 0 else 0.0

    return ResolverSummary(
        resolver_id=target.resolver_id,
        resolver_label=target.label,
        resolver_addresses=resolved_addresses,
        total_queries=total,
        success_count=success_count,
        no_answer_count=no_answer_count,
        failure_count=failure_count,
        timeout_count=timeout_count,
        success_rate_percent=round(success_rate, 2),
        min_ms=round(min(valid_durations), 3) if valid_durations else None,
        median_ms=round(statistics.median(valid_durations), 3) if valid_durations else None,
        mean_ms=round(statistics.fmean(valid_durations), 3) if valid_durations else None,
        max_ms=round(max(valid_durations), 3) if valid_durations else None,
    )


def _detect_inconsistencies(
    records: Sequence[DnsQueryRecord],
) -> list[dict[str, Any]]:
    """Detect differing A/AAAA record sets across resolvers for the same domain."""
    grouped: dict[tuple[str, str], dict[str, set[str]]] = {}
    for rec in records:
        if rec.status == DnsResolutionStatus.SUCCESS and rec.records:
            key = (rec.domain, rec.record_type)
            grouped.setdefault(key, {}).setdefault(rec.resolver_id, set()).update(rec.records)

    inconsistencies: list[dict[str, Any]] = []
    for (domain, rtype), by_resolver in grouped.items():
        if len(by_resolver) < 2:
            continue
        unique_sets = {frozenset(ips) for ips in by_resolver.values()}
        if len(unique_sets) > 1:
            # Check if sets are completely disjoint (stronger signal than partial CDN overlap).
            all_sets = list(by_resolver.values())
            common = set.intersection(*all_sets)
            inconsistencies.append(
                {
                    "domain": domain,
                    "record_type": rtype,
                    "disjoint": len(common) == 0,
                    "by_resolver": {rid: sorted(ips) for rid, ips in by_resolver.items()},
                }
            )
    return inconsistencies


def _detect_ipv4_ipv6_differences(
    records: Sequence[DnsQueryRecord],
) -> list[dict[str, str]]:
    """Identify domains where A and AAAA outcomes differ per resolver."""
    by_key: dict[tuple[str, str], dict[str, DnsResolutionStatus]] = {}
    for rec in records:
        by_key.setdefault((rec.resolver_id, rec.domain), {})[rec.record_type] = rec.status

    diffs: list[dict[str, str]] = []
    for (resolver_id, domain), statuses in by_key.items():
        a_status = statuses.get("A")
        aaaa_status = statuses.get("AAAA")
        if a_status is not None and aaaa_status is not None and a_status != aaaa_status:
            diffs.append(
                {
                    "resolver_id": resolver_id,
                    "domain": domain,
                    "a_status": a_status.value,
                    "aaaa_status": aaaa_status.value,
                }
            )
    return diffs


class DnsComparisonTest:
    """Queries system and comparison DNS resolvers across a consistent domain set."""

    test_type: str = "dns_comparison"

    def __init__(
        self,
        *,
        domains: Sequence[str] = ("example.com", "google.com"),
        record_types: Sequence[str] = ("A", "AAAA"),
        resolvers: Sequence[ResolverTarget] | None = None,
        timeout_seconds: float = 3.0,
        iterations: int = 1,
        system_inspector: SystemInspectorFn = inspect_system_resolvers,
        query_fn: DnsQueryFn = query_dns_record,
    ) -> None:
        if not domains:
            raise ValueError("At least one domain must be configured for DNS testing.")
        if not record_types or any(rt not in {"A", "AAAA"} for rt in record_types):
            raise ValueError("record_types must contain 'A' and/or 'AAAA'.")
        if iterations < 1:
            raise ValueError("iterations must be >= 1.")

        self._domains = tuple(domains)
        self._record_types = tuple(record_types)
        self._resolvers = tuple(resolvers) if resolvers is not None else default_dns_resolvers()
        self._timeout_seconds = timeout_seconds
        self._iterations = iterations
        self._system_inspector = system_inspector
        self._query_fn = query_fn

    def execute(
        self,
        *,
        run_id: str,
        environment: EnvironmentInfo,
        cancel_token: CancellationToken | None = None,
    ) -> TestResult:
        """Run consistent DNS queries across all configured resolvers."""
        del environment
        started_at = utc_now()
        t0 = time.monotonic()
        test_id = f"dns-{uuid.uuid4().hex[:8]}"

        if cancel_token is not None and cancel_token.is_cancelled():
            return TestResult(
                test_id=test_id,
                run_id=run_id,
                test_type=self.test_type,
                status=TestStatus.CANCELLED,
                started_at=started_at,
                finished_at=utc_now(),
                duration_ms=0.0,
            )

        system_resolvers = self._system_inspector()
        limitations: list[str] = [
            "DNS resolution time measures only query/response round-trip to the resolver, "
            "not web page load time.",
            "Local OS or resolver caching can reduce latency on repeated queries; "
            "comparison resolvers may be rate-limited or intercepted by network policy.",
            "Differing A/AAAA records across resolvers can occur legitimately due to "
            "CDN/GeoDNS routing and do not alone prove DNS tampering.",
        ]
        if not system_resolvers:
            limitations.append(
                "System DNS resolver addresses could not be detected; "
                "comparison resolvers were still tested."
            )

        all_records: list[DnsQueryRecord] = []
        summaries: list[ResolverSummary] = []
        raw_sections: list[str] = []

        for target in self._resolvers:
            resolved_addrs = system_resolvers if target.nameservers is None else target.nameservers
            label = (
                f"{target.label} ({', '.join(resolved_addrs)})"
                if target.nameservers is None and resolved_addrs
                else target.label
            )
            target_records: list[DnsQueryRecord] = []

            for iteration in range(1, self._iterations + 1):
                for domain in self._domains:
                    for rtype in self._record_types:
                        if cancel_token is not None and cancel_token.is_cancelled():
                            return TestResult(
                                test_id=test_id,
                                run_id=run_id,
                                test_type=self.test_type,
                                status=TestStatus.CANCELLED,
                                started_at=started_at,
                                finished_at=utc_now(),
                                duration_ms=(time.monotonic() - t0) * 1000.0,
                                target=", ".join(r.resolver_id for r in self._resolvers),
                                raw_output="\n".join(raw_sections) if raw_sections else None,
                            )

                        rec = self._query_fn(
                            nameservers=target.nameservers,
                            domain=domain,
                            record_type=rtype,
                            timeout_seconds=self._timeout_seconds,
                            resolver_id=target.resolver_id,
                            resolver_label=label,
                            query_iteration=iteration,
                        )
                        target_records.append(rec)
                        all_records.append(rec)
                        raw_sections.append(
                            f"[{rec.resolver_id}] {rec.domain} {rec.record_type} "
                            f"-> {rec.status.value} ({rec.duration_ms:.2f} ms) "
                            f"records={list(rec.records)}"
                            + (f" err={rec.error_message}" if rec.error_message else "")
                        )

            summaries.append(_summarize_resolver(target, resolved_addrs, target_records))

        inconsistencies = _detect_inconsistencies(all_records)
        ipv4_ipv6_diffs = _detect_ipv4_ipv6_differences(all_records)

        measurements: list[Measurement] = []
        for summary in summaries:
            measurements.append(
                Measurement(
                    name=f"dns_success_rate:{summary.resolver_id}",
                    value=summary.success_rate_percent,
                    unit="%",
                    sample_count=summary.total_queries,
                    method="dns_resolution_success_rate",
                )
            )
            if summary.median_ms is not None:
                measurements.append(
                    Measurement(
                        name=f"dns_latency:{summary.resolver_id}",
                        value=summary.median_ms,
                        unit="ms",
                        sample_count=summary.success_count + summary.no_answer_count,
                        min_val=summary.min_ms,
                        median_val=summary.median_ms,
                        max_val=summary.max_ms,
                        method="dnspython_monotonic",
                    )
                )

        total_queries = sum(s.total_queries for s in summaries)
        total_failures = sum(s.failure_count for s in summaries)
        any_success = any(s.success_count > 0 for s in summaries)

        if total_queries > 0 and total_failures == total_queries:
            status = TestStatus.FAILED
        elif not any_success and total_failures > 0:
            status = TestStatus.FAILED
        elif (
            not system_resolvers
            or total_failures > 0
            or any(inc["disjoint"] for inc in inconsistencies)
        ):
            status = TestStatus.WARNING
        else:
            status = TestStatus.SUCCESS

        return TestResult(
            test_id=test_id,
            run_id=run_id,
            test_type=self.test_type,
            status=status,
            started_at=started_at,
            finished_at=utc_now(),
            duration_ms=(time.monotonic() - t0) * 1000.0,
            target=", ".join(r.resolver_id for r in self._resolvers),
            parameters={
                "domains": list(self._domains),
                "record_types": list(self._record_types),
                "resolvers": [r.resolver_id for r in self._resolvers],
                "timeout_seconds": self._timeout_seconds,
                "iterations": self._iterations,
            },
            measurements=measurements,
            normalized_data={
                "system_resolvers": list(system_resolvers),
                "resolver_summaries": [asdict(s) for s in summaries],
                "queries": [asdict(q) for q in all_records],
                "inconsistencies": inconsistencies,
                "ipv4_ipv6_differences": ipv4_ipv6_diffs,
            },
            raw_output="\n".join(raw_sections) if raw_sections else None,
            tool_name="dnspython",
            limitations=limitations,
        )
