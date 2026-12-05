# Diagnostic Methodology

## 1. General rules

-   Use multiple targets and methods where possible.
-   Record sample count, timeout, interval, duration, and timestamps.
-   Keep target-specific results separate.
-   Distinguish "no response" from confirmed packet loss.
-   Never infer an ISP fault from one measurement alone.
-   Record VPN, proxy, Wi-Fi/Ethernet, and interface context when
    detectable.
-   Use medians and percentiles in addition to averages for latency.
-   Explain how each metric is calculated.

## 2. Gateway discovery and health

Discover the default route using platform-specific APIs/commands (`ifconfig`, `route`, `netstat`, `networksetup` on macOS; `ipconfig /all` and `route print` on Windows). Do not hardcode `192.168.0.1` or `192.168.1.1`.

Probe the discovered IPv4 and IPv6 default gateway(s) using a small, bounded sample (default 5 probes, per-probe timeout 2.0 s, bounded command timeout). Record sent/received/timeouts, latency distribution (`min`, `median`, `mean`, `p95`, `max`), probe-response loss, jitter, and raw output.

Interpretation:
- Missing gateway: reported as `inconclusive` (`missing_gateway`).
- 0% gateway ICMP response: reported as `inconclusive` ("no response observed"), **not** automatically "router faulty", because routers or local firewalls may filter or rate-limit ICMP.
- High gateway latency on Wi-Fi may indicate wireless interference or signal contention.
- A gateway ping alone cannot diagnose all Wi-Fi problems.

## 3. Internet latency and packet-response analysis

Use at least two independent, configurable targets (default: `1.1.1.1` and `8.8.8.8`), probed sequentially per target so measurements remain isolated. Include a controlled TCP port 443 reachability cross-check (`socket.create_connection` with explicit timeout) where feasible.

For each target independently:
`loss_percent = (sent_probes - received_responses) / sent_probes * 100`

Record:
- target hostname/IP
- protocol (`icmp_echo` and optional `tcp_connect:443`)
- sent, received, timed out
- per-probe timeout and overall bounded command timeout (`max(5.0, count * timeout + 4.0)`)
- `min`, `median`, `mean`, `p95`, `max` latency (in ms; Windows `<1ms` is recorded as a 0.5 ms bounded estimate with a limitation note)
- start/end timestamps and raw command output

Interpretation and limitations:
- Call this **ICMP probe-response loss**, not definitive end-to-end application packet loss.
- Some networks and endpoints deprioritize or rate-limit ICMP.
- A single target may have its own outage or rate limit; partial target failure is reported as `warning`, not a total internet outage.
- If all ICMP probes fail (0 responses) while TCP/443 cross-checks succeed, report `warning` and note that ICMP appears blocked or filtered rather than classifying the internet connection as offline.
- TCP/443 cross-checks verify only that a TCP handshake completed to port 443; they do not validate TLS certificates, HTTP content, or sustained throughput.

## 4. Jitter

Jitter is calculated **per target** (never mixing samples across targets) using the Mean Absolute Difference (MAD) of consecutive valid RTT samples:

`jitter_ms = (1 / (N - 1)) * sum(|RTT[i] - RTT[i - 1]| for i in 1..N-1)`

Handling of missing responses and sample thresholds:
- Timed-out probes are omitted from the valid RTT series rather than imputed as 0 ms.
- At least 2 valid RTT samples are required to compute a value (`None` otherwise).
- Results with fewer than 4 valid RTT samples (`jitter_reliable = false`) are explicitly flagged as unreliable with a limitation note.
- Do not compare jitter values from different estimators as if they were equivalent.

## 5. Route tracing

Use `traceroute` / `traceroute6` on macOS (`-n -m <max_hops> -q <probes> -w <wait_secs>`) and `tracert` / `tracert -6` on Windows (`-d -h <max_hops> -w <timeout_ms>`), executed via `SafeProcessRunner` (`shell=False`) with bounded max hops (default 20), probes per hop (default 3), per-probe timeout (default 3.0 s), and overall execution timeout (default 45.0 s). Numeric output (`-n` / `-d`) is used by default to avoid reverse-DNS delays and unnecessary external queries. Preserve raw stdout/stderr even if parsing is incomplete.

Interpretation:
- Intermediate routers may not respond to probes (`*`).
- Non-responsive intermediate hops do **not** prove packet loss or a routing fault; if later hops respond, earlier hops likely deprioritized or filtered ICMP/UDP replies.
- Do not calculate end-to-end packet loss from intermediate-hop response counts.
- Private address hops do not alone prove CGNAT.
- Routing paths can vary by destination and time.
- Report observed path, destination-reached status, and unreachable markers without assigning unsupported ISP blame.

## 6. Public IP and ISP / ASN

Public IP discovery and ISP/ASN enrichment are **explicitly consent-gated** (`ConsentFlags.external_ip_lookup`). When consent is not granted, both lookups are skipped without making any external request.

- **Public IP discovery:** Uses HTTPS (`https://api64.ipify.org?format=json` by default) with explicit connect/total timeouts and bounded response size (16 KB). Validates returned IPv4/IPv6 literals.
- **ISP/ASN enrichment:** Uses HTTPS (`https://ipinfo.io/{ip}/json` by default) with bounded response size (32 KB). If enrichment fails or is rate-limited, the discovered public IP is still retained.

Limitations:
- External providers necessarily see the user's public source IP; lookups are not anonymous.
- An ASN organization name is not always identical to the retail ISP brand.
- Country code is not precise physical geolocation.

## 7. CGNAT assessment

CGNAT assessment compares reliable router WAN IPv4 evidence (user-provided or from a future authorized router integration; never guessed or obtained via credential probing) with the externally observed public IPv4 address:

- **Confirmed (`confirmed`):** Router WAN IPv4 is in RFC 6598 shared address space (`100.64.0.0/10`) and differs from the observed public IPv4.
- **Likely (`likely`):** Router WAN IPv4 is in RFC 1918 private space (`10.0.0.0/8`, `172.16.0.0/12`, `192.168.0.0/16`) and differs from the observed public IPv4 (indicates upstream NAT, which may be CGNAT or double NAT).
- **Not detected (`not_detected`):** Router WAN IPv4 is globally routable and matches the observed public IPv4.
- **Inconclusive (`inconclusive`):** WAN IP is unavailable, public IP lookup failed, only IPv6 evidence is available, or evidence is conflicting/invalid.

Do not claim CGNAT is confirmed from traceroute private hops or public IP alone. IPv4 and IPv6 are kept separate; IPv6 privacy addresses are not CGNAT.

## 8. DNS

Query the same set of domains (`A` and `AAAA` records) using:
- system-configured resolver (inspected via `dnspython` without modifying OS settings)
- explicit comparison resolvers (default: Cloudflare `1.1.1.1` and Google Public DNS `8.8.8.8`, configurable)

Record resolver identity and IP(s), query domain, record type, granular status (`success`, `no_answer`, `nxdomain`, `servfail`, `refused`, `timeout`, `network_unreachable`, `invalid_domain`, `error`), returned records, monotonic response duration (ms), query iteration, and raw response details.

Interpretation and limitations:
- `no_answer` (e.g., an IPv4-only domain returning no `AAAA` record) is **not** a DNS server failure.
- DNS response time is not the same as web page load time.
- Caching (local OS or resolver cache) can reduce latency on repeated queries; iteration numbers are recorded.
- Comparison resolvers may be blocked, rate-limited, or intercepted by network policy; do not assume public resolvers are always reachable or faster.
- Differing A/AAAA records across resolvers may reflect legitimate CDN or GeoDNS routing rather than tampering.
- Do not conclude that an ISP is blocking DNS based on a single failed query.
- Faster DNS does not necessarily mean faster overall internet throughput.

## 9. Download and upload throughput

Throughput testing is **explicitly consent-gated** (`ConsentFlags.throughput_test`) and bounded by `ThroughputLimits` (default: 15 s max duration, 25 MB max download, 10 MB max upload, 10 s request timeout, 0 retries, single-stream HTTPS).

- **Default provider:** Cloudflare Speed Test (`https://speed.cloudflare.com/__down` and `https://speed.cloudflare.com/__up`) behind an interchangeable `ThroughputProvider` interface.
- **Formula:** `Mbps = (actual_transferred_bytes * 8) / elapsed_monotonic_seconds / 1_000_000`.
- **Partial transfers:** Marked `partial=True` (`warning`/`cancelled`) and never reported as a completed speed test.

Limitations:
- Single-stream HTTPS transfer reflects the path to the provider's edge during the test window and does not guarantee a user's maximum ISP plan speed.
- Throughput tests consume bandwidth and may temporarily affect other household users.

## 10. Bufferbloat / loaded latency

Bufferbloat is **explicitly consent-gated** (`ConsentFlags.throughput_test`) and runs in three sequential phases against one consistent latency target (default `1.1.1.1`), separated by a recovery interval (default 0.5 s):

1. **Phase A (Idle baseline):** Latency samples with no intentional load.
2. **Phase B (Download load):** Latency samples collected concurrently with bounded download traffic.
3. **Phase C (Upload load):** Latency samples collected concurrently with bounded upload traffic.

Calculations:
- `download_increase_ms = download_median_ms - idle_median_ms`
- `upload_increase_ms = upload_median_ms - idle_median_ms`
- Minimum 3 valid latency samples per phase are required; otherwise the result is `inconclusive`.

Signalory's classification thresholds (Signalory's interpretation, not a universal industry standard):
- `minimal`: max increase `< 15 ms`
- `moderate`: `15 ms` to `< 50 ms`
- `high`: `50 ms` to `< 150 ms`
- `severe`: `>= 150 ms`

## 11. Finding confidence

Each finding should include: - severity: informational / low / medium /
high - confidence: low / medium / high - evidence references -
limitations - recommended next step

Example: "Elevated latency was observed during upload load. This
suggests queueing or congestion somewhere along the tested path. The
test cannot by itself identify whether the bottleneck is the router,
Wi-Fi, access network, or ISP."

## 12. Recommended user-facing language

Prefer: - "Observed during this test" - "Evidence suggests" - "Could be
related to" - "Unable to confirm" - "Repeat the test over Ethernet to
isolate Wi-Fi"

Avoid: - "Your ISP is definitely throttling you" - "Your router is
broken" - "CGNAT confirmed" without WAN/public IP comparison - "100%
packet loss" as a network-wide statement when only one target failed
