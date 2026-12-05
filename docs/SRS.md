# Software Requirements Specification (SRS)

**Product:** ISP Diagnostic\
**Version:** 0.1\
**Status:** Draft for implementation planning

## 1. Purpose

This SRS defines the functional, non-functional, platform, privacy, and
acceptance requirements for a desktop application that diagnoses
internet connectivity using native operating-system commands and
application-level network probes.

## 2. Scope

The MVP targets macOS and Windows. Linux is a planned subsequent
platform. The app must provide a graphical interface, execute supported
diagnostics, normalize measurements, explain findings, and export a
user-reviewed ISP support report.

## 3. Definitions

-   **Gateway:** The local router or next-hop address used by the
    device.
-   **Public IP:** The externally visible IP address observed by a
    remote service.
-   **WAN IP:** The address assigned to the router's internet-facing
    interface. The app may not be able to read this without router
    integration.
-   **CGNAT:** Carrier-grade NAT, commonly associated with RFC 6598
    shared address space `100.64.0.0/10`.
-   **Packet loss:** Proportion of probes that did not receive a
    response within the configured timeout. A missing ICMP response is
    not always proof that the packet was dropped in transit.
-   **Jitter:** Variation in measured packet delay, calculated using a
    documented estimator.
-   **Bufferbloat:** Excess latency under load compared with idle
    latency.
-   **Finding:** A rule-based interpretation linked to measurement
    evidence.
-   **Diagnostic run:** One user-initiated collection session.

## 4. Assumptions and constraints

-   The application runs with normal user permissions by default.
-   Some tests may be unavailable because of OS version, firewall,
    endpoint policy, VPN, or missing utilities.
-   The application must not request administrator/root privileges
    unless a specific feature truly requires them and the need is
    explained.
-   The application cannot guarantee access to router WAN IP without
    router integration or user-provided information.
-   ISP/ASN lookup may require an external service and internet access.
-   Test server selection and speed-test provider terms must be reviewed
    before release.
-   Results represent conditions during the test window, not a permanent
    guarantee.

## 5. Functional requirements

Priority: **P0** = required for MVP; **P1** = desirable for MVP; **P2**
= later.

### FR-001: Application startup (P0)

The app shall launch without requiring a terminal window and shall
display a clear error if a required runtime capability is unavailable.

**Acceptance:** App starts on supported OS versions; missing utilities
are reported as capability warnings, not fatal errors.

### FR-002: Platform capability detection (P0)

The app shall identify OS, OS version, architecture, available commands,
and supported test capabilities.

**Acceptance:** Capability report identifies available and unavailable
tests before a run.

### FR-003: Network interface discovery (P0)

The app shall list active network interfaces and identify the likely
default route and gateway.

**Acceptance:** User can inspect selected interface, local address,
gateway, and discovery method. Ambiguous cases are labelled.

### FR-004: Gateway reachability (P0)

The app shall probe the detected gateway using supported methods and
record latency, response count, loss estimate, and raw output.

**Acceptance:** A missing gateway response is reported as "no response
observed", not automatically "router faulty".

### FR-005: Internet reachability and latency (P0)

The app shall probe multiple independent targets and record per-target
latency, response count, timeout count, and timestamps.

**Acceptance:** At least two configurable targets are used;
target-specific failures remain separate.

### FR-006: Packet loss estimate (P0)

The app shall calculate response-based loss per target using `sent`,
`received`, and `timed_out` counts.

**Acceptance:** The report displays sample count and test duration with
the percentage. It must not merge target results into a single
unexplained number.

### FR-007: Jitter estimate (P1)

The app shall calculate a documented delay-variation metric from
successful probes.

**Acceptance:** The UI labels the method and sample count. It shall not
call a small sample a definitive network-quality score.

### FR-008: Route trace (P0)

The app shall run the platform-appropriate route tracing command and
parse hops where feasible.

**Acceptance:** Raw output is always retained; parsed hops may be marked
partial when parsing fails. Non-responsive hops are not treated as
packet loss to the destination.

### FR-009: Public IP and ISP lookup (P0)

The app shall obtain the externally observed public IP and optionally
retrieve ISP/ASN metadata from a disclosed external lookup service.

**Acceptance:** User is told that an external service receives the
request and can see the public IP. Lookup failure does not fail the full
diagnostic run.

### FR-010: CGNAT assessment (P0)

The app shall assess CGNAT likelihood using available evidence,
including user-provided or router-retrieved WAN IP when available,
public IP, and observed address ranges.

**Acceptance:** Without WAN IP evidence, the app must say "CGNAT
suspected / cannot confirm" rather than confirmed. A `100.64.0.0/10`
address is identified as shared address space. RFC1918 addresses alone
are not conclusive evidence of ISP CGNAT because they may belong to the
user's own router topology.

### FR-011: DNS test (P0)

The app shall query selected domain names through the system resolver
and comparison resolvers, recording resolution success, duration,
returned records, and errors.

**Acceptance:** Resolver comparison uses the same domain set and records
resolver identity. DNS timing is not confused with full-page load time.

### FR-012: Throughput test (P0)

The app shall measure download and upload throughput using a documented
test provider or approved endpoint.

**Acceptance:** Provider, server (if available), duration, timestamp,
units, and failure reason are recorded. User is warned that the test
consumes data and temporarily uses bandwidth.

### FR-013: Loaded latency / bufferbloat (P0)

The app shall measure baseline latency and latency while controlled
download/upload load is active.

**Acceptance:** It reports idle latency, loaded latency, delta,
direction tested, duration, and method. It does not present an
unqualified grade when sample quality is insufficient.

### FR-014: Diagnostic orchestration (P0)

The app shall run tests as cancellable background tasks and stream
progress to the UI.

**Acceptance:** UI remains responsive; cancellation terminates child
processes safely and records a cancelled state.

### FR-015: Findings engine (P0)

The app shall generate findings from explicit rules and link each
finding to evidence IDs.

**Acceptance:** Every finding includes severity, confidence,
explanation, evidence references, and caveats.

### FR-016: Bangla and English explanations (P1)

The app shall provide localized user-facing explanations.

**Acceptance:** User can switch language without changing stored raw
measurements.

### FR-017: ISP report generator (P0)

The app shall generate a concise complaint message containing selected
evidence and a user-editable description of symptoms.

**Acceptance:** User can preview and edit before copying or exporting.

### FR-018: Export (P0)

The app shall export HTML and PDF reports.

**Acceptance:** Export includes test time, environment, test parameters,
measurements, findings, caveats, and privacy notice.

### FR-019: Raw output viewer (P0)

The app shall allow advanced users to inspect raw command output and
structured JSON data.

**Acceptance:** Raw output is clearly separated from interpreted
findings.

### FR-020: Local history (P1)

The app shall store previous diagnostic runs locally.

**Acceptance:** User can view and delete history; retention behaviour is
documented.

### FR-021: Redaction and privacy preview (P0)

The app shall identify potentially sensitive fields before sharing.

**Acceptance:** User can redact public IP, local IP, hostname, SSID, MAC
address, and other configured identifiers from exported reports.

### FR-022: No automatic network configuration changes (P0)

The app shall not change DNS, routes, proxy settings, firewall rules, or
router configuration in the MVP.

**Acceptance:** No diagnostic workflow changes network configuration.

## 6. Non-functional requirements

### NFR-001: Responsiveness

Long-running tests must not execute on the UI thread.

### NFR-002: Reliability

A single failed test must not crash or invalidate the entire diagnostic
run.

### NFR-003: Security

All child processes must be launched with argument arrays, controlled
executable paths, timeouts, and no shell interpolation of user input.

### NFR-004: Privacy

External requests must be documented. No diagnostic data is uploaded to
a project-owned server in the MVP.

### NFR-005: Accessibility

The UI must support keyboard navigation, readable contrast, scalable
text, and clear status labels.

### NFR-006: Portability

Platform-specific commands must be isolated behind adapters. Core result
models must be OS-independent.

### NFR-007: Observability

Application logs must include run IDs, timestamps, test IDs, and error
categories, but must avoid unnecessary sensitive data.

### NFR-008: Maintainability

Use type hints, modular packages, automated tests, linting, formatting,
and documented interfaces.

### NFR-009: Performance

The application should use bounded test durations and allow
cancellation. The exact duration budget will be confirmed during
usability testing.

### NFR-010: Transparency

Every interpretation must be traceable to evidence and show uncertainty
where applicable.

## 7. User interface requirements

-   Dashboard with **Quick Diagnosis** and **Full Diagnosis**
-   Test progress list with
    queued/running/success/warning/failed/skipped/cancelled states
-   Summary cards for latency, packet loss, jitter, download, upload,
    and loaded latency
-   Findings panel with severity and confidence
-   Detailed measurements and raw output tabs
-   ISP report preview with editable complaint text
-   Privacy/redaction controls before export
-   Settings for language, targets, test duration, and history retention

## 8. Acceptance criteria for MVP

The MVP is acceptable when: 1. It installs and launches on supported
macOS and Windows test environments. 2. It discovers the default
interface and gateway in common network configurations. 3. It runs
supported tests without blocking the UI. 4. It preserves raw output and
normalized measurements. 5. It correctly labels unavailable or
inconclusive tests. 6. It does not claim CGNAT is confirmed without
sufficient WAN/public IP evidence. 7. It measures idle and loaded
latency and explains the difference. 8. It generates a previewable,
editable ISP report. 9. It supports redaction before export. 10.
Automated unit and integration tests pass on the supported CI matrix.
