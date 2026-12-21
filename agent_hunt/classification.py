"""Determinism classification for agent operations."""

from __future__ import annotations

import re
from typing import Any

from .traces import Span

A_PATTERNS = (
    r"extract", r"validat", r"format", r"lookup", r"fetch", r"parse",
    r"calculat", r"schema", r"identifier", r"\bid\b", r"_id\b",
)
B_PATTERNS = (r"eligib", r"approv", r"rout", r"segment", r"policy", r"decid")
C_PATTERNS = (r"understand", r"summari", r"generat", r"explain", r"reason", r"respond")


def classify(span: Span) -> dict[str, Any]:
    text = f"{span.name} {span.metadata.get('instruction', '')}".lower()
    template_map = {
        "extract_customer_id": "id_extraction",
        "check_refund_eligibility": "refund_eligibility",
        "validate_schema": "schema_validation",
    }
    if span.name in template_map:
        return {"class": "A" if span.name != "check_refund_eligibility" else "B", "label": "Fully deterministic", "reason": "known supported operation", "template": template_map[span.name]}
    if any(re.search(pattern, text) for pattern in A_PATTERNS):
        return {"class": "A", "label": "Fully deterministic", "reason": "structured or rule-based operation"}
    if any(re.search(pattern, text) for pattern in B_PATTERNS):
        return {"class": "B", "label": "Conditionally deterministic", "reason": "policy-shaped decision"}
    if any(re.search(pattern, text) for pattern in C_PATTERNS):
        return {"class": "C", "label": "Probabilistic reasoning", "reason": "open-ended language task"}
    return {"class": "B", "label": "Conditionally deterministic", "reason": "unknown operation; requires review"}


def generated_code_allowed(span: Span) -> bool:
    return classify(span)["class"] in {"A", "B"}
