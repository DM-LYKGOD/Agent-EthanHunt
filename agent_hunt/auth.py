"""Local credential storage for Agent EthanHunt UI using SQLite.

No login is required. Credentials are stored in `.agent-hunt/secrets.db`
using SQLite (stdlib, no extra install).
"""

from __future__ import annotations

import json
import os
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

SECRETS_DB = ".agent-hunt/secrets.db"


def _secrets_path(root: str | Path | None = None) -> Path:
    return (Path(root) if root else Path.cwd()) / SECRETS_DB


def _connect(db_path: Path) -> sqlite3.Connection:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path))
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS secrets (
            name TEXT PRIMARY KEY,
            value TEXT NOT NULL,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )
        """
    )
    conn.commit()
    return conn


def is_configured(root: str | Path | None = None) -> bool:
    """Credential store is always available; no login required."""
    return True


def setup(password: str | None = None, root: str | Path | None = None, *, force: bool = False) -> dict[str, Any]:
    """Initialize the local credential store."""
    _connect(_secrets_path(root))
    return {"configured": True, "login_required": False}


def verify(password: str | None = None, root: str | Path | None = None) -> bool:
    """Always allows local UI access."""
    return True


def set_secret(name: str, value: str, password: str | None = None, root: str | Path | None = None) -> dict[str, Any]:
    """Create or update a stored credential."""
    now = datetime.now(timezone.utc).isoformat()
    conn = _connect(_secrets_path(root))
    try:
        conn.execute(
            """
            INSERT INTO secrets (name, value, created_at, updated_at)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(name) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at
            """,
            (name, value, now, now),
        )
        conn.commit()
    finally:
        conn.close()
    return {"name": name, "saved": True}


def get_secret(name: str, password: str | None = None, root: str | Path | None = None) -> str:
    """Retrieve a stored credential by name."""
    conn = _connect(_secrets_path(root))
    try:
        row = conn.execute("SELECT value FROM secrets WHERE name = ?", (name,)).fetchone()
    finally:
        conn.close()
    if row is None:
        raise KeyError(name)
    return row[0]


def delete_secret(name: str, root: str | Path | None = None) -> dict[str, Any]:
    """Delete a stored credential by name."""
    conn = _connect(_secrets_path(root))
    try:
        conn.execute("DELETE FROM secrets WHERE name = ?", (name,))
        conn.commit()
    finally:
        conn.close()
    return {"name": name, "deleted": True}


def list_secret_names(root: str | Path | None = None) -> list[str]:
    conn = _connect(_secrets_path(root))
    rows = conn.execute("SELECT name FROM secrets ORDER BY name").fetchall()
    conn.close()
    return [row[0] for row in rows]


def masked_secret_names(root: str | Path | None = None) -> list[str]:
    return list_secret_names(root)
