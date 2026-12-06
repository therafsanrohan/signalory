"""Safe historical comparison between compatible diagnostic sessions."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from isp_diagnostic.application.orchestrator import DiagnosticSessionResult


@dataclass(frozen=True)
class HistoricalComparison:
    """Result of comparing two diagnostic sessions."""

    comparable: bool
    reason: str
    metric_deltas: tuple[str, ...]


def compare_sessions(
    current: DiagnosticSessionResult,
    previous: DiagnosticSessionResult,
) -> HistoricalComparison:
    """Compare two sessions only when their modes/metrics are compatible."""
    if current.mode != previous.mode:
        return HistoricalComparison(
            comparable=False,
            reason=f"Incompatible modes ({current.mode.value} vs {previous.mode.value}).",
            metric_deltas=(),
        )

    deltas: list[str] = []
    for test_id in ("gateway_reachability", "internet_connectivity", "throughput", "bufferbloat"):
        cur_res = current.results.get(test_id)
        prev_res = previous.results.get(test_id)
        if cur_res is None or prev_res is None:
            continue
        for key in ("avg_latency_ms", "jitter_ms", "download_mbps", "upload_mbps"):
            c_val = cur_res.normalized_data.get(key)
            p_val = prev_res.normalized_data.get(key)
            if isinstance(c_val, (int, float)) and isinstance(p_val, (int, float)):
                diff = round(float(c_val) - float(p_val), 2)
                sign = "+" if diff >= 0 else ""
                deltas.append(f"{test_id}.{key}: {p_val} -> {c_val} ({sign}{diff})")

    if not deltas:
        return HistoricalComparison(
            comparable=False,
            reason="No overlapping numeric measurements between sessions.",
            metric_deltas=(),
        )

    return HistoricalComparison(
        comparable=True,
        reason="Compatible sessions compared.",
        metric_deltas=tuple(deltas),
    )
