# eu-ai-act-scanner

Scan a project directory for AI signals, classify its EU AI Act risk tier
(unacceptable / high / limited / minimal) with cited file-and-line evidence,
and generate a Markdown evidence pack covering system description, risk
rationale, data governance, human oversight, logging, and a gaps checklist.

> **Disclaimer:** This tool provides a technical inventory and a
> rule-based first-pass classification. It is not legal advice and does not
> determine regulatory obligations under Regulation (EU) 2024/1689.
> Confirm any classification with qualified legal counsel.

Python 3.10+, standard library only, no API key or network access needed.

## Quickstart

```bash
git clone <this-repo>
cd eu-ai-act-scanner

# Run without installing:
PYTHONPATH=src python3 -m eu_ai_act_scanner scan samples/hiring-screening

# Or install the console script:
pip install .
eu-ai-act-scanner scan path/to/your/project --output evidence-pack.md
```

Demo output for the bundled hiring-screening sample:

```text
Scanned: samples/hiring-screening (4 files)
Signals: provider=5, dependency=1, data=14, safeguard=5
Risk tier: high
Rationale: Highest matching tier is high: Employment and worker management. 1 rule match(es) in total; each finding below cites the file, line, and phrase that triggered it.
Findings:
  [high] Employment and worker management (Annex III, point 4) — "candidate screening" at ai-system.yaml:2
Note: rule-based first pass, not legal advice. Review the cited evidence before acting on the tier.
```

Bundled samples (scan targets, not runnable services):

| Sample | Expected tier | Why |
|---|---|---|
| `samples/hiring-screening` | high | Candidate screening for hiring (Annex III, point 4) |
| `samples/faq-chatbot` | limited | Conversational system (Article 50(1) transparency) |
| `samples/spam-filter` | minimal | No prohibited, Annex III, or Article 50 rule matches |

## Usage

```text
eu-ai-act-scanner scan <path> [--format text|json] [--compact]
                              [--output evidence-pack.md]
                              [--json-output report.json]
                              [--exclude PATTERN ...]
                              [--fail-on minimal|limited|high|unacceptable]
```

- `--format json` prints the versioned JSON report (schema 1.0) for
  tooling and CI: a `summary` with tier, zero-filled signal counts,
  findings per tier, matched rule ids, and gap totals; the `gate`
  result; the full `inventory` and `classification` (every signal and
  finding with file, line, and evidence snippet); and the gaps
  checklist as structured `gaps` data. The report is deterministic —
  no timestamps — so scans of an unchanged tree diff cleanly. See
  [docs/json-report.md](docs/json-report.md) for the schema and its
  stability policy.
- `--json-output FILE` also writes that JSON report to `FILE`,
  whatever `--format` prints to stdout, so a CI job can show the text
  summary and keep the JSON as an artefact in one run. `--compact`
  emits single-line JSON. Progress notes go to stderr, keeping stdout
  parseable; unwritable output paths exit `2` with a clear error
  instead of a traceback.
- `--output FILE` also writes the Markdown evidence pack to `FILE`.
- `--exclude PATTERN` skips files matching a glob pattern, and can be
  repeated. Patterns match the path relative to the scanned directory,
  any parent directory, or the file name, so `--exclude 'docs/*'`,
  `--exclude tests`, and `--exclude '*.md'` all work (`*` also matches
  `/`, so `docs/*` covers nested files). Use it for documentation,
  tests, or samples that discuss high-risk use cases the deployed
  system does not perform. Excluded files are counted in the summary
  and JSON, the patterns are recorded in the evidence pack, and an
  excluded `ai-system.yaml` is not parsed — exclusions are visible to
  a reviewer, not silent.
- `--fail-on TIER` exits `1` when the tier is at or above `TIER`, for use
  as a CI gate; the threshold and outcome are recorded in the JSON
  report's `gate` section. Exit `0` means the scan completed; exit `2`
  means an invalid path, arguments, or unwritable output file.
  [examples/ci_gate.py](examples/ci_gate.py) gates a later CI step on
  a saved report (tier and/or missing-gap limit), checking the schema
  version before trusting the file.

### Recording the use case

Add an `ai-system.yaml` (flat `key: value`) or `ai-system.json` to the
project being scanned so the intended purpose is recorded next to the
code and included in the evidence pack:

```yaml
name: hiring-screening
use_case: candidate screening for hiring
users: recruiters and hiring managers
data: candidate CVs, cover letters, and email addresses
decision: ranks candidates and recommends who to interview
```

## How it works

```text
project directory
      |
      v
signals.py     inventory: provider/model usage, AI dependencies,
               data-handling keywords, safeguard keywords,
               ai-system.yaml/.json config  (file + line + snippet)
      |
      v
classifier.py  transparent rules modelled on Article 5 (prohibited),
               Annex III / Annex I (high), Article 50 (limited);
               highest matching tier wins, else minimal
      |
      v
pack.py        Markdown evidence pack: system description, risk
               rationale with cited findings, data governance, human
               oversight, logging, gaps checklist
      |
      v
report.py      versioned JSON report (schema 1.0): summary, gate,
               inventory, classification, structured gaps
      |
      v
cli.py         text/JSON summary, --output/--json-output, --fail-on gate
```

Every rule is a data record in `classifier.py` — id, tier, title,
regulatory reference, plain-language explanation, and the exact phrases
that trigger it — so a reviewer can audit why a tier was assigned and
disagree with a specific rule. One finding is recorded per rule per file
(first matching line).

## Tests

```bash
PYTHONPATH=src python3 -m unittest discover -s tests -v
```

55 tests covering signal detection, classification rules and precedence,
evidence-pack sections and gaps, the JSON report schema/summary/gaps/gate
and the CI-gate example, CLI text/JSON/compact/output/json-output/
fail-on/exclude behaviour, and the expected tier of each bundled sample.

## Limitations

- **Keyword evidence, not understanding.** Rules match phrases in text
  files. They fire on comments, documentation, and negations ("we do not
  do social scoring" still matches), and they miss systems described in
  other words. Scanning a repo that *discusses* the AI Act — including
  this one — produces matches that say nothing about a deployed system;
  `--exclude` the discussion, but check the recorded exclusions before
  trusting the resulting tier.
- **Directory-bound.** Runtime behaviour, contracts, data-processing
  agreements, and documentation kept outside the scanned directory are
  invisible. A gap in the checklist means "not found here", not "does
  not exist".
- **Simplified law.** The rule set models the main Article 5, Annex III,
  and Article 50 categories. It does not cover general-purpose AI model
  obligations (Articles 51–56), the Article 6(3) filter for certain
  Annex III systems, sector rules, transition dates, or national
  implementation. Provider vs. deployer roles are not distinguished.
- **Config parsing is minimal.** `ai-system.yaml` support is a flat
  `key: value` subset; use `ai-system.json` for nested data.
- Text files up to 1 MB are scanned; `.git`, `node_modules`, virtualenvs,
  and build directories are skipped.

## Roadmap

- A config file for rule overrides, with the override recorded in the
  evidence pack.
- Distinguish provider/deployer roles and add general-purpose AI model
  signals (model size, release mode) with Article 51–56 references.
- SARIF output for code-scanning dashboards.
- Optional AST-based detection for Python imports/calls to cut
  comment/documentation false positives.
- Diff mode: report tier or gap changes between two scans.

## Licence

MIT — see [LICENSE](LICENSE).
