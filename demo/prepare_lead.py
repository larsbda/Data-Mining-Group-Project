"""Prepare an archive-only replay with an aliased retrospective lead."""

import argparse
import json
from dataclasses import asdict, dataclass
from pathlib import Path

from src.calibrate_coordination import compare_with_shuffles
from src.community_signals import rare_domain_sharing
from src.coordination import Pair, normalize_url
from src.stream import Post, load_posts, replay

from .prepare_replay import prepare, save_original_urls, save_post_previews


@dataclass(frozen=True)
class ArchiveLead:
    pair: Pair
    articles: tuple[tuple[str, ...], tuple[str, ...]]
    comparisons: int
    trials: int

    @classmethod
    def load(cls, path: Path, posts: list[Post]) -> "ArchiveLead":
        data = json.loads(path.read_text(encoding="utf-8"))
        pair = tuple(data["pair"])
        articles = tuple(tuple(stories) for stories in data["articles"])
        comparisons, trials = data["comparisons"], data["trials"]
        if len(pair) != 2 or len(set(pair)) != 2 or len(articles) != 2 or any(len(stories) < 2 for stories in articles):
            raise ValueError("archive lead requires two distinct accounts with two articles each")
        if type(trials) is not int or type(comparisons) is not int or not 0 <= comparisons <= trials or trials < 1:
            raise ValueError("archive lead has invalid shuffle counts")
        for author, stories in zip(pair, articles):
            urls = {url for post in posts if post.author_id == author for url in post.urls}
            if any(f"https://story.example/archive/{story}" not in urls for story in stories):
                raise ValueError("archive lead does not match the selected replay")
        return cls(pair, articles, comparisons, trials)


def prepare_lead(posts: list[Post]) -> tuple[list[Post], ArchiveLead]:
    report = compare_with_shuffles(posts)
    candidates = {tuple(row["pair"]): row for row in report["candidates"]
                  if row["unusual_under_shuffle_baseline"] and row["supporting_domains"] == 1
                  and not row["rare_links"] and not row["independent_text_matches"]}
    match = next((item for item in rare_domain_sharing(posts) if item.accounts in candidates), None)
    if match is None:
        raise ValueError("no domain-only lead passed the shuffle baseline in this archive")

    prepared = prepare(posts, [], show_subreddits=True)
    aliases = {}
    story_labels = {}
    for original, display in zip(replay(posts), prepared):
        aliases[original.author_id] = display.author_id
        keys = dict.fromkeys(key for url in original.urls if (key := normalize_url(url)) is not None)
        story_labels.update((key, url.rsplit("/", 1)[-1]) for key, url in zip(keys, display.urls))
    row = candidates[match.accounts]
    a, b = match.accounts
    first, second = match.articles_by_account
    lead = ArchiveLead((aliases[a], aliases[b]),
                       (tuple(story_labels[key] for key in first), tuple(story_labels[key] for key in second)),
                       row["shuffles_with_an_equal_or_stronger_pair"], report["trials"])
    return prepared, lead


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path, help="normalized archive JSONL")
    parser.add_argument("--output", type=Path, required=True, help="demo JSONL destination")
    parser.add_argument("--save-original-urls", action="store_true", help="also write a local URL lookup file")
    parser.add_argument("--save-post-previews", action="store_true", help="also write redacted archived post text for the inspector")
    args = parser.parse_args()
    sidecar = args.output.with_suffix(".lead.json")
    lookup = args.output.with_suffix(".urls.json")
    previews = args.output.with_suffix(".posts.json")
    if args.archive.resolve() in {args.output.resolve(), sidecar.resolve(), lookup.resolve(), previews.resolve()}:
        parser.error("output files must differ from the source archive")
    try:
        originals = load_posts(args.archive)
        posts, lead = prepare_lead(originals)
        args.output.write_text("".join(post.to_json() + "\n" for post in posts), encoding="utf-8")
        sidecar.write_text(json.dumps(asdict(lead), indent=2), encoding="utf-8")
        if args.save_original_urls:
            save_original_urls(lookup, originals, posts)
        if args.save_post_previews:
            save_post_previews(previews, originals, posts)
    except (OSError, ValueError) as error:
        parser.exit(1, f"{parser.prog}: {error}\n")
    print(f"Wrote {len(posts)} archived events and one review lead")


if __name__ == "__main__":
    main()
