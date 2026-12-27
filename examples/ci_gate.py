#!/usr/bin/env python3
"""Gate CI on a saved eu-ai-act-scanner JSON report.

Generate the report in one step, keep it as a build artefact, and gate
on it in another (or gate on a report committed to the repo):

    eu-ai-act-scanner scan . --json-output report.json
    python3 examples/ci_gate.py report.json --fail-on high
    python3 examples/ci_gate.py report.json --max-missing-gaps 4

Exit codes: 0 = gate passed, 1 = gate triggered, 2 = the report is
missing, not JSON, or not a schema version this script understands.

Standard library only. The tier ordering mirrors the scanner:
minimal < limited < high < unacceptable.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

TIER_RANK = {"minimal": 0, "limited": 1, "high": 2, "unacceptable": 3}
SUPPORTED_SCHEMA_MAJOR = "1"


def load_report(path: str) -> dict:
    """Read and sanity-check a report, or raise ValueError."""
    try:
        text = Path(path).read_text(encoding="utf-8")
    except OSError as exc:
        raise ValueError(f"cannot read {path}: {exc.strerror or exc}")
    try:
        report = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ValueError(f"{path} is not valid JSON: {exc}")
    if not isinstance(report, dict):
        raise ValueError(f"{path}: report must be a JSON object")
    schema = str(report.get("schema_version", ""))
    if schema.split(".")[0] != SUPPORTED_SCHEMA_MAJOR:
        raise ValueError(
            f"{path}: unsupported schema_version {schema!r} "
            f"(this script understands {SUPPORTED_SCHEMA_MAJOR}.x)"
        )
    summary = report.get("summary")
    if not isinstance(summary, dict) or summary.get("tier") not in TIER_RANK:
        raise ValueError(f"{path}: missing or invalid summary.tier")
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Gate on an eu-ai-act-scanner JSON report."
    )
    parser.add_argument("report", help="report.json from --json-output")
    parser.add_argument(
        "--fail-on", choices=tuple(TIER_RANK), default="high",
        help="exit 1 if the tier is at or above TIER (default: high)",
    )
    parser.add_argument(
        "--max-missing-gaps", type=int, metavar="N",
        help="also exit 1 if more than N checklist gaps are not_found",
    )
    args = parser.parse_args(argv)
    if args.max_missing_gaps is not None and args.max_missing_gaps < 0:
        parser.error("--max-missing-gaps must be 0 or more")

    try:
        report = load_report(args.report)
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    summary = report["summary"]
    tier = summary["tier"]
    missing = summary.get("gaps_missing", 0)
    print(
        f"tier={tier} findings={summary.get('findings_total', 0)} "
        f"rules={','.join(summary.get('rules_matched', [])) or 'none'} "
        f"gaps_missing={missing}"
    )
    failures = []
    if TIER_RANK[tier] >= TIER_RANK[args.fail_on]:
        failures.append(f"tier {tier} is at or above {args.fail_on}")
    if args.max_missing_gaps is not None and missing > args.max_missing_gaps:
        failures.append(
            f"{missing} missing gaps exceeds limit "
            f"{args.max_missing_gaps}"
        )
    for failure in failures:
        print(f"gate failed: {failure}", file=sys.stderr)
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
