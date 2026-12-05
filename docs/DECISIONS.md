# Architecture Decision Records

## ADR-001: Desktop-first product

**Status:** Accepted

**Decision:** Build a desktop application first, targeting macOS and
Windows. Linux is a later platform.

**Reason:** Native diagnostics such as ICMP ping and route tracing are
more accessible and reliable from a desktop environment than from a
standard mobile browser.

## ADR-002: PySide6 for desktop UI

**Status:** Proposed

**Decision:** Use PySide6 for the first desktop UI.

**Reason:** Mature Python Qt bindings, cross-platform UI support, and a
clear separation from the diagnostic engine.

**Review trigger:** Reassess if packaging size, native look-and-feel, or
distribution constraints become unacceptable.

## ADR-003: Native commands behind platform adapters

**Status:** Accepted

**Decision:** Use native OS utilities where appropriate, wrapped by
platform adapters and a safe process runner.

**Reason:** The tool should use familiar system-level diagnostic
capabilities while preserving one cross-platform result model.

## ADR-004: No shell interpolation

**Status:** Accepted

**Decision:** All subprocess calls use argument arrays and
`shell=False`, with validated inputs, timeouts, and output limits.

**Reason:** Reduce command-injection and process-control risks.

## ADR-005: Local-first storage

**Status:** Accepted

**Decision:** Store diagnostic history locally using SQLite. No
project-owned cloud backend in MVP.

**Reason:** Reduce infrastructure complexity and privacy exposure.

## ADR-006: Evidence-linked findings

**Status:** Accepted

**Decision:** Findings must reference supporting measurements and
include confidence and limitations.

**Reason:** Avoid misleading users and unsupported ISP fault
attribution.

## ADR-007: CGNAT is an evidence-based assessment

**Status:** Accepted

**Decision:** Do not claim CGNAT is confirmed using traceroute or public
IP alone. Compare WAN IP with public IP when available.

**Reason:** Private hops and address translation can have several
explanations.

## ADR-008: No automatic network changes

**Status:** Accepted

**Decision:** MVP is read-only and does not change DNS, routes, proxies,
firewalls, or router configuration.

**Reason:** Reduce risk and preserve user trust.
