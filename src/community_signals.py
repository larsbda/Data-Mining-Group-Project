"""Review repeated co-commenting and uncommon domains in saved archives."""

import argparse
import json
from collections import Counter, defaultdict, deque
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta, timezone
from itertools import combinations
from pathlib import Path
from urllib.parse import urlsplit

from .coordination import Pair, normalize_url
from .stream import Post, load_posts, replay


@dataclass(frozen=True)
class Comment:
    comment_id: str
    author: str
    thread: str
    subreddit: str
    timestamp: datetime


@dataclass(frozen=True)
class ThreadMatch:
    thread: str
    gap_seconds: float


@dataclass(frozen=True)
class DomainMatch:
    accounts: Pair
    host: str
    articles_by_account: tuple[tuple[str, ...], tuple[str, ...]]
    window_end: str


def _comment_rows(rows: list) -> list[dict]:
    pending = list(reversed(rows))
    comments = []
    while pending:
        item = pending.pop()
        if item.get("kind") == "more":
            continue
        row = item["data"] if item.get("kind") == "t1" else item
        comments.append(row)
        replies = row.get("replies")
        if isinstance(replies, dict):
            pending.extend(reversed(replies["data"]["children"]))
    return comments


def load_comments(paths: list[Path]) -> list[Comment]:
    comments = {}
    for path in paths:
        response = json.loads(path.read_text(encoding="utf-8-sig"))
        if not isinstance(response, dict) or not isinstance(response.get("data"), list):
            raise ValueError(f"{path}: expected an Arctic Shift response with a data array")
        for row in _comment_rows(response["data"]):
            author = (row.get("author") or "").strip().casefold()
            if author in {"", "[deleted]", "[removed]"}:
                continue
            comment_id = row["id"].removeprefix("t1_")
            comments.setdefault(comment_id, Comment(
                comment_id, author, row["link_id"].removeprefix("t3_"), row["subreddit"].casefold(),
                datetime.fromtimestamp(row["created_utc"], timezone.utc),
            ))
    return sorted(comments.values(), key=lambda comment: (comment.timestamp, comment.comment_id))


def repeated_co_comments(comments: list[Comment], *, gap_seconds: int = 300) -> dict[Pair, tuple[ThreadMatch, ...]]:
    """Find pairs commenting close together on at least two different threads."""
    if gap_seconds <= 0:
        raise ValueError("comment gap must be positive")
    threads: dict[str, list[Comment]] = defaultdict(list)
    for comment in sorted(comments, key=lambda item: item.timestamp):
        threads[comment.thread].append(comment)

    evidence: dict[Pair, list[ThreadMatch]] = defaultdict(list)
    gap = timedelta(seconds=gap_seconds)
    for thread, events in threads.items():
        last_by_author: dict[str, datetime] = {}
        best_gap: dict[Pair, float] = {}
        for event in events:
            cutoff = event.timestamp - gap
            while last_by_author and next(iter(last_by_author.values())) < cutoff:
                del last_by_author[next(iter(last_by_author))]
            last_by_author.pop(event.author, None)
            for author, timestamp in last_by_author.items():
                a, b = sorted((author, event.author))
                seconds = (event.timestamp - timestamp).total_seconds()
                best_gap[a, b] = min(best_gap.get((a, b), seconds), seconds)
            last_by_author[event.author] = event.timestamp
        for pair, seconds in best_gap.items():
            evidence[pair].append(ThreadMatch(thread, seconds))
    return {
        pair: tuple(matches) for pair, matches in sorted(evidence.items(), key=lambda item: (-len(item[1]), item[0]))
        if len(matches) >= 2
    }


def external_story(url: str) -> tuple[str, str] | None:
    """Return an external article's publisher and normalized URL."""
    key = normalize_url(url)
    if key is None:
        return None
    parsed = urlsplit(f"https://{key}")
    host = parsed.hostname
    if host in {"reddit.com", "redd.it", "redditmedia.com"} or host is None:
        return None
    if host.endswith((".reddit.com", ".redd.it", ".redditmedia.com")):
        return None
    return (host, key) if parsed.path.strip("/") else None


def rare_domain_sharing(posts: list[Post], *, window_days: int = 14, max_authors: int = 5) -> list[DomainMatch]:
    """Find pairs repeatedly sharing different articles from the same uncommon host."""
    if window_days < 1 or max_authors < 2:
        raise ValueError("domain review needs a positive window and an author cap of at least two")
    window = timedelta(days=window_days)
    hosts: dict[str, list[tuple[datetime, str, str]]] = defaultdict(list)
    for post in replay(posts):
        for url in post.urls:
            story = external_story(url)
            if story is not None:
                host, key = story
                hosts[host].append((post.timestamp, post.author_id, key))

    matches = {}
    for host, events in hosts.items():
        if not 2 <= len({event[1] for event in events}) <= max_authors:
            continue
        active: dict[str, Counter] = defaultdict(Counter)
        recent: deque[tuple[datetime, str, str]] = deque()
        for now, author, key in events:
            while recent and recent[0][0] < now - window:
                _, previous_author, previous_key = recent.popleft()
                active[previous_author][previous_key] -= 1
                if not active[previous_author][previous_key]:
                    del active[previous_author][previous_key]
                if not active[previous_author]:
                    del active[previous_author]
            recent.append((now, author, key))
            active[author][key] += 1
            for a, b in combinations(sorted(active), 2):
                left, right = active[a].keys(), active[b].keys()
                if len(left) < 2 or len(right) < 2 or not (left - right and right - left):
                    continue
                pair = (a, b)
                identity = (pair, host)
                previous = matches.get(identity)
                if previous is None or len(left) + len(right) > sum(map(len, previous.articles_by_account)):
                    matches[identity] = DomainMatch(pair, host, (tuple(sorted(left)), tuple(sorted(right))), now.isoformat())
    return sorted(matches.values(), key=lambda match: (-sum(map(len, match.articles_by_account)), match.host, match.accounts))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--posts", type=Path, help="normalized replay JSONL for domain review")
    parser.add_argument("--comments", type=Path, action="append", default=[], help="saved Arctic Shift response (repeatable)")
    args = parser.parse_args()
    if not args.posts and not args.comments:
        parser.error("provide --posts or --comments")
    report = {}
    try:
        if args.posts:
            posts = load_posts(args.posts)
            candidates = [asdict(match) for match in rare_domain_sharing(posts)]
            report["domain_sharing"] = {"posts": len(posts), "candidates": candidates}
        if args.comments:
            comments = load_comments(args.comments)
            aliases = {author: f"Account {index:03}" for index, author in enumerate(sorted({c.author for c in comments}), 1)}
            candidates = [{"accounts": [aliases[author] for author in pair], "matches": [asdict(m) for m in matches]}
                          for pair, matches in repeated_co_comments(comments).items()]
            report["co_commenting"] = {"comments": len(comments), "threads": len({c.thread for c in comments}), "candidates": candidates}
    except (OSError, ValueError, KeyError, TypeError, OverflowError) as error:
        parser.exit(1, f"{parser.prog}: {error}\n")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
