"""Find contact details and build masked previews of post text."""

import argparse
import json
import re
from dataclasses import asdict, dataclass
from enum import Enum
from typing import Literal

from .stream import load_posts, replay


ContactCategory = Literal["email", "phone"]


class ContactContext(str, Enum):
    PATTERN_ONLY = "Pattern only"
    PERSONAL = "Personal contact cue"
    PUBLIC = "Public contact cue"
    REFERENCE = "Reference number"
    DIGITS = "Digits without a phone cue"
    EXAMPLE = "Illustrative address"
    URL = "Address embedded in a link"
    UNKNOWN = "Contact ownership unclear"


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
_PHONE_LABEL = re.compile(
    r"\b(?:phone|telephone|mobile|cell|tel\.?)\s*(?:number\s*)?(?:is\b|[:=#])?\s*$",
    re.IGNORECASE,
)
_EXAMPLE_CUE = re.compile(r"\b(?:e\.g\.?|for example|such as)\s*[:,]?\s*$", re.IGNORECASE)
_EXAMPLE_DOMAIN = re.compile(
    r"\b(?:website|domain)\s+would be\s+(?:something\s+)?like\s+([a-z0-9-]+(?:\.[a-z0-9-]+)+)\b",
    re.IGNORECASE,
)
_URL = re.compile(r"(?:https?://|www\.)[^\s<>\[\]\"'`]+", re.IGNORECASE)
_SUPPRESSED = {ContactContext.PUBLIC, ContactContext.REFERENCE, ContactContext.DIGITS, ContactContext.EXAMPLE}


@dataclass(frozen=True)
class ContactMatch:
    category: ContactCategory
    start: int
    end: int
    is_disclosure: bool
    context: ContactContext = ContactContext.UNKNOWN


@dataclass(frozen=True)
class PrivacyScan:
    matches: tuple[ContactMatch, ...]
    redacted_text: str

    @property
    def alerts(self) -> tuple[ContactMatch, ...]:
        return tuple(match for match in self.matches if match.is_disclosure)


def _classify_context(text: str, start: int, end: int, category: ContactCategory,
                      example_domains: set[str], url_spans: tuple[tuple[int, int], ...]) -> ContactContext:
    prefix = text[max(0, start - 100):start]
    value = text[start:end]
    if category == "phone" and _REFERENCE.search(prefix):
        return ContactContext.REFERENCE
    if category == "email" and _EXAMPLE_CUE.search(prefix):
        return ContactContext.EXAMPLE
    if category == "email" and any(left <= start < right for left, right in url_spans):
        return ContactContext.URL

    clause = _CLAUSE_BOUNDARY.split(prefix)[-1]
    personal = max((cue.end() for cue in _PERSONAL.finditer(clause)), default=-1)
    public = max((cue.end() for cue in _PUBLIC_CONTACT.finditer(clause)), default=-1)
    if public > personal:
        return ContactContext.PUBLIC
    if personal >= 0:
        return ContactContext.PERSONAL
    if category == "email" and value.rsplit("@", 1)[-1].lower() in example_domains:
        return ContactContext.EXAMPLE
    if category == "phone" and value.isdecimal() and not _PHONE_LABEL.search(prefix):
        return ContactContext.DIGITS
    return ContactContext.UNKNOWN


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
    has_email = use_context and any(category == "email" for _, _, category in candidates)
    example_domains = {match[1].lower() for match in _EXAMPLE_DOMAIN.finditer(text)} if has_email else set()
    url_spans = tuple(match.span() for match in _URL.finditer(text)) if has_email else ()
    matches = []
    for start, negative_end, category in candidates:
        end = -negative_end
        if matches and start < matches[-1].end:
            continue
        context = (_classify_context(text, start, end, category, example_domains, url_spans)
                   if use_context else ContactContext.PATTERN_ONLY)
        matches.append(ContactMatch(category, start, end, context not in _SUPPRESSED, context))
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
