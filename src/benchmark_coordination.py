"""Measure fixed coordination rules against an externally identified account set."""

import argparse
import json
from collections import Counter, defaultdict
from itertools import combinations

from .coordination import CoordinationDetector, normalize_url
from .stream import Post, load_posts, replay


def resolve_cohort_authors(cohort_ids: set[str], mixed: list[Post]) -> set[str]:
    """Use stable post IDs to recover cohort membership in the mixed import."""
    if not cohort_ids:
        raise ValueError("the cohort has no recovered posts")
    if cohort_ids - {post.post_id for post in mixed}:
        raise ValueError("the mixed replay must contain every cohort post ID")

    return {post.author_id for post in mixed if post.post_id in cohort_ids}


def benchmark(cohort: list[Post], mixed: list[Post]) -> dict:
    cohort_ids = {post.post_id for post in cohort}
    cohort_authors = resolve_cohort_authors(cohort_ids, mixed)
    by_link: dict[str, set[str]] = defaultdict(set)
    cohort_link_posts = 0
    coobserved_accounts = set()
    gap, window, min_links = 5, 60, 2
    detector = CoordinationDetector(gap_seconds=gap, window_seconds=window, min_shared_links=min_links)
    flagged_pairs = set()
    for post in replay(mixed):
        if post.author_id in cohort_authors:
            links = {key for url in post.urls if (key := normalize_url(url)) is not None}
            cohort_link_posts += bool(links)
            for link in links:
                by_link[link].add(post.author_id)
        else:
            coobserved_accounts.add(post.author_id)
        flagged_pairs.update(detector.update(post))

    within = {pair for pair in flagged_pairs if cohort_authors.issuperset(pair)}
    touching = {pair for pair in flagged_pairs if not cohort_authors.isdisjoint(pair)}
    shared_link_counts = Counter(pair for authors in by_link.values() for pair in combinations(sorted(authors), 2))
    return {
        "settings": {"gap_seconds": gap, "window_seconds": window, "distinct_links_required": min_links},
        "replay_posts": len(mixed),
        "recovered_cohort_posts": len(cohort_ids),
        "observed_cohort_accounts": len(cohort_authors),
        "observed_background_accounts": len(coobserved_accounts),
        "cohort_posts_with_links": cohort_link_posts,
        "links_shared_by_multiple_cohort_accounts_without_time_limit": sum(len(authors) > 1 for authors in by_link.values()),
        "cohort_pairs_sharing_at_least_two_links_without_time_limit": sum(count >= min_links for count in shared_link_counts.values()),
        "flagged_pairs_with_two_cohort_accounts": len(within),
        "flagged_pairs_with_one_cohort_account": len(touching - within),
        "flagged_pairs_with_no_cohort_accounts": len(flagged_pairs - touching),
        "cohort_accounts_in_within_cohort_alerts": len({account for pair in within for account in pair}),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cohort", help="normalized JSONL containing the recovered cohort posts")
    parser.add_argument("--mixed", help="combined JSONL from one import of the cohort and background")
    args = parser.parse_args()
    try:
        cohort = load_posts(args.cohort)
        mixed = load_posts(args.mixed) if args.mixed else cohort
        result = benchmark(cohort, mixed)
    except (OSError, ValueError) as error:
        parser.exit(1, f"{parser.prog}: {error}\n")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
