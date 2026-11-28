"""Incremental shared-URL structure for the showcase graph."""

from collections import Counter, defaultdict

from src.coordination import Pair, connected_groups, normalize_url
from src.stream import Post


class StoryNetwork:
    def __init__(self) -> None:
        self.pair_urls: dict[Pair, set[str]] = defaultdict(set)
        self.community_overlap: Counter[Pair] = Counter()
        self.community_story_counts: Counter[str] = Counter()
        self._first_author: dict[str, str] = {}
        self._communities: dict[str, set[str]] = defaultdict(set)

    def add(self, post: Post) -> None:
        for url in post.urls:
            story = normalize_url(url)
            if story is None:
                continue
            first = self._first_author.setdefault(story, post.author_id)
            if first != post.author_id:
                a, b = sorted((first, post.author_id))
                self.pair_urls[a, b].add(story)
            visited = self._communities[story]
            if post.subreddit not in visited:
                self.community_story_counts[post.subreddit] += 1
                for other in visited:
                    a, b = sorted((other, post.subreddit))
                    self.community_overlap[a, b] += 1
                visited.add(post.subreddit)

    def multi_story_groups(self) -> list[list[str]]:
        """Group accounts linked by shared URLs, excluding single-story components."""
        groups = connected_groups(self.pair_urls)
        group_by_author = {author: index for index, group in enumerate(groups) for author in group}
        stories: dict[int, set[str]] = defaultdict(set)
        for (first, _), links in self.pair_urls.items():
            stories[group_by_author[first]].update(links)
        return [group for index, group in enumerate(groups) if len(stories[index]) >= 2]
