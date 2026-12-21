"""Markdown and HTML optimization reports."""

from __future__ import annotations

import html
from pathlib import Path
from typing import Any


def markdown(validation: dict[str, Any]) -> str:
    results = [validation] if "gates" in validation else validation.get("results", [])
    return "\n\n".join(_section(result) for result in results)


def _section(validation: dict[str, Any]) -> str:
    gates = "\n".join(f"- `{name}`: {'PASS' if ok else 'FAIL'}" for name, ok in validation["gates"].items())
    edges = "\n".join(f"- {item}" for item in validation["uncovered_edge_cases"])
    return f"""# Agent EthanHunt optimization report

Detector: `{validation['detector']}`
Span: `{validation['finding_id']}`

## Validation

- Observed cases: {validation['observed_cases']}
- Functional equivalence: {validation['functional_equivalence']:.0%}
- Exceptions: {validation['exceptions']}
- Regressions: {validation['regression_count']}
- Latency: {validation['original_latency_ms']:.3f} ms → {validation['replacement_latency_ms']:.3f} ms ({validation['latency_reduction_pct']:.1f}% reduction)
- Cost: ${validation['original_cost_usd']:.6f} → ${validation['replacement_cost_usd']:.6f}

## Release gates

{gates}

Release allowed: **{'YES' if validation['release_allowed'] else 'NO'}**

## Evidence scope

{validation['evidence_scope']}. Observed consistency is not proven functional equivalence.

## Uncovered edge cases

{edges}

Human review and approval are required before any deployment. Agent EthanHunt never modifies production agents automatically."""


def html_report(validation: dict[str, Any]) -> str:
    return "<pre>" + html.escape(markdown(validation)) + "</pre>"


def write_report(validation: dict[str, Any], out: str | Path) -> None:
    target = Path(out)
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.suffix == ".html":
        target.write_text(html_report(validation), encoding="utf-8")
    else:
        target.write_text(markdown(validation), encoding="utf-8")
