"""Detector state for one showcase replay."""

from collections import Counter, defaultdict, deque
from collections.abc import KeysView
from dataclasses import dataclass

from src.coordination import CoordinationDetector, Match, Pair
from src.privacy import PrivacyScan, scan
from src.stream import Post, replay

from .story_network import StoryNetwork


@dataclass(frozen=True)
class ReplayFrame:
    post: Post
    privacy: PrivacyScan
    edges: dict[Pair, tuple[Match, ...]]


class ReplaySession:
    """Advance both detectors using event time, independently of playback speed."""

    def __init__(self, posts: list[Post]) -> None:
        self.posts = tuple(replay(posts))
        self.position = 0
        self.timing = CoordinationDetector(mode="timing")
        self.coordination = CoordinationDetector()
        self.timing_pairs: set[Pair] = set()
        self.link_pairs: set[Pair] = set()
        self.stories = StoryNetwork()
        self.disclosures = 0
        self.communities_by_author: dict[str, set[str]] = defaultdict(set)
        self.community_post_counts: dict[str, Counter[str]] = defaultdict(Counter)
        self.recent_authors: deque[str] = deque(maxlen=20)

    @property
    def authors_seen(self) -> KeysView[str]:
        return self.communities_by_author.keys()

    @property
    def finished(self) -> bool:
        return self.position == len(self.posts)

    @property
    def next_post(self) -> Post | None:
        return None if self.finished else self.posts[self.position]

    @property
    def elapsed_seconds(self) -> int:
        if not self.position:
            return 0
        return int((self.posts[self.position - 1].timestamp - self.posts[0].timestamp).total_seconds())

    def next_delay(self, speed: float) -> float:
        if self.position == 0 or self.finished:
            return 0
        gap = self.posts[self.position].timestamp - self.posts[self.position - 1].timestamp
        return gap.total_seconds() / speed

    def advance(self) -> ReplayFrame | None:
        if self.finished:
            return None
        post = self.posts[self.position]
        self.position += 1
        edges = self.coordination.update(post)
        privacy = scan(post.text)
        self.timing_pairs.update(self.timing.update(post))
        self.link_pairs.update(edges)
        self.stories.add(post)
        self.disclosures += len(privacy.alerts)
        self.communities_by_author[post.author_id].add(post.subreddit)
        self.community_post_counts[post.author_id][post.subreddit] += 1
        self.recent_authors.appendleft(post.author_id)
        return ReplayFrame(post, privacy, edges)
