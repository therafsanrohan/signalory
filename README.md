# ISP Diagnostic

**A native-terminal-powered desktop application for diagnosing internet
connectivity and generating evidence-based ISP support reports.**

ISP Diagnostic helps users understand what is happening on their
internet connection without requiring them to manually run terminal
commands. The desktop interface orchestrates platform-native diagnostic
utilities, collects structured measurements, explains findings, and
creates a shareable report for an ISP support team.

> Project status: Planning / Documentation\
> Initial release target: macOS and Windows\
> Future target: Linux

## Product principles

1.  **Evidence before conclusions.** Every finding must be backed by
    measurements or explicitly labelled as an estimate.
2.  **Native diagnostics, friendly interface.** Users get a GUI; the
    application uses native operating-system tools behind the scenes.
3.  **No false certainty.** ICMP loss, a private traceroute hop, or a
    single speed test must never be treated as conclusive proof of an
    ISP fault or CGNAT.
4.  **Privacy by default.** Reports are previewed before sharing.
    Sensitive identifiers are disclosed and can be redacted.
5.  **Reproducibility.** Store timestamps, test parameters, tool
    versions, raw output, and normalized results.
6.  **Cross-platform design.** Keep the diagnostic engine independent
    from the UI and isolate platform-specific implementations.

## MVP scope

-   macOS and Windows desktop application
-   Gateway discovery and local gateway reachability
-   Latency, jitter, and packet-loss sampling against multiple targets
-   Route tracing and hop classification
-   Public IP and ISP/ASN lookup, with explicit consent for external
    lookup
-   CGNAT likelihood assessment using local WAN address when available
    and public IP comparison
-   DNS resolution and resolver comparison
-   Download/upload speed test using a documented provider/CLI
-   Idle and loaded latency measurement for bufferbloat assessment
-   Bangla/English explanations
-   ISP complaint text generator
-   Exportable HTML and PDF report
-   Raw diagnostic logs and test history

## Non-goals for MVP

-   Router configuration changes
-   Automatic DNS changes
-   Automatic ISP ticket submission
-   Packet capture of user traffic
-   Continuous background monitoring
-   Guaranteed diagnosis of every ISP-side fault
-   Native Android or iOS application

## Documentation

  ----------------------------------------------------------------------------------
  Document                                       Purpose
  ---------------------------------------------- -----------------------------------
  [Product plan](docs/PRODUCT_PLAN.md)           Product vision, users, scope,
                                                 milestones

  [SRS](docs/SRS.md)                             Functional and non-functional
                                                 requirements

  [System                                        Components, data flow, boundaries
  architecture](docs/SYSTEM_ARCHITECTURE.md)     

  [Diagnostic                                    Test definitions, interpretation,
  methodology](docs/DIAGNOSTIC_METHODOLOGY.md)   limitations

  [Security and                                  Threat model and data handling
  privacy](docs/SECURITY_PRIVACY.md)             

  [Testing strategy](docs/TESTING_STRATEGY.md)   Unit, integration, platform and
                                                 acceptance tests

  [Development roadmap](docs/ROADMAP.md)         Phases, deliverables and exit
                                                 criteria

  [Repository                                    Proposed source tree
  structure](docs/REPOSITORY_STRUCTURE.md)       

  [Decision records](docs/DECISIONS.md)          Key technical decisions and
                                                 rationale

  [Contributing](CONTRIBUTING.md)                Contribution workflow
  ----------------------------------------------------------------------------------

## Proposed technology

-   Python 3.12+
-   PySide6 for desktop UI
-   `subprocess` with argument arrays for native command execution
-   `psutil` for interface and gateway metadata where supported
-   `dnspython` for DNS-specific queries where suitable
-   `httpx` for controlled HTTP requests
-   PyInstaller for initial packaging
-   pytest for automated testing
-   Ruff and mypy for code quality and static checking

Exact dependency versions should be pinned after a compatibility spike.
Do not assume every native utility is installed on every machine;
implement capability detection and clear fallback behaviour.

## Quick start

This repository is currently a planning/documentation baseline.
Implementation instructions will be added after the initial environment
and packaging spike.

## Safety and accuracy notice

ISP Diagnostic is an informational troubleshooting tool. Results can be
affected by Wi-Fi interference, VPNs, firewalls, endpoint rate limits,
ICMP filtering, routing policy, and test-server load. A diagnostic
result is not proof of an ISP breach or service-level violation. Users
should review and redact reports before sharing.

## License

The repository owner should select and add a license before publishing
source code. See `LICENSE` planning note in the repository
documentation.
