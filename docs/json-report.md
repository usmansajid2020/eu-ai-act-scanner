# JSON report format (schema 1.0)

`eu-ai-act-scanner scan <path> --format json` prints the report to
stdout; `--json-output report.json` writes the same report to a file
whatever the stdout format, which suits CI artefacts:

```bash
eu-ai-act-scanner scan . --output evidence-pack.md \
    --json-output report.json --fail-on high
```

Add `--compact` for single-line JSON (log ingestion). Progress notes
("JSON report written to ...") go to stderr, so stdout stays parseable
in every combination.

The report is deterministic for a given scan — no timestamps, fixed
key order — so two scans of an unchanged tree produce byte-identical
JSON that can be diffed or committed.

## Shape

```json
{
  "schema_version": "1.0",
  "tool": {"name": "eu-ai-act-scanner", "version": "0.3.0"},
  "summary": {
    "tier": "high",
    "tier_rank": 2,
    "files_scanned": 4,
    "files_excluded": 0,
    "excluded_patterns": [],
    "signal_counts": {"provider": 5, "dependency": 1, "data": 14, "safeguard": 5},
    "signals_total": 25,
    "findings_total": 1,
    "findings_by_tier": {"minimal": 0, "limited": 0, "high": 1, "unacceptable": 0},
    "rules_matched": ["high-employment"],
    "gaps_found": 2,
    "gaps_missing": 14
  },
  "gate": {"fail_on": "high", "triggered": true, "passed": false},
  "inventory": { "...": "see below" },
  "classification": { "...": "see below" },
  "gaps": [ "..." ],
  "disclaimer": "Note: rule-based first pass, not legal advice. ..."
}
```

(Counts above are from `samples/hiring-screening`; the summary is the
part most consumers need.)

### `summary`

| Field | Meaning |
|---|---|
| `tier` | `minimal` / `limited` / `high` / `unacceptable` |
| `tier_rank` | 0–3 in that order, for numeric comparison |
| `files_scanned`, `files_excluded`, `excluded_patterns` | Scan coverage; exclusions are recorded, never silent |
| `signal_counts` | Per category (`provider`, `dependency`, `data`, `safeguard`), always all four keys, zero-filled |
| `signals_total` | Sum of `signal_counts` |
| `findings_total`, `findings_by_tier` | Rule matches; `findings_by_tier` always lists all four tiers |
| `rules_matched` | Sorted unique rule ids that fired (see `classifier.py`) |
| `gaps_found`, `gaps_missing` | Totals over the `gaps` checklist |

### `gate`

Records the `--fail-on` threshold so the artefact explains the exit
code: `fail_on` is the tier or `null`, `triggered` is true when the
classification reached it (exit 1), and `passed` is its negation.

### `inventory` and `classification`

Unchanged from earlier releases, so existing consumers keep working —
except `inventory.signal_counts`, which is now zero-filled like the
summary. `inventory` carries `root`, file counts, `config` (the parsed
`ai-system.*`), and every `signals` entry with `category`, `name`,
`file`, `line`, and `evidence` snippet. `classification` carries
`tier`, `rationale`, and `findings`, each with `rule_id`, `tier`,
`title`, `reference` (e.g. `Annex III, point 4`), `explanation`,
`matched_phrase`, `file`, `line`, and `evidence`.

### `gaps`

The evidence pack's gaps checklist as data, one entry per check:

```json
{"id": "human-oversight",
 "label": "Human oversight mechanism documented in code/config",
 "status": "not_found",
 "evidence": []}
```

`status` is `found` (with the citing safeguard signals in `evidence`)
or `not_found`. For `high`/`unacceptable` tiers, four extra items
(`conformity-assessment`, `eu-database-registration`,
`fundamental-rights-impact-assessment`, `post-market-monitoring`) are
always `not_found` — the scanner cannot check them; a reviewer records
the decision elsewhere. A missing `ai-system.*` config adds a
`use-case-config` item. "Not found" means *not found in the scanned
files*, not "does not exist".

## Consuming it

With `jq`:

```bash
eu-ai-act-scanner scan . --format json | jq .summary.tier
eu-ai-act-scanner scan . --format json \
  | jq -r '.gaps[] | select(.status == "not_found") | .id'
```

Or gate a saved artefact with the bundled example (standard library
only, checks the schema major version before trusting the file):

```bash
python3 examples/ci_gate.py report.json --fail-on high --max-missing-gaps 4
```

## Stability

Within schema `1.x`, changes are additive: new fields may appear, but
existing fields keep their names, types, and meanings. A breaking
change bumps `schema_version` to `2.0`. Consumers should check the
major version and refuse schemas they do not understand, as
`examples/ci_gate.py` does.
