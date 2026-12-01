"""Incremental shared-URL structure for the showcase graph."""

from collections import Counter, defaultdict
from itertools import combinations

from src.coordination import Pair, connected_groups, normalize_url
from src.stream import Post


class StoryNetwork:
    def __init__(self) -> None:
        self.pair_posts: dict[Pair, dict[str, tuple[Post, Post]]] = defaultdict(dict)
        self.community_overlap: Counter[Pair] = Counter()
        self.community_story_counts: Counter[str] = Counter()
        self._first_author: dict[str, str] = {}
        self._last_by_story: dict[str, dict[str, Post]] = defaultdict(dict)
        self._communities: dict[str, set[str]] = defaultdict(set)

    def add(self, post: Post) -> None:
        for url in post.urls:
            story = normalize_url(url)
            if story is None:
                continue
            first = self._first_author.setdefault(story, post.author_id)
            last = self._last_by_story[story]
            # Historical edges connect each later account to the story's first observed account.
            neighbors = last if post.author_id == first else {first: last[first]}
            for author, earlier in neighbors.items():
                if author == post.author_id:
                    continue
                a, b = sorted((author, post.author_id))
                observed = self.pair_posts[a, b].get(story)
                if observed is None or post.timestamp - earlier.timestamp < observed[1].timestamp - observed[0].timestamp:
                    self.pair_posts[a, b][story] = (earlier, post)
            last[post.author_id] = post
            visited = self._communities[story]
            if post.subreddit not in visited:
                self.community_story_counts[post.subreddit] += 1
                for other in visited:
                    a, b = sorted((other, post.subreddit))
                    self.community_overlap[a, b] += 1
                visited.add(post.subreddit)

    def sharing_counts(self) -> tuple[int, int]:
        """Count URLs shared by multiple accounts and pairs sharing at least two URLs."""
        stories = [authors for authors in self._last_by_story.values() if len(authors) > 1]
        shared_story_counts = Counter(author for authors in stories for author in authors)
        pair_counts = Counter(pair for authors in stories
                              for pair in combinations(sorted(a for a in authors if shared_story_counts[a] > 1), 2))
        return len(stories), sum(count > 1 for count in pair_counts.values())

    def best_repeat_edge(self) -> Pair | None:
        """Select a drawn edge with the most shared URLs, breaking ties by posting gaps."""
        pairs = (pair for pair, links in self.pair_posts.items() if len(links) >= 2)

        def rank(pair: Pair) -> tuple[int, float, Pair]:
            links = self.pair_posts[pair]
            total_gap = sum((later.timestamp - earlier.timestamp).total_seconds() for earlier, later in links.values())
            return -len(links), total_gap, pair

        return min(pairs, key=rank, default=None)

    def multi_story_groups(self) -> list[list[str]]:
        """Group accounts linked by shared URLs, excluding single-story components."""
        groups = connected_groups(self.pair_posts)
        group_by_author = {author: index for index, group in enumerate(groups) for author in group}
        stories: dict[int, set[str]] = defaultdict(set)
        for (first, _), links in self.pair_posts.items():
            stories[group_by_author[first]].update(links)
        return [group for index, group in enumerate(groups) if len(stories[index]) >= 2]
