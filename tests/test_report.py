import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from eu_ai_act_scanner import __version__
from eu_ai_act_scanner.classifier import classify
from eu_ai_act_scanner.report import SCHEMA_VERSION, build_report, render_json
from eu_ai_act_scanner.signals import scan_directory

REPO_ROOT = Path(__file__).resolve().parent.parent


class ReportTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        (self.root / "ai-system.yaml").write_text(
            "name: Screener\nuse_case: candidate screening for hiring\n",
            encoding="utf-8",
        )
        (self.root / "app.py").write_text(
            "from openai import OpenAI\n"
            "import logging  # audit log; human review before rejecting\n",
            encoding="utf-8",
        )
        self.inventory = scan_directory(self.root)
        self.classification = classify(self.inventory)

    def tearDown(self):
        self.tmp.cleanup()

    def report(self, fail_on=None):
        return build_report(
            self.inventory, self.classification, fail_on=fail_on
        )

    def test_envelope_has_schema_and_tool(self):
        report = self.report()
        self.assertEqual(report["schema_version"], SCHEMA_VERSION)
        self.assertEqual(
            report["tool"],
            {"name": "eu-ai-act-scanner", "version": __version__},
        )
        self.assertIn("not legal advice", report["disclaimer"])

    def test_legacy_top_level_keys_kept(self):
        report = self.report()
        self.assertEqual(report["classification"]["tier"], "high")
        self.assertTrue(report["classification"]["findings"])
        self.assertEqual(report["inventory"]["files_scanned"], 2)
        self.assertTrue(report["inventory"]["signals"])

    def test_summary_aggregates(self):
        summary = self.report()["summary"]
        self.assertEqual(summary["tier"], "high")
        self.assertEqual(summary["tier_rank"], 2)
        self.assertEqual(summary["files_scanned"], 2)
        self.assertEqual(summary["files_excluded"], 0)
        self.assertEqual(summary["excluded_patterns"], [])
        self.assertEqual(
            set(summary["signal_counts"]),
            {"provider", "dependency", "data", "safeguard"},
        )
        self.assertEqual(
            summary["signals_total"],
            sum(summary["signal_counts"].values()),
        )
        self.assertEqual(
            summary["findings_by_tier"],
            {"minimal": 0, "limited": 0, "high": 1, "unacceptable": 0},
        )
        self.assertEqual(summary["findings_total"], 1)
        self.assertEqual(summary["rules_matched"], ["high-employment"])
        self.assertEqual(
            summary["gaps_found"] + summary["gaps_missing"],
            len(self.report()["gaps"]),
        )

    def test_signal_counts_zero_filled_everywhere(self):
        report = self.report()
        self.assertEqual(report["summary"]["signal_counts"]["dependency"], 0)
        self.assertEqual(
            report["inventory"]["signal_counts"],
            report["summary"]["signal_counts"],
        )

    def test_gaps_found_carry_evidence(self):
        gaps = {gap["id"]: gap for gap in self.report()["gaps"]}
        self.assertEqual(gaps["logging"]["status"], "found")
        self.assertTrue(gaps["logging"]["evidence"])
        self.assertEqual(gaps["logging"]["evidence"][0]["file"], "app.py")
        self.assertEqual(gaps["human-oversight"]["status"], "found")
        self.assertEqual(gaps["consent"]["status"], "not_found")
        self.assertEqual(gaps["consent"]["evidence"], [])

    def test_high_tier_adds_unchecked_extra_gaps(self):
        ids = [gap["id"] for gap in self.report()["gaps"]]
        for gap_id in ("conformity-assessment",
                       "eu-database-registration",
                       "fundamental-rights-impact-assessment",
                       "post-market-monitoring"):
            self.assertIn(gap_id, ids)
        # Config present, so no use-case-config gap.
        self.assertNotIn("use-case-config", ids)

    def test_minimal_scan_has_no_extra_gaps_but_config_gap(self):
        (self.root / "ai-system.yaml").unlink()
        (self.root / "app.py").write_text(
            "def add(a, b):\n    return a + b\n", encoding="utf-8"
        )
        inventory = scan_directory(self.root)
        report = build_report(inventory, classify(inventory))
        self.assertEqual(report["summary"]["tier"], "minimal")
        self.assertEqual(report["summary"]["rules_matched"], [])
        ids = [gap["id"] for gap in report["gaps"]]
        self.assertIn("use-case-config", ids)
        self.assertNotIn("conformity-assessment", ids)

    def test_gate_records_threshold_and_outcome(self):
        self.assertEqual(
            self.report()["gate"],
            {"fail_on": None, "triggered": False, "passed": True},
        )
        self.assertEqual(
            self.report(fail_on="high")["gate"],
            {"fail_on": "high", "triggered": True, "passed": False},
        )
        self.assertFalse(self.report(fail_on="unacceptable")["gate"]
                         ["triggered"])

    def test_invalid_fail_on_rejected(self):
        with self.assertRaises(ValueError):
            self.report(fail_on="severe")

    def test_render_is_deterministic_and_parseable(self):
        report = self.report()
        self.assertEqual(render_json(report), render_json(self.report()))
        self.assertEqual(json.loads(render_json(report)), report)

    def test_compact_render_is_single_line(self):
        text = render_json(self.report(), compact=True)
        self.assertNotIn("\n", text)
        self.assertEqual(json.loads(text)["summary"]["tier"], "high")


class CiGateExampleTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        (self.root / "ai-system.yaml").write_text(
            "name: Screener\nuse_case: candidate screening for hiring\n",
            encoding="utf-8",
        )
        inventory = scan_directory(self.root)
        report = build_report(inventory, classify(inventory))
        self.report_path = self.root / "report.json"
        self.report_path.write_text(render_json(report), encoding="utf-8")

    def tearDown(self):
        self.tmp.cleanup()

    def run_gate(self, *argv):
        return subprocess.run(
            [sys.executable, str(REPO_ROOT / "examples" / "ci_gate.py"),
             *argv],
            capture_output=True, text=True, timeout=30,
        )

    def test_gate_fails_at_or_above_tier(self):
        result = self.run_gate(str(self.report_path), "--fail-on", "high")
        self.assertEqual(result.returncode, 1)
        self.assertIn("tier=high", result.stdout)
        result = self.run_gate(
            str(self.report_path), "--fail-on", "unacceptable"
        )
        self.assertEqual(result.returncode, 0)

    def test_gate_max_missing_gaps(self):
        result = self.run_gate(
            str(self.report_path), "--fail-on", "unacceptable",
            "--max-missing-gaps", "0",
        )
        self.assertEqual(result.returncode, 1)
        self.assertIn("missing gaps", result.stderr)

    def test_gate_rejects_bad_reports(self):
        bad = self.root / "bad.json"
        bad.write_text("not json", encoding="utf-8")
        self.assertEqual(self.run_gate(str(bad)).returncode, 2)
        bad.write_text('{"schema_version": "2.0", "summary": '
                       '{"tier": "high"}}', encoding="utf-8")
        result = self.run_gate(str(bad))
        self.assertEqual(result.returncode, 2)
        self.assertIn("unsupported schema_version", result.stderr)
        self.assertEqual(
            self.run_gate(str(self.root / "missing.json")).returncode, 2
        )


if __name__ == "__main__":
    unittest.main()
