# Project Brief: ISP Diagnostic

## What we are building

A desktop-first, local-first diagnostic application. The user clicks one
button; the app runs native OS network diagnostics, collects
measurements, explains evidence and creates an editable ISP support
report.

## First release

-   macOS and Windows
-   Python + PySide6
-   Native OS commands behind platform adapters
-   Gateway, latency, packet-loss estimate, jitter, route trace, DNS,
    public IP/ISP, CGNAT assessment, throughput and loaded latency
-   Bangla/English summaries
-   HTML/PDF report and raw logs
-   User-controlled privacy redaction

## Non-negotiable engineering rules

-   Never hardcode the gateway.
-   Never use `shell=True` with user-influenced input.
-   Never block the UI thread.
-   Never treat a missing ICMP reply as conclusive end-to-end packet
    loss.
-   Never claim CGNAT is confirmed without WAN/public IP evidence.
-   Never identify an ISP fault from one test alone.
-   Never share reports automatically.
-   Every finding must cite evidence and limitations.

## Read next

1.  `docs/PRODUCT_PLAN.md`
2.  `docs/SRS.md`
3.  `docs/SYSTEM_ARCHITECTURE.md`
4.  `docs/DIAGNOSTIC_METHODOLOGY.md`
5.  `docs/SECURITY_PRIVACY.md`
6.  `docs/ROADMAP.md`
