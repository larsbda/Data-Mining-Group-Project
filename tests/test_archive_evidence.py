import unittest
from dataclasses import asdict
from datetime import datetime, timedelta, timezone

from demo.prepare_evidence import news_case
from src.stream import Post


class ArchiveEvidenceTests(unittest.TestCase):
    def test_news_export_distinguishes_account_identity_and_keeps_only_aggregate_engagement(self):
        start = datetime(2024, 1, 1, tzinfo=timezone.utc)
        events = [
            ("internal-first", "original-a", "news", "same"),
            ("internal-second", "original-a", "worldnews", "same"),
            ("internal-third", "original-a", "news", "different"),
            ("internal-fourth", "original-b", "worldnews", "different"),
        ]
        posts = [Post(post_id, author, start + timedelta(minutes=index), subreddit, "Original prose",
                      (f"https://sensitive.example/{story}",))
                 for index, (post_id, author, subreddit, story) in enumerate(events)]

        case = news_case(posts, {"internal-first": (-2, 8)})

        self.assertEqual(case.metrics["Shared stories"], 2)
        self.assertEqual(case.metrics["Shared by distinct accounts"], 1)
        by_kind = {comparison.kind: comparison for comparison in case.comparisons}
        same = by_kind["Same-account repost"]
        distinct = by_kind["Different-account share"]
        self.assertEqual(same.first.account, same.second.account)
        self.assertNotEqual(distinct.first.account, distinct.second.account)
        self.assertEqual((same.first.score, same.first.comments), (-2, 8))
        self.assertIsNone(same.second.score)
        for source_value in ("internal-first", "original-a", "Original prose", "https://sensitive.example"):
            self.assertNotIn(source_value, str(asdict(case)))
