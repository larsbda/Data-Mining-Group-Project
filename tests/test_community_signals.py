import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from src.community_signals import Comment, load_comments, rare_domain_sharing, repeated_co_comments
from src.mobilization import ThreadActivity, activity
from src.stream import Post


START = datetime(2020, 1, 1, tzinfo=timezone.utc)


class CommunitySignalsTests(unittest.TestCase):
    def test_co_commenting_requires_two_threads_and_two_accounts(self):
        comments = [
            Comment(str(index), author, thread, "target", START + timedelta(seconds=offset))
            for index, (author, thread, offset) in enumerate([
                ("a", "one", 0), ("a", "one", 3), ("b", "one", 7), ("c", "one", 8),
                ("b", "two", 20), ("a", "two", 24), ("c", "two", 400),
            ])
        ]
        self.assertEqual(set(repeated_co_comments(comments)), {("a", "b")})
        self.assertEqual([match.gap_seconds for match in repeated_co_comments(comments)["a", "b"]], [4, 4])

    def test_domain_match_requires_distinct_article_sets_in_one_window(self):
        posts = [
            Post(str(index), author, START + timedelta(days=day), "test", "", (f"https://example.org/{story}",))
            for index, (author, day, story) in enumerate([
                ("a", 0, "one"), ("a", 1, "two"), ("b", 2, "one"), ("b", 3, "two"),
                ("b", 4, "three"), ("a", 5, "four"),
            ])
        ]
        self.assertEqual(rare_domain_sharing(posts[:4]), [])
        self.assertEqual(rare_domain_sharing(posts, window_days=1), [])
        match, = rare_domain_sharing(posts)
        self.assertEqual(match.accounts, ("a", "b"))
        self.assertEqual(match.host, "example.org")
        self.assertEqual(tuple(map(len, match.articles_by_account)), (3, 3))

    def test_activity_aligns_by_time_since_thread_creation_and_selects_on_before_counts(self):
        offsets = [("linked", -1, "outside"), ("linked", 0, "member"), ("linked", 5, "member"),
                   ("close", 58, "member"), ("close", 61, "outside"), ("other", 64, "outside")]
        comments = [Comment(str(index), author, thread, "target", START + timedelta(minutes=offset))
                    for index, (thread, offset, author) in enumerate(offsets)]
        later = START + timedelta(hours=1)
        result = activity(comments, START, "source", "target", "linked", ["close", "other"], {"member"},
                          interval_minutes=10, bins_each_side=1, comparison_anchors={"close": later, "other": later})
        self.assertEqual(result.linked_members, [0, 2])
        self.assertEqual(result.comparison_members, [1, 0])
        self.assertEqual(result.comparison_identified, [1, 1])
        self.assertTrue(result.age_aligned)

    def test_comment_tree_includes_nested_replies_and_deduplicates_search_rows(self):
        base = {"author": "Known", "created_utc": 1000, "link_id": "t3_test", "subreddit": "TARGET"}
        reply = {**base, "id": "reply"}
        subtree = [{"kind": "t1", "data": reply}, {"kind": "more", "data": {}}]
        parent = {**base, "id": "parent", "replies": {"data": {"children": subtree}}}
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "comments.json"
            path.write_text(json.dumps({"data": [{"kind": "t1", "data": parent}, reply]}), encoding="utf-8")
            comments = load_comments([path])
        self.assertEqual([comment.comment_id for comment in comments], ["parent", "reply"])
        self.assertEqual({comment.author for comment in comments}, {"known"})

    def test_activity_rejects_inconsistent_exported_bins(self):
        with self.assertRaisesRegex(ValueError, "equal, nonempty"):
            ThreadActivity("source", "target", 30, [1], [1, 0], [2, 0], [2, 0], 1)
        with self.assertRaisesRegex(ValueError, "exceed total"):
            ThreadActivity("source", "target", 30, [3, 0], [1, 0], [2, 0], [2, 0], 1)
