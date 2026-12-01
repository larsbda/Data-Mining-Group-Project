"""Evaluate coordination and privacy detectors on labeled synthetic inputs."""

import argparse
import json
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from functools import partial
from itertools import combinations
from pathlib import Path
from statistics import median
from typing import Literal

from .archive_stress import StressCase, build_stress_cases, score_stress_cases
from .coordination_challenge import CHALLENGE_SEED, build_challenge, score_challenge
from .coordination import CoordinationDetector, Pair
from .privacy import scan
from .stream import Post, load_posts, replay
from .temporal_coordination import rank_temporal_pairs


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
            urls=(f"https://example.org/{name}/{link}",) if link else (),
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
        _scenario("test-scheduled-syndication", [
            (0, "h", "weather-alert"), (1, "i", "weather-alert"), (2, "j", "weather-alert"),
            (45, "h", "road-closure"), (47, "i", "road-closure"), (74, "j", "road-closure"),
        ]),
        _scenario("test-delayed-pair", [
            (0, "h", "briefing"), (16, "i", "briefing"),
            (34, "h", "follow-up"), (52, "i", "follow-up"),
        ], ("h", "i")),
        _scenario("test-spaced-rounds", [
            (0, "h", "announcement"), (2, "i", "announcement"),
            (90, "h", "commentary"), (93, "i", "commentary"),
        ], ("h", "i")),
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


def _score(
    scenarios: list[Scenario], predict: Callable[[list[Post]], Mapping[Pair, datetime | None]], *, live: bool,
) -> dict:
    true_positives = false_positives = false_negatives = 0
    benign_scenarios = flagged_benign = missed_groups = 0
    latencies = []
    cases = []

    for scenario in scenarios:
        alerts = predict(scenario.posts)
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
            detected = pairs & alerts.keys()
            missed_groups += not detected
            if not live:
                continue
            first_match = min((alerts[pair] for pair in detected), default=None)
            delay = None
            if first_match is not None:
                start = min(post.timestamp for post in scenario.posts if post.author_id in members)
                delay = (first_match - start).total_seconds()
                latencies.append(delay)
            group_delays.append({"members": members, "first_alert_seconds": delay})

        case = {
            "scenario": scenario.name,
            "flagged_pairs": sorted(alerts),
            "planted_pairs": sorted(expected),
        }
        if live:
            case["group_delays"] = group_delays
        cases.append(case)

    results = {
        "true_positive_pairs": true_positives,
        "false_positive_pairs": false_positives,
        "false_negative_pairs": false_negatives,
        "pair_precision": _rate(true_positives, true_positives + false_positives),
        "pair_recall": _rate(true_positives, true_positives + false_negatives),
        "pair_f1": _rate(2 * true_positives, 2 * true_positives + false_positives + false_negatives),
        "benign_scenarios_flagged": flagged_benign,
        "benign_scenarios_total": benign_scenarios,
        "groups_total": sum(len(scenario.planted_groups) for scenario in scenarios),
        "groups_missed": missed_groups,
        "cases": cases,
    }
    if live:
        results["median_seconds_to_first_group_alert"] = median(latencies) if latencies else None
    return results


def _score_live(
    scenarios: list[Scenario], mode: Literal["timing", "links"], gap_seconds: int, *, min_shared_links: int,
) -> dict:
    predict = partial(_predict_live, mode=mode, gap_seconds=gap_seconds, min_shared_links=min_shared_links)
    return {"gap_seconds": gap_seconds, **_score(scenarios, predict, live=True)}


def _predict_live(
    posts: list[Post], *, mode: Literal["timing", "links"], gap_seconds: int, min_shared_links: int,
) -> dict[Pair, datetime]:
    detector = CoordinationDetector(mode=mode, gap_seconds=gap_seconds, min_shared_links=min_shared_links)
    return _first_alerts(posts, detector)


def _temporal_report(
    development: list[Scenario], holdout: list[Scenario], background: list[Post] | None,
    *, stress_cases: list[StressCase] | None = None,
) -> dict:
    def score(scenarios: list[Scenario], decay_seconds: int, cutoff: float) -> dict:
        return _score(scenarios, lambda posts: candidates(posts, decay_seconds, cutoff), live=False)

    def candidates(posts: list[Post], decay_seconds: int, cutoff: float) -> dict[Pair, None]:
        return {item.pair: None for item in rank_temporal_pairs(posts, decay_seconds=decay_seconds) if item.score >= cutoff}

    grid = [(decay, cutoff, score(development, decay, cutoff)["pair_f1"])
            for decay in (5, 15, 60) for cutoff in (0.25, 0.5, 1.0)]
    decay, cutoff, _ = max(grid, key=lambda trial: (trial[2] or 0, trial[1], -trial[0]))
    result = {
        "evaluation_horizon": "end_of_scenario",
        "decay_seconds": decay,
        "score_cutoff": cutoff,
        "development": [{"decay_seconds": d, "score_cutoff": c, "pair_f1": f1} for d, c, f1 in grid],
        "holdout": score(holdout, decay, cutoff),
    }
    if background is not None:
        result["unlabeled_background"] = {
            "posts": len(background), "unique_flagged_pairs": len(candidates(background, decay, cutoff)),
        }
    if stress_cases is not None:
        result["archive_stress"] = score_stress_cases(stress_cases, lambda posts: candidates(posts, decay, cutoff))
    return result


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
    parser.add_argument("--background", type=Path, help="optional unlabeled archive replay JSONL for background counts and planted stress cases")
    parser.add_argument("--varied-stress", action="store_true",
                        help="also test varied schedules, trios, and labeled benign lookalikes on the background")
    parser.add_argument("--output", type=Path, help="write the JSON report to this file")
    args = parser.parse_args()
    if args.varied_stress and args.background is None:
        parser.error("--varied-stress requires --background")
    if args.background and args.output and args.background.resolve() == args.output.resolve():
        parser.error("the output file must differ from the background replay")
    try:
        background = load_posts(args.background) if args.background else None
    except (OSError, ValueError) as error:
        parser.exit(1, f"{parser.prog}: {error}\n")

    development, holdout = _scenarios()
    stress_cases = build_stress_cases(background) if background is not None else []
    challenge = build_challenge(stress_cases) if args.varied_stress else []
    report = {}
    for name, mode, min_shared_links in (("timing", "timing", 1), ("single_link", "links", 1), ("links", "links", 2)):
        candidates = [_score_live(development, mode, gap, min_shared_links=min_shared_links) for gap in (2, 5, 10)]
        selected = max(candidates, key=lambda score: (score["pair_f1"] or 0, -score["gap_seconds"]))
        gap = selected["gap_seconds"]
        result = {
            "min_shared_links": min_shared_links if mode == "links" else None,
            "development": [{"gap_seconds": score["gap_seconds"], "pair_f1": score["pair_f1"]} for score in candidates],
            "holdout": _score_live(holdout, mode, gap, min_shared_links=min_shared_links),
        }
        if background is not None:
            predict = partial(_predict_live, mode=mode, gap_seconds=gap, min_shared_links=min_shared_links)
            alerts = predict(background)
            result["unlabeled_background"] = {"posts": len(background), "unique_flagged_pairs": len(alerts)}
            result["archive_stress"] = score_stress_cases(stress_cases, predict)
            if args.varied_stress:
                result["varied_stress"] = {"seed": CHALLENGE_SEED, **score_challenge(challenge, predict)}
        report[name] = result
    report["temporal_archive"] = _temporal_report(
        development, holdout, background, stress_cases=stress_cases if background is not None else None,
    )
    report["privacy"] = {
        "patterns_only": _score_privacy(use_context=False),
        "with_context": _score_privacy(use_context=True),
    }
    result = json.dumps(report, indent=2) + "\n"
    if args.output is None:
        print(result, end="")
    else:
        try:
            args.output.write_text(result, encoding="utf-8")
        except OSError as error:
            parser.exit(1, f"{parser.prog}: {error}\n")


if __name__ == "__main__":
    main()
