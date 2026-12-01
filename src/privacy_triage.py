"""Prioritize archived contact matches for review using explicit ownership cues."""

import argparse
import json
import re
from collections import Counter, defaultdict
from enum import Enum

from .privacy import ContactContext, ContactMatch, PrivacyScan, scan
from .stream import Post, load_posts, replay


class ReviewTier(str, Enum):
    FIRST_PERSON = "first_person"
    TECHNICAL = "technical_or_quoted"
    UNCLEAR = "ownership_unclear"
    ILLUSTRATIVE = "illustrative_or_masked"
    SUPPRESSED = "context_suppressed"
    UNMATCHED = "unmatched"


_PLACEHOLDER = re.compile(
    r"(?:first[._-]?name|last[._-]?name|first[._-]?last|your[._-]?(?:name|email|address)|placeholder)",
)
_RESERVED_DOMAINS = {"example.com", "example.net", "example.org"}
_REPLACED = re.compile(r"\b(?:not (?:my|the) (?:actual|real) (?:name|email|address|number)|"
                       r"names? (?:have been )?changed|using (?:a )?(?:made-up|fake|example) (?:email|address|number))\b", re.I)
_ILLUSTRATIVE = re.compile(r"\b(?:e\.g\.?|for example|as an example|such as|placeholder|dummy)\s*[\s,:('`\[\"]*$", re.I)
_FENCE = re.compile(r"(?m)^ {0,3}(?:`{3,}|~{3,})")
_EMAIL_LABEL = r"(?:e-?mail(?: address)?|(?:account|login) (?:e-?mail|address)|address)"
_PHONE_LABEL = r"(?:(?:phone|telephone|mobile|cell)(?: number)?|number)"
_CONTACT_VERB = {"email": r"(?:e-?mail|reach|contact)", "phone": r"(?:call|text|reach|contact)"}
_OWNED = {name: re.compile(
    rf"\b(?:my\s+(?:(?:personal|own|actual|old|primary|current|alternate)\s+)?{label}\s*(?:is\b|was\b|[:=])"
    rf"|{_CONTACT_VERB[name]} me (?:at|on)\b)\s*[\s(`\[\"]*$", re.I,
) for name, label in (("email", _EMAIL_LABEL), ("phone", _PHONE_LABEL))}
_OWNED_SUFFIX = {name: re.compile(rf"^[\s)\]\"`]*\s+(?:is|was) my\s+(?:personal\s+)?{label}\b", re.I)
                 for name, label in (("email", _EMAIL_LABEL), ("phone", _PHONE_LABEL))}


def is_reserved_example_domain(host: str) -> bool:
    return host in _RESERVED_DOMAINS or host.endswith((".example", ".invalid", ".test"))


def match_tier(text: str, match: ContactMatch) -> ReviewTier:
    start, end = match.start, match.end
    before, after = text[max(0, start - 100):start], text[end:end + 100]
    line_start = text.rfind("\n", 0, start) + 1
    prefix = text[line_start:start][-100:]
    value = text[start:end].casefold()
    if match.category == "email":
        local, _, host = value.rpartition("@")
        placeholder = (
            is_reserved_example_domain(host)
            or _PLACEHOLDER.fullmatch(local) is not None
            or any(_PLACEHOLDER.fullmatch(part) for part in re.split(r"[._-]", local))
            or "***" in value
            or before.endswith("*")
        )
    else:
        placeholder = False
    if placeholder or _ILLUSTRATIVE.search(prefix) or _REPLACED.search(before + " " + after):
        return ReviewTier.ILLUSTRATIVE

    line = text[line_start:start]
    fenced = sum(1 for _ in _FENCE.finditer(text, 0, start)) % 2
    in_log = line.startswith(("    ", "\t")) or line.lstrip().startswith(">")
    if match.context == ContactContext.URL or fenced or in_log:
        return ReviewTier.TECHNICAL
    if _OWNED[match.category].search(prefix) or _OWNED_SUFFIX[match.category].match(after):
        return ReviewTier.FIRST_PERSON
    return ReviewTier.UNCLEAR


def review_tier(text: str, result: PrivacyScan | None = None) -> ReviewTier:
    result = scan(text) if result is None else result
    if not result.matches:
        return ReviewTier.UNMATCHED
    if not result.alerts:
        return ReviewTier.SUPPRESSED
    tiers = {match_tier(text, match) for match in result.alerts}
    return next(tier for tier in ReviewTier if tier in tiers)


def audit(posts: list[Post]) -> dict:
    counts: Counter[str] = Counter()
    cases: dict[str, list[int]] = defaultdict(list)
    for position, post in enumerate(replay(posts), 1):
        tier = review_tier(post.text)
        counts[tier.value] += 1
        if tier != ReviewTier.UNMATCHED:
            cases[tier.value].append(position)
    return {
        "posts": len(posts),
        "pattern_matches": len(posts) - counts[ReviewTier.UNMATCHED.value],
        "context_alerts": len(posts) - counts[ReviewTier.UNMATCHED.value] - counts[ReviewTier.SUPPRESSED.value],
        "counts": {tier.value: counts[tier.value] for tier in ReviewTier},
        "replay_positions": dict(cases),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", help="normalized local replay JSONL")
    args = parser.parse_args()
    try:
        report = audit(load_posts(args.archive))
    except (OSError, ValueError) as error:
        parser.exit(1, f"{parser.prog}: {error}\n")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
