import unittest
from datetime import datetime, timezone

from demo.story_network import StoryNetwork
from src.stream import Post


class StoryNetworkTests(unittest.TestCase):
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
        self.assertEqual(story_graph.pair_urls["a", "b"], {"example.org/first"})
        self.assertEqual(story_graph.community_overlap["news", "worldnews"], 1)
        self.assertEqual(story_graph.community_story_counts["worldnews"], 2)
