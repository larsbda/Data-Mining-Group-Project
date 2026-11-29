"""Export a privacy replay with redacted archived text and contact categories."""

import argparse
import json
from dataclasses import asdict, dataclass, replace
from pathlib import Path

from src.privacy import scan
from src.stream import Post, load_posts, replay

from .prepare_replay import prepare
from .redacted_text import redact_text


@dataclass(frozen=True)
class Finding:
    categories: tuple[str, ...]
    alerts: tuple[str, ...]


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
        findings[key] = Finding(categories, alerts)
    return findings


def prepare_audit(posts: list[Post]) -> tuple[list[Post], dict[str, Finding]]:
    findings = {}
    safe = []
    for original, display in zip(replay(posts), prepare(posts, [], show_subreddits=True)):
        result = scan(original.text)
        categories = tuple(sorted({match.category for match in result.matches}))
        alerts = tuple(sorted({match.category for match in result.alerts}))
        if categories:
            findings[display.post_id] = Finding(categories, alerts)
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
    print(f"Reviewed {len(posts)} posts, found contact patterns in {len(findings)}, "
          f"and raised {sum(bool(finding.alerts) for finding in findings.values())} possible-disclosure alerts.")


if __name__ == "__main__":
    main()
