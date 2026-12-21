"""Simple integration helpers for any agent framework."""

from __future__ import annotations

import functools
import json
import threading
import time
import uuid
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Callable, Iterator

from .traces import normalize, store_evidence

try:  # pragma: no cover - optional dependency
    from langchain_core.callbacks import BaseCallbackHandler as _LangChainBase
except Exception:  # pragma: no cover
    class _LangChainBase:  # type: ignore[no-redef]
        pass


class TraceRecorder:
    """Append normalized spans to a JSONL file. Thread-safe and dependency-free."""

    def __init__(
        self,
        path: str | Path = "agent-hunt-traces.jsonl",
        trace_id: str | None = None,
        evidence_dir: str | Path | None = None,
        save_evidence: bool = True,
    ):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.trace_id = trace_id
        self.evidence_dir = evidence_dir or self.path.parent / "agent-hunt-evidence"
        self.save_evidence = save_evidence
        self._lock = threading.Lock()

    def append(self, span: dict[str, Any]) -> None:
        if self.save_evidence:
            if "input" in span:
                span["input_ref"] = store_evidence("inputs", span.get("input"), self.evidence_dir)
            if "output" in span:
                span["output_ref"] = store_evidence("outputs", span.get("output"), self.evidence_dir)
        record = normalize(span).to_dict()
        with self._lock, self.path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(record, sort_keys=True, default=str) + "\n")

    @contextmanager
    def span(
        self,
        name: str,
        operation_type: str = "llm",
        *,
        span_id: str | None = None,
        parent_id: str | None = None,
        model: str | None = None,
        input: Any = None,
        output: Any = None,
        **metadata: Any,
    ) -> Iterator[dict[str, Any]]:
        sid = span_id or uuid.uuid4().hex[:12]
        holder: dict[str, Any] = {"output": output, "status": "ok", "error": None}
        start = time.time()
        try:
            yield holder
        except Exception as exc:
            holder["status"] = "error"
            holder["error"] = f"{type(exc).__name__}: {exc}"
            raise
        finally:
            self.append({
                "span_id": sid,
                "trace_id": self.trace_id or sid,
                "parent_id": parent_id,
                "name": name,
                "operation_type": operation_type,
                "start": start,
                "end": time.time(),
                "model": model,
                "input": input,
                "output": holder["output"],
                "status": holder["status"],
                "metadata": {**metadata, **({"error": holder["error"]} if holder.get("error") else {})},
            })


def trace_llm(
    name: str,
    path: str | Path = "agent-hunt-traces.jsonl",
    *,
    operation_type: str = "llm",
    model: str | None = None,
    recorder: TraceRecorder | None = None,
) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
    """Decorator: record any function call as a span for later analysis."""

    def decorate(fn: Callable[..., Any]) -> Callable[..., Any]:
        rec = recorder or TraceRecorder(path)

        @functools.wraps(fn)
        def wrapped(*args: Any, **kwargs: Any) -> Any:
            with rec.span(name, operation_type, model=model, input={"args": args, "kwargs": kwargs}) as span:
                result = fn(*args, **kwargs)
                span["output"] = result
                return result

        return wrapped

    return decorate


class AgentHuntCallbackHandler(_LangChainBase):  # type: ignore[misc]
    """LangChain/LangGraph callback handler that writes normalized JSONL traces."""

    def __init__(
        self,
        path: str | Path = "agent-hunt-traces.jsonl",
        trace_id: str | None = None,
        recorder: TraceRecorder | None = None,
    ):
        self.recorder = recorder or TraceRecorder(path, trace_id=trace_id)
        self._active: dict[str, dict[str, Any]] = {}

    def _start(
        self,
        kwargs: dict[str, Any],
        kind: str,
        *,
        name: str,
        input: Any,
        model: str | None = None,
    ) -> None:
        run_id = str(kwargs.get("run_id") or uuid.uuid4().hex)
        parent_id = str(kwargs["parent_run_id"]) if kwargs.get("parent_run_id") else None
        trace_id = (
            self._active[parent_id]["trace_id"]
            if parent_id and parent_id in self._active
            else str(self.recorder.trace_id or run_id)
        )
        self._active[run_id] = {
            "start": time.time(),
            "trace_id": trace_id,
            "parent_id": parent_id,
            "name": name,
            "operation_type": _operation_for(kind, name),
            "model": model,
            "input": input,
        }

    def _end(self, kwargs: dict[str, Any], *, output: Any = None, error: Any = None, tokens_out: int = 0) -> None:
        run_id = str(kwargs.get("run_id") or "")
        active = self._active.pop(run_id, None)
        if not active:
            return
        self.recorder.append({
            "span_id": run_id,
            "trace_id": active["trace_id"],
            "parent_id": active["parent_id"],
            "name": active["name"],
            "operation_type": active["operation_type"],
            "start": active["start"],
            "end": time.time(),
            "model": active["model"],
            "input": active["input"],
            "output": output,
            "tokens_out": tokens_out,
            "status": "error" if error is not None else "ok",
            "metadata": {"error": f"{type(error).__name__}: {error}"} if error is not None else {},
        })

    def on_chain_start(self, serialized: Any, inputs: Any, **kwargs: Any) -> None:
        self._start(kwargs, "chain", name=_name(serialized) or "chain", input=inputs)

    def on_chain_end(self, outputs: Any, **kwargs: Any) -> None:
        self._end(kwargs, output=outputs)

    def on_chain_error(self, error: BaseException, **kwargs: Any) -> None:
        self._end(kwargs, error=error)

    def on_tool_start(self, serialized: Any, input_str: Any, **kwargs: Any) -> None:
        self._start(kwargs, "tool", name=_name(serialized) or "tool", input=input_str)

    def on_tool_end(self, output: Any, **kwargs: Any) -> None:
        self._end(kwargs, output=output)

    def on_tool_error(self, error: BaseException, **kwargs: Any) -> None:
        self._end(kwargs, error=error)

    def on_llm_start(self, serialized: Any, prompts: Any, **kwargs: Any) -> None:
        self._start(kwargs, "llm", name=_name(serialized) or "llm", input=prompts, model=_model(serialized, kwargs))

    def on_chat_model_start(self, serialized: Any, messages: Any, **kwargs: Any) -> None:
        self._start(kwargs, "llm", name=_name(serialized) or "chat_model", input=messages, model=_model(serialized, kwargs))

    def on_llm_end(self, response: Any, **kwargs: Any) -> None:
        output, tokens_out = _llm_output(response)
        self._end(kwargs, output=output, tokens_out=tokens_out)

    def on_llm_error(self, error: BaseException, **kwargs: Any) -> None:
        self._end(kwargs, error=error)


def _name(serialized: Any) -> str | None:
    if isinstance(serialized, dict):
        return serialized.get("name") or (serialized.get("id") or [None])[-1]
    return None


def _model(serialized: Any, kwargs: dict[str, Any]) -> str | None:
    params = kwargs.get("invocation_params") or {}
    if isinstance(serialized, dict):
        serialized_kwargs = serialized.get("kwargs") or {}
        params = params or serialized_kwargs
    return params.get("model") or params.get("model_name")


def _operation_for(kind: str, name: str) -> str:
    if kind == "llm":
        return "llm"
    if kind == "tool":
        return "api"
    lowered = name.lower()
    if any(word in lowered for word in ("llm", "model", "extract", "classify", "validate", "eligib", "refund")):
        return "llm"
    return "task"


def _llm_output(response: Any) -> tuple[Any, int]:
    generations = getattr(response, "generations", None) or []
    text: Any = None
    if generations and generations[0]:
        first = generations[0][0]
        text = getattr(first, "text", None)
        if text is None:
            message = getattr(first, "message", None)
            text = getattr(message, "content", None)
    usage = (getattr(response, "llm_output", None) or {}).get("token_usage") or {}
    return text, int(usage.get("completion_tokens") or usage.get("output_tokens") or 0)
