"""Build a showcase replay with generated previews and planted events."""

import argparse
import json
from collections import defaultdict
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from pathlib import Path

from src.coordination import normalize_url
from src.stream import Post, load_posts, replay

from .redacted_text import redact_text


FIXTURES = Path(__file__).resolve().parent / "fixtures"
CAMPAIGN_REPLAY = "showcase-ira-case.jsonl"
PLANTED = "Planted scenario"
DEMO_START = datetime(2000, 1, 1, tzinfo=timezone.utc)


def is_planted(post: Post) -> bool:
    return post.post_id.startswith("planted-")


def review_evidence_posts(archive: list[Post], report: dict, rank: int) -> list[Post]:
    """Select the matched posts and shared links for one offline review candidate."""
    candidates = report["candidates"]
    if not 1 <= rank <= len(candidates):
        raise ValueError(f"candidate rank must be between 1 and {len(candidates)}")
    reviewed_links: dict[str, set[str]] = defaultdict(set)
    for evidence in candidates[rank - 1]["evidence"]:
        if evidence["shared_links"]:
            for post_id in evidence["post_ids"]:
                reviewed_links[post_id].update(evidence["shared_links"])
    selected = []
    for post in replay(archive):
        if post.post_id in reviewed_links:
            urls = tuple(url for url in post.urls if normalize_url(url) in reviewed_links[post.post_id])
            if not reviewed_links[post.post_id].issubset(map(normalize_url, urls)):
                raise ValueError(f"review links are missing from {post.post_id}")
            # Use the archived title for the post inspector.
            selected.append(replace(post, text=post.text.partition("\n\n")[0], urls=urls))
    if not selected or len(selected) != len(reviewed_links):
        raise ValueError("the selected review evidence is missing from the supplied archive")
    return selected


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


def save_original_urls(path: Path, originals: list[Post], prepared: list[Post]) -> None:
    """Save the original URLs for each post and aliased story."""
    posts = {}
    archive = (post for post in prepared if not is_planted(post))
    for original, display in zip(replay(originals), archive):
        local: dict[str, dict[str, None]] = {}
        for url in original.urls:
            if (key := normalize_url(url)) is not None:
                local.setdefault(key, {})[url] = None
        if display.urls:
            posts[display.post_id] = {
                alias.rsplit("/", 1)[-1]: list(urls) for alias, urls in zip(display.urls, local.values())
            }
    path.write_text(json.dumps({"posts": posts}), encoding="utf-8")


def save_post_previews(path: Path, originals: list[Post], prepared: list[Post], *, titles_only: bool = False) -> None:
    """Write only the archived text needed for URL evidence inspection."""
    archive = (post for post in prepared if not is_planted(post))
    previews = {}
    for original, display in zip(replay(originals), archive):
        text = original.text.partition("\n\n")[0] if titles_only else original.text
        if display.urls and text.strip():
            previews[display.post_id] = redact_text(text)
    path.write_text(json.dumps(previews, ensure_ascii=False), encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("background", type=Path, help="normalized archive replay JSONL")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--show-subreddits", action="store_true", help="use public subreddit names as community labels")
    parser.add_argument("--archive-only", action="store_true", help="omit the planted showcase events")
    parser.add_argument("--save-original-urls", action="store_true", help="also write a local URL lookup file")
    parser.add_argument("--save-post-previews", action="store_true", help="also write redacted archived post text for the inspector")
    parser.add_argument("--preview-titles-only", action="store_true", help="write only titles in archived post previews")
    parser.add_argument("--review-report", type=Path, help="select a compact archive-only clip from src.review_coordination")
    parser.add_argument("--candidate-rank", type=int, default=1, help="one-based candidate rank in the review report")
    args = parser.parse_args()
    lookup = args.output.with_suffix(".urls.json")
    previews = args.output.with_suffix(".posts.json")
    sources = {path.resolve() for path in (args.background, args.review_report) if path is not None}
    if sources & {args.output.resolve(), lookup.resolve(), previews.resolve()}:
        parser.error("--output must differ from the background replay")
    try:
        injection = [] if args.archive_only or args.review_report else load_posts(FIXTURES / "showcase-injection.jsonl")
        originals = load_posts(args.background)
        if args.review_report is not None:
            report = json.loads(args.review_report.read_text(encoding="utf-8-sig"))
            originals = review_evidence_posts(originals, report, args.candidate_rank)
        events = prepare(originals, injection, show_subreddits=args.show_subreddits)
        args.output.write_text("".join(event.to_json() + "\n" for event in events), encoding="utf-8")
        if args.save_original_urls:
            save_original_urls(lookup, originals, events)
        if args.save_post_previews or args.preview_titles_only:
            save_post_previews(previews, originals, events, titles_only=args.preview_titles_only)
    except (OSError, ValueError, KeyError, TypeError) as error:
        parser.exit(1, f"{parser.prog}: {error}\n")
    print(f"Wrote {len(events)} events to {args.output}")


if __name__ == "__main__":
    main()
