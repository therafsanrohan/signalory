"""Self-contained, offline, escaped HTML5 report renderer."""

import html

from isp_diagnostic.application.privacy.models import RedactedReportData
from isp_diagnostic.infrastructure.reporting.models import ReportMetadata


def render_html_report(
    metadata: ReportMetadata,
    approved_data: RedactedReportData,
) -> str:
    """Render a self-contained HTML5 report from approved RedactedReportData."""
    if not approved_data.approved:
        raise ValueError("Cannot render report from unapproved RedactedReportData.")

    esc = html.escape
    ts = esc(metadata.generated_at.strftime("%Y-%m-%d %H:%M:%S UTC"))
    session_id = esc(metadata.session_id)
    mode = esc(metadata.mode)
    status = esc(metadata.overall_status)
    app_ver = esc(metadata.app_version)
    env_summary = esc(metadata.environment_summary or "Not included")
    redacted_body = esc(approved_data.redacted_text)

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Signalory Diagnostic Report — {session_id}</title>
<style>
  body {{
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", "Noto Sans Bengali", sans-serif;
    color: #0F172A;
    background: #FFFFFF;
    margin: 24px auto;
    max-width: 860px;
    line-height: 1.5;
    font-size: 13px;
  }}
  header {{
    border-bottom: 2px solid #2563EB;
    padding-bottom: 12px;
    margin-bottom: 20px;
  }}
  h1 {{ font-size: 20px; margin: 0 0 6px 0; color: #0F172A; }}
  h2 {{
    font-size: 15px;
    margin: 18px 0 8px 0;
    color: #1E293B;
    border-bottom: 1px solid #E2E8F0;
    padding-bottom: 4px;
  }}
  .meta {{ color: #475569; font-size: 12px; }}
  .notice {{
    background: #F8FAFC;
    border: 1px solid #CBD5E1;
    border-left: 4px solid #2563EB;
    padding: 10px 12px;
    margin: 12px 0;
  }}
  pre {{
    background: #F8FAFC;
    border: 1px solid #E2E8F0;
    padding: 12px;
    white-space: pre-wrap;
    word-wrap: break-word;
    font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
    font-size: 11.5px;
  }}
  footer {{
    margin-top: 28px;
    padding-top: 10px;
    border-top: 1px solid #E2E8F0;
    color: #64748B;
    font-size: 11px;
  }}
</style>
</head>
<body>
  <header>
    <h1>Signalory — ISP Diagnostic Report</h1>
    <div class="meta">
      Session: <strong>{session_id}</strong> |
      Mode: <strong>{mode}</strong> |
      Status: <strong>{status}</strong> |
      Generated: {ts} |
      App v{app_ver}
    </div>
  </header>

  <section>
    <h2>Executive Summary</h2>
    <p>
      This report summarizes local network diagnostic measurements and evidence-linked
      observations. Findings are diagnostic observations, not guaranteed proof of an ISP fault.
    </p>
  </section>

  <section>
    <h2>Network Environment</h2>
    <p>{env_summary}</p>
  </section>

  <section>
    <h2>Diagnostic Results, Findings &amp; Evidence (Sanitized)</h2>
    <pre>{redacted_body}</pre>
  </section>

  <section>
    <h2>Methodology &amp; Limitations</h2>
    <ul>
      <li>ICMP probe-response loss is not definitive end-to-end application packet loss.</li>
      <li>Non-responsive intermediate traceroute hops do not prove packet loss.</li>
      <li>DNS differences across resolvers may reflect CDN or GeoDNS routing.</li>
      <li>Throughput and bufferbloat results depend on test server, route, and local load.</li>
      <li>CGNAT is only confirmed with supporting router WAN IPv4 evidence.</li>
    </ul>
  </section>

  <section class="notice">
    <strong>Privacy Notice:</strong> Generated from user-reviewed and approved redacted data
    ({approved_data.applied_count} redaction(s) applied). Original local history was not modified.
  </section>

  <footer>
    Signalory ISP Diagnostic v{app_ver} | Generated {ts} | Informational troubleshooting report.
  </footer>
</body>
</html>
"""
