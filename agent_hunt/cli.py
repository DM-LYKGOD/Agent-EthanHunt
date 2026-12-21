"""Argparse CLI for local trace analysis and validation."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from . import adoption, codegen, decision, integrations, llm, monitor, pipeline, report, traces, ui, validation, web
from .detectors import Finding, detect_all, to_dict
from .graph import profile


def main() -> None:
    parser = argparse.ArgumentParser(prog="agent-hunt", description="Trace-driven agent optimization")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("analyze")
    p.add_argument("traces")
    p.add_argument("--out", required=True)

    p = sub.add_parser("recommend")
    p.add_argument("traces")
    p.add_argument("--out", required=True)

    p = sub.add_parser("decide")
    p.add_argument("traces")
    p.add_argument("findings")
    p.add_argument("--out", required=True)
    p.add_argument("--llm-config", default="agent-hunt.toml")

    p = sub.add_parser("generate")
    p.add_argument("findings")
    p.add_argument("--out", required=True)
    p.add_argument("--language", choices=["python", "node"], default="python")
    p.add_argument("--adoption", choices=["user-approval", "auto"], default="user-approval")
    p.add_argument("--decisions", help="Optional decisions.json from 'agent-hunt decide'; only code_ready findings generate")

    p = sub.add_parser("validate")
    p.add_argument("traces")
    p.add_argument("replacement")
    p.add_argument("--out", required=True)

    p = sub.add_parser("approve")
    p.add_argument("replacement")
    p.add_argument("--out")

    p = sub.add_parser("activate")
    p.add_argument("replacement")
    p.add_argument("validation")
    p.add_argument("--out", required=True)

    p = sub.add_parser("report")
    p.add_argument("validation")
    p.add_argument("--out", required=True)

    p = sub.add_parser("ingest")
    p.add_argument("source", choices=["langfuse", "langsmith", "langgraph"])
    p.add_argument("--out", required=True)
    p.add_argument("--events", help="JSONL file of LangGraph events")
    p.add_argument("--base-url")
    p.add_argument("--api-key", help="API key; prefer environment variables")
    p.add_argument("--project-id", help="Langfuse project ID")
    p.add_argument("--project-name", help="LangSmith project name")
    p.add_argument("--limit", type=int, default=100)

    p = sub.add_parser("configure-llm")
    p.add_argument("provider", choices=sorted(llm.PROVIDERS))
    p.add_argument("--model")
    p.add_argument("--base-url")
    p.add_argument("--api-key-env")
    p.add_argument("--out", default="agent-hunt.toml")

    p = sub.add_parser("dashboard")
    p.add_argument("--profile")
    p.add_argument("--findings")
    p.add_argument("--monitor")
    p.add_argument("--validation")
    p.add_argument("--out", default="out/dashboard.html")

    p = sub.add_parser("monitor")
    p.add_argument("traces")
    p.add_argument("replacement")
    p.add_argument("--out", required=True)
    p.add_argument("--threshold", type=float, default=0.95)
    p.add_argument("--llm-config", help="Path to agent-hunt.toml")
    p.add_argument("--llm-fallback", action="store_true")
    p.add_argument("--llm-repair", action="store_true")

    p = sub.add_parser("ui")
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--port", type=int, default=8765)
    p.add_argument("--root", default=".")
    p.add_argument("--no-browser", action="store_true")

    p = sub.add_parser("auto")
    p.add_argument("traces")
    p.add_argument("--out", default="out")
    p.add_argument("--language", choices=["python", "node"], default="python")
    p.add_argument("--adoption", choices=["user-approval", "auto"], default="user-approval")
    p.add_argument("--llm-config", help="Enables LLM code-readiness decisions")
    p.add_argument("--llm-fallback", action="store_true")
    p.add_argument("--llm-repair", action="store_true")
    p.add_argument("--interval", type=float, default=0.0, help="Repeat every N seconds; 0 runs once")
    p.add_argument("--iterations", type=int, default=0)

    p = sub.add_parser("watch")
    p.add_argument("traces")
    p.add_argument("replacement")
    p.add_argument("--out", required=True)
    p.add_argument("--dashboard")
    p.add_argument("--interval", type=float, default=30.0)
    p.add_argument("--iterations", type=int, default=0, help="0 runs until interrupted")
    p.add_argument("--threshold", type=float, default=0.95)
    p.add_argument("--llm-config")
    p.add_argument("--llm-fallback", action="store_true")
    p.add_argument("--llm-repair", action="store_true")

    args = parser.parse_args()
    if args.command == "analyze":
        traces.write_json(args.out, profile(traces.load_spans(args.traces)))
    elif args.command == "recommend":
        traces.write_json(args.out, [to_dict(f) for f in detect_all(traces.load_spans(args.traces))])
    elif args.command == "decide":
        _decide(args)
    elif args.command == "generate":
        _generate(args.findings, args.out, args.language, args.adoption, args.decisions)
    elif args.command == "validate":
        _validate(args.traces, args.replacement, args.out)
    elif args.command == "approve":
        package = adoption.approve_package(args.replacement, out=args.out)
        print(json.dumps({"adoption_status": package["adoption_status"], "approved": package["approval"]["approved"]}, sort_keys=True))
    elif args.command == "activate":
        package = _read_json(_package_path(args.replacement))
        validation_state = _read_json(args.validation)
        active = adoption.is_active(package, validation_state)
        matched = adoption.matching_validation(package, validation_state) or {}
        traces.write_json(args.out, {"active": active, "adoption_mode": package.get("adoption_mode"), "adoption_status": matched.get("adoption_status")})
        print(json.dumps({"active": active}, sort_keys=True))
    elif args.command == "report":
        report.write_report(_read_json(args.validation), args.out)
    elif args.command == "ingest":
        _ingest(args)
    elif args.command == "configure-llm":
        _configure_llm(args)
    elif args.command == "monitor":
        _monitor(args)
    elif args.command == "auto":
        kwargs = {
            "language": args.language,
            "adoption_mode": args.adoption,
            "llm_config_path": args.llm_config,
            "use_llm_decision": bool(args.llm_config),
            "use_llm_fallback": args.llm_fallback,
            "use_llm_repair": args.llm_repair,
        }
        if args.interval:
            pipeline.watch(args.traces, args.out, interval=args.interval, iterations=args.iterations, **kwargs)
        else:
            print(json.dumps(pipeline.run_once(args.traces, args.out, **kwargs), sort_keys=True))
    elif args.command == "watch":
        _watch(args)
    elif args.command == "ui":
        web.serve(host=args.host, port=args.port, root=args.root, open_browser=not args.no_browser)
    elif args.command == "dashboard":
        target = ui.dashboard(
            _read_json(args.profile) if args.profile else None,
            _read_json(args.findings) if args.findings else None,
            _read_json(args.monitor) if args.monitor else None,
            args.out,
            _read_json(args.validation) if args.validation else None,
        )
        print(target)


def _decide(args: argparse.Namespace) -> None:
    spans = traces.load_spans(args.traces)
    config = llm.LLMConfig.load(args.llm_config)
    decisions = []
    for data in _read_json(args.findings):
        finding = _finding(data)
        try:
            result = decision.decide_code_readiness(finding, spans, config)
        except Exception as exc:
            result = {"decision": "needs_more_data", "rationale": f"LLM decision unavailable: {exc}"}
        decisions.append({"finding": data, "decision": result})
    traces.write_json(args.out, decisions)


def _package_path(path: str) -> Path:
    target = Path(path)
    return target / "package.json" if target.is_dir() else target


def _generate(
    findings_path: str,
    out_dir: str,
    language: str = "python",
    adoption_mode: str = "user-approval",
    decisions_path: str | None = None,
) -> None:
    findings = [_finding(data) for data in _read_json(findings_path)]
    findings.sort(key=lambda f: codegen.DETECTOR_PRIORITY.get(f.detector, 99))
    decisions: dict[tuple[str, str, str], dict[str, Any]] = {}
    if decisions_path:
        for item in _read_json(decisions_path):
            data = item.get("finding", {})
            decisions[(data.get("detector"), data.get("trace_id"), data.get("span_id"))] = item.get("decision", {})
    target = Path(out_dir)
    target.mkdir(parents=True, exist_ok=True)
    index: dict[str, Any] = {"generated": [], "skipped": []}
    seen: set[tuple[str, str]] = set()
    for finding in findings:
        if decisions_path:
            verdict = decisions.get((finding.detector, finding.trace_id, finding.span_id), {})
            if verdict.get("decision") != "code_ready":
                index["skipped"].append({
                    "detector": finding.detector,
                    "span_id": finding.span_id,
                    "reason": f"llm_decision:{verdict.get('decision', 'missing')}",
                })
                continue
        template = codegen.template_for(finding)
        if template is None:
            reason = "probabilistic operation" if finding.class_info.get("class") == "C" else "no deterministic template yet"
            index["skipped"].append({"detector": finding.detector, "span_id": finding.span_id, "reason": reason})
            continue
        key = (finding.span_id, template)
        if key in seen:
            index["skipped"].append({"detector": finding.detector, "span_id": finding.span_id, "reason": "duplicate candidate"})
            continue
        seen.add(key)
        relative = f"{finding.detector}-{template}/{finding.span_id}"
        target_dir = target / relative
        package = codegen.generate(finding, target_dir, language=language, adoption_mode=adoption_mode)
        index["generated"].append({
            "path": relative,
            "detector": finding.detector,
            "span_id": finding.span_id,
            "template": template,
            "language": language,
            "adoption_mode": adoption_mode,
            "status": package["status"],
        })
    traces.write_json(target / "index.json", index)


def _validate(traces_path: str, replacement_dir: str, out: str) -> None:
    spans = traces.load_spans(traces_path)
    root = Path(replacement_dir)
    package_paths: list[Path] = []
    if (root / "package.json").exists():
        package_paths = [root / "package.json"]
    elif (root / "index.json").exists():
        index = _read_json(root / "index.json")
        package_paths = [root / item["path"] / "package.json" for item in index.get("generated", [])]
    else:
        package_paths = sorted(root.rglob("package.json"))
    results = []
    for path in package_paths:
        try:
            results.append(validation.validate(spans, _read_json(path), str(path.parent)))
        except Exception as exc:
            results.append({
                "finding_id": None,
                "detector": None,
                "adoption_status": "blocked",
                "release_allowed": False,
                "functional_equivalence": 0.0,
                "exceptions": 1,
                "error": str(exc),
            })
    output = results[0] if len(results) == 1 else {"results": results}
    traces.write_json(out, output)


def _ingest(args: argparse.Namespace) -> None:
    if args.source == "langfuse":
        if not args.base_url or not args.api_key or not args.project_id:
            raise ValueError("langfuse needs --base-url, --api-key, and --project-id")
        secret_key = args.api_key
        if secret_key.startswith("env:"):
            import os
            secret_key = os.environ.get(secret_key[4:], "")
        result = integrations.ingest_langfuse(
            args.out,
            base_url=args.base_url,
            secret_key=secret_key,
            project_id=args.project_id,
            limit=args.limit,
        )
    elif args.source == "langsmith":
        if not args.api_key:
            raise ValueError("langsmith needs --api-key")
        api_key = args.api_key
        if api_key.startswith("env:"):
            import os
            api_key = os.environ.get(api_key[4:], "")
        result = integrations.ingest_langsmith(
            args.out,
            base_url=args.base_url or "https://api.smith.langchain.com",
            api_key=api_key,
            project_name=args.project_name,
            limit=args.limit,
        )
    else:
        if args.events:
            events = _read_events(args.events)
        else:
            import sys
            events = [json.loads(line) for line in sys.stdin if line.strip()]
        result = integrations.ingest_langgraph(args.out, events=events)
    print(json.dumps(integrations.ingest_status(result), sort_keys=True))


def _configure_llm(args: argparse.Namespace) -> None:
    config = llm.LLMConfig(
        provider=args.provider,
        model=args.model,
        base_url=args.base_url,
        api_key_env=args.api_key_env,
    )
    target = Path(args.out)
    target.write_text(
        "[llm]\n" + "\n".join(
            f'{key} = {json.dumps(value)}' for key, value in config.to_dict().items() if value not in (None, "", 0.0)
        ) + "\n",
        encoding="utf-8",
    )
    print(f"wrote {target}")


def _monitor(args: argparse.Namespace) -> None:
    traces.write_json(args.out, _monitor_state(args))


def _monitor_state(args: argparse.Namespace) -> Any:
    spans = traces.load_spans(args.traces)
    root = Path(args.replacement)
    packages = sorted(root.rglob("package.json")) if root.is_dir() else [root]
    results = []
    try:
        config = llm.LLMConfig.load(args.llm_config) if args.llm_config else None
    except Exception:
        config = None
    for package_path in packages:
        try:
            package = _read_json(package_path)
            cases = monitor.cases_from_spans(spans, package.get("evidence", package.get("finding", {}).get("evidence", [])))
            state = monitor.monitor(
                package_path.parent,
                cases,
                threshold=args.threshold,
                llm_config=config,
                use_llm_fallback=args.llm_fallback,
                use_llm_repair=args.llm_repair,
                learning_root=Path(args.out).resolve().parent,
            )
        except Exception as exc:
            state = {
                "state": "degraded",
                "health": 0.0,
                "threshold": args.threshold,
                "metrics": {"observed_cases": 0, "llm_calls_avoided": 0},
                "events": [],
                "monitor_error": str(exc),
            }
        results.append({"package": str(package_path.parent), **state})
    return results[0] if len(results) == 1 else {"results": results}


def _watch(args: argparse.Namespace) -> None:
    import time
    if args.interval <= 0:
        raise ValueError("--interval must be greater than 0")
    iterations = 0
    while True:
        try:
            state = _monitor_state(args)
        except Exception as exc:
            state = {"status": "error", "error": str(exc)}
        traces.write_json(args.out, state)
        if args.dashboard:
            try:
                ui.dashboard(monitor_state=state, out=args.dashboard)
            except Exception:
                pass
        iterations += 1
        if args.iterations and iterations >= args.iterations:
            return
        time.sleep(args.interval)


def _finding(data: dict[str, Any]) -> Finding:
    return Finding(**{key: data.get(key) for key in Finding.__dataclass_fields__ if key in data})


def _read_json(path: str | Path) -> Any:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def _read_events(path: str | Path) -> list[dict[str, Any]]:
    text = Path(path).read_text(encoding="utf-8").strip()
    if not text:
        return []
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        return [json.loads(line) for line in text.splitlines() if line.strip()]
    if isinstance(data, list):
        return data
    if isinstance(data, dict):
        for key in ("events", "data", "runs"):
            if isinstance(data.get(key), list):
                return data[key]
        return [data]
    return []


if __name__ == "__main__":
    main()
