"""Historical replay validation and release gates."""

from __future__ import annotations

from typing import Any

from .replay import cases_for_finding, replay
from .traces import Span


def validate(spans: list[Span], package: dict[str, Any], replacement_dir: str) -> dict[str, Any]:
    finding = package.get("finding", {})
    cases = cases_for_finding(spans, finding)
    language = package.get("language", "python")
    results = replay(replacement_dir, cases, language=language)
    original = [span for span in spans if f"{span.trace_id}:{span.span_id}" in set(finding.get("evidence", []))]

    matches = sum(0 if "error" in result else int(result["output"] == result["expected"]) for result in results)
    exceptions = sum(1 for result in results if "error" in result)
    original_latency = sum(span.duration_ms for span in original)
    replacement_latency = sum(result["latency_ms"] for result in results)
    original_cost = sum(span.cost_usd for span in original)

    equivalence = matches / len(results) if results else 0.0
    gates = {
        "functional_equivalence": equivalence >= 0.95,
        "no_new_exceptions": exceptions == 0,
        "human_approval": bool(package.get("approval", {}).get("approved", False)),
    }
    release_allowed = all(gates.values())
    adoption_mode = package.get("adoption_mode", "user-approval")
    if not (gates["functional_equivalence"] and gates["no_new_exceptions"]):
        adoption_status = "blocked"
    elif adoption_mode == "auto":
        adoption_status = "auto-adopted"
    elif gates["human_approval"]:
        adoption_status = "approved"
    else:
        adoption_status = "ready_for_user_approval"
    return {
        "finding_id": finding.get("span_id"),
        "detector": finding.get("detector"),
        "language": package.get("language", "python"),
        "adoption_mode": adoption_mode,
        "adoption_status": adoption_status,
        "observed_cases": len(results),
        "functional_equivalence": round(equivalence, 4),
        "task_success_rate": round(equivalence, 4),
        "exceptions": exceptions,
        "regression_count": len(results) - matches,
        "original_latency_ms": round(original_latency, 3),
        "replacement_latency_ms": round(replacement_latency, 3),
        "latency_reduction_pct": _pct(original_latency, replacement_latency),
        "original_cost_usd": round(original_cost, 6),
        "replacement_cost_usd": 0.0,
        "cost_reduction_pct": 100.0 if original_cost else 0.0,
        "gates": gates,
        "release_allowed": release_allowed,
        "evidence_scope": "observed historical executions only",
        "uncovered_edge_cases": [
            "unseen input distributions",
            "ambiguous natural-language inputs",
            "boundary and adversarial cases",
        ],
        "results": results,
    }


def _pct(before: float, after: float) -> float:
    return round((before - after) / before * 100, 2) if before else 0.0
