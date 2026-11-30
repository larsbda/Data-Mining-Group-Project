import unittest

from src.privacy import ContactContext, scan
from src.privacy_triage import ReviewTier, review_tier


class PrivacyScanTests(unittest.TestCase):
    def test_offline_review_evaluates_local_ownership_and_technical_context(self):
        cases = (
            ("My email is fern@sample.edu.", ReviewTier.FIRST_PERSON),
            ("My email is fern@example.net.", ReviewTier.ILLUSTRATIVE),
            ("> My email is fern@sample.edu.", ReviewTier.TECHNICAL),
            ("My email settings are wrong. Sent to fern@sample.edu.", ReviewTier.UNCLEAR),
        )
        for text, expected in cases:
            with self.subTest(text=text):
                self.assertEqual(review_tier(text), expected)
                self.assertIn("[EMAIL REDACTED]", scan(text).redacted_text)

    def test_spans_refer_to_the_original_text_after_redaction(self):
        text = "Email me at fern@example.net or call me at +1 (202) 555-0191."

        result = scan(text)

        self.assertEqual(
            [text[alert.start:alert.end] for alert in result.alerts],
            ["fern@example.net", "+1 (202) 555-0191"],
        )
        self.assertEqual(result.redacted_text, "Email me at [EMAIL REDACTED] or call me at [PHONE REDACTED].")

    def test_context_changes_alerts_without_exposing_recognized_contacts(self):
        text = "Use the help desk at help@example.org; my email is elm@example.net."

        contextual = scan(text)
        baseline = scan(text, use_context=False)

        self.assertEqual([text[alert.start:alert.end] for alert in contextual.alerts], ["elm@example.net"])
        self.assertEqual(len(baseline.alerts), 2)
        self.assertEqual(contextual.redacted_text, baseline.redacted_text)
        self.assertEqual(contextual.redacted_text.count("[EMAIL REDACTED]"), 2)

    def test_phone_shaped_order_reference_is_suppressed(self):
        result = scan("Order no. 303-555-0186 was delivered yesterday.")

        self.assertEqual(result.alerts, ())
        self.assertIn("[PHONE REDACTED]", result.redacted_text)

    def test_numeric_email_is_masked_as_one_contact(self):
        result = scan("My email is 2025550142@example.com.")

        self.assertEqual([alert.category for alert in result.alerts], ["email"])
        self.assertEqual(result.redacted_text, "My email is [EMAIL REDACTED].")

    def test_bare_digit_runs_require_phone_context_but_are_still_masked(self):
        cases = (("num_blocks = 2025550142", False), ("Call me at 2025550142.", True), ("Phone: 2025550142", True))
        for text, expected_alert in cases:
            with self.subTest(text=text):
                result = scan(text)
                self.assertEqual(bool(result.alerts), expected_alert)
                self.assertIn("[PHONE REDACTED]", result.redacted_text)
        self.assertEqual(scan("2025550142").matches[0].context, ContactContext.DIGITS)
        self.assertTrue(scan("2025550142", use_context=False).alerts)

    def test_example_cues_and_domains_only_suppress_matching_addresses(self):
        text = ("Our website would be like samples.example. Later we would use admin@samples.example. "
                "A username might be, e.g., first.last@another.example. My email is fern@another.example.")
        result = scan(text)
        self.assertEqual([match.context for match in result.matches],
                         [ContactContext.EXAMPLE, ContactContext.EXAMPLE, ContactContext.PERSONAL])
        self.assertEqual(len(result.alerts), 1)
        self.assertEqual(result.redacted_text.count("[EMAIL REDACTED]"), 3)
