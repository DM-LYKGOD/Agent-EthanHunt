"""Adoption policies: auto-adopt after validation or require user approval."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

MODES = {"auto", "user-approval"}


def approve_package(package_dir: str | Path, *, out: str | Path | None = None) -> dict[str, Any]:
    """Mark a user-approval package as approved after review."""
    source = Path(package_dir) / "package.json"
    package = json.loads(source.read_text(encoding="utf-8"))
    package.setdefault("approval", {})["required"] = True
    package["approval"]["approved"] = True
    package["approval"]["reason"] = "approved by user"
    package["adoption_status"] = "approved"
    target = Path(out) if out else source
    target.write_text(json.dumps(package, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return package


def matching_validation(package: dict[str, Any], validation: dict[str, Any] | None) -> dict[str, Any] | None:
    if not validation:
        return None
    if "gates" in validation:
        return validation
    results = validation.get("results", [])
    finding = package.get("finding", {})
    for item in results:
        if (
            item.get("finding_id") == finding.get("span_id")
            and item.get("detector") == finding.get("detector")
        ):
            return item
    return None


def is_active(package: dict[str, Any], validation: dict[str, Any] | None = None) -> bool:
    """Code may run only when auto-adopting after validation or explicitly user-approved."""
    if validation is not None:
        matched = matching_validation(package, validation)
        if not matched or not matched.get("release_allowed"):
            return False
    approved = bool(package.get("approval", {}).get("approved"))
    return approved and package.get("adoption_mode", "user-approval") in MODES
