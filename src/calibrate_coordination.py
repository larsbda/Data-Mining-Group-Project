"""Compare archive coordination candidates with a matched shuffle baseline."""

import argparse
import json
import random
from collections import defaultdict
from dataclasses import dataclass, replace
from datetime import datetime, timedelta

from .benchmark_coordination import resolve_cohort_authors
from .community_signals import DomainMatch, rare_domain_sharing
from .coordination import Pair
from .review_coordination import Candidate, ReviewConfig, review
from .stream import Post, load_posts


@dataclass(frozen=True)
class RankedPair:
    pair: Pair
    rare_links: int
    text_matches: int
    domains: int
    domain_articles: int

    @property
    def rank(self) -> tuple[int, int, int]:
        return self.rare_links + self.text_matches, self.domains, self.domain_articles


def _supports(candidate: Candidate, domain: DomainMatch, window: timedelta) -> bool:
    end = datetime.fromisoformat(domain.window_end)
    if any(item.earlier.timestamp < end - window or item.later.timestamp > end for item in candidate.evidence):
        return False
    links = set(candidate.links)
    return all(set(articles) - links for articles in domain.articles_by_account)


def rank_pairs(posts: list[Post]) -> list[RankedPair]:
    config = ReviewConfig()
    window = timedelta(days=config.window_days)
    specific = {item.pair: item for item in review(posts, config)}
    domains: dict[Pair, list[DomainMatch]] = defaultdict(list)
    for item in rare_domain_sharing(posts, window_days=config.window_days):
        candidate = specific.get(item.accounts)
        if candidate is None or _supports(candidate, item, window):
            domains[item.accounts].append(item)
    ranked = []
    for pair in specific.keys() | domains.keys():
        candidate = specific.get(pair)
        support = domains.get(pair, [])
        breadth = max((len(set(a) | set(b)) for a, b in (item.articles_by_account for item in support)), default=0)
        ranked.append(RankedPair(pair, len(candidate.links) if candidate else 0, candidate.text_matches if candidate else 0,
                                 len(support), breadth))
    return sorted(ranked, key=lambda item: (-item.rank[0], -item.rank[1], -item.rank[2], item.pair))


def compare_with_shuffles(posts: list[Post], *, trials: int = 199, seed: int = 3602, cohort: set[str] | None = None) -> dict:
    if trials < 1:
        raise ValueError("shuffle trials must be positive")
    strata = defaultdict(list)
    for index, post in enumerate(posts):
        strata[post.subreddit.casefold(), post.timestamp.date()].append(index)
    blocks = [indices for indices in strata.values() if len({posts[index].author_id for index in indices}) > 1]
    randomizer = random.Random(seed)
    observed = rank_pairs(posts)
    null_best = []
    for _ in range(trials):
        shuffled = posts.copy()
        for indices in blocks:
            authors = [posts[index].author_id for index in indices]
            randomizer.shuffle(authors)
            for index, author in zip(indices, authors):
                shuffled[index] = replace(posts[index], author_id=author)
        candidates = rank_pairs(shuffled)
        null_best.append(candidates[0].rank if candidates else (0, 0, 0))

    records = []
    for item in observed:
        exceedances = sum(strength >= item.rank for strength in null_best)
        empirical_p = (exceedances + 1) / (trials + 1)
        record = {
            "pair": item.pair,
            "rare_links": item.rare_links,
            "independent_text_matches": item.text_matches,
            "supporting_domains": item.domains,
            "max_distinct_articles_on_one_domain": item.domain_articles,
            "shuffles_with_an_equal_or_stronger_pair": exceedances,
            "empirical_p_against_shuffled_maximum": empirical_p,
            "unusual_under_shuffle_baseline": empirical_p <= 0.05,
        }
        if cohort is not None:
            record["cohort_accounts"] = sum(author in cohort for author in item.pair)
        records.append(record)
    return {"posts": len(posts), "posts_in_shufflable_blocks": sum(map(len, blocks)), "trials": trials, "seed": seed,
            "candidates": records}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("fixture", help="normalized archive JSONL")
    parser.add_argument("--cohort", help="cohort replay, matched by stable post ID")
    parser.add_argument("--trials", type=int, default=199)
    args = parser.parse_args()
    try:
        posts = load_posts(args.fixture)
        cohort = resolve_cohort_authors({post.post_id for post in load_posts(args.cohort)}, posts) if args.cohort else None
        result = compare_with_shuffles(posts, trials=args.trials, cohort=cohort)
    except (OSError, ValueError, OverflowError) as error:
        parser.exit(1, f"{parser.prog}: {error}\n")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
