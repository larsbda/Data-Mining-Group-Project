import unittest

from src.privacy import scan


class PrivacyScanTests(unittest.TestCase):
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
