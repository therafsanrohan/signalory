"""Cross-platform parser for macOS and Windows ping/ping6 command outputs."""

import re
from dataclasses import dataclass

_RTT_EXACT_RE = re.compile(r"\btime[=:](\d+(?:\.\d+)?)\s*ms\b", re.IGNORECASE)
_RTT_SUB_MS_RE = re.compile(r"\btime<1\s*ms\b", re.IGNORECASE)
_MAC_SUMMARY_RE = re.compile(
    r"(\d+)\s+packets transmitted,\s+(\d+)\s+(?:packets )?received",
    re.IGNORECASE,
)
_WIN_SUMMARY_RE = re.compile(
    r"Packets:\s+Sent\s*=\s*(\d+),\s*Received\s*=\s*(\d+),\s*Lost\s*=\s*(\d+)",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class ParsedPingOutput:
    """Normalized RTT samples and summary counts parsed from ping output."""

    rtts_ms: tuple[float, ...]
    sent: int | None = None
    received: int | None = None
    sub_ms_estimated: bool = False


def parse_ping_output(output: str) -> ParsedPingOutput:
    """Parse per-probe RTT values and summary counts from macOS or Windows ping output."""
    rtts: list[float] = []
    sub_ms_estimated = False
    sent: int | None = None
    received: int | None = None

    for line in output.splitlines():
        exact = _RTT_EXACT_RE.search(line)
        if exact:
            rtts.append(float(exact.group(1)))
            continue
        if _RTT_SUB_MS_RE.search(line):
            # Windows reports `<1ms` without sub-ms precision; use 0.5 ms bounded estimate.
            rtts.append(0.5)
            sub_ms_estimated = True
            continue

        mac_sum = _MAC_SUMMARY_RE.search(line)
        if mac_sum:
            sent = int(mac_sum.group(1))
            received = int(mac_sum.group(2))
            continue

        win_sum = _WIN_SUMMARY_RE.search(line)
        if win_sum:
            sent = int(win_sum.group(1))
            received = int(win_sum.group(2))

    return ParsedPingOutput(
        rtts_ms=tuple(rtts),
        sent=sent,
        received=received,
        sub_ms_estimated=sub_ms_estimated,
    )
