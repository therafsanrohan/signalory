# Proposed Repository Structure

``` text
isp-diagnostic/
├── .github/
│   └── workflows/
│       ├── ci.yml
│       └── build-release.yml
├── assets/
│   ├── icons/
│   └── screenshots/
├── docs/
│   ├── PRODUCT_PLAN.md
│   ├── SRS.md
│   ├── SYSTEM_ARCHITECTURE.md
│   ├── DIAGNOSTIC_METHODOLOGY.md
│   ├── SECURITY_PRIVACY.md
│   ├── TESTING_STRATEGY.md
│   ├── ROADMAP.md
│   ├── REPOSITORY_STRUCTURE.md
│   └── DECISIONS.md
├── src/
│   └── isp_diagnostic/
│       ├── __init__.py
│       ├── main.py
│       ├── app/
│       ├── ui/
│       ├── application/
│       ├── domain/
│       │   ├── models/
│       │   ├── rules/
│       │   └── protocols/
│       ├── diagnostics/
│       │   ├── gateway/
│       │   ├── connectivity/
│       │   ├── routes/
│       │   ├── dns/
│       │   ├── throughput/
│       │   ├── bufferbloat/
│       │   └── isp/
│       ├── platforms/
│       │   ├── base/
│       │   ├── macos/
│       │   └── windows/
│       ├── infrastructure/
│       │   ├── process/
│       │   ├── http/
│       │   ├── storage/
│       │   └── reporting/
│       ├── localization/
│       └── resources/
├── tests/
│   ├── unit/
│   ├── integration/
│   ├── platform_fixtures/
│   │   ├── macos/
│   │   └── windows/
│   └── ui/
├── scripts/
├── .gitignore
├── CONTRIBUTING.md
├── LICENSE
├── pyproject.toml
└── README.md
```

## Dependency direction

-   `ui` depends on `application`, not directly on diagnostic
    implementations.
-   `application` depends on domain protocols and models.
-   `diagnostics` implements domain protocols.
-   `platforms` provides OS-specific capabilities.
-   `infrastructure` provides process, storage, HTTP, and reporting
    implementations.
-   `domain` must not import PySide6 or platform-specific modules.

## Naming conventions

-   Python modules and functions: `snake_case`
-   Classes: `PascalCase`
-   Constants: `UPPER_SNAKE_CASE`
-   Test files: `test_<module>.py`
-   Diagnostic test IDs: stable names such as `gateway_reachability`,
    `internet_latency`, `dns_comparison`

## Configuration

Keep user preferences separate from project defaults. Avoid storing
secrets. All test targets and timeouts should be configurable through
validated settings with safe defaults.
