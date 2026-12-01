"""Package the current offline showcase and prepared assets in a portable ZIP."""

import argparse
import json
from dataclasses import asdict, replace
from pathlib import Path
from tempfile import NamedTemporaryFile
from zipfile import ZIP_DEFLATED, ZipFile

from src.stream import load_posts

from .prepare_replay import CAMPAIGN_REPLAY
from .privacy_audit import EXPANDED_PRIVACY_REPLAY, load_replay_findings


ROOT = Path(__file__).resolve().parents[1]
PACKAGE = "AI3602-showcase"
SHARING_ASSETS = (
    "showcase-four-subreddits.jsonl",
    "showcase-four-subreddits.posts.json",
    "showcase-four-subreddits.urls.json",
)
PRIVACY_REPLAYS = (EXPANDED_PRIVACY_REPLAY, "showcase-privacy.jsonl")


def _portable_privacy_assets(path: Path) -> tuple[str, str]:
    posts = load_posts(path)
    findings = load_replay_findings(path, posts)
    rows = []
    for post in posts:
        finding = findings.get(post.post_id)
        text = "Archived post · Showcase summary"
        if finding is not None:
            markers = ", ".join(f"[{category.upper()} REDACTED]" for category in finding.categories)
            text += f"\nContact patterns masked · {markers}"
            if finding.review_note:
                text += f"\n{finding.review_note}"
        rows.append(replace(post, text=text, urls=()).to_json())
    sidecar = json.dumps({"posts": len(posts), "findings": {key: asdict(value) for key, value in findings.items()}})
    return "\n".join(rows) + "\n", sidecar


def build_bundle(output: Path, *, root: Path = ROOT) -> None:
    if output.suffix.casefold() != ".zip":
        raise ValueError("choose a .zip output filename")
    interim = root / "data" / "interim"
    privacy = next((interim / name for name in PRIVACY_REPLAYS
                    if (interim / name).is_file() and (interim / name).with_suffix(".privacy.json").is_file()), None)
    assets = [interim / name for name in SHARING_ASSETS]
    missing = [asset.name for asset in assets if not asset.is_file()]
    if privacy is None:
        missing.extend((PRIVACY_REPLAYS[0], "showcase-privacy-expanded.privacy.json"))
    if missing:
        raise ValueError(f"prepare the showcase assets in data/interim first: {', '.join(missing)}")

    source = [root / name for name in ("README.md", "COURSE_PROJECT_ARRANGEMENTS.md", "requirements.txt", ".gitignore")]
    for folder in ("src", "demo", "tests"):
        source.extend(sorted((root / folder).glob("*.py")))
    source.extend(sorted((root / "demo" / "fixtures").glob("*.jsonl")))
    slides = root / "poster" / "slides.html"
    if slides.is_file():
        source.append(slides)
        source.extend(sorted((slides.parent / "charts").glob("*.png")))
    case = interim / CAMPAIGN_REPLAY
    campaign = (case, case.with_suffix(".urls.json"), case.with_suffix(".posts.json"))
    if all(path.is_file() for path in campaign):
        assets.extend(campaign)
    privacy_text, privacy_findings = _portable_privacy_assets(privacy)
    output.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=output.parent, suffix=".zip", delete=False) as temporary:
        staging = Path(temporary.name)
    try:
        with ZipFile(staging, "w", compression=ZIP_DEFLATED) as archive:
            for path in (*source, *assets):
                archive.write(path, f"{PACKAGE}/{path.relative_to(root).as_posix()}")
            archive.writestr(f"{PACKAGE}/{privacy.relative_to(root).as_posix()}", privacy_text)
            archive.writestr(f"{PACKAGE}/{privacy.with_suffix('.privacy.json').relative_to(root).as_posix()}",
                             privacy_findings)
        staging.replace(output)
    finally:
        staging.unlink(missing_ok=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "output" / f"{PACKAGE}.zip", help="destination ZIP file")
    args = parser.parse_args()
    try:
        build_bundle(args.output)
    except (KeyError, OSError, TypeError, ValueError) as error:
        parser.exit(1, f"{parser.prog}: {error}\n")
    print(f"Wrote {args.output.resolve()}")


if __name__ == "__main__":
    main()
