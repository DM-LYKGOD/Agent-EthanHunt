# Agent EthanHunt

Local-first trace-driven optimization for AI agents. Works with LangChain, LangGraph, and any agent framework through a one-line recorder or callback handler.

Agent EthanHunt reads agent execution traces, profiles LLM usage, checks whether repeated inputs/outputs are stable enough to replace with deterministic code, generates Python or Node.js replacements, validates them against historical executions, and monitors them for regressions with fallback to the LLM.

It does not silently modify production agents.

## Status

Open-source MVP. Core analysis, generation, validation, monitoring, and dashboard work offline. An LLM provider is optional and user-selected.

## How it works

See [docs/how-it-works.md](docs/how-it-works.md) for a short diagram and end-to-end explanation.

## One-command start

Installs all required libraries and starts the UI:

```bash
python start.py
```

This creates `.venv`, installs `cryptography`, the official Anthropic SDK, LangChain callback support, and Agent EthanHunt itself, then opens the UI at `http://127.0.0.1:8765`.

Manual install (if you prefer):

```bash
python -m venv .venv
source .venv/bin/activate  # Windows: .venv\Scripts\activate
pip install -e ".[claude,agent-frameworks]"
```

## Quickstart

Automated mode after integration (recommended): analyzes traces, checks historical logs, generates and validates replacements, monitors them, and can repeat continuously:

```bash
agent-hunt auto examples/traces/refund_agent.jsonl --out out --adoption auto
agent-hunt auto traces.jsonl --out out --interval 30 --adoption auto
```

Manual full demo pipeline:

```bash
agent-hunt analyze examples/traces/refund_agent.jsonl --out out/profile.json
agent-hunt recommend examples/traces/refund_agent.jsonl --out out/findings.json
agent-hunt generate out/findings.json --out out/replacements
agent-hunt validate examples/traces/refund_agent.jsonl out/replacements --out out/validation.json
agent-hunt report out/validation.json --out out/report.md
agent-hunt monitor examples/traces/refund_agent.jsonl out/replacements --out out/monitor.json
agent-hunt dashboard --profile out/profile.json --findings out/findings.json \
  --validation out/validation.json --monitor out/monitor.json --out out/dashboard.html
```

Run tests:

```bash
python -m unittest discover -s tests
```

## Start the UI

Agent EthanHunt includes a local web app for integration, LLM credentials, ROI/KPIs, LLM replacement mapping, and monitoring. No login is required.

```bash
# Start the web app and open http://127.0.0.1:8765
agent-hunt ui
```

The UI opens directly and shows:

- integrated workflow diagram and LLM replacement map,
- ROI, success rate, savings, latency, P95, exceptions, regressions,
- one-line integration snippets for any framework, LangChain, and LangGraph,
- in-UI Langfuse/LangSmith/LangGraph trace import,
- local provider credential entry stored in SQLite at `.agent-hunt/agent_hunt.db` (owner-only permissions where supported),
- monitoring health.

A static HTML report is also available:

```bash
# Windows
start out\dashboard.html

# macOS
open out/dashboard.html

# Linux
xdg-open out/dashboard.html
```

For continuously updated monitoring, use `watch`; it rewrites the static dashboard on every cycle:

```bash
agent-hunt watch examples/traces/refund_agent.jsonl out/replacements \
  --out out/monitor.json --dashboard out/dashboard.html --interval 30
```

The dashboard uses a black/grey/white theme and shows:

- execution profile and findings,
- validation equivalence and release status,
- estimated cost savings and tokens saved,
- latency improvement,
- monitor health and degraded/fallback state.

## Simple integration

### Any agent framework: decorator

Add trace capture around any LLM call. Inputs and outputs are saved in the evidence store for future code generation.

```python
from agent_hunt import trace_llm

@trace_llm("extract_customer_id", "traces.jsonl", model="gpt-4o")
def extract_customer_id(text: str) -> str:
    return call_your_model(text)
```

### Any agent framework: context manager

```python
from agent_hunt import TraceRecorder

recorder = TraceRecorder("traces.jsonl", trace_id="request-123")

with recorder.span("extract_customer_id", "llm", input={"text": text}, model="gpt-4o") as span:
    span["output"] = call_your_model(text)
```

### LangChain / LangGraph: callback handler

```python
from agent_hunt import AgentHuntCallbackHandler

handler = AgentHuntCallbackHandler("traces.jsonl")
result = graph.invoke(inputs, config={"callbacks": [handler]})
```

Then analyze `traces.jsonl` with the same CLI workflow.

## LLM-assisted decisions

The user chooses their own LLM. The selected LLM decides whether there are enough common points across observed inputs/outputs to replace the agent's LLM call with code.

```bash
# Claude through the official Anthropic SDK (default model: claude-opus-5-5)
agent-hunt configure-llm claude --model claude-opus-5-5 --out agent-hunt.toml

# OpenAI-compatible endpoint
agent-hunt configure-llm openai-compatible \
  --model your-model \
  --base-url https://your-endpoint/v1/chat/completions \
  --api-key-env YOUR_API_KEY \
  --out agent-hunt.toml

# Ask the selected LLM for code-readiness decisions
agent-hunt decide examples/traces/refund_agent.jsonl out/findings.json \
  --llm-config agent-hunt.toml --out out/decisions.json

# Generate code only for findings the LLM marked code_ready
agent-hunt generate out/findings.json --out out/replacements \
  --decisions out/decisions.json
```

Decisions are `code_ready`, `needs_more_data`, or `keep_llm`.

For Claude, prefer `ant auth login`; `ANTHROPIC_API_KEY` also works. The LLM is optional; core analysis and validation work offline.

## Code generation

Python is the default; Node.js is also supported:

```bash
agent-hunt generate out/findings.json --out out/replacements --language python
agent-hunt generate out/findings.json --out out/replacements --language node
```

### Adoption modes

Choose one:

```bash
# 1. User approval: code is generated and validated, but stays inactive until approved
agent-hunt generate out/findings.json --out out/replacements --adoption user-approval
agent-hunt validate examples/traces/refund_agent.jsonl out/replacements --out out/validation.json
agent-hunt approve out/replacements/<detector>-<template>/<span> --out out/replacements/<detector>-<template>/<span>/package.json
agent-hunt validate examples/traces/refund_agent.jsonl out/replacements --out out/validation.json
agent-hunt activate out/replacements/<detector>-<template>/<span> out/validation.json --out out/activation.json

# 2. Auto adoption: valid replacements become active automatically after validation passes
agent-hunt generate out/findings.json --out out/replacements --adoption auto
agent-hunt validate examples/traces/refund_agent.jsonl out/replacements --out out/validation.json
```

Class C operations are never generated as deterministic code. Validation reports always state that observed equivalence on historical cases is not proven equivalence.

## Continuous monitoring and fallback

```bash
agent-hunt monitor examples/traces/refund_agent.jsonl out/replacements \
  --out out/monitor.json --threshold 0.95
```

The monitor compares deterministic outputs with reference outputs, marks degraded replacements, routes failures to fallback, and can optionally ask the selected LLM for repair suggestions.

```bash
# Optional LLM fallback and repair suggestions
agent-hunt monitor examples/traces/refund_agent.jsonl out/replacements \
  --out out/monitor.json --llm-config agent-hunt.toml --llm-fallback --llm-repair

# Frequent monitoring loop
agent-hunt watch examples/traces/refund_agent.jsonl out/replacements \
  --out out/monitor.json --dashboard out/dashboard.html --interval 30
```

## Direct integrations

```bash
agent-hunt ingest langfuse --base-url https://cloud.langfuse.com/api/public \
  --api-key env:LANGFUSE_SECRET_KEY --project-id "$LANGFUSE_PROJECT_ID" \
  --out out/langfuse.jsonl

agent-hunt ingest langsmith --api-key env:LANGSMITH_API_KEY \
  --project-name my-project --out out/langsmith.jsonl

agent-hunt ingest langgraph --events events.jsonl --out out/langgraph.jsonl
```

## Trace and evidence format

The native trace format is JSONL with one normalized span per line. Instrumented spans also store exact inputs and outputs by content hash under `agent-hunt-evidence/inputs/` and `agent-hunt-evidence/outputs/`, with `input_ref` and `output_ref` in each span. `load_spans` hydrates those references for downstream code generation and replay.

See `docs/trace-format.md` and `docs/architecture.md`.

## Security

Traces and evidence may contain sensitive data. Redact prompts, outputs, credentials, and personal data before ingestion. Generated replacements are replayed in a subprocess with a hard timeout and minimal environment. Replay is not a complete security sandbox. Human review is required unless auto-adoption is explicitly selected.

Report vulnerabilities privately through the repository's security reporting mechanism; see `SECURITY.md`.

## License

AGPL-3.0. See `LICENSE`.
