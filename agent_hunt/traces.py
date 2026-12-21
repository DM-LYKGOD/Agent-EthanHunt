"""Load and normalize trace spans from local JSONL files."""

from __future__ import annotations

import hashlib
import json
import os
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable


@dataclass
class Span:
    span_id: str
    trace_id: str
    name: str
    operation_type: str
    start: float
    end: float
    parent_id: str | None = None
    model: str | None = None
    input: Any = None
    output: Any = None
    tokens_in: int = 0
    tokens_out: int = 0
    cost_usd: float = 0.0
    status: str = "ok"
    metadata: dict[str, Any] = field(default_factory=dict)
    input_ref: str | None = None
    output_ref: str | None = None

    @property
    def duration_ms(self) -> float:
        return max(0.0, (self.end - self.start) * 1000.0)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _as_float(value: Any, default: float = 0.0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _as_int(value: Any, default: int = 0) -> int:
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return default


def parse_time(value: Any) -> float:
    """Convert epoch numbers/strings or ISO-8601 strings to seconds."""
    if value is None or value == "":
        return 0.0
    number = _as_float(value, default=float("nan"))
    if number == number:
        return number / 1000.0 if number > 1_000_000_000_000 else number
    text = str(value)
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return 0.0
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.timestamp()


def normalize(raw: dict[str, Any]) -> Span:
    """Normalize one raw JSON object into the internal Span shape."""
    start = parse_time(raw.get("start") or raw.get("start_time") or 0.0)
    end = parse_time(raw.get("end") or raw.get("end_time") or start)
    op = str(raw.get("operation_type") or _infer_operation(raw.get("name", "")))
    metadata = raw.get("metadata")
    return Span(
        span_id=str(raw.get("span_id") or raw.get("id") or ""),
        trace_id=str(raw.get("trace_id") or ""),
        name=str(raw.get("name") or op),
        operation_type=op,
        start=start,
        end=end,
        parent_id=_optional_str(raw.get("parent_id")),
        model=_optional_str(raw.get("model")),
        input=raw.get("input"),
        output=raw.get("output"),
        tokens_in=_as_int(raw.get("tokens_in")),
        tokens_out=_as_int(raw.get("tokens_out")),
        cost_usd=_as_float(raw.get("cost_usd")),
        status=str(raw.get("status") or "ok"),
        metadata=dict(metadata) if isinstance(metadata, dict) else {},
        input_ref=_optional_str(raw.get("input_ref")),
        output_ref=_optional_str(raw.get("output_ref")),
    )


def _optional_str(value: Any) -> str | None:
    return None if value is None else str(value)


def _infer_operation(name: str) -> str:
    lowered = name.lower()
    if "llm" in lowered or "model" in lowered or "chat" in lowered:
        return "llm"
    if "api" in lowered or "http" in lowered or "lookup" in lowered:
        return "api"
    return "task"


def iter_raw(path: str | Path) -> Iterable[dict[str, Any]]:
    """Yield JSON objects from a JSONL file or a JSON array file."""
    with Path(path).open("r", encoding="utf-8-sig") as handle:
        first = ""
        for line in handle:
            if line.strip():
                first = line.lstrip()
                break
        if not first:
            return
        handle.seek(0)
        if first.startswith("["):
            data = json.load(handle)
            if not isinstance(data, list):
                raise ValueError("Trace JSON array must contain objects")
            for raw in data:
                if isinstance(raw, dict):
                    yield raw
            return
        for line in handle:
            if line.strip():
                raw = json.loads(line)
                if isinstance(raw, dict):
                    yield raw


def load_spans(path: str | Path, evidence_dir: str | Path | None = None) -> list[Span]:
    spans = [normalize(raw) for raw in iter_raw(path)]
    root = evidence_dir or Path(path).parent / "agent-hunt-evidence"
    cache: dict[str, Any] = {}
    for span in spans:
        if span.input is None and span.input_ref:
            span.input = _cached_evidence(span.input_ref, root, cache)
        if span.output is None and span.output_ref:
            span.output = _cached_evidence(span.output_ref, root, cache)
    return spans


def _cached_evidence(ref: str, root: str | Path, cache: dict[str, Any]) -> Any:
    if ref not in cache:
        cache[ref] = load_evidence(ref, root)
    return cache[ref]


def evidence_root(path: str | Path | None = None, *, create: bool = False) -> Path:
    """Directory used to store exact LLM inputs/outputs for future code generation."""
    target = Path(path or os.environ.get("AGENT_HUNT_EVIDENCE_DIR", "agent-hunt-evidence"))
    if create:
        (target / "inputs").mkdir(parents=True, exist_ok=True)
        (target / "outputs").mkdir(parents=True, exist_ok=True)
    return target


def store_evidence(kind: str, value: Any, root: str | Path | None = None) -> str:
    """Store one payload by content hash and return its relative reference."""
    payload = json.dumps(value, sort_keys=True, separators=(",", ":"), default=str)
    digest = hashlib.sha256(payload.encode("utf-8")).hexdigest()
    target = evidence_root(root, create=True) / kind / f"{digest}.json"
    if not target.exists():
        target.write_text(payload, encoding="utf-8")
    return f"{kind}/{digest}.json"


def load_evidence(ref: str, root: str | Path | None = None) -> Any:
    base = evidence_root(root).resolve()
    target = (base / ref).resolve()
    if not target.is_relative_to(base):
        raise ValueError("evidence reference escapes root")
    return json.loads(target.read_text(encoding="utf-8-sig"))


def write_json(path: str | Path, value: Any) -> None:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(value, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def write_jsonl(path: str | Path, records: Iterable[dict[str, Any]]) -> None:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("w", encoding="utf-8") as handle:
        for record in records:
            handle.write(json.dumps(record, sort_keys=True, default=str) + "\n")
