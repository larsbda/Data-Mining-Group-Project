import unittest
from datetime import datetime, timezone

from demo.privacy_audit import prepare_audit
from src.privacy import ContactContext
from src.stream import Post


class PrivacyAuditTests(unittest.TestCase):
    def test_audit_preserves_context_and_masks_identifiers(self):
        timestamp = datetime(2024, 7, 1, tzinfo=timezone.utc)
        posts = [Post("raw-id", "raw-account", timestamp, "techsupport", "My email is secret-contact@example.org.",
                      ("https://example.org/private",)),
                 Post("raw-id-2", "raw-account", timestamp, "techsupport",
                      "Ask u/test-user about 192.0.2.10 or visit www.example.org/help.", ())]
        exported, findings = prepare_audit(posts)

        self.assertEqual(findings["archive-1"].alerts, ("email",))
        self.assertEqual(exported[0].text, "My email is [EMAIL REDACTED].")
        self.assertNotIn("secret-contact", exported[0].to_json())
        self.assertNotIn("raw-account", exported[0].to_json())
        self.assertEqual(exported[0].urls, ())
        self.assertNotIn("archive-2", findings)
        self.assertEqual(exported[1].text, "Ask [ACCOUNT REDACTED] about [IP REDACTED] or visit [LINK REDACTED].")

    def test_url_with_embedded_contact_is_masked_as_a_whole(self):
        timestamp = datetime(2024, 7, 1, tzinfo=timezone.utc)
        posts = [Post("raw-id", "raw-account", timestamp, "techsupport",
                      "Visit https://example.org/?id=contact@example.org&code=secret, then start over.", ())]
        exported, findings = prepare_audit(posts)

        self.assertEqual(exported[0].text, "Visit [LINK REDACTED], then start over.")
        self.assertEqual(findings["archive-1"].alerts, ("email",))
        self.assertEqual(findings["archive-1"].contexts, (ContactContext.URL,))

    def test_suppressed_numeric_candidate_stays_in_the_audit(self):
        timestamp = datetime(2024, 7, 1, tzinfo=timezone.utc)
        posts = [Post("raw-id", "raw-account", timestamp, "sysadmin", "2025550142 blocks available", ())]
        exported, findings = prepare_audit(posts)

        self.assertEqual(exported[0].text, "[PHONE REDACTED] blocks available")
        self.assertEqual(findings["archive-1"].alerts, ())
        self.assertEqual(findings["archive-1"].contexts, (ContactContext.DIGITS,))
