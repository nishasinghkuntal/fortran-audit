"""Self-contained HTML report.

This is the artefact a reader actually keeps: no external assets, no network
requests, prints cleanly, and works in light and dark. It is deliberately sober
- the numbers should do the persuading.
"""

from __future__ import annotations

import datetime
import html
from typing import List

from .model import AuditResult, Finding

_SEV_ORDER = ("critical", "high", "medium", "low")

_CSS = """
*,*::before,*::after{box-sizing:border-box}
:root{
  --bg:#ffffff; --panel:#f7f7f5; --border:#e4e4e0; --ink:#1a1a18; --muted:#6b6b66;
  --crit:#b3261e; --crit-bg:#fdecea; --high:#c2410c; --high-bg:#fff1e8;
  --med:#a16207; --med-bg:#fdf6e3; --low:#0e7490; --low-bg:#e8f6f8;
  --accent:#1a1a18;
  --mono:ui-monospace,SFMono-Regular,"SF Mono",Menlo,Consolas,monospace;
  --sans:-apple-system,BlinkMacSystemFont,"Segoe UI",Inter,Helvetica,Arial,sans-serif;
}
@media (prefers-color-scheme:dark){:root:not([data-theme="light"]){
  --bg:#161614; --panel:#1e1e1c; --border:#302f2c; --ink:#ecebe6; --muted:#9b9a93;
  --crit:#ff6b5e; --crit-bg:#3a1a17; --high:#ff9153; --high-bg:#3a2317;
  --med:#e0b544; --med-bg:#332a13; --low:#4dd0e1; --low-bg:#122e33;
  --accent:#ecebe6;
}}
html{-webkit-text-size-adjust:100%}
body{margin:0;background:var(--bg);color:var(--ink);font-family:var(--sans);
  font-size:15px;line-height:1.6;-webkit-font-smoothing:antialiased}
.wrap{max-width:940px;margin:0 auto;padding:48px 24px 96px}
header{border-bottom:2px solid var(--ink);padding-bottom:20px;margin-bottom:36px}
.eyebrow{font-family:var(--mono);font-size:11px;letter-spacing:.14em;text-transform:uppercase;
  color:var(--muted);margin:0 0 10px}
h1{font-size:30px;line-height:1.2;margin:0 0 8px;letter-spacing:-.02em;font-weight:650}
.sub{color:var(--muted);margin:0;font-size:14px}
h2{font-size:13px;font-family:var(--mono);letter-spacing:.12em;text-transform:uppercase;
  color:var(--muted);margin:56px 0 18px;font-weight:600}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:12px;margin:0 0 8px}
.card{background:var(--panel);border:1px solid var(--border);border-radius:10px;padding:16px 18px}
.card .k{font-family:var(--mono);font-size:10.5px;letter-spacing:.1em;text-transform:uppercase;
  color:var(--muted);margin-bottom:8px}
.card .v{font-size:27px;font-weight:650;letter-spacing:-.02em;line-height:1.1}
.card .u{font-size:12px;color:var(--muted);margin-top:4px}
.grade{display:inline-flex;align-items:center;justify-content:center;width:44px;height:44px;
  border-radius:10px;font-size:24px;font-weight:700;font-family:var(--mono)}
.g-A,.g-B{background:var(--low-bg);color:var(--low)}
.g-C{background:var(--med-bg);color:var(--med)}
.g-D{background:var(--high-bg);color:var(--high)}
.g-F{background:var(--crit-bg);color:var(--crit)}
.lede{background:var(--panel);border-left:3px solid var(--accent);border-radius:0 8px 8px 0;
  padding:16px 20px;margin:28px 0 0;font-size:14.5px}
.lede strong{font-weight:650}
.tablewrap{overflow-x:auto;border:1px solid var(--border);border-radius:10px}
table{width:100%;border-collapse:collapse;font-size:13.5px;min-width:520px}
th{text-align:left;font-family:var(--mono);font-size:10.5px;letter-spacing:.1em;
  text-transform:uppercase;color:var(--muted);padding:11px 14px;border-bottom:1px solid var(--border);
  font-weight:600;background:var(--panel)}
td{padding:11px 14px;border-bottom:1px solid var(--border);vertical-align:top}
tr:last-child td{border-bottom:none}
td.num{text-align:right;font-family:var(--mono);font-variant-numeric:tabular-nums;white-space:nowrap}
code{font-family:var(--mono);font-size:12.5px}
.pill{display:inline-block;font-family:var(--mono);font-size:10px;letter-spacing:.08em;
  text-transform:uppercase;padding:2px 7px;border-radius:4px;font-weight:600;white-space:nowrap}
.p-critical{background:var(--crit-bg);color:var(--crit)}
.p-high{background:var(--high-bg);color:var(--high)}
.p-medium{background:var(--med-bg);color:var(--med)}
.p-low{background:var(--low-bg);color:var(--low)}
.finding{border:1px solid var(--border);border-radius:10px;padding:18px 20px;margin-bottom:12px;
  background:var(--panel)}
.finding.critical{border-left:3px solid var(--crit)}
.finding.high{border-left:3px solid var(--high)}
.finding.medium{border-left:3px solid var(--med)}
.finding.low{border-left:3px solid var(--low)}
.fhead{display:flex;gap:10px;align-items:baseline;flex-wrap:wrap;margin-bottom:6px}
.ftitle{font-weight:650;font-size:15px}
.floc{font-family:var(--mono);font-size:12px;color:var(--muted);margin-bottom:12px;
  overflow-wrap:anywhere}
pre{margin:0 0 12px;background:var(--bg);border:1px solid var(--border);border-radius:7px;
  padding:11px 13px;overflow-x:auto;font-family:var(--mono);font-size:12.5px;line-height:1.5}
.fdetail{font-size:14px;margin:0 0 12px}
.ffix{font-size:13.5px;background:var(--bg);border:1px solid var(--border);border-radius:7px;
  padding:10px 13px}
.ffix b{font-family:var(--mono);font-size:10.5px;letter-spacing:.1em;text-transform:uppercase;
  color:var(--muted);display:block;margin-bottom:4px;font-weight:600}
.more{color:var(--muted);font-size:13.5px;text-align:center;padding:20px}
footer{margin-top:64px;padding-top:20px;border-top:1px solid var(--border);
  color:var(--muted);font-size:12.5px}
footer a{color:inherit}
@media print{body{font-size:11pt}.wrap{padding:0}.finding{break-inside:avoid}}
"""


def _esc(s: str) -> str:
    return html.escape(str(s), quote=True)


def _severity_table(result: AuditResult) -> str:
    counts = result.counts_by_severity()
    total = max(1, len(result.findings))
    rows = []
    for sev in _SEV_ORDER:
        c = counts[sev]
        if not c:
            continue
        pct = 100.0 * c / total
        rows.append(
            f"<tr><td><span class='pill p-{sev}'>{sev}</span></td>"
            f"<td class='num'>{c}</td><td class='num'>{pct:.0f}%</td></tr>"
        )
    if not rows:
        return ""
    return (
        "<div class='tablewrap'><table><thead><tr><th>Severity</th>"
        "<th class='num'>Count</th><th class='num'>Share</th></tr></thead>"
        f"<tbody>{''.join(rows)}</tbody></table></div>"
    )


def _rule_table(result: AuditResult) -> str:
    rows = []
    for (rule_id, title, sev), n in result.counts_by_rule().items():
        rows.append(
            f"<tr><td><code>{_esc(rule_id)}</code></td>"
            f"<td><span class='pill p-{sev}'>{sev}</span></td>"
            f"<td>{_esc(title)}</td><td class='num'>{n}</td></tr>"
        )
    if not rows:
        return ""
    return (
        "<div class='tablewrap'><table><thead><tr><th>Rule</th><th>Severity</th>"
        "<th>Finding</th><th class='num'>Count</th></tr></thead>"
        f"<tbody>{''.join(rows)}</tbody></table></div>"
    )


def _file_table(result: AuditResult, findings: List[Finding]) -> str:
    per_file = {}
    for f in findings:
        per_file[f.path] = per_file.get(f.path, 0) + 1
    rows = []
    ranked = sorted(result.files, key=lambda s: -per_file.get(s.path, 0))[:25]
    for src in ranked:
        n = per_file.get(src.path, 0)
        density = (1000.0 * n / src.loc) if src.loc else 0.0
        rows.append(
            f"<tr><td><code>{_esc(src.path)}</code></td>"
            f"<td class='num'>{src.form}</td>"
            f"<td class='num'>{src.loc:,}</td>"
            f"<td class='num'>{n}</td>"
            f"<td class='num'>{density:.0f}</td></tr>"
        )
    if not rows:
        return ""
    return (
        "<div class='tablewrap'><table><thead><tr><th>File</th><th class='num'>Form</th>"
        "<th class='num'>LOC</th><th class='num'>Findings</th>"
        "<th class='num'>Per kLOC</th></tr></thead>"
        f"<tbody>{''.join(rows)}</tbody></table></div>"
    )


def _finding_block(f: Finding) -> str:
    return f"""
<div class="finding {f.severity}">
  <div class="fhead">
    <span class="pill p-{f.severity}">{f.severity}</span>
    <span class="ftitle">{_esc(f.title)}</span>
    <code style="color:var(--muted)">{_esc(f.rule_id)}</code>
  </div>
  <div class="floc">{_esc(f.path)}:{f.line}</div>
  <pre>{_esc(f.snippet)}</pre>
  <p class="fdetail">{_esc(f.detail)}</p>
  <div class="ffix"><b>Remediation</b>{_esc(f.fix)}</div>
</div>"""


def build_html(result: AuditResult, root: str, max_findings: int = 250) -> str:
    counts = result.counts_by_severity()
    grade = result.grade()
    now = datetime.datetime.now().strftime("%d %B %Y")
    ordered = sorted(result.findings, key=lambda f: f.sort_key())
    shown = ordered[:max_findings]
    fixed_files = sum(1 for f in result.files if f.form == "fixed")

    blocking = counts["critical"] + counts["high"]
    if result.findings:
        lede = (
            f"This scan covered <strong>{len(result.files)} source files</strong> and "
            f"<strong>{result.total_loc:,} lines</strong> of Fortran, and raised "
            f"<strong>{len(result.findings)} findings</strong>, of which "
            f"<strong>{blocking}</strong> are rated high or critical — meaning they can change "
            f"the numbers the code produces, not merely its style. Clearing the full backlog is "
            f"estimated at <strong>{result.effort_hours:,.0f} hours</strong> of engineering work."
        )
    else:
        lede = (
            f"This scan covered <strong>{len(result.files)} source files</strong> and "
            f"<strong>{result.total_loc:,} lines</strong> of Fortran and found no issues "
            f"matching the current rule set."
        )

    more = ""
    if len(ordered) > len(shown):
        more = f"<div class='more'>{len(ordered) - len(shown):,} further findings omitted from this view.</div>"

    return f"""<title>Fortran Modernisation Audit</title>
<style>{_CSS}</style>
<div class="wrap">
<header>
  <p class="eyebrow">Static modernisation audit</p>
  <h1>Fortran codebase assessment</h1>
  <p class="sub"><code>{_esc(root)}</code> &middot; {now}</p>
</header>

<div class="grid">
  <div class="card"><div class="k">Risk grade</div>
    <div class="v"><span class="grade g-{grade}">{grade}</span></div>
    <div class="u">score {result.risk_score()}/100</div></div>
  <div class="card"><div class="k">Findings</div>
    <div class="v">{len(result.findings):,}</div>
    <div class="u">{blocking} high or critical</div></div>
  <div class="card"><div class="k">Estimated work</div>
    <div class="v">{result.effort_hours:,.0f}<span style="font-size:16px"> h</span></div>
    <div class="u">to clear the backlog</div></div>
  <div class="card"><div class="k">Code size</div>
    <div class="v">{result.total_loc:,}</div>
    <div class="u">lines, {result.total_units} program units</div></div>
  <div class="card"><div class="k">Legacy form</div>
    <div class="v">{fixed_files}</div>
    <div class="u">of {len(result.files)} files fixed-form</div></div>
</div>

<div class="lede">{lede}</div>

<h2>Severity breakdown</h2>
{_severity_table(result)}

<h2>Findings by rule</h2>
{_rule_table(result)}

<h2>Files ranked by finding density</h2>
{_file_table(result, result.findings)}

<h2>Detail</h2>
{''.join(_finding_block(f) for f in shown)}
{more}

<footer>
  Generated by <strong>fortran-audit</strong>, an open-source static analyser for legacy Fortran.
  Findings are heuristic and worth confirming against the source before acting on them.
</footer>
</div>"""
