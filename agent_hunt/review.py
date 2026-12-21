"""Human-review gate for generated optimizations."""

from __future__ import annotations

from .detectors import Finding


def requires_review(finding: Finding) -> bool:
    return finding.class_info.get("class") != "C" and finding.confidence > 0.0
