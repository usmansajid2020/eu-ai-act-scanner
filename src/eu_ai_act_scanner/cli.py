"""Command-line interface.

Usage:
    eu-ai-act-scanner scan <path> [--format text|json] [--compact]
                                  [--output evidence-pack.md]
                                  [--json-output report.json]
                                  [--exclude PATTERN ...]
                                  [--fail-on high|unacceptable|...]

``--format json`` prints the versioned JSON report (schema 1.0, see
``docs/json-report.md``) to stdout; ``--json-output FILE`` writes the
same report to a file whatever the stdout format, for CI artefacts.

Exit codes: 0 = scan completed, 1 = tier at or above --fail-on,
2 = invalid arguments, path, or unwritable output file.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from . import __version__
from .classifier import TIER_RANK, TIERS, Classification, classify
from .pack import generate_pack
from .report import DISCLAIMER_LINE, build_report, render_json
from .signals import Inventory, scan_directory

__all__ = ["DISCLAIMER_LINE", "build_parser", "main"]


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
        help="summary format (default: text); json prints the "
             "versioned report described in docs/json-report.md",
    )
    scan.add_argument(
        "--compact", action="store_true",
        help="emit JSON on a single line (with --format json or "
             "--json-output)",
    )
    scan.add_argument(
        "--output", metavar="FILE",
        help="also write the Markdown evidence pack to FILE",
    )
    scan.add_argument(
        "--json-output", metavar="FILE",
        help="also write the JSON report to FILE, whatever "
             "--format prints to stdout (for CI artefacts)",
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


def _check_output_paths(args) -> str | None:
    """Return an error message if the output options cannot be honoured.

    Checked before scanning or writing anything, so a bad path fails
    fast and never leaves one artefact written and the other missing.
    """
    if args.compact and args.format != "json" and not args.json_output:
        return "--compact only applies to JSON output " \
               "(use --format json or --json-output FILE)"
    if args.output and args.json_output and \
            Path(args.output) == Path(args.json_output):
        return "--output and --json-output must be different files"
    for option, value in (("--output", args.output),
                          ("--json-output", args.json_output)):
        if not value:
            continue
        parent = Path(value).parent
        if str(parent) and not parent.is_dir():
            return f"{option}: directory does not exist: {parent}"
        if Path(value).is_dir():
            return f"{option}: is a directory: {value}"
    return None


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    error = _check_output_paths(args)
    if error:
        print(f"error: {error}", file=sys.stderr)
        return 2
    try:
        inventory = scan_directory(args.path, exclude=args.exclude)
    except (NotADirectoryError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    classification = classify(inventory)
    report = build_report(inventory, classification, fail_on=args.fail_on)
    json_text = render_json(report, compact=args.compact)

    writes = []
    if args.output:
        writes.append((
            args.output,
            generate_pack(inventory, classification),
            f"Evidence pack written to {args.output}",
        ))
    if args.json_output:
        writes.append((
            args.json_output,
            json_text + "\n",
            f"JSON report written to {args.json_output}",
        ))
    for path, content, note in writes:
        try:
            Path(path).write_text(content, encoding="utf-8")
        except OSError as exc:
            print(f"error: cannot write {path}: {exc.strerror or exc}",
                  file=sys.stderr)
            return 2
        print(note, file=sys.stderr)

    if args.format == "json":
        print(json_text)
    else:
        print(_text_summary(inventory, classification))

    if report["gate"]["triggered"]:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
