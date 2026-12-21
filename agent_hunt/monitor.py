"""Continuous monitoring with fallback, repair suggestions, and savings metrics."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from . import learning
from .llm import LLMConfig, ask
from .traces import Span, write_json


@dataclass
class MonitorEvent:
    input: Any
    deterministic_output: Any
    reference_output: Any
    match: bool
    error: str | None = None
    fallback: str | None = None
    repair_suggestion: str | None = None


def monitor(
    replacement_dir: str | Path,
    cases: list[dict[str, Any]],
    *,
    threshold: float = 0.95,
    llm_config: LLMConfig | None = None,
    use_llm_fallback: bool = False,
    use_llm_repair: bool = False,
    learning_root: str | Path | None = None,
) -> dict[str, Any]:
    """Compare deterministic output with reference output and emit health state."""
    from .replay import replay

    language = "python"
    package_path = Path(replacement_dir) / "package.json"
    if package_path.exists():
        language = json.loads(package_path.read_text(encoding="utf-8")).get("language", "python")
    results = replay(replacement_dir, cases, language=language)
    events: list[MonitorEvent] = []
    for result, case in zip(results, cases):
        reference = case.get("reference_output", case.get("expected"))
        error = result.get("error")
        deterministic = result.get("output")
        match = error is None and deterministic == reference
        event = MonitorEvent(
            input=case.get("input"),
            deterministic_output=deterministic,
            reference_output=reference,
            match=match,
            error=error,
        )
        if not match:
            event.fallback = "reference_output"
            if use_llm_fallback and llm_config:
                try:
                    event.fallback = _llm_fallback(llm_config, case.get("input"))
                except Exception as exc:
                    event.fallback = f"reference_output (LLM fallback unavailable: {exc})"
            if use_llm_repair and llm_config:
                try:
                    event.repair_suggestion = _repair_suggestion(llm_config, event)
                except Exception as exc:
                    event.repair_suggestion = f"LLM repair unavailable: {exc}"
            if learning_root is not None:
                rule = learning.learn_rule(case.get("input"), reference)
                if rule and not event.repair_suggestion:
                    event.repair_suggestion = f"Suggested rule: {rule}"
        if learning_root is not None:
            learning.store_case(
                learning_root,
                case.get("span_id", ""),
                case.get("trace_id", ""),
                case.get("operation_type", ""),
                case.get("input"),
                reference,
                deterministic,
                match,
            )
        events.append(event)

    matches = sum(event.match for event in events)
    health = matches / len(events) if events else 0.0
    state = "healthy" if health >= threshold else "degraded"
    matched_indices = [index for index, event in enumerate(events) if event.match]
    original_latency = sum(float(cases[i].get("original_latency_ms") or 0.0) for i in matched_indices)
    replacement_latency = sum(float(results[i].get("latency_ms") or 0.0) for i in matched_indices)
    original_cost = sum(float(cases[i].get("original_cost_usd") or 0.0) for i in matched_indices)
    original_tokens = sum(int(cases[i].get("original_tokens") or 0) for i in matched_indices)
    return {
        "state": state,
        "health": round(health, 4),
        "threshold": threshold,
        "language": language,
        "metrics": {
            "observed_cases": len(cases),
            "llm_calls_avoided": len(matched_indices),
            "original_latency_ms_total": round(original_latency, 3),
            "replacement_latency_ms_total": round(replacement_latency, 3),
            "latency_reduction_pct": _pct(original_latency, replacement_latency),
            "original_cost_usd_total": round(original_cost, 6),
            "cost_savings_usd": round(original_cost, 6),
            "cost_reduction_pct": 100.0 if original_cost else 0.0,
            "tokens_saved": original_tokens,
        },
        "events": [asdict(event) for event in events],
        "actions": {
            "fallback": "use reference/LLM output when deterministic output fails",
            "repair": "review repair suggestions; regenerate replacement after approval",
        },
    }


def write_monitor_state(out: str | Path, state: dict[str, Any]) -> None:
    write_json(out, state)


def _pct(before: float, after: float) -> float:
    return round((before - after) / before * 100, 2) if before else 0.0


def _llm_fallback(config: LLMConfig, user_input: Any) -> str:
    return ask(config, "Return only the correct task output.", json.dumps(user_input, default=str))


def _repair_suggestion(config: LLMConfig, event: MonitorEvent) -> str:
    prompt = json.dumps(asdict(event), default=str)
    return ask(
        config,
        "Suggest a deterministic rule change that would fix this mismatch. Return concise guidance only.",
        prompt,
    )


def cases_from_spans(spans: list[Span], evidence: list[str]) -> list[dict[str, Any]]:
    wanted = set(evidence)
    return [
        {
            "span_id": span.span_id,
            "trace_id": span.trace_id,
            "operation_type": span.operation_type,
            "input": span.input,
            "expected": span.output,
            "reference_output": span.output,
            "original_latency_ms": span.duration_ms,
            "original_cost_usd": span.cost_usd,
            "original_tokens": span.tokens_in + span.tokens_out,
        }
        for span in spans
        if f"{span.trace_id}:{span.span_id}" in wanted
    ]
