"""Static black/grey/white dashboard for local review."""

from __future__ import annotations

import html
import json
from pathlib import Path
from typing import Any

CSS = """
:root{--bg:#0b0b0b;--panel:#151515;--line:#2b2b2b;--text:#f3f3f3;--muted:#a8a8a8;--good:#f3f3f3;--bad:#777}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--text);font:14px ui-sans-serif,system-ui,sans-serif}
header{padding:28px;border-bottom:1px solid var(--line)}h1{margin:0;font-size:28px;letter-spacing:-.04em}
.sub{color:var(--muted);margin-top:6px}.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:12px;padding:20px}
.card{background:var(--panel);border:1px solid var(--line);border-radius:12px;padding:18px}
.kpi{font-size:30px;font-weight:700}.label{color:var(--muted);font-size:12px;text-transform:uppercase;letter-spacing:.08em}
section{padding:0 20px 28px}h2{font-size:16px;margin:18px 0 10px}table{width:100%;border-collapse:collapse;background:var(--panel);border:1px solid var(--line)}
th,td{text-align:left;padding:10px;border-bottom:1px solid var(--line);font-size:13px}th{color:var(--muted);font-weight:500}
.pill{display:inline-block;padding:4px 8px;border-radius:999px;border:1px solid var(--line);font-size:12px}
.good{border-color:var(--good)}.bad{border-color:var(--bad);color:var(--muted)}
pre{white-space:pre-wrap;word-break:break-word;background:var(--panel);border:1px solid var(--line);padding:14px;border-radius:10px}
footer{padding:20px;color:var(--muted);border-top:1px solid var(--line)}
"""

DASHBOARD = """<!doctype html>
<html><head><meta charset="utf-8"><title>Agent EthanHunt</title><style>{css}</style></head>
<body><header><h1>Agent EthanHunt</h1><div class="sub">Trace-driven optimization · local review</div></header>
<div class="grid">
<div class="card"><div class="label">Profile</div><div class="kpi">{spans}</div><div class="sub">spans analyzed</div></div>
<div class="card"><div class="label">LLM calls</div><div class="kpi">{llm_calls}</div><div class="sub">ops in traces</div></div>
<div class="card"><div class="label">Findings</div><div class="kpi">{findings}</div><div class="sub">optimization candidates</div></div>
<div class="card"><div class="label">Savings</div><div class="kpi">${cost_savings:.4f}</div><div class="sub">{cost_reduction:.1f}% cost reduction</div></div>
<div class="card"><div class="label">Latency</div><div class="kpi">{latency_reduction:.1f}%</div><div class="sub">{latency_ms:.1f}ms saved</div></div>
<div class="card"><div class="label">Monitor</div><div class="kpi">{monitor_state}</div><div class="sub">{monitor_health}</div></div>
</div>
<section><h2>Optimization candidates</h2><table><tr><th>Detector</th><th>Operation</th><th>Class</th><th>Confidence</th><th>Evidence</th></tr>{rows}</table></section>
<section><h2>Validation</h2><table><tr><th>Finding</th><th>Equivalence</th><th>Exceptions</th><th>Release</th></tr>{validation_rows}</table></section>
<section><h2>Raw data</h2><pre>{data}</pre></section>
<footer>Human approval required. Agent EthanHunt never modifies production agents automatically.</footer>
</body></html>"""


def dashboard(
    profile: dict[str, Any] | None = None,
    findings: list[dict[str, Any]] | None = None,
    monitor_state: dict[str, Any] | None = None,
    out: str | Path = "out/dashboard.html",
    validation: dict[str, Any] | None = None,
) -> Path:
    profile = profile or {}
    findings = findings or []
    monitor_state = monitor_state or {}
    validation = validation or {}
    rows = "".join(
        "<tr>"
        f"<td>{esc(f.get('detector'))}</td>"
        f"<td>{esc(f.get('name'))}</td>"
        f"<td>{esc((f.get('class_info') or {}).get('class'))}</td>"
        f"<td>{f.get('confidence', 0):.2f}</td>"
        f"<td>{len(f.get('evidence') or [])}</td>"
        "</tr>"
        for f in findings
    )
    validations = validation.get("results") if "results" in validation else ([validation] if "gates" in validation else [])
    validation_rows = "".join(
        "<tr>"
        f"<td>{esc(v.get('finding_id'))}</td>"
        f"<td>{v.get('functional_equivalence', 0):.0%}</td>"
        f"<td>{v.get('exceptions', 0)}</td>"
        f"<td>{'YES' if v.get('release_allowed') else 'NO'}</td>"
        "</tr>"
        for v in validations
    )
    monitor_results = monitor_state.get("results", [monitor_state]) if monitor_state else []
    monitor_item = monitor_results[0] if monitor_results else {}
    metrics = monitor_item.get("metrics", {})
    state = monitor_item.get("state", "n/a")
    health = monitor_item.get("health", "not run")
    payload = json.dumps({"profile": profile, "findings": findings, "monitor": monitor_state, "validation": validation}, indent=2, default=str)
    target = Path(out)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(
        DASHBOARD.format(
            css=CSS,
            spans=profile.get("span_count", 0),
            llm_calls=profile.get("llm_call_count", 0),
            findings=len(findings),
            cost_savings=metrics.get("cost_savings_usd", 0.0),
            cost_reduction=metrics.get("cost_reduction_pct", 0.0),
            latency_reduction=metrics.get("latency_reduction_pct", 0.0),
            latency_ms=max(0.0, metrics.get("original_latency_ms_total", 0.0) - metrics.get("replacement_latency_ms_total", 0.0)),
            monitor_state=esc(str(state)),
            monitor_health=esc(str(health)),
            rows=rows or '<tr><td colspan="5">No findings</td></tr>',
            validation_rows=validation_rows or '<tr><td colspan="4">No validation run</td></tr>',
            data=esc(payload),
        ),
        encoding="utf-8",
    )
    return target


def esc(value: Any) -> str:
    return html.escape(str(value))
