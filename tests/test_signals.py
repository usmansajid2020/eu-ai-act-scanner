import tempfile
import unittest
from pathlib import Path

from eu_ai_act_scanner.signals import parse_config, scan_directory


def write(root: Path, rel: str, text: str) -> None:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


class ScanDirectoryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_detects_provider_with_file_and_line(self):
        write(self.root, "app.py", "import os\nfrom openai import OpenAI\n")
        inventory = scan_directory(self.root)
        providers = inventory.signals_in("provider")
        self.assertEqual(len(providers), 1)
        self.assertEqual(providers[0].name, "openai")
        self.assertEqual(providers[0].file, "app.py")
        self.assertEqual(providers[0].line, 2)

    def test_detects_ai_dependencies_in_manifest(self):
        write(self.root, "requirements.txt", "flask==3.0\nopenai>=1.0\n")
        inventory = scan_directory(self.root)
        deps = inventory.signals_in("dependency")
        self.assertEqual([d.name for d in deps], ["openai"])
        self.assertEqual(deps[0].line, 2)

    def test_detects_data_and_safeguard_keywords(self):
        write(
            self.root,
            "app.py",
            "candidate_email = row['email']\n"
            "queue_for_human_review(candidate)\n"
            "logging.info('scored')\n",
        )
        inventory = scan_directory(self.root)
        data_names = {s.name for s in inventory.signals_in("data")}
        self.assertIn("email-address", data_names)
        self.assertIn("employee-data", data_names)
        self.assertTrue(inventory.has_safeguard("human-oversight"))
        self.assertTrue(inventory.has_safeguard("logging"))
        self.assertFalse(inventory.has_safeguard("consent"))

    def test_skips_vcs_and_cache_directories(self):
        write(self.root, ".git/config", "openai\n")
        write(self.root, "__pycache__/app.py", "openai\n")
        write(self.root, "app.py", "print('hello')\n")
        inventory = scan_directory(self.root)
        self.assertEqual(inventory.files_scanned, 1)
        self.assertEqual(inventory.signals, [])

    def test_parses_yaml_use_case_config(self):
        write(
            self.root,
            "ai-system.yaml",
            "# comment\nuse_case: candidate screening\nowner: hr-platform\n",
        )
        config = parse_config(self.root)
        self.assertEqual(config["use_case"], "candidate screening")
        self.assertEqual(config["owner"], "hr-platform")

    def test_parses_json_use_case_config(self):
        write(self.root, "ai-system.json", '{"use_case": "faq chatbot"}')
        self.assertEqual(parse_config(self.root)["use_case"], "faq chatbot")

    def test_missing_directory_raises(self):
        with self.assertRaises(NotADirectoryError):
            scan_directory(self.root / "does-not-exist")


if __name__ == "__main__":
    unittest.main()
