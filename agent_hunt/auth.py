"""Local credential storage for Agent EthanHunt UI (no login)."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

SECRETS_FILE = ".agent-hunt/secrets.json"


def _secrets_path(root: str | Path | None = None) -> Path:
    return (Path(root) if root else Path.cwd()) / SECRETS_FILE


def _read_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def _write_json(path: Path, value: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(path.parent, 0o700)
    except OSError:
        pass
    path.write_text(json.dumps(value, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass


def is_configured(root: str | Path | None = None) -> bool:
    """Login is disabled; the UI is always available."""
    return True


def setup(password: str | None = None, root: str | Path | None = None, *, force: bool = False) -> dict[str, Any]:
    """Kept for backward compatibility; no login setup is needed."""
    _write_json(_secrets_path(root), {"secrets": {}})
    return {"configured": True, "login_required": False}


def verify(password: str | None = None, root: str | Path | None = None) -> bool:
    """Kept for backward compatibility; always allows local UI access."""
    return True


def set_secret(name: str, value: str, password: str | None = None, root: str | Path | None = None) -> dict[str, Any]:
    payload = _read_json(_secrets_path(root))
    payload.setdefault("secrets", {})[name] = value
    _write_json(_secrets_path(root), payload)
    return {"name": name, "saved": True}


def get_secret(name: str, password: str | None = None, root: str | Path | None = None) -> str:
    payload = _read_json(_secrets_path(root))
    value = payload.get("secrets", {}).get(name)
    if not value:
        raise KeyError(name)
    return str(value)


def list_secret_names(root: str | Path | None = None) -> list[str]:
    return sorted(_read_json(_secrets_path(root)).get("secrets", {}))


def masked_secret_names(root: str | Path | None = None) -> list[str]:
    return list_secret_names(root)
