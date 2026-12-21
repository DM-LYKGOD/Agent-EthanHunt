"""Conservative, evidence-based optimization detectors."""

from __future__ import annotations

import json
from collections import Counter, defaultdict
from dataclasses import asdict, dataclass
from typing import Any

from .classification import classify
from .traces import Span


@dataclass
class Finding:
    detector: str
    span_id: str
    trace_id: str
    name: str
    confidence: float
    rationale: str
    class_info: dict[str, Any]
    evidence: list[str]
    learned_outputs: list[str] | None = None
    learned_mapping: dict[str, Any] | None = None


def to_dict(finding: Finding) -> dict[str, Any]:
    return asdict(finding)


def detect_all(spans: list[Span]) -> list[Finding]:
    findings: list[Finding] = []
    findings.extend(repeated_llm_similar_inputs(spans))
    findings.extend(deterministic_via_llm(spans))
    findings.extend(repeated_api_calls(spans))
    findings.extend(sequential_independent(spans))
    findings.extend(model_overcapacity(spans))
    findings.extend(learned_output_patterns(spans))
    return _dedupe(findings)


def repeated_llm_similar_inputs(spans: list[Span]) -> list[Finding]:
    groups: dict[tuple[str, str], list[Span]] = defaultdict(list)
    for span in spans:
        if span.operation_type == "llm":
            groups[(span.name, _fingerprint(span.input))].append(span)
    return [
        Finding(
            detector="repeated_llm_similar_inputs",
            span_id=group[0].span_id,
            trace_id=group[0].trace_id,
            name=group[0].name,
            confidence=min(0.95, 0.55 + 0.1 * len(group)),
            rationale=f"{len(group)} LLM calls share the same input shape",
            class_info=classify(group[0]),
            evidence=[f"{s.trace_id}:{s.span_id}" for s in group],
        )
        for group in groups.values() if len(group) > 1
    ]


def deterministic_via_llm(spans: list[Span]) -> list[Finding]:
    findings = []
    for span in spans:
        info = classify(span)
        if span.operation_type == "llm" and info["class"] == "A":
            findings.append(Finding(
                detector="deterministic_via_llm",
                span_id=span.span_id,
                trace_id=span.trace_id,
                name=span.name,
                confidence=0.9,
                rationale="LLM performs a fully deterministic operation",
                class_info=info,
                evidence=[f"{span.trace_id}:{span.span_id}"],
            ))
    return findings


def repeated_api_calls(spans: list[Span]) -> list[Finding]:
    groups: dict[tuple[str, str], list[Span]] = defaultdict(list)
    for span in spans:
        if span.operation_type == "api":
            groups[(span.name, _fingerprint(span.input))].append(span)
    return [
        Finding(
            detector="repeated_api_calls",
            span_id=group[0].span_id,
            trace_id=group[0].trace_id,
            name=group[0].name,
            confidence=0.85,
            rationale=f"{len(group)} API calls share the same input; candidate for caching",
            class_info=classify(group[0]),
            evidence=[f"{s.trace_id}:{s.span_id}" for s in group],
        )
        for group in groups.values() if len(group) > 1
    ]


def sequential_independent(spans: list[Span]) -> list[Finding]:
    by_trace: dict[str, list[Span]] = defaultdict(list)
    for span in spans:
        by_trace[span.trace_id].append(span)
    findings = []
    for trace_id, trace_spans in by_trace.items():
        siblings: dict[str | None, list[Span]] = defaultdict(list)
        for span in trace_spans:
            siblings[span.parent_id].append(span)
        for group in siblings.values():
            group.sort(key=lambda s: s.start)
            for first, second in zip(group, group[1:]):
                if first.end <= second.start and first.operation_type == second.operation_type == "api":
                    findings.append(Finding(
                        detector="sequential_independent",
                        span_id=first.span_id,
                        trace_id=trace_id,
                        name=f"{first.name} -> {second.name}",
                        confidence=0.6,
                        rationale="independent API calls execute sequentially",
                        class_info=classify(first),
                        evidence=[f"{trace_id}:{first.span_id}", f"{trace_id}:{second.span_id}"],
                    ))
    return findings


def model_overcapacity(spans: list[Span]) -> list[Finding]:
    findings = []
    for span in spans:
        if span.operation_type != "llm" or not span.model:
            continue
        info = classify(span)
        simple = info["class"] == "A" or any(
            word in span.name.lower() for word in ("classify", "extract", "format")
        )
        if simple and _is_large_model(span.model):
            findings.append(Finding(
                detector="model_overcapacity",
                span_id=span.span_id,
                trace_id=span.trace_id,
                name=span.name,
                confidence=0.7,
                rationale=f"simple operation uses large model {span.model}",
                class_info=info,
                evidence=[f"{span.trace_id}:{span.span_id}"],
            ))
    return findings


def learned_output_patterns(spans: list[Span], min_observations: int = 3) -> list[Finding]:
    """Core broader capability: learn repeated LLM input/output behavior.

    Stable exact input->output mappings with enough observations are flagged as
    deterministic-layer candidates. Near-identical structured inputs with the
    same output type are flagged as policy-shape candidates.
    """
    exact: dict[tuple[str, str, str], list[Span]] = defaultdict(list)
    shaped: dict[tuple[str, str], list[Span]] = defaultdict(list)
    for span in spans:
        if span.operation_type != "llm":
            continue
        key = (span.name, _fingerprint(span.input))
        exact[(*key, _fingerprint(span.output))].append(span)
        shaped[key].append(span)

    findings: list[Finding] = []
    for (name, _input_key, output_key), group in exact.items():
        if len(group) >= min_observations:
            findings.append(Finding(
                detector="learned_exact_mapping",
                span_id=group[0].span_id,
                trace_id=group[0].trace_id,
                name=name,
                confidence=min(0.98, 0.6 + 0.1 * len(group)),
                rationale=f"LLM produced identical output {len(group)} times for repeated input; deterministic lookup candidate",
                class_info=classify(group[0]),
                evidence=[f"{s.trace_id}:{s.span_id}" for s in group],
                learned_outputs=[output_key],
                learned_mapping={_fingerprint(s.input): s.output for s in group},
            ))
    for (name, input_key), group in shaped.items():
        outputs = Counter(_fingerprint(s.output) for s in group)
        if len(group) >= min_observations and len(outputs) <= 2 and outputs.most_common(1)[0][1] / len(group) >= 0.8:
            findings.append(Finding(
                detector="learned_stable_transform",
                span_id=group[0].span_id,
                trace_id=group[0].trace_id,
                name=name,
                confidence=0.75,
                rationale=f"LLM output shape is stable across {len(group)} similar inputs; learnable deterministic transform candidate",
                class_info=classify(group[0]),
                evidence=[f"{s.trace_id}:{s.span_id}" for s in group],
                learned_outputs=[output for output, _ in outputs.most_common(3)],
            ))
    return findings


def _fingerprint(value: Any) -> str:
    try:
        return json.dumps(
            _normalize_numbers(value),
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
            default=str,
        )
    except (TypeError, ValueError):
        return str(value)


def _normalize_numbers(value: Any) -> Any:
    if isinstance(value, bool):
        return value
    if isinstance(value, float) and value.is_integer():
        return int(value)
    if isinstance(value, dict):
        return {key: _normalize_numbers(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_normalize_numbers(item) for item in value]
    return value


def _is_large_model(model: str) -> bool:
    lowered = model.lower()
    return any(word in lowered for word in ("gpt-4", "opus", "sonnet", "large", "70b"))


def _dedupe(findings: list[Finding]) -> list[Finding]:
    seen: set[tuple[str, str, str]] = set()
    result = []
    for finding in findings:
        key = (finding.detector, finding.trace_id, finding.span_id)
        if key not in seen:
            seen.add(key)
            result.append(finding)
    return result
