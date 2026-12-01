"""Evaluate frozen link rules on varied schedules and labeled benign lookalikes."""

from collections import Counter, defaultdict
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta
from itertools import combinations
from random import Random
from statistics import median

from .archive_stress import StressCase
from .coordination import Pair
from .stream import Post


CHALLENGE_SEED = 3602


@dataclass(frozen=True)
class ChallengeCase:
    family: str
    archive: list[Post]
    added: tuple[Post, ...]
    accounts: tuple[str, ...]
    coordinated: bool


def build_challenge(stress_cases: list[StressCase], *, seed: int = CHALLENGE_SEED) -> list[ChallengeCase]:
    """Reuse each day's observed URLs, varying an added pair or trio around the live cutoffs."""
    random = Random(seed)
    cases = []
    for base in stress_cases:
        if base.profile != "tight":
            continue
        first, _, second, _ = base.planted
        pair = base.planted_pair
        # The existing stress builder reserves this prefix for synthetic IDs and accounts.
        third = pair[0].removesuffix("a") + "c"
        other_communities = sorted({p.subreddit for p in base.archive} - {first.subreddit})
        other = random.choice(other_communities) if other_communities else first.subreddit

        near_gap = ((0, random.randint(3, 7)), (32, 32 + random.randint(3, 7)))
        first_gap, second_gap = random.randint(2, 5), random.randint(2, 5)
        started = first_gap + random.randint(55, 65) - second_gap
        near_window = ((0, first_gap), (started, started + second_gap))
        trio = ((0, random.randint(1, 3), random.randint(4, 7)),
                (33, 33 + random.randint(1, 3), 33 + random.randint(4, 7)))
        trio_family = "cross_community_trio" if other != first.subreddit else "single_community_trio"
        designs = (
            ("near_post_gap", pair, near_gap, second.urls, True),
            ("near_repeat_window", pair, near_window, second.urls, True),
            (trio_family, (*pair, third), trio, second.urls, True),
            ("benign_matched_syndication", pair, near_gap, second.urls, False),
            ("benign_single_story", pair, near_gap, first.urls, False),
        )
        for family, accounts, rounds, later_urls, coordinated in designs:
            communities = (first.subreddit, other, other)
            added = tuple(
                Post(f"{first.post_id}-{round_index}-{index}", account,
                     first.timestamp + timedelta(seconds=offset), communities[index], "", urls)
                for round_index, (offsets, urls) in enumerate(zip(rounds, (first.urls, later_urls)))
                for index, (account, offset) in enumerate(zip(accounts, offsets))
            )
            cases.append(ChallengeCase(family, base.archive, added, accounts, coordinated))
    return cases


def score_challenge(
    cases: list[ChallengeCase], predict: Callable[[list[Post]], Mapping[Pair, datetime]],
) -> dict:
    counts: dict[str, Counter[str]] = defaultdict(Counter)
    delays: dict[str, list[float]] = defaultdict(list)
    labels = {}
    for case in cases:
        predicted = predict([*case.archive, *case.added])
        accounts = set(case.accounts)
        labeled_pairs = set(combinations(sorted(accounts), 2))
        detected = labeled_pairs & predicted.keys()
        row = counts[case.family]
        labels[case.family] = "coordinated" if case.coordinated else "benign"
        row["trials"] += 1
        row["labeled_pairs"] += len(labeled_pairs)
        row["flagged_labeled_pairs"] += len(detected)
        row["trials_with_alert"] += bool(detected)
        row["trials_all_pairs_flagged"] += detected == labeled_pairs
        row["mixed_flags"] += sum(len(accounts.intersection(pair)) == 1 for pair in predicted)
        if detected:
            first_alert = min(predicted[pair] for pair in detected)
            delays[case.family].append((first_alert - case.added[0].timestamp).total_seconds())
    return {
        "trials": len(cases),
        "families": {
            family: {"label": label, **counts[family],
                     "median_seconds_to_first_alert": median(delays[family]) if delays[family] else None}
            for family, label in labels.items()
        },
    }
