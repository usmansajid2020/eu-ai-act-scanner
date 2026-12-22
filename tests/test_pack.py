import tempfile
import unittest
from pathlib import Path

from eu_ai_act_scanner.classifier import classify
from eu_ai_act_scanner.pack import generate_pack
from eu_ai_act_scanner.signals import scan_directory


def pack_for(files: dict[str, str]) -> str:
    with tempfile.TemporaryDirectory() as tmp:
        for rel, text in files.items():
            path = Path(tmp, rel)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
        inventory = scan_directory(tmp)
        return generate_pack(inventory, classify(inventory))


class PackTests(unittest.TestCase):
    def test_pack_has_all_required_sections_and_disclaimer(self):
        pack = pack_for({
            "ai-system.yaml": "name: Screener\nuse_case: candidate screening\n",
            "app.py": "from openai import OpenAI\n",
        })
        for heading in (
            "# EU AI Act evidence pack: Screener",
            "## System description",
            "## Risk classification rationale",
            "## Data governance",
            "## Human oversight",
            "## Logging and record-keeping",
            "## Gaps checklist",
        ):
            self.assertIn(heading, pack)
        self.assertIn("not legal advice", pack)
        self.assertIn("**high**", pack)

    def test_gaps_checklist_reflects_safeguard_signals(self):
        pack = pack_for({
            "app.py": (
                "# customer support chatbot\n"
                "logging.info('reply sent')\n"
            ),
        })
        self.assertIn(
            "- [x] Logging / audit trail for system outputs and decisions",
            pack,
        )
        self.assertIn(
            "- [ ] Human oversight mechanism documented in code/config",
            pack,
        )

    def test_high_risk_pack_adds_conformity_gaps(self):
        pack = pack_for({"ai-system.yaml": "use_case: hiring\n"})
        self.assertIn("Conformity assessment route identified", pack)
        self.assertIn("Fundamental rights impact assessment", pack)

    def test_missing_config_is_flagged(self):
        pack = pack_for({"app.py": "print('hello')\n"})
        self.assertIn("Use-case config:** none found", pack)
        self.assertIn("`ai-system.yaml` use-case config added", pack)
        self.assertIn("**minimal**", pack)

    def test_findings_cite_file_and_line(self):
        pack = pack_for({
            "ai-system.yaml": "name: Bot\nuse_case: support chatbot\n",
        })
        self.assertIn("`ai-system.yaml:2`", pack)
        self.assertIn('"chatbot"', pack)


if __name__ == "__main__":
    unittest.main()
