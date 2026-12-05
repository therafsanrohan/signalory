"""Controlled TCP reachability cross-check probe (no shell, no admin required)."""

import socket
import time
from dataclasses import dataclass

from isp_diagnostic.domain.protocols import CancellationToken


@dataclass(frozen=True)
class TcpProbeResult:
    """Outcome of a single bounded TCP connection attempt."""

    target: str
    port: int
    reachable: bool
    latency_ms: float | None = None
    error_message: str | None = None


def probe_tcp_reachability(
    target: str,
    *,
    port: int = 443,
    timeout_seconds: float = 3.0,
    cancel_token: CancellationToken | None = None,
) -> TcpProbeResult:
    """Attempt a bounded TCP handshake to `target:port` as an ICMP cross-check."""
    if cancel_token is not None and cancel_token.is_cancelled():
        return TcpProbeResult(
            target=target,
            port=port,
            reachable=False,
            error_message="Cancelled before TCP probe.",
        )

    start = time.monotonic()
    try:
        with socket.create_connection((target, port), timeout=timeout_seconds):
            elapsed_ms = (time.monotonic() - start) * 1000.0
            return TcpProbeResult(
                target=target,
                port=port,
                reachable=True,
                latency_ms=elapsed_ms,
            )
    except OSError as exc:
        return TcpProbeResult(
            target=target,
            port=port,
            reachable=False,
            error_message=str(exc),
        )
