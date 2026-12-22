import unittest
from pathlib import Path

from eu_ai_act_scanner.classifier import classify
from eu_ai_act_scanner.signals import scan_directory

SAMPLES = Path(__file__).resolve().parent.parent / "samples"


class SampleTests(unittest.TestCase):
    def tier_of(self, name: str) -> str:
        return classify(scan_directory(SAMPLES / name)).tier

    def test_hiring_screening_is_high_risk(self):
        self.assertEqual(self.tier_of("hiring-screening"), "high")

    def test_faq_chatbot_is_limited_risk(self):
        self.assertEqual(self.tier_of("faq-chatbot"), "limited")

    def test_spam_filter_is_minimal_risk(self):
        self.assertEqual(self.tier_of("spam-filter"), "minimal")


if __name__ == "__main__":
    unittest.main()
