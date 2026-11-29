import json
import unittest
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from math import exp
from pathlib import Path
from tempfile import TemporaryDirectory

from demo.prepare_lead import ArchiveLead
from src.calibrate_coordination import compare_temporal_sharing, compare_with_shuffles, rank_pairs
from src.evaluate import _scenarios, _temporal_report
from src.stream import Post
from src.temporal_coordination import rank_temporal_pairs


def _archive(labels: list[tuple[str, int, str]]) -> list[Post]:
    start = datetime(2024, 1, 1, tzinfo=timezone.utc)
    return [Post(str(index), author, start + timedelta(days=day, seconds=index), "news", "",
                 (f"https://example.org/{story}",)) for index, (author, day, story) in enumerate(labels)]


class CalibrationTests(unittest.TestCase):
    def test_domain_corroboration_requires_new_articles_from_both_accounts(self):
        labels = [("a", 0, "one"), ("b", 1, "one"), ("a", 2, "two"), ("b", 3, "two")]
        match, = rank_pairs(_archive(labels))
        self.assertEqual((match.rare_links, match.domains), (2, 0))

        labels.extend([("a", 4, "three"), ("b", 5, "four")])
        match, = rank_pairs(_archive(labels))
        self.assertEqual((match.rare_links, match.domains, match.domain_articles), (2, 1, 4))

    def test_fixed_blocks_are_reported_and_cannot_create_an_unusual_result(self):
        posts = _archive([("a", 0, "one"), ("b", 1, "one"), ("a", 2, "two"), ("b", 3, "two")])

        report = compare_with_shuffles(posts, trials=4)

        self.assertEqual(report["posts_in_shufflable_blocks"], 0)
        candidate, = report["candidates"]
        self.assertEqual(candidate["shuffles_with_an_equal_or_stronger_pair"], 4)
        self.assertFalse(candidate["unusual_under_shuffle_baseline"])

    def test_publisher_control_shuffles_only_within_the_same_publisher_mix(self):
        posts = _archive([("a", 0, "one"), ("b", 0, "two"), ("a", 0, "three"), ("b", 0, "four"),
                          ("c", 0, "elsewhere"), ("d", 0, "elsewhere")])
        posts[-2] = replace(posts[-2], urls=("https://other.example/archive", *posts[-2].urls))
        posts[-1] = replace(posts[-1], urls=("https://independent.example/archive",))
        ordinary = compare_with_shuffles(posts, trials=8)
        matched = compare_with_shuffles(posts, trials=8, match_publishers=True)
        self.assertEqual(ordinary["posts_in_shufflable_blocks"], 6)
        self.assertEqual(matched["posts_in_shufflable_blocks"], 4)
        candidate, = matched["candidates"]
        self.assertEqual(candidate["shuffles_with_an_equal_or_stronger_pair"], 8)
        self.assertEqual(candidate["same_pair_score_ties"], 8)

    def test_temporal_score_uses_one_closest_gap_per_article_and_downweights_popular_articles(self):
        posts = _archive([("a", 0, "one"), ("a", 0, "one"), ("b", 0, "one"), ("c", 0, "one"),
                          ("a", 0, "two"), ("b", 0, "two")])
        candidate, = rank_temporal_pairs(posts, decay_seconds=10)
        self.assertEqual((candidate.pair, candidate.shared_articles), (("a", "b"), 2))
        self.assertAlmostEqual(candidate.score, exp(-1 / 10) / 2 + exp(-1 / 10))

    def test_temporal_calibration_compares_against_the_shuffled_maximum(self):
        posts = _archive([("a", 0, "one"), ("b", 1, "one"), ("a", 2, "two"), ("b", 3, "two")])
        report = compare_temporal_sharing(posts, decay_seconds=86400, trials=5, match_publishers=True)
        candidate, = report["candidates"]
        self.assertEqual(candidate["shuffles_with_an_equal_or_stronger_pair"], 5)
        self.assertEqual(candidate["empirical_p_against_shuffled_maximum"], 1)

    def test_offline_evaluation_selects_settings_without_the_test_cases(self):
        development, holdout = _scenarios()
        report = _temporal_report(development, holdout, None)
        without_holdout = _temporal_report(development, [], None)

        for field in ("decay_seconds", "score_cutoff"):
            self.assertEqual(report[field], without_holdout[field])
        self.assertEqual(report["evaluation_horizon"], "end_of_scenario")
        self.assertNotIn("median_seconds_to_first_group_alert", report["holdout"])

    def test_lead_loader_supports_legacy_counts_and_checks_matched_coverage(self):
        posts = _archive([("a", 0, "0001"), ("a", 0, "0002"), ("b", 0, "0003"), ("b", 0, "0004")])
        posts = [replace(post, urls=(post.urls[0].replace("example.org/", "story.example/archive/"),)) for post in posts]
        data = {"pair": ["a", "b"], "articles": [["0001", "0002"], ["0003", "0004"]], "comparisons": 1, "trials": 199}
        with TemporaryDirectory() as directory:
            path = Path(directory) / "replay.lead.json"
            path.write_text(json.dumps(data), encoding="utf-8")
            legacy = ArchiveLead.load(path, posts)
            self.assertEqual(legacy.subreddit_day.equal_or_stronger, 1)
            self.assertIsNone(legacy.publisher_matched)

            data["publisher_matched"] = {"equal_or_stronger": 199, "trials": 199, "shufflable_posts": 5}
            path.write_text(json.dumps(data), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "invalid shuffle coverage"):
                ArchiveLead.load(path, posts)
