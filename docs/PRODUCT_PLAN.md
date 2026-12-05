# Product Plan

## 1. Product summary

ISP Diagnostic is a desktop application that runs repeatable network
tests through native operating-system utilities and controlled
application-level probes. It converts technical measurements into
understandable findings and a ready-to-send ISP support report.

## 2. Problem statement

Many home broadband users can describe symptoms such as slow internet,
gaming lag, video-call drops, or frequent disconnections, but cannot
provide useful evidence to an ISP support team. Common diagnostic terms
such as packet loss, jitter, bufferbloat, CGNAT, DNS latency, and
routing instability are difficult for non-technical users to measure and
explain.

The product bridges that gap by automating measurements and translating
results without overstating what those results prove.

## 3. Product goals

-   Make a useful diagnostic run possible with one primary action.
-   Separate local Wi-Fi/router problems from upstream connectivity
    symptoms where evidence permits.
-   Measure latency, jitter, packet loss, DNS behaviour, route
    information, throughput, and loaded latency.
-   Identify likely CGNAT conditions using multiple pieces of evidence.
-   Generate a concise, evidence-backed report suitable for ISP support.
-   Preserve raw output so advanced users can independently review
    results.
-   Work without requiring users to understand command-line tools.

## 4. Target users

### Primary

-   Home broadband subscribers in Bangladesh
-   Users experiencing buffering, lag, disconnections, or inconsistent
    speeds
-   Users who need to communicate clearly with ISP support

### Secondary

-   Power users and gamers
-   IT support staff and network technicians
-   Small offices troubleshooting broadband connectivity

## 5. User stories

1.  As a home user, I want to run all recommended tests with one click
    so that I do not need to know terminal commands.
2.  As a user, I want to see whether the local gateway is reachable so
    that I can identify a possible home-network issue.
3.  As a user, I want to compare idle and loaded latency so that I can
    understand whether traffic load is causing responsiveness problems.
4.  As a user, I want DNS resolvers compared so that I can see whether
    resolver performance differs.
5.  As a user, I want ISP and public-IP information so that I can
    include useful context in a support request.
6.  As a user, I want the report in simple Bangla or English so that I
    can communicate the issue.
7.  As an advanced user, I want raw command output and test parameters
    so that I can verify the interpretation.
8.  As a privacy-conscious user, I want to preview and redact report
    fields before exporting or sharing.

## 6. MVP scope

### Included

-   macOS and Windows
-   Guided one-click diagnostic workflow
-   Gateway/interface discovery
-   Multi-target latency and packet-loss sampling
-   Jitter calculation with a documented method
-   Traceroute / tracert
-   Public IP and ISP/ASN lookup with user disclosure
-   DNS resolution and resolver comparison
-   Download and upload test
-   Idle and loaded latency
-   Finding classification with confidence and caveats
-   Bangla/English report summary
-   Copy-to-clipboard complaint message
-   HTML/PDF export
-   Local test history and raw logs

### Deferred

-   Linux support
-   Native mobile apps
-   Web dashboard
-   Router login/configuration
-   Automatic ISP ticket submission
-   Always-on monitoring and notifications
-   Advanced packet capture
-   Router-specific WAN status integrations

## 7. Product experience

### Main workflow

1.  User opens the application.
2.  App displays the detected network interface, connection type if
    available, and current VPN/proxy caveat.
3.  User selects **Quick Diagnosis** or **Full Diagnosis**.
4.  App explains which tests will run and which external services may be
    contacted.
5.  User starts the run.
6.  Tests execute in a controlled sequence or safe parallel groups.
7.  UI shows progress and live status without blocking.
8.  App normalizes results and creates findings.
9.  User reviews summary, detailed measurements, and raw output.
10. User previews, redacts, copies, or exports the ISP report.

### Diagnostic modes

-   **Quick:** gateway, latency/loss, DNS, public IP/ISP, basic
    throughput.
-   **Full:** all Quick tests plus route trace, repeated sampling,
    loaded latency/bufferbloat, and extended evidence.

## 8. Success metrics

-   At least 90% of supported test cases complete or return a clear "not
    available" status rather than crashing.
-   No UI freeze during a full diagnostic run.
-   Every reported finding links to one or more measurement records.
-   Reports disclose test timestamp, duration, target, and relevant
    limitations.
-   No external lookup occurs without clear disclosure and consent.
-   Test runs are reproducible within the limits of changing network
    conditions.

## 9. Product risks

  -----------------------------------------------------------------------
  Risk                                Mitigation
  ----------------------------------- -----------------------------------
  Native commands differ by           Platform adapters and capability
  OS/version                          detection

  ICMP blocked or deprioritized       Multiple targets and TCP/HTTPS
                                      corroboration

  Speed test server variability       Record provider, server, timestamp,
                                      and repeatability

  CGNAT false positive                Compare WAN-side address where
                                      available with public IP; classify
                                      likelihood

  ISP lookup exposes public IP        Consent, clear disclosure, no
                                      unnecessary retention

  Security software blocks process    Explain missing capability; never
  execution                           bypass security controls

  Test traffic affects the connection Show estimated duration and data
                                      use; allow cancellation
  -----------------------------------------------------------------------

## 10. Release strategy

-   Internal alpha: developer machines and controlled networks
-   Private beta: varied routers, ISPs, VPN states, Wi-Fi and Ethernet
-   Public MVP: macOS and Windows installers plus source
-   Linux: after core engine and test suite stabilise
