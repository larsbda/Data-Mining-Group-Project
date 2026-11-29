"""Prepare blinded privacy-review packets and compare two sets of labels."""

import argparse
import json
from collections import Counter
from pathlib import Path
from random import Random
from tempfile import TemporaryDirectory
from uuid import uuid4

from src.stream import Post, load_posts

from .privacy_audit import Finding, load_findings
from .redacted_text import redact_text


STRATA = ("flagged", "suppressed", "unmatched")
LABEL_GUIDE = {
    "likely_personal": "The context suggests that a private email address or phone number was disclosed.",
    "other_contact": "The context indicates a public or organizational contact.",
    "no_contact": "The post contains no contact, or the value appears illustrative or unrelated to contact.",
    "uncertain": "The redacted context leaves the type of contact or its ownership unclear.",
}


def build_review(
    posts: list[Post], findings: dict[str, Finding], *, per_stratum: int, seed: int,
) -> tuple[dict, dict]:
    if per_stratum < 1:
        raise ValueError("sample size per stratum must be positive")
    populations: dict[str, list[Post]] = {stratum: [] for stratum in STRATA}
    for post in posts:
        finding = findings.get(post.post_id)
        stratum = "unmatched" if finding is None else "flagged" if finding.alerts else "suppressed"
        populations[stratum].append(post)

    randomizer = Random(seed)
    sample = [(stratum, post) for stratum, pool in populations.items()
              for post in randomizer.sample(pool, min(per_stratum, len(pool)))]
    if not sample:
        raise ValueError("the review sample is empty")
    randomizer.shuffle(sample)
    strata = {}
    cases = []
    for index, (stratum, post) in enumerate(sample, 1):
        case_id = f"R{index:03d}"
        strata[case_id] = stratum
        cases.append({"id": case_id, "label": None, "redacted_text": redact_text(post.text)})
    review_id = uuid4().hex
    packet = {"review_id": review_id, "labels": LABEL_GUIDE, "cases": cases}
    key = {"review_id": review_id, "seed": seed, "strata": strata,
           "population_sizes": {stratum: len(pool) for stratum, pool in populations.items()}}
    return packet, key


def _review_labels(packet: dict, key: dict) -> dict[str, str]:
    if packet["review_id"] != key["review_id"]:
        raise ValueError("the review does not belong to this packet")
    labels: dict[str, str] = {}
    for case in packet["cases"]:
        case_id, label = case["id"], case["label"]
        if case_id in labels or label not in LABEL_GUIDE:
            raise ValueError(f"case {case_id} requires exactly one valid label")
        labels[case_id] = label
    if labels.keys() != key["strata"].keys():
        raise ValueError("reviewed case IDs must match the key")
    return labels


def compare_reviews(key: dict, first: dict, second: dict) -> dict:
    strata = key["strata"]
    if not strata or not set(strata.values()) <= set(STRATA):
        raise ValueError("invalid review strata")
    left, right = _review_labels(first, key), _review_labels(second, key)
    by_stratum = {stratum: {"reviewed": 0, "agreements": 0, "both_likely_personal": 0} for stratum in STRATA}
    disputed = []
    for case_id, stratum in strata.items():
        counts = by_stratum[stratum]
        counts["reviewed"] += 1
        if left[case_id] == right[case_id]:
            counts["agreements"] += 1
            counts["both_likely_personal"] += left[case_id] == "likely_personal"
        else:
            disputed.append(case_id)

    total = len(strata)
    agreement = (total - len(disputed)) / total
    left_counts, right_counts = Counter(left.values()), Counter(right.values())
    expected = sum(left_counts[label] * right_counts[label] for label in LABEL_GUIDE) / total**2
    return {"reviewed_cases": total, "agreement_rate": agreement,
            "cohen_kappa": (agreement - expected) / (1 - expected) if expected < 1 else None,
            "by_stratum": by_stratum, "disputed_cases": disputed}


def _write_packets(destination: Path, packet: dict, key: dict) -> None:
    if destination.exists():
        raise ValueError("choose a new review directory to preserve any completed labels")
    destination.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=destination.parent) as directory:
        staging = Path(directory) / "packet"
        staging.mkdir()
        reviewer_text = json.dumps(packet, indent=2, ensure_ascii=False) + "\n"
        for name in ("reviewer-a.json", "reviewer-b.json"):
            (staging / name).write_text(reviewer_text, encoding="utf-8")
        (staging / "strata-key.json").write_text(json.dumps(key, indent=2) + "\n", encoding="utf-8")
        staging.rename(destination)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    prepare = commands.add_parser("prepare", help="create two blinded review packets from a redacted replay")
    prepare.add_argument("replay", type=Path)
    prepare.add_argument("--output", type=Path, required=True, help="new local review directory")
    prepare.add_argument("--per-stratum", type=int, default=15)
    prepare.add_argument("--seed", type=int, default=3602)
    compare = commands.add_parser("compare", help="report agreement and likely disclosures from two completed packets")
    compare.add_argument("key", type=Path)
    compare.add_argument("first", type=Path)
    compare.add_argument("second", type=Path)
    args = parser.parse_args()
    try:
        if args.command == "prepare":
            posts = load_posts(args.replay)
            findings = load_findings(args.replay.with_suffix(".privacy.json"), posts)
            packet, key = build_review(posts, findings, per_stratum=args.per_stratum, seed=args.seed)
            _write_packets(args.output, packet, key)
            print(f"Prepared two review packets with {len(packet['cases'])} redacted cases each in {args.output}.")
        else:
            if args.first.resolve() == args.second.resolve():
                raise ValueError("provide two independently completed files")
            key, first, second = (json.loads(path.read_text(encoding="utf-8")) for path in (args.key, args.first, args.second))
            print(json.dumps(compare_reviews(key, first, second), indent=2))
    except (KeyError, OSError, TypeError, ValueError) as error:
        parser.exit(1, f"{parser.prog}: {error}\n")


if __name__ == "__main__":
    main()
