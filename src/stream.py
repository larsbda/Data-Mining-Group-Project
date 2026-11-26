"""Replay Reddit posts in time order as a stream."""

import argparse
import json
import math
import time
from collections.abc import Iterable, Iterator
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path


@dataclass(frozen=True)
class Post:
    """One replay event with a timezone-aware timestamp in UTC."""

    post_id: str
    author_id: str
    timestamp: datetime
    subreddit: str
    text: str
    urls: tuple[str, ...]

    def to_json(self) -> str:
        record = asdict(self)
        record["timestamp"] = self.timestamp.isoformat()
        return json.dumps(record)


def _parse_post(record: object) -> Post:
    if not isinstance(record, dict):
        raise ValueError("expected a JSON object")

    fields = ("post_id", "author_id", "timestamp", "subreddit", "text")
    for field in fields:
        if not isinstance(record.get(field), str):
            raise ValueError(f"{field} must be a string")

    urls = record.get("urls")
    if not isinstance(urls, list) or any(not isinstance(url, str) for url in urls):
        raise ValueError("urls must be a list of strings")

    timestamp = datetime.fromisoformat(record["timestamp"].replace("Z", "+00:00"))
    if timestamp.utcoffset() is None:
        raise ValueError("timestamp must include a timezone offset")

    return Post(
        post_id=record["post_id"],
        author_id=record["author_id"],
        timestamp=timestamp.astimezone(timezone.utc),
        subreddit=record["subreddit"],
        text=record["text"],
        urls=tuple(urls),
    )


def load_posts(path: str | Path) -> list[Post]:
    """Read a local JSONL fixture. Ignore blank lines."""
    posts = []
    with Path(path).open(encoding="utf-8") as source:
        for line_number, line in enumerate(source, start=1):
            if not line.strip():
                continue
            try:
                posts.append(_parse_post(json.loads(line)))
            except (ValueError, OverflowError) as error:
                raise ValueError(f"{path}:{line_number}: {error}") from error
    return posts


def replay(posts: Iterable[Post], *, speed: float | None = None) -> Iterator[Post]:
    """Yield posts by event time, preserving input order for ties.

    By default, yield as fast as the caller consumes the posts. A positive
    speed scales the original gaps (e.g. 10.0 replays ten seconds in one second).
    """
    if speed is not None and (not math.isfinite(speed) or speed <= 0):
        raise ValueError("speed must be a finite, positive number")

    ordered = sorted(posts, key=lambda post: post.timestamp)
    if not ordered:
        return

    start_time = time.monotonic()
    first_timestamp = ordered[0].timestamp
    for post in ordered:
        if speed is not None:
            offset = (post.timestamp - first_timestamp).total_seconds() / speed
            remaining = offset - (time.monotonic() - start_time)
            if remaining > 0:
                time.sleep(remaining)
        yield post


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("fixture", type=Path, help="local JSONL file to replay")
    parser.add_argument("--speed", type=float, help="playback multiplier (default: no delay)")
    args = parser.parse_args()

    try:
        for post in replay(load_posts(args.fixture), speed=args.speed):
            print(post.to_json(), flush=True)
    except (OSError, ValueError) as error:
        parser.exit(1, f"{parser.prog}: {error}\n")


if __name__ == "__main__":
    main()
