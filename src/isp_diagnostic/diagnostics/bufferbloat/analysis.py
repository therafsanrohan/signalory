"""Bufferbloat latency-increase calculation and Signalory classification rules."""

from isp_diagnostic.diagnostics.bufferbloat.models import (
    BufferbloatClassification,
    BufferbloatResult,
    PhaseLatencyResult,
)

# Signalory's interpretation thresholds (ms increase over idle median):
# < 15 ms: minimal, 15..50 ms: moderate, 50..150 ms: high, >= 150 ms: severe.
_MODERATE_THRESHOLD_MS = 15.0
_HIGH_THRESHOLD_MS = 50.0
_SEVERE_THRESHOLD_MS = 150.0


def analyze_bufferbloat(
    *,
    target: str,
    target_type: str,
    idle: PhaseLatencyResult,
    download_load: PhaseLatencyResult,
    upload_load: PhaseLatencyResult,
    min_samples_per_phase: int = 3,
) -> BufferbloatResult:
    """Compare idle and loaded median latencies without confusing separate metrics."""
    limitations: list[str] = [
        "Bufferbloat classifications use Signalory's documented thresholds "
        "(<15 ms minimal, 15-50 ms moderate, 50-150 ms high, >=150 ms severe) "
        "and are not a universal industry standard.",
        "Loaded latency can be influenced by Wi-Fi contention, local CPU load, "
        "test-server routing, and ISP queueing.",
    ]

    idle_ok = idle.valid_sample_count >= min_samples_per_phase and idle.median_ms is not None
    dl_ok = (
        download_load.valid_sample_count >= min_samples_per_phase
        and download_load.median_ms is not None
        and download_load.bytes_transferred > 0
    )
    ul_ok = (
        upload_load.valid_sample_count >= min_samples_per_phase
        and upload_load.median_ms is not None
        and upload_load.bytes_transferred > 0
    )

    dl_increase = (
        round(download_load.median_ms - idle.median_ms, 3)
        if (idle.median_ms is not None and download_load.median_ms is not None)
        else None
    )
    ul_increase = (
        round(upload_load.median_ms - idle.median_ms, 3)
        if (idle.median_ms is not None and upload_load.median_ms is not None)
        else None
    )

    if not idle_ok or (not dl_ok and not ul_ok):
        limitations.append(
            f"Insufficient valid latency samples (minimum {min_samples_per_phase} "
            "per phase required) for a reliable bufferbloat classification."
        )
        return BufferbloatResult(
            target=target,
            target_type=target_type,
            idle=idle,
            download_load=download_load,
            upload_load=upload_load,
            download_increase_ms=dl_increase,
            upload_increase_ms=ul_increase,
            reliable=False,
            classification=BufferbloatClassification.INCONCLUSIVE,
            limitations=tuple(limitations),
        )

    increases = [
        inc for inc, ok in ((dl_increase, dl_ok), (ul_increase, ul_ok)) if ok and inc is not None
    ]
    worst_increase = max(increases) if increases else 0.0

    if worst_increase >= _SEVERE_THRESHOLD_MS:
        classification = BufferbloatClassification.SEVERE
    elif worst_increase >= _HIGH_THRESHOLD_MS:
        classification = BufferbloatClassification.HIGH
    elif worst_increase >= _MODERATE_THRESHOLD_MS:
        classification = BufferbloatClassification.MODERATE
    else:
        classification = BufferbloatClassification.MINIMAL

    return BufferbloatResult(
        target=target,
        target_type=target_type,
        idle=idle,
        download_load=download_load,
        upload_load=upload_load,
        download_increase_ms=dl_increase,
        upload_increase_ms=ul_increase,
        reliable=True,
        classification=classification,
        limitations=tuple(limitations),
    )
