# System Architecture

## 1. Architecture overview

Use a modular desktop architecture. The GUI must not contain network
diagnostic logic. The orchestration layer coordinates platform adapters
and test modules. All test outputs are converted into OS-independent
data models before analysis.

``` mermaid
flowchart TD
    U[User] --> UI[PySide6 Desktop UI]
    UI --> APP[Application Controller]
    APP --> ORCH[Diagnostic Orchestrator]
    ORCH --> CAP[Capability and Environment Detection]
    ORCH --> ADAPTER[Platform Adapter]
    ORCH --> TESTS[Diagnostic Test Modules]
    ADAPTER --> CMD[Native OS Commands]
    TESTS --> NET[Application-level Probes]
    CMD --> NORMAL[Result Normalizer]
    NET --> NORMAL
    NORMAL --> STORE[Local Result Store]
    NORMAL --> RULES[Findings and Rules Engine]
    STORE --> REPORT[Report Generator]
    RULES --> REPORT
    REPORT --> UI
```

## 2. Architectural layers

### Presentation layer

-   PySide6 windows, views, widgets, and localization.
-   Displays progress and results.
-   Sends user actions to application services.
-   Must not execute shell commands or contain diagnostic thresholds.

### Application layer

-   `DiagnosticController`: handles user requests.
-   `DiagnosticOrchestrator`: creates and schedules diagnostic runs.
-   `CancellationManager`: manages cancellation and process termination.
-   `ReportService`: coordinates report generation.
-   `HistoryService`: reads/deletes local runs.

### Domain layer

-   Platform-independent models: `DiagnosticRun`, `TestResult`,
    `Measurement`, `Finding`, `Evidence`, `EnvironmentInfo`.
-   Interfaces for diagnostic tests and result repositories.
-   Rule definitions and finding confidence.

### Infrastructure layer

-   macOS and Windows command adapters.
-   Process runner with timeout and output capture.
-   HTTP/DNS clients.
-   Local storage.
-   PDF/HTML renderer.
-   External ISP metadata provider adapter.

## 3. Suggested package boundaries

-   `platforms/base`: platform adapter protocol and shared types
-   `platforms/macos`: `route`, `networksetup`, `scutil`, `ping`,
    `traceroute`, `dig` capability handling
-   `platforms/windows`: `ipconfig`, `Get-NetRoute` or compatible
    PowerShell query, `ping`, `tracert`, `nslookup`
-   `diagnostics/gateway`: gateway discovery and reachability
-   `diagnostics/connectivity`: multi-target latency and reachability
-   `diagnostics/routes`: traceroute execution and parsing
-   `diagnostics/dns`: resolver comparison
-   `diagnostics/throughput`: provider integration
-   `diagnostics/bufferbloat`: idle and loaded latency sampling
-   `diagnostics/isp`: public IP and ASN lookup
-   `analysis`: rule engine, confidence, evidence linking
-   `reports`: complaint text, HTML and PDF
-   `storage`: local history and retention
-   `ui`: PySide6 views and view models

## 4. Diagnostic execution flow

1.  Create a unique run ID and timestamp.
2.  Collect environment metadata and capabilities.
3.  Discover active interfaces and default route.
4.  Ask for consent if external ISP metadata lookup is enabled.
5.  Execute baseline tests.
6.  Execute DNS and route tests.
7.  Execute throughput and loaded-latency tests in a controlled phase.
8.  Normalize all results into domain models.
9.  Evaluate rules and generate evidence-linked findings.
10. Persist run data locally according to retention settings.
11. Render summary and report preview.
12. Allow export, copy, redaction, or deletion.

## 5. Process execution design

-   Use `subprocess.Popen` or `subprocess.run` with a list of arguments,
    never `shell=True` for user-influenced values.
-   Set explicit timeouts and output encoding/error handling.
-   Capture stdout, stderr, exit code, start/end timestamps, and
    executable path/version when available.
-   Limit output size and terminate process trees on cancellation.
-   Never silently elevate privileges.
-   Do not assume a command exists; use capability detection.
-   Sanitize logs and report output.
-   Treat command output as untrusted text.

## 6. Concurrency

-   Use Qt worker threads or a managed thread pool for blocking
    operations.
-   Avoid running too many probes simultaneously; this can distort
    measurements.
-   Baseline latency sampling should run before throughput load.
-   Bufferbloat tests should isolate download-load and upload-load
    phases.
-   Speed tests should not overlap with unrelated latency tests unless
    the test specifically measures loaded latency.
-   All tasks must support cancellation and bounded duration.

## 7. Domain data model

### DiagnosticRun

-   `run_id`
-   `started_at`, `finished_at`
-   `platform`, `os_version`, `app_version`
-   `selected_interface_id`
-   `mode`
-   `status`
-   `consent_flags`
-   `test_result_ids`

### TestResult

-   `test_id`, `run_id`, `test_type`
-   `status`
-   `started_at`, `finished_at`, `duration_ms`
-   `target`, `parameters`
-   `normalized_data`
-   `raw_output_reference`
-   `error_code`, `error_message`
-   `tool_name`, `tool_version`

### Measurement

-   `name`, `value`, `unit`
-   `sample_count`
-   `min`, `median`, `p95`, `max` where relevant
-   `method`
-   `timestamp`

### Finding

-   `finding_id`, `run_id`
-   `category`, `severity`, `confidence`
-   `title`, `explanation`
-   `evidence_ids`
-   `limitations`
-   `recommended_next_step`

### Evidence

-   `evidence_id`, `test_result_id`
-   `description`
-   `measurement_refs`
-   `raw_output_reference`

## 8. Storage

Use a local SQLite database for metadata and normalized results. Raw
command output may be stored as bounded text blobs or separate files
under the application data directory. Use schema migrations. Do not
store credentials. Provide a delete-history action and a retention
setting.

## 9. External service boundaries

-   Public IP / ASN lookup: provider adapter with configurable endpoint
    and timeout.
-   Speed test: provider adapter; review provider CLI licence and
    redistribution terms.
-   PDF: render from the same report model as HTML.
-   No project-owned backend is required for the desktop MVP.

## 10. Failure handling

Each test returns a typed status: - `success` - `warning` - `failed` -
`skipped` - `unsupported` - `cancelled` - `inconclusive`

A test failure must not terminate the entire run. The orchestrator
should continue with independent tests and include missing evidence in
the report.

## 11. Future web/mobile compatibility

Keep the domain models and analysis rules independent from PySide6 and
OS command execution. A future web app can use browser-available tests
and a separate local agent for tests that require native access. Do not
assume browser JavaScript can perform ICMP ping, traceroute, or
arbitrary local-network inspection.
