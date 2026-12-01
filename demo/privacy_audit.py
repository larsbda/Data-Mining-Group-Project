"""Export a privacy replay with redacted archived text and contact categories."""

import argparse
import json
import math
from dataclasses import asdict, dataclass, replace
from pathlib import Path

from src.privacy import ContactContext, scan
from src.stream import Post, load_posts, replay

from .prepare_replay import prepare
from .redacted_text import redact_text


EXPANDED_PRIVACY_REPLAY = "showcase-privacy-expanded.jsonl"


@dataclass(frozen=True)
class Finding:
    categories: tuple[str, ...]
    alerts: tuple[str, ...]
    contexts: tuple[ContactContext, ...] = ()
    review_note: str | None = None

    @property
    def decision(self) -> str:
        if self.review_note is not None:
            return "Likely personal disclosure · Manual review"
        status = "Detector candidate" if self.alerts else "Suppressed by context"
        return " · ".join((status, *(context.value for context in self.contexts)))


@dataclass(frozen=True)
class ActivityTimeline:
    """Equal-width replay time bins for chronological posts."""

    bin_seconds: int
    totals: tuple[int, ...]

    @property
    def span_seconds(self) -> int:
        return self.bin_seconds * len(self.totals)

    def bin_index(self, elapsed_seconds: float) -> int:
        return int(elapsed_seconds // self.bin_seconds)

    @classmethod
    def from_posts(cls, posts: tuple[Post, ...]) -> "ActivityTimeline":
        if not posts:
            return cls(3600, (0,))
        first = posts[0].timestamp
        span = (posts[-1].timestamp - first).total_seconds()
        # Use whole hours and aim for about 112 bars on long replays.
        bin_seconds = max(1, math.ceil(span / (112 * 3600))) * 3600
        counts = [0] * (int(span // bin_seconds) + 1)
        for post in posts:
            counts[int((post.timestamp - first).total_seconds() // bin_seconds)] += 1
        return cls(bin_seconds, tuple(counts))


def load_findings(path: Path, posts: list[Post]) -> dict[str, Finding]:
    data = json.loads(path.read_text(encoding="utf-8"))
    if data["posts"] != len(posts):
        raise ValueError("privacy audit does not match the replay size")
    identifiers = {post.post_id for post in posts}
    findings = {}
    for key, item in data["findings"].items():
        categories, alerts = tuple(item["categories"]), tuple(item["alerts"])
        if key not in identifiers or not set(alerts) <= set(categories) <= {"email", "phone"}:
            raise ValueError("invalid privacy audit finding")
        note = item.get("review_note")
        if note is not None and ("email" not in alerts or not isinstance(note, str) or not note.strip()):
            raise ValueError("invalid privacy audit review note")
        findings[key] = Finding(categories, alerts, tuple(ContactContext(context) for context in item.get("contexts", ())),
                                redact_text(note) if note is not None else None)
    return findings


def load_replay_findings(fixture: Path, posts: list[Post]) -> dict[str, Finding]:
    """Attach the optional manual review to the matching August replay."""
    findings = load_findings(fixture.with_suffix(".privacy.json"), posts)
    report = fixture.parent / "privacy-expanded-review.json"
    if fixture.name != EXPANDED_PRIVACY_REPLAY or not report.is_file():
        return findings
    review = json.loads(report.read_text(encoding="utf-8-sig"))
    if review["submissions"] != len(posts):
        raise ValueError("the manual privacy review does not match the replay size")
    ordered = list(replay(posts))
    for item in review["likely_personal_email_exposures"]:
        key, position, note = item["replay_id"], item["position"], item["signal"]
        finding = findings.get(key)
        if (type(position) is not int or not 1 <= position <= len(ordered)
                or ordered[position - 1].post_id != key or ordered[position - 1].subreddit != item["community"]
                or finding is None or "email" not in finding.alerts or not isinstance(note, str) or not note.strip()):
            raise ValueError("a manually reviewed privacy case does not match the replay")
        findings[key] = replace(finding, review_note=redact_text(note))
    return findings


def prepare_audit(posts: list[Post]) -> tuple[list[Post], dict[str, Finding]]:
    findings = {}
    safe = []
    for original, display in zip(replay(posts), prepare(posts, [], show_subreddits=True)):
        result = scan(original.text)
        categories = tuple(sorted({match.category for match in result.matches}))
        alerts = tuple(sorted({match.category for match in result.alerts}))
        if categories:
            contexts = tuple(sorted({match.context for match in result.matches}))
            findings[display.post_id] = Finding(categories, alerts, contexts)
        safe.append(replace(display, text=redact_text(original.text, result), urls=()))
    return safe, findings


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    sidecar = args.output.with_suffix(".privacy.json")
    if args.archive.resolve() in {args.output.resolve(), sidecar.resolve()}:
        parser.error("output files must differ from the source archive")
    try:
        posts, findings = prepare_audit(load_posts(args.archive))
        args.output.write_text("".join(post.to_json() + "\n" for post in posts), encoding="utf-8")
        sidecar.write_text(json.dumps({"posts": len(posts), "findings": {key: asdict(value) for key, value in findings.items()}}),
                           encoding="utf-8")
    except (OSError, ValueError) as error:
        parser.exit(1, f"{parser.prog}: {error}\n")
    review = sum(bool(finding.alerts) for finding in findings.values())
    print(f"Screened {len(posts)} posts. Context suppressed {len(findings) - review} of {len(findings)} "
          f"pattern-matched posts and left {review} detector candidates.")


if __name__ == "__main__":
    main()
