"""Find account pairs with repeated near-synchronous link sharing."""

import argparse
import json
from collections import defaultdict, deque
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Literal
from urllib.parse import parse_qsl, urlencode, urlsplit

from .stream import Post, load_posts, replay


Pair = tuple[str, str]


@dataclass(frozen=True)
class Match:
    first: Post
    second: Post
    urls: tuple[str, ...]


def normalize_url(url: str) -> str | None:
    """Return a common story key for ordinary URL and tracking variants."""
    try:
        parsed = urlsplit(url)
        host = parsed.hostname
        port = parsed.port
    except ValueError:
        return None
    if parsed.scheme not in {"http", "https"} or not host:
        return None

    host = host.removeprefix("www.")
    if ":" in host:
        host = f"[{host}]"
    if port is not None and port != (443 if parsed.scheme == "https" else 80):
        host += f":{port}"
    query = urlencode(sorted(
        (key, value) for key, value in parse_qsl(parsed.query, keep_blank_values=True)
        if not key.lower().startswith("utm_") and key.lower() not in {"fbclid", "gclid"}
    ))
    path = parsed.path.rstrip("/")
    return f"{host}{path}?{query}" if query else f"{host}{path}"


class CoordinationDetector:
    """Update a graph from timestamp-ordered posts without looking ahead.

    A match stays in the graph window until `window_seconds` after its
    second post. The timing baseline requires one match. The link detector
    requires matches spanning at least `min_shared_links` distinct URLs.
    """

    def __init__(
        self,
        *,
        mode: Literal["links", "timing"] = "links",
        gap_seconds: int = 5,
        window_seconds: int = 60,
        min_shared_links: int = 2,
    ) -> None:
        if mode not in {"links", "timing"}:
            raise ValueError("mode must be 'links' or 'timing'")
        if gap_seconds <= 0 or window_seconds <= 0 or min_shared_links < 1:
            raise ValueError("gap and window must be positive, and min_shared_links must be at least one")
        self.mode = mode
        self.gap = timedelta(seconds=gap_seconds)
        self.window = timedelta(seconds=window_seconds)
        self.min_shared_links = min_shared_links
        self._last_timestamp: datetime | None = None
        self._recent: deque[tuple[Post, set[str]]] = deque()
        self._matches: dict[Pair, deque[Match]] = defaultdict(deque)

    def update(self, post: Post) -> dict[Pair, tuple[Match, ...]]:
        """Process one post and return the current edges with their evidence."""
        now = post.timestamp
        if self._last_timestamp is not None and now < self._last_timestamp:
            raise ValueError("posts must be processed in timestamp order")
        self._last_timestamp = now

        while self._recent and now - self._recent[0][0].timestamp > self.gap:
            self._recent.popleft()

        urls = set()
        if self.mode == "links":
            urls = {key for url in post.urls if (key := normalize_url(url)) is not None}

        for previous, previous_urls in self._recent:
            if previous.author_id == post.author_id:
                continue
            shared = urls & previous_urls
            if self.mode == "links" and not shared:
                continue
            a, b = sorted((previous.author_id, post.author_id))
            self._matches[a, b].append(Match(previous, post, tuple(sorted(shared))))
        if self.mode == "timing" or urls:
            self._recent.append((post, urls))

        edges = {}
        for pair in list(self._matches):
            matches = self._matches[pair]
            while matches and now - matches[0].second.timestamp > self.window:
                matches.popleft()
            if not matches:
                del self._matches[pair]
            elif self.mode == "timing" or len({url for match in matches for url in match.urls}) >= self.min_shared_links:
                edges[pair] = tuple(matches)
        return edges


def connected_groups(edges: Iterable[Pair]) -> list[list[str]]:
    neighbors: dict[str, set[str]] = defaultdict(set)
    for a, b in edges:
        neighbors[a].add(b)
        neighbors[b].add(a)

    visited = set()
    groups = []
    for account in sorted(neighbors):
        if account in visited:
            continue
        stack = [account]
        visited.add(account)
        group = []
        while stack:
            member = stack.pop()
            group.append(member)
            fresh = neighbors[member] - visited
            visited.update(fresh)
            stack.extend(fresh)
        groups.append(sorted(group))
    return groups


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("fixture", help="replay JSONL file")
    parser.add_argument("--mode", choices=("links", "timing"), default="links")
    parser.add_argument("--gap-seconds", type=int, default=5)
    parser.add_argument("--window-seconds", type=int, default=60)
    parser.add_argument("--min-shared-links", type=int, default=2)
    args = parser.parse_args()

    try:
        detector = CoordinationDetector(
            mode=args.mode,
            gap_seconds=args.gap_seconds,
            window_seconds=args.window_seconds,
            min_shared_links=args.min_shared_links,
        )
        active: set[Pair] = set()
        for post in replay(load_posts(args.fixture)):
            edges = detector.update(post)
            new_edges = edges.keys() - active
            active = set(edges)
            if not new_edges:
                continue
            groups = connected_groups(edges)
            for pair in sorted(new_edges):
                print(json.dumps({
                    "timestamp": post.timestamp.isoformat(),
                    "pair": pair,
                    "groups": groups,
                    "matches": [
                        {
                            "post_ids": [match.first.post_id, match.second.post_id],
                            "timestamps": [match.first.timestamp.isoformat(), match.second.timestamp.isoformat()],
                            "urls": match.urls,
                        }
                        for match in edges[pair]
                    ],
                }))
    except (OSError, ValueError, OverflowError) as error:
        parser.exit(1, f"{parser.prog}: {error}\n")


if __name__ == "__main__":
    main()
