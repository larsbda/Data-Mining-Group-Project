import unittest
from datetime import datetime, timezone

from demo.story_network import StoryNetwork
from src.stream import Post


class StoryNetworkTests(unittest.TestCase):
    def test_showcase_gap_uses_the_closest_observed_posts(self):
        story_graph = StoryNetwork()
        for index, (author, minute) in enumerate((("a", 0), ("b", 10), ("a", 11), ("b", 25))):
            story_graph.add(Post(str(index), author, datetime(2024, 7, 1, 0, minute, tzinfo=timezone.utc), "news", "",
                                 ("https://example.org/first",)))
        earlier, later = story_graph.pair_posts["a", "b"]["example.org/first"]
        self.assertEqual((earlier.post_id, later.post_id), ("1", "2"))
        self.assertEqual((later.timestamp - earlier.timestamp).total_seconds(), 60)

    def test_repeated_urls_form_groups_without_counting_duplicate_posts(self):
        story_graph = StoryNetwork()
        events = [
            ("a", "news", "first"), ("b", "news", "first"), ("b", "worldnews", "first"),
            ("b", "worldnews", "second"), ("c", "technology", "second"),
            ("d", "technology", "third"), ("e", "technews", "third"),
        ]
        for index, (author, community, story) in enumerate(events):
            story_graph.add(Post(str(index), author, datetime(2024, 7, 1, tzinfo=timezone.utc), community, "",
                                 (f"https://example.org/{story}",)))

        self.assertEqual(story_graph.multi_story_groups(), [["a", "b", "c"]])
        self.assertEqual(set(story_graph.pair_posts["a", "b"]), {"example.org/first"})
        self.assertEqual(story_graph.community_overlap["news", "worldnews"], 1)
        self.assertEqual(story_graph.community_story_counts["worldnews"], 2)
