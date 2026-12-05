"""Interchangeable HTTPS throughput provider (default: Cloudflare Speed Test)."""

import time
from collections.abc import Iterator
from typing import Protocol
from urllib.parse import urlparse

import httpx

from isp_diagnostic.diagnostics.throughput.models import (
    ThroughputLimits,
    TransferDirection,
    TransferMeasurement,
    calculate_mbps,
)
from isp_diagnostic.domain.models.diagnostic import utc_now
from isp_diagnostic.domain.models.enums import TestStatus
from isp_diagnostic.domain.protocols import CancellationToken

_DEFAULT_PROVIDER_NAME = "cloudflare_speed"
_DEFAULT_DOWNLOAD_URL = "https://speed.cloudflare.com/__down"
_DEFAULT_UPLOAD_URL = "https://speed.cloudflare.com/__up"


class ThroughputProvider(Protocol):
    """Interchangeable provider interface for bounded download/upload tests."""

    @property
    def provider_name(self) -> str: ...

    def measure_download(
        self,
        *,
        limits: ThroughputLimits,
        cancel_token: CancellationToken | None = None,
    ) -> TransferMeasurement: ...

    def measure_upload(
        self,
        *,
        limits: ThroughputLimits,
        cancel_token: CancellationToken | None = None,
    ) -> TransferMeasurement: ...


def _validate_https(url: str) -> str:
    parsed = urlparse(url)
    if parsed.scheme.lower() != "https" or not parsed.netloc:
        raise ValueError(f"Throughput provider URL must use HTTPS: {url!r}")
    return url


def _iter_upload_chunks(
    total_bytes: int,
    *,
    chunk_size: int = 65_536,
    deadline: float,
    cancel_token: CancellationToken | None,
    sent_counter: list[int],
) -> Iterator[bytes]:
    payload_chunk = b"0" * chunk_size
    remaining = total_bytes
    while remaining > 0:
        if cancel_token is not None and cancel_token.is_cancelled():
            break
        if time.monotonic() >= deadline:
            break
        to_send = min(chunk_size, remaining)
        data = payload_chunk if to_send == chunk_size else b"0" * to_send
        sent_counter[0] += to_send
        remaining -= to_send
        yield data


class CloudflareThroughputProvider:
    """Bounded HTTPS single-stream throughput provider using Cloudflare endpoints."""

    def __init__(
        self,
        *,
        provider_name: str = _DEFAULT_PROVIDER_NAME,
        download_url: str = _DEFAULT_DOWNLOAD_URL,
        upload_url: str = _DEFAULT_UPLOAD_URL,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self._provider_name = provider_name
        self._download_url = _validate_https(download_url)
        self._upload_url = _validate_https(upload_url)
        self._transport = transport

    @property
    def provider_name(self) -> str:
        return self._provider_name

    def measure_download(
        self,
        *,
        limits: ThroughputLimits,
        cancel_token: CancellationToken | None = None,
    ) -> TransferMeasurement:
        """Execute a bounded HTTPS download and compute Mbps from actual bytes."""
        ts = utc_now()
        if cancel_token is not None and cancel_token.is_cancelled():
            return TransferMeasurement(
                direction=TransferDirection.DOWNLOAD,
                status=TestStatus.CANCELLED,
                mbps=None,
                bytes_transferred=0,
                elapsed_seconds=0.0,
                provider_name=self._provider_name,
                server_identity=None,
                timestamp=ts,
            )

        timeout = httpx.Timeout(limits.request_timeout_seconds, connect=3.0)
        start = time.monotonic()
        deadline = start + limits.max_duration_seconds
        bytes_received = 0
        partial = False
        server_id: str | None = None

        try:
            with httpx.Client(
                timeout=timeout,
                follow_redirects=False,
                transport=self._transport,
            ) as client:
                with client.stream(
                    "GET",
                    self._download_url,
                    params={"bytes": str(limits.max_download_bytes)},
                ) as response:
                    response.raise_for_status()
                    server_id = response.headers.get("cf-ray") or response.headers.get("server")
                    for chunk in response.iter_bytes(chunk_size=65_536):
                        if cancel_token is not None and cancel_token.is_cancelled():
                            elapsed = max(1e-6, time.monotonic() - start)
                            return TransferMeasurement(
                                direction=TransferDirection.DOWNLOAD,
                                status=TestStatus.CANCELLED,
                                mbps=None,
                                bytes_transferred=bytes_received,
                                elapsed_seconds=elapsed,
                                provider_name=self._provider_name,
                                server_identity=server_id,
                                timestamp=ts,
                                partial=True,
                            )
                        bytes_received += len(chunk)
                        if bytes_received >= limits.max_download_bytes:
                            bytes_received = limits.max_download_bytes
                            break
                        if time.monotonic() >= deadline:
                            partial = True
                            break
        except httpx.TimeoutException as exc:
            elapsed = max(1e-6, time.monotonic() - start)
            return TransferMeasurement(
                direction=TransferDirection.DOWNLOAD,
                status=TestStatus.FAILED,
                mbps=None,
                bytes_transferred=bytes_received,
                elapsed_seconds=elapsed,
                provider_name=self._provider_name,
                server_identity=server_id,
                timestamp=ts,
                partial=bytes_received > 0,
                error_message=f"Download timed out: {exc}",
            )
        except httpx.HTTPError as exc:
            elapsed = max(1e-6, time.monotonic() - start)
            return TransferMeasurement(
                direction=TransferDirection.DOWNLOAD,
                status=TestStatus.FAILED,
                mbps=None,
                bytes_transferred=bytes_received,
                elapsed_seconds=elapsed,
                provider_name=self._provider_name,
                server_identity=server_id,
                timestamp=ts,
                partial=bytes_received > 0,
                error_message=f"Download HTTP error: {exc}",
            )

        elapsed = time.monotonic() - start
        if bytes_received == 0 or elapsed <= 0:
            return TransferMeasurement(
                direction=TransferDirection.DOWNLOAD,
                status=TestStatus.FAILED,
                mbps=None,
                bytes_transferred=bytes_received,
                elapsed_seconds=max(0.0, elapsed),
                provider_name=self._provider_name,
                server_identity=server_id,
                timestamp=ts,
                error_message="Download transferred 0 bytes.",
            )

        mbps = calculate_mbps(bytes_received, elapsed)
        return TransferMeasurement(
            direction=TransferDirection.DOWNLOAD,
            status=TestStatus.WARNING if partial else TestStatus.SUCCESS,
            mbps=round(mbps, 3),
            bytes_transferred=bytes_received,
            elapsed_seconds=round(elapsed, 4),
            provider_name=self._provider_name,
            server_identity=server_id,
            timestamp=ts,
            partial=partial,
            limitations=(
                "Single-stream HTTPS transfer; reflects path to provider edge, "
                "not a guaranteed maximum ISP plan speed.",
            ),
        )

    def measure_upload(
        self,
        *,
        limits: ThroughputLimits,
        cancel_token: CancellationToken | None = None,
    ) -> TransferMeasurement:
        """Execute a bounded HTTPS upload and compute Mbps from actual bytes."""
        ts = utc_now()
        if cancel_token is not None and cancel_token.is_cancelled():
            return TransferMeasurement(
                direction=TransferDirection.UPLOAD,
                status=TestStatus.CANCELLED,
                mbps=None,
                bytes_transferred=0,
                elapsed_seconds=0.0,
                provider_name=self._provider_name,
                server_identity=None,
                timestamp=ts,
            )

        timeout = httpx.Timeout(limits.request_timeout_seconds, connect=3.0)
        start = time.monotonic()
        deadline = start + limits.max_duration_seconds
        sent_counter = [0]
        server_id: str | None = None

        try:
            with httpx.Client(
                timeout=timeout,
                follow_redirects=False,
                transport=self._transport,
            ) as client:
                response = client.post(
                    self._upload_url,
                    content=_iter_upload_chunks(
                        limits.max_upload_bytes,
                        deadline=deadline,
                        cancel_token=cancel_token,
                        sent_counter=sent_counter,
                    ),
                    headers={"Content-Type": "application/octet-stream"},
                )
                if cancel_token is not None and cancel_token.is_cancelled():
                    elapsed = max(1e-6, time.monotonic() - start)
                    return TransferMeasurement(
                        direction=TransferDirection.UPLOAD,
                        status=TestStatus.CANCELLED,
                        mbps=None,
                        bytes_transferred=sent_counter[0],
                        elapsed_seconds=elapsed,
                        provider_name=self._provider_name,
                        server_identity=server_id,
                        timestamp=ts,
                        partial=True,
                    )
                response.raise_for_status()
                server_id = response.headers.get("cf-ray") or response.headers.get("server")
        except httpx.TimeoutException as exc:
            elapsed = max(1e-6, time.monotonic() - start)
            return TransferMeasurement(
                direction=TransferDirection.UPLOAD,
                status=TestStatus.FAILED,
                mbps=None,
                bytes_transferred=sent_counter[0],
                elapsed_seconds=elapsed,
                provider_name=self._provider_name,
                server_identity=server_id,
                timestamp=ts,
                partial=sent_counter[0] > 0,
                error_message=f"Upload timed out: {exc}",
            )
        except httpx.HTTPError as exc:
            elapsed = max(1e-6, time.monotonic() - start)
            return TransferMeasurement(
                direction=TransferDirection.UPLOAD,
                status=TestStatus.FAILED,
                mbps=None,
                bytes_transferred=sent_counter[0],
                elapsed_seconds=elapsed,
                provider_name=self._provider_name,
                server_identity=server_id,
                timestamp=ts,
                partial=sent_counter[0] > 0,
                error_message=f"Upload HTTP error: {exc}",
            )

        elapsed = time.monotonic() - start
        bytes_sent = sent_counter[0]
        if bytes_sent == 0 or elapsed <= 0:
            return TransferMeasurement(
                direction=TransferDirection.UPLOAD,
                status=TestStatus.FAILED,
                mbps=None,
                bytes_transferred=bytes_sent,
                elapsed_seconds=max(0.0, elapsed),
                provider_name=self._provider_name,
                server_identity=server_id,
                timestamp=ts,
                error_message="Upload transferred 0 bytes.",
            )

        partial = bytes_sent < limits.max_upload_bytes
        mbps = calculate_mbps(bytes_sent, elapsed)
        return TransferMeasurement(
            direction=TransferDirection.UPLOAD,
            status=TestStatus.WARNING if partial else TestStatus.SUCCESS,
            mbps=round(mbps, 3),
            bytes_transferred=bytes_sent,
            elapsed_seconds=round(elapsed, 4),
            provider_name=self._provider_name,
            server_identity=server_id,
            timestamp=ts,
            partial=partial,
            limitations=(
                "Single-stream HTTPS transfer; reflects path to provider edge, "
                "not a guaranteed maximum ISP plan speed.",
            ),
        )
