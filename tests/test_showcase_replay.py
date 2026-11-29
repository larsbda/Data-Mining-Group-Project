import json
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory

from demo.prepare_replay import DEMO_START, PLANTED, is_planted, prepare, save_original_urls
from demo.session import ReplaySession
from src.coordination import CoordinationDetector
from src.stream import Post


class ShowcaseReplayTests(unittest.TestCase):
    def test_single_link_baseline_flags_the_first_shared_story(self):
        single_link = CoordinationDetector(min_shared_links=1)
        repeated_links = CoordinationDetector()
        first = Post("one", "a", DEMO_START, "news", "", ("https://example.org/story",))
        second = Post("two", "b", DEMO_START + timedelta(seconds=1), "news", "",
                      ("https://www.example.org/story?utm_source=archive",))
        for detector in (single_link, repeated_links):
            self.assertEqual(detector.update(first), {})

        self.assertIn(("a", "b"), single_link.update(second))
        self.assertEqual(repeated_links.update(second), {})

    def test_archive_export_replaces_source_fields_and_preserves_link_equality(self):
        timestamp = datetime(2024, 5, 1, tzinfo=timezone.utc)
        first = Post("original-id", "real-user", timestamp, "original-community", "original text",
                     ("https://www.example.org/article?utm_source=one",))
        second = Post("other-id", "real-user", timestamp + timedelta(seconds=4), "other-community", "other text",
                      ("https://example.org/article",))

        archive = prepare([second, first], [])

        self.assertEqual(archive[0].timestamp, DEMO_START)
        self.assertEqual(archive[1].timestamp - archive[0].timestamp, timedelta(seconds=4))
        self.assertEqual(archive[0].author_id, archive[1].author_id)
        self.assertEqual(archive[0].urls, archive[1].urls)
        self.assertNotEqual(archive[0].subreddit, archive[1].subreddit)
        self.assertFalse(any("original" in post.to_json() or "real-user" in post.to_json() for post in archive))

    def test_original_url_lookup_keeps_each_posts_variants_separate(self):
        first_urls = ("https://www.example.org/story?utm_source=first", "https://example.org/story")
        second_urls = ("https://example.org/story?utm_source=second",)
        first = Post("one", "a", DEMO_START, "news", "", first_urls)
        second = Post("two", "b", DEMO_START + timedelta(seconds=1), "news", "", second_urls)
        prepared = prepare([second, first], [])

        with TemporaryDirectory() as directory:
            lookup = Path(directory) / "demo.urls.json"
            save_original_urls(lookup, [second, first], prepared)
            data = json.loads(lookup.read_text(encoding="utf-8"))

        self.assertEqual(prepared[0].urls, prepared[1].urls)
        self.assertEqual(data["posts"], {
            prepared[0].post_id: {"0001": list(first_urls)},
            prepared[1].post_id: {"0001": list(second_urls)},
        })

    def test_planted_privacy_survives_export_and_is_masked_by_session(self):
        archive = Post("source", "real-user", DEMO_START, "archive", "discard this", ())
        injected = Post("synthetic", "demo-user", DEMO_START, "synthetic", "My email is demo@example.org.", ())
        session = ReplaySession(prepare([archive], [injected]))

        session.advance()
        frame = session.advance()

        self.assertEqual(frame.post.subreddit, PLANTED)
        self.assertEqual(frame.privacy.redacted_text, "My email is [EMAIL REDACTED].")
        self.assertTrue(session.finished)

    def test_planted_posts_can_cross_communities_without_changing_account_identity(self):
        archive = [
            Post("a", "first", DEMO_START, "alpha", "hidden", ()),
            Post("b", "second", DEMO_START, "beta", "hidden", ()),
        ]
        injection = [
            Post("s1", "same", DEMO_START, "community-1", "generated", ()),
            Post("s2", "same", DEMO_START, "community-2", "generated", ()),
        ]
        session = ReplaySession(prepare(archive, injection, show_subreddits=True))
        planted = [post for post in session.posts if is_planted(post)]

        while not session.finished:
            session.advance()

        self.assertEqual(len({post.author_id for post in planted}), 1)
        self.assertEqual(session.communities_by_author[planted[0].author_id], {"r/alpha", "r/beta"})
