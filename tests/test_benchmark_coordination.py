import unittest
from datetime import datetime, timedelta, timezone

from src.benchmark_coordination import benchmark
from src.stream import Post


class CoordinationBenchmarkTests(unittest.TestCase):
    def test_mixed_import_uses_post_ids_to_recover_cohort_membership(self):
        start = datetime(2020, 1, 1, tzinfo=timezone.utc)
        mixed = []
        for index, (author, offset, story) in enumerate([
            ("new-a", 0, "first"), ("new-b", 1, "first"), ("background", 2, "first"),
            ("new-a", 20, "second"), ("new-b", 21, "second"), ("background", 22, "second"),
        ]):
            mixed.append(Post(str(index), author, start + timedelta(seconds=offset), "test", "",
                              (f"https://example.org/{story}",)))
        cohort = [
            Post(post.post_id, f"old-{post.author_id}", post.timestamp, post.subreddit, post.text, post.urls)
            for post in mixed if post.author_id != "background"
        ]

        result = benchmark(cohort, mixed)

        self.assertEqual(result["observed_cohort_accounts"], 2)
        self.assertEqual(result["observed_background_accounts"], 1)
        self.assertEqual(result["flagged_pairs_with_two_cohort_accounts"], 1)
        self.assertEqual(result["flagged_pairs_with_one_cohort_account"], 2)

    def test_mixed_replay_must_include_all_cohort_posts(self):
        post = Post("source", "account", datetime(2020, 1, 1, tzinfo=timezone.utc), "test", "", ())

        with self.assertRaisesRegex(ValueError, "every cohort post ID"):
            benchmark([post], [])
