"""Automated post-integration optimization and monitoring pipeline."""

from __future__ import annotations

import time
from pathlib import Path
from typing import Any

from . import codegen, decision, llm, monitor, traces, validation
from .detectors import detect_all, to_dict
from .graph import profile


def run_once(
    traces_path: str | Path,
    out_dir: str | Path,
    *,
    language: str = "python",
    adoption_mode: str = "user-approval",
    threshold: float = 0.95,
    llm_config_path: str | Path | None = None,
    use_llm_decision: bool = False,
    use_llm_fallback: bool = False,
    use_llm_repair: bool = False,
) -> dict[str, Any]:
    """Run the full automated loop from a trace file."""
    source = Path(traces_path)
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    spans = traces.load_spans(source)
    profiled = profile(spans)
    findings = detect_all(spans)
    traces.write_json(out / "profile.json", profiled)
    traces.write_json(out / "findings.json", [to_dict(f) for f in findings])

    decisions: dict[tuple[str, str, str], dict[str, Any]] = {}
    if use_llm_decision and llm_config_path:
        try:
            config = llm.LLMConfig.load(llm_config_path)
        except Exception as exc:
            config = None
            config_error = str(exc)
        else:
            config_error = None
        for finding in findings:
            if config is None:
                result = {"decision": "needs_more_data", "rationale": f"LLM config unavailable: {config_error}"}
            else:
                try:
                    result = decision.decide_code_readiness(finding, spans, config)
                except Exception as exc:
                    result = {"decision": "needs_more_data", "rationale": str(exc)}
            decisions[(finding.detector, finding.trace_id, finding.span_id)] = result
        traces.write_json(out / "decisions.json", [
            {"finding": to_dict(f), "decision": decisions[(f.detector, f.trace_id, f.span_id)]}
            for f in findings
        ])

    replacements = out / "replacements"
    replacements.mkdir(parents=True, exist_ok=True)
    generated = []
    index: dict[str, Any] = {"generated": [], "skipped": []}
    validations: list[dict[str, Any]] = []
    monitors: list[dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()
    blocked_spans: set[tuple[str, str]] = set()
    if use_llm_decision:
        for finding in findings:
            verdict = decisions.get((finding.detector, finding.trace_id, finding.span_id), {})
            if verdict.get("decision") == "keep_llm":
                blocked_spans.add((finding.trace_id, finding.span_id))
    for finding in sorted(findings, key=lambda f: codegen.DETECTOR_PRIORITY.get(f.detector, 99)):
        if use_llm_decision:
            verdict = decisions.get((finding.detector, finding.trace_id, finding.span_id), {})
            if verdict.get("decision") != "code_ready" or (finding.trace_id, finding.span_id) in blocked_spans:
                continue
        template = codegen.template_for(finding)
        if template is None:
            continue
        key = (finding.span_id, template)
        if key in seen:
            continue
        seen.add(key)
        target = replacements / f"{finding.detector}-{template}" / finding.span_id
        try:
            package = codegen.generate(finding, target, language=language, adoption_mode=adoption_mode)
            result = validation.validate(spans, package, str(target))
            traces.write_json(target / "validation.json", result)
            validations.append(result)
        except Exception as exc:
            result = {
                "finding_id": finding.span_id,
                "detector": finding.detector,
                "language": language,
                "adoption_mode": adoption_mode,
                "adoption_status": "blocked",
                "observed_cases": 0,
                "functional_equivalence": 0.0,
                "exceptions": 1,
                "regression_count": 0,
                "original_latency_ms": 0.0,
                "replacement_latency_ms": 0.0,
                "latency_reduction_pct": 0.0,
                "original_cost_usd": 0.0,
                "release_allowed": False,
                "release_note": f"generation/validation failed: {exc}",
            }
            traces.write_json(target / "validation.json", result)
            validations.append(result)
        cases = monitor.cases_from_spans(spans, finding.evidence)
        try:
            state = monitor.monitor(
                target,
                cases,
                threshold=threshold,
                llm_config=llm.LLMConfig.load(llm_config_path) if llm_config_path else None,
                use_llm_fallback=use_llm_fallback,
                use_llm_repair=use_llm_repair,
                learning_root=out,
            )
            traces.write_json(target / "monitor.json", state)
            monitors.append(state)
        except Exception as exc:
            state = {
                "finding_id": finding.span_id,
                "state": "degraded",
                "health": 0.0,
                "threshold": threshold,
                "language": language,
                "observed_cases": 0,
                "llm_calls_avoided": 0,
                "original_latency_ms_total": 0.0,
                "replacement_latency_ms_total": 0.0,
                "latency_reduction_pct": 0.0,
                "original_cost_usd_total": 0.0,
                "cost_savings_usd": 0.0,
                "cost_reduction_pct": 0.0,
                "tokens_saved": 0,
                "monitor_error": str(exc),
            }
            traces.write_json(target / "monitor.json", state)
            monitors.append(state)
        relative = target.relative_to(replacements).as_posix()
        generated.append({
            "detector": finding.detector,
            "span_id": finding.span_id,
            "template": template,
            "path": relative,
            "adoption_status": result["adoption_status"],
            "release_allowed": result["release_allowed"],
            "monitor_state": state["state"],
        })
        index["generated"].append({
            "path": relative,
            "detector": finding.detector,
            "span_id": finding.span_id,
            "template": template,
            "language": language,
            "adoption_mode": adoption_mode,
            "status": result["adoption_status"],
        })
    traces.write_json(replacements / "index.json", index)
    if validations:
        traces.write_json(out / "validation.json", (
            validations[0] if len(validations) == 1 else {"results": validations}
        ))
    if monitors:
        traces.write_json(out / "monitor.json", (
            monitors[0] if len(monitors) == 1 else {"results": monitors}
        ))
    traces.write_json(out / "automation.json", {
        "source": str(source),
        "spans": len(spans),
        "findings": len(findings),
        "generated": generated,
        "status": "complete",
    })
    return {"out": str(out), "findings": len(findings), "generated": generated}


def watch(
    traces_path: str | Path,
    out_dir: str | Path,
    *,
    interval: float = 30.0,
    iterations: int = 0,
    **kwargs: Any,
) -> None:
    """Run the automated pipeline repeatedly."""
    if interval <= 0:
        raise ValueError("interval must be greater than 0")
    count = 0
    while True:
        try:
            run_once(traces_path, out_dir, **kwargs)
        except Exception as exc:
            out = Path(out_dir)
            out.mkdir(parents=True, exist_ok=True)
            traces.write_json(out / "watch-error.json", {"status": "error", "error": str(exc)})
        count += 1
        if iterations and count >= iterations:
            return
        time.sleep(interval)
