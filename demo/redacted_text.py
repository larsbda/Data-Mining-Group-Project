"""Display text with recognized personal identifiers masked."""

import re

from src.privacy import PrivacyScan, scan


_LINK = re.compile(r"(?:https?://|www\.)[^\s<>\[\]\"]+", re.IGNORECASE)
_HANDLE = re.compile(r"(?<![\w/])/?u/[a-z0-9_-]+", re.IGNORECASE)
_IP = re.compile(r"(?<![\w.])(?:\d{1,3}\.){3}\d{1,3}(?!\w|\.\d)")


def redact_text(text: str, result: PrivacyScan | None = None) -> str:
    result = result if result is not None else scan(text)
    spans = [(match.start, match.end, match.category.upper()) for match in result.matches]
    for pattern, category in ((_LINK, "LINK"), (_HANDLE, "ACCOUNT"), (_IP, "IP")):
        for match in pattern.finditer(text):
            end = match.start() + len(match[0].rstrip(".,!?;:)")) if category == "LINK" else match.end()
            spans.append((match.start(), end, category))

    merged: list[tuple[int, int, str]] = []
    for start, end, category in sorted(spans, key=lambda item: (item[0], -item[1])):
        if merged and start < merged[-1][1]:
            earlier_start, earlier_end, earlier_category = merged[-1]
            merged[-1] = (earlier_start, max(earlier_end, end), earlier_category)
        else:
            merged.append((start, end, category))

    parts = []
    cursor = 0
    for start, end, category in merged:
        parts.extend((text[cursor:start], f"[{category} REDACTED]"))
        cursor = end
    return "".join([*parts, text[cursor:]])
