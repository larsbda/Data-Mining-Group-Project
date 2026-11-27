"""Build a showcase replay with generated previews and planted events."""

import argparse
from datetime import datetime, timedelta, timezone
from pathlib import Path

from src.coordination import normalize_url
from src.stream import Post, load_posts, replay


FIXTURES = Path(__file__).resolve().parent / "fixtures"
PLANTED = "Planted scenario"
DEMO_START = datetime(2000, 1, 1, tzinfo=timezone.utc)


def is_planted(post: Post) -> bool:
    return post.post_id.startswith("planted-")


def prepare(background: list[Post], injection: list[Post], *, show_subreddits: bool = False) -> list[Post]:
    """Use archive timing and link equality with generated display fields."""
    if not background:
        raise ValueError("background replay is empty")

    stories: dict[str, str] = {}
    accounts: dict[str, str] = {}
    communities: dict[str, str] = {}
    archive = list(replay(background))
    origin = archive[0].timestamp
    events = []
    for index, post in enumerate(archive, start=1):
        account = accounts.setdefault(post.author_id, f"Account {len(accounts) + 1:03d}")
        label = f"r/{post.subreddit}" if show_subreddits else f"Community {len(communities) + 1}"
        community = communities.setdefault(post.subreddit, label)
        keys = dict.fromkeys(key for url in post.urls if (key := normalize_url(url)) is not None)
        labels = [stories.setdefault(key, f"{len(stories) + 1:04d}") for key in keys]
        summary = f"Shared story {', '.join(labels)}" if labels else "Posted an update"
        events.append(Post(
            f"archive-{index}", account, DEMO_START + (post.timestamp - origin),
            community, f"{summary} in {community}",
            tuple(f"https://story.example/archive/{label}" for label in labels),
        ))

    planted = list(replay(injection))
    if planted:
        # Place the known events inside the archive replay, near its final quarter.
        start = events[len(events) * 3 // 4].timestamp + timedelta(seconds=1)
        lanes = dict(zip(("community-1", "community-2"), communities.values()))
        for post in planted:
            labels = tuple(f"https://story.example/planted/{url.rsplit('/', 1)[-1]}" for url in post.urls)
            events.append(Post(
                f"planted-{post.post_id}", f"{post.author_id.capitalize()} (plant)",
                start + (post.timestamp - planted[0].timestamp), lanes.get(post.subreddit, PLANTED), post.text, labels,
            ))
    return list(replay(events))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("background", type=Path, help="normalized archive replay JSONL")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--show-subreddits", action="store_true", help="use public subreddit names as community labels")
    parser.add_argument("--archive-only", action="store_true", help="omit the planted showcase events")
    args = parser.parse_args()
    if args.output.resolve() == args.background.resolve():
        parser.error("--output must differ from the background replay")
    try:
        injection = [] if args.archive_only else load_posts(FIXTURES / "showcase-injection.jsonl")
        events = prepare(load_posts(args.background), injection, show_subreddits=args.show_subreddits)
        args.output.write_text("".join(event.to_json() + "\n" for event in events), encoding="utf-8")
    except (OSError, ValueError) as error:
        parser.exit(1, f"{parser.prog}: {error}\n")
    print(f"Wrote {len(events)} events to {args.output}")


if __name__ == "__main__":
    main()
