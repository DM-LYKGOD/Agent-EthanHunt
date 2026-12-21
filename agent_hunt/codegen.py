"""Generate conservative deterministic replacement packages."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .detectors import Finding
from .review import requires_review

TEMPLATES: dict[str, str] = {
    "id_extraction": '''"""Deterministic customer ID extraction. Review before use."""
import re

CUSTOMER_ID = re.compile(r"\\b([A-Z]-\\d+)\\b")

def transform(value):
    text = value.get("text") if isinstance(value, dict) else str(value)
    match = CUSTOMER_ID.search(str(text))
    if not match:
        raise ValueError("customer id not found")
    return match.group(1)
''',
    "refund_eligibility": '''"""Deterministic refund eligibility rules. Review before use."""
from datetime import datetime, timedelta, timezone

POLICY_DAYS = 30

def transform(value):
    if not isinstance(value, dict):
        raise ValueError("order payload must be an object")
    if value.get("status") != "delivered":
        return False
    if not value.get("delivery_date"):
        raise ValueError("delivery_date is required")
    delivered = datetime.fromisoformat(str(value["delivery_date"]))
    if delivered.tzinfo is None:
        delivered = delivered.replace(tzinfo=timezone.utc)
    as_of = value.get("as_of")
    if not as_of:
        raise ValueError("as_of is required for deterministic replay")
    now = datetime.fromisoformat(str(as_of))
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    return now <= delivered + timedelta(days=POLICY_DAYS)
''',
    "schema_validation": '''"""Deterministic required-field validation. Review before use."""
REQUIRED = ("id",)

def transform(value):
    payload = value if isinstance(value, dict) else {}
    missing = [field for field in REQUIRED if field not in payload]
    return {"valid": not missing, "missing": missing}
''',
    "learned_exact_mapping": '''"""Learned deterministic lookup. Review before use."""
import json

LOOKUP = {lookup}

def _normalize_numbers(value):
    if isinstance(value, bool):
        return value
    if isinstance(value, float) and value.is_integer():
        return int(value)
    if isinstance(value, dict):
        return {key: _normalize_numbers(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_normalize_numbers(item) for item in value]
    return value

def transform(value):
    key = json.dumps(_normalize_numbers(value), sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=str)
    return LOOKUP.get(key)
''',
}

NODE_TEMPLATES: dict[str, str] = {
    "id_extraction": '''"use strict";
const CUSTOMER_ID = /\\b([A-Z]-\\d+)\\b/;
function transform(value) {
  const text = value && typeof value === "object" ? value.text : String(value);
  const match = String(text).match(CUSTOMER_ID);
  if (!match) throw new Error("customer id not found");
  return match[1];
}
module.exports = { transform };
''',
    "refund_eligibility": '''"use strict";
const POLICY_DAYS = 30;
function transform(value) {
  if (!value || typeof value !== "object") throw new Error("order payload must be an object");
  if (value.status !== "delivered") return false;
  if (!value.delivery_date) throw new Error("delivery_date is required");
  const delivered = new Date(value.delivery_date);
  if (Number.isNaN(delivered.getTime())) throw new Error("invalid delivery_date");
  if (!value.as_of) throw new Error("as_of is required for deterministic replay");
  const now = new Date(value.as_of);
  if (Number.isNaN(now.getTime())) throw new Error("invalid as_of");
  return now.getTime() <= delivered.getTime() + POLICY_DAYS * 24 * 60 * 60 * 1000;
}
module.exports = { transform };
''',
    "schema_validation": '''"use strict";
const REQUIRED = ["id"];
function transform(value) {
  const payload = value && typeof value === "object" ? value : {};
  const missing = REQUIRED.filter((field) => !(field in payload));
  return { valid: missing.length === 0, missing };
}
module.exports = { transform };
''',
    "learned_exact_mapping": '''"use strict";
const LOOKUP = {lookup};
function canonical(value) {
  if (Array.isArray(value)) return "[" + value.map(canonical).join(",") + "]";
  if (value && typeof value === "object") {
    return "{" + Object.keys(value).sort().map((key) => JSON.stringify(key) + ":" + canonical(value[key])).join(",") + "}";
  }
  return JSON.stringify(value);
}
function transform(value) {
  const key = canonical(value);
  return Object.prototype.hasOwnProperty.call(LOOKUP, key) ? LOOKUP[key] : undefined;
}
module.exports = { transform };
''',
}

NAME_TEMPLATES = (
    ("extract", "id_extraction"),
    ("eligib", "refund_eligibility"),
    ("validat", "schema_validation"),
)

DETECTOR_PRIORITY = {
    "learned_exact_mapping": 0,
    "deterministic_via_llm": 1,
    "learned_stable_transform": 2,
    "repeated_llm_similar_inputs": 3,
    "model_overcapacity": 4,
    "repeated_api_calls": 5,
    "sequential_independent": 6,
}


def template_for(finding: Finding) -> str | None:
    if finding.class_info.get("class") == "C" or not requires_review(finding):
        return None
    explicit = finding.class_info.get("template")
    if explicit:
        return explicit if explicit in TEMPLATES else None
    if finding.detector == "learned_exact_mapping":
        return "learned_exact_mapping"
    # ponytail: name matching is intentionally narrow, only exact operation names known to be safe.
    exact_names = {
        "extract_customer_id": "id_extraction",
        "check_refund_eligibility": "refund_eligibility",
        "validate_schema": "schema_validation",
    }
    return exact_names.get(finding.name)


def generate(
    finding: Finding,
    out_dir: str | Path,
    language: str = "python",
    adoption_mode: str = "user-approval",
) -> dict[str, Any]:
    """Write one replacement package. Does not execute generated code."""
    if language not in {"python", "node"}:
        raise ValueError("language must be 'python' or 'node'")
    if adoption_mode not in {"user-approval", "auto"}:
        raise ValueError("adoption_mode must be 'user-approval' or 'auto'")
    template_name = template_for(finding)
    if template_name is None:
        raise ValueError("no supported deterministic template for this operation")

    lookup = finding.learned_mapping or {}
    templates = NODE_TEMPLATES if language == "node" else TEMPLATES
    rendered_lookup = json.dumps(lookup, sort_keys=True) if language == "node" else repr(lookup)
    code = templates[template_name].replace("{lookup}", rendered_lookup)
    filename = "replacement.js" if language == "node" else "replacement.py"
    auto = adoption_mode == "auto"
    package = {
        "finding": {key: value for key, value in vars(finding).items() if value is not None},
        "template": template_name,
        "language": language,
        "entrypoint": filename,
        "adoption_mode": adoption_mode,
        "adoption_status": "pending_validation" if auto else "requires_approval",
        "status": "auto_adopt" if auto else "requires_human_review",
        "approval": {
            "required": not auto,
            "approved": auto,
            "reason": "auto-adoption policy" if auto else "Generated code is evidence-based, not proven equivalent.",
        },
        "input_schema": {"type": "any", "note": "derive from reviewed trace examples"},
        "output_schema": {"type": "any", "note": "compare against original LLM output"},
        "validation_rules": [
            "replay historical inputs",
            "compare outputs for exact equality",
            "inspect exceptions and uncovered edge cases",
        ],
        "integration_notes": [
            "Replace the flagged LLM node only after approval.",
            "Roll back if validation or shadow execution regresses.",
        ],
    }

    target = Path(out_dir)
    target.mkdir(parents=True, exist_ok=True)
    (target / "package.json").write_text(json.dumps(package, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    (target / filename).write_text(code, encoding="utf-8")
    return package
