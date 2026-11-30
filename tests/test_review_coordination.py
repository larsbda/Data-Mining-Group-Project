import unittest
from datetime import datetime, timedelta, timezone

from src.review_coordination import Evidence, ReviewConfig, _independent_text_matches, review
from src.stream import Post


def _posts(events: list[tuple[str, int, str, str]]) -> list[Post]:
    start = datetime(2020, 1, 1, tzinfo=timezone.utc)
    return [
        Post(str(index), author, start + timedelta(days=day), "test", text,
             (f"https://example.org/{link}",) if link else ())
        for index, (author, day, link, text) in enumerate(events)
    ]


class HistoricalReviewTests(unittest.TestCase):
    def test_rapid_link_review_requires_four_posts_and_short_gaps(self):
        config = ReviewConfig(rapid_link_hours=24)
        events = [("a", 0, "one", ""), ("b", 1, "one", ""), ("a", 5, "two", ""), ("b", 6, "two", "")]
        self.assertEqual(len(review(_posts(events), config)), 1)
        self.assertEqual(review(_posts([*events[:-1], ("b", 7, "two", "")]), config), [])

        a, b = _posts([("a", 0, "", ""), ("b", 0, "", "")])
        links = ("https://example.org/one", "https://example.org/two")
        two_posts = [Post(p.post_id, p.author_id, p.timestamp, p.subreddit, p.text, links) for p in (a, b)]
        self.assertEqual(review(two_posts, config), [])

    def test_distinct_rare_links_need_one_shared_window(self):
        events = [("a", 0, "one", ""), ("b", 1, "one", ""), ("a", 5, "two", ""), ("b", 13, "two", "")]
        candidate, = review(_posts(events))

        self.assertEqual(candidate.pair, ("a", "b"))
        self.assertEqual(candidate.links, ("example.org/one", "example.org/two"))
        events[-1] = ("b", 15, "two", "")
        self.assertEqual(review(_posts(events)), [])

    def test_popular_links_are_excluded(self):
        events = [(author, 0, link, "") for author in "abcdef" for link in ("one", "two")]
        self.assertEqual(review(_posts(events)), [])

    def test_two_independent_near_duplicate_titles_can_surface_a_pair(self):
        events = [
            ("a", 0, "", "The small museum opens a new landmark exhibition next Saturday"),
            ("b", 1, "", "The small museum opens a new landmark exhibition next Sunday"),
            ("a", 2, "", "The council approved repairs for the old stone bridge"),
            ("b", 3, "", "The council approved repairs for the old stone bridge"),
        ]
        candidate, = review(_posts(events))

        self.assertEqual(candidate.links, ())
        self.assertEqual(candidate.text_matches, 2)
        self.assertEqual(review(_posts(events), ReviewConfig(use_text=False)), [])

    def test_independent_text_count_can_reassign_an_earlier_match(self):
        a1, a2, b1, b2 = _posts([("a", 0, "", ""), ("a", 1, "", ""), ("b", 2, "", ""), ("b", 3, "", "")])
        evidence = (Evidence(a1, b1, (), 1.0), Evidence(a1, b2, (), 1.0), Evidence(a2, b1, (), 1.0))

        self.assertEqual(_independent_text_matches(("a", "b"), evidence), 2)

    def test_a_single_cross_post_with_the_same_title_is_insufficient(self):
        title = "The small museum opens a new exhibition next Saturday"
        self.assertEqual(review(_posts([("a", 0, "one", title), ("b", 1, "one", title)])), [])

    def test_rare_link_and_separate_text_match_can_surface_a_pair(self):
        title = "The council approved repairs for the old stone bridge"
        events = [("a", 0, "one", ""), ("b", 1, "one", ""), ("a", 3, "", title), ("b", 4, "", title)]
        candidate, = review(_posts(events))

        self.assertEqual(candidate.links, ("example.org/one",))
        self.assertEqual(candidate.text_matches, 1)
