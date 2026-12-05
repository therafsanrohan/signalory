"""Consent-gated HTTPS public IP discovery."""

import ipaddress
import json
from typing import Protocol
from urllib.parse import urlparse

import httpx

from isp_diagnostic.diagnostics.isp.models import PublicIpResult
from isp_diagnostic.domain.models.diagnostic import utc_now
from isp_diagnostic.domain.models.enums import TestStatus
from isp_diagnostic.domain.protocols import CancellationToken

_DEFAULT_PROVIDER_NAME = "ipify"
_DEFAULT_PROVIDER_URL = "https://api64.ipify.org?format=json"
_MAX_RESPONSE_BYTES = 16_384


class PublicIpProvider(Protocol):
    """Replaceable external public IP provider interface."""

    @property
    def provider_name(self) -> str: ...

    @property
    def provider_url(self) -> str: ...

    def fetch(self, *, cancel_token: CancellationToken | None = None) -> PublicIpResult: ...


def _validate_https_url(url: str) -> str:
    parsed = urlparse(url)
    if parsed.scheme.lower() != "https" or not parsed.netloc:
        raise ValueError(f"External provider URL must use HTTPS: {url!r}")
    return url


class HttpsJsonPublicIpProvider:
    """Fetches public IP from an HTTPS JSON endpoint returning `{'ip': '...'}`."""

    def __init__(
        self,
        *,
        provider_name: str = _DEFAULT_PROVIDER_NAME,
        provider_url: str = _DEFAULT_PROVIDER_URL,
        connect_timeout_seconds: float = 3.0,
        total_timeout_seconds: float = 5.0,
        max_response_bytes: int = _MAX_RESPONSE_BYTES,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self._provider_name = provider_name
        self._provider_url = _validate_https_url(provider_url)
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
    def provider_url(self) -> str:
        return self._provider_url

    def fetch(self, *, cancel_token: CancellationToken | None = None) -> PublicIpResult:
        """Execute bounded HTTPS request to discover external public IP."""
        ts = utc_now()
        if cancel_token is not None and cancel_token.is_cancelled():
            return PublicIpResult(
                ip_address=None,
                ip_family="unknown",
                provider_name=self._provider_name,
                provider_url=self._provider_url,
                timestamp=ts,
                status=TestStatus.CANCELLED,
            )

        try:
            with httpx.Client(
                timeout=self._timeout,
                follow_redirects=False,
                transport=self._transport,
            ) as client:
                with client.stream(
                    "GET",
                    self._provider_url,
                    headers={"Accept": "application/json"},
                ) as response:
                    response.raise_for_status()
                    buf = bytearray()
                    for chunk in response.iter_bytes(chunk_size=4096):
                        if cancel_token is not None and cancel_token.is_cancelled():
                            return PublicIpResult(
                                ip_address=None,
                                ip_family="unknown",
                                provider_name=self._provider_name,
                                provider_url=self._provider_url,
                                timestamp=ts,
                                status=TestStatus.CANCELLED,
                            )
                        buf.extend(chunk)
                        if len(buf) > self._max_response_bytes:
                            return PublicIpResult(
                                ip_address=None,
                                ip_family="unknown",
                                provider_name=self._provider_name,
                                provider_url=self._provider_url,
                                timestamp=ts,
                                status=TestStatus.FAILED,
                                error_message="Public IP provider response exceeded size limit.",
                            )
        except httpx.TimeoutException as exc:
            return PublicIpResult(
                ip_address=None,
                ip_family="unknown",
                provider_name=self._provider_name,
                provider_url=self._provider_url,
                timestamp=ts,
                status=TestStatus.FAILED,
                error_message=f"Public IP lookup timed out: {exc}",
            )
        except httpx.HTTPError as exc:
            return PublicIpResult(
                ip_address=None,
                ip_family="unknown",
                provider_name=self._provider_name,
                provider_url=self._provider_url,
                timestamp=ts,
                status=TestStatus.FAILED,
                error_message=f"Public IP lookup HTTP error: {exc}",
            )

        if not buf:
            return PublicIpResult(
                ip_address=None,
                ip_family="unknown",
                provider_name=self._provider_name,
                provider_url=self._provider_url,
                timestamp=ts,
                status=TestStatus.FAILED,
                error_message="Public IP provider returned an empty response.",
            )

        try:
            payload = json.loads(buf.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            return PublicIpResult(
                ip_address=None,
                ip_family="unknown",
                provider_name=self._provider_name,
                provider_url=self._provider_url,
                timestamp=ts,
                status=TestStatus.FAILED,
                error_message=f"Invalid JSON from public IP provider: {exc}",
            )

        if not isinstance(payload, dict) or not isinstance(payload.get("ip"), str):
            return PublicIpResult(
                ip_address=None,
                ip_family="unknown",
                provider_name=self._provider_name,
                provider_url=self._provider_url,
                timestamp=ts,
                status=TestStatus.FAILED,
                error_message="Public IP provider JSON missing string 'ip' field.",
            )

        raw_ip = payload["ip"].strip()
        try:
            addr = ipaddress.ip_address(raw_ip)
        except ValueError:
            return PublicIpResult(
                ip_address=None,
                ip_family="unknown",
                provider_name=self._provider_name,
                provider_url=self._provider_url,
                timestamp=ts,
                status=TestStatus.FAILED,
                error_message=f"Public IP provider returned invalid IP: {raw_ip!r}",
            )

        return PublicIpResult(
            ip_address=str(addr),
            ip_family="ipv6" if addr.version == 6 else "ipv4",
            provider_name=self._provider_name,
            provider_url=self._provider_url,
            timestamp=ts,
            status=TestStatus.SUCCESS,
        )


def discover_public_ip(
    *,
    consent_granted: bool,
    provider: PublicIpProvider | None = None,
    cancel_token: CancellationToken | None = None,
) -> PublicIpResult:
    """Enforce user consent at the service boundary before querying public IP."""
    active_provider = provider if provider is not None else HttpsJsonPublicIpProvider()
    if not consent_granted:
        return PublicIpResult(
            ip_address=None,
            ip_family="unknown",
            provider_name=active_provider.provider_name,
            provider_url=active_provider.provider_url,
            timestamp=utc_now(),
            status=TestStatus.SKIPPED,
            error_message="User consent not granted for external public IP lookup.",
        )
    return active_provider.fetch(cancel_token=cancel_token)
