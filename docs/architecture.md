# Architecture

Agent EthanHunt is a local file-to-file pipeline.

```text
Langfuse / LangSmith / LangGraph / OTel → integrations.py / adapters.py → traces.py → graph.py → detectors.py → codegen.py → replay.py → validation.py → report.py → monitor.py → ui.py
```

## Boundaries

- `traces.py`: load and normalize spans.
- `adapters.py`: convert common trace export shapes.
- `graph.py`: reconstruct execution graphs and profile cost/latency.
- `classification.py`: Class A/B/C determinism classification.
- `detectors.py`: pure finding functions, including learned output patterns.
- `codegen.py`: reviewed templates only; no model-generated code.
- `replay.py`: subprocess historical replay with hard timeout and minimal environment.
- `validation.py`: compare outputs and apply release gates.
- `report.py`: Markdown and HTML reports.
- `integrations.py`: Langfuse, LangSmith, and LangGraph ingestion.
- `llm.py`: user-selected LLM provider config and calls.
- `monitor.py`: continuous comparison, fallback, and repair suggestions.
- `ui.py`: local monochrome dashboard.
- `cli.py`: argparse workflow.

## Non-goals

No backend, accounts, production mutation, automatic deployment, or orchestration.
