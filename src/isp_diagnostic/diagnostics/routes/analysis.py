"""Conservative route interpretation without unsupported ISP blame."""

from collections.abc import Sequence

from isp_diagnostic.diagnostics.routes.models import TracerouteAnalysis, TracerouteHop


def analyze_route(
    hops: Sequence[TracerouteHop],
    *,
    destination: str,
    resolved_ip: str | None,
    max_hops: int,
    timed_out: bool,
    truncated: bool,
) -> TracerouteAnalysis:
    """Analyze parsed traceroute hops conservatively."""
    target_ips = {ip for ip in (resolved_ip, destination) if ip}
    destination_reached = any(
        hop.ip_address in target_ips and hop.responded_probes > 0 for hop in hops
    )
    max_hops_reached = (not destination_reached) and len(hops) >= max_hops

    intermediate_timeouts = False
    later_hop_responded = False
    seen_timeout_hop = False

    for idx, hop in enumerate(hops):
        is_last = idx == len(hops) - 1
        if hop.unanswered_probes > 0 and not is_last:
            intermediate_timeouts = True
        if hop.unanswered_probes > 0 or hop.responded_probes == 0:
            seen_timeout_hop = True
        elif seen_timeout_hop and hop.responded_probes > 0:
            later_hop_responded = True

    unreachable_present = any(bool(hop.unreachable_markers) for hop in hops)

    statements: list[str] = []
    if destination_reached:
        statements.append(
            f"Destination ({resolved_ip or destination}) was reached in {len(hops)} hops."
        )
    elif hops:
        statements.append(
            f"Destination ({resolved_ip or destination}) was not reached within "
            f"{len(hops)} observed hops (limit {max_hops})."
        )
    else:
        statements.append("No traceroute hops could be parsed.")

    if intermediate_timeouts:
        statements.append("Some intermediate hops did not respond to probes.")
    if later_hop_responded:
        statements.append(
            "Later hops responded after earlier non-responsive hop(s), indicating "
            "the earlier hop(s) likely deprioritized or filtered ICMP/UDP replies."
        )
    if unreachable_present:
        statements.append("One or more hops returned an unreachable indication.")
    if timed_out:
        statements.append("Traceroute execution reached its overall timeout before completion.")
    if truncated:
        statements.append("Traceroute output was truncated at the capture limit.")

    limitations: list[str] = [
        "Non-responsive intermediate hops do not prove packet loss or a routing fault.",
        "A timeout at an intermediate or final hop does not prove the destination is offline.",
        "A single traceroute cannot independently identify an ISP-side fault.",
    ]

    return TracerouteAnalysis(
        destination_reached=destination_reached,
        max_hops_reached=max_hops_reached,
        intermediate_timeouts_present=intermediate_timeouts,
        later_hop_responded_after_timeout=later_hop_responded,
        unreachable_indications_present=unreachable_present,
        summary_statements=tuple(statements),
        limitations=tuple(limitations),
    )
