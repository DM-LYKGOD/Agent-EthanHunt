"""SQLite storage layer for Agent EthanHunt.

All local data lives in a single SQLite database:
    .agent-hunt/agent_hunt.db

Tables:
- spans: normalized execution spans (traces)
- findings: optimization detector findings
- validations: validation results for generated replacements
- monitors: monitoring results per replacement
- workflow_history: ingested workflow history
- credentials: user LLM credentials
"""

from __future__ import annotations

import json
import os
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

DB_FILE = ".agent-hunt/agent_hunt.db"


def _db_path(root: str | Path | None = None) -> Path:
    return (Path(root) if root else Path.cwd()) / DB_FILE


def _safe_float(value: Any, default: float = 0.0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _safe_int(value: Any, default: int = 0) -> int:
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return default


def connect(root: str | Path | None = None) -> sqlite3.Connection:
    path = _db_path(root)
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path))
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA synchronous=NORMAL")
    try:
        os.chmod(path.parent, 0o700)
        os.chmod(path, 0o600)
    except OSError:
        pass
    return conn


def init_db(root: str | Path | None = None) -> None:
    """Create all tables if they don't exist."""
    conn = connect(root)
    try:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS spans (
                span_id TEXT PRIMARY KEY,
                trace_id TEXT NOT NULL,
                name TEXT NOT NULL,
                operation_type TEXT NOT NULL,
                start REAL NOT NULL,
                end REAL NOT NULL,
                parent_id TEXT,
                model TEXT,
                input TEXT,
                output TEXT,
                tokens_in INTEGER DEFAULT 0,
                tokens_out INTEGER DEFAULT 0,
                cost_usd REAL DEFAULT 0,
                status TEXT DEFAULT 'ok',
                metadata TEXT,
                input_ref TEXT,
                output_ref TEXT
            );
            CREATE INDEX IF NOT EXISTS idx_spans_trace_id ON spans(trace_id);
            CREATE INDEX IF NOT EXISTS idx_spans_parent_id ON spans(parent_id);
            CREATE INDEX IF NOT EXISTS idx_spans_operation_type ON spans(operation_type);

            CREATE TABLE IF NOT EXISTS findings (
                span_id TEXT NOT NULL,
                trace_id TEXT NOT NULL,
                detector TEXT NOT NULL,
                name TEXT NOT NULL,
                class_info TEXT,
                confidence REAL,
                evidence TEXT,
                learned_mapping TEXT,
                learned_outputs TEXT,
                created_at TEXT NOT NULL DEFAULT (datetime('now')),
                PRIMARY KEY (span_id, detector)
            );
            CREATE INDEX IF NOT EXISTS idx_findings_trace_id ON findings(trace_id);
            CREATE INDEX IF NOT EXISTS idx_findings_detector ON findings(detector);

            CREATE TABLE IF NOT EXISTS validations (
                finding_id TEXT PRIMARY KEY,
                detector TEXT NOT NULL,
                language TEXT DEFAULT 'python',
                adoption_mode TEXT,
                adoption_status TEXT,
                observed_cases INTEGER,
                functional_equivalence REAL,
                exceptions INTEGER,
                regression_count INTEGER,
                original_latency_ms REAL,
                replacement_latency_ms REAL,
                latency_reduction_pct REAL,
                original_cost_usd REAL,
                release_allowed INTEGER DEFAULT 0,
                created_at TEXT NOT NULL DEFAULT (datetime('now'))
            );

            CREATE TABLE IF NOT EXISTS monitors (
                finding_id TEXT PRIMARY KEY,
                state TEXT NOT NULL,
                health REAL,
                threshold REAL,
                language TEXT,
                observed_cases INTEGER,
                llm_calls_avoided INTEGER,
                original_latency_ms_total REAL,
                replacement_latency_ms_total REAL,
                latency_reduction_pct REAL,
                original_cost_usd_total REAL,
                cost_savings_usd REAL,
                cost_reduction_pct REAL,
                tokens_saved INTEGER,
                updated_at TEXT NOT NULL DEFAULT (datetime('now'))
            );

            CREATE TABLE IF NOT EXISTS workflow_history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                source TEXT NOT NULL,
                label TEXT NOT NULL,
                trace_file TEXT NOT NULL,
                spans INTEGER NOT NULL,
                timestamp TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'imported'
            );

            CREATE TABLE IF NOT EXISTS secrets (
                name TEXT PRIMARY KEY,
                value TEXT NOT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
            """
        )
        _migrate_findings(conn)
        conn.commit()
    finally:
        conn.close()


def _migrate_findings(conn: sqlite3.Connection) -> None:
    """Upgrade legacy findings table (span_id single PK) to composite PK."""
    info = conn.execute("PRAGMA table_info(findings)").fetchall()
    pk = [row[1] for row in info if row[5]]
    if pk != ["span_id"]:
        return
    conn.executescript(
        """
        ALTER TABLE findings RENAME TO findings_legacy;
        DROP INDEX IF EXISTS idx_findings_trace_id;
        DROP INDEX IF EXISTS idx_findings_detector;
        CREATE TABLE findings (
            span_id TEXT NOT NULL,
            trace_id TEXT NOT NULL,
            detector TEXT NOT NULL,
            name TEXT NOT NULL,
            class_info TEXT,
            confidence REAL,
            evidence TEXT,
            learned_mapping TEXT,
            learned_outputs TEXT,
            created_at TEXT NOT NULL DEFAULT (datetime('now')),
            PRIMARY KEY (span_id, detector)
        );
        INSERT OR IGNORE INTO findings
        (span_id, trace_id, detector, name, class_info, confidence, evidence, learned_mapping, learned_outputs, created_at)
        SELECT span_id, trace_id, detector, name, class_info, confidence, evidence, learned_mapping, learned_outputs, created_at
        FROM findings_legacy;
        DROP TABLE findings_legacy;
        CREATE INDEX IF NOT EXISTS idx_findings_trace_id ON findings(trace_id);
        CREATE INDEX IF NOT EXISTS idx_findings_detector ON findings(detector);
        """
    )


def store_spans(root: str | Path | None, spans: list[dict[str, Any]]) -> None:
    """Store many spans, replacing existing ones with the same span_id."""
    conn = connect(root)
    try:
        conn.executemany(
            """
            INSERT OR REPLACE INTO spans
            (span_id, trace_id, name, operation_type, start, end, parent_id,
             model, input, output, tokens_in, tokens_out, cost_usd, status,
             metadata, input_ref, output_ref)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                (
                    s.get("span_id"),
                    s.get("trace_id"),
                    s.get("name"),
                    s.get("operation_type"),
                    _safe_float(s.get("start", 0)),
                    _safe_float(s.get("end", 0)),
                    s.get("parent_id"),
                    s.get("model"),
                    json.dumps(s.get("input"), default=str)
                    if s.get("input") is not None
                    else None,
                    json.dumps(s.get("output"), default=str)
                    if s.get("output") is not None
                    else None,
                    _safe_int(s.get("tokens_in", 0)),
                    _safe_int(s.get("tokens_out", 0)),
                    _safe_float(s.get("cost_usd", 0)),
                    s.get("status", "ok"),
                    json.dumps(s.get("metadata"), default=str)
                    if s.get("metadata")
                    else None,
                    s.get("input_ref"),
                    s.get("output_ref"),
                )
                for s in spans
            ],
        )
        conn.commit()
    finally:
        conn.close()


def load_spans(
    root: str | Path | None, trace_id: str | None = None
) -> list[dict[str, Any]]:
    conn = connect(root)
    try:
        if trace_id:
            rows = conn.execute(
                "SELECT * FROM spans WHERE trace_id = ? ORDER BY start",
                (trace_id,),
            ).fetchall()
        else:
            rows = conn.execute("SELECT * FROM spans ORDER BY start").fetchall()
    finally:
        conn.close()
    columns = [
        "span_id",
        "trace_id",
        "name",
        "operation_type",
        "start",
        "end",
        "parent_id",
        "model",
        "input",
        "output",
        "tokens_in",
        "tokens_out",
        "cost_usd",
        "status",
        "metadata",
        "input_ref",
        "output_ref",
    ]
    return [dict(zip(columns, row)) for row in rows]


def store_finding(root: str | Path | None, finding: dict[str, Any]) -> None:
    conn = connect(root)
    try:
        conn.execute(
            """
            INSERT OR REPLACE INTO findings
            (span_id, trace_id, detector, name, class_info, confidence,
             evidence, learned_mapping, learned_outputs)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                finding.get("span_id"),
                finding.get("trace_id"),
                finding.get("detector"),
                finding.get("name"),
                json.dumps(finding.get("class_info"), default=str),
                _safe_float(finding.get("confidence", 0)),
                json.dumps(finding.get("evidence", []), default=str),
                json.dumps(finding.get("learned_mapping"), default=str),
                json.dumps(finding.get("learned_outputs"), default=str),
            ),
        )
        conn.commit()
    finally:
        conn.close()


def load_findings(root: str | Path | None) -> list[dict[str, Any]]:
    conn = connect(root)
    try:
        rows = conn.execute(
            "SELECT * FROM findings ORDER BY created_at DESC"
        ).fetchall()
    finally:
        conn.close()
    columns = [
        "span_id",
        "trace_id",
        "detector",
        "name",
        "class_info",
        "confidence",
        "evidence",
        "learned_mapping",
        "learned_outputs",
        "created_at",
    ]
    return [dict(zip(columns, row)) for row in rows]


def store_validation(root: str | Path | None, validation: dict[str, Any]) -> None:
    conn = connect(root)
    try:
        conn.execute(
            """
            INSERT OR REPLACE INTO validations
            (finding_id, detector, language, adoption_mode, adoption_status,
             observed_cases, functional_equivalence, exceptions,
             regression_count, original_latency_ms, replacement_latency_ms,
             latency_reduction_pct, original_cost_usd, release_allowed)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                validation.get("finding_id"),
                validation.get("detector"),
                validation.get("language"),
                validation.get("adoption_mode"),
                validation.get("adoption_status"),
                _safe_int(validation.get("observed_cases", 0)),
                _safe_float(validation.get("functional_equivalence", 0)),
                _safe_int(validation.get("exceptions", 0)),
                _safe_int(validation.get("regression_count", 0)),
                _safe_float(validation.get("original_latency_ms", 0)),
                _safe_float(validation.get("replacement_latency_ms", 0)),
                _safe_float(validation.get("latency_reduction_pct", 0)),
                _safe_float(validation.get("original_cost_usd", 0)),
                int(1 if validation.get("release_allowed") else 0),
            ),
        )
        conn.commit()
    finally:
        conn.close()


def load_validations(root: str | Path | None) -> list[dict[str, Any]]:
    conn = connect(root)
    try:
        rows = conn.execute(
            "SELECT * FROM validations ORDER BY created_at DESC"
        ).fetchall()
    finally:
        conn.close()
    columns = [
        "finding_id",
        "detector",
        "language",
        "adoption_mode",
        "adoption_status",
        "observed_cases",
        "functional_equivalence",
        "exceptions",
        "regression_count",
        "original_latency_ms",
        "replacement_latency_ms",
        "latency_reduction_pct",
        "original_cost_usd",
        "release_allowed",
        "created_at",
    ]
    return [dict(zip(columns, row)) for row in rows]


def store_monitor(root: str | Path | None, monitor_state: dict[str, Any]) -> None:
    metrics = monitor_state.get("metrics")
    if not isinstance(metrics, dict):
        metrics = {}

    def value(key: str, default: Any = 0) -> Any:
        raw = monitor_state.get(key)
        return metrics.get(key, default) if raw is None else raw

    conn = connect(root)
    try:
        conn.execute(
            """
            INSERT OR REPLACE INTO monitors
            (finding_id, state, health, threshold, language,
             observed_cases, llm_calls_avoided, original_latency_ms_total,
             replacement_latency_ms_total, latency_reduction_pct,
             original_cost_usd_total, cost_savings_usd,
             cost_reduction_pct, tokens_saved)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                monitor_state.get("finding_id"),
                monitor_state.get("state"),
                _safe_float(value("health", 0)),
                _safe_float(value("threshold", 0.95)),
                monitor_state.get("language"),
                _safe_int(value("observed_cases", 0)),
                _safe_int(value("llm_calls_avoided", 0)),
                _safe_float(value("original_latency_ms_total", 0)),
                _safe_float(value("replacement_latency_ms_total", 0)),
                _safe_float(value("latency_reduction_pct", 0)),
                _safe_float(value("original_cost_usd_total", 0)),
                _safe_float(value("cost_savings_usd", 0)),
                _safe_float(value("cost_reduction_pct", 0)),
                _safe_int(value("tokens_saved", 0)),
            ),
        )
        conn.commit()
    finally:
        conn.close()


def load_monitors(root: str | Path | None) -> list[dict[str, Any]]:
    conn = connect(root)
    try:
        rows = conn.execute(
            "SELECT * FROM monitors ORDER BY updated_at DESC"
        ).fetchall()
    finally:
        conn.close()
    columns = [
        "finding_id",
        "state",
        "health",
        "threshold",
        "language",
        "observed_cases",
        "llm_calls_avoided",
        "original_latency_ms_total",
        "replacement_latency_ms_total",
        "latency_reduction_pct",
        "original_cost_usd_total",
        "cost_savings_usd",
        "cost_reduction_pct",
        "tokens_saved",
        "updated_at",
    ]
    return [dict(zip(columns, row)) for row in rows]


def store_workflow(
    root: str | Path | None,
    source: str,
    label: str,
    trace_file: str,
    spans: int,
    status: str = "imported",
) -> None:
    conn = connect(root)
    try:
        conn.execute(
            """
            INSERT INTO workflow_history
            (source, label, trace_file, spans, timestamp, status)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                source,
                label,
                str(trace_file),
                _safe_int(spans),
                datetime.now(timezone.utc).isoformat(),
                status,
            ),
        )
        conn.commit()
    finally:
        conn.close()


def load_workflows(root: str | Path | None) -> list[dict[str, Any]]:
    conn = connect(root)
    try:
        rows = conn.execute(
            "SELECT * FROM workflow_history ORDER BY timestamp DESC"
        ).fetchall()
    finally:
        conn.close()
    columns = [
        "id",
        "source",
        "label",
        "trace_file",
        "spans",
        "timestamp",
        "status",
    ]
    return [dict(zip(columns, row)) for row in rows]


def store_credential(
    root: str | Path | None, name: str, value: str
) -> dict[str, Any]:
    """Create or update a stored credential."""
    now = datetime.now(timezone.utc).isoformat()
    conn = connect(root)
    try:
        conn.execute(
            """
            INSERT INTO secrets (name, value, created_at, updated_at)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(name) DO UPDATE SET value = excluded.value,
                updated_at = excluded.updated_at
            """,
            (name, value, now, now),
        )
        conn.commit()
    finally:
        conn.close()
    return {"name": name, "saved": True}


def get_credential(
    name: str, root: str | Path | None = None
) -> str:
    """Retrieve a stored credential by name."""
    conn = connect(root)
    try:
        row = conn.execute(
            "SELECT value FROM secrets WHERE name = ?", (name,)
        ).fetchone()
    finally:
        conn.close()
    if row is None:
        raise KeyError(name)
    return row[0]


def delete_credential(name: str, root: str | Path | None = None) -> dict[str, Any]:
    """Delete a stored credential by name."""
    conn = connect(root)
    try:
        conn.execute("DELETE FROM secrets WHERE name = ?", (name,))
        conn.commit()
    finally:
        conn.close()
    return {"name": name, "deleted": True}


def list_credentials(root: str | Path | None = None) -> list[str]:
    conn = connect(root)
    try:
        rows = conn.execute(
            "SELECT name FROM secrets ORDER BY name"
        ).fetchall()
    finally:
        conn.close()
    return [row[0] for row in rows]


def init_all(root: str | Path | None = None) -> None:
    """Initialize the full database (credentials + all data tables)."""
    init_db(root)
