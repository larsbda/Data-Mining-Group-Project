"""Count archived source-community comments around a Reddit cross-link."""

import argparse
import json
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .community_signals import Comment, load_comments, repeated_co_comments


@dataclass(frozen=True)
class ThreadActivity:
    source: str
    target: str
    interval_minutes: int
    linked_members: list[int]
    comparison_members: list[int]
    linked_identified: list[int]
    comparison_identified: list[int]
    comparisons_considered: int
    age_aligned: bool = False
    comments_screened: int = 0
    threads_screened: int = 0
    co_commenting_pairs: int = 0

    def __post_init__(self) -> None:
        series = self.linked_members, self.comparison_members, self.linked_identified, self.comparison_identified
        bins = len(self.linked_members)
        if type(self.interval_minutes) is not int or self.interval_minutes <= 0:
            raise ValueError("interval minutes must be a positive integer")
        if not bins or bins % 2 or any(len(row) != bins for row in series):
            raise ValueError("activity series need equal, nonempty before and after windows")
        if any(type(value) is not int or value < 0 for row in series for value in row):
            raise ValueError("activity counts must be nonnegative integers")
        if any(members > total for member_row, total_row in ((series[0], series[2]), (series[1], series[3]))
               for members, total in zip(member_row, total_row)):
            raise ValueError("source-member counts cannot exceed total counts")


def activity(
    comments: list[Comment], anchor: datetime, source: str, target: str, linked: str,
    comparison_ids: list[str], source_members: set[str], *, interval_minutes: int = 30, bins_each_side: int = 4,
    comparison_anchors: dict[str, datetime] | None = None,
) -> ThreadActivity:
    """Pick a comparison by pre-link volume and count both threads in equal bins."""
    if interval_minutes <= 0 or bins_each_side <= 0:
        raise ValueError("interval and bin count must be positive")
    if not comparison_ids or linked in comparison_ids:
        raise ValueError("provide at least one comparison thread distinct from the linked thread")
    threads = {thread: ([0] * (2 * bins_each_side), [0] * (2 * bins_each_side))
               for thread in (linked, *comparison_ids)}
    anchors = comparison_anchors or {}
    for comment in comments:
        if comment.thread not in threads or comment.subreddit.casefold() != target.casefold():
            continue
        offset = (comment.timestamp - anchors.get(comment.thread, anchor)).total_seconds()
        index = int(offset // (interval_minutes * 60)) + bins_each_side
        if 0 <= index < 2 * bins_each_side:
            members, identified = threads[comment.thread]
            members[index] += comment.author in source_members
            identified[index] += 1
    linked_members, linked_total = threads[linked]
    if not any(linked_total):
        raise ValueError("the linked thread has no identifiable comments in the supplied window")
    linked_before = sum(linked_total[:bins_each_side])
    comparison = min(comparison_ids, key=lambda thread: (abs(sum(threads[thread][1][:bins_each_side]) - linked_before), thread))
    comparison_members, comparison_total = threads[comparison]
    sample = [comment for comment in comments if comment.thread in threads and comment.subreddit.casefold() == target.casefold()]
    return ThreadActivity(source, target, interval_minutes, linked_members, comparison_members, linked_total, comparison_total,
                          len(set(comparison_ids)), bool(anchors), len(sample), len({comment.thread for comment in sample}),
                          len(repeated_co_comments(sample)))


def _history(paths: list[Path]) -> set[str]:
    return {
        row["key"].casefold()
        for path in paths
        for row in json.loads(path.read_text(encoding="utf-8-sig"))["data"]
        if isinstance(row["key"], str) and row["key"].strip() and not row["key"].startswith("[")
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-post", type=Path, required=True, help="Arctic Shift JSON with one cross-linking submission")
    parser.add_argument("--target", required=True, help="linked thread ID without the t3_ prefix")
    parser.add_argument("--target-subreddit", required=True)
    parser.add_argument("--comparison", action="append", required=True, help="candidate thread IDs, repeatable")
    parser.add_argument("--comments", type=Path, action="append", required=True, help="thread comment responses, repeatable")
    parser.add_argument("--source-history", type=Path, action="append", required=True, help="pre-event author aggregate responses")
    parser.add_argument("--target-history", type=Path, action="append", required=True, help="pre-event author aggregate responses")
    parser.add_argument("--thread-posts", type=Path, action="append", default=[], help="submission metadata to align comparisons by thread age")
    parser.add_argument("--hours", type=int, default=2, help="window length on each side of the event")
    parser.add_argument("--bin-minutes", type=int, default=30)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.hours <= 0 or args.bin_minutes <= 0 or (args.hours * 60) % args.bin_minutes:
        parser.error("positive bin minutes must divide the window length evenly")
    try:
        rows = json.loads(args.source_post.read_text(encoding="utf-8-sig"))["data"]
        if len(rows) != 1:
            raise ValueError("the source response must contain one cross-linking submission")
        source = rows[0]
        anchor = datetime.fromtimestamp(source["created_utc"], timezone.utc)
        members = _history(args.source_history) - _history(args.target_history)
        anchors = {}
        if args.thread_posts:
            creation = {
                row["id"].removeprefix("t3_"): row["created_utc"]
                for path in args.thread_posts
                for row in json.loads(path.read_text(encoding="utf-8-sig"))["data"]
                if row["subreddit"].casefold() == args.target_subreddit.casefold()
            }
            if any(thread not in creation for thread in (args.target, *args.comparison)):
                raise ValueError("thread metadata must include the target and every comparison in the target subreddit")
            age_seconds = source["created_utc"] - creation[args.target]
            if age_seconds < 0:
                raise ValueError("the cross-link predates the linked thread")
            anchors = {thread: anchor + timedelta(seconds=creation[thread] - creation[args.target]) for thread in args.comparison}
        result = activity(load_comments(args.comments), anchor, source["subreddit"].casefold(),
                          args.target_subreddit.casefold(), args.target, args.comparison, members,
                          interval_minutes=args.bin_minutes, bins_each_side=args.hours * 60 // args.bin_minutes,
                          comparison_anchors=anchors)
        inputs = [args.source_post, *args.comments, *args.source_history, *args.target_history, *args.thread_posts]
        if args.output.resolve() in {path.resolve() for path in inputs}:
            raise ValueError("output must differ from the input files")
        args.output.write_text(json.dumps(asdict(result), indent=2), encoding="utf-8")
    except (OSError, KeyError, TypeError, ValueError, OverflowError) as error:
        parser.exit(1, f"{parser.prog}: {error}\n")
    print(f"Wrote aggregate thread activity to {args.output}")


if __name__ == "__main__":
    main()
