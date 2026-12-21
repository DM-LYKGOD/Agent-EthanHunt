# Trace format

The native format is JSONL with one span per line.

## Required fields

- `span_id`
- `trace_id`
- `name`
- `operation_type`: `llm`, `api`, or `task`
- `start`: seconds since epoch
- `end`: seconds since epoch

## Optional fields

- `parent_id`
- `model`
- `input`
- `output`
- `tokens_in`
- `tokens_out`
- `cost_usd`
- `status`
- `metadata`

Example:

```json
{"span_id":"llm-1","trace_id":"trace-1","parent_id":"root-1","name":"extract_customer_id","operation_type":"llm","start":1.53,"end":2.43,"model":"gpt-4o","input":{"text":"customer C-1"},"output":"C-1","tokens_in":80,"tokens_out":5,"cost_usd":0.005}
```

## Adapters

`agent_hunt.adapters` contains thin normalizers for OpenTelemetry JSON, LangGraph, LangChain, and OpenAI Agents SDK event shapes.

`agent_hunt.integrations` provides direct ingestion:

- Langfuse: `GET /api/public/v2/observations` with bearer secret key and project ID header.
- LangSmith: `POST /api/v1/runs/query` with `x-api-key`.
- LangGraph: JSONL node events via stdin or `--events`.

All sources normalize to the same JSONL span format above.
