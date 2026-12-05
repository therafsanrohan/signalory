"""Pure, OS-independent latency, packet-response loss, and jitter calculations."""

import math
import statistics
from collections.abc import Sequence
from dataclasses import dataclass


@dataclass(frozen=True)
class PingSampleSummary:
    """Statistical summary of probe responses for a single target."""

    sent: int
    received: int
    timed_out: int
    loss_percent: float
    min_ms: float | None
    max_ms: float | None
    mean_ms: float | None
    median_ms: float | None
    p95_ms: float | None
    jitter_ms: float | None
    jitter_sample_count: int
    jitter_reliable: bool
    jitter_method: str = "mean_absolute_difference_consecutive"


def calculate_probe_loss_percent(sent: int, received: int) -> float:
    """Calculate ICMP probe-response loss percentage: `(sent - received) / sent * 100`."""
    if sent <= 0:
        raise ValueError("sent must be a positive integer.")
    if received < 0 or received > sent:
        raise ValueError(f"received ({received}) must be between 0 and sent ({sent}).")
    return ((sent - received) / sent) * 100.0


def calculate_percentile(sorted_values: Sequence[float], pct: float) -> float:
    """Calculate linear-interpolated percentile (0..100) from sorted values."""
    if not sorted_values:
        raise ValueError("sorted_values must not be empty.")
    if not 0.0 <= pct <= 100.0:
        raise ValueError("pct must be between 0 and 100.")
    if len(sorted_values) == 1:
        return sorted_values[0]

    rank = (pct / 100.0) * (len(sorted_values) - 1)
    lower = math.floor(rank)
    upper = math.ceil(rank)
    if lower == upper:
        return sorted_values[lower]
    fraction = rank - lower
    return sorted_values[lower] + fraction * (sorted_values[upper] - sorted_values[lower])


def calculate_jitter_mad(rtts_ms: Sequence[float]) -> tuple[float | None, int]:
    """Calculate jitter as Mean Absolute Difference (MAD) of consecutive valid RTTs.

    Formula:
        jitter = (1 / (N - 1)) * sum(|RTT[i] - RTT[i - 1]| for i in 1..N-1)

    Missing/timed-out probes are omitted from `rtts_ms` rather than imputed.
    Returns `(None, 0)` when fewer than 2 valid RTT samples are available.
    """
    if len(rtts_ms) < 2:
        return None, 0
    diffs = [abs(rtts_ms[i] - rtts_ms[i - 1]) for i in range(1, len(rtts_ms))]
    return sum(diffs) / len(diffs), len(diffs)


def summarize_rtt_samples(
    sent: int,
    rtts_ms: Sequence[float],
    *,
    min_jitter_samples: int = 4,
) -> PingSampleSummary:
    """Summarize RTT samples for a single target without mixing targets."""
    received = len(rtts_ms)
    if received > sent:
        sent = received
    timed_out = max(0, sent - received)
    loss_percent = calculate_probe_loss_percent(sent, received)

    if not rtts_ms:
        return PingSampleSummary(
            sent=sent,
            received=0,
            timed_out=timed_out,
            loss_percent=loss_percent,
            min_ms=None,
            max_ms=None,
            mean_ms=None,
            median_ms=None,
            p95_ms=None,
            jitter_ms=None,
            jitter_sample_count=0,
            jitter_reliable=False,
        )

    sorted_rtts = sorted(rtts_ms)
    jitter_ms, jitter_pairs = calculate_jitter_mad(rtts_ms)
    return PingSampleSummary(
        sent=sent,
        received=received,
        timed_out=timed_out,
        loss_percent=loss_percent,
        min_ms=sorted_rtts[0],
        max_ms=sorted_rtts[-1],
        mean_ms=statistics.fmean(sorted_rtts),
        median_ms=statistics.median(sorted_rtts),
        p95_ms=calculate_percentile(sorted_rtts, 95.0),
        jitter_ms=jitter_ms,
        jitter_sample_count=jitter_pairs,
        jitter_reliable=received >= min_jitter_samples,
    )
