"""Convert saved Arctic Shift responses and ID-keyed Reddit archives to replay JSONL."""

import argparse
import json
import re
import sys
import tempfile
from collections.abc import Iterable
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit

from .stream import Post


_UNAVAILABLE = {"", "[deleted]", "[removed]"}
_TEXT_URL = re.compile(r"https?://[^\s<>\[\]\"`]+", re.IGNORECASE)


def _text(value: object) -> str:
    if not isinstance(value, str) or value.strip().lower() in _UNAVAILABLE:
        return ""
    return value.strip()


def _shared_urls(text: str, destination: str, submission_id: str) -> tuple[str, ...]:
    urls = []
    for match in _TEXT_URL.finditer(text):
        url = match.group().rstrip(".,;!?")
        while url.endswith(")") and url.count(")") > url.count("("):
            url = url[:-1].rstrip(".,;!?")
        urls.append(url)
    if destination:
        try:
            parsed = urlsplit(destination)
            host = parsed.hostname or ""
        except ValueError:
            host = ""
        if host and parsed.scheme in {"http", "https"}:
            path = parsed.path.lower().strip("/")
            is_reddit = host == "reddit.com" or host.endswith(".reddit.com")
            points_to_self = (
                is_reddit and f"/comments/{submission_id}/" in f"/{path}/"
            ) or (host == "redd.it" and path == submission_id)
            if not points_to_self:
                urls.append(destination)
    return tuple(dict.fromkeys(urls))


def _read_search_response(path: Path) -> list:
    response = json.loads(path.read_text(encoding="utf-8-sig"))
    if isinstance(response, dict):
        if isinstance(response.get("data"), list):
            return response["data"]
        if response and all(isinstance(row, dict) and row.get("id") == key for key, row in response.items()):
            # The Dataverse archive includes records with unavailable communities.
            return [row for row in response.values() if _text(row.get("subreddit"))]
    raise ValueError(f"{path}: expected a data array or Reddit records keyed by ID")


def convert(posts_path: Path | None, comments_path: Path | None) -> list[Post]:
    """Normalize a batch, sharing one author alias map across both sources."""
    sources = ((path, prefix) for path, prefix in ((posts_path, "t3_"), (comments_path, "t1_")) if path is not None)
    return _convert_sources(sources)


def _convert_sources(sources: Iterable[tuple[Path, str]]) -> list[Post]:
    aliases: dict[str, str] = {}
    posts: dict[str, Post] = {}
    for path, prefix in sources:
        for index, row in enumerate(_read_search_response(path), start=1):
            if not isinstance(row, dict):
                raise ValueError(f"{path}: data row {index} must be an object")
            author = _text(row.get("author")).lower()
            if not author:
                continue

            source_id = _text(row.get("id")).lower().removeprefix(prefix)
            subreddit = _text(row.get("subreddit"))
            created = row.get("created_utc")
            if not re.fullmatch(r"[a-z0-9]+", source_id) or not subreddit or type(created) is not int:
                raise ValueError(f"{path}: data row {index} needs an id, subreddit, and integer created_utc")
            try:
                timestamp = datetime.fromtimestamp(created, tz=timezone.utc)
            except (ValueError, OSError, OverflowError) as error:
                raise ValueError(f"{path}: invalid created_utc in data row {index}") from error

            post_id = prefix + source_id
            if post_id in posts:
                continue
            if prefix == "t3_":
                parts = (_text(row.get("title")), _text(row.get("selftext")))
                text = "\n\n".join(part for part in parts if part)
                destination = _text(row.get("url"))
            else:
                text = _text(row.get("body"))
                destination = ""

            author_id = aliases.setdefault(author, f"author_{len(aliases) + 1:04d}")
            posts[post_id] = Post(
                post_id, author_id, timestamp, subreddit, text,
                _shared_urls(text, destination, source_id),
            )
    return sorted(posts.values(), key=lambda post: (post.timestamp, post.post_id))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--posts", type=Path, action="append", default=[], help="saved submissions JSON (repeatable)")
    parser.add_argument("--comments", type=Path, action="append", default=[], help="saved comments JSON (repeatable)")
    parser.add_argument("--output", type=Path, required=True, help="destination JSONL file")
    args = parser.parse_args()
    sources = [path.resolve() for path in (*args.posts, *args.comments)]
    if not sources:
        parser.error("provide --posts, --comments, or both")
    if args.output.resolve() in sources:
        parser.error("--output must differ from the input files")

    temporary_path = None
    try:
        posts = _convert_sources([(path, "t3_") for path in args.posts] + [(path, "t1_") for path in args.comments])
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=args.output.parent, delete=False
        ) as temporary:
            temporary_path = Path(temporary.name)
            for post in posts:
                temporary.write(post.to_json() + "\n")
        temporary_path.replace(args.output)
    except (OSError, ValueError) as error:
        parser.exit(1, f"{parser.prog}: {error}\n")
    finally:
        if temporary_path is not None:
            temporary_path.unlink(missing_ok=True)
    print(f"Wrote {len(posts)} replay events to {args.output}", file=sys.stderr)


if __name__ == "__main__":
    main()
