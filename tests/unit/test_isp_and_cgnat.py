"""Deterministic unit tests for public IP discovery, ISP/ASN lookup, and CGNAT."""

import httpx
import pytest

from isp_diagnostic.application.cancellation import ThreadSafeCancellationToken
from isp_diagnostic.diagnostics.isp import (
    CgnatStatus,
    HttpsIspLookupProvider,
    HttpsJsonPublicIpProvider,
    IspAndCgnatTest,
    PublicIpResult,
    WanIpEvidence,
    WanIpSource,
    assess_cgnat,
    discover_public_ip,
    lookup_isp_metadata,
)
from isp_diagnostic.domain.models.diagnostic import ConsentFlags, utc_now
from isp_diagnostic.domain.models.enums import PlatformType, TestStatus
from isp_diagnostic.domain.models.environment import EnvironmentInfo


def _dummy_env() -> EnvironmentInfo:
    return EnvironmentInfo(
        platform=PlatformType.MACOS,
        os_version="macOS-15.0",
        architecture="arm64",
        app_version="0.1.0",
    )


def test_public_ip_https_enforced() -> None:
    with pytest.raises(ValueError):
        HttpsJsonPublicIpProvider(provider_url="http://api.ipify.org?format=json")
    with pytest.raises(ValueError):
        HttpsIspLookupProvider(url_template="http://ipinfo.io/{ip}/json")


def test_public_ip_consent_denied_makes_no_network_call() -> None:
    called = False

    def _handler(request: httpx.Request) -> httpx.Response:
        nonlocal called
        called = True
        return httpx.Response(200, json={"ip": "203.0.113.10"})

    provider = HttpsJsonPublicIpProvider(transport=httpx.MockTransport(_handler))
    res = discover_public_ip(consent_granted=False, provider=provider)
    assert res.status == TestStatus.SKIPPED
    assert res.ip_address is None
    assert called is False


def test_public_ip_valid_ipv4_and_ipv6_and_no_local_leakage() -> None:
    captured_headers: dict[str, str] = {}

    def _handler_v4(request: httpx.Request) -> httpx.Response:
        captured_headers.update(dict(request.headers))
        assert "192.168." not in str(request.url)
        return httpx.Response(200, json={"ip": "203.0.113.10"})

    res4 = discover_public_ip(
        consent_granted=True,
        provider=HttpsJsonPublicIpProvider(transport=httpx.MockTransport(_handler_v4)),
    )
    assert res4.status == TestStatus.SUCCESS
    assert res4.ip_address == "203.0.113.10"
    assert res4.ip_family == "ipv4"
    assert "x-local-ip" not in {k.lower() for k in captured_headers}

    def _handler_v6(request: httpx.Request) -> httpx.Response:
        del request
        return httpx.Response(200, json={"ip": "2001:db8::42"})

    res6 = discover_public_ip(
        consent_granted=True,
        provider=HttpsJsonPublicIpProvider(transport=httpx.MockTransport(_handler_v6)),
    )
    assert res6.status == TestStatus.SUCCESS
    assert res6.ip_address == "2001:db8::42"
    assert res6.ip_family == "ipv6"


@pytest.mark.parametrize(
    ("status_code", "body"),
    [
        (200, b'{"ip": "not-an-ip"}'),
        (200, b"not-json"),
        (200, b""),
        (503, b"service unavailable"),
    ],
)
def test_public_ip_error_responses(status_code: int, body: bytes) -> None:
    def _handler(request: httpx.Request) -> httpx.Response:
        del request
        return httpx.Response(status_code, content=body)

    res = discover_public_ip(
        consent_granted=True,
        provider=HttpsJsonPublicIpProvider(transport=httpx.MockTransport(_handler)),
    )
    assert res.status == TestStatus.FAILED
    assert res.ip_address is None


def test_public_ip_oversized_response_and_timeout() -> None:
    def _oversized(request: httpx.Request) -> httpx.Response:
        del request
        return httpx.Response(200, content=b'{"ip": "' + b"1" * 500 + b'"}')

    res_big = discover_public_ip(
        consent_granted=True,
        provider=HttpsJsonPublicIpProvider(
            max_response_bytes=64, transport=httpx.MockTransport(_oversized)
        ),
    )
    assert res_big.status == TestStatus.FAILED
    assert "size limit" in (res_big.error_message or "")

    def _timeout(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("timed out", request=request)

    res_to = discover_public_ip(
        consent_granted=True,
        provider=HttpsJsonPublicIpProvider(transport=httpx.MockTransport(_timeout)),
    )
    assert res_to.status == TestStatus.FAILED
    assert "timed out" in (res_to.error_message or "").lower()


def test_public_ip_cancellation() -> None:
    token = ThreadSafeCancellationToken()
    token.cancel()
    res = discover_public_ip(consent_granted=True, cancel_token=token)
    assert res.status == TestStatus.CANCELLED


def test_isp_enrichment_scenarios() -> None:
    def _ok(request: httpx.Request) -> httpx.Response:
        del request
        return httpx.Response(
            200, json={"ip": "203.0.113.10", "org": "AS12345 Example Broadband", "country": "BD"}
        )

    res_ok = lookup_isp_metadata(
        public_ip="203.0.113.10",
        consent_granted=True,
        provider=HttpsIspLookupProvider(transport=httpx.MockTransport(_ok)),
    )
    assert res_ok.status == TestStatus.SUCCESS
    assert res_ok.asn == 12345
    assert res_ok.asn_org == "Example Broadband"
    assert res_ok.country_code == "BD"

    def _missing_org(request: httpx.Request) -> httpx.Response:
        del request
        return httpx.Response(200, json={"ip": "203.0.113.10", "asn": "invalid"})

    res_missing = lookup_isp_metadata(
        public_ip="203.0.113.10",
        consent_granted=True,
        provider=HttpsIspLookupProvider(transport=httpx.MockTransport(_missing_org)),
    )
    assert res_missing.status == TestStatus.WARNING
    assert res_missing.asn is None

    def _rate_limited(request: httpx.Request) -> httpx.Response:
        del request
        return httpx.Response(429, json={"error": "rate limit"})

    res_429 = lookup_isp_metadata(
        public_ip="203.0.113.10",
        consent_granted=True,
        provider=HttpsIspLookupProvider(transport=httpx.MockTransport(_rate_limited)),
    )
    assert res_429.status == TestStatus.WARNING
    assert "429" in (res_429.error_message or "")


def test_cgnat_classification_matrix() -> None:
    pub_v4 = PublicIpResult(
        ip_address="203.0.113.10",
        ip_family="ipv4",
        provider_name="ipify",
        provider_url="https://api64.ipify.org",
        timestamp=utc_now(),
        status=TestStatus.SUCCESS,
    )

    # RFC6598 WAN IP differs from public IP -> CONFIRMED
    res_conf = assess_cgnat(
        wan_evidence=WanIpEvidence(wan_ip="100.64.12.5", source=WanIpSource.USER_PROVIDED),
        public_ip_result=pub_v4,
    )
    assert res_conf.classification == CgnatStatus.CONFIRMED

    # RFC1918 WAN IP differs from public IP -> LIKELY
    res_likely = assess_cgnat(
        wan_evidence=WanIpEvidence(wan_ip="192.168.100.2", source=WanIpSource.USER_PROVIDED),
        public_ip_result=pub_v4,
    )
    assert res_likely.classification == CgnatStatus.LIKELY

    # Globally routable WAN IP matches public IP -> NOT_DETECTED
    pub_global = PublicIpResult(
        ip_address="93.184.216.34",
        ip_family="ipv4",
        provider_name="ipify",
        provider_url="https://api64.ipify.org",
        timestamp=utc_now(),
        status=TestStatus.SUCCESS,
    )
    res_not = assess_cgnat(
        wan_evidence=WanIpEvidence(wan_ip="93.184.216.34", source=WanIpSource.ROUTER_INTEGRATION),
        public_ip_result=pub_global,
    )
    assert res_not.classification == CgnatStatus.NOT_DETECTED

    # Globally routable WAN IP differs from public IP -> INCONCLUSIVE (conflicting)
    res_conflict = assess_cgnat(
        wan_evidence=WanIpEvidence(wan_ip="93.184.216.35", source=WanIpSource.USER_PROVIDED),
        public_ip_result=pub_global,
    )
    assert res_conflict.classification == CgnatStatus.INCONCLUSIVE

    # WAN IP unavailable -> INCONCLUSIVE
    res_no_wan = assess_cgnat(
        wan_evidence=WanIpEvidence(source=WanIpSource.UNAVAILABLE),
        public_ip_result=pub_v4,
    )
    assert res_no_wan.classification == CgnatStatus.INCONCLUSIVE

    # Invalid WAN IP -> INCONCLUSIVE
    res_bad_wan = assess_cgnat(
        wan_evidence=WanIpEvidence(wan_ip="not-an-ip", source=WanIpSource.USER_PROVIDED),
        public_ip_result=pub_v4,
    )
    assert res_bad_wan.classification == CgnatStatus.INCONCLUSIVE

    # IPv6-only evidence -> INCONCLUSIVE
    pub_v6 = PublicIpResult(
        ip_address="2001:db8::1",
        ip_family="ipv6",
        provider_name="ipify",
        provider_url="https://api64.ipify.org",
        timestamp=utc_now(),
        status=TestStatus.SUCCESS,
    )
    res_v6 = assess_cgnat(
        wan_evidence=WanIpEvidence(wan_ip="2001:db8::1", source=WanIpSource.USER_PROVIDED),
        public_ip_result=pub_v6,
    )
    assert res_v6.classification == CgnatStatus.INCONCLUSIVE


def test_isp_and_cgnat_test_retains_public_ip_if_enrichment_fails() -> None:
    pub_provider = HttpsJsonPublicIpProvider(
        transport=httpx.MockTransport(lambda _r: httpx.Response(200, json={"ip": "203.0.113.10"}))
    )
    isp_provider = HttpsIspLookupProvider(
        transport=httpx.MockTransport(lambda _r: httpx.Response(503, text="down"))
    )
    test = IspAndCgnatTest(
        consent_flags=ConsentFlags(external_ip_lookup=True),
        wan_evidence=WanIpEvidence(wan_ip="100.64.0.5", source=WanIpSource.USER_PROVIDED),
        public_ip_provider=pub_provider,
        isp_provider=isp_provider,
    )
    res = test.execute(run_id="r1", environment=_dummy_env())
    assert res.status == TestStatus.WARNING
    assert res.normalized_data["public_ip"]["ip_address"] == "203.0.113.10"
    assert res.normalized_data["cgnat"]["classification"] == CgnatStatus.CONFIRMED.value
