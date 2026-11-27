"""Find contact details and build masked previews of post text."""

import argparse
import json
import re
from dataclasses import asdict, dataclass
from typing import Literal

from .stream import load_posts, replay


ContactCategory = Literal["email", "phone"]

_EMAIL = re.compile(
    r"(?<![\w.%+@-])[a-z0-9.!#$%&'*+/=?^_`{|}~-]{1,64}"
    r"@[a-z0-9](?:[a-z0-9-]*[a-z0-9])?"
    r"(?:\.[a-z0-9](?:[a-z0-9-]*[a-z0-9])?)*\.[a-z]{2,63}"
    r"(?![\w@-]|\.[\w-])",
    re.IGNORECASE | re.ASCII,
)
_PHONE = re.compile(
    r"(?<![\w+])(?:\+?1[ .-]?)?(?:\([2-9][0-9]{2}\)[ .-]?|[2-9][0-9]{2}[ .-]?)"
    r"[2-9][0-9]{2}[ .-]?[0-9]{4}(?![\w@-])"
)
_PATTERNS: tuple[tuple[ContactCategory, re.Pattern[str]], ...] = (
    ("email", _EMAIL),
    ("phone", _PHONE),
)
_CLAUSE_BOUNDARY = re.compile(r"[.!?]\s+|[;\r\n]")
_PERSONAL = re.compile(
    r"\b(?:my (?:personal )?(?:e-?mail|phone|(?:cell|mobile)(?: number)?|number)"
    r"|(?:call|text|e-?mail|reach|contact) me)\b",
    re.IGNORECASE,
)
_PUBLIC_CONTACT = re.compile(
    r"\b(?:customer (?:support|service)|help ?desk|(?:support|office) (?:e-?mail|phone|line|number)"
    r"|(?:contact|call|e-?mail) (?:our |the )?(?:support|reception))\b",
    re.IGNORECASE,
)
_REFERENCE = re.compile(
    r"\b(?:order|ticket|tracking|reference)\s*(?:id|number|no\.?)?\s*[:#]?\s*$",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class ContactMatch:
    category: ContactCategory
    start: int
    end: int
    is_disclosure: bool


@dataclass(frozen=True)
class PrivacyScan:
    matches: tuple[ContactMatch, ...]
    redacted_text: str

    @property
    def alerts(self) -> tuple[ContactMatch, ...]:
        return tuple(match for match in self.matches if match.is_disclosure)


def _is_disclosure(text: str, start: int, category: ContactCategory) -> bool:
    # Prefer the last cue in the same clause. An unlabeled contact is an alert.
    prefix = text[max(0, start - 100):start]
    if category == "phone" and _REFERENCE.search(prefix):
        return False
    prefix = _CLAUSE_BOUNDARY.split(prefix)[-1]
    personal = max((cue.end() for cue in _PERSONAL.finditer(prefix)), default=-1)
    public = max((cue.end() for cue in _PUBLIC_CONTACT.finditer(prefix)), default=-1)
    return personal >= public


def _redact(text: str, matches: tuple[ContactMatch, ...]) -> str:
    parts = []
    cursor = 0
    for match in matches:
        parts.extend((text[cursor:match.start], f"[{match.category.upper()} REDACTED]"))
        cursor = match.end
    parts.append(text[cursor:])
    return "".join(parts)


def scan(text: str, *, use_context: bool = True) -> PrivacyScan:
    """Return original-text spans and a preview masking every recognized contact."""
    candidates = sorted(
        (match.start(), -match.end(), category)
        for category, pattern in _PATTERNS
        for match in pattern.finditer(text)
    )
    matches = []
    for start, negative_end, category in candidates:
        end = -negative_end
        if matches and start < matches[-1].end:
            continue
        matches.append(ContactMatch(
            category, start, end, not use_context or _is_disclosure(text, start, category),
        ))
    spans = tuple(matches)
    return PrivacyScan(spans, _redact(text, spans))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("fixture", help="replay JSONL file")
    parser.add_argument("--patterns-only", action="store_true", help="alert on every pattern match")
    args = parser.parse_args()

    try:
        for post in replay(load_posts(args.fixture)):
            result = scan(post.text, use_context=not args.patterns_only)
            if result.alerts:
                print(json.dumps({
                    "post_id": post.post_id,
                    "timestamp": post.timestamp.isoformat(),
                    "alerts": [asdict(alert) for alert in result.alerts],
                    "redacted_text": result.redacted_text,
                }))
    except (OSError, ValueError) as error:
        parser.exit(1, f"{parser.prog}: {error}\n")


if __name__ == "__main__":
    main()
