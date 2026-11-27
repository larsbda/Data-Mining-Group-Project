"""Export aggregate and aliased evidence from local Reddit replays."""

import argparse
import json
from collections import defaultdict
from dataclasses import asdict, dataclass
from itertools import combinations, product
from pathlib import Path

from src.benchmark_coordination import resolve_cohort_authors
from src.community_signals import rare_domain_sharing
from src.coordination import CoordinationDetector, Pair, normalize_url
from src.mobilization import ThreadActivity
from src.review_coordination import ReviewConfig, review
from src.stream import Post, load_posts, replay


@dataclass(frozen=True)
class Observation:
    account: str
    community: str
    score: int | None
    comments: int | None


@dataclass(frozen=True)
class Comparison:
    story: str
    first: Observation
    second: Observation
    gap_seconds: float
    kind: str = "Shared link"


@dataclass(frozen=True)
class Footprint:
    account: str
    communities: list[str]


@dataclass(frozen=True)
class DomainTrail:
    publisher: str
    articles_by_account: tuple[list[str], list[str]]


@dataclass(frozen=True)
class EvidenceCase:
    name: str
    heading: str
    summary: str
    metrics: dict[str, int]
    comparisons: list[Comparison]
    footprint: Footprint | None = None
    activity: ThreadActivity | None = None
    domain_trail: DomainTrail | None = None


Engagement = dict[str, tuple[int | None, int | None]]


def load_cases(path: Path) -> list[EvidenceCase]:
    raw = json.loads(path.read_text(encoding="utf-8"))
    cases = []
    for case in raw:
        comparisons = [Comparison(
            row["story"], Observation(**row["first"]), Observation(**row["second"]), row["gap_seconds"], row["kind"],
        ) for row in case["comparisons"]]
        footprint = Footprint(**case["footprint"]) if case.get("footprint") else None
        timeline = ThreadActivity(**case["activity"]) if case.get("activity") else None
        trail = DomainTrail(**case["domain_trail"]) if case.get("domain_trail") else None
        cases.append(EvidenceCase(case["name"], case["heading"], case["summary"], case["metrics"], comparisons,
                                  footprint=footprint, activity=timeline, domain_trail=trail))
    if not cases:
        raise ValueError("the evidence export has no cases")
    return cases


def _engagement(paths: list[Path]) -> Engagement:
    snapshots: Engagement = {}
    for path in paths:
        rows = json.loads(path.read_text(encoding="utf-8-sig"))["data"]
        for row in rows:
            score = row.get("score")
            comments = row.get("num_comments")
            snapshots["t3_" + row["id"].lower().removeprefix("t3_")] = (
                score if type(score) is int else None,
                comments if type(comments) is int else None,
            )
    return snapshots


def _comparison(
    story: str,
    posts: tuple[Post, Post],
    aliases: dict[str, str],
    communities: dict[str, str],
    engagement: Engagement,
    kind: str = "Shared link",
) -> Comparison:
    first, second = sorted(posts, key=lambda post: (post.timestamp, post.post_id))
    observations = []
    for post in (first, second):
        score, comments = engagement.get(post.post_id, (None, None))
        account = aliases.setdefault(post.author_id, f"Account {len(aliases) + 1:02}")
        observations.append(Observation(account, communities[post.subreddit], score, comments))
    return Comparison(story, *observations, (second.timestamp - first.timestamp).total_seconds(), kind)


def _live_pairs(posts: list[Post], mode: str = "links") -> set[Pair]:
    detector = CoordinationDetector(mode=mode)
    pairs = set()
    for post in replay(posts):
        pairs.update(detector.update(post))
    return pairs


def historical_case(posts: list[Post], cohort: set[str], engagement: Engagement) -> EvidenceCase:
    candidates = review(posts)
    comparisons = []
    published = [candidate for candidate in candidates if cohort.issuperset(candidate.pair)]
    case = next(iter(published or candidates), None)
    if case is not None:
        aliases: dict[str, str] = {}
        communities = {name: f"Community {index}" for index, name in enumerate(sorted({p.subreddit for p in posts}), 1)}
        for match in case.evidence:
            comparisons.append(_comparison(
                f"Match {len(comparisons) + 1:02}", (match.earlier, match.later), aliases, communities, engagement,
                "Rare shared link" if match.links else "Similar text",
            ))
    return EvidenceCase(
        "Historical case", "Why a fast rule can miss a real pair",
        "Compare the posting gaps with the live rule’s five-second cutoff. The historical review measures repeated sharing between accounts on Reddit’s published list.",
        {"Archived submissions": len(posts), "Live rule pairs": len(_live_pairs(posts)),
         "Historical candidates": len(candidates), "Pairs in published cohort": len(published)}, comparisons,
    )


def _stories(posts: list[Post]) -> dict[str, dict[str, list[Post]]]:
    stories = defaultdict(lambda: defaultdict(list))
    for post in replay(posts):
        for link in {key for url in post.urls if (key := normalize_url(url)) is not None}:
            stories[link][post.subreddit].append(post)
    return {key: communities for key, communities in sorted(stories.items()) if len(communities) > 1}


def crosspost_case(posts: list[Post], engagement: Engagement) -> EvidenceCase:
    communities = {post.subreddit: f"r/{post.subreddit}" for post in posts}
    aliases: dict[str, str] = {}
    stories = _stories(posts)
    comparisons = []
    for groups in stories.values():
        shares = sorted((post for group in groups.values() for post in group), key=lambda post: post.timestamp)
        featured = sorted((post for post in shares if post.subreddit in {"news", "worldnews"}), key=lambda post: post.timestamp)
        featured_ids: set[str] = set()
        if len({post.subreddit for post in featured}) == 2:
            featured_ids = {featured[0].post_id, featured[-1].post_id}
            comparisons.append(_comparison("News / Worldnews", (featured[0], featured[-1]), aliases, communities, engagement))
        first = shares[0]
        for share in shares[1:]:
            if first.subreddit != share.subreddit and {first.post_id, share.post_id} != featured_ids:
                comparisons.append(_comparison(communities[share.subreddit], (first, share), aliases, communities, engagement))
    visits: dict[str, dict[str, None]] = defaultdict(dict)
    for post in replay(posts):
        visits[post.author_id][communities[post.subreddit]] = None
    footprint = None
    if visits:
        account = max(visits, key=lambda author: len(visits[author]))
        label = aliases.setdefault(account, f"Account {len(aliases) + 1:02}")
        footprint = Footprint(label, list(visits[account]))
    return EvidenceCase(
        "Documented cross-post", "One account can reach many communities",
        "Graphika documented this cross-posting sequence. The account stays the same as the subreddit changes, so these posts cannot form a two-account edge.",
        {"Archived submissions": len(posts), "Subreddits observed": len(communities),
         "Distinct accounts": len(visits), "Live rule pairs": len(_live_pairs(posts))}, comparisons, footprint,
    )


def news_case(posts: list[Post], engagement: Engagement) -> EvidenceCase:
    memberships: dict[str, set[str]] = defaultdict(set)
    for post in posts:
        memberships[post.author_id].add(post.subreddit)
    distinct_stories = 0
    comparisons = []
    aliases: dict[str, str] = {}
    communities = {post.subreddit: f"r/{post.subreddit}" for post in posts}
    stories = _stories(posts)
    for index, groups in enumerate(stories.values(), start=1):
        best = {}
        for group_a, group_b in combinations(groups.values(), 2):
            for a, b in product(group_a, group_b):
                same = a.author_id == b.author_id
                gap = abs(a.timestamp - b.timestamp)
                if same not in best or gap < best[same][0]:
                    best[same] = (gap, (a, b))
        distinct_stories += False in best
        for same, (_, pair) in sorted(best.items()):
            comparisons.append(_comparison(f"Story {index:02}", pair, aliases, communities, engagement,
                                           "Same-account repost" if same else "Different-account share"))
    return EvidenceCase(
        "News archive", "Where the two news archives overlap",
        "A capped two-day archive sample. Scores and comment counts are snapshots.",
        {"Archived submissions": len(posts), "Accounts active in both": sum(len(groups) > 1 for groups in memberships.values()),
         "Shared stories": len(stories), "Shared by distinct accounts": distinct_stories,
         "Timing-only pairs": len(_live_pairs(posts, "timing")), "Repeated-link pairs": len(_live_pairs(posts))}, comparisons,
    )


def activity_case(timeline: ThreadActivity) -> EvidenceCase:
    midpoint = len(timeline.linked_members) // 2
    return EvidenceCase(
        "Thread activity", "What happened after the cross-link?",
        f"r/{timeline.source} linked to a thread in r/{timeline.target}. Compare its comment activity with another thread in r/{timeline.target}.",
        {"Source members' comments before": sum(timeline.linked_members[:midpoint]),
         "Source members' comments after": sum(timeline.linked_members[midpoint:]),
         "Comparison threads considered": timeline.comparisons_considered}, [], activity=timeline,
    )


def domain_case(posts: list[Post]) -> EvidenceCase:
    matches = rare_domain_sharing(posts)
    trail = None
    if matches:
        first, second = matches[0].articles_by_account
        labels = {url: f"Article {index:02}" for index, url in enumerate(sorted(set(first) | set(second)), 1)}
        trail = DomainTrail("Publisher 01", ([labels[url] for url in first], [labels[url] for url in second]))
    return EvidenceCase(
        "Domain sharing", "Different articles can lead to the same publisher",
        "This archive screen looks for two accounts repeatedly sharing articles from a host used by few accounts in the sample.",
        {"Archived submissions": len(posts), "14-day exact-link pairs": len(review(posts, ReviewConfig(use_text=False))),
         "14-day rare-domain pairs": len({match.accounts for match in matches})}, [], domain_trail=trail,
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--historical", type=Path, required=True)
    parser.add_argument("--cohort", type=Path, required=True)
    parser.add_argument("--crossposts", type=Path, required=True)
    parser.add_argument("--news", type=Path, required=True)
    parser.add_argument("--snapshot", type=Path, action="append", default=[], help="Arctic Shift JSON with scores (repeatable)")
    parser.add_argument("--activity", type=Path, help="optional aggregate thread activity from src.mobilization")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    inputs = [args.historical, args.cohort, args.crossposts, args.news, *args.snapshot]
    if args.activity:
        inputs.append(args.activity)
    if args.output.resolve() in {item.resolve() for item in inputs}:
        parser.error("--output must differ from the input files")
    try:
        historical = load_posts(args.historical)
        cohort = resolve_cohort_authors({post.post_id for post in load_posts(args.cohort)}, historical)
        engagement = _engagement(args.snapshot)
        news = load_posts(args.news)
        cases = [
            historical_case(historical, cohort, engagement),
            crosspost_case(load_posts(args.crossposts), engagement),
            news_case(news, engagement),
        ]
        if args.activity:
            cases.append(activity_case(ThreadActivity(**json.loads(args.activity.read_text(encoding="utf-8")))))
        cases.append(domain_case(news))
        args.output.write_text(json.dumps([asdict(case) for case in cases], indent=2), encoding="utf-8")
    except (OSError, ValueError, KeyError, TypeError) as error:
        parser.exit(1, f"{parser.prog}: {error}\n")
    print(f"Wrote {len(cases)} evidence cases to {args.output}")


if __name__ == "__main__":
    main()
