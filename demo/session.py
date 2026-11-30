"""Detector state for one showcase replay."""

from collections import Counter, defaultdict, deque
from collections.abc import Iterator, KeysView
from dataclasses import dataclass, field

from src.coordination import CoordinationDetector, Match, Pair
from src.privacy import PrivacyScan, scan
from src.stream import Post, replay

from .story_network import StoryNetwork


@dataclass(frozen=True)
class ReplayFrame:
    post: Post
    privacy: PrivacyScan
    edges: dict[Pair, tuple[Match, ...]]


@dataclass
class ReplayClock:
    """Map wall time to replay time from the last displayed position."""

    speed: int
    duration_seconds: float
    elapsed_seconds: float = field(default=0.0, init=False)
    _wall_start: float | None = field(default=None, init=False)
    _replay_start: float = field(default=0.0, init=False)

    @property
    def running(self) -> bool:
        return self._wall_start is not None

    def resume(self, now: float) -> None:
        self._wall_start = now
        self._replay_start = self.elapsed_seconds

    def pause(self) -> None:
        self._wall_start = None

    def target(self, now: float) -> float:
        if self._wall_start is None:
            return self.elapsed_seconds
        return min(self.duration_seconds, self._replay_start + (now - self._wall_start) * self.speed)

    def skip_idle_gap(self, now: float, *, last_post: float, next_post: float, max_wait: float) -> float:
        """Jump to the next post once the empty stretch has used its wall-time budget."""
        current = self.target(now)
        wait_until = last_post + max_wait * self.speed
        if not self.running or current < wait_until or current >= next_post:
            return 0.0
        self.elapsed_seconds = next_post
        self.resume(now)
        return next_post - current


class ReplaySession:
    """Advance both detectors using event time, independently of playback speed."""

    def __init__(self, posts: list[Post]) -> None:
        self.posts = tuple(replay(posts))
        self.position = 0
        self.coordination = CoordinationDetector()
        self.link_pairs: set[Pair] = set()
        self.stories = StoryNetwork()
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
    def duration_seconds(self) -> float:
        return (self.posts[-1].timestamp - self.posts[0].timestamp).total_seconds() if self.posts else 0.0

    @property
    def elapsed_seconds(self) -> float:
        return (self.posts[self.position - 1].timestamp - self.posts[0].timestamp).total_seconds() if self.position else 0.0

    @property
    def next_offset_seconds(self) -> float | None:
        post = self.next_post
        return None if post is None else (post.timestamp - self.posts[0].timestamp).total_seconds()

    def advance_until(self, elapsed_seconds: float) -> Iterator[ReplayFrame]:
        """Consume due posts in order, leaving later posts in the replay."""
        while (offset := self.next_offset_seconds) is not None and offset <= elapsed_seconds:
            frame = self.advance()
            if frame is None:
                break
            yield frame

    def advance(self) -> ReplayFrame | None:
        if self.finished:
            return None
        post = self.posts[self.position]
        self.position += 1
        edges = self.coordination.update(post)
        privacy = scan(post.text)
        self.link_pairs.update(edges)
        self.stories.add(post)
        self.communities_by_author[post.author_id].add(post.subreddit)
        self.community_post_counts[post.author_id][post.subreddit] += 1
        self.recent_authors.appendleft(post.author_id)
        return ReplayFrame(post, privacy, edges)
