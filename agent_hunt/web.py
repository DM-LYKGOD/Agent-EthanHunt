"""OpenAI-grade local web UI for Agent EthanHunt.

No login is required. This server is intended for localhost use only.
"""

from __future__ import annotations

import html
import json
import secrets
import threading
import webbrowser
from datetime import datetime, timezone
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, quote, urlparse

from . import __version__
from . import adoption, auth, cli, graph, integrations, llm, pipeline, traces

MAX_BODY_BYTES = 65536
CSRF_FIELD = "csrf"
EXPENSIVE_OPS = {"/run", "/ingest", "/credentials"}
RATE_WINDOW_SECONDS = 60
RATE_MAX_OPS = 5

CSS = """
:root{--bg:#0a0a0b;--panel:#141416;--sidebar:#0b0b0c;--sidebar-text:#eaeaeb;--sidebar-muted:#8c8c92;--text:#eaeaeb;--muted:#8c8c92;--line:#262629;--soft:#1a1a1c;--accent:#ffffff;--accent-hover:#d9d9da;--success:#22c55e;--warn:#f59e0b;--danger:#ef4444;--ring:#333338;--viz1:#8b5cf6;--viz2:#0891b2;--viz3:#d97706;--viz4:#db2777}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--text);font:14px/1.5 ui-sans-serif,system-ui,-apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif;-webkit-font-smoothing:antialiased}
a{color:inherit}.app{display:grid;grid-template-columns:248px minmax(0,1fr);min-height:100vh}
.skip-link{position:absolute;left:-9999px;top:24px;z-index:100;background:#fff;color:#0a0a0b;padding:10px 16px;border-radius:8px;text-decoration:none;font-weight:600}
.skip-link:focus{left:24px}
.sidebar{background:var(--sidebar);color:var(--sidebar-text);padding:22px 16px;position:sticky;top:0;height:100vh;display:flex;flex-direction:column}
.nav-section{margin-top:22px;border-top:1px solid var(--line);padding-top:16px}.nav-heading{font-size:11px;color:var(--sidebar-muted);text-transform:uppercase;letter-spacing:.08em;font-weight:700;padding:0 12px;margin-bottom:8px}.nav-section a{display:block;padding:8px 12px;border-radius:9px;color:#b7b7c2;text-decoration:none;font-size:12px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}.nav-section a:hover{background:#1d1d20;color:#fff}.nav-section a.active{background:#242429;color:#fff}.nav-empty{color:var(--sidebar-muted);font-size:11px;padding:4px 12px}
.brand{display:flex;align-items:center;gap:12px;padding:0 8px}.brand-mark{width:34px;height:34px;border-radius:10px;background:#fff;color:#0a0a0b;display:grid;place-items:center;font-weight:800;letter-spacing:-.05em}.brand-name{font-weight:800;letter-spacing:-.02em}.brand-sub{color:var(--sidebar-muted);font-size:11px;margin-top:2px}
.nav{display:grid;gap:5px;margin-top:28px}.nav a{padding:11px 14px;border-radius:10px;color:#b7b7c2;text-decoration:none;font-weight:500;display:flex;align-items:center;gap:10px}.nav a:hover{background:#1d1d20;color:#fff}.nav a.active{background:#242429;color:#fff}
.sidebar-foot{margin-top:auto}.foot-card{border:1px solid #262629;border-radius:12px;padding:14px;background:#0f0f11}.foot-title{font-size:12px;font-weight:700}.foot-text{font-size:11px;color:var(--sidebar-muted);margin-top:5px;line-height:1.45}
.main{min-width:0}.topbar{height:64px;border-bottom:1px solid var(--line);background:#0a0a0b;backdrop-filter:blur(10px);display:flex;align-items:center;justify-content:space-between;padding:0 32px;position:sticky;top:0;z-index:5}.topbar-title{font-weight:700;letter-spacing:-.01em}.topbar-meta{font-size:11px;color:var(--sidebar-muted);border:1px solid var(--line);border-radius:999px;padding:3px 10px;background:#0f0f11}
.content{padding:32px 32px 64px;max-width:1240px;margin:0 auto}.page-head{display:flex;justify-content:space-between;gap:20px;align-items:flex-start;margin-bottom:28px}.page-title{font-size:30px;line-height:1.1;letter-spacing:-.045em;margin:0 0 8px}.page-sub{color:var(--muted);margin:0;max-width:720px}
.button,button{display:inline-flex;align-items:center;justify-content:center;gap:7px;border:0;border-radius:10px;padding:10px 16px;background:var(--accent);color:#0a0a0b;font:inherit;font-weight:650;text-decoration:none;cursor:pointer}button:hover,.button:hover{background:#d9d9da}
.button.secondary{background:#1a1a1c;color:var(--text);border:1px solid var(--line)}.button.secondary:hover{border-color:#333338}.button.ghost{background:transparent;color:var(--muted);border:none}.button.ghost:hover{background:var(--soft)}
.button.danger{background:var(--danger);color:#fff}.button.danger:hover{background:#dc2626}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:14px;margin-bottom:22px}
.card,.panel{background:var(--panel);border:1px solid var(--line);border-radius:12px;box-shadow:0 1px 2px rgba(0,0,0,.3)}.card{padding:18px}.panel{padding:22px;margin-bottom:18px}.panel-head{display:flex;justify-content:space-between;align-items:center;gap:16px;margin-bottom:18px}.panel h2{margin:0;font-size:16px;letter-spacing:-.02em}.label{font-size:11px;font-weight:700;letter-spacing:.08em;text-transform:uppercase;color:var(--sidebar-muted)}.kpi{font-size:28px;font-weight:760;letter-spacing:-.05em;margin-top:8px}.sub{font-size:12px;color:var(--muted);margin-top:4px}
.pill,.badge{display:inline-flex;align-items:center;gap:5px;border:1px solid var(--line);border-radius:999px;padding:3px 9px;font-size:11px;background:#0f0f11;color:var(--muted)}.pill.good{color:var(--success);background:#0f1c14;border-color:#1f3a2b}.pill.warn{color:var(--warn);background:#1e1a0e;border-color:#3e2f07}.pill.danger{color:var(--danger);background:#1c1214;border-color:#3d1a1c}
.flow{display:flex;align-items:stretch;gap:10px;overflow:auto;padding:4px 0 8px}.node{min-width:150px;border:1px solid var(--line);border-radius:12px;padding:14px;background:#0f0f11}.node b{display:block;margin-bottom:4px;font-size:13px}.arrow{align-self:center;color:var(--muted)}.llm{border-style:dashed;background:#1a130c;border-color:#5a3a13}.api{background:#0e1820;border-color:#284659}.task{background:#101110}.code-layer{background:#121214;border-color:#262629}
.trace-tree{display:grid;gap:8px;max-height:520px;overflow:auto;padding:6px 2px}
.trace-row{display:grid;grid-template-columns:18px minmax(180px,1fr) 110px 110px 90px;gap:10px;align-items:center;border:1px solid var(--line);border-radius:9px;padding:8px 10px;background:#0f0f11;font-size:12px}
.trace-row .op{display:inline-flex;align-items:center;gap:7px;min-width:0}.trace-row .op b{white-space:nowrap;overflow:hidden;text-overflow:ellipsis}.trace-row.api{background:#0e1820;border-color:#284659}.trace-row.llm{background:#1a130c;border-color:#5a3a13}.trace-row.task{background:#101110}
.trace-row .meta{color:var(--muted);font-size:11px}.trace-connector{color:var(--muted);font-family:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace}
.table-wrap{overflow-x:auto}table{width:100%;border-collapse:collapse}th{text-align:left;font-size:11px;color:var(--sidebar-muted);font-weight:700;text-transform:uppercase;letter-spacing:.06em;padding:10px 12px;border-bottom:1px solid var(--line)}td{padding:12px;border-bottom:1px solid var(--line);font-size:13px;vertical-align:top}tr:last-child td{border-bottom:0}
.empty{padding:40px;border:1px dashed #262629;border-radius:12px;color:var(--muted);text-align:center;background:#0f0f11}
.steps{display:grid;gap:16px}.step{display:grid;grid-template-columns:34px minmax(0,1fr);gap:14px}.step-num{width:30px;height:30px;border-radius:999px;background:#0a0a0b;color:#fff;display:grid;place-items:center;font-size:12px;font-weight:750}.step-body{border:1px solid var(--line);border-radius:12px;padding:20px;background:#0f0f11}.step-body h3{margin:0 0 6px;font-size:15px}.step-body p{margin:0 0 12px;color:var(--muted);font-size:13px}
pre{background:#0a0a0b;color:#eaeaeb;border-radius:10px;padding:14px;overflow:auto;font-size:12.5px;line-height:1.55;margin:10px 0 0;border:1px solid var(--line)}code{font-family:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace}
.method-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(260px,1fr));gap:14px;margin-top:14px}.method{border:1px solid var(--line);border-radius:12px;padding:16px;background:#0f0f11}.method h4{margin:0 0 6px;font-size:14px}.method p{margin:0;color:var(--muted);font-size:12.5px}
.form-grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:14px;max-width:820px}.field{display:grid;gap:6px}.field.full{grid-column:1/-1}.field label{font-size:12px;color:var(--sidebar-muted);font-weight:600}input,select{width:100%;border:1px solid var(--line);border-radius:10px;padding:10px 12px;background:#0a0a0b;color:var(--text);font:inherit}input:focus,select:focus{outline:2px solid #333338;outline-offset:1px}
.alert{border:1px solid var(--line);background:#0f0f11;padding:12px 14px;border-radius:10px;margin-bottom:16px;font-size:13px}.alert.error{border-color:#3d1a1c;background:#1c1214}.muted{color:var(--muted)}.small{font-size:12px}
.toolbar{display:flex;flex-wrap:wrap;gap:10px;align-items:center;margin-top:12px}.status-dot{width:8px;height:8px;border-radius:50%;background:#4b4b52;display:inline-block}.status-dot.good{background:var(--success)}.btn-small{padding:7px 10px;font-size:12px;border-radius:8px}
details{margin-top:14px}summary{cursor:pointer;color:var(--muted);font-size:12px;font-weight:600}.history-empty{padding:26px;border:1px dashed #262629;border-radius:12px;color:var(--muted);background:#0f0f11}
:where(a,button,input,select,summary,[tabindex]):focus-visible{outline:2px solid #f4f4f5;outline-offset:2px;border-radius:8px}
main:focus{outline:none}main{scroll-margin-top:80px}
.label,th,.pill,.badge{font-size:12px;letter-spacing:.04em}
.button.danger{background:#b91c1c;color:#fff}
summary{min-height:24px;line-height:24px;display:inline-flex;align-items:center}
pre:focus-visible{outline:2px solid #f4f4f5;outline-offset:2px}
.toolbar code,.toolbar .small{min-width:0;overflow-wrap:anywhere}
@media(max-width:860px){.app{grid-template-columns:1fr}.sidebar{position:static;height:auto;padding:18px}.nav{display:flex;flex-wrap:wrap;margin-top:18px}.sidebar-foot{display:none}.content{padding:24px 18px 44px}.topbar{padding:0 18px}.form-grid{grid-template-columns:1fr}.page-head{display:block}.page-head .button{margin-top:14px}}
.chart-wrap{display:flex;align-items:center;justify-content:center;gap:8px;overflow:auto;padding:6px 0}
.chart-canvas{background:#0f0f11;border:1px solid var(--line);border-radius:10px}
.bar{transition:filter .15s}
.bar:hover{filter:brightness(1.15)}
.x-label{fill:#8c8c92;font-size:11px;text-anchor:middle}
.y-label{fill:#8c8c92;font-size:11px;text-anchor:end}
.axis-line{stroke:#262629}
.grid-line{stroke:#1a1a1c;stroke-dasharray:4,4}
.tooltip{position:absolute;pointer-events:none;background:#1a1a1c;border:1px solid #333338;border-radius:8px;padding:8px 10px;color:#eaeaeb;font-size:12px;box-shadow:0 4px 12px rgba(0,0,0,.35);white-space:nowrap;opacity:0;transition:opacity .2s}
.tooltip.show{opacity:1}
.chart-title{font-size:14px;color:#b7b7c2;margin-bottom:10px}
.stat-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:14px;margin-bottom:22px}
.stat-card{background:#0f0f11;border:1px solid var(--line);border-radius:12px;padding:18px}
.stat-card .value{font-size:28px;font-weight:760;letter-spacing:-.05em;margin-top:8px}
.stat-card .label{font-size:11px;font-weight:700;letter-spacing:.08em;text-transform:uppercase;color:var(--sidebar-muted)}
.stat-card .sub{font-size:12px;color:var(--muted);margin-top:4px}
/* Charts */
.chart-wrap{display:flex;align-items:center;justify-content:center;gap:8px;overflow:auto;padding:6px 0}
.chart-canvas{background:#0f0f11;border:1px solid var(--line);border-radius:10px}
.bar{transition:filter .15s}
.bar:hover{filter:brightness(1.15)}
.x-label{fill:#8c8c92;font-size:11px;text-anchor:middle}
.y-label{fill:#8c8c92;font-size:11px;text-anchor:end}
.axis-line{stroke:#262629}
.grid-line{stroke:#1a1a1c;stroke-dasharray:4,4}
.tooltip{position:absolute;pointer-events:none;background:#1a1a1c;border:1px solid #333338;border-radius:8px;padding:8px 10px;color:#eaeaeb;font-size:12px;box-shadow:0 4px 12px rgba(0,0,0,.35);white-space:nowrap;opacity:0;transition:opacity .2s}
.tooltip.show{opacity:1}
.chart-title{font-size:14px;color:#b7b7c2;margin-bottom:10px}
.stat-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:14px;margin-bottom:22px}
.stat-card{background:#0f0f11;border:1px solid var(--line);border-radius:12px;padding:18px}
.stat-card .value{font-size:28px;font-weight:760;letter-spacing:-.05em;margin-top:8px}
.stat-card .label{font-size:11px;font-weight:700;letter-spacing:.08em;text-transform:uppercase;color:var(--sidebar-muted)}
.stat-card .sub{font-size:12px;color:var(--muted);margin-top:4px}
.refresh-indicator{font-size:11px;color:var(--sidebar-muted);margin-top:3px}
"""

PAGE = """<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Agent EthanHunt</title><style>{css}</style></head>
<body><a class="skip-link" href="#main">Skip to main content</a><div class="app"><aside class="sidebar"><div class="brand"><div class="brand-mark">AE</div><div><div class="brand-name">Agent EthanHunt</div><div class="brand-sub">Optimization workspace</div></div></div>
<nav class="nav" aria-label="Primary">{nav}</nav><div class="sidebar-foot"><div class="foot-card"><div class="foot-title">Local workspace</div><div class="foot-text">No login required. Traces and credentials stay on this machine.</div></div></div></aside>
<div class="main"><header class="topbar"><div class="topbar-title">{title}</div><div class="topbar-meta">{meta}</div></header><main id="main" class="content">{body}</main></div></div></body></html>"""


class WebState:
    def __init__(self, root: str | Path | None = None):
        self.root = Path(root or Path.cwd())
        self.csrf: str = secrets.token_hex(32)
        self._lock = threading.Lock()
        self.profile: dict[str, Any] = {}
        self.findings: list[dict[str, Any]] = []
        self.validation: dict[str, Any] = {}
        self.monitor: dict[str, Any] = {}
        self.history: list[dict[str, Any]] = []
        self.last_refresh: float = 0.0
        self.operation_times: dict[str, list[float]] = {}

    def reload(self) -> None:
        base = self.root / "out"
        with self._lock:
            self.profile = _safe_load(base / "profile.json", {})
            self.findings = _safe_load(base / "findings.json", [])
            self.validation = _safe_load(base / "validation.json", {})
            self.monitor = _safe_load(base / "monitor.json", {})
            self.history = _safe_load(base / "workflow-history.json", [])
            self.last_refresh = datetime.now(timezone.utc).timestamp()

    def allow_expensive_op(self, client_ip: str) -> bool:
        now = datetime.now(timezone.utc).timestamp()
        with self._lock:
            times = [t for t in self.operation_times.get(client_ip, []) if now - t < RATE_WINDOW_SECONDS]
            if len(times) >= RATE_MAX_OPS:
                return False
            times.append(now)
            self.operation_times[client_ip] = times
            return True

    def add_history(self, source: str, label: str, spans: int, trace_file: Path) -> None:
        entry = {
            "source": source,
            "label": label or source,
            "spans": spans,
            "trace_file": str(trace_file),
            "timestamp": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "status": "imported",
        }
        self.history.insert(0, entry)
        self.history = self.history[:50]
        _write_json(self.root / "out" / "workflow-history.json", self.history)

    def roi(self) -> dict[str, Any]:
        monitors = self.monitor.get("results") if "results" in self.monitor else ([self.monitor] if self.monitor else [])
        metrics = _aggregate_metrics(monitors) if monitors else {}
        validations = [self.validation] if "gates" in self.validation else (self.validation.get("results", []) if self.validation else [])
        total_original_cost = sum(float(item.get("original_cost_usd", 0)) for item in validations)
        total_original = sum(float(item.get("original_latency_ms", 0)) for item in validations)
        total_replacement = sum(float(item.get("replacement_latency_ms", 0)) for item in validations)
        success = sum(1 for item in validations if item.get("functional_equivalence", 0) >= 0.95)
        return {
            "cost_savings_usd": metrics.get("cost_savings_usd", total_original_cost),
            "cost_reduction_pct": metrics.get("cost_reduction_pct", _pct(total_original_cost, 0.0)),
            "latency_reduction_pct": metrics.get("latency_reduction_pct", _pct(total_original, total_replacement)),
            "success_rate": (success / len(validations)) if validations else 0.0,
            "monitor_health": monitors[0].get("health", 0.0) if monitors else 0.0,
            "tokens_saved": metrics.get("tokens_saved", 0),
            "llm_calls_avoided": metrics.get("llm_calls_avoided", len(validations)),
            "spans_analyzed": self.profile.get("span_count", 0),
            "llm_calls_profiled": self.profile.get("llm_call_count", 0),
            "opportunities": len(self.findings),
            "validated_replacements": len(validations),
            "release_allowed": sum(1 for item in validations if item.get("release_allowed")),
            "exceptions": sum(int(item.get("exceptions", 0)) for item in validations),
            "regressions": sum(int(item.get("regression_count", 0)) for item in validations),
            "p95_latency_ms": _p95(self.profile),
        }


def _pct(before: float, after: float) -> float:
    return round((before - after) / before * 100, 2) if before else 0.0


def _aggregate_metrics(monitors: list[dict[str, Any]]) -> dict[str, Any]:
    cases = sum(int(m.get("observed_cases", 0)) for m in monitors)
    matched = sum(int(m.get("exceptions", 0)) for m in monitors)  # exceptions = non-matched/errors
    avoided = sum(int(m.get("llm_calls_avoided", 0)) for m in monitors)
    cost_before = sum(float(m.get("original_cost_usd_total", 0)) for m in monitors)
    cost_after = sum(float(m.get("replacement_cost_usd_total", 0)) for m in monitors)
    latency_before = sum(float(m.get("original_latency_ms_total", 0)) for m in monitors)
    latency_after = sum(float(m.get("replacement_latency_ms_total", 0)) for m in monitors)
    return {
        "observed_cases": cases,
        "llm_calls_avoided": avoided,
        "cost_savings_usd": round(cost_before - cost_after, 6),
        "cost_reduction_pct": _pct(cost_before, cost_after),
        "original_cost_usd_total": round(cost_before, 6),
        "replacement_cost_usd_total": round(cost_after, 6),
        "original_latency_ms_total": round(latency_before, 3),
        "replacement_latency_ms_total": round(latency_after, 3),
        "latency_reduction_pct": _pct(latency_before, latency_after),
        "tokens_saved": sum(int(m.get("tokens_saved", 0)) for m in monitors),
    }


def _p95(profile: dict[str, Any]) -> float:
    values = []
    for trace in profile.get("traces", []):
        for node in trace.get("nodes", []):
            if node.get("operation_type") == "llm":
                values.append(float(node.get("duration_ms", 0)))
    if not values:
        return 0.0
    values.sort()
    index = max(0, min(len(values) - 1, -(-len(values) * 95 // 100) - 1))
    return round(values[index], 2)


def _page(body: str, *, title: str = "Agent EthanHunt", active: str = "/", meta: str | None = None, state: WebState | None = None) -> str:
    items = [("/", "Overview"), ("/workflows", "Workflows"), ("/integrations", "Integrate"), ("/runs", "Runs"), ("/replacements", "Replacements"), ("/credentials", "Credentials"), ("/monitor", "Monitoring")]
    nav = "".join(
        f'<a href="{href}" class="{"active" if href == active else ""}"' + (' aria-current="page"' if href == active else "") + f'>{label}</a>'
        for href, label in items
    )
    workflows = ""
    if state and state.history:
        links = "".join(
            f'<a href="/workflow?trace_file={quote(str(item.get("trace_file", "")))}" title="{html.escape(str(item.get("label", "workflow")))}" class="{"active" if active.startswith("/workflow") and str(item.get("trace_file", "")) == str(state.history[0].get("trace_file", "")) else ""}">{html.escape(str(item.get("label", "workflow"))[:30])}</a>'
            for item in state.history[:20]
        )
        workflows = f'<div class="nav-section"><div class="nav-heading">Connected workflows</div>{links}</div>'
    else:
        workflows = '<div class="nav-section"><div class="nav-heading">Connected workflows</div><div class="nav-empty">No workflows yet</div></div>'
    nav = nav + workflows
    return PAGE.format(css=CSS, nav=nav, title=html.escape(title), meta=meta or f"Local · v{__version__}", body=body)


def _dashboard(state: WebState) -> str:
    roi = state.roi()
    kpis = [
        ("Cost savings", f"${roi['cost_savings_usd']:.4f}", f"{roi['cost_reduction_pct']:.1f}% reduction"),
        ("Latency improvement", f"{roi['latency_reduction_pct']:.1f}%", "observed cases"),
        ("Success rate", f"{roi['success_rate']:.0%}", "validated replacements"),
        ("Monitor health", f"{roi['monitor_health']:.0%}", "latest run"),
        ("LLM calls avoided", roi["llm_calls_avoided"], "observed cases"),
        ("Tokens saved", roi["tokens_saved"], "observed cases"),
        ("P95 latency", f"{roi['p95_latency_ms']:.1f} ms", "LLM nodes"),
        ("Validated replacements", roi["validated_replacements"], "validation"),
        ("Release allowed", roi["release_allowed"], "gates passed"),
        ("Exceptions", roi["exceptions"], "validation"),
        ("Regressions", roi["regressions"], "validation"),
        ("LLM calls profiled", roi["llm_calls_profiled"], "profile"),
    ]
    cards = "".join(
        f'<div class="card"><div class="label">{label}</div><div class="kpi">{value}</div><div class="sub">{sub}</div></div>'
        for label, value, sub in kpis
    )
    return f"""<div class="page-head"><div><h1 class="page-title">Overview</h1><p class="page-sub">Measure the impact of deterministic replacements across your agent workflows.</p></div><a class="button" href="/integrations">Integrate agent →</a></div>
<div class="grid">{cards}</div>
<div class="panel"><div class="panel-head"><h2>Integrated workflow</h2><span class="pill dark">Live map</span></div>{_workflow_diagram(state)}{_run_toolbar(state)}</div>
{_history_panel(state)}
{_replacement_table(state)}"""


def _run_toolbar(state: WebState) -> str:
    last_trace = state.history[0].get("trace_file", "traces.jsonl") if state.history else "traces.jsonl"
    return f"""<div class="toolbar"><span class="small muted">Trace: <code>{html.escape(str(last_trace))}</code></span>
<form method="post" action="/run" style="display:flex;gap:8px;align-items:center;margin:0">
<input type="hidden" name="trace_file" value="{html.escape(str(last_trace))}">
<input type="hidden" name="adoption" value="auto">
{_csrf_field(state)}
<button class="button" type="submit">Run full optimization</button></form>
<a class="button secondary" href="/runs">View run history →</a></div>"""


def _workflow_diagram(state: WebState | None = None) -> str:
    nodes = [
        ("Your agent", "LangChain, LangGraph, or any framework", ""),
        ("LLM node", "probabilistic call", "llm"),
        ("Agent EthanHunt", "evidence + decision", "code-layer"),
        ("Deterministic code", "Python or Node.js", "code-layer"),
        ("Monitor", "fallback + repair", "code-layer"),
    ]
    if state and state.findings:
        findings = state.findings[:6]
        nodes[1] = (
            f"{len(findings)} LLM candidates",
            ", ".join(sorted({str(f.get('name', 'llm')) for f in findings})[:3]),
            "llm",
        )
    blocks = []
    for index, (title, detail, css_class) in enumerate(nodes):
        blocks.append(f"<div class='node {css_class}'><b>{html.escape(title)}</b><span class='sub'>{html.escape(detail)}</span></div>")
        if index < len(nodes) - 1:
            blocks.append("<div class='arrow'>→</div>")
    return f"<div class='flow'>{''.join(blocks)}</div>"


def _chart_colors(n: int) -> list[str]:
    return ["#8b5cf6", "#0891b2", "#d97706", "#db2777", "#84cc16", "#ef4444"][n % 6]

def _workflow_chart(spans: list[dict[str, Any]]) -> str:
    nodes = [n for n in spans if n.get("name") != "refund_workflow"]
    if not nodes:
        return ""
    max_dur = max(float(n.get("duration_ms", 0)) for n in nodes) or 1
    max_cost = max(float(n.get("cost_usd", 0)) for n in nodes) or 1
    max_tok = max(float(n.get("tokens_in", 0)) + float(n.get("tokens_out", 0)) for n in nodes) or 1
    bars = []
    width, height = 700, 300
    for i, node in enumerate(nodes[:12]):
        dur = float(node.get("duration_ms", 0))
        cost = float(node.get("cost_usd", 0))
        dur_h = round(dur / max_dur * 160)
        cost_h = round(cost / max_cost * 80)
        color = _chart_colors(i)
        label = str(node.get("name", "span"))[:24]
        bars.append(f"""
        <g transform="translate({i * 58}, {260 - dur_h})">
          <rect class="bar" x="2" y="{260 - dur_h}" width="44" height="{dur_h}" fill="{color}" data-tip="{html.escape(label)}: {dur:.0f}ms"/>
          <rect y="{260 - dur_h - cost_h}" width="44" height="{cost_h}" fill="{color}" opacity="0.5" data-tip="{html.escape(label)}: cost ${cost:.4f}"/>
        </g>
        <text class="x-label" x="{i * 58 + 24}" y="282">{html.escape(label)}</text>
        """)
    return f"""
    <svg class="chart-canvas" width="{width}" height="{height}" role="img" aria-label="LLM call latency and cost per operation">
      <rect width="100%" height="100%" fill="#0f0f11"/>
      {''.join(bars)}
      <text class="chart-title" x="20" y="26">Per-span LLM call duration (dark) and cost (light)</text>
    </svg>
    """

def _workflow_stats(state: WebState, trace_file: str) -> dict[str, Any]:
    findings = state.findings or []
    validations = [state.validation] if "gates" in state.validation else (state.validation.get("results", []) if state.validation else [])
    monitor_items = state.monitor.get("results") if "results" in state.monitor else ([state.monitor] if state.monitor else [])
    monitor_item = monitor_items[0] if monitor_items else {}
    metrics = monitor_item.get("metrics", {})
    cost_before = sum(float(v.get("original_cost_usd", 0)) for v in validations)
    cost_after = sum(float(v.get("replacement_cost_usd", 0)) for v in validations)
    latency_before = sum(float(v.get("original_latency_ms", 0)) for v in validations)
    latency_after = sum(float(v.get("replacement_latency_ms", 0)) for v in validations)
    success = sum(1 for v in validations if v.get("functional_equivalence", 0) >= 0.95)
    return {
        "trace_file": trace_file,
        "findings": len(findings),
        "validated_replacements": len(validations),
        "release_allowed": sum(1 for v in validations if v.get("release_allowed")),
        "cost_savings_usd": round(cost_before - cost_after, 6),
        "cost_reduction_pct": _pct(cost_before, cost_after),
        "latency_reduction_pct": _pct(latency_before, latency_after),
        "success_rate": (success / len(validations)) if validations else 0.0,
        "monitor_health": monitor_item.get("health", 0.0),
        "state": monitor_item.get("state", "n/a"),
        "language": monitor_item.get("language", "python"),
    }


def _trace_visualization(trace_file: str, root: str | Path | None = None) -> str:
    path = Path(trace_file)
    if not path.is_absolute():
        path = (Path(root) / path) if root is not None else path
    path = path.resolve()
    if root is not None and not path.is_relative_to(Path(root).resolve()):
        return "<div class='empty'>Trace file is outside the workspace.</div>"
    if not path.exists():
        return "<div class='empty'>Trace file not found. Import/connect this workflow again to regenerate the workflow diagram.</div>"
    try:
        spans = traces.load_spans(path)
        data = graph.profile(spans)
    except Exception:
        return "<div class='empty'>Could not parse this trace file.</div>"
    traced = data.get("traces", [])
    if not traced:
        return "<div class='empty'>No spans found in this trace.</div>"
    trace = traced[0]
    nodes = trace.get("nodes", [])
    markdown = []
    for node in nodes:
        depth = 0
        parent = node.get("parent_id")
        seen = set()
        while parent and parent not in seen:
            seen.add(parent)
            depth += 1
            parent = next((n.get("parent_id") for n in nodes if n.get("span_id") == parent), None)
        connector = "└─ " if depth else "● "
        indent = "  " * depth
        kind = str(node.get("operation_type", "task"))
        label = str(node.get("name", "span"))
        meta = f"{float(node.get('duration_ms', 0)):.0f} ms"
        if node.get("model"):
            meta += f" · {node['model']}"
        if node.get("tokens_in") or node.get("tokens_out"):
            meta += f" · {node.get('tokens_in', 0)}+{node.get('tokens_out', 0)} tok"
        markdown.append(
            f"<div class='trace-row {html.escape(kind)}' title='{html.escape(label)}'>"
            f"<span class='trace-connector'>{indent}{connector}</span>"
            f"<span class='op'><b>{html.escape(label)}</b></span>"
            f"<span class='meta'>{html.escape(kind)}</span>"
            f"<span>{html.escape(meta)}</span>"
            f"<span class='meta'>${float(node.get('cost_usd', 0)):.4f}</span>"
            "</div>"
        )
    summary = (
        f"<div class='toolbar'><span class='pill'>{len(nodes)} spans</span>"
        f"<span class='pill'>{data.get('llm_call_count', 0)} LLM calls</span>"
        f"<span class='pill'>{trace.get('duration_ms', 0):.0f} ms total</span></div>"
    )
    return f"{_workflow_chart(nodes)}<div class='trace-tree'>{''.join(markdown)}</div>{summary}"


def _workflows_view(state: WebState) -> str:
    if not state.history:
        body = (
            "<div class='empty'>No workflows connected yet.<br><br>"
            "Go to <a href='/integrations'>Integrate</a> and import or connect a trace source. "
            "Connected workflows will appear here and in the left sidebar.</div>"
        )
    else:
        rows = "".join(
            "<tr>"
            f"<td><b><a href='/workflow?trace_file={quote(str(item.get('trace_file', '')))}'>{html.escape(str(item.get('label', 'workflow')))}</a></b><div class='small muted'>{html.escape(str(item.get('trace_file', '')))}</div></td>"
            f"<td><span class='badge'>{html.escape(str(item.get('source', 'source')))}</span></td>"
            f"<td>{item.get('spans', 0)}</td>"
            f"<td>{html.escape(str(item.get('timestamp', '')))}</td>"
            f"<td><span class='pill good'>{html.escape(str(item.get('status', 'imported')))}</span></td>"
            "</tr>"
            for item in state.history
        )
        body = f"<div class='table-wrap' tabindex='0' role='region' aria-label='Connected workflows'><table><tr><th scope='col'>Workflow</th><th scope='col'>Source</th><th scope='col'>Spans</th><th scope='col'>Last run</th><th scope='col'>Status</th></tr>{rows}</table></div>"
    selected_trace = str(state.history[0].get("trace_file", "")) if state.history else ""
    return f"""<div class="page-head"><div><h1 class="page-title">Workflows</h1><p class="page-sub">All connected workflows. Select one to view its live execution map and statistics.</p></div><a class="button" href="/integrations">Connect workflow →</a></div>
<div class="panel"><div class="panel-head"><h2>Connected workflows</h2><span class="pill">{len(state.history)} total</span></div>{body}</div>
<div class="panel"><div class="panel-head"><h2>Data flow diagram</h2><span class="pill">Trace-derived</span></div>{_trace_visualization(selected_trace, state.root) if selected_trace else "<div class='empty'>Connect a workflow to generate its data-flow diagram.</div>"}</div>"""


def _workflow_stats_panel(stats: dict[str, Any]) -> str:
    items = [
        ("Findings", stats["findings"], "LLM candidates detected"),
        ("Validated replacements", stats["validated_replacements"], "validation run"),
        ("Release allowed", stats["release_allowed"], "gates passed"),
        ("Cost savings", f"${stats['cost_savings_usd']:.6f}", f"{stats['cost_reduction_pct']:.1f}%"),
        ("Latency improvement", f"{stats['latency_reduction_pct']:.1f}%", "observed cases"),
        ("Success rate", f"{stats['success_rate']:.0%}", "validated replacements"),
        ("Monitor health", f"{stats['monitor_health']:.0%}", "latest run"),
    ]
    cards = "".join(
        f'<div class="card"><div class="label">{label}</div><div class="kpi">{value}</div><div class="sub">{sub}</div></div>'
        for label, value, sub in items
    )
    return f"""<div class="panel"><div class="panel-head"><h2>Workflow stats</h2><span class="pill">{html.escape(stats['language'])}</span></div>
<div class="grid">{cards}</div></div>"""


def _history_panel(state: WebState) -> str:
    if not state.history:
        body = (
            "<div class='empty'>No workflow history yet. "
            "Connect your agent from the <a href='/integrations'>Integrate</a> page to start a guided import.</div>"
        )
    else:
        rows = "".join(
            "<tr>"
            f"<td><b><a href='/workflow?trace_file={html.escape(str(item.get('trace_file', '')))}'>{html.escape(str(item.get('label', 'workflow')))}</a></b><div class='small muted'>{html.escape(str(item.get('trace_file', '')))}</div></td>"
            f"<td><span class='badge'>{html.escape(str(item.get('source', 'source')))}</span></td>"
            f"<td>{item.get('spans', 0)}</td>"
            f"<td>{html.escape(str(item.get('timestamp', '')))}</td>"
            f"<td><span class='pill good'>{html.escape(str(item.get('status', 'imported')))}</span></td>"
            "</tr>"
            for item in state.history[:10]
        )
        body = f"<div class='table-wrap' tabindex='0' role='region' aria-label='Data table'><table><tr><th scope='col'>Workflow</th><th scope='col'>Source</th><th scope='col'>Spans</th><th scope='col'>Last run</th><th scope='col'>Status</th></tr>{rows}</table></div>"
    return f"<div class='panel'><div class='panel-head'><h2>Workflow history</h2><span class='pill'>Last 10 integrations</span></div>{body}</div>"


def _replacement_table(state: WebState) -> str:
    if not state.findings:
        body = "<div class='empty'>No LLM replacement candidates yet. Import traces and use “Run full optimization”.</div>"
    else:
        rows = []
        for finding in state.findings:
            class_info = finding.get("class_info") or {}
            rows.append(
                "<tr>"
                f"<td><b>{html.escape(str(finding.get('name')))}</b></td>"
                f"<td><span class='badge'>{html.escape(str(finding.get('detector')))}</span></td>"
                f"<td>{html.escape(str(class_info.get('class', '?')))}</td>"
                f"<td>{float(finding.get('confidence', 0)):.0%}</td>"
                f"<td>{html.escape(str(class_info.get('reason', 'review required')))}</td>"
                "</tr>"
            )
        body = f"<div class='table-wrap' tabindex='0' role='region' aria-label='Data table'><table><tr><th scope='col'>LLM operation</th><th scope='col'>Detector</th><th scope='col'>Class</th><th scope='col'>Confidence</th><th scope='col'>Deterministic rationale</th></tr>{''.join(rows)}</table></div>"
    return f"<div class='panel'><div class='panel-head'><h2>LLM replacement map</h2><span class='pill'>Candidates</span></div>{body}</div>"


def _integrations(state: WebState, message: str = "") -> str:
    msg = f"<div class='alert{' error' if message and not message.startswith('Imported') else ''}'>{html.escape(message)}</div>" if message else ""
    saved_names = auth.masked_secret_names(state.root)
    credential_options = "".join(f"<option>{html.escape(name)}</option>" for name in saved_names)
    last_trace = state.history[0].get("trace_file", "traces.jsonl") if state.history else "traces.jsonl"
    return f"""<div class="page-head"><div><h1 class="page-title">Integrate your agent</h1><p class="page-sub">Connect your agent and run optimization entirely from this UI.</p></div><a class="button" href="/">View ROI →</a></div>{msg}
<div class="steps">
  <div class="step"><div class="step-num">1</div><div class="step-body"><h3>Start Agent EthanHunt</h3><p>The UI is already running. No installation command is needed from here.</p><a class="button" href="/">Open Overview</a></div></div>
  <div class="step"><div class="step-num">2</div><div class="step-body"><h3>Instrument your agent</h3><p>Add one line to your agent so inputs and outputs are captured as evidence.</p>
    <div class="method-grid"><div class="method"><h4>Any framework</h4><p>Wrap the LLM function:</p><pre tabindex="0" role="region" aria-label="Code or data"><code>from agent_hunt import trace_llm
@trace_llm("extract_customer_id", "traces.jsonl", model="your-model")
def extract_customer_id(text):
    return call_your_model(text)</code></pre></div>
    <div class="method"><h4>LangChain / LangGraph</h4><p>Pass one callback handler:</p><pre tabindex="0" role="region" aria-label="Code or data"><code>from agent_hunt import AgentHuntCallbackHandler
handler = AgentHuntCallbackHandler("traces.jsonl")
graph.invoke(inputs, config={{"callbacks": [handler]}})</code></pre></div></div>
  </div></div>
  <div class="step"><div class="step-num">3</div><div class="step-body"><h3>Import existing traces</h3><p>Import Langfuse, LangSmith, or LangGraph event exports. Imports are saved to workflow history.</p>
  <form method="post" action="/ingest"><div class="form-grid">
    <div class="field"><label>Source</label><select name="source"><option>langfuse</option><option>langsmith</option><option>langgraph</option></select></div>
    <div class="field"><label>Base URL</label><input name="base_url" placeholder="https://cloud.langfuse.com"></div>
    <div class="field"><label>Project ID / Project name</label><input name="project" placeholder="my-project"></div>
    <div class="field"><label>Saved credential</label><select name="credential"><option value="">No saved credential</option>{credential_options}</select></div>
    <div class="field"><label>Direct API key (optional)</label><input name="api_key" type="password" placeholder="sk-..."></div>
    <div class="field full"><label>LangGraph event JSONL/JSON path (optional)</label><input name="event_path" placeholder="events.jsonl"></div>
    {_csrf_field(state)}
    <div class="field full"><button type="submit">Import traces</button></div>
  </div></form></div></div>
  <div class="step"><div class="step-num">4</div><div class="step-body"><h3>Run automated optimization</h3><p>Analyze history, generate deterministic code, validate it, and start monitoring.</p>
  <form method="post" action="/run"><div class="form-grid">
    <div class="field"><label>Trace file</label><input name="trace_file" value="{html.escape(str(last_trace))}"></div>
    <div class="field"><label>Adoption mode</label><select name="adoption"><option value="user-approval">User approval</option><option value="auto">Auto-adopt after validation</option></select></div>
    <div class="field"><label>Code language</label><select name="language"><option value="python">Python</option><option value="node">Node.js</option></select></div>
    <div class="field full"><label style="display:flex;gap:8px;align-items:center"><input type="checkbox" name="use_llm_decision" style="width:auto"> Use saved LLM for code-readiness decisions</label></div>
    <div class="field full"><label style="display:flex;gap:8px;align-items:center"><input type="checkbox" name="use_llm_fallback" style="width:auto"> Use saved LLM as fallback</label></div>
    <div class="field full"><label style="display:flex;gap:8px;align-items:center"><input type="checkbox" name="use_llm_repair" style="width:auto"> Use saved LLM for repair suggestions</label></div>
    {_csrf_field(state)}
    <div class="field full"><button type="submit">Run full optimization</button></div>
  </div></form></div></div>
  <div class="step"><div class="step-num">5</div><div class="step-body"><h3>Review ROI and approve replacements</h3><p>Open Overview for savings and success rate, or Replacements to approve generated code.</p><a class="button" href="/">Open Overview →</a> <a class="button secondary" href="/replacements">Review replacements →</a></div></div>
</div>
{_history_panel(state)}"""


def _runs_view(state: WebState) -> str:
    runs = _safe_load(state.root / "out" / "automation.json", {})
    if not runs:
        body = "<div class='empty'>No automated runs yet. Import a workflow, then click “Run full optimization” on the Overview.</div>"
    else:
        generated = runs.get("generated") or []
        rows = "".join(
            "<tr>"
            f"<td><b>{html.escape(str(item.get('detector', '')))}</b></td>"
            f"<td>{html.escape(str(item.get('span_id', '')))}</td>"
            f"<td>{html.escape(str(item.get('template', '')))}</td>"
            f"<td><span class='pill good'>{html.escape(str(item.get('adoption_status', '')))}</span></td>"
            f"<td>{html.escape(str(item.get('monitor_state', '')))}</td>"
            "</tr>"
            for item in generated
        )
        body = f"<p class='muted'>Source: <code>{html.escape(str(runs.get('source', '')))}</code> · {runs.get('findings', 0)} findings · {len(generated)} replacements</p><div class='table-wrap' tabindex='0' role='region' aria-label='Data table'><table><tr><th scope='col'>Detector</th><th scope='col'>Span</th><th scope='col'>Template</th><th scope='col'>Adoption</th><th scope='col'>Monitor</th></tr>{rows}</table></div>"
    return f"""<div class="page-head"><div><h1 class="page-title">Automation runs</h1><p class="page-sub">Every optimization run is recorded here with generated replacements and monitor results.</p></div></div>
<div class="panel"><div class="panel-head"><h2>Latest run</h2><span class="pill">automation.json</span></div>{body}</div>{_history_panel(state)}"""


def _replacements_view(state: WebState, message: str = "") -> str:
    msg = f"<div class='alert'>{html.escape(message)}</div>" if message else ""
    root = state.root / "out" / "replacements"
    packages = sorted(root.rglob("package.json")) if root.exists() else []
    if not packages:
        body = "<div class='empty'>No deterministic replacements generated yet.</div>"
    else:
        rows = []
        for path in packages:
            package = _safe_load(path, {})
            finding = package.get("finding", {})
            approved = bool(package.get("approval", {}).get("approved"))
            relative = path.parent.relative_to(state.root)
            action = (
                f'<form method="post" action="/approve"><input type="hidden" name="package" value="{html.escape(str(relative))}">{_csrf_field(state)}<button class="button" type="submit" style="padding:7px 12px">Approve</button></form>'
                if not approved else "<span class='pill good'>Active</span>"
            )
            rows.append(
                "<tr>"
                f"<td><b>{html.escape(str(finding.get('name', path.parent.name)))}</b><div class='small muted'>{html.escape(str(relative))}</div></td>"
                f"<td>{html.escape(str(package.get('language', 'python')))}</td>"
                f"<td>{html.escape(str(package.get('template', '')))}</td>"
                f"<td>{html.escape(str(package.get('adoption_mode', '')))}</td>"
                f"<td>{action}</td>"
                "</tr>"
            )
        body = f"<div class='table-wrap' tabindex='0' role='region' aria-label='Data table'><table><tr><th scope='col'>Replacement</th><th scope='col'>Language</th><th scope='col'>Template</th><th scope='col'>Mode</th><th scope='col'>Status</th></tr>{''.join(rows)}</table></div>"
    return f"""<div class="page-head"><div><h1 class="page-title">Replacements</h1><p class="page-sub">Review generated deterministic packages and approve user-approval replacements.</p></div></div>{msg}
<div class="panel"><div class="panel-head"><h2>Generated packages</h2><span class="pill">{len(packages)} packages</span></div>{body}</div>"""


def _credentials(state: WebState, message: str = "") -> str:
    names = auth.masked_secret_names(state.root)
    rows = "".join(
        f"<tr><td><b>{html.escape(n)}</b></td><td><span class='pill good'>saved locally</span></td></tr>"
        for n in names
    ) or "<tr><td colspan='2'>No credentials saved</td></tr>"
    msg = f"<div class='alert'>{html.escape(message)}</div>" if message else ""
    return f"""<div class="page-head"><div><h1 class="page-title">Credentials</h1><p class="page-sub">Choose the model that decides when traces are ready for deterministic code generation.</p></div></div>{msg}
<div class="panel"><div class="panel-head"><h2>Provider and credential</h2><span class="pill">No login required</span></div>
<form method="post" action="/credentials"><div class="form-grid">
  <div class="field"><label>Provider</label><select name="provider">{''.join(f'<option>{p}</option>' for p in llm.PROVIDERS)}</select></div>
  <div class="field"><label>Model</label><input name="model" placeholder="claude-opus-5-5"></div>
  <div class="field full"><label>Base URL (openai-compatible/custom)</label><input name="base_url" placeholder="https://.../v1/chat/completions"></div>
  <div class="field"><label>Credential name</label><input name="secret_name" value="ANTHROPIC_API_KEY"></div>
  <div class="field"><label>API key / token</label><input name="api_key" type="password"></div>
  {_csrf_field(state)}
  <div class="field full"><button type="submit">Save provider and credential</button></div>
</div></form></div>
<div class="panel"><div class="panel-head"><h2>Saved credentials</h2><span class="pill">Local only</span></div><div class="table-wrap" tabindex="0" role="region" aria-label="Data table"><table><tr><th scope='col'>Name</th><th scope='col'>Status</th></tr>{rows}</table></div><p class="small muted">Credentials are stored locally in SQLite at <code>.agent-hunt/agent_hunt.db</code> with owner-only permissions where supported.</p></div>"""


def _monitor_view(state: WebState) -> str:
    monitor_state = state.monitor or {}
    results = monitor_state.get("results") if "results" in monitor_state else ([monitor_state] if monitor_state else [])
    cards = ""
    table = "<div class='empty'>No monitoring data yet. Use “Run full optimization” to begin.</div>"
    if results:
        first = results[0]
        metrics = first.get("metrics", {})
        card_data = [
            ("State", str(first.get("state", "n/a")).title(), "latest run"),
            ("Health", f"{float(first.get('health', 0)):.0%}", "reference match rate"),
            ("LLM calls avoided", metrics.get("llm_calls_avoided", 0), "matched outputs"),
            ("Cost savings", f"${float(metrics.get('cost_savings_usd', 0)):.4f}", "matched outputs"),
        ]
        cards = '<div class="grid">' + "".join(
            f'<div class="card"><div class="label">{label}</div><div class="kpi">{value}</div><div class="sub">{sub}</div></div>'
            for label, value, sub in card_data
        ) + "</div>"
        rows = []
        for item in results:
            m = item.get("metrics", {})
            state_label = str(item.get("state", "n/a"))
            badge = "good" if state_label == "healthy" else ""
            rows.append(
                "<tr>"
                f"<td><b>{html.escape(str(item.get('package', 'replacement')))}</b></td>"
                f"<td><span class='pill {badge}'>{html.escape(state_label)}</span></td>"
                f"<td>{float(item.get('health', 0)):.0%}</td>"
                f"<td>{m.get('llm_calls_avoided', 0)}</td>"
                f"<td>${float(m.get('cost_savings_usd', 0)):.4f}</td>"
                f"<td>{float(m.get('latency_reduction_pct', 0)):.1f}%</td>"
                "</tr>"
            )
        table = f"<div class='table-wrap' tabindex='0' role='region' aria-label='Data table'><table><tr><th scope='col'>Replacement</th><th scope='col'>State</th><th scope='col'>Health</th><th scope='col'>Calls avoided</th><th scope='col'>Savings</th><th scope='col'>Latency</th></tr>{''.join(rows)}</table></div>"
    raw = html.escape(json.dumps(monitor_state, indent=2, default=str))
    return f"""<div class="page-head"><div><h1 class="page-title">Monitoring</h1><p class="page-sub">Track deterministic replacements and catch regressions before they affect users.</p></div><a class="button" href="/">Back to ROI →</a></div>{cards}
<div class="panel"><div class="panel-head"><h2>Replacement health</h2><span class="pill">{len(results)} tracked</span></div>{table}<details><summary>Raw monitor data</summary><pre tabindex="0" role="region" aria-label="Code or data">{raw}</pre></details></div>"""


def _api(state: WebState, path: str) -> str:
    if path in {"/api/health", "/healthz"}:
        return json.dumps({"ok": True, "name": "Agent EthanHunt", "login_required": False})
    if path == "/api/overview":
        return json.dumps(state.roi(), sort_keys=True)
    if path == "/api/findings":
        return json.dumps(state.findings, indent=2, default=str)
    return json.dumps({"error": "not found"})


def _csrf_field(state: WebState) -> str:
    return f'<input type="hidden" name="{CSRF_FIELD}" value="{state.csrf}">'


def make_handler(state: WebState) -> type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, fmt: str, *args: Any) -> None:
            return

        def _redirect(self, location: str) -> None:
            self.send_response(HTTPStatus.SEE_OTHER)
            self.send_header("Location", location)
            self.send_header("Cache-Control", "no-store")
            self.end_headers()

        def _html(self, body: str, status: HTTPStatus = HTTPStatus.OK, content_type: str = "text/html; charset=utf-8") -> None:
            raw = body.encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("X-Frame-Options", "DENY")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("Content-Security-Policy", "default-src 'self'; style-src 'unsafe-inline'; form-action 'self'")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def _require_ingest_base_url(self, base_url: str) -> None:
            parsed = urlparse(base_url)
            if parsed.scheme != "https":
                raise ValueError("ingest base_url must use https")
            allowed = {"cloud.langfuse.com", "us.cloud.langfuse.com", "eu.cloud.langfuse.com", "api.smith.langchain.com"}
            if parsed.hostname not in allowed:
                raise ValueError("ingest base_url host is not allowed")

        def _same_origin(self) -> bool:
            host = self.headers.get("Host", "")
            port = self.server.server_address[1]
            allowed = {f"127.0.0.1:{port}", f"localhost:{port}", f"[::1]:{port}"}
            if host not in allowed:
                return False
            return self.headers.get("Origin") == f"http://{host}"

        def _form(self) -> dict[str, str]:
            try:
                length = int(self.headers.get("Content-Length", "0"))
            except ValueError:
                return {}
            if length <= 0 or length > MAX_BODY_BYTES:
                return {}
            return parse_qs(self.rfile.read(length).decode("utf-8", errors="replace"))

        def _valid_csrf(self, form: dict[str, str]) -> bool:
            return secrets.compare_digest(form.get(CSRF_FIELD, [""])[0], state.csrf)

        def do_GET(self) -> None:
            path = urlparse(self.path).path
            if path in {"/healthz", "/api/health"}:
                return self._html(_api(state, path), content_type="application/json")
            if path in {"/login", "/setup"}:
                return self._redirect("/")
            state.reload()
            if path == "/":
                body, title = _dashboard(state), "Overview"
            elif path == "/workflows":
                body, title = _workflows_view(state), "Workflows"
            elif path == "/integrations":
                body, title = _integrations(state), "Integrate"
            elif path == "/runs":
                body, title = _runs_view(state), "Runs"
            elif path == "/replacements":
                body, title = _replacements_view(state), "Replacements"
            elif path == "/credentials":
                body, title = _credentials(state), "Credentials"
            elif path == "/monitor":
                body, title = _monitor_view(state), "Monitoring"
            elif path == "/workflow":
                params = parse_qs(urlparse(self.path).query)
                trace_file = params.get("trace_file", ["traces.jsonl"])[0]
                stats = _workflow_stats(state, trace_file)
                body = (
                    f"""<div class="page-head"><div><h1 class="page-title">Workflow: {html.escape(str(trace_file))}</h1><p class="page-sub">Per-workflow stats, replacements, and monitor state.</p></div><a class="button" href="/">Back to Overview →</a></div>"""
                    + _workflow_stats_panel(stats)
                    + f"<div class='panel'><div class='panel-head'><h2>Trace data flow</h2><span class='pill'>Trace-derived</span></div>{_trace_visualization(trace_file, state.root)}</div>"
                    + _history_panel(state)
                    + _replacement_table(state)
                )
                self._html(_page(body, title="Workflow", active="/workflow", state=state))
                return
            elif path.startswith("/api/"):
                payload = _api(state, path)
                status = HTTPStatus.NOT_FOUND if '"not found"' in payload else HTTPStatus.OK
                return self._html(payload, status, content_type="application/json")
            else:
                return self._redirect("/")
            self._html(_page(body, title=title, active=path, state=state))

        def do_POST(self) -> None:
            path = urlparse(self.path).path
            if not self._same_origin():
                return self._html(json.dumps({"error": "invalid origin"}), HTTPStatus.FORBIDDEN, "application/json")
            form = self._form()
            if not self._valid_csrf(form):
                return self._html(
                    _page("<div class='alert error'>Invalid session token. Refresh and retry.</div>", title="Error"),
                    HTTPStatus.FORBIDDEN,
                )
            state.reload()
            if path in EXPENSIVE_OPS and not state.allow_expensive_op(self.client_address[0]):
                return self._html(_page("<div class='alert error'>Too many operations. Please wait a minute.</div>", title="Rate limited"))
            if path == "/run":
                try:
                    trace_file = form.get("trace_file", ["traces.jsonl"])[0]
                    resolved = (state.root / trace_file).resolve()
                    if not resolved.is_relative_to(state.root.resolve()):
                        raise ValueError("trace_file must stay inside the project directory")
                    if not resolved.exists():
                        raise ValueError("trace file not found")
                    adoption_mode = form.get("adoption", ["user-approval"])[0]
                    language = form.get("language", ["python"])[0]
                    config_path = state.root / "agent-hunt.toml"
                    result = pipeline.run_once(
                        resolved,
                        state.root / "out",
                        adoption_mode=adoption_mode,
                        language=language,
                        llm_config_path=str(config_path) if config_path.exists() else None,
                        use_llm_decision=bool(form.get("use_llm_decision")),
                        use_llm_fallback=bool(form.get("use_llm_fallback")),
                        use_llm_repair=bool(form.get("use_llm_repair")),
                    )
                    state.add_history("automation", f"run:{resolved.name}", result.get("findings", 0), resolved)
                    return self._html(_page(_runs_view(state), title="Runs", active="/runs", state=state))
                except Exception as exc:
                    detail = html.escape(str(exc))
                    return self._html(_page(_dashboard(state) + f"<div class='alert error'>Optimization run failed: {detail}</div>", title="Overview", state=state))
            if path == "/approve":
                try:
                    relative = form.get("package", [""])[0]
                    target = (state.root / relative).resolve()
                    if not target.is_relative_to((state.root / "out" / "replacements").resolve()):
                        raise ValueError("package path is invalid")
                    validation_state = _safe_load(target / "validation.json", {})
                    gates = validation_state.get("gates", {})
                    if not (gates.get("functional_equivalence") and gates.get("no_new_exceptions")):
                        raise ValueError("package did not pass validation gates")
                    adoption.approve_package(target)
                    return self._html(_page(_replacements_view(state, "Approved"), title="Replacements", active="/replacements", state=state))
                except Exception as exc:
                    message = "Approval failed. Ensure the package passed validation gates." if "validation" in str(exc) else "Approval failed."
                    return self._html(_page(_replacements_view(state, message), title="Replacements", active="/replacements"))
            if path == "/credentials":
                name = form.get("secret_name", [""])[0]
                try:
                    if name and form.get("api_key", [""])[0]:
                        auth.set_secret(name, form["api_key"][0], root=state.root)
                    config = llm.LLMConfig(
                        provider=form.get("provider", ["claude"])[0],
                        model=form.get("model", [""])[0] or None,
                        base_url=form.get("base_url", [""])[0] or None,
                        api_key_env=name or None,
                    )
                    (state.root / "agent-hunt.toml").write_text(
                        "[llm]\n" + "\n".join(f'{k} = {json.dumps(v)}' for k, v in config.to_dict().items() if v not in (None, "", 0.0)) + "\n",
                        encoding="utf-8",
                    )
                except Exception as exc:
                    return self._html(_page(_credentials(state, str(exc)), title="Credentials", active="/credentials"))
                return self._html(_page(_credentials(state, "Saved"), title="Credentials", active="/credentials", state=state))
            if path == "/ingest":
                try:
                    source = form.get("source", ["langgraph"])[0]
                    credential = form.get("credential", [""])[0]
                    secret = form.get("api_key", [""])[0] or (auth.get_secret(credential, root=state.root) if credential else "")
                    out = state.root / "out" / "traces.jsonl"
                    label = form.get("project", [""])[0] or form.get("event_path", [""])[0] or "workflow"
                    base_url = form.get("base_url", [""])[0]
                    if source == "langfuse":
                        self._require_ingest_base_url(base_url)
                        result = integrations.ingest_langfuse(
                            out,
                            base_url=base_url,
                            secret_key=secret,
                            project_id=form.get("project", [""])[0],
                        )
                    elif source == "langsmith":
                        self._require_ingest_base_url(base_url or "https://api.smith.langchain.com")
                        result = integrations.ingest_langsmith(
                            out,
                            base_url=base_url or "https://api.smith.langchain.com",
                            api_key=secret,
                            project_name=form.get("project", [""])[0] or None,
                        )
                    else:
                        event_path = form.get("event_path", [""])[0]
                        events = []
                        if event_path:
                            resolved = (state.root / event_path).resolve()
                            if not resolved.is_relative_to(state.root.resolve()):
                                raise ValueError("event_path must stay inside the project directory")
                            events = cli._read_events(resolved)
                        result = integrations.ingest_langgraph(out, events=events)
                    state.add_history(source, label, result.spans, out)
                    return self._html(_page(_integrations(state, f"Imported {result.spans} spans. Workflow added to history."), title="Integrate", active="/integrations", state=state))
                except Exception as exc:
                    return self._html(_page(_integrations(state, str(exc)), title="Integrate", active="/integrations"))
            return self._redirect("/")

    return Handler


def serve(
    host: str = "127.0.0.1",
    port: int = 8765,
    root: str | Path | None = None,
    open_browser: bool = True,
) -> None:
    """Start the local web UI. No login screen is used."""
    if host not in {"127.0.0.1", "localhost", "::1"}:
        raise ValueError("Agent EthanHunt UI must bind to loopback only")
    state = WebState(root)
    state.reload()
    server = ThreadingHTTPServer((host, port), make_handler(state))
    url = f"http://{host}:{port}"
    print(f"Agent EthanHunt UI: {url}")
    if open_browser:
        threading.Timer(0.5, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


def _safe_load(path: Path, default: Any) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2, sort_keys=True) + "\n", encoding="utf-8")
