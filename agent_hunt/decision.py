"""LLM-assisted decisions on whether observed behavior is code-ready."""

from __future__ import annotations

import json
from typing import Any

from .detectors import Finding
from .llm import LLMConfig, ask
from .traces import Span


def decide_code_readiness(
    finding: Finding,
    spans: list[Span],
    config: LLMConfig,
) -> dict[str, Any]:
    """Ask the user's selected LLM if there is enough evidence to replace the LLM call."""
    evidence_spans = [span for span in spans if f"{span.trace_id}:{span.span_id}" in finding.evidence]
    examples = [
        {"input": span.input, "output": span.output, "metadata": span.metadata}
        for span in evidence_spans[:50]
    ]
    prompt = json.dumps({
        "operation": finding.name,
        "detector": finding.detector,
        "rationale": finding.rationale,
        "class": finding.class_info,
        "confidence": finding.confidence,
        "examples": examples,
    }, indent=2, default=str)
    response = ask(
        config,
        "You are an agent-optimization reviewer. Decide whether the examples show enough common structure to write deterministic code. "
        "Return JSON only with keys: decision, confidence, rationale, required_inputs, suggested_language, edge_cases. "
        "decision must be one of code_ready, needs_more_data, keep_llm.",
        prompt,
    )
    try:
        decision = json.loads(response)
    except json.JSONDecodeError:
        text = response.strip().lower()
        decision = {
            "decision": "code_ready" if "code_ready" in text else "needs_more_data",
            "confidence": finding.confidence,
            "rationale": response[:500],
            "required_inputs": [],
            "suggested_language": "python",
            "edge_cases": [],
        }
    if decision.get("decision") not in {"code_ready", "needs_more_data", "keep_llm"}:
        decision["decision"] = "needs_more_data"
    decision["evidence_count"] = len(examples)
    return decision
