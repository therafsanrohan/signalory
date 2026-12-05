# Testing Strategy

## 1. Objectives

Verify that diagnostics are correct within documented limits, platform
differences are handled safely, failures are isolated, and the UI
remains responsive.

## 2. Test layers

### Unit tests

-   Loss, jitter, median, percentile and latency-delta calculations
-   IP range classification
-   CGNAT evidence classification
-   DNS result normalization
-   Traceroute parser fixtures
-   Finding rules and confidence
-   Report redaction and escaping

### Integration tests

-   Process runner timeout and cancellation
-   Native command capability detection
-   Gateway discovery
-   DNS resolver queries
-   External lookup adapter using mocked responses
-   SQLite persistence and migrations
-   HTML/PDF report generation

### Platform tests

-   macOS supported versions and architectures
-   Windows supported versions and architectures
-   Wi-Fi and Ethernet
-   VPN on/off
-   Firewall/ICMP restrictions
-   IPv4-only, IPv6-only, and dual-stack environments
-   Multiple active interfaces
-   No internet connection
-   Missing native utilities

### UI tests

-   Start/cancel diagnostic run
-   Progress updates
-   Test failure does not freeze UI
-   Language switching
-   Report editing and redaction
-   Export and copy actions

## 3. Test fixtures

Maintain anonymized fixtures for: - macOS `ping`, `traceroute`, `route`,
and DNS output - Windows `ping`, `tracert`, `ipconfig`, and route
output - Successful and failed DNS queries - CGNAT and non-CGNAT address
scenarios - Partial traceroute output - ICMP blocked but HTTPS
reachable - Slow resolver and timeout cases

Do not commit real user diagnostic logs without explicit permission and
anonymization.

## 4. Network test environment matrix

  -----------------------------------------------------------------------
  Scenario                            Expected behaviour
  ----------------------------------- -----------------------------------
  Healthy Ethernet                    Stable gateway and external
                                      measurements

  Weak Wi-Fi                          Gateway latency variation may be
                                      observed

  Gateway blocks ICMP                 Gateway test is inconclusive, not
                                      router-failed

  One target blocks ICMP              Other target/application probe can
                                      corroborate

  VPN enabled                         VPN context disclosed; route and
                                      public IP reflect VPN path

  CGNAT WAN address                   CGNAT likelihood elevated when
                                      public IP differs

  Double NAT                          Report possible upstream NAT; avoid
                                      definitive ISP attribution

  DNS resolver blocked                Mark resolver unavailable and
                                      continue

  Speed-test provider unavailable     Skip throughput with reason

  User cancels                        Stop tasks and mark remaining tests
                                      cancelled
  -----------------------------------------------------------------------

## 5. Quality gates

-   Formatting and lint checks pass.
-   Type checks pass for typed modules.
-   Unit tests pass.
-   Platform parser tests pass using fixtures.
-   No shell=True in production command execution paths.
-   No unbounded subprocesses.
-   No unredacted sensitive data in test snapshots.
-   Build smoke test passes for each supported platform.

## 6. Manual acceptance checklist

-   [ ] App starts without terminal interaction.
-   [ ] Correct OS and capabilities are displayed.
-   [ ] Gateway is discovered rather than hardcoded.
-   [ ] Test progress remains responsive.
-   [ ] Cancel stops active work.
-   [ ] Raw output is accessible.
-   [ ] Findings cite evidence.
-   [ ] CGNAT wording reflects evidence strength.
-   [ ] DNS comparison uses equivalent query sets.
-   [ ] Bufferbloat compares idle and loaded latency.
-   [ ] Report can be edited and redacted.
-   [ ] PDF and HTML exports open correctly.
-   [ ] History can be deleted.
