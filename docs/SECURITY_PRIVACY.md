# Security and Privacy

## 1. Principles

-   Local-first: diagnostic data remains on the user's device in the
    MVP.
-   Least privilege: run as a normal user; do not request admin/root
    without a justified feature.
-   Explicit consent: disclose external lookups and speed-test traffic.
-   User-controlled sharing: preview and redact before export.
-   Minimal collection: do not collect unrelated browsing or application
    traffic.

## 2. Sensitive information

Diagnostic data may contain: - Public IP address - Local/private IP
addresses - Default gateway - DNS resolver addresses - Hostname and
device name - Wi-Fi SSID and BSSID - MAC addresses - ISP name and ASN -
Route hops and network topology - Timestamps and approximate location
inference

The report preview must identify sensitive fields and provide redaction
controls. Default exported reports should avoid MAC address, SSID, and
hostname unless the user explicitly chooses to include them.

## 3. Process execution security

-   Never concatenate user input into shell command strings.
-   Use argument arrays and `shell=False`.
-   Validate all target hostnames and IP addresses.
-   Use allowlisted executable names/paths where possible.
-   Set execution timeouts and output-size limits.
-   Capture errors without exposing secrets.
-   Terminate child processes on cancellation.
-   Treat command output as untrusted input before rendering HTML or
    PDF.

## 4. Network request security

-   Use HTTPS for external metadata services.
-   Set connection/read timeouts.
-   Disclose that DNS comparison queries for test domains are sent to the
    selected resolvers (system DNS and configured comparison resolvers);
    keep resolver selection transparent and never alter system DNS settings.
-   Disclose that traceroute sends bounded TTL-limited probes toward the
    user-selected destination; numeric mode (`-n` / `-d`) is used by default
    to avoid reverse-DNS lookups, and exported reports allow redacting route
    hops that may reveal local/ISP topology.
-   Disclose that throughput and bufferbloat tests require explicit user
    consent, consume bounded data (default up to 25 MB down / 10 MB up), and
    expose the user's public IP to the selected throughput provider.
-   Avoid sending local IPs, hostnames, SSIDs, or MAC addresses to
    external services.
-   Document all third-party endpoints.
-   Do not add telemetry by default.
-   If telemetry is introduced later, it must be opt-in and documented.

## 5. Local storage

-   Store data in the OS-appropriate application data directory.
-   Do not store passwords, router credentials, or tokens in MVP.
-   Provide delete-history and clear-data controls.
-   Consider file permissions and safe file naming.
-   Avoid logging full public IP addresses unless required for a
    user-visible diagnostic record.

## 6. Report safety

Before export or copy: - Show the exact content. - Highlight public IP,
local IP, hostname, SSID, MAC, and route details. - Allow redaction. -
Include a note that results are time-bound and may be affected by test
conditions. - Never send a report automatically.

## 7. Threat considerations

  -----------------------------------------------------------------------
  Threat                              Mitigation
  ----------------------------------- -----------------------------------
  Command injection                   Argument arrays, validation, no
                                      shell interpolation

  Malicious target input              Validate and normalize targets

  HTML injection from command output  Escape all rendered values

  Sensitive report leakage            Preview and redaction

  Excessive test traffic              Bounded duration and cancellation

  Dependency compromise               Pin dependencies, review updates,
                                      use lock files

  Unsafe auto-elevation               No silent privilege escalation

  External provider exposure          Disclose endpoints and consent
  -----------------------------------------------------------------------

## 8. Release security

-   Build from tagged source commits.
-   Publish checksums for release binaries.
-   Use GitHub Actions with least-privilege permissions.
-   Do not commit secrets, local logs, database files, or personal
    diagnostic reports.
-   Add dependency scanning and code scanning when practical.
-   Sign/notarize macOS builds when release infrastructure and
    certificates are available.
