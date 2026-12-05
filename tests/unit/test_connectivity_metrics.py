"""Unit tests for pure latency, packet-response loss, jitter math, and ping parsers."""

import pytest

from isp_diagnostic.diagnostics.connectivity.metrics import (
    calculate_jitter_mad,
    calculate_percentile,
    calculate_probe_loss_percent,
    summarize_rtt_samples,
)
from isp_diagnostic.diagnostics.connectivity.ping_parser import parse_ping_output


def test_probe_loss_percent_calculations() -> None:
    assert calculate_probe_loss_percent(10, 10) == 0.0
    assert calculate_probe_loss_percent(10, 8) == 20.0
    assert calculate_probe_loss_percent(5, 0) == 100.0
    with pytest.raises(ValueError):
        calculate_probe_loss_percent(0, 0)
    with pytest.raises(ValueError):
        calculate_probe_loss_percent(5, 6)


def test_jitter_mad_calculation_and_insufficient_samples() -> None:
    assert calculate_jitter_mad([]) == (None, 0)
    assert calculate_jitter_mad([10.0]) == (None, 0)

    # |12 - 10| + |15 - 12| + |11 - 15| = 2 + 3 + 4 = 9 -> 9 / 3 = 3.0
    jitter, pairs = calculate_jitter_mad([10.0, 12.0, 15.0, 11.0])
    assert pairs == 3
    assert jitter == pytest.approx(3.0)


def test_summarize_rtt_samples_reliability_threshold() -> None:
    small = summarize_rtt_samples(5, [10.0, 12.0], min_jitter_samples=4)
    assert small.received == 2
    assert small.timed_out == 3
    assert small.loss_percent == pytest.approx(60.0)
    assert small.jitter_ms == pytest.approx(2.0)
    assert small.jitter_reliable is False

    reliable = summarize_rtt_samples(4, [10.0, 12.0, 14.0, 16.0], min_jitter_samples=4)
    assert reliable.jitter_reliable is True
    assert reliable.min_ms == 10.0
    assert reliable.max_ms == 16.0
    assert reliable.mean_ms == pytest.approx(13.0)
    assert reliable.median_ms == pytest.approx(13.0)


def test_calculate_percentile() -> None:
    assert calculate_percentile([5.0], 95.0) == 5.0
    assert calculate_percentile([10.0, 20.0, 30.0, 40.0], 50.0) == pytest.approx(25.0)
    with pytest.raises(ValueError):
        calculate_percentile([], 95.0)


def test_parse_macos_ping_output() -> None:
    sample = (
        "PING 1.1.1.1 (1.1.1.1): 56 data bytes\n"
        "64 bytes from 1.1.1.1: icmp_seq=0 ttl=57 time=12.400 ms\n"
        "Request timeout for icmp_seq 1\n"
        "64 bytes from 1.1.1.1: icmp_seq=2 ttl=57 time=14.600 ms\n"
        "\n--- 1.1.1.1 ping statistics ---\n"
        "3 packets transmitted, 2 packets received, 33.3% packet loss\n"
    )
    parsed = parse_ping_output(sample)
    assert parsed.sent == 3
    assert parsed.received == 2
    assert parsed.rtts_ms == (12.4, 14.6)
    assert parsed.sub_ms_estimated is False


def test_parse_windows_ping_output_with_sub_ms() -> None:
    sample = (
        "\nPinging 192.168.1.1 with 32 bytes of data:\n"
        "Reply from 192.168.1.1: bytes=32 time<1ms TTL=64\n"
        "Reply from 192.168.1.1: bytes=32 time=2ms TTL=64\n"
        "Request timed out.\n"
        "\nPing statistics for 192.168.1.1:\n"
        "    Packets: Sent = 3, Received = 2, Lost = 1 (33% loss),\n"
    )
    parsed = parse_ping_output(sample)
    assert parsed.sent == 3
    assert parsed.received == 2
    assert parsed.rtts_ms == (0.5, 2.0)
    assert parsed.sub_ms_estimated is True
