"""Continuous learning from inputs/outputs.

Every LLM input/output pair is stored. When a deterministic replacement
mismatches the LLM output, we learn a rule that would have predicted the
LLM output and update the deterministic code so it improves over time.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from . import storage
from .traces import Span

EXAMPLES_DB = ".agent-hunt/learning.db"


def _connect(root: str | Path | None = None) -> sqlite3.Connection:  # type: ignore[name-defined]
    import sqlite3

    path = (Path(root) if root else Path.cwd()) / EXAMPLES_DB
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path))
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS examples (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            span_id TEXT,
            trace_id TEXT,
            operation_type TEXT,
            input TEXT NOT NULL,
            output TEXT NOT NULL,
            deterministic_output TEXT,
            matched INTEGER DEFAULT 0,
            created_at TEXT NOT NULL DEFAULT (datetime('now'))
        );
        CREATE INDEX IF NOT EXISTS idx_examples_op ON examples(operation_type);
        CREATE INDEX IF NOT EXISTS idx_examples_matched ON examples(matched);
        """
    )
    conn.commit()
    return conn


def store_case(
    root: str | Path | None,
    span_id: str,
    trace_id: str,
    operation_type: str,
    input_value: Any,
    output: Any,
    deterministic_output: Any,
    matched: bool,
) -> None:
    conn = _connect(root)
    try:
        conn.execute(
            """
            INSERT INTO examples
            (span_id, trace_id, operation_type, input, output, deterministic_output, matched)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                span_id,
                trace_id,
                operation_type,
                json.dumps(input_value, default=str),
                json.dumps(output, default=str),
                json.dumps(deterministic_output, default=str),
                1 if matched else 0,
            ),
        )
        conn.commit()
    finally:
        conn.close()


def learn_rule(
    input_value: Any,
    output: Any,
) -> str | None:
    """Infer a simple deterministic rule from one input/output pair.

    Returns a Python expression string or None if no pattern found.
    """
    text_out = str(output).strip()

    # Exact string match -> return constant
    if isinstance(input_value, str) and input_value.strip() == text_out:
        return f"return {json.dumps(text_out)}"

    # Number match -> return constant number
    try:
        if float(input_value) == float(text_out):
            return f"return {float(text_out)}"
    except (ValueError, TypeError):
        pass

    # String contains pattern -> extract substring
    if isinstance(input_value, str) and text_out in input_value:
        return f"return str({json.dumps(input_value)})[{json.dumps(text_out)}!r]"

    # Dict key lookup -> return value for key
    if isinstance(input_value, dict):
        for k, v in input_value.items():
            if str(v) == text_out:
                return f"return {json.dumps(input_value)}[{json.dumps(k)}]"

    return None


def learn_from_mismatch(
    root: str | Path | None,
    finding: dict[str, Any],
    input_value: Any,
    expected: Any,
    deterministic_output: Any,
) -> str | None:
    """Learn a rule from a mismatch and return suggested code improvement."""
    import json as _json

    store_case(
        root,
        finding.get("span_id", ""),
        finding.get("trace_id", ""),
        finding.get("detector", ""),
        input_value,
        expected,
        deterministic_output,
        False,
    )

    rule = learn_rule(input_value, expected)
    return rule
