"""Deterministic unit tests for DNS inspection, resolver queries, and comparison."""

from collections.abc import Sequence

import dns.exception
import dns.message
import dns.resolver
import pytest

from isp_diagnostic.application.cancellation import ThreadSafeCancellationToken
from isp_diagnostic.diagnostics.dns import (
    DnsComparisonTest,
    DnsQueryRecord,
    DnsResolutionStatus,
    inspect_system_resolvers,
    query_dns_record,
    validate_dns_domain,
)
from isp_diagnostic.domain.models.enums import PlatformType, TestStatus
from isp_diagnostic.domain.models.environment import EnvironmentInfo


def _dummy_env() -> EnvironmentInfo:
    return EnvironmentInfo(
        platform=PlatformType.MACOS,
        os_version="macOS-15.0",
        architecture="arm64",
        app_version="0.1.0",
    )


class _FakeRdata:
    def __init__(self, text: str) -> None:
        self._text = text

    def to_text(self) -> str:
        return self._text


class _FakeResponse:
    def to_text(self) -> str:
        return ";ANSWER\nexample.com. 300 IN A 93.184.216.34"


class _FakeAnswer:
    def __init__(self, values: list[str]) -> None:
        self._items = [_FakeRdata(v) for v in values]
        self.response = _FakeResponse()

    def __iter__(self):  # type: ignore[no-untyped-def]
        return iter(self._items)


def test_validate_dns_domain() -> None:
    assert validate_dns_domain("example.com.") == "example.com"
    for bad in ("", "   ", "-bad.com", "1.1.1.1", "bad domain.com"):
        with pytest.raises(ValueError):
            validate_dns_domain(bad)


def test_inspect_system_resolvers_handles_missing_config(monkeypatch: pytest.MonkeyPatch) -> None:
    def _raise_no_cfg(*, configure: bool = True) -> object:
        del configure
        raise dns.resolver.NoResolverConfiguration()

    monkeypatch.setattr("dns.resolver.Resolver", _raise_no_cfg)
    assert inspect_system_resolvers() == ()


def test_query_dns_record_a_and_aaaa(monkeypatch: pytest.MonkeyPatch) -> None:
    class _FakeResolver:
        def __init__(self, *, configure: bool = True) -> None:
            del configure
            self.nameservers = ["192.168.1.1"]
            self.timeout = 2.0
            self.lifetime = 2.0

        def resolve(self, domain: str, rdtype: str) -> _FakeAnswer:
            del domain
            if rdtype == "A":
                return _FakeAnswer(["93.184.216.34"])
            return _FakeAnswer(["2606:2800:220:1:248:1893:25c8:1946"])

    monkeypatch.setattr("dns.resolver.Resolver", _FakeResolver)

    res_a = query_dns_record(
        nameservers=("1.1.1.1",),
        domain="example.com",
        record_type="A",
        timeout_seconds=2.0,
        resolver_id="1.1.1.1",
        resolver_label="Cloudflare",
    )
    assert res_a.status == DnsResolutionStatus.SUCCESS
    assert res_a.records == ("93.184.216.34",)

    res_aaaa = query_dns_record(
        nameservers=("1.1.1.1",),
        domain="example.com",
        record_type="AAAA",
        timeout_seconds=2.0,
        resolver_id="1.1.1.1",
        resolver_label="Cloudflare",
    )
    assert res_aaaa.status == DnsResolutionStatus.SUCCESS
    assert res_aaaa.records == ("2606:2800:220:1:248:1893:25c8:1946",)


@pytest.mark.parametrize(
    ("exc_factory", "expected_status"),
    [
        (lambda: dns.resolver.NXDOMAIN(), DnsResolutionStatus.NXDOMAIN),
        (lambda: dns.resolver.NoAnswer(), DnsResolutionStatus.NO_ANSWER),
        (
            lambda: dns.resolver.LifetimeTimeout(),
            DnsResolutionStatus.TIMEOUT,
        ),
        (
            lambda: dns.resolver.NoNameservers(
                request=dns.message.make_query("example.com", "A"),
                errors=[("1.1.1.1", False, 53, "SERVFAIL")],
            ),
            DnsResolutionStatus.SERVFAIL,
        ),
        (
            lambda: dns.resolver.NoNameservers(
                request=dns.message.make_query("example.com", "A"),
                errors=[("1.1.1.1", False, 53, "REFUSED")],
            ),
            DnsResolutionStatus.REFUSED,
        ),
        (
            lambda: OSError("Network is unreachable"),
            DnsResolutionStatus.NETWORK_UNREACHABLE,
        ),
    ],
)
def test_query_dns_record_error_classifications(
    monkeypatch: pytest.MonkeyPatch,
    exc_factory: object,
    expected_status: DnsResolutionStatus,
) -> None:
    class _FailingResolver:
        def __init__(self, *, configure: bool = True) -> None:
            del configure
            self.nameservers = ["1.1.1.1"]
            self.timeout = 2.0
            self.lifetime = 2.0

        def resolve(self, domain: str, rdtype: str) -> object:
            del domain, rdtype
            raise exc_factory()  # type: ignore[operator]

    monkeypatch.setattr("dns.resolver.Resolver", _FailingResolver)

    res = query_dns_record(
        nameservers=("1.1.1.1",),
        domain="example.com",
        record_type="A",
        timeout_seconds=2.0,
        resolver_id="1.1.1.1",
        resolver_label="Cloudflare",
    )
    assert res.status == expected_status
    assert res.timed_out is (expected_status == DnsResolutionStatus.TIMEOUT)


def test_query_dns_record_invalid_domain() -> None:
    res = query_dns_record(
        nameservers=("1.1.1.1",),
        domain="-invalid",
        record_type="A",
        timeout_seconds=2.0,
        resolver_id="1.1.1.1",
        resolver_label="Cloudflare",
    )
    assert res.status == DnsResolutionStatus.INVALID_DOMAIN


def test_dns_comparison_consistent_and_ipv4_ipv6_diff() -> None:
    def _mock_query(
        *,
        nameservers: Sequence[str] | None,
        domain: str,
        record_type: str,
        timeout_seconds: float,
        resolver_id: str,
        resolver_label: str,
        query_iteration: int = 1,
    ) -> DnsQueryRecord:
        del timeout_seconds
        addrs = ("192.168.1.1",) if nameservers is None else tuple(nameservers)
        if record_type == "AAAA":
            return DnsQueryRecord(
                resolver_id=resolver_id,
                resolver_label=resolver_label,
                resolver_addresses=addrs,
                domain=domain,
                record_type=record_type,
                status=DnsResolutionStatus.NO_ANSWER,
                duration_ms=8.0,
                query_iteration=query_iteration,
            )
        return DnsQueryRecord(
            resolver_id=resolver_id,
            resolver_label=resolver_label,
            resolver_addresses=addrs,
            domain=domain,
            record_type=record_type,
            status=DnsResolutionStatus.SUCCESS,
            records=("93.184.216.34",),
            duration_ms=10.0,
            query_iteration=query_iteration,
        )

    test = DnsComparisonTest(
        domains=("example.com",),
        system_inspector=lambda: ("192.168.1.1",),
        query_fn=_mock_query,
    )
    res = test.execute(run_id="run-1", environment=_dummy_env())
    assert res.status == TestStatus.SUCCESS
    assert res.normalized_data["inconsistencies"] == []
    assert len(res.normalized_data["ipv4_ipv6_differences"]) == 3


def test_dns_comparison_inconsistent_records_warns() -> None:
    def _mock_query(
        *,
        nameservers: Sequence[str] | None,
        domain: str,
        record_type: str,
        timeout_seconds: float,
        resolver_id: str,
        resolver_label: str,
        query_iteration: int = 1,
    ) -> DnsQueryRecord:
        del nameservers, timeout_seconds, query_iteration
        ip = "198.51.100.10" if resolver_id == "system" else "93.184.216.34"
        return DnsQueryRecord(
            resolver_id=resolver_id,
            resolver_label=resolver_label,
            resolver_addresses=("192.168.1.1",),
            domain=domain,
            record_type=record_type,
            status=DnsResolutionStatus.SUCCESS,
            records=(ip,),
            duration_ms=12.0,
        )

    test = DnsComparisonTest(
        domains=("example.com",),
        record_types=("A",),
        system_inspector=lambda: ("192.168.1.1",),
        query_fn=_mock_query,
    )
    res = test.execute(run_id="run-1", environment=_dummy_env())
    assert res.status == TestStatus.WARNING
    assert len(res.normalized_data["inconsistencies"]) == 1
    assert res.normalized_data["inconsistencies"][0]["disjoint"] is True


def test_dns_comparison_system_resolver_unavailable_continues() -> None:
    def _mock_query(
        *,
        nameservers: Sequence[str] | None,
        domain: str,
        record_type: str,
        timeout_seconds: float,
        resolver_id: str,
        resolver_label: str,
        query_iteration: int = 1,
    ) -> DnsQueryRecord:
        del timeout_seconds, query_iteration
        if nameservers is None:
            return DnsQueryRecord(
                resolver_id=resolver_id,
                resolver_label=resolver_label,
                resolver_addresses=(),
                domain=domain,
                record_type=record_type,
                status=DnsResolutionStatus.ERROR,
                error_message="No system DNS configured",
            )
        return DnsQueryRecord(
            resolver_id=resolver_id,
            resolver_label=resolver_label,
            resolver_addresses=tuple(nameservers),
            domain=domain,
            record_type=record_type,
            status=DnsResolutionStatus.SUCCESS,
            records=("93.184.216.34",),
            duration_ms=11.0,
        )

    test = DnsComparisonTest(
        domains=("example.com",),
        record_types=("A",),
        system_inspector=lambda: (),
        query_fn=_mock_query,
    )
    res = test.execute(run_id="run-1", environment=_dummy_env())
    assert res.status == TestStatus.WARNING
    assert res.normalized_data["system_resolvers"] == []
    summaries = {s["resolver_id"]: s for s in res.normalized_data["resolver_summaries"]}
    assert summaries["system"]["failure_count"] == 1
    assert summaries["1.1.1.1"]["success_count"] == 1
    assert summaries["8.8.8.8"]["success_count"] == 1


def test_dns_comparison_cancellation() -> None:
    token = ThreadSafeCancellationToken()
    token.cancel()
    test = DnsComparisonTest()
    res = test.execute(run_id="run-1", environment=_dummy_env(), cancel_token=token)
    assert res.status == TestStatus.CANCELLED
