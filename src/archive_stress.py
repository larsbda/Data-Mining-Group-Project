"""Test frozen coordination rules with labeled pairs in unlabeled archive traffic."""

from collections import defaultdict
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from .community_signals import external_story
from .coordination import Pair
from .stream import Post, replay


PROFILES = {
    "tight": (0, 2, 30, 33),
    "delayed": (0, 16, 34, 52),
    "spaced_rounds": (0, 2, 90, 93),
}


@dataclass(frozen=True)
class StressCase:
    day: str
    popularity: str
    profile: str
    archive: list[Post]
    planted: tuple[Post, ...]
    planted_pair: Pair


def build_stress_cases(posts: list[Post]) -> list[StressCase]:
    """Use the same archive and articles across timing profiles on each day."""
    days: dict[str, list[Post]] = defaultdict(list)
    for post in replay(posts):
        day = post.timestamp.astimezone(timezone.utc).date().isoformat()
        days[day].append(post)

    identifiers = {value for post in posts for value in (post.author_id, post.post_id)}
    prefix = "stress-"
    while any(value.startswith(prefix) for value in identifiers):
        prefix = "_" + prefix
    pair = (f"{prefix}a", f"{prefix}b")
    longest = timedelta(seconds=max(offsets[-1] for offsets in PROFILES.values()))
    cases = []
    for day, archive in days.items():
        last_start = archive[-1].timestamp - longest
        eligible = [post for post in archive if post.timestamp <= last_start]
        if not eligible:
            continue
        anchor = eligible[len(eligible) // 2]

        authors: dict[str, set[str]] = defaultdict(set)
        available: dict[str, str] = {}
        for post in archive:
            for url in post.urls:
                story = external_story(url)
                if story is None:
                    continue
                key = story[1]
                authors[key].add(post.author_id)
                if post.timestamp <= anchor.timestamp:
                    available.setdefault(key, url)

        pools: dict[str, list[str]] = {"one_archive_author": [], "multiple_archive_authors": []}
        for key, url in available.items():
            popularity = "one_archive_author" if len(authors[key]) == 1 else "multiple_archive_authors"
            pools[popularity].append(url)
        for popularity, urls in pools.items():
            if len(urls) < 2:
                continue
            first, second = urls[-2:]
            for profile, offsets in PROFILES.items():
                planted = tuple(
                    Post(f"{prefix}post-{index}", author, anchor.timestamp + timedelta(seconds=offset),
                         anchor.subreddit, "", (url,))
                    for index, (author, offset, url) in enumerate(zip(pair * 2, offsets, (first, first, second, second)))
                )
                cases.append(StressCase(day, popularity, profile, archive, planted, pair))
    return cases


def score_stress_cases(
    cases: list[StressCase], predict: Callable[[list[Post]], Mapping[Pair, datetime | None]],
) -> dict:
    by_day: dict[str, set[Pair]] = {}
    results = defaultdict(lambda: {"trials": 0, "planted_pairs_found": 0, "mixed_pairs": 0,
                                   "new_archive_pairs": 0, "lost_archive_pairs": 0})
    for case in cases:
        if case.day not in by_day:
            by_day[case.day] = set(predict(case.archive))
        predicted = predict([*case.archive, *case.planted])
        planted = set(case.planted_pair)
        archive_pairs = {pair for pair in predicted if planted.isdisjoint(pair)}
        row = results[case.popularity, case.profile]
        row["trials"] += 1
        row["planted_pairs_found"] += case.planted_pair in predicted
        row["mixed_pairs"] += sum(len(planted.intersection(pair)) == 1 for pair in predicted)
        row["new_archive_pairs"] += len(archive_pairs - by_day[case.day])
        row["lost_archive_pairs"] += len(by_day[case.day] - archive_pairs)

    return {
        "utc_days": len(by_day),
        "trials": len(cases),
        "unlabeled_pairs_in_archive_controls": sum(map(len, by_day.values())),
        "cases_by_profile": [{"article_popularity": popularity, "timing_profile": profile, **row}
                             for (popularity, profile), row in results.items()],
    }
