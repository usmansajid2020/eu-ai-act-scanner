"""Versioned JSON report for tooling and CI.

``--format json`` used to print the raw inventory and classification
dicts. That is parseable, but awkward to build on: there was no schema
version to check, no aggregate counts (consumers had to recount signals
and findings, and guess which categories were missing rather than
zero), the gaps checklist existed only as Markdown checkboxes, and the
``--fail-on`` gate result was visible only in the exit code.

:func:`build_report` wraps the same inventory and classification in a
stable envelope (schema version ``1.0``, documented in
``docs/json-report.md``):

- ``schema_version`` / ``tool`` -- what produced this, so consumers can
  refuse a schema they do not understand instead of misreading it.
- ``summary`` -- the aggregates a dashboard or CI gate needs first:
  tier and rank, file counts, zero-filled signal counts, finding
  counts per tier, matched rule ids, and gap totals.
- ``gate`` -- the ``--fail-on`` threshold and whether it triggered, so
  the JSON artefact explains the exit code after the fact.
- ``inventory`` / ``classification`` -- unchanged from earlier
  releases (existing consumers keep working), except that
  ``signal_counts`` now lists every category, zero-filled.
- ``gaps`` -- the evidence-pack checklist as data: one entry per
  check, ``found`` with the citing signals or ``not_found``.
- ``disclaimer`` -- the same not-legal-advice note as the text output.

The report is deterministic for a given scan: no timestamps, fixed key
order, sorted rule ids. Two scans of an unchanged tree produce
byte-identical JSON, so reports can be diffed and committed.
"""

from __future__ import annotations

import json

from . import __version__
from .classifier import TIER_RANK, TIERS, Classification
from .pack import CONFIG_GAP, EXTRA_GAPS_HIGH, GAP_CHECKS
from .signals import Inventory

SCHEMA_VERSION = "1.0"
TOOL_NAME = "eu-ai-act-scanner"
SIGNAL_CATEGORIES = ("provider", "dependency", "data", "safeguard")

DISCLAIMER_LINE = (
    "Note: rule-based first pass, not legal advice. "
    "Review the cited evidence before acting on the tier."
)


def _signal_counts(inventory: Inventory) -> dict[str, int]:
    """Counts per category, every category present (zero-filled)."""
    counts = inventory.counts_by_category()
    return {category: counts.get(category, 0)
            for category in SIGNAL_CATEGORIES}


def _gaps(inventory: Inventory, classification: Classification) -> list[dict]:
    """The evidence-pack gaps checklist as structured data.

    Mirrors ``pack.generate_pack``: the safeguard checks, plus the
    conformity/registration/impact-assessment/monitoring items for
    high and unacceptable tiers, plus the missing-config item. The
    extra items are never auto-checked, so they are always
    ``not_found`` with no evidence -- a reviewer records the decision
    elsewhere.
    """
    gaps = []
    for safeguard, label in GAP_CHECKS:
        evidence = [
            signal.to_dict()
            for signal in inventory.signals_in("safeguard")
            if signal.name == safeguard
        ]
        gaps.append({
            "id": safeguard,
            "label": label,
            "status": "found" if evidence else "not_found",
            "evidence": evidence,
        })
    if classification.tier in ("high", "unacceptable"):
        for gap_id, label in EXTRA_GAPS_HIGH:
            gaps.append({
                "id": gap_id,
                "label": label,
                "status": "not_found",
                "evidence": [],
            })
    if not inventory.config:
        gap_id, label = CONFIG_GAP
        gaps.append({
            "id": gap_id,
            "label": label,
            "status": "not_found",
            "evidence": [],
        })
    return gaps


def build_report(
    inventory: Inventory,
    classification: Classification,
    fail_on: str | None = None,
) -> dict:
    """Build the schema-1.0 report dict for one scan.

    *fail_on* is the ``--fail-on`` tier, if any; the ``gate`` section
    records whether the classification tier reached it.
    """
    if fail_on is not None and fail_on not in TIER_RANK:
        raise ValueError(
            f"invalid fail-on tier: {fail_on!r} "
            f"(expected one of {', '.join(TIERS)})"
        )
    signal_counts = _signal_counts(inventory)
    findings_by_tier = {tier: 0 for tier in TIERS}
    for finding in classification.findings:
        findings_by_tier[finding.tier] += 1
    gaps = _gaps(inventory, classification)
    gaps_found = sum(1 for gap in gaps if gap["status"] == "found")
    triggered = (
        fail_on is not None
        and TIER_RANK[classification.tier] >= TIER_RANK[fail_on]
    )

    inventory_dict = inventory.to_dict()
    inventory_dict["signal_counts"] = signal_counts

    return {
        "schema_version": SCHEMA_VERSION,
        "tool": {"name": TOOL_NAME, "version": __version__},
        "summary": {
            "tier": classification.tier,
            "tier_rank": TIER_RANK[classification.tier],
            "files_scanned": inventory.files_scanned,
            "files_excluded": inventory.files_excluded,
            "excluded_patterns": list(inventory.excluded_patterns),
            "signal_counts": signal_counts,
            "signals_total": sum(signal_counts.values()),
            "findings_total": len(classification.findings),
            "findings_by_tier": findings_by_tier,
            "rules_matched": sorted(
                {finding.rule_id for finding in classification.findings}
            ),
            "gaps_found": gaps_found,
            "gaps_missing": len(gaps) - gaps_found,
        },
        "gate": {
            "fail_on": fail_on,
            "triggered": triggered,
            "passed": not triggered,
        },
        "inventory": inventory_dict,
        "classification": classification.to_dict(),
        "gaps": gaps,
        "disclaimer": DISCLAIMER_LINE,
    }


def render_json(report: dict, compact: bool = False) -> str:
    """Render a report dict as JSON text (no trailing newline).

    Pretty-printed with two-space indent by default; *compact* emits a
    single line for log ingestion and ``jq``-free pipelines.
    """
    if compact:
        return json.dumps(report, ensure_ascii=False,
                          separators=(",", ":"))
    return json.dumps(report, ensure_ascii=False, indent=2)
