import json
import unittest
from copy import deepcopy
from dataclasses import asdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory

from demo.bundle import _portable_privacy_assets
from demo.privacy_audit import ActivityTimeline, load_findings, prepare_audit
from demo.privacy_review import build_review, compare_reviews
from src.privacy import ContactContext
from src.stream import Post


class PrivacyAuditTests(unittest.TestCase):
    def test_activity_bins_preserve_gaps_and_include_boundary_posts(self):
        start = datetime(2024, 8, 1, tzinfo=timezone.utc)
        posts = tuple(Post(str(index), "account", start + timedelta(minutes=offset), "support", "", ())
                      for index, offset in enumerate((0, 15, 60, 180)))

        timeline = ActivityTimeline.from_posts(posts)

        self.assertEqual(timeline.bin_seconds, 3600)
        self.assertEqual(timeline.totals, (2, 1, 0, 1))
        self.assertEqual(timeline.bin_index(3600), 1)
        self.assertEqual(timeline.span_seconds, 4 * 3600)

    def test_activity_timeline_has_a_scale_without_posts(self):
        timeline = ActivityTimeline.from_posts(())

        self.assertEqual(timeline.totals, (0,))
        self.assertGreater(timeline.span_seconds, 0)

    def test_portable_replay_keeps_findings_without_copying_post_text(self):
        timestamp = datetime(2024, 7, 1, tzinfo=timezone.utc)
        original = Post("source", "source-author", timestamp, "support",
                        "My email is sample@example.org. Testing password=discard-this.", ())
        prepared, findings = prepare_audit([original])
        post, = prepared
        with TemporaryDirectory() as directory:
            path = Path(directory) / "showcase-privacy-expanded.jsonl"
            path.write_text(post.to_json() + "\n", encoding="utf-8")
            path.with_suffix(".privacy.json").write_text(json.dumps({"posts": 1, "findings": {
                key: asdict(finding) for key, finding in findings.items()
            }}), encoding="utf-8")
            text, sidecar = _portable_privacy_assets(path)
            result = json.loads(text)

        self.assertEqual(result["post_id"], post.post_id)
        self.assertEqual(result["timestamp"], post.timestamp.isoformat())
        self.assertIn("[EMAIL REDACTED]", result["text"])
        self.assertNotIn("discard-this", result["text"])
        self.assertIsNone(json.loads(sidecar)["findings"][post.post_id]["review_note"])

    def test_manual_review_survives_portable_export_and_checks_post_alignment(self):
        timestamp = datetime(2024, 8, 1, tzinfo=timezone.utc)
        posts, findings = prepare_audit([Post("source", "account", timestamp, "support",
                                              "My email is author@example.org.", ())])
        post, = posts
        with TemporaryDirectory() as directory:
            path = Path(directory) / "showcase-privacy-expanded.jsonl"
            path.write_text(post.to_json() + "\n", encoding="utf-8")
            sidecar = path.with_suffix(".privacy.json")
            sidecar.write_text(json.dumps({"posts": 1, "findings": {
                key: asdict(finding) for key, finding in findings.items()
            }}), encoding="utf-8")
            report = path.parent / "privacy-expanded-review.json"
            case = {"replay_id": post.post_id, "position": 1, "community": post.subreddit,
                    "signal": "The author used author@example.org in a sign-in question."}
            review = {"submissions": 1, "likely_personal_email_exposures": [case]}
            report.write_text(json.dumps(review), encoding="utf-8")
            portable_text, portable_sidecar = _portable_privacy_assets(path)
            case["position"] = 2
            report.write_text(json.dumps(review), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "does not match the replay"):
                _portable_privacy_assets(path)

            sidecar.write_text(portable_sidecar, encoding="utf-8")
            finding = load_findings(sidecar, posts)[post.post_id]

        self.assertIn("Manual review", finding.decision)
        self.assertIn("sign-in question", finding.review_note)
        self.assertEqual(finding.alerts, ("email",))
        self.assertNotIn("author@example.org", portable_text + portable_sidecar)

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

    def test_blinded_packets_and_agreement_keep_strata_separate(self):
        timestamp = datetime(2024, 7, 1, tzinfo=timezone.utc)
        posts = [Post(str(index), "original-account", timestamp, "support", text, ())
                 for index, text in enumerate(("My email is sample@example.org.", "2025550142 blocks", "Rebooted."))]
        redacted, findings = prepare_audit(posts)
        packet, key = build_review(redacted, findings, per_stratum=1, seed=3602)
        repeated, _ = build_review(redacted, findings, per_stratum=1, seed=3602)
        self.assertEqual(packet["cases"], repeated["cases"])
        self.assertEqual(set(key["strata"].values()), {"flagged", "suppressed", "unmatched"})
        self.assertTrue(all(set(case) == {"id", "label", "redacted_text"} for case in packet["cases"]))
        self.assertNotIn("sample@example.org", str(packet))
        self.assertNotIn("original-account", str(packet))
        with self.assertRaisesRegex(ValueError, "valid label"):
            compare_reviews(key, packet, packet)

        first = deepcopy(packet)
        second = deepcopy(packet)
        for a, b in zip(first["cases"], second["cases"]):
            stratum = key["strata"][a["id"]]
            a["label"] = b["label"] = "likely_personal" if stratum == "flagged" else "no_contact"
            if stratum == "suppressed":
                b["label"] = "uncertain"
        comparison = compare_reviews(key, first, second)
        self.assertAlmostEqual(comparison["agreement_rate"], 2 / 3)
        self.assertAlmostEqual(comparison["cohen_kappa"], 0.5)
        self.assertEqual(comparison["by_stratum"]["flagged"]["both_likely_personal"], 1)
        self.assertEqual(comparison["by_stratum"]["suppressed"]["agreements"], 0)
