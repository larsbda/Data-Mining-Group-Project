"""Compute groups and account placement before the archive replay starts."""

from collections import Counter, defaultdict
from colorsys import hsv_to_rgb
from dataclasses import dataclass

from src.coordination import Pair
from src.stream import Post

from .story_network import StoryNetwork


BACKGROUND_PER_COMMUNITY = 192


@dataclass(frozen=True)
class SharingGroup:
    number: int
    accounts: frozenset[str]
    pairs: frozenset[Pair]
    urls: int
    repeat_edges: int
    color: str
    featured_pair: Pair

    @property
    def label(self) -> str:
        return f"Group {self.number:02} · {len(self.accounts):,} accounts"


@dataclass(frozen=True)
class SharingLayout:
    groups: tuple[SharingGroup, ...]
    group_by_account: dict[str, SharingGroup]
    community_by_account: dict[str, str]
    background_accounts: frozenset[str]


def _group_color(number: int) -> str:
    hue = (0.56 + (number - 1) * 0.61803398875) % 1
    rgb = hsv_to_rgb(hue, 0.48 + (number % 3) * 0.09, 0.82)
    return "#" + "".join(f"{round(channel * 255):02x}" for channel in rgb)


def prepare_sharing_layout(posts: tuple[Post, ...]) -> SharingLayout:
    """Use the full archive for display groups while playback controls which links appear."""
    network = StoryNetwork()
    activity: dict[str, Counter[str]] = defaultdict(Counter)
    for post in posts:
        network.add(post)
        activity[post.author_id][post.subreddit] += 1

    community_by_account = {author: max(counts, key=counts.__getitem__) for author, counts in activity.items()}
    by_community: dict[str, list[str]] = defaultdict(list)
    for author, community in community_by_account.items():
        by_community[community].append(author)
    background = set()
    for authors in by_community.values():
        count = min(len(authors), BACKGROUND_PER_COMMUNITY)
        background.update(authors[index * len(authors) // count] for index in range(count))

    groups = []
    group_by_account = {}
    memberships = sorted(network.multi_story_groups(), key=lambda accounts: (-len(accounts), accounts[0]))
    for number, members in enumerate(memberships, 1):
        accounts = frozenset(members)
        pairs = [pair for pair in network.pair_posts if pair[0] in accounts]
        urls = {url for pair in pairs for url in network.pair_posts[pair]}
        repeat_edges = sum(len(network.pair_posts[pair]) >= 2 for pair in pairs)
        featured = min(pairs, key=lambda pair: (-len(network.pair_posts[pair]), pair))
        group = SharingGroup(number, accounts, frozenset(pairs), len(urls), repeat_edges, _group_color(number), featured)
        groups.append(group)
        group_by_account.update((author, group) for author in accounts)
    return SharingLayout(tuple(groups), group_by_account, community_by_account, frozenset(background))
