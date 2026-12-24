"""Command-line interface.

Usage:
    eu-ai-act-scanner scan <path> [--format text|json]
                                  [--output evidence-pack.md]
                                  [--exclude PATTERN ...]
                                  [--fail-on high|unacceptable|...]

Exit codes: 0 = scan completed, 1 = tier at or above --fail-on,
2 = invalid arguments or path.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import __version__
from .classifier import TIER_RANK, TIERS, Classification, classify
from .pack import generate_pack
from .signals import Inventory, scan_directory

DISCLAIMER_LINE = (
    "Note: rule-based first pass, not legal advice. "
    "Review the cited evidence before acting on the tier."
)


def _text_summary(inventory: Inventory, classification: Classification) -> str:
    counts = inventory.counts_by_category()
    count_text = ", ".join(
        f"{category}={counts.get(category, 0)}"
        for category in ("provider", "dependency", "data", "safeguard")
    )
    lines = [
        f"Scanned: {inventory.root} ({inventory.files_scanned} files)",
    ]
    if inventory.excluded_patterns:
        patterns = ", ".join(inventory.excluded_patterns)
        noun = "file" if inventory.files_excluded == 1 else "files"
        lines.append(
            f"Excluded: {inventory.files_excluded} {noun} matching "
            f"{patterns}"
        )
    lines += [
        f"Signals: {count_text}",
        f"Risk tier: {classification.tier}",
        f"Rationale: {classification.rationale}",
    ]
    if classification.findings:
        lines.append("Findings:")
        for finding in classification.findings:
            lines.append(
                f"  [{finding.tier}] {finding.title} "
                f"({finding.reference}) — \"{finding.matched_phrase}\" "
                f"at {finding.file}:{finding.line}"
            )
    lines.append(DISCLAIMER_LINE)
    return "\n".join(lines)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="eu-ai-act-scanner",
        description=(
            "Scan a project directory for AI signals, classify its "
            "EU AI Act risk tier with cited evidence, and optionally "
            "write a Markdown evidence pack. Not legal advice."
        ),
    )
    parser.add_argument("--version", action="version",
                        version=f"%(prog)s {__version__}")
    subparsers = parser.add_subparsers(dest="command", required=True)
    scan = subparsers.add_parser(
        "scan", help="scan a project directory"
    )
    scan.add_argument("path", help="project directory to scan")
    scan.add_argument(
        "--format", choices=("text", "json"), default="text",
        help="summary format (default: text)",
    )
    scan.add_argument(
        "--output", metavar="FILE",
        help="also write the Markdown evidence pack to FILE",
    )
    scan.add_argument(
        "--exclude", action="append", default=[], metavar="PATTERN",
        help="skip files matching this glob pattern, matched against "
             "the path relative to the scanned directory (repeatable; "
             "e.g. --exclude 'docs/*' --exclude '*.md'). Excluded "
             "files are counted and recorded in the evidence pack",
    )
    scan.add_argument(
        "--fail-on", choices=TIERS, metavar="TIER",
        help="exit 1 if the tier is at or above TIER "
             "(minimal < limited < high < unacceptable)",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        inventory = scan_directory(args.path, exclude=args.exclude)
    except (NotADirectoryError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    classification = classify(inventory)

    if args.output:
        pack = generate_pack(inventory, classification)
        Path(args.output).write_text(pack, encoding="utf-8")
        print(f"Evidence pack written to {args.output}", file=sys.stderr)

    if args.format == "json":
        payload = {
            "inventory": inventory.to_dict(),
            "classification": classification.to_dict(),
            "disclaimer": DISCLAIMER_LINE,
        }
        print(json.dumps(payload, indent=2))
    else:
        print(_text_summary(inventory, classification))

    if args.fail_on and (
        TIER_RANK[classification.tier] >= TIER_RANK[args.fail_on]
    ):
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
