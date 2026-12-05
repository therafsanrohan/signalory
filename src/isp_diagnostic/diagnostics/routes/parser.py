"""OS-specific parsers for macOS `traceroute` and Windows `tracert` outputs."""

import ipaddress
import re

from isp_diagnostic.diagnostics.routes.models import AddressFamily, TracerouteHop

_MAC_HEADER_RE = re.compile(
    r"^traceroute6?\s+to\s+\S+\s+\(([^)]+)\)",
    re.IGNORECASE,
)
_WIN_HEADER_RE = re.compile(
    r"^Tracing\s+route\s+to\s+\S+(?:\s+\[([^\]]+)\])?",
    re.IGNORECASE,
)
_HOP_START_RE = re.compile(r"^\s*(\d+)\s+(.*)$")
_MAC_RTT_RE = re.compile(r"(\d+(?:\.\d+)?)\s*ms\b", re.IGNORECASE)
_MAC_UNREACH_RE = re.compile(r"![A-Za-z0-9]+")
_WIN_RTT_TOKEN_RE = re.compile(r"^(?:<\s*1|\d+)\s*ms$", re.IGNORECASE)


def _detect_family(ip_str: str | None) -> AddressFamily:
    if not ip_str:
        return AddressFamily.UNKNOWN
    clean = ip_str.split("%", 1)[0]
    try:
        ver = ipaddress.ip_address(clean).version
        return AddressFamily.IPV6 if ver == 6 else AddressFamily.IPV4
    except ValueError:
        return AddressFamily.UNKNOWN


def _is_ip_literal(token: str) -> bool:
    clean = token.strip("()[]").split("%", 1)[0]
    try:
        ipaddress.ip_address(clean)
        return True
    except ValueError:
        return False


def parse_macos_traceroute(
    stdout: str,
    *,
    destination: str,
    probes_per_hop: int = 3,
) -> tuple[str | None, AddressFamily, list[TracerouteHop], list[str]]:
    """Parse macOS `traceroute` / `traceroute6` output into hops."""
    resolved_ip: str | None = None
    family = _detect_family(destination)
    hops: list[TracerouteHop] = []
    warnings: list[str] = []

    for raw_line in stdout.splitlines():
        stripped = raw_line.strip()
        if not stripped:
            continue

        header = _MAC_HEADER_RE.match(stripped)
        if header:
            candidate = header.group(1).strip()
            if _is_ip_literal(candidate):
                resolved_ip = candidate
                family = _detect_family(candidate)
            continue

        hop_match = _HOP_START_RE.match(raw_line)
        if not hop_match:
            continue

        hop_num = int(hop_match.group(1))
        rest = hop_match.group(2).strip()
        tokens = rest.split()

        ip_addr: str | None = None
        hostname: str | None = None
        for idx, tok in enumerate(tokens):
            clean_tok = tok.strip("()")
            if _is_ip_literal(clean_tok):
                ip_addr = clean_tok
                if (
                    idx > 0
                    and not tokens[idx - 1].startswith("*")
                    and not _is_ip_literal(tokens[idx - 1])
                ):
                    hostname = tokens[idx - 1]
                break

        rtts = tuple(float(m.group(1)) for m in _MAC_RTT_RE.finditer(rest))
        stars = tokens.count("*")
        unreach = tuple(_MAC_UNREACH_RE.findall(rest))

        responded = len(rtts)
        unanswered = stars if stars > 0 else max(0, probes_per_hop - responded)

        if ip_addr is not None and family == AddressFamily.UNKNOWN:
            family = _detect_family(ip_addr)

        hops.append(
            TracerouteHop(
                hop_number=hop_num,
                ip_address=ip_addr,
                hostname=hostname,
                rtts_ms=rtts,
                responded_probes=responded,
                unanswered_probes=unanswered,
                unreachable_markers=unreach,
                raw_line=raw_line,
            )
        )

    if stdout.strip() and not hops:
        warnings.append("Traceroute output contained no parseable hop lines.")

    return resolved_ip, family, hops, warnings


def parse_windows_tracert(
    stdout: str,
    *,
    destination: str,
    probes_per_hop: int = 3,
) -> tuple[str | None, AddressFamily, list[TracerouteHop], list[str]]:
    """Parse Windows `tracert` / `tracert -6` output into hops."""
    resolved_ip: str | None = None
    family = _detect_family(destination)
    hops: list[TracerouteHop] = []
    warnings: list[str] = []

    for raw_line in stdout.splitlines():
        stripped = raw_line.strip()
        if not stripped:
            continue

        header = _WIN_HEADER_RE.match(stripped)
        if header:
            if header.group(1):
                candidate = header.group(1).strip()
                if _is_ip_literal(candidate):
                    resolved_ip = candidate
                    family = _detect_family(candidate)
            elif _is_ip_literal(destination):
                resolved_ip = destination
                family = _detect_family(destination)
            continue

        if stripped.lower().startswith(("over a maximum", "trace complete")):
            continue

        hop_match = _HOP_START_RE.match(raw_line)
        if not hop_match:
            continue

        hop_num = int(hop_match.group(1))
        rest = hop_match.group(2).strip()

        # Windows `tracert` formats 3 probe columns followed by IP/hostname or status text.
        rtts_list: list[float] = []
        stars = 0
        # Normalize `<1 ms` -> `<1ms` for token scanning, but extract via regex.
        normalized = re.sub(r"<\s*1\s*ms", "<1ms", rest, flags=re.IGNORECASE)
        normalized = re.sub(r"(\d+)\s+ms\b", r"\1ms", normalized, flags=re.IGNORECASE)
        tokens = normalized.split()

        ip_addr: str | None = None
        hostname: str | None = None
        unreach_markers: list[str] = []

        if "unreachable" in rest.lower():
            unreach_markers.append(rest)

        for idx, tok in enumerate(tokens):
            if tok == "*":
                stars += 1
            elif _WIN_RTT_TOKEN_RE.match(tok):
                if tok.lower().startswith("<1"):
                    rtts_list.append(0.5)
                else:
                    rtts_list.append(float(tok[:-2]))
            else:
                clean_tok = tok.strip("[]")
                if _is_ip_literal(clean_tok) and ip_addr is None:
                    ip_addr = clean_tok
                    if (
                        idx > 0
                        and not _WIN_RTT_TOKEN_RE.match(tokens[idx - 1])
                        and tokens[idx - 1] != "*"
                    ):
                        hostname = tokens[idx - 1]

        responded = len(rtts_list)
        unanswered = stars if stars > 0 else max(0, probes_per_hop - responded)

        if ip_addr is not None and family == AddressFamily.UNKNOWN:
            family = _detect_family(ip_addr)

        hops.append(
            TracerouteHop(
                hop_number=hop_num,
                ip_address=ip_addr,
                hostname=hostname,
                rtts_ms=tuple(rtts_list),
                responded_probes=responded,
                unanswered_probes=unanswered,
                unreachable_markers=tuple(unreach_markers),
                raw_line=raw_line,
            )
        )

    if stdout.strip() and not hops:
        warnings.append("Tracert output contained no parseable hop lines.")

    return resolved_ip, family, hops, warnings
