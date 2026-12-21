"""Local credential storage for Agent EthanHunt UI using SQLite.

No login is required. Credentials are stored in `.agent-hunt/agent_hunt.db`
via the shared storage layer.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from . import storage


def is_configured(root: str | Path | None = None) -> bool:
    """Credential store is always available; no login required."""
    return True


def setup(password: str | None = None, root: str | Path | None = None, *, force: bool = False) -> dict[str, Any]:
    """Initialize the local credential store."""
    storage.init_db(root)
    return {"configured": True, "login_required": False}


def verify(password: str | None = None, root: str | Path | None = None) -> bool:
    """Always allows local UI access."""
    return True


def set_secret(name: str, value: str, password: str | None = None, root: str | Path | None = None) -> dict[str, Any]:
    """Create or update a stored credential."""
    storage.init_db(root)
    return storage.store_credential(root, name, value)


def get_secret(name: str, password: str | None = None, root: str | Path | None = None) -> str:
    """Retrieve a stored credential by name."""
    storage.init_db(root)
    return storage.get_credential(name, root)


def delete_secret(name: str, root: str | Path | None = None) -> dict[str, Any]:
    """Delete a stored credential by name."""
    storage.init_db(root)
    return storage.delete_credential(name, root)


def list_secret_names(root: str | Path | None = None) -> list[str]:
    storage.init_db(root)
    return storage.list_credentials(root)


def masked_secret_names(root: str | Path | None = None) -> list[str]:
    return list_secret_names(root)
