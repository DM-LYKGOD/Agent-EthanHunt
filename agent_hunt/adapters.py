"""Thin adapters for common trace export shapes."""

from __future__ import annotations

from typing import Any, Callable

from .traces import Span, normalize

Adapter = Callable[[dict[str, Any]], Span | list[Span] | None]


def normalize_otel(raw: dict[str, Any]) -> list[Span]:
    """Normalize an OpenTelemetry JSON export containing one or many spans."""
    if raw.get("resourceSpans"):
        spans: list[Span] = []
        for resource in raw["resourceSpans"]:
            for scope in resource.get("scopeSpans", []):
                for item in scope.get("spans", []):
                    span = normalize(_otel_span(item))
                    if span.trace_id:
                        spans.append(span)
        return spans
    return [normalize(_otel_span(raw))] if "traceId" in raw else []


def _otel_span(item: dict[str, Any]) -> dict[str, Any]:
    attrs: dict[str, Any] = {}
    for entry in item.get("attributes", []):
        if not isinstance(entry, dict):
            continue
        value = entry.get("value")
        if isinstance(value, dict) and value:
            attrs[entry.get("key")] = next(iter(value.values()))
    start = int(item.get("startTimeUnixNano", 0)) / 1_000_000_000
    end = int(item.get("endTimeUnixNano", 0)) / 1_000_000_000
    model = attrs.get("gen_ai.response.model") or attrs.get("gen_ai.request.model")
    return {
        "span_id": item.get("spanId"),
        "trace_id": item.get("traceId"),
        "parent_id": item.get("parentSpanId") or None,
        "name": item.get("name"),
        "operation_type": attrs.get("agent_hunt.operation_type") or _otel_operation(attrs),
        "start": start,
        "end": end,
        "model": model,
        "input": attrs.get("gen_ai.prompt"),
        "output": attrs.get("gen_ai.completion"),
        "tokens_in": attrs.get("gen_ai.usage.input_tokens", 0),
        "tokens_out": attrs.get("gen_ai.usage.output_tokens", 0),
        "status": item.get("status", {}).get("code", "ok"),
        "metadata": attrs,
    }


def _otel_operation(attrs: dict[str, Any]) -> str:
    system = str(attrs.get("gen_ai.system", "")).lower()
    if system:
        return "llm"
    return "task"


def normalize_langgraph(raw: dict[str, Any]) -> Span | None:
    """Normalize LangGraph-style node events."""
    if "node" not in raw and "event" not in raw:
        return None
    data = raw.get("data") or {}
    if not isinstance(data, dict):
        data = {}
    node = raw.get("node") or data.get("node") or {}
    node_name = node.get("name") if isinstance(node, dict) else str(node)
    node_id = node.get("id") if isinstance(node, dict) else None
    return normalize({
        "span_id": raw.get("id") or node_id or raw.get("run_id"),
        "trace_id": raw.get("thread_id") or raw.get("trace_id"),
        "parent_id": raw.get("parent_id"),
        "name": node_name or raw.get("event"),
        "operation_type": raw.get("operation_type") or _infer_node_operation(raw),
        "start": raw.get("start") or raw.get("timestamp"),
        "end": raw.get("end") or raw.get("timestamp"),
        "model": raw.get("model"),
        "input": data.get("input", raw.get("input")),
        "output": data.get("output", raw.get("output")),
        "tokens_in": raw.get("tokens_in", 0),
        "tokens_out": raw.get("tokens_out", 0),
        "cost_usd": raw.get("cost_usd", 0.0),
        "status": raw.get("status", "ok"),
    })


def _infer_node_operation(raw: dict[str, Any]) -> str:
    data = raw.get("data") or {}
    if not isinstance(data, dict):
        data = {}
    node = raw.get("node") or data.get("node") or {}
    name = node.get("name") if isinstance(node, dict) else str(node)
    lowered = str(name or "").lower()
    if "llm" in lowered or "model" in lowered or "chat" in lowered:
        return "llm"
    if "tool" in lowered:
        return "api"
    return "task"


def normalize_langchain(raw: dict[str, Any]) -> Span | None:
    """Normalize LangChain callbacks with a serialized run shape."""
    if "run_id" not in raw:
        return None
    return normalize({
        "span_id": raw.get("run_id"),
        "trace_id": raw.get("parent_run_id") or raw.get("run_id"),
        "parent_id": raw.get("parent_run_id"),
        "name": raw.get("name"),
        "operation_type": raw.get("operation_type") or ("llm" if raw.get("llm") else "task"),
        "start": raw.get("start_time") or raw.get("start"),
        "end": raw.get("end_time") or raw.get("end"),
        "model": raw.get("model_name") or raw.get("model"),
        "input": raw.get("inputs"),
        "output": raw.get("outputs"),
        "tokens_in": raw.get("prompt_tokens", 0),
        "tokens_out": raw.get("completion_tokens", 0),
        "cost_usd": raw.get("cost_usd", 0.0),
        "status": raw.get("status", "ok"),
    })


def normalize_openai_agents(raw: dict[str, Any]) -> Span | None:
    """Normalize OpenAI Agents SDK trace events."""
    if "type" not in raw and "span_id" not in raw:
        return None
    event_type = str(raw.get("type", ""))
    op = "llm" if "llm" in event_type.lower() else "task"
    return normalize({
        "span_id": raw.get("span_id") or raw.get("id"),
        "trace_id": raw.get("trace_id"),
        "parent_id": raw.get("parent_span_id"),
        "name": raw.get("name") or event_type,
        "operation_type": raw.get("operation_type") or op,
        "start": raw.get("start") or raw.get("started_at"),
        "end": raw.get("end") or raw.get("ended_at"),
        "model": raw.get("model"),
        "input": raw.get("input"),
        "output": raw.get("output"),
        "tokens_in": raw.get("input_tokens", 0),
        "tokens_out": raw.get("output_tokens", 0),
        "cost_usd": raw.get("cost_usd", 0.0),
        "status": raw.get("status", "ok"),
    })


ADAPTERS: dict[str, Adapter] = {
    "otel": normalize_otel,
    "langgraph": normalize_langgraph,
    "langchain": normalize_langchain,
    "openai-agents": normalize_openai_agents,
}
