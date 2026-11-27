"""Evaluate coordination and privacy detectors on labeled synthetic inputs."""

import argparse
import json
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from itertools import combinations
from statistics import median

from .coordination import CoordinationDetector, Pair
from .privacy import scan
from .stream import Post, load_posts, replay


@dataclass(frozen=True)
class Scenario:
    name: str
    posts: list[Post]
    planted_groups: tuple[tuple[str, ...], ...]


def _scenario(
    name: str,
    events: list[tuple[int, str, str]],
    *planted_groups: tuple[str, ...],
) -> Scenario:
    start = datetime(2024, 1, 1, tzinfo=timezone.utc)
    posts = [
        Post(
            post_id=f"{name}-{index}",
            author_id=author,
            timestamp=start + timedelta(seconds=offset),
            subreddit="evaluation",
            text="",
            urls=(f"https://example.org/{link}",) if link else (),
        )
        for index, (offset, author, link) in enumerate(events, start=1)
    ]
    return Scenario(name, posts, planted_groups)


def _scenarios() -> tuple[list[Scenario], list[Scenario]]:
    development = [
        _scenario("dev-viral", [(0, "a", "news"), (1, "b", "news"), (3, "c", "news")]),
        _scenario("dev-regulars", [
            (0, "a", "agenda"), (8, "b", "agenda"), (22, "a", "minutes"), (31, "b", "minutes"),
        ]),
        _scenario("dev-pair", [
            (0, "a", "one"), (3, "b", "one"), (19, "a", "two"), (23, "b", "two"), (24, "c", "other"),
        ], ("a", "b")),
    ]
    holdout = [
        _scenario("test-ordinary", [
            (0, "h", "weather"), (1, "i", "traffic"), (4, "h", ""), (8, "j", "rail"),
        ]),
        _scenario("test-viral", [
            (0, "h", "breaking"), (2, "i", "breaking"), (2, "j", "breaking"), (4, "k", "breaking"),
        ]),
        _scenario("test-recurring-benign", [
            (0, "h", "release"), (3, "i", "release"), (25, "h", "changelog"), (28, "i", "changelog"),
        ]),
        _scenario("test-trio", [
            (0, "h", "one"), (2, "i", "one"), (4, "j", "one"), (13, "k", "other"),
            (28, "h", "two"), (29, "i", "two"), (33, "j", "two"),
        ], ("h", "i", "j")),
        _scenario("test-two-groups", [
            (0, "h", "one"), (1, "j", "three"), (4, "i", "one"), (9, "k", "three"),
            (38, "h", "two"), (41, "i", "two"), (48, "j", "four"), (55, "k", "four"),
        ], ("h", "i"), ("j", "k")),
    ]
    return development, holdout


def _first_alerts(posts: list[Post], detector: CoordinationDetector) -> dict[Pair, datetime]:
    alerts = {}
    for post in replay(posts):
        for pair in detector.update(post):
            alerts.setdefault(pair, post.timestamp)
    return alerts


def _rate(numerator: int, denominator: int) -> float | None:
    return numerator / denominator if denominator else None


def _score(scenarios: list[Scenario], mode: str, gap_seconds: int) -> dict:
    true_positives = false_positives = false_negatives = 0
    benign_scenarios = flagged_benign = missed_groups = 0
    latencies = []
    cases = []

    for scenario in scenarios:
        alerts = _first_alerts(scenario.posts, CoordinationDetector(mode=mode, gap_seconds=gap_seconds))
        groups = [set(combinations(sorted(group), 2)) for group in scenario.planted_groups]
        expected = set().union(*groups)
        hits = len(expected & alerts.keys())
        true_positives += hits
        false_positives += len(alerts) - hits
        false_negatives += len(expected) - hits
        if not groups:
            benign_scenarios += 1
            flagged_benign += bool(alerts)

        group_delays = []
        for members, pairs in zip(scenario.planted_groups, groups):
            first_match = min((alerts[pair] for pair in pairs & alerts.keys()), default=None)
            delay = None
            if first_match is not None:
                start = min(post.timestamp for post in scenario.posts if post.author_id in members)
                delay = (first_match - start).total_seconds()
                latencies.append(delay)
            else:
                missed_groups += 1
            group_delays.append({"members": members, "first_alert_seconds": delay})

        cases.append({
            "scenario": scenario.name,
            "flagged_pairs": sorted(alerts),
            "planted_pairs": sorted(expected),
            "group_delays": group_delays,
        })

    return {
        "gap_seconds": gap_seconds,
        "true_positive_pairs": true_positives,
        "false_positive_pairs": false_positives,
        "false_negative_pairs": false_negatives,
        "pair_precision": _rate(true_positives, true_positives + false_positives),
        "pair_recall": _rate(true_positives, true_positives + false_negatives),
        "pair_f1": _rate(2 * true_positives, 2 * true_positives + false_positives + false_negatives),
        "benign_scenarios_flagged": flagged_benign,
        "benign_scenarios_total": benign_scenarios,
        "groups_missed": missed_groups,
        "median_seconds_to_first_group_alert": median(latencies) if latencies else None,
        "cases": cases,
    }


def _score_privacy(use_context: bool) -> dict:
    cases = [
        ("personal-email", "My email is river+lost@example.org.", {"email"}),
        ("personal-phone", "Text me at +1 (415) 555-0132.", {"phone"}),
        ("mixed-personal", "Email me at fern@example.net or call me at 202.555.0191.", {"email", "phone"}),
        ("no-explicit-cue", "You can find me at linden@example.com.", {"email"}),
        ("public-support-email", "For customer support, use help@example.org.", set()),
        ("public-office-phone", "The office number is (212) 555-0157.", set()),
        ("phone-shaped-order-id", "Order no. 303-555-0186 was delivered yesterday.", set()),
        ("short-reference", "My reference is 73902.", set()),
        ("obfuscated-email", "Reach me at maple [at] example [dot] net.", {"email"}),
        ("obfuscated-phone", "Call me at 415 five five five 0164.", {"phone"}),
        ("public-and-personal", "Use the help desk at help@example.org; my email is elm@example.net.", {"email"}),
    ]
    results = []
    errors = []
    for name, text, expected in cases:
        predicted = {match.category for match in scan(text, use_context=use_context).alerts}
        results.append((expected, predicted))
        if predicted != expected:
            errors.append({"case": name, "expected": sorted(expected), "predicted": sorted(predicted)})

    categories = {}
    for category in ("email", "phone"):
        hits = sum(category in (expected & predicted) for expected, predicted in results)
        positives = sum(category in expected for expected, _ in results)
        alerts = sum(category in predicted for _, predicted in results)
        categories[category] = {
            "true_positives": hits,
            "false_positives": alerts - hits,
            "false_negatives": positives - hits,
            "precision": _rate(hits, alerts),
            "recall": _rate(hits, positives),
        }
    return {"posts": len(cases), "categories": categories, "errors": errors}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--background", help="optional unlabeled replay JSONL")
    args = parser.parse_args()
    try:
        background = load_posts(args.background) if args.background else None
    except (OSError, ValueError) as error:
        parser.exit(1, f"{parser.prog}: {error}\n")

    development, holdout = _scenarios()
    report = {}
    for mode in ("timing", "links"):
        candidates = [_score(development, mode, gap) for gap in (2, 5, 10)]
        selected = max(candidates, key=lambda score: (score["pair_f1"] or 0, -score["gap_seconds"]))
        gap = selected["gap_seconds"]
        result = {
            "development": [{"gap_seconds": score["gap_seconds"], "pair_f1": score["pair_f1"]} for score in candidates],
            "holdout": _score(holdout, mode, gap),
        }
        if background is not None:
            alerts = _first_alerts(background, CoordinationDetector(mode=mode, gap_seconds=gap))
            result["unlabeled_background"] = {"posts": len(background), "unique_flagged_pairs": len(alerts)}
        report[mode] = result
    report["privacy"] = {
        "patterns_only": _score_privacy(use_context=False),
        "with_context": _score_privacy(use_context=True),
    }
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
