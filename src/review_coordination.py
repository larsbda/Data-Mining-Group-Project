"""Review archived posts for longer-term similarities between accounts."""

import argparse
import json
import re
from collections import defaultdict, deque
from dataclasses import asdict, dataclass
from datetime import timedelta
from itertools import combinations, groupby

from .benchmark_coordination import resolve_cohort_authors
from .coordination import Pair, normalize_url
from .stream import Post, load_posts, replay


_URL = re.compile(r"https?://\S+", re.IGNORECASE)
_WORD = re.compile(r"[^\W_]+")
Shingle = tuple[str, str]
Feature = tuple[str, ...]


@dataclass(frozen=True)
class ReviewConfig:
    window_days: int = 14
    max_link_authors: int = 5
    max_shingle_authors: int = 15
    min_text_words: int = 6
    min_text_similarity: float = 0.8
    use_text: bool = True
    rapid_link_hours: int | None = None


@dataclass(frozen=True)
class Evidence:
    earlier: Post
    later: Post
    links: tuple[str, ...]
    text_similarity: float | None

    @property
    def post_ids(self) -> frozenset[str]:
        return frozenset((self.earlier.post_id, self.later.post_id))


@dataclass(frozen=True)
class Candidate:
    pair: Pair
    links: tuple[str, ...]
    text_matches: int
    evidence: tuple[Evidence, ...]

    @property
    def rank(self) -> tuple[int, int]:
        return len(self.links) + self.text_matches, len(self.links)


def _shingles(text: str, min_words: int) -> set[Shingle]:
    words = _WORD.findall(_URL.sub(" ", text).casefold())
    return set(zip(words, words[1:])) if len(words) >= min_words else set()


def _independent_text_matches(pair: Pair, evidence: tuple[Evidence, ...]) -> int:
    """Find the maximum number of text matches that use each post only once."""
    neighbors: dict[str, set[str]] = defaultdict(set)
    for item in evidence:
        if item.text_similarity is not None:
            left, right = item.earlier, item.later
            if left.author_id != pair[0]:
                left, right = right, left
            neighbors[left.post_id].add(right.post_id)

    right_matches: dict[str, str] = {}
    left_matches: dict[str, str] = {}
    for start in neighbors:
        frontier = deque([start])
        previous: dict[str, str] = {}
        while frontier:
            left = frontier.popleft()
            for right in neighbors[left] - previous.keys():
                previous[right] = left
                partner = right_matches.get(right)
                if partner is not None:
                    frontier.append(partner)
                    continue
                # Reassign the alternating path to add one pair of matched posts.
                endpoint: str | None = right
                while endpoint is not None:
                    owner = previous[endpoint]
                    prior_endpoint = left_matches.get(owner)
                    right_matches[endpoint] = owner
                    left_matches[owner] = endpoint
                    endpoint = prior_endpoint
                frontier.clear()
                break
    return len(left_matches)


def _best_window(
    pair: Pair, matches: list[Evidence], window: timedelta, *, require_distinct_posts: bool,
) -> Candidate | None:
    recent: deque[Evidence] = deque()
    best = None
    for end, group in groupby(matches, key=lambda item: item.later.timestamp):
        recent.extend(group)
        cutoff = end - window
        while recent[0].later.timestamp < cutoff:
            recent.popleft()
        active = tuple(item for item in recent if item.earlier.timestamp >= cutoff)
        if len(active) < 2:
            continue

        links = tuple(sorted({link for item in active for link in item.links}))
        if require_distinct_posts and not any(
            left.post_ids.isdisjoint(right.post_ids) and len(set(left.links + right.links)) >= 2
            for left, right in combinations(active, 2)
        ):
            continue
        text_matches = _independent_text_matches(pair, active)
        if len(links) < 2 and text_matches < 2:
            combined = bool(links and text_matches) and any(
                link_item.post_ids.isdisjoint(text_item.post_ids)
                for link_item in active if link_item.links
                for text_item in active if text_item.text_similarity is not None
            )
            if not combined:
                continue
        candidate = Candidate(pair, links, text_matches, active)
        if best is None or candidate.rank > best.rank:
            best = candidate
    return best


def review(posts: list[Post], config: ReviewConfig = ReviewConfig()) -> list[Candidate]:
    """Rank account pairs with multiple supporting signals in one review window."""
    if config.window_days < 1:
        raise ValueError("the review window must be at least one day")
    if min(config.max_link_authors, config.max_shingle_authors, config.min_text_words) < 2:
        raise ValueError("author caps and minimum text length must be at least two")
    if not 0 < config.min_text_similarity <= 1:
        raise ValueError("minimum text similarity must be greater than zero and at most one")
    if config.rapid_link_hours is not None and config.rapid_link_hours < 1:
        raise ValueError("the rapid link gap must be at least one hour")
    ordered = list(replay(posts))
    window = timedelta(days=config.window_days)
    rapid = timedelta(hours=config.rapid_link_hours) if config.rapid_link_hours is not None else None
    links = [{key for url in post.urls if (key := normalize_url(url)) is not None} for post in ordered]
    text = [_shingles(post.text, config.min_text_words) if config.use_text and rapid is None else set()
            for post in ordered]
    feature_authors: dict[Feature, set[str]] = defaultdict(set)
    features = []
    for post, post_links, post_text in zip(ordered, links, text):
        keys = {("url", link) for link in post_links} | {("text", *shingle) for shingle in post_text}
        features.append(keys)
        for key in keys:
            feature_authors[key].add(post.author_id)

    usable_features = {
        key for key, authors in feature_authors.items()
        if 2 <= len(authors) <= (config.max_link_authors if key[0] == "url" else config.max_shingle_authors)
    }
    index: dict[Feature, deque[int]] = defaultdict(deque)
    evidence: dict[Pair, list[Evidence]] = defaultdict(list)
    for current, post in enumerate(ordered):
        cutoff = post.timestamp - (window if rapid is None else min(window, rapid))
        neighbors: set[int] = set()
        keys = features[current] & usable_features
        for key in keys:
            recent = index[key]
            while recent and ordered[recent[0]].timestamp < cutoff:
                recent.popleft()
            neighbors.update(recent)
            recent.append(current)
        for previous in sorted(neighbors):
            earlier = ordered[previous]
            if earlier.author_id == post.author_id:
                continue
            shared = tuple(sorted(link for link in links[current] & links[previous] if ("url", link) in usable_features))
            overlap = text[current] & text[previous]
            similarity = len(overlap) / len(text[current] | text[previous]) if overlap else 0.0
            text_match = similarity >= config.min_text_similarity and any(("text", *pair) in usable_features for pair in overlap)
            if shared or text_match:
                first, second = sorted((earlier.author_id, post.author_id))
                evidence[first, second].append(Evidence(earlier, post, shared, similarity if text_match else None))

    candidates = [
        candidate for pair, matches in evidence.items()
        if (candidate := _best_window(pair, matches, window, require_distinct_posts=rapid is not None)) is not None
    ]
    return sorted(candidates, key=lambda candidate: (-candidate.rank[0], -candidate.rank[1], candidate.pair))


def _record(candidate: Candidate, cohort: set[str] | None) -> dict:
    result = {
        "pair": candidate.pair,
        "distinct_rare_links": len(candidate.links),
        "independent_text_matches": candidate.text_matches,
        "evidence": [
            {
                "post_ids": [item.earlier.post_id, item.later.post_id],
                "timestamps": [item.earlier.timestamp.isoformat(), item.later.timestamp.isoformat()],
                "gap_seconds": (item.later.timestamp - item.earlier.timestamp).total_seconds(),
                "shared_links": item.links,
                "text_similarity": item.text_similarity,
            }
            for item in candidate.evidence
        ],
    }
    if cohort is not None:
        result["cohort_accounts"] = sum(author in cohort for author in candidate.pair)
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("fixture", help="normalized archive JSONL")
    parser.add_argument("--cohort", help="optional cohort replay from the same source, matched by post ID")
    parser.add_argument("--window-days", type=int, default=ReviewConfig.window_days)
    parser.add_argument("--links-only", action="store_true", help="review rare links without text similarity")
    parser.add_argument(
        "--rapid-link-hours", type=int, help="require two distinct rare URLs shared within this gap on four posts",
    )
    args = parser.parse_args()
    config = ReviewConfig(
        window_days=args.window_days, use_text=not (args.links_only or args.rapid_link_hours is not None),
        rapid_link_hours=args.rapid_link_hours,
    )
    try:
        posts = load_posts(args.fixture)
        cohort = None
        if args.cohort:
            cohort_ids = {post.post_id for post in load_posts(args.cohort)}
            cohort = resolve_cohort_authors(cohort_ids, posts)
        candidates = [_record(candidate, cohort) for candidate in review(posts, config)]
    except (OSError, ValueError, OverflowError) as error:
        parser.exit(1, f"{parser.prog}: {error}\n")

    report = {
        "settings": asdict(config),
        "posts": len(posts),
        "posts_with_usable_text": sum(bool(_shingles(post.text, config.min_text_words)) for post in posts),
        "candidate_count": len(candidates),
        "candidates": candidates,
    }
    if cohort is not None:
        report["candidate_counts_by_cohort_accounts"] = {
            count: sum(record["cohort_accounts"] == count for record in candidates) for count in range(3)
        }
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
