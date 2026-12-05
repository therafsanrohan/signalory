# Development Roadmap

## Phase 0: Project foundation

**Deliverables** - Confirm project name, licence, supported OS versions,
and dependency policy - Create GitHub repository and branch protection -
Add Python project configuration, formatter, linter, type checker,
pytest - Define domain models and platform adapter interfaces - Add CI
workflow

**Exit criteria** - Clean install on developer machines - CI runs lint
and unit tests - Architecture boundaries documented

## Phase 1: Native diagnostic engine

**Deliverables** - Platform capability detection - Default interface and
gateway discovery - Safe subprocess runner - Gateway and multi-target
latency tests - Packet-response loss and jitter calculations - Route
tracing with raw output preservation - DNS query and resolver
comparison - Public IP / ISP lookup adapter with consent - Initial CGNAT
evidence classifier

**Exit criteria** - macOS and Windows fixtures pass - No hardcoded
gateway assumptions - Unsupported tests return typed status - No shell
interpolation

## Phase 2: Throughput and loaded latency

**Deliverables** - Speed-test provider integration - Idle latency
baseline - Download-load latency phase - Upload-load latency phase -
Data-usage warning and cancellation

**Exit criteria** - Tests are bounded and reproducible - Loaded latency
is not confused with idle latency - Test provider and server metadata
are recorded

## Phase 3: Desktop UI

**Deliverables** - PySide6 shell and dashboard - Quick and Full
Diagnosis flows - Progress and cancellation - Summary cards and detailed
result views - Raw output viewer - Bangla and English localization

**Exit criteria** - No long-running work on UI thread - User can
complete a full diagnostic without terminal interaction - Test failures
do not crash the application

## Phase 4: Findings and reporting

**Deliverables** - Evidence-linked rule engine - Confidence and severity
model - Bangla/English explanation catalogue - Editable ISP complaint
message - HTML/PDF report - Privacy preview and redaction

**Exit criteria** - Every finding links to evidence - No unsupported
definitive ISP fault claims - User reviews report before sharing

## Phase 5: Persistence and release

**Deliverables** - SQLite history - Delete/retention controls -
PyInstaller packaging - macOS and Windows build workflows - Checksums
and release notes - User documentation and troubleshooting guide

**Exit criteria** - Installers tested on clean machines - Build
provenance and checksums published - Known limitations documented

## Phase 6: Linux and future extensions

Potential extensions: - Linux platform adapter - More advanced route
analysis - Optional router integrations for WAN IP evidence - Web
dashboard with a local agent - Scheduled monitoring, opt-in only -
Additional localization

Do not begin Phase 6 until the MVP's diagnostic methodology and
supported-platform reliability are validated.
