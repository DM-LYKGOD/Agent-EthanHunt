"""Direct ingestion adapters for Langfuse, LangSmith, and LangGraph."""

from __future__ import annotations

import json
from dataclasses import dataclass, asdict
from pathlib import Path
from typing import Any, Callable
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from .traces import Span, normalize, parse_time, write_jsonl

ObservationAdapter = Callable[[dict[str, Any]], Span | None]


@dataclass
class IngestResult:
    source: str
    records: int
    spans: int
    out: str


def ingest_langfuse(
    out: str | Path,
    *,
    base_url: str,
    secret_key: str,
    project_id: str,
    observations_path: str = "/api/public/v2/observations",
    limit: int = 100,
    fields: list[str] | None = None,
    timeout: float = 30.0,
    max_pages: int = 20,
) -> IngestResult:
    """Fetch Langfuse observations and write normalized JSONL."""
    params = {
        "limit": limit,
        "fields": ",".join(fields or [
            "id", "traceId", "parentObservationId", "name", "type",
            "startTime", "endTime", "model", "input", "output",
            "usage", "cost", "level", "statusMessage",
        ]),
    }
    rows = _paginate(
        base_url=base_url,
        path=observations_path,
        params=params,
        headers={
            "Authorization": f"Bearer {secret_key}",
            "langfuse-project-id": project_id,
        },
        timeout=timeout,
        max_pages=max_pages,
        max_rows=limit,
    )
    spans = [_from_langfuse(row) for row in rows]
    spans = [span for span in spans if span is not None]
    write_jsonl(out, [span.to_dict() for span in spans])
    return IngestResult("langfuse", len(rows), len(spans), str(out))


def _from_langfuse(row: dict[str, Any]) -> Span | None:
    if not row.get("id"):
        return None
    usage = row.get("usage") or {}
    if not isinstance(usage, dict):
        usage = {}
    return normalize({
        "span_id": row.get("id"),
        "trace_id": row.get("traceId"),
        "parent_id": row.get("parentObservationId"),
        "name": row.get("name"),
        "operation_type": _langfuse_operation(row),
        "start": parse_time(row.get("startTime")),
        "end": parse_time(row.get("endTime")) or parse_time(row.get("startTime")),
        "model": row.get("model"),
        "input": row.get("input"),
        "output": row.get("output"),
        "tokens_in": usage.get("input") or usage.get("promptTokens") or 0,
        "tokens_out": usage.get("output") or usage.get("completionTokens") or 0,
        "cost_usd": _cost(row.get("cost")),
        "status": _langfuse_status(row),
        "metadata": {"source": "langfuse", "type": row.get("type")},
    })


def _cost(value: Any) -> float:
    if isinstance(value, dict):
        value = value.get("total") or value.get("cost") or 0.0
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0


def _langfuse_operation(row: dict[str, Any]) -> str:
    kind = str(row.get("type", "")).lower()
    if kind in {"generation", "llm", "chat"}:
        return "llm"
    if kind in {"tool", "api"}:
        return "api"
    return "task"


def _langfuse_status(row: dict[str, Any]) -> str:
    return "error" if str(row.get("level", "")).lower() == "error" else "ok"


def ingest_langsmith(
    out: str | Path,
    *,
    base_url: str = "https://api.smith.langchain.com",
    api_key: str,
    project_name: str | None = None,
    limit: int = 100,
    endpoint: str = "/api/v1/runs/query",
    timeout: float = 30.0,
    max_pages: int = 20,
) -> IngestResult:
    """Fetch LangSmith runs via its REST query endpoint and write normalized JSONL."""
    payload: dict[str, Any] = {"limit": limit}
    if project_name:
        payload["session"] = project_name
    rows = _paginate_post(
        base_url=base_url,
        path=endpoint,
        payload=payload,
        headers={"x-api-key": api_key},
        timeout=timeout,
        max_pages=max_pages,
        max_rows=limit,
    )
    spans = [_from_langsmith(row) for row in rows]
    spans = [span for span in spans if span is not None]
    write_jsonl(out, [span.to_dict() for span in spans])
    return IngestResult("langsmith", len(rows), len(spans), str(out))


def _from_langsmith(row: dict[str, Any]) -> Span | None:
    if not row.get("id"):
        return None
    extra = row.get("extra") or {}
    if not isinstance(extra, dict):
        extra = {}
    usage = extra.get("usage") or {}
    if not isinstance(usage, dict):
        usage = {}
    return normalize({
        "span_id": row.get("id"),
        "trace_id": row.get("trace_id") or extra.get("trace_id"),
        "parent_id": row.get("parent_run_id"),
        "name": row.get("name"),
        "operation_type": _langsmith_operation(row),
        "start": parse_time(row.get("start_time")),
        "end": parse_time(row.get("end_time")) or parse_time(row.get("start_time")),
        "model": extra.get("model_name") or extra.get("model"),
        "input": row.get("inputs"),
        "output": row.get("outputs"),
        "tokens_in": usage.get("input_tokens") or usage.get("prompt_tokens") or 0,
        "tokens_out": usage.get("output_tokens") or usage.get("completion_tokens") or 0,
        "cost_usd": _cost(extra.get("cost")),
        "status": "error" if row.get("status") == "failed" else "ok",
        "metadata": {"source": "langsmith", "run_type": row.get("run_type")},
    })


def _langsmith_operation(row: dict[str, Any]) -> str:
    run_type = str(row.get("run_type", "")).lower()
    if run_type in {"llm", "chain", "prompt"}:
        return "llm"
    if run_type in {"tool", "retriever"}:
        return "api"
    return "task"


def ingest_langgraph(
    out: str | Path,
    *,
    events: list[dict[str, Any]] | None = None,
    stdin: Any = None,
) -> IngestResult:
    """Ingest LangGraph node events from a list or JSONL stream."""
    if events is None:
        stream = stdin or __import__("sys").stdin
        events = [json.loads(line) for line in stream if line.strip()]
    from .adapters import normalize_langgraph
    spans = [span for raw in events if (span := normalize_langgraph(raw)) is not None]
    write_jsonl(out, [span.to_dict() for span in spans])
    return IngestResult("langgraph", len(events), len(spans), str(out))


def _paginate(
    *,
    base_url: str,
    path: str,
    params: dict[str, Any],
    headers: dict[str, str],
    timeout: float,
    max_pages: int = 20,
    max_rows: int | None = None,
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    cursor: str | None = None
    seen_cursors: set[str] = set()
    for _ in range(max_pages):
        query = dict(params)
        if cursor:
            query["cursor"] = cursor
        url = f"{base_url.rstrip('/')}{path}?{urlencode(query)}"
        payload = _get_json(url, headers, timeout)
        rows.extend(payload.get("data", []))
        if max_rows and len(rows) >= max_rows:
            return rows[:max_rows]
        cursor = (payload.get("meta") or {}).get("cursor")
        if not cursor or cursor in seen_cursors:
            return rows
        seen_cursors.add(cursor)
    return rows


def _paginate_post(
    *,
    base_url: str,
    path: str,
    payload: dict[str, Any],
    headers: dict[str, str],
    timeout: float,
    max_pages: int = 20,
    max_rows: int | None = None,
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    cursor: str | None = None
    seen_cursors: set[str] = set()
    for _ in range(max_pages):
        body_payload = dict(payload)
        if cursor:
            body_payload["cursor"] = cursor
        url = f"{base_url.rstrip('/')}{path}"
        request = Request(
            url,
            data=json.dumps(body_payload).encode("utf-8"),
            headers={**headers, "Content-Type": "application/json"},
            method="POST",
        )
        with urlopen(request, timeout=timeout) as response:  # noqa: S310 - user-supplied base URL
            body = json.loads(response.read())
        page_rows = body if isinstance(body, list) else (body.get("runs", body.get("data", [])) or [])
        rows.extend(page_rows)
        if max_rows and len(rows) >= max_rows:
            return rows[:max_rows]
        cursor = None if isinstance(body, list) else ((body.get("meta") or {}).get("cursor") or body.get("cursor"))
        if not cursor or cursor in seen_cursors:
            return rows
        seen_cursors.add(cursor)
    return rows


def _get_json(url: str, headers: dict[str, str], timeout: float) -> dict[str, Any]:
    with urlopen(Request(url, headers=headers), timeout=timeout) as response:  # noqa: S310
        return json.loads(response.read())


def ingest_status(result: IngestResult) -> dict[str, Any]:
    return asdict(result)
