import tempfile
import unittest
from pathlib import Path

from eu_ai_act_scanner.classifier import classify
from eu_ai_act_scanner.signals import scan_directory


def classify_text(text: str, filename: str = "ai-system.yaml"):
    with tempfile.TemporaryDirectory() as tmp:
        Path(tmp, filename).write_text(text, encoding="utf-8")
        return classify(scan_directory(tmp))


class ClassifierTests(unittest.TestCase):
    def test_social_scoring_is_unacceptable(self):
        result = classify_text("use_case: social scoring of residents\n")
        self.assertEqual(result.tier, "unacceptable")
        self.assertEqual(result.findings[0].rule_id,
                         "prohibited-social-scoring")

    def test_hiring_is_high_risk_with_cited_evidence(self):
        result = classify_text(
            "name: screener\nuse_case: candidate screening for hiring\n"
        )
        self.assertEqual(result.tier, "high")
        finding = result.findings[0]
        self.assertEqual(finding.file, "ai-system.yaml")
        self.assertEqual(finding.line, 2)
        self.assertIn(finding.matched_phrase, finding.evidence.lower())
        self.assertIn("Annex III", finding.reference)

    def test_credit_scoring_is_high_risk(self):
        result = classify_text("purpose: credit scoring for loan approval\n")
        self.assertEqual(result.tier, "high")

    def test_chatbot_is_limited_risk(self):
        result = classify_text("use_case: customer support chatbot\n")
        self.assertEqual(result.tier, "limited")
        self.assertIn("Article 50", result.findings[0].reference)

    def test_spam_filter_with_ai_signal_is_minimal(self):
        result = classify_text(
            "from sklearn.naive_bayes import MultinomialNB\n"
            "# spam filter for incoming mail\n",
            filename="app.py",
        )
        self.assertEqual(result.tier, "minimal")
        self.assertEqual(result.findings, [])
        self.assertIn("No rule matched", result.rationale)

    def test_no_ai_signal_is_minimal_with_caveat(self):
        result = classify_text("print('hello')\n", filename="app.py")
        self.assertEqual(result.tier, "minimal")
        self.assertIn("no AI provider", result.rationale)

    def test_highest_tier_wins(self):
        result = classify_text(
            "use_case: chatbot for hiring\n"
            "notes: also does social scoring\n"
        )
        self.assertEqual(result.tier, "unacceptable")
        tiers = {f.tier for f in result.findings}
        self.assertEqual(tiers, {"unacceptable", "high", "limited"})

    def test_one_finding_per_rule_per_file(self):
        result = classify_text("hiring hiring\nhiring again\n")
        employment = [f for f in result.findings
                      if f.rule_id == "high-employment"]
        self.assertEqual(len(employment), 1)
        self.assertEqual(employment[0].line, 1)


if __name__ == "__main__":
    unittest.main()
