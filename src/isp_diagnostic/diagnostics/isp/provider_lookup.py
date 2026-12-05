"""Consent-gated HTTPS ISP and ASN metadata enrichment."""

import ipaddress
import json
import re
from typing import Protocol
from urllib.parse import urlparse

import httpx

from isp_diagnostic.diagnostics.isp.models import IspEnrichmentResult
from isp_diagnostic.domain.models.diagnostic import utc_now
from isp_diagnostic.domain.models.enums import TestStatus
from isp_diagnostic.domain.protocols import CancellationToken

_DEFAULT_ISP_PROVIDER_NAME = "ipinfo.io"
_DEFAULT_ISP_URL_TEMPLATE = "https://ipinfo.io/{ip}/json"
_MAX_RESPONSE_BYTES = 32_768
_ORG_ASN_RE = re.compile(r"^AS(\d+)\s+(.+)$", re.IGNORECASE)


class IspLookupProvider(Protocol):
    """Replaceable external ISP/ASN enrichment provider interface."""

    @property
    def provider_name(self) -> str: ...

    @property
    def url_template(self) -> str: ...

    def lookup(
        self,
        public_ip: str,
        *,
        cancel_token: CancellationToken | None = None,
    ) -> IspEnrichmentResult: ...


def _validate_https_template(template: str) -> str:
    parsed = urlparse(template.format(ip="1.1.1.1"))
    if parsed.scheme.lower() != "https" or not parsed.netloc:
        raise ValueError(f"ISP lookup URL template must use HTTPS: {template!r}")
    return template


class HttpsIspLookupProvider:
    """Fetches ISP/ASN metadata from an HTTPS JSON endpoint (e.g. ipinfo.io)."""

    def __init__(
        self,
        *,
        provider_name: str = _DEFAULT_ISP_PROVIDER_NAME,
        url_template: str = _DEFAULT_ISP_URL_TEMPLATE,
        connect_timeout_seconds: float = 3.0,
        total_timeout_seconds: float = 5.0,
        max_response_bytes: int = _MAX_RESPONSE_BYTES,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self._provider_name = provider_name
        self._url_template = _validate_https_template(url_template)
        self._timeout = httpx.Timeout(
            total_timeout_seconds,
            connect=connect_timeout_seconds,
        )
        self._max_response_bytes = max_response_bytes
        self._transport = transport

    @property
    def provider_name(self) -> str:
        return self._provider_name

    @property
    def url_template(self) -> str:
        return self._url_template

    def lookup(
        self,
        public_ip: str,
        *,
        cancel_token: CancellationToken | None = None,
    ) -> IspEnrichmentResult:
        """Query ISP/ASN metadata for `public_ip` over HTTPS."""
        ts = utc_now()
        addr = ipaddress.ip_address(public_ip.strip())
        url = self._url_template.format(ip=str(addr))

        if cancel_token is not None and cancel_token.is_cancelled():
            return IspEnrichmentResult(
                isp_name=None,
                asn=None,
                asn_org=None,
                country_code=None,
                provider_name=self._provider_name,
                provider_url=url,
                timestamp=ts,
                status=TestStatus.CANCELLED,
            )

        try:
            with httpx.Client(
                timeout=self._timeout,
                follow_redirects=False,
                transport=self._transport,
            ) as client:
                with client.stream("GET", url, headers={"Accept": "application/json"}) as resp:
                    if resp.status_code == 429:
                        return IspEnrichmentResult(
                            isp_name=None,
                            asn=None,
                            asn_org=None,
                            country_code=None,
                            provider_name=self._provider_name,
                            provider_url=url,
                            timestamp=ts,
                            status=TestStatus.WARNING,
                            error_message="ISP lookup provider rate limit exceeded (HTTP 429).",
                        )
                    resp.raise_for_status()
                    buf = bytearray()
                    for chunk in resp.iter_bytes(chunk_size=4096):
                        if cancel_token is not None and cancel_token.is_cancelled():
                            return IspEnrichmentResult(
                                isp_name=None,
                                asn=None,
                                asn_org=None,
                                country_code=None,
                                provider_name=self._provider_name,
                                provider_url=url,
                                timestamp=ts,
                                status=TestStatus.CANCELLED,
                            )
                        buf.extend(chunk)
                        if len(buf) > self._max_response_bytes:
                            return IspEnrichmentResult(
                                isp_name=None,
                                asn=None,
                                asn_org=None,
                                country_code=None,
                                provider_name=self._provider_name,
                                provider_url=url,
                                timestamp=ts,
                                status=TestStatus.WARNING,
                                error_message="ISP lookup response exceeded size limit.",
                            )
        except httpx.TimeoutException as exc:
            return IspEnrichmentResult(
                isp_name=None,
                asn=None,
                asn_org=None,
                country_code=None,
                provider_name=self._provider_name,
                provider_url=url,
                timestamp=ts,
                status=TestStatus.WARNING,
                error_message=f"ISP lookup timed out: {exc}",
            )
        except httpx.HTTPError as exc:
            return IspEnrichmentResult(
                isp_name=None,
                asn=None,
                asn_org=None,
                country_code=None,
                provider_name=self._provider_name,
                provider_url=url,
                timestamp=ts,
                status=TestStatus.WARNING,
                error_message=f"ISP lookup HTTP error: {exc}",
            )

        try:
            payload = json.loads(buf.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            return IspEnrichmentResult(
                isp_name=None,
                asn=None,
                asn_org=None,
                country_code=None,
                provider_name=self._provider_name,
                provider_url=url,
                timestamp=ts,
                status=TestStatus.WARNING,
                error_message=f"Invalid JSON from ISP lookup provider: {exc}",
            )

        if not isinstance(payload, dict):
            return IspEnrichmentResult(
                isp_name=None,
                asn=None,
                asn_org=None,
                country_code=None,
                provider_name=self._provider_name,
                provider_url=url,
                timestamp=ts,
                status=TestStatus.WARNING,
                error_message="ISP lookup provider returned non-object JSON.",
            )

        raw_org = payload.get("org")
        asn: int | None = None
        asn_org: str | None = None
        if isinstance(raw_org, str) and raw_org.strip():
            match = _ORG_ASN_RE.match(raw_org.strip())
            if match:
                asn = int(match.group(1))
                asn_org = match.group(2).strip()
            else:
                asn_org = raw_org.strip()

        raw_asn = payload.get("asn")
        if asn is None and raw_asn is not None:
            if isinstance(raw_asn, int) and raw_asn > 0:
                asn = raw_asn
            elif isinstance(raw_asn, str) and raw_asn.upper().lstrip("AS").isdigit():
                parsed_asn = int(raw_asn.upper().lstrip("AS"))
                if parsed_asn > 0:
                    asn = parsed_asn

        country = payload.get("country")
        country_code = (
            country.strip().upper()
            if isinstance(country, str) and len(country.strip()) == 2
            else None
        )

        isp_name = payload.get("isp")
        resolved_isp = (
            isp_name.strip() if isinstance(isp_name, str) and isp_name.strip() else asn_org
        )

        return IspEnrichmentResult(
            isp_name=resolved_isp,
            asn=asn,
            asn_org=asn_org,
            country_code=country_code,
            provider_name=self._provider_name,
            provider_url=url,
            timestamp=ts,
            status=TestStatus.SUCCESS if (resolved_isp or asn) else TestStatus.WARNING,
            error_message=None if (resolved_isp or asn) else "Organization/ASN missing.",
        )


def lookup_isp_metadata(
    *,
    public_ip: str,
    consent_granted: bool,
    provider: IspLookupProvider | None = None,
    cancel_token: CancellationToken | None = None,
) -> IspEnrichmentResult:
    """Enforce user consent at the service boundary before querying ISP/ASN metadata."""
    active_provider = provider if provider is not None else HttpsIspLookupProvider()
    if not consent_granted:
        return IspEnrichmentResult(
            isp_name=None,
            asn=None,
            asn_org=None,
            country_code=None,
            provider_name=active_provider.provider_name,
            provider_url=active_provider.url_template,
            timestamp=utc_now(),
            status=TestStatus.SKIPPED,
            error_message="User consent not granted for external ISP/ASN lookup.",
        )
    return active_provider.lookup(public_ip, cancel_token=cancel_token)
