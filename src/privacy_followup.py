"""Explain contact flags using the original, unredacted archived text."""

import argparse
import json
import re
from collections import Counter
from dataclasses import dataclass
from enum import Enum

from .privacy import ContactContext, ContactMatch, scan
from .privacy_triage import ReviewTier, is_reserved_example_domain, match_tier
from .stream import Post, load_posts


class Outcome(str, Enum):
    LIKELY_EXPOSURE = "likely_exposure"
    INCONCLUSIVE = "inconclusive"
    LIKELY_FALSE_POSITIVE = "likely_false_positive"


@dataclass(frozen=True)
class Decision:
    outcome: Outcome
    reason: str


_NUMBER_LABEL = re.compile(
    r"\b(?:error|result|return|exit|status|exception|event|incident|diagnostic)\s*"
    r"(?:code|id|number|no\.)\s*(?:is\b|was\b)?[\s:=#(\"'`]*[+−-]?$",
    re.I,
)
_MAIL_IDENTIFIER = re.compile(
    r"\b(?:message[- ]id|content[- ]id|session[- ]id|mime[- ]boundary)"
    r"\s*[:=][\s<(\"'`]*$",
    re.I,
)
_EXAMPLE_MAILBOX = re.compile(
    r"(?:first|last)(?:[._-]?(?:first|last|name)){1,2}"
    r"|(?:your[._-]?(?:name|email|address)|placeholder)",
)
_TEMPLATE_USER = re.compile(r"(?:user|name|email|someone|account|username)\d*")
_TEMPLATE_HOST = re.compile(r"(?:your[.-]?(?:company|domain)|domain|example)\d*\.")
_SAMPLE_CUE = re.compile(
    r"\b(?:e\.g\.?|for example|such as|e\.g|example (?:email|address|phone|number)|"
    r"(?:as an?|using a) (?:sample|example|placeholder)|(?:fake|dummy|placeholder) (?:email|address|number))"
    r"\s*[\s,:=\[(\"'`]*$",
    re.I,
)
_ALTERED_SUFFIX = re.compile(
    r"^[\s\])\"'`]*(?:\((?:mailto:|https?://)[^\s)]+\))?[\s\])\"'`]*"
    r"(?:\((?:fake|made[- ]up|redacted|anonymized|example|placeholder)\b|"
    r"[,—-]\s*(?:address|number|domain|names?) (?:changed|redacted|anonymized)\b)",
    re.I,
)
_PUBLIC_OFFER = re.compile(
    r"\b(?:available for (?:hire|freelance|tutoring)|for (?:any )?(?:assistance with|business inquiries)|"
    r"assignment help|tutoring services|business inquiries)\b",
    re.I,
)
_CONTACT_INVITE = re.compile(r"\b(?:email|reach|contact|call|text) me (?:at|on)\s*[:(\[]*\s*$", re.I)
_ADDRESS_OWNER = re.compile(
    r"\bmy\s+(?:(?:own|personal|work|primary|account|login)\s+)?(?:e-?mail(?: address)?|address|mailbox)"
    r"(?:\s*\([^\n()]{1,22}\))?\s*(?:is\b|was\b|[:,=]|\(|\[)\s*[\s\[(\"“'‘`]*$",
    re.I,
)
_WORK_LOGIN = re.compile(r"\bi (?:use|sign in (?:with|using)) (?:the )?(?:private|custom) domain for my work\s*\($", re.I)
_ACCOUNT_SUFFIX = re.compile(
    r"\b(?:is|was) for my (?:personal|work) account\b",
    re.I,
)
_ACCOUNT_CONTEXT = re.compile(r"\b(?:e-?mail|mailbox|account|sign[ -]in|log[ -]in)\b", re.I)
_SPECULATIVE_OWNER = re.compile(r"\b(?:if|whether) my\b[^.!?\n]{0,60}$", re.I)


def _example_email(value: str) -> bool:
    local, _, host = value.casefold().rpartition("@")
    return is_reserved_example_domain(host) or bool(_EXAMPLE_MAILBOX.fullmatch(local)) or (
        bool(_TEMPLATE_USER.fullmatch(local)) and bool(_TEMPLATE_HOST.match(host))
    )


def explain_match(text: str, match: ContactMatch) -> Decision:
    """Use exact spelling and nearby cues. Quoted context alone leaves ownership open."""
    start, end = match.start, match.end
    before = text[max(start - 110, 0):start]
    prefix = before.rsplit("\n", 1)[-1]
    suffix = text[end:end + 110].split("\n", 1)[0]
    value = text[start:end]
    false_positive = Outcome.LIKELY_FALSE_POSITIVE
    if match.category == "phone" and (_NUMBER_LABEL.search(before) or match.context == ContactContext.REFERENCE):
        return Decision(false_positive, "error_or_reference_number")
    if match.category == "email" and _MAIL_IDENTIFIER.search(before):
        return Decision(false_positive, "technical_email_shaped_identifier")
    if match.category == "email" and _example_email(value):
        return Decision(false_positive, "example_address_or_domain")
    if _SAMPLE_CUE.search(prefix) or _ALTERED_SUFFIX.match(suffix) or match.context == ContactContext.EXAMPLE:
        return Decision(false_positive, "explicit_example_or_replacement")
    if re.search(r"\*{2,}", value) or re.search(r"\*{2,}\\?$", prefix):
        return Decision(Outcome.INCONCLUSIVE, "partially_masked_value")
    if _CONTACT_INVITE.search(prefix) and _PUBLIC_OFFER.search(text[:250] + " " + suffix):
        return Decision(false_positive, "public_offer_or_contact")
    if match.context == ContactContext.PUBLIC:
        return Decision(false_positive, "public_offer_or_contact")

    tier = match_tier(text, match)
    if tier == ReviewTier.TECHNICAL:
        return Decision(Outcome.INCONCLUSIVE, "quoted_log_or_embedded_value")
    if _SPECULATIVE_OWNER.search(prefix):
        return Decision(Outcome.INCONCLUSIVE, "ownership_or_purpose_unclear")
    if tier == ReviewTier.FIRST_PERSON or (
        match.category == "email" and
        (_ADDRESS_OWNER.search(prefix) or _WORK_LOGIN.search(prefix) or
         (_ACCOUNT_CONTEXT.search(before) and _ACCOUNT_SUFFIX.search(suffix)))
    ):
        return Decision(Outcome.LIKELY_EXPOSURE, "first_person_account_or_contact")
    if match.context == ContactContext.DIGITS:
        return Decision(Outcome.INCONCLUSIVE, "unlabeled_digits")
    return Decision(Outcome.INCONCLUSIVE, "ownership_or_purpose_unclear")


def post_decision(decisions: list[Decision]) -> Decision:
    """Keep a post for review if any flagged value remains plausible."""
    for outcome in Outcome:
        for decision in decisions:
            if decision.outcome == outcome:
                return decision
    raise ValueError("a post decision requires at least one match")


def _distribution(by_post: list[Decision]) -> dict:
    counts = Counter(decision.outcome.value for decision in by_post)
    by_reason = {outcome.value: dict(Counter(decision.reason for decision in by_post if decision.outcome == outcome))
                 for outcome in Outcome}
    return {
        "posts": len(by_post),
        "outcomes": {outcome.value: counts[outcome.value] for outcome in Outcome},
        "reasons_by_outcome": by_reason,
    }


def audit(posts: list[Post]) -> dict:
    pattern_posts, survivors, originally_suppressed = [], [], []
    contact_types: Counter[str] = Counter()
    for post in posts:
        matches = scan(post.text).matches
        if not matches:
            continue
        decisions = [explain_match(post.text, match) for match in matches]
        pattern_posts.append(post_decision(decisions))
        contact_types["+".join(sorted({match.category for match in matches}))] += 1
        alerts = [decision for match, decision in zip(matches, decisions) if match.is_disclosure]
        if alerts:
            survivors.append(post_decision(alerts))
        else:
            originally_suppressed.append(pattern_posts[-1])
    return {
        "posts_screened": len(posts),
        "pattern_matches": _distribution(pattern_posts),
        "original_context_alerts": _distribution(survivors),
        "original_context_suppressed": _distribution(originally_suppressed),
        "pattern_posts_by_contact_type": dict(contact_types),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archives", nargs="+", help="normalized JSONL with original post text")
    args = parser.parse_args()
    try:
        posts = {post.post_id: post for archive in args.archives for post in load_posts(archive)}
        report = audit(list(posts.values()))
    except (OSError, ValueError) as error:
        parser.exit(1, f"{parser.prog}: {error}\n")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
