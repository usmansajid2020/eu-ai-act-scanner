import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from eu_ai_act_scanner.cli import main


class CliTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        (self.root / "ai-system.yaml").write_text(
            "name: Screener\nuse_case: candidate screening for hiring\n",
            encoding="utf-8",
        )
        (self.root / "app.py").write_text(
            "from openai import OpenAI\n", encoding="utf-8"
        )

    def tearDown(self):
        self.tmp.cleanup()

    def run_cli(self, argv):
        stdout, stderr = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(stdout), \
                contextlib.redirect_stderr(stderr):
            code = main(argv)
        return code, stdout.getvalue(), stderr.getvalue()

    def test_text_summary_reports_tier_and_evidence(self):
        code, out, _ = self.run_cli(["scan", str(self.root)])
        self.assertEqual(code, 0)
        self.assertIn("Risk tier: high", out)
        self.assertIn("ai-system.yaml:2", out)
        self.assertIn("not legal advice", out)

    def test_json_summary_is_parseable(self):
        code, out, _ = self.run_cli(
            ["scan", str(self.root), "--format", "json"]
        )
        self.assertEqual(code, 0)
        payload = json.loads(out)
        self.assertEqual(payload["classification"]["tier"], "high")
        self.assertGreaterEqual(
            payload["inventory"]["signal_counts"]["provider"], 1
        )
        self.assertTrue(payload["classification"]["findings"])

    def test_output_writes_evidence_pack(self):
        pack_path = self.root / "pack.md"
        code, out, err = self.run_cli(
            ["scan", str(self.root), "--output", str(pack_path)]
        )
        self.assertEqual(code, 0)
        self.assertIn("Evidence pack written", err)
        pack = pack_path.read_text(encoding="utf-8")
        self.assertIn("## Gaps checklist", pack)
        self.assertIn("**high**", pack)

    def test_fail_on_returns_1_at_or_above_tier(self):
        code, _, _ = self.run_cli(
            ["scan", str(self.root), "--fail-on", "high"]
        )
        self.assertEqual(code, 1)
        code, _, _ = self.run_cli(
            ["scan", str(self.root), "--fail-on", "unacceptable"]
        )
        self.assertEqual(code, 0)

    def test_exclude_removes_findings_and_is_reported(self):
        code, out, _ = self.run_cli(
            ["scan", str(self.root),
             "--exclude", "ai-system.yaml"]
        )
        self.assertEqual(code, 0)
        self.assertIn(
            "Excluded: 1 file matching ai-system.yaml", out
        )
        self.assertNotIn("Risk tier: high", out)

    def test_exclude_is_repeatable_and_in_json_and_pack(self):
        (self.root / "docs").mkdir()
        (self.root / "docs" / "guide.md").write_text(
            "social scoring\n", encoding="utf-8"
        )
        pack_path = self.root / "pack.md"
        code, out, _ = self.run_cli(
            ["scan", str(self.root), "--format", "json",
             "--exclude", "docs/*", "--exclude", "*.yaml",
             "--output", str(pack_path)]
        )
        self.assertEqual(code, 0)
        payload = json.loads(out)
        self.assertEqual(
            payload["inventory"]["excluded_patterns"],
            ["docs/*", "*.yaml"],
        )
        self.assertEqual(payload["inventory"]["files_excluded"], 2)
        pack = pack_path.read_text(encoding="utf-8")
        self.assertIn("Excluded by `--exclude`", pack)
        self.assertIn("`docs/*`", pack)

    def test_empty_exclude_pattern_returns_2(self):
        code, _, err = self.run_cli(
            ["scan", str(self.root), "--exclude", ""]
        )
        self.assertEqual(code, 2)
        self.assertIn("invalid exclude pattern", err)

    def test_json_format_has_schema_summary_and_gate(self):
        code, out, _ = self.run_cli(
            ["scan", str(self.root), "--format", "json",
             "--fail-on", "high"]
        )
        self.assertEqual(code, 1)
        payload = json.loads(out)
        self.assertEqual(payload["schema_version"], "1.0")
        self.assertEqual(payload["summary"]["tier"], "high")
        self.assertEqual(payload["gate"]["fail_on"], "high")
        self.assertTrue(payload["gate"]["triggered"])
        self.assertTrue(payload["gaps"])

    def test_json_output_alongside_text_stdout(self):
        json_path = self.root / "report.json"
        code, out, err = self.run_cli(
            ["scan", str(self.root), "--json-output", str(json_path)]
        )
        self.assertEqual(code, 0)
        self.assertIn("Risk tier: high", out)
        self.assertIn("JSON report written", err)
        payload = json.loads(json_path.read_text(encoding="utf-8"))
        self.assertEqual(payload["summary"]["tier"], "high")

    def test_json_output_with_pack_and_compact(self):
        pack_path = self.root / "pack.md"
        json_path = self.root / "report.json"
        code, out, _ = self.run_cli(
            ["scan", str(self.root), "--format", "json", "--compact",
             "--output", str(pack_path),
             "--json-output", str(json_path)]
        )
        self.assertEqual(code, 0)
        self.assertEqual(len(out.strip().splitlines()), 1)
        self.assertEqual(json.loads(out)["summary"]["tier"], "high")
        saved = json_path.read_text(encoding="utf-8")
        self.assertEqual(len(saved.strip().splitlines()), 1)
        self.assertIn("## Gaps checklist",
                      pack_path.read_text(encoding="utf-8"))

    def test_compact_without_json_returns_2(self):
        code, _, err = self.run_cli(
            ["scan", str(self.root), "--compact"]
        )
        self.assertEqual(code, 2)
        self.assertIn("--compact only applies to JSON", err)

    def test_same_output_and_json_output_returns_2(self):
        path = self.root / "out.txt"
        code, _, err = self.run_cli(
            ["scan", str(self.root), "--output", str(path),
             "--json-output", str(path)]
        )
        self.assertEqual(code, 2)
        self.assertIn("must be different files", err)
        self.assertFalse(path.exists())

    def test_unwritable_output_paths_return_2(self):
        missing_dir = self.root / "nope" / "report.json"
        code, _, err = self.run_cli(
            ["scan", str(self.root), "--json-output", str(missing_dir)]
        )
        self.assertEqual(code, 2)
        self.assertIn("directory does not exist", err)
        code, _, err = self.run_cli(
            ["scan", str(self.root), "--output", str(self.root)]
        )
        self.assertEqual(code, 2)
        self.assertIn("is a directory", err)

    def test_invalid_path_returns_2(self):
        code, _, err = self.run_cli(["scan", str(self.root / "nope")])
        self.assertEqual(code, 2)
        self.assertIn("error:", err)


if __name__ == "__main__":
    unittest.main()
