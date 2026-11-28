import unittest
from datetime import datetime, timedelta, timezone

from src.calibrate_coordination import compare_with_shuffles, rank_pairs
from src.stream import Post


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
