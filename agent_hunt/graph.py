"""Execution graph reconstruction and profiling."""

from __future__ import annotations

from collections import Counter, defaultdict
from typing import Any

from .traces import Span


def build_tree(spans: list[Span]) -> dict[str | None, list[Span]]:
    tree: dict[str | None, list[Span]] = defaultdict(list)
    for span in spans:
        tree[span.parent_id].append(span)
    for children in tree.values():
        children.sort(key=lambda span: span.start)
    return dict(tree)


def profile(spans: list[Span]) -> dict[str, Any]:
    by_trace: dict[str, list[Span]] = defaultdict(list)
    for span in spans:
        by_trace[span.trace_id].append(span)

    traces: list[dict[str, Any]] = []
    for trace_id, trace_spans in sorted(by_trace.items()):
        root_duration = max(
            (span.duration_ms for span in trace_spans if span.parent_id is None),
            default=sum(span.duration_ms for span in trace_spans),
        )
        traces.append({
            "trace_id": trace_id,
            "duration_ms": round(root_duration, 3),
            "span_count": len(trace_spans),
            "nodes": [_node(span, trace_spans) for span in sorted(trace_spans, key=lambda s: s.start)],
        })

    names = Counter(span.name for span in spans)
    llm = [span for span in spans if span.operation_type == "llm"]
    return {
        "span_count": len(spans),
        "trace_count": len(by_trace),
        "total_duration_ms": round(sum(span.duration_ms for span in spans), 3),
        "llm_call_count": len(llm),
        "tokens_in": sum(span.tokens_in for span in llm),
        "tokens_out": sum(span.tokens_out for span in llm),
        "cost_usd": round(sum(span.cost_usd for span in spans), 6),
        "repeated_operations": [
            {"name": name, "count": count}
            for name, count in names.most_common()
            if count > 1
        ],
        "traces": traces,
    }


def _node(span: Span, siblings: list[Span]) -> dict[str, Any]:
    children = [child for child in siblings if child.parent_id == span.span_id]
    child_ms = sum(child.duration_ms for child in children)
    return {
        "span_id": span.span_id,
        "parent_id": span.parent_id,
        "name": span.name,
        "operation_type": span.operation_type,
        "duration_ms": round(span.duration_ms, 3),
        "self_ms": round(max(0.0, span.duration_ms - child_ms), 3),
        "model": span.model,
        "tokens_in": span.tokens_in,
        "tokens_out": span.tokens_out,
        "cost_usd": span.cost_usd,
        "status": span.status,
    }
