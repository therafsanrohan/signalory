# Contributing

Thanks for your interest in contributing to ISP Diagnostic.

## Before contributing

-   Read the README and relevant documents in `docs/`.
-   Check existing issues before opening a new one.
-   For diagnostic changes, explain the measurement method and known
    limitations.
-   Never submit real user diagnostic logs containing public IPs, SSIDs,
    MAC addresses, hostnames, or other identifiers unless they have been
    explicitly anonymized and permission has been granted.

## Development standards

-   Use type hints.
-   Keep UI code separate from diagnostic logic.
-   Use platform adapters for OS-specific behaviour.
-   Use safe subprocess execution: argument arrays, `shell=False`,
    timeouts, output limits.
-   Add unit tests for calculations and parsers.
-   Add fixtures for native command output from each supported OS.
-   Every user-facing finding must link to evidence and state
    limitations.
-   Do not add telemetry or external data sharing without explicit
    product/privacy review.

## Pull request checklist

-   [ ] Scope and behaviour are described.
-   [ ] Tests are added or updated.
-   [ ] macOS/Windows behaviour is considered.
-   [ ] Raw output and errors are handled safely.
-   [ ] No secrets or personal diagnostic data are included.
-   [ ] Documentation is updated.
-   [ ] Lint, type checks, and tests pass.

## Reporting bugs

Include: - App version and OS version - Test mode and test name - Steps
to reproduce - Expected and actual behaviour - Sanitized logs, if
relevant

Redact public IPs, local identifiers, hostnames, SSIDs, BSSIDs, and MAC
addresses before posting logs publicly.
