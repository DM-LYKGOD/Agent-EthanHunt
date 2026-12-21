# Architecture

Agent EthanHunt is a local pipeline with two operating paths:
- CLI commands writing local artifacts under `out/`
- An optional localhost web UI (`web.py`) for integration, review, ROI, and monitoring

```text
Langfuse / LangSmith / LangGraph / OTel
        -> integrations.py / adapters.py
        -> traces.py
        -> graph.py
        -> detectors.py
        -> decision.py (optional LLM decision)
        -> codegen.py
        -> replay.py -> validation.py
        -> report.py
        -> monitor.py
        -> pipeline.py (orchestrates the above)
        -> ui.py / web.py
```

## Boundaries

- `traces.py`: load and normalize spans, evidence hydration, JSON helpers.
- `adapters.py`: convert common trace export shapes (OTel, LangGraph, LangChain, OpenAI Agents).
- `integrations.py`: Langfuse, LangSmith, and LangGraph ingestion with pagination limits.
- `graph.py`: reconstruct execution graphs and profile cost/latency.
- `classification.py`: Class A/B/C determinism classification.
- `detectors.py`: pure finding functions, including learned output patterns.
- `decision.py`: optional LLM-assisted code-readiness decisions.
- `codegen.py`: reviewed Python/Node.js templates only; no model-generated code.
- `review.py`: human-review gate helpers.
- `replay.py`: subprocess historical replay with hard timeout and minimal environment.
- `validation.py`: compare outputs and apply release gates.
- `adoption.py`: user-approval and auto-adoption policy helpers.
- `report.py`: Markdown and HTML reports.
- `llm.py`: user-selected LLM provider config and calls.
- `monitor.py`: continuous comparison, fallback, and repair suggestions.
- `pipeline.py`: automated post-integration loop (`agent-hunt auto`).
- `storage.py`: SQLite storage layer (spans, findings, validations, monitors, workflows, credentials).
- `learning.py`: continuous learning helpers for mismatch cases.
- `auth.py`: local credential storage.
- `instrument.py`: one-line decorator, context manager, and LangChain callback instrumentation.
- `ui.py`: static local dashboard report.
- `web.py`: local web UI and button-driven operator console.
- `cli.py`: argparse workflow.

## Non-goals

No hosted backend, multi-user accounts, production mutation, automatic deployment, or general orchestration.
