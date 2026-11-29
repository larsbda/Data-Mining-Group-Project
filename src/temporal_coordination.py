"""Rank archived account pairs by repeated, time-weighted link sharing."""

from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime
from math import exp, fsum, isfinite

from .coordination import Pair, normalize_url
from .stream import Post, replay


@dataclass(frozen=True)
class TemporalPair:
    pair: Pair
    shared_articles: int
    score: float


def rank_temporal_pairs(posts: list[Post], *, decay_seconds: float) -> list[TemporalPair]:
    """Score each distinct article once using the closest gap and its author count."""
    if not isfinite(decay_seconds) or decay_seconds <= 0:
        raise ValueError("decay seconds must be finite and positive")

    articles: dict[str, list[tuple[datetime, str]]] = defaultdict(list)
    for post in replay(posts):
        for story in sorted({key for url in post.urls if (key := normalize_url(url)) is not None}):
            articles[story].append((post.timestamp, post.author_id))

    contributions: dict[Pair, list[float]] = defaultdict(list)
    for events in articles.values():
        latest: dict[str, datetime] = {}
        closest: dict[Pair, float] = {}
        for timestamp, author in events:
            for other, previous in latest.items():
                if other == author:
                    continue
                a, b = sorted((author, other))
                gap = (timestamp - previous).total_seconds()
                if (a, b) not in closest or gap < closest[a, b]:
                    closest[a, b] = gap
            latest[author] = timestamp

        for pair, gap in closest.items():
            contributions[pair].append(exp(-gap / decay_seconds) / (len(latest) - 1))

    ranked = [TemporalPair(pair, len(weights), fsum(weights)) for pair, weights in contributions.items() if len(weights) >= 2]
    return sorted(ranked, key=lambda item: (-item.score, item.pair))
