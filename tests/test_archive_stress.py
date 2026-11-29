import unittest
from datetime import datetime, timedelta, timezone

from src.archive_stress import build_stress_cases, score_stress_cases
from src.coordination import normalize_url
from src.evaluate import _predict_live
from src.stream import Post


def archive() -> list[Post]:
    start = datetime(2024, 7, 2, tzinfo=timezone.utc)
    events = [
        (0, "stress-a", "local-one"), (1, "d", "local-two"),
        (2, "a", "popular-one"), (3, "b", "popular-two"),
        (4, "c", "popular-one"), (5, "d", "popular-two"),
        (6, "c", ""), (7, "d", ""), (180, "a", ""), (210, "b", ""),
    ]
    return [Post(f"stress-post-{i}", author, start + timedelta(seconds=seconds), "test", "",
                 (f"https://example.org/{article}",) if article else ())
            for i, (seconds, author, article) in enumerate(events)]


class ArchiveStressTests(unittest.TestCase):
    def test_same_previously_observed_articles_and_anchor_across_profiles(self):
        posts = archive()
        cases = build_stress_cases(posts)
        self.assertEqual(len(cases), 6)
        self.assertEqual({case.planted[0].timestamp for case in cases}, {posts[4].timestamp})
        archive_ids = {post.post_id for post in posts}
        archive_authors = {post.author_id for post in posts}
        for case in cases:
            self.assertEqual(case.archive, posts)
            self.assertTrue(archive_authors.isdisjoint(case.planted_pair))
            self.assertTrue(archive_ids.isdisjoint(post.post_id for post in case.planted))
            self.assertLessEqual(case.planted[-1].timestamp, posts[-1].timestamp)
            previously_seen = {normalize_url(url) for post in posts if post.timestamp <= case.planted[0].timestamp
                               for url in post.urls}
            self.assertTrue({normalize_url(post.urls[0]) for post in case.planted} <= previously_seen)
        for popularity in ("one_archive_author", "multiple_archive_authors"):
            selected = [case for case in cases if case.popularity == popularity]
            articles = {tuple(normalize_url(post.urls[0]) for post in case.planted) for case in selected}
            self.assertEqual(len(articles), 1)
            self.assertEqual(len(set(next(iter(articles)))), 2)

    def test_two_link_rule_recovers_tight_pairs_in_both_popularity_groups(self):
        cases = build_stress_cases(archive())
        def predict(posts: list[Post]) -> dict:
            return _predict_live(posts, mode="links", gap_seconds=5, min_shared_links=2)

        report = score_stress_cases(cases, predict)
        self.assertEqual(report["trials"], 6)
        for row in report["cases_by_profile"]:
            self.assertEqual(row["planted_pairs_found"], int(row["timing_profile"] == "tight"))

    def test_archive_only_candidates_are_tracked_separately_from_mixed_pairs(self):
        case = build_stress_cases(archive())[0]

        def predict(posts: list[Post]) -> dict:
            if len(posts) == len(case.archive):
                return {("a", "b"): None}
            return {case.planted_pair: None, ("a", case.planted_pair[0]): None, ("c", "d"): None}

        report = score_stress_cases([case], predict)
        self.assertEqual(report["unlabeled_pairs_in_archive_controls"], 1)
        row, = report["cases_by_profile"]
        self.assertEqual((row["planted_pairs_found"], row["mixed_pairs"], row["new_archive_pairs"], row["lost_archive_pairs"]),
                         (1, 1, 1, 1))
