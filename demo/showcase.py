"""Offline showcase for synthetic and prepared archive replays."""

import argparse
import json
import math
import time
import tkinter as tk
from collections import Counter
from itertools import islice, pairwise
from pathlib import Path
from tkinter import ttk

from src.coordination import Match, Pair, connected_groups, normalize_url
from src.stream import Post, load_posts

from .evidence_view import duration, open_evidence_view
from .post_inspector import PostComparison, show_comparisons, show_redacted_post
from .prepare_evidence import EvidenceCase, load_cases
from .prepare_lead import ArchiveLead
from .prepare_replay import CAMPAIGN_REPLAY, FIXTURES, is_planted
from .privacy_audit import Finding, load_findings
from .session import ReplayClock, ReplayFrame, ReplaySession
from .stress_results import StressComparison, show_stress_results


SYNTHETIC_SCENARIOS = {
    "Viral burst": FIXTURES / "viral.jsonl",
    "Repeated coordination": FIXTURES / "coordination.jsonl",
}
LIVE_SPEED = 10
ARCHIVE_SPEED = 8 * 3600
MAX_ARCHIVE_IDLE_SECONDS = 0.8
LONG_ARCHIVE_TARGET_SECONDS = 36
CLOCK_REFRESH_MS = 40
MAX_POSTS_PER_TICK = 160
FEED_ROWS = 140
MAX_ARTICLE_ROWS = 12
CLUSTER_COLORS = ("#82e2c1", "#f4bb73", "#9bbaff")
STORY_GROUP_COLORS = ("#4f91c7", "#9272bc", "#648c7c", "#a88163")
BACKGROUND = "#111821"
PANEL = "#192430"
TEXT = "#edf3f9"
MUTED = "#acbfd1"
ACCENT = "#82e2c1"
LEAD_COLOR = "#ffc283"
LINE = "#354b60"
ACCOUNT_DOT = "#40556b"
RECENT_DOT = "#a1c5ef"
ARCHIVE_STORY_PREFIX = "story.example/archive/"


def _default_scenarios(interim: Path) -> dict[str, Path]:
    sharing = interim / "showcase-four-subreddits.jsonl"
    lead = interim / "showcase-real-lead.jsonl"
    privacy = next((path for path in (interim / "showcase-privacy-expanded.jsonl", interim / "showcase-privacy.jsonl")
                    if path.is_file() and path.with_suffix(".privacy.json").is_file()), None)
    if privacy is None or not all(path.is_file() for path in (sharing, lead, lead.with_suffix(".lead.json"))):
        return SYNTHETIC_SCENARIOS.copy()
    scenarios = {"Real sharing map": sharing}
    campaign = interim / CAMPAIGN_REPLAY
    if campaign.is_file():
        scenarios["12 shared articles"] = campaign
    scenarios.update({
        "Real archive lead": lead,
        "Live alert + redaction": SYNTHETIC_SCENARIOS["Repeated coordination"],
        "Real privacy audit": privacy,
    })
    return scenarios


class Showcase:
    def __init__(self, root: tk.Tk, fixture: Path | None = None, evidence: list[EvidenceCase] | None = None,
                 *, original_urls: bool = True) -> None:
        self.root = root
        self.evidence_cases = evidence
        self.evidence_window: tk.Toplevel | None = None
        self.original_urls = original_urls
        if fixture is None:
            interim = FIXTURES.parent.parent / "data" / "interim"
            self.scenarios = _default_scenarios(interim)
        else:
            self.scenarios = {"Archive showcase": fixture}
        self.scenario = tk.StringVar(value=next(iter(self.scenarios)))
        self.status = tk.StringVar()
        self.clock_display = tk.StringVar()
        self.clock_caption = tk.StringVar()
        self.privacy_status = tk.StringVar()
        self.evidence = tk.StringVar()
        self.graph_legend = tk.StringVar()
        self.selected_pair: Pair | None = None
        self.edges: dict[Pair, tuple[Match, ...]] = {}
        self.graph_edges: dict[int, Pair] = {}
        self.graph_articles: dict[int, str] = {}
        self.overview_nodes: dict[str, int] = {}
        self.overview_lanes: dict[str, int] = {}
        self.recent_dots: set[str] = set()
        self.graph_view: tuple[int, int] | None = None
        self.timer: str | None = None
        self.clock = ReplayClock(speed=LIVE_SPEED, duration_seconds=0.0)

        root.title("Reddit replay | AI3602 showcase")
        screen_width, screen_height = root.winfo_screenwidth(), root.winfo_screenheight()
        width = min(1120, screen_width - 48)
        height = min(720, screen_height - 90)
        x = (screen_width - width) // 2
        y = (screen_height - height - 44) // 2
        root.geometry(f"{width}x{height}+{x}+{y}")
        root.minsize(min(900, width), min(640, height))
        root.configure(background=BACKGROUND)
        self._style()
        self._build()
        self.reset()

    def _style(self) -> None:
        style = ttk.Style(self.root)
        style.theme_use("clam")
        style.configure("TFrame", background=BACKGROUND)
        style.configure("Panel.TFrame", background=PANEL)
        style.configure("TLabel", background=BACKGROUND, foreground=TEXT, font=("TkDefaultFont", 11))
        style.configure("Title.TLabel", font=("TkDefaultFont", 26, "bold"))
        style.configure("Clock.TLabel", foreground=ACCENT, font=("Consolas", 22, "bold"))
        style.configure("ClockCaption.TLabel", foreground=MUTED, font=("TkDefaultFont", 9))
        style.configure("Muted.TLabel", foreground=MUTED)
        style.configure("Panel.TLabel", background=PANEL)
        style.configure("PanelTitle.TLabel", background=PANEL, font=("TkDefaultFont", 13, "bold"))
        style.configure("Legend.TLabel", background=PANEL, foreground=MUTED, font=("TkDefaultFont", 9))
        style.configure("TButton", padding=(12, 7), background=LINE, foreground=TEXT, borderwidth=0)
        style.map("TButton", background=[("disabled", PANEL), ("active", "#315568")],
                  foreground=[("disabled", MUTED)])
        style.configure("TCombobox", padding=5, background=LINE, arrowcolor=TEXT)
        style.map("TCombobox", fieldbackground=[("readonly", PANEL)], foreground=[("readonly", TEXT)])
        style.configure("Treeview", background=PANEL, fieldbackground=PANEL, foreground=TEXT, rowheight=30, borderwidth=0)
        style.configure("Treeview.Heading", foreground=TEXT, background=LINE, bordercolor=PANEL, padding=(6, 4))
        style.map("Treeview", background=[("selected", "#315568")], foreground=[("selected", TEXT)])

    def _build(self) -> None:
        layout = ttk.Frame(self.root, padding=22)
        layout.pack(fill="both", expand=True)
        header = ttk.Frame(layout)
        header.pack(fill="x")
        ttk.Label(header, text="Reddit replay", style="Title.TLabel").pack(side="left")
        time_display = ttk.Frame(header)
        time_display.pack(side="right")
        ttk.Label(time_display, textvariable=self.clock_caption, style="ClockCaption.TLabel").pack(anchor="e")
        ttk.Label(time_display, textvariable=self.clock_display, style="Clock.TLabel", width=15, anchor="e").pack(anchor="e")

        controls = ttk.Frame(layout)
        controls.pack(fill="x", pady=(8, 12))
        if len(self.scenarios) > 1:
            choice = ttk.Combobox(controls, textvariable=self.scenario, values=tuple(self.scenarios), state="readonly", width=23)
            choice.pack(side="left", padx=(0, 8))
            choice.bind("<<ComboboxSelected>>", self.reset)
        self.play_button = ttk.Button(controls, text="Play", command=self.toggle_play)
        self.play_button.pack(side="left", padx=(0, 5))
        if len(self.scenarios) > 1:
            ttk.Button(controls, text="Next demo", command=self.next_scenario).pack(side="left", padx=(0, 5))
        if self.evidence_cases:
            ttk.Button(controls, text="Archive evidence", command=self.open_evidence).pack(side="left", padx=(5, 0))
        ttk.Label(controls, textvariable=self.status, style="Muted.TLabel").pack(side="right")

        body = ttk.Frame(layout)
        body.pack(fill="both", expand=True)
        body.columnconfigure(0, weight=2, uniform="body")
        body.columnconfigure(1, weight=3, uniform="body")
        body.rowconfigure(0, weight=1)

        feed_panel = ttk.Frame(body, padding=14, style="Panel.TFrame")
        feed_panel.grid(row=0, column=0, sticky="nsew", padx=(0, 7))
        ttk.Label(feed_panel, text="Post stream", style="PanelTitle.TLabel").pack(anchor="w", pady=(0, 8))
        feed_area = ttk.Frame(feed_panel, style="Panel.TFrame")
        feed_area.pack(fill="both", expand=True)
        self.feed = ttk.Treeview(feed_area, columns=("time", "author", "preview"), show="headings", selectmode="none")
        self.feed.heading("time", text="Replay time")
        self.feed.heading("author", text="Account")
        self.feed.heading("preview", text="Post preview")
        self.feed.column("time", width=100, minwidth=100, stretch=False)
        self.feed.column("author", width=100, minwidth=100, stretch=False)
        self.feed.column("preview", width=260, minwidth=110)
        self.feed.pack(side="left", fill="both", expand=True)
        scrollbar = ttk.Scrollbar(feed_area, orient="vertical", command=self.feed.yview)
        scrollbar.pack(side="right", fill="y")
        self.feed.configure(yscrollcommand=scrollbar.set)
        self.feed.tag_configure("disclosure", foreground=ACCENT)
        self.feed.tag_configure("planted", foreground="#f4bb73")
        self.feed.bind("<Double-1>", self._inspect_audit_row)

        privacy = ttk.Label(feed_panel, textvariable=self.privacy_status, style="Panel.TLabel", anchor="nw", justify="left")
        privacy.pack(fill="x", pady=(8, 0))
        privacy.bind("<Configure>", lambda event: privacy.configure(wraplength=event.width))

        graph_panel = ttk.Frame(body, padding=14, style="Panel.TFrame")
        graph_panel.grid(row=0, column=1, sticky="nsew", padx=(7, 0))
        self.panel_title = ttk.Label(graph_panel, text="Account graph", style="PanelTitle.TLabel")
        self.panel_title.pack(anchor="w")
        self.graph = tk.Canvas(graph_panel, background=PANEL, highlightthickness=0, height=130)
        self.graph.pack(fill="both", expand=True)
        self.graph.bind("<Configure>", self._draw_graph)
        self.graph.bind("<Button-1>", self._select_edge)
        ttk.Label(graph_panel, textvariable=self.graph_legend, style="Legend.TLabel").pack(anchor="w", pady=(0, 8))

        evidence = ttk.Label(graph_panel, textvariable=self.evidence, style="Panel.TLabel", anchor="nw", justify="left")
        evidence.pack(fill="x")
        evidence.bind("<Configure>", lambda event: evidence.configure(wraplength=event.width))
        actions = ttk.Frame(graph_panel, style="Panel.TFrame")
        actions.pack(fill="x")
        self.inspect_button = ttk.Button(actions, text="Inspect posts", command=self.inspect_posts)
        self.stress_button = ttk.Button(actions, text="Compare link rules", command=self.open_stress_results)
        self.publisher_button = ttk.Button(actions, text="Reveal publisher control", command=self.reveal_publisher_control)

    def next_scenario(self) -> None:
        options = tuple(self.scenarios)
        self.scenario.set(options[(options.index(self.scenario.get()) + 1) % len(options)])
        self.reset()

    def open_evidence(self) -> None:
        if not self.evidence_cases:
            return
        self._pause()
        self._update_controls()
        if self.evidence_window is not None and self.evidence_window.winfo_exists():
            self.evidence_window.lift()
            return
        self.evidence_window = tk.Toplevel(self.root)
        open_evidence_view(self.evidence_window, self.evidence_cases)

    def reset(self, _event: tk.Event | None = None) -> None:
        self._pause()
        fixture = self.scenarios[self.scenario.get()]
        posts = load_posts(fixture)
        sidecar = fixture.with_suffix(".lead.json")
        self.lead = ArchiveLead.load(sidecar, posts) if sidecar.is_file() else None
        self.publisher_control_revealed = False
        audit = fixture.with_suffix(".privacy.json")
        if self.scenario.get() == "Real privacy audit" and not audit.is_file():
            raise ValueError("the real privacy replay requires its .privacy.json sidecar")
        self.findings: dict[str, Finding] | None = load_findings(audit, posts) if audit.is_file() else None
        self.sharing_totals: tuple[int, int] | None = None
        self.stress_results = None
        evaluation = fixture.with_suffix(".evaluation.json")
        if self.findings is None and self.lead is None and evaluation.is_file():
            self.stress_results = StressComparison.load(evaluation, len(posts))
        self.privacy_counts: Counter[str] = Counter()
        self.audit_markers: list[tuple[int, bool]] = []
        self.audit_items: dict[int, int] = {}
        lookup = fixture.with_suffix(".urls.json")
        urls = {}
        if self.original_urls and self.findings is None and lookup.is_file():
            urls = json.loads(lookup.read_text(encoding="utf-8"))
        self.post_urls = urls.get("posts", {})
        self.story_urls = {} if "posts" in urls else urls
        previews = fixture.with_suffix(".posts.json")
        self.post_previews = json.loads(previews.read_text(encoding="utf-8")) if previews.is_file() else {}
        self.session = ReplaySession(posts)
        self.lead_posts = self._find_lead_posts()
        duration_seconds = self.session.duration_seconds
        self.archive_mode = len(self.session.posts) > 80 or duration_seconds >= 3600
        speed = ARCHIVE_SPEED if self.archive_mode else LIVE_SPEED
        if self.archive_mode:
            gaps = ((later.timestamp - earlier.timestamp).total_seconds() / speed
                    for earlier, later in pairwise(self.session.posts))
            estimated_seconds = sum(min(gap, MAX_ARCHIVE_IDLE_SECONDS) for gap in gaps)
            if estimated_seconds > 60:
                speed = math.ceil(duration_seconds / (LONG_ARCHIVE_TARGET_SECONDS * 3600)) * 3600
        self.clock = ReplayClock(speed=speed, duration_seconds=duration_seconds)
        pace = f"{speed // 3600} h/s" if self.archive_mode else f"{speed}×"
        self.clock_caption.set(f"Replay time · {pace}")
        communities = Counter(post.subreddit for post in self.session.posts if not is_planted(post))
        self.primary_communities = tuple(community for community, _ in communities.most_common(2))
        self.community_count = len(communities)
        self.community_indices = {name: index for index, (name, _) in enumerate(communities.most_common())}
        self.overview_positions = self._overview_positions()
        self.article_pair = None
        self.article_count = 0
        if self.archive_mode and self.findings is None and self.lead is None and len(self.overview_positions) == 2:
            a, b = sorted(self.overview_positions)
            links = {a: set(), b: set()}
            for post in posts:
                links[post.author_id].update(key for url in post.urls if (key := normalize_url(url)) is not None)
            if 0 < (shared := len(links[a] & links[b])) <= MAX_ARTICLE_ROWS:
                self.article_pair, self.article_count = (a, b), shared
        panel_title = "Shared articles" if self.article_pair else "Account graph"
        if self.findings is not None:
            panel_title = "Privacy audit"
        self.panel_title.configure(text=panel_title)
        self.graph_articles.clear()
        self.graph_view = None
        self.edges = {}
        self.selected_pair = None
        self.feed.delete(*self.feed.get_children())
        self.privacy_status.set("")
        self._refresh_graph()
        self._update_controls()

    def _update_controls(self) -> None:
        state = "Complete" if self.session.finished else "Playing" if self.clock.running else "Ready" if not self.session.position else "Paused"
        count = f"{self.session.position:,}/{len(self.session.posts):,} posts"
        self.status.set(f"{state} · {count}")
        clock = self._clock(self.clock.elapsed_seconds)
        if self.clock_display.get() != clock:
            self.clock_display.set(clock)
        action = "Pause" if self.clock.running else "Replay" if self.session.finished else "Play"
        self.play_button.configure(text=action)

    def toggle_play(self) -> None:
        if self.clock.running:
            self._pause()
        else:
            if self.session.finished:
                self.reset()
            if not self.session.finished:
                self.clock.resume(time.monotonic())
                self._tick()
        self._update_controls()

    def _pause(self) -> None:
        if self.timer is not None:
            self.root.after_cancel(self.timer)
            self.timer = None
        self.clock.pause()

    def _tick(self) -> None:
        self.timer = None
        now = time.monotonic()
        next_offset = self.session.next_offset_seconds
        if self.archive_mode and next_offset is not None:
            skipped = self.clock.skip_idle_gap(now, last_post=self.session.elapsed_seconds, next_post=next_offset,
                                               max_wait=MAX_ARCHIVE_IDLE_SECONDS)
            if skipped:
                self.clock_caption.set(f"Replay time · {self.clock.speed // 3600} h/s · Skipped {self._clock(skipped)} idle")
        due = self.clock.target(now)
        changed = False
        for frame in islice(self.session.advance_until(due), MAX_POSTS_PER_TICK):
            changed = True
            self._show_frame(frame)
            if self.archive_mode and is_planted(frame.post) and frame.privacy.alerts:
                self.clock.elapsed_seconds = self.session.elapsed_seconds
                self._pause()
                break
        if self.clock.running:
            next_offset = self.session.next_offset_seconds
            # A dense batch can take several frames. Keep the visible clock behind any pending posts.
            self.clock.elapsed_seconds = self.session.elapsed_seconds if next_offset is not None and next_offset <= due else due
            if self.session.finished:
                self._pause()
        if changed:
            rows = self.feed.get_children()
            if len(rows) > FEED_ROWS:
                self.feed.delete(*rows[:-FEED_ROWS])
            self.feed.see(rows[-1])
            self._refresh_graph()
        self._update_controls()
        if self.clock.running:
            self.timer = self.root.after(CLOCK_REFRESH_MS, self._tick)

    @staticmethod
    def _clock(seconds: float) -> str:
        days, remainder = divmod(int(seconds), 86400)
        clock = f"{remainder // 3600:02d}:{remainder // 60 % 60:02d}:{remainder % 60:02d}"
        return f"{days}d {clock}" if days else clock

    def _show_frame(self, frame: ReplayFrame) -> None:
        post = frame.post
        preview = " ".join(frame.privacy.redacted_text.split())
        planted = is_planted(post)
        summary = f"Planted · {preview}" if planted else preview
        finding = self.findings.get(post.post_id) if self.findings is not None else None
        live_alerts = frame.privacy.alerts if self.findings is None else ()
        tags = ("disclosure",) if live_alerts or (finding and finding.alerts) else ("planted",) if planted else ()
        timestamp = self._clock(self.session.elapsed_seconds)
        self.feed.insert("", "end", iid=str(self.session.position), values=(timestamp, post.author_id, summary), tags=tags)
        if live_alerts:
            categories = ", ".join(sorted({alert.category for alert in live_alerts}))
            self.privacy_status.set(f"Privacy alert · {post.author_id} · {categories}\n{preview}")
        if finding:
            self.privacy_counts["patterns"] += 1
            self.privacy_counts["alerts" if finding.alerts else "suppressed"] += 1
            self.privacy_counts.update(finding.categories)
            self.audit_markers.append((self.session.position, bool(finding.alerts)))
            self._show_audit_summary(post, finding, "Last contact pattern")
        self.edges = frame.edges

    def _show_audit_summary(self, post: Post, finding: Finding, label: str) -> None:
        preview = " ".join(post.text.split())
        if len(preview) > 160:
            preview = preview[:157].rsplit(" ", 1)[0] + "…"
        categories = ", ".join(finding.categories)
        self.privacy_status.set(f"{label} · {post.subreddit} · {categories}\n{finding.decision}\n{preview}")

    def _refresh_graph(self) -> None:
        if self.selected_pair not in self.edges and self.selected_pair not in self.session.stories.pair_posts:
            self.selected_pair = self.article_pair if self.article_pair in self.session.stories.pair_posts else None
            if self.lead and self.session.finished:
                self.selected_pair = self.lead.pair
        if self.session.finished and self.archive_mode and self.findings is None and self.lead is None and self.sharing_totals is None:
            self.sharing_totals = self.session.stories.sharing_counts()
        self._show_evidence()
        self._draw_graph()

    def _select_edge(self, _event: tk.Event) -> None:
        current = self.graph.find_withtag("current")
        if current and (article := self.graph_articles.get(current[0])) is not None:
            self.inspect_posts(article)
            return
        if self.findings is not None and current and current[0] in self.audit_items:
            self._inspect_audit_post(self.audit_items[current[0]])
            return
        pair = self.graph_edges.get(current[0]) if current else None
        if pair is not None:
            self.selected_pair = pair
            self._pause()
            self._update_controls()
            self._refresh_graph()

    def _inspect_audit_row(self, event: tk.Event) -> None:
        if self.findings is not None and (row := self.feed.identify_row(event.y)):
            self._inspect_audit_post(int(row))

    def _inspect_audit_post(self, position: int) -> None:
        post = self.session.posts[position - 1]
        self._pause()
        self._update_controls()
        if (finding := self.findings.get(post.post_id)) is not None:
            self._show_audit_summary(post, finding, "Selected contact pattern")
        preview = self._post_preview(post)
        if finding is not None:
            preview = f"{finding.decision}\n\n{preview}"
        show_redacted_post(self.root, preview)

    def reveal_publisher_control(self) -> None:
        self.publisher_control_revealed = True
        self._refresh_graph()

    def open_stress_results(self) -> None:
        if self.stress_results is not None:
            show_stress_results(self.root, self.stress_results)

    def _show_evidence(self) -> None:
        lead = self.lead
        lead_selected = lead is not None and self.session.finished and self.selected_pair == lead.pair
        matches = self.edges.get(self.selected_pair, ())
        stories = self.session.stories.pair_posts.get(self.selected_pair, {})
        if self.findings is None and (lead_selected or matches or stories):
            self.inspect_button.pack(side="left", padx=(0, 5), pady=(5, 0))
        else:
            self.inspect_button.pack_forget()
        if self.session.finished and self.stress_results is not None:
            self.stress_button.pack(side="left", pady=(5, 0))
        else:
            self.stress_button.pack_forget()
        if lead_selected and lead.publisher_matched is not None and not self.publisher_control_revealed:
            self.publisher_button.pack(side="left", pady=(5, 0))
        else:
            self.publisher_button.pack_forget()
        if self.findings is not None:
            self.evidence.set("Click a timeline mark or double-click a stream row to read the redacted post.")
            return
        if self.article_pair:
            self.evidence.set("Click an article to compare its two posts." if stories else "Play to see each shared article appear.")
            return
        if lead and lead_selected and self.lead_posts:
            lines = ["Archive review lead · Different articles from one publisher"]
            for account, articles in zip(lead.pair, lead.articles):
                displayed = ", ".join(articles[:4])
                if len(articles) > 4:
                    displayed += f" and {len(articles) - 4} more"
                lines.append(f"{account} · Story IDs {displayed}")
            gap = min(abs((a.timestamp - b.timestamp).total_seconds())
                      for a in self.lead_posts[0] for b in self.lead_posts[1])
            lines.append(f"Closest gap between different articles: {duration(gap)}")
            controls = [("Subreddit + day", lead.subreddit_day)]
            matched = lead.publisher_matched if self.publisher_control_revealed else None
            if matched is not None:
                controls.append(("Subreddit + day + publisher mix", matched))
            total = len(self.session.posts)
            for label, result in controls:
                line = f"{label} · {result.equal_or_stronger}/{result.trials} shuffles matched or exceeded the lead"
                if result.shufflable_posts is not None:
                    line += f" · {result.shufflable_posts}/{total} posts shufflable"
                lines.append(line)
            if matched is not None:
                if matched.same_pair_ties == matched.trials:
                    lines.append("The same pair kept its score in every run. The publisher counts were held fixed.")
                else:
                    lines.append("Lead remains unusual under both controls." if matched.unusual
                                 else "Lead falls within the publisher-matched baseline.")
            elif lead.publisher_matched is not None:
                lines.append("Compare the score after holding publisher use fixed.")
            lines.append(f"{len(self.session.link_pairs)} live alert pairs")
            self.evidence.set("\n".join(lines))
            return
        if not matches:
            if stories and self.selected_pair:
                details = [f"{self._story_name(url)} · {self._gap(*stories[url])} apart"
                           for url in sorted(stories)[:3]]
                self.evidence.set("\n".join([f"{' ↔ '.join(self.selected_pair)} · {len(stories)} shared URL(s)", *details]))
            elif self.lead:
                self.evidence.set("The retrospective result appears when the archive finishes.")
            elif self.sharing_totals is not None:
                shared, repeated = self.sharing_totals
                self.evidence.set(f"{shared:,} URLs shared by multiple accounts\n"
                                  f"{repeated:,} account pairs shared two or more URLs")
            else:
                overlap = self.session.stories.community_overlap.most_common(1)
                if overlap:
                    (first, second), count = overlap[0]
                    totals = self.session.stories.community_story_counts
                    union = totals[first] + totals[second] - count
                    self.evidence.set(f"Most shared URLs · {first} ↔ {second}\n{count} shared out of {union:,} distinct URLs ({count / union:.1%})")
                else:
                    self.evidence.set("Select an edge to inspect the shared links.")
            return
        lines = []
        lines.append(" ↔ ".join((matches[0].first.author_id, matches[0].second.author_id)))
        for match in matches[-2:]:
            when = self._post_time(match.second)
            gap = (match.second.timestamp - match.first.timestamp).total_seconds()
            stories = ", ".join(self._story_name(url) for url in match.urls) if self.archive_mode else ", ".join(match.urls)
            lines.append(f"+{when} · {gap:g}s apart · {stories}")
        self.evidence.set("\n".join(lines))

    def _find_lead_posts(self) -> tuple[list[Post], list[Post]] | None:
        if self.lead is None:
            return None
        first, second = self.lead.articles
        a, b = self.lead.pair
        return (
            [post for post in self.session.posts if post.author_id == a and any(
                url.rsplit("/", 1)[-1] in first for url in post.urls)],
            [post for post in self.session.posts if post.author_id == b and any(
                url.rsplit("/", 1)[-1] in second for url in post.urls)],
        )

    @staticmethod
    def _gap(first: Post, second: Post) -> str:
        return duration((second.timestamp - first.timestamp).total_seconds())

    def _post_time(self, post: Post) -> str:
        elapsed = (post.timestamp - self.session.posts[0].timestamp).total_seconds()
        return self._clock(elapsed)

    def _post_preview(self, post: Post, *, evidence: tuple[str, ...] = ()) -> str:
        when = f"Replay +{self._post_time(post)}"
        stories = ", ".join(self._story_name(url) for url in post.urls)
        metadata = " · ".join(part for part in (post.subreddit, when, stories) if part)
        preview = self.post_previews.get(post.post_id, post.text)
        if self.findings is None and post.post_id.startswith("archive-") and post.post_id not in self.post_previews:
            preview = f"Archived text unavailable.\n{preview}"
        return "\n\n".join((metadata, *self._evidence_links(post, evidence), preview))

    def _evidence_links(self, post: Post, evidence: tuple[str, ...]) -> list[str]:
        if not self.original_urls or not evidence:
            return []
        blocks = []
        posted = self.post_urls.get(post.post_id, {})
        for url in post.urls:
            key = normalize_url(url)
            if key is None or key not in evidence:
                continue
            if key.startswith(ARCHIVE_STORY_PREFIX):
                story = key.removeprefix(ARCHIVE_STORY_PREFIX)
                if story in posted:
                    blocks.append("\n".join((f"Story {story} · Posted URL", *posted[story])))
                elif story in self.story_urls:
                    blocks.append("\n".join((f"Story {story} · Observed URL variants", *self.story_urls[story])))
            else:
                blocks.append(f"Posted URL\n{url}")
        return blocks

    def inspect_posts(self, article: str | None = None) -> None:
        pair = self.selected_pair
        if pair is None:
            return
        self._pause()
        self._update_controls()
        if self.lead and self.lead_posts and self.session.finished and pair == self.lead.pair:
            separator = "\n\n────────────────────\n\n"
            columns = []
            for posts, articles in zip(self.lead_posts, self.lead.articles):
                evidence = tuple(f"{ARCHIVE_STORY_PREFIX}{story}" for story in articles)
                columns.append(separator.join(self._post_preview(post, evidence=evidence) for post in posts))
            show_comparisons(self.root, [PostComparison(
                "Different articles · same publisher", pair, (columns[0], columns[1]),
            )])
            return

        matches = self.edges.get(pair, ())
        stories = self.session.stories.pair_posts.get(pair, {})
        if article is not None:
            show_comparisons(self.root, [self._compare_posts(pair, *stories[article], (article,))])
            return
        active = {url for match in matches for url in match.urls}
        comparisons = [self._compare_posts(pair, match.first, match.second, match.urls) for match in reversed(matches)]
        comparisons.extend(self._compare_posts(pair, *stories[url], (url,)) for url in sorted(stories.keys() - active))
        show_comparisons(self.root, comparisons)

    def _compare_posts(self, pair: Pair, first: Post, second: Post, stories: tuple[str, ...]) -> PostComparison:
        by_account = {post.author_id: self._post_preview(post, evidence=stories) for post in (first, second)}
        names = ", ".join(map(self._story_name, stories))
        return PostComparison(f"{names} · {self._gap(first, second)} apart", pair,
                              (by_account[pair[0]], by_account[pair[1]]))

    def _overview_positions(self) -> dict[str, tuple[float, float]]:
        # Use first-appearance order and fixed coordinates so incoming nodes never move existing dots.
        authors = tuple(dict.fromkeys(post.author_id for post in self.session.posts))
        positions = {}
        golden_angle = math.pi * (3 - math.sqrt(5))
        for index, author in enumerate(authors):
            radius = math.sqrt((index + 0.5) / len(authors))
            angle = index * golden_angle
            positions[author] = (0.5 + 0.46 * radius * math.cos(angle), 0.5 + 0.43 * radius * math.sin(angle))
        return positions

    @staticmethod
    def _story_name(url: str) -> str:
        key = url.removeprefix("https://")
        if key.startswith(ARCHIVE_STORY_PREFIX):
            return f"Story {key.removeprefix(ARCHIVE_STORY_PREFIX)}"
        return key.removeprefix("story.example/planted/").capitalize()

    def _draw_edges(self, positions: dict[str, tuple[float, float]], colors: dict[str, str]) -> None:
        for pair in self.edges:
            (x1, y1), (x2, y2) = (positions[author] for author in pair)
            stroke = TEXT if pair == self.selected_pair else colors.get(pair[0], ACCENT)
            matches = self.edges[pair]
            strength = len({url for match in matches for url in match.urls})
            cross_subreddit = any(match.first.subreddit != match.second.subreddit for match in matches)
            dash = (7, 4) if cross_subreddit else ()
            edge = self.graph.create_line(
                x1, y1, x2, y2, fill=stroke, width=min(6, 2 + strength), activewidth=8, dash=dash, tags="overlay",
            )
            self.graph_edges[edge] = pair

    def _draw_overview(self, width: int, height: int, story_groups: list[list[str]]) -> None:
        recent = set(self.session.recent_authors)
        colors = {
            author: CLUSTER_COLORS[index % len(CLUSTER_COLORS)]
            for index, group in enumerate(connected_groups(self.edges))
            for author in group
        }

        story_colors = {author: STORY_GROUP_COLORS[index % len(STORY_GROUP_COLORS)]
                        for index, group in enumerate(story_groups) for author in group}

        def position(author: str) -> tuple[float, float]:
            x, y = self.overview_positions[author]
            if self.community_count == 2:
                lane = self.overview_lanes[author]
                left, right = self._lane_bounds(lane, width)
                return left + 8 + x * (right - left - 16), 32 + y * max(1, height - 44)
            if self.community_count > 2:
                left, top, right, bottom = self._tile_bounds(self.overview_lanes[author], width, height)
                return left + x * (right - left), top + 19 + y * max(1, bottom - top - 19)
            return x * width, y * height

        moved = set()
        if self.community_count == 2:
            left, right = self.primary_communities
            for author, memberships in self.session.communities_by_author.items():
                lane = 0 if memberships == {left} else 2 if memberships == {right} else 1
                if self.overview_lanes.get(author) != lane:
                    self.overview_lanes[author] = lane
                    moved.add(author)
        elif self.community_count > 2:
            for author, counts in self.session.community_post_counts.items():
                community = counts.most_common(1)[0][0]
                lane = self.community_indices[community]
                if self.overview_lanes.get(author) != lane:
                    self.overview_lanes[author] = lane
                    moved.add(author)
        for author in moved | (self.session.authors_seen - self.overview_nodes.keys()):
            x, y = position(author)
            bounds = (x - 2, y - 2, x + 2, y + 2)
            if author in self.overview_nodes:
                self.graph.coords(self.overview_nodes[author], *bounds)
            else:
                self.overview_nodes[author] = self.graph.create_oval(*bounds, fill=ACCOUNT_DOT, outline="", tags="account-dot")
        for author in recent ^ self.recent_dots:
            fill = RECENT_DOT if author in recent else ACCOUNT_DOT
            self.graph.itemconfigure(self.overview_nodes[author], fill=fill)
        self.recent_dots = recent

        for a, b in self.session.stories.pair_posts.keys() - self.edges.keys():
            selected = self.selected_pair == (a, b)
            color = TEXT if selected else story_colors.get(a, LINE)
            edge = self.graph.create_line(*position(a), *position(b), fill=color, width=2 if selected else 1,
                                          activewidth=5, tags=("overlay", "story-link"))
            self.graph_edges[edge] = (a, b)
        if self.session.stories.pair_posts:
            self.graph.tag_lower("story-link", "account-dot")
        for author, color in story_colors.items():
            if author not in colors:
                x, y = position(author)
                self.graph.create_oval(x - 3, y - 3, x + 3, y + 3, fill=color, outline="", tags="overlay")

        positions = {author: position(author) for author in colors}
        self._draw_edges(positions, colors)
        for author, (x, y) in positions.items():
            color = colors[author]
            self.graph.create_oval(x - 6, y - 6, x + 6, y + 6, fill=PANEL, outline=color, width=2, tags="overlay")
            self.graph.create_oval(x - 3, y - 3, x + 3, y + 3, fill=color, outline="", tags="overlay")

        if self.lead and self.session.finished:
            a, b = self.lead.pair
            first, second = position(a), position(b)
            matched = self.lead.publisher_matched if self.publisher_control_revealed else None
            color = MUTED if matched is not None and not matched.unusual else LEAD_COLOR
            edge = self.graph.create_line(*first, *second, fill=color, width=4, activewidth=7, tags="overlay")
            self.graph_edges[edge] = self.lead.pair
            for author, (x, y) in ((a, first), (b, second)):
                self.graph.create_oval(x - 6, y - 6, x + 6, y + 6, fill=color, outline=PANEL, tags="overlay")
                self.graph.create_text(x, y + 15, text=author, fill=color, tags="overlay")

    @staticmethod
    def _lane_bounds(lane: int, width: int) -> tuple[float, float]:
        boundaries = (0, 0.37, 0.63, 1)
        return boundaries[lane] * width + 3, boundaries[lane + 1] * width - 3

    def _draw_lanes(self, width: int, height: int) -> None:
        left, right = self.primary_communities
        for lane, title in enumerate((left, "Both", right)):
            x1, x2 = self._lane_bounds(lane, width)
            self.graph.create_rectangle(x1, 5, x2, height - 8, fill=BACKGROUND, outline=LINE)
            self.graph.create_text((x1 + x2) / 2, 19, text=title, fill=MUTED, width=max(1, x2 - x1 - 8))

    def _tile_bounds(self, index: int, width: int, height: int) -> tuple[float, float, float, float]:
        columns = math.ceil(math.sqrt(self.community_count))
        rows = math.ceil(self.community_count / columns)
        x, y = index % columns, index // columns
        cell_width, cell_height = width / columns, height / rows
        return x * cell_width + 3, y * cell_height + 3, (x + 1) * cell_width - 3, (y + 1) * cell_height - 3

    def _draw_graph(self, _event: tk.Event | None = None) -> None:
        canvas = self.graph
        width, height = canvas.winfo_width(), canvas.winfo_height()
        if width <= 1 or height <= 1:
            return
        if self.findings is not None:
            self._draw_privacy_audit(width, height)
            return
        if self.article_pair is not None:
            self._draw_article_matches(width, height, self.article_pair)
            return
        view = (width, height)
        if self.graph_view != view:
            canvas.delete("all")
            self.graph_view = view
            self.overview_nodes.clear()
            self.overview_lanes.clear()
            self.recent_dots.clear()
            if self.community_count == 2:
                self._draw_lanes(width, height)
            elif self.community_count > 2:
                for community, index in self.community_indices.items():
                    left, top, right, bottom = self._tile_bounds(index, width, height)
                    canvas.create_rectangle(left, top, right, bottom, fill=BACKGROUND, outline=LINE)
                    canvas.create_text((left + right) / 2, top + 13, text=community, fill=MUTED)
        canvas.delete("overlay")
        self.graph_edges.clear()
        seen = len(self.session.authors_seen)
        groups = len(connected_groups(self.edges))
        story_groups = self.session.stories.multi_story_groups()
        legend = f"{seen:,} accounts · {len(story_groups)} shared-story groups · {groups} alert clusters"
        if self.lead and self.session.finished:
            legend = f"{seen:,} accounts · Archive review lead"
        self.graph_legend.set(legend)
        if not seen:
            canvas.create_text(width / 2, height / 2, text="Play to watch accounts arrive", fill=MUTED, tags="overlay")
            return
        self._draw_overview(width, height, story_groups)

    def _draw_article_matches(self, width: int, height: int, pair: Pair) -> None:
        canvas = self.graph
        canvas.delete("all")
        self.graph_edges.clear()
        self.graph_articles.clear()
        stories = self.session.stories.pair_posts.get(pair, {})
        seen = self.session.authors_seen
        self.graph_legend.set(f"{len(stories)} / {self.article_count} articles matched · {len(seen)} accounts")

        center = width / 2
        header = 27
        bottom = height - 5
        step = min(32, max(1, (bottom - header) / self.article_count))
        rails = 10, width - 10
        communities = width * 0.21, width * 0.79
        half_card = min(72, width * 0.18)
        account_colors = CLUSTER_COLORS[:2]
        for account, x, rail, color in zip(pair, communities, rails, account_colors):
            active = account in seen
            canvas.create_text(x, 12, text=account, fill=color if active else MUTED,
                               font=("Segoe UI", 10, "bold"))
            canvas.create_line(rail, header, rail, header + step * self.article_count, fill=LINE)
        canvas.create_text(center, 12, text="Shared URL · posting gap", fill=MUTED, font=("Segoe UI", 9))

        for index, (article, (earlier, later)) in enumerate(stories.items()):
            y = header + (index + 0.5) * step
            first, second = (earlier, later) if earlier.author_id == pair[0] else (later, earlier)
            label = f"{self._story_name(article)} · {self._gap(earlier, later)}"
            row = [
                canvas.create_line(rails[0], y, rails[1], y, fill=LINE, activefill=MUTED, width=2),
                canvas.create_rectangle(center - half_card, y - step / 2 + 2,
                                        center + half_card, y + step / 2 - 2,
                                        fill=BACKGROUND, outline=LINE, activeoutline=ACCENT, tags="article-card"),
                canvas.create_text(center, y, text=label, fill=TEXT, activefill=ACCENT, font=("Segoe UI", 9, "bold")),
            ]
            for post, x, color in zip((first, second), communities, account_colors):
                row.append(canvas.create_rectangle(x - 55, y - step / 2 + 2, x + 55, y + step / 2 - 2,
                                                   fill=PANEL, outline=""))
                row.append(canvas.create_text(x, y, text=post.subreddit, fill=color, font=("Segoe UI", 9)))
            self.graph_articles.update((item, article) for item in row)

    def _draw_privacy_audit(self, width: int, height: int) -> None:
        canvas = self.graph
        canvas.delete("all")
        self.graph_edges.clear()
        self.audit_items.clear()
        counts = self.privacy_counts
        reviewed, total = self.session.position, len(self.session.posts)
        self.graph_legend.set(f"{reviewed:,} of {total:,} archived posts reviewed")

        def label(x: float, y: float, text: str, size: int, color: str = TEXT) -> None:
            canvas.create_text(x, y, text=text, fill=color, anchor="w", font=("Segoe UI", size, "bold" if size >= 18 else "normal"))

        left, right = 20, width - 20
        label(left, height * 0.12, f"{reviewed:,}", 31, TEXT)
        label(left, height * 0.23, "Posts screened", 11, MUTED)
        progress_y = height * 0.31
        canvas.create_rectangle(left, progress_y, right, progress_y + 7, fill=LINE, outline="")
        if reviewed and total:
            canvas.create_rectangle(left, progress_y, left + (right - left) * reviewed / total, progress_y + 7, fill=ACCENT, outline="")
        for position, alerted in self.audit_markers:
            x = left + (right - left) * position / total
            marker = canvas.create_line(x, progress_y - 6, x, progress_y + 13,
                                        fill=LEAD_COLOR if alerted else TEXT, width=3, activewidth=7)
            self.audit_items[marker] = position

        summaries = (("Pattern-matched posts", counts["patterns"], TEXT),
                     ("Detector candidates", counts["alerts"], ACCENT),
                     ("Suppressed by context", counts["suppressed"], MUTED))
        for index, (title, count, color) in enumerate(summaries):
            y = height * (0.45 + index * 0.15)
            label(left, y, title, 13, color)
            canvas.create_text(right, y, text=f"{count:,}", anchor="e", fill=color, font=("Segoe UI", 22, "bold"))
            canvas.create_line(left, y + 20, right, y + 20, fill=LINE)
        label(left, height * 0.94, f"Email patterns: {counts['email']:,}   ·   Phone patterns: {counts['phone']:,}", 10, MUTED)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fixture", type=Path, help="open one demo-safe replay JSONL file")
    # Older launch commands already select the default playlist.
    parser.add_argument("--playlist", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--original-urls", action=argparse.BooleanOptionalAction, default=True,
                        help="show posted URLs in the edge inspector when available (default: on)")
    parser.add_argument("--evidence", type=Path, help="add the archive evidence view using an aliased evidence export")
    args = parser.parse_args()
    root = tk.Tk()
    try:
        evidence = load_cases(args.evidence) if args.evidence else None
        Showcase(root, args.fixture, evidence, original_urls=args.original_urls)
    except (OSError, ValueError, KeyError, TypeError) as error:
        root.destroy()
        parser.exit(1, f"{parser.prog}: {error}\n")
    root.mainloop()


if __name__ == "__main__":
    main()
