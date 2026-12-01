import unittest
from datetime import datetime, timedelta, timezone

from demo.sharing_map import prepare_sharing_layout
from demo.story_network import StoryNetwork
from src.stream import Post


class StoryNetworkTests(unittest.TestCase):
    def test_precomputed_layout_keeps_the_final_group_and_account_community(self):
        events = [
            ("a", "news", "one"), ("b", "news", "one"),
            ("a", "tech", "two"), ("c", "tech", "two"),
            ("a", "tech", "three"),
            ("d", "news", "four"), ("e", "news", "four"),
        ]
        timestamp = datetime(2024, 7, 1, tzinfo=timezone.utc)
        posts = tuple(Post(str(i), account, timestamp, community, "", (f"https://example.org/{url}",))
                      for i, (account, community, url) in enumerate(events))

        layout = prepare_sharing_layout(posts)
        group, = layout.groups
        self.assertEqual(layout.community_by_account["a"], "tech")
        self.assertEqual(group.accounts, {"a", "b", "c"})
        self.assertEqual(group.pairs, {("a", "b"), ("a", "c")})
        self.assertIs(layout.group_by_account["b"], layout.group_by_account["c"])
        self.assertNotIn("d", layout.group_by_account)
        self.assertEqual(group.urls, 2)
        self.assertEqual(group.repeat_edges, 0)
        self.assertEqual(layout.background_accounts, {"a", "b", "c", "d", "e"})

    def test_best_repeat_edge_prefers_more_shared_urls_then_shorter_gaps(self):
        graph = StoryNetwork()
        time = datetime(2024, 7, 1, tzinfo=timezone.utc)
        events = [(a, f"{topic}-{index}", 20 * index + offset)
                  for topic, count, first, second, delay in (("slow", 3, "a", "b", 10),
                                                            ("fast", 3, "c", "d", 3),
                                                            ("fewer", 2, "e", "f", 1))
                  for index in range(count) for a, offset in ((first, 0), (second, delay))]
        for index, (author, story, offset) in enumerate(sorted(events, key=lambda event: event[2])):
            graph.add(Post(str(index), author, time + timedelta(seconds=offset), "news", "",
                           (f"https://example.org/{story}",)))
        self.assertEqual(graph.best_repeat_edge(), ("c", "d"))

    def test_sharing_counts_include_pairs_without_a_drawn_edge(self):
        graph = StoryNetwork()
        events = [("a", "one"), ("b", "one"), ("c", "one"), ("d", "two"), ("b", "two"), ("c", "two")]
        stamp = datetime(2024, 7, 1, tzinfo=timezone.utc)
        for index, (author, story) in enumerate(events):
            graph.add(Post(str(index), author, stamp, "news", "", (f"https://example.org/{story}",)))

        self.assertNotIn(("b", "c"), graph.pair_posts)
        self.assertEqual(graph.sharing_counts(), (2, 1))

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
