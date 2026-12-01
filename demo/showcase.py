"""Offline showcase for synthetic and prepared archive replays."""

import argparse
import json
import math
import time
import tkinter as tk
from collections import Counter
from collections.abc import Callable, Iterable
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
from .privacy_audit import ActivityTimeline, EXPANDED_PRIVACY_REPLAY, Finding, load_replay_findings
from .session import ReplayClock, ReplayFrame, ReplaySession
from .sharing_map import SharingGroup, prepare_sharing_layout


ALERT_COMPARISON_REPLAY = FIXTURES / "alert-contrast.jsonl"
ALERT_COMPARISON_CONTEXT = {
    ("Alder", "Birch"): ("Planted coordination", "Two simulated accounts shared two links on a common schedule."),
    ("Cedar", "Dune"): ("Benign syndication", "Two independent simulated feeds reposted the same public notices."),
}
SYNTHETIC_SCENARIOS = {
    "Viral burst": FIXTURES / "viral.jsonl",
    "Live alert + redaction": ALERT_COMPARISON_REPLAY,
}
LIVE_SPEED = 10
ARCHIVE_SPEED = 8 * 3600
SHARING_MAP_TARGET_SECONDS = 11
PRIVACY_AUDIT_TARGET_SECONDS = 12
SHARING_MAP_REPLAY = "showcase-four-subreddits.jsonl"
ARCHIVE_GRAPH_REDRAW_INTERVAL = 0.1
SHARING_MAP_DOT_RADIUS = 1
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


def _faint_link(color: str) -> str:
    channels = []
    for index in (1, 3, 5):
        foreground = int(color[index:index + 2], 16)
        background = int(PANEL[index:index + 2], 16)
        channels.append(f"{round(0.52 * foreground + 0.48 * background):02x}")
    return "#" + "".join(channels)


def _default_scenarios(interim: Path) -> dict[str, Path]:
    sharing = interim / SHARING_MAP_REPLAY
    privacy = next((path for path in (interim / EXPANDED_PRIVACY_REPLAY, interim / "showcase-privacy.jsonl")
                    if path.is_file() and path.with_suffix(".privacy.json").is_file()), None)
    if privacy is None or not sharing.is_file():
        return SYNTHETIC_SCENARIOS.copy()
    scenarios = {"Real sharing map": sharing}
    campaign = interim / CAMPAIGN_REPLAY
    if campaign.is_file():
        scenarios["12 shared articles"] = campaign
    scenarios.update({
        "Live alert + redaction": ALERT_COMPARISON_REPLAY,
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
        self.overview_fills: dict[str, str] = {}
        self.overview_links: dict[Pair, tuple[int, str, int]] = {}
        self.sharing_points: dict[str, tuple[float, float]] = {}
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
        graph_header = ttk.Frame(graph_panel, style="Panel.TFrame")
        graph_header.pack(fill="x")
        self.panel_title = ttk.Label(graph_header, text="Account graph", style="PanelTitle.TLabel")
        self.panel_title.pack(side="left")
        self.group_picker = ttk.Combobox(graph_header, width=21, state="disabled")
        self.group_picker.bind("<<ComboboxSelected>>", self._select_sharing_group)
        self.graph = tk.Canvas(graph_panel, background=PANEL, highlightthickness=0, height=130)
        self.graph.pack(fill="both", expand=True)
        self.graph.bind("<Configure>", self._draw_graph)
        self.graph.bind("<Button-1>", self._select_edge)
        ttk.Label(graph_panel, textvariable=self.graph_legend, style="Legend.TLabel").pack(anchor="w", pady=(0, 8))

        evidence_area = ttk.Frame(graph_panel, style="Panel.TFrame")
        evidence_area.pack(fill="x")
        self.evidence_label = ttk.Label(evidence_area, textvariable=self.evidence, style="Panel.TLabel",
                                        anchor="nw", justify="left")
        self.evidence_label.bind("<Configure>", lambda event: self.evidence_label.configure(wraplength=event.width))
        self.map_evidence = ttk.Frame(evidence_area, style="Panel.TFrame")
        self.map_details = tk.Text(self.map_evidence, width=1, height=5, wrap="word", state="disabled",
                                   font=("TkDefaultFont", 11), background=BACKGROUND, foreground=TEXT,
                                   borderwidth=0, highlightthickness=0, padx=7, pady=4)
        self.map_details.pack(side="left", fill="x", expand=True)
        details_scroll = ttk.Scrollbar(self.map_evidence, orient="vertical", command=self.map_details.yview)
        details_scroll.pack(side="right", fill="y")
        self.map_details.configure(yscrollcommand=details_scroll.set)
        actions = ttk.Frame(graph_panel, style="Panel.TFrame")
        actions.pack(fill="x")
        self.inspect_button = ttk.Button(actions, text="Inspect posts", command=self.inspect_posts)
        self.publisher_button = ttk.Button(actions, text="Reveal publisher control", command=self.reveal_publisher_control)
        self.likely_button = ttk.Button(actions, text="Show likely disclosures", command=self._inspect_next_likely)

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
        self.is_sharing_map = fixture.name == SHARING_MAP_REPLAY
        self.is_alert_comparison = fixture.name == ALERT_COMPARISON_REPLAY.name
        self.revealed_alert_pairs: set[Pair] = set()
        sidecar = fixture.with_suffix(".lead.json")
        self.lead = ArchiveLead.load(sidecar, posts) if sidecar.is_file() else None
        self.publisher_control_revealed = False
        audit = fixture.with_suffix(".privacy.json")
        if self.scenario.get() == "Real privacy audit" and not audit.is_file():
            raise ValueError("the real privacy replay requires its .privacy.json sidecar")
        self.findings: dict[str, Finding] | None = load_replay_findings(fixture, posts) if audit.is_file() else None
        self.sharing_totals: tuple[int, int] | None = None
        self.privacy_counts: Counter[str] = Counter()
        self.audit_markers: list[tuple[float, int, Finding]] = []
        self.audit_items: dict[int, int] = {}
        self.audit_cursor: int | None = None
        self.selected_audit_position = 0
        lookup = fixture.with_suffix(".urls.json")
        urls = {}
        if self.original_urls and self.findings is None and lookup.is_file():
            urls = json.loads(lookup.read_text(encoding="utf-8"))
        self.post_urls = urls.get("posts", {})
        self.story_urls = {} if "posts" in urls else urls
        previews = fixture.with_suffix(".posts.json")
        self.post_previews = json.loads(previews.read_text(encoding="utf-8")) if previews.is_file() else {}
        self.session = ReplaySession(posts)
        self.audit_timeline = ActivityTimeline.from_posts(self.session.posts) if self.findings is not None else None
        self.audit_volume = [0] * len(self.audit_timeline.totals) if self.audit_timeline else []
        self.audit_peak = max(1, max(self.audit_timeline.totals)) if self.audit_timeline else 1
        if self.findings:
            start = self.session.posts[0].timestamp
            self.audit_markers = [
                ((post.timestamp - start).total_seconds(), position, finding)
                for position, post in enumerate(self.session.posts, start=1)
                if (finding := self.findings.get(post.post_id)) is not None
            ]
        self.likely_positions = tuple(position for _, position, finding in self.audit_markers
                                      if finding.review_note is not None)
        if self.likely_positions:
            self.likely_button.pack(side="left", pady=(5, 0))
        else:
            self.likely_button.pack_forget()
        self.lead_posts = self._find_lead_posts()
        duration_seconds = self.session.duration_seconds
        self.archive_mode = len(self.session.posts) > 80 or duration_seconds >= 3600
        speed = ARCHIVE_SPEED if self.archive_mode else LIVE_SPEED
        if self.is_alert_comparison:
            speed = 5
        if self.archive_mode and (self.is_sharing_map or self.findings is not None):
            target_seconds = SHARING_MAP_TARGET_SECONDS if self.is_sharing_map else PRIVACY_AUDIT_TARGET_SECONDS
            speed = max(speed, math.ceil(duration_seconds / (target_seconds * 3600)) * 3600)
        elif self.archive_mode:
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
        self.sharing_layout = prepare_sharing_layout(self.session.posts) if self.is_sharing_map else None
        self.sharing_colors = ({author: group.color for author, group in self.sharing_layout.group_by_account.items()}
                               if self.sharing_layout else {})
        self.faint_sharing_colors = {color: _faint_link(color) for color in set(self.sharing_colors.values())}
        self.sharing_group: SharingGroup | None = None
        self.graph_dirty = False
        self.last_graph_draw = 0.0
        if self.sharing_layout is not None:
            self.group_picker.configure(values=("All links", *(group.label for group in self.sharing_layout.groups)),
                                        state="disabled")
            self.group_picker.current(0)
            self.group_picker.pack(side="right")
            self.evidence_label.pack_forget()
            self.map_evidence.pack(fill="x")
        else:
            self.group_picker.pack_forget()
            self.map_evidence.pack_forget()
            self.evidence_label.pack(fill="x")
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
        if self.is_alert_comparison:
            panel_title = "Live alert comparison"
        elif self.findings is not None:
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
        if self.audit_cursor is not None:
            self._update_audit_cursor()
        action = "Pause" if self.clock.running else "Replay" if self.session.finished else "Play"
        self.play_button.configure(text=action)

    def toggle_play(self) -> None:
        if self.clock.running:
            self._pause()
            if self.graph_dirty:
                self._refresh_graph()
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
            self.graph_dirty = True
        archive_graph = self.is_sharing_map or self.findings is not None
        if self.graph_dirty and (not archive_graph or not self.clock.running
                                 or now - self.last_graph_draw >= ARCHIVE_GRAPH_REDRAW_INTERVAL):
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
        if finding is not None and finding.review_note is not None:
            summary = f"Likely disclosure · {finding.review_note}"
        live_alerts = frame.privacy.alerts if self.findings is None else ()
        tags = ("disclosure",) if live_alerts or (finding and finding.alerts) else ("planted",) if planted else ()
        elapsed = self.session.elapsed_seconds
        timestamp = self._clock(elapsed)
        self.feed.insert("", "end", iid=str(self.session.position), values=(timestamp, post.author_id, summary), tags=tags)
        if self.audit_timeline is not None:
            self.audit_volume[self.audit_timeline.bin_index(elapsed)] += 1
        if live_alerts:
            categories = ", ".join(sorted({alert.category for alert in live_alerts}))
            self.privacy_status.set(f"Privacy alert · {post.author_id} · {categories}\n{preview}")
        if finding:
            self.privacy_counts["alerts" if finding.alerts else "suppressed"] += 1
            if finding.review_note is not None:
                self.privacy_counts["likely"] += 1
            self._show_audit_summary(post, finding, "Last contact pattern")
        self.edges = frame.edges

    def _show_audit_summary(self, post: Post, finding: Finding, label: str) -> None:
        preview = " ".join((finding.review_note or post.text).split())
        if len(preview) > 160:
            preview = preview[:157].rsplit(" ", 1)[0] + "…"
        categories = ", ".join(finding.categories)
        self.privacy_status.set(f"{label} · {post.subreddit} · {categories}\n{finding.decision}\n{preview}")

    def _refresh_graph(self) -> None:
        self.graph_dirty = False
        self.last_graph_draw = time.monotonic()
        if self.selected_pair not in self.edges and self.selected_pair not in self.session.stories.pair_posts:
            self.selected_pair = self.article_pair if self.article_pair in self.session.stories.pair_posts else None
            if self.lead and self.session.finished:
                self.selected_pair = self.lead.pair
        if self.session.finished and self.archive_mode and self.findings is None and self.lead is None and self.sharing_totals is None:
            self.sharing_totals = self.session.stories.sharing_counts()
            if self.is_sharing_map and self.selected_pair is None:
                self.selected_pair = self.session.stories.best_repeat_edge()
            if self.sharing_layout:
                self.group_picker.configure(state="readonly")
        self._show_evidence()
        self._draw_graph()

    def _select_sharing_group(self, _event: tk.Event | None = None) -> None:
        index = self.group_picker.current()
        if self.sharing_layout is None or not self.session.finished or index < 0:
            return
        self.sharing_group = self.sharing_layout.groups[index - 1] if index else None
        self.selected_pair = (self.sharing_group.featured_pair if self.sharing_group
                              else self.session.stories.best_repeat_edge())
        self._refresh_graph()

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
            if self.is_alert_comparison:
                self.revealed_alert_pairs.add(pair)
            self._pause()
            self._update_controls()
            self._refresh_graph()

    def _inspect_audit_row(self, event: tk.Event) -> None:
        if self.findings is not None and (row := self.feed.identify_row(event.y)):
            self._inspect_audit_post(int(row))

    def _inspect_audit_post(self, position: int) -> None:
        post = self.session.posts[position - 1]
        self.selected_audit_position = position
        self._pause()
        self._update_controls()
        if (finding := self.findings.get(post.post_id)) is not None:
            self._show_audit_summary(post, finding, "Selected contact pattern")
        preview = self._post_preview(post)
        if finding is not None:
            if finding.review_note and finding.review_note not in post.text:
                preview = f"{finding.review_note}\n\n{preview}"
            preview = f"{finding.decision}\n\n{preview}"
        show_redacted_post(self.root, preview)

    def _inspect_next_likely(self) -> None:
        if self.likely_positions:
            position = next((position for position in self.likely_positions if position > self.selected_audit_position),
                            self.likely_positions[0])
            self._inspect_audit_post(position)

    def reveal_publisher_control(self) -> None:
        self.publisher_control_revealed = True
        self._refresh_graph()

    def _show_evidence(self) -> None:
        lead = self.lead
        lead_selected = lead is not None and self.session.finished and self.selected_pair == lead.pair
        matches = self.edges.get(self.selected_pair, ())
        stories = self.session.stories.pair_posts.get(self.selected_pair, {})
        if self.is_sharing_map:
            self._show_sharing_evidence()
            return
        self.inspect_button.configure(state="normal")
        if self.findings is None and (lead_selected or matches or stories):
            self.inspect_button.pack(side="left", padx=(0, 5), pady=(5, 0))
        else:
            self.inspect_button.pack_forget()
        if lead_selected and lead.publisher_matched is not None and not self.publisher_control_revealed:
            self.publisher_button.pack(side="left", pady=(5, 0))
        else:
            self.publisher_button.pack_forget()
        if self.findings is not None:
            self.evidence.set("Click a timeline mark or double-click a stream row to read the redacted post.")
            return
        if self.is_alert_comparison:
            context = ALERT_COMPARISON_CONTEXT.get(self.selected_pair)
            self.evidence.set(" · ".join(context) if context else
                              "Both examples are simulated. Click a flagged pair to reveal its context.")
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
            summary = []
            if self.sharing_totals is not None:
                shared, repeated = self.sharing_totals
                summary = [f"{shared:,} URLs shared by multiple accounts",
                           f"{repeated:,} account pairs shared two or more URLs"]
            if stories and self.selected_pair:
                unit = "URL" if len(stories) == 1 else "URLs"
                pair_label = f"{' ↔ '.join(self.selected_pair)} · {len(stories)} shared {unit}"
                closest = sorted(stories, key=lambda url: stories[url][1].timestamp - stories[url][0].timestamp)
                details = [f"{self._story_name(url)} · {self._gap(*stories[url])} apart" for url in closest[:2]]
                self.evidence.set("\n".join([*summary, pair_label, *details]))
            elif self.lead:
                self.evidence.set("The retrospective result appears when the archive finishes.")
            elif summary:
                self.evidence.set("\n".join(summary))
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

    def _show_sharing_evidence(self) -> None:
        pair = self.selected_pair
        stories = self.session.stories.pair_posts.get(pair, {})
        if self.sharing_group is not None:
            shared, repeated = self.sharing_group.urls, self.sharing_group.repeat_edges
        else:
            shared, repeated = self.sharing_totals or (0, 0)
        lines = []
        if self.sharing_totals is not None:
            lines.append(f"{shared:,} distinct shared URLs · {repeated:,} repeat-sharing pairs")
        if pair and stories:
            unit = "URL" if len(stories) == 1 else "URLs"
            lines.append(f"{' ↔ '.join(pair)} · {len(stories)} shared {unit}")
            for url, (first, second) in sorted(stories.items(), key=lambda item: item[1][1].timestamp - item[1][0].timestamp):
                lines.append(f"{self._story_name(url)} · {self._gap(first, second)} apart")
        else:
            lines.append("Select an edge to inspect the shared links.")
        self.inspect_button.configure(state="normal" if stories else "disabled")
        self.inspect_button.pack(side="left", padx=(0, 5), pady=(5, 0))
        self.publisher_button.pack_forget()
        evidence = "\n".join(lines)
        self.evidence.set(evidence)
        if evidence != self.map_details.get("1.0", "end-1c"):
            self.map_details.configure(state="normal")
            self.map_details.replace("1.0", "end", evidence)
            self.map_details.configure(state="disabled")
            self.map_details.yview_moveto(0)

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
        show_comparisons(self.root, comparisons, stacked=self.is_sharing_map or self.is_alert_comparison)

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

    def _draw_edges(
        self, pairs: Iterable[Pair], positions: dict[str, tuple[float, float]], colors: dict[str, str],
    ) -> None:
        for pair in pairs:
            (x1, y1), (x2, y2) = (positions[author] for author in pair)
            stroke = TEXT if pair == self.selected_pair else colors.get(pair[0], ACCENT)
            matches = self.edges[pair]
            strength = len({url for match in matches for url in match.urls})
            cross_subreddit = any(match.first.subreddit != match.second.subreddit for match in matches)
            dash = (7, 4) if cross_subreddit else ()
            edge = self.graph.create_line(
                x1, y1, x2, y2, fill=stroke, width=min(6, 2 + strength), activewidth=8, dash=dash,
                tags="overlay",
            )
            self.graph_edges[edge] = pair

    def _draw_story_links(
        self, pairs: set[Pair], position: Callable[[str], tuple[float, float]],
        moved: set[str], colors: dict[str, str],
    ) -> None:
        canvas = self.graph
        for pair in self.overview_links.keys() - pairs:
            item, _, _ = self.overview_links.pop(pair)
            canvas.delete(item)
        relayer = False
        stories = self.session.stories.pair_posts
        for pair in pairs:
            a, b = pair
            selected = pair == self.selected_pair
            stroke = TEXT if selected and not self.is_sharing_map else colors.get(a, LINE)
            if self.is_sharing_map:
                width = min(len(stories[pair]), 4)
                if width == 1:
                    stroke = self.faint_sharing_colors.get(stroke, stroke)
            else:
                width = 3 if selected else 1
            existing = self.overview_links.get(pair)
            if existing is None:
                item = canvas.create_line(*position(a), *position(b), fill=stroke, width=width,
                                          activewidth=5, tags="story-link")
                relayer = True
            else:
                item, previous_stroke, previous_width = existing
                if a in moved or b in moved:
                    canvas.coords(item, *position(a), *position(b))
                if (stroke, width) != (previous_stroke, previous_width):
                    canvas.itemconfigure(item, fill=stroke, width=width)
            if self.is_sharing_map and width > 1 and (existing is None or existing[2] == 1):
                canvas.addtag_withtag("repeat-story-link", item)
                relayer = True
            self.overview_links[pair] = (item, stroke, width)
            self.graph_edges[item] = pair
        if relayer:
            canvas.tag_lower("story-link", "account-dot")
            if self.is_sharing_map:
                canvas.tag_raise("repeat-story-link", "story-link")
        if self.selected_pair in self.overview_links:
            item, _, _ = self.overview_links[self.selected_pair]
            canvas.tag_raise(item, "story-link")

    def _draw_selected_sharing_edge(self, pair: Pair, position: Callable[[str], tuple[float, float]]) -> None:
        canvas = self.graph
        endpoints = [position(author) for author in pair]
        tags = ("overlay",)
        coordinates = (*endpoints[0], *endpoints[1])
        for color, width in ((BACKGROUND, 8), (TEXT, 3)):
            item = canvas.create_line(*coordinates, fill=color, width=width, tags=tags)
            self.graph_edges[item] = pair

        radius = 4
        for author, (x, y) in zip(pair, endpoints):
            marker = canvas.create_oval(x - radius, y - radius, x + radius, y + radius,
                                        outline=TEXT, width=2, fill=BACKGROUND, tags=tags)
            label = canvas.create_text(x, y - radius - 6, text=author, anchor="s", fill=TEXT,
                                       font=("TkDefaultFont", 9, "bold"), tags=(*tags, "selected-sharing-label"))
            left, top, right, bottom = canvas.bbox(label)
            badge = canvas.create_rectangle(left - 4, top - 2, right + 4, bottom + 2,
                                            fill=BACKGROUND, outline=LINE, tags=tags)
            canvas.tag_lower(badge, label)
            for item in (marker, label, badge):
                self.graph_edges[item] = pair

    def _overview_point(self, author: str, lane: int, width: int, height: int) -> tuple[float, float]:
        x, y = self.overview_positions[author]
        if self.community_count == 2:
            left, right = self._lane_bounds(lane, width)
            return left + 8 + x * (right - left - 16), 32 + y * max(1, height - 44)
        if self.community_count > 2:
            left, top, right, bottom = self._tile_bounds(lane, width, height)
            return left + x * (right - left), top + 19 + y * max(1, bottom - top - 19)
        return x * width, y * height

    def _prepare_sharing_points(self, width: int, height: int) -> None:
        if self.sharing_layout is None:
            return
        for author, community in self.sharing_layout.community_by_account.items():
            lane = self.community_indices[community]
            if self.community_count == 2:
                lane *= 2
            self.sharing_points[author] = self._overview_point(author, lane, width, height)

    def _draw_overview(self, width: int, height: int, story_groups: list[list[str]]) -> None:
        recent = set(self.session.recent_authors)
        alert_pairs = self.edges.keys()
        story_pairs = self.session.stories.pair_posts.keys() - alert_pairs
        if self.sharing_group:
            accounts = self.sharing_group.accounts
            story_pairs.intersection_update(self.sharing_group.pairs)
            alert_pairs = {pair for pair in alert_pairs if pair[0] in accounts and pair[1] in accounts}
        colors = {
            author: CLUSTER_COLORS[index % len(CLUSTER_COLORS)]
            for index, group in enumerate(connected_groups(alert_pairs))
            for author in group
        }

        story_colors = (self.sharing_colors if self.sharing_layout is not None else
                        {author: STORY_GROUP_COLORS[index % len(STORY_GROUP_COLORS)]
                         for index, group in enumerate(story_groups) for author in group})
        visible = self.session.authors_seen
        linked = {author for pair in story_pairs for author in pair}
        if self.sharing_group:
            visible = visible & self.sharing_group.accounts
        elif self.sharing_layout:
            visible = (visible & self.sharing_layout.background_accounts) | recent | colors.keys() | linked
        for author in self.overview_nodes.keys() - visible:
            self.graph.delete(self.overview_nodes.pop(author))
            self.overview_lanes.pop(author, None)
            self.overview_fills.pop(author)

        locations: dict[str, tuple[float, float]] = {}

        def position(author: str) -> tuple[float, float]:
            if author not in locations:
                if self.sharing_layout:
                    locations[author] = self.sharing_points[author]
                else:
                    locations[author] = self._overview_point(author, self.overview_lanes.get(author, 0), width, height)
            return locations[author]

        moved = set()
        if self.sharing_layout is None and self.community_count == 2:
            left, right = self.primary_communities
            for author in visible:
                memberships = self.session.communities_by_author[author]
                lane = 0 if memberships == {left} else 2 if memberships == {right} else 1
                if self.overview_lanes.get(author) != lane:
                    self.overview_lanes[author] = lane
                    moved.add(author)
        elif self.sharing_layout is None and self.community_count > 2:
            for author in visible:
                counts = self.session.community_post_counts[author]
                community = max(counts, key=counts.__getitem__)
                lane = self.community_indices[community]
                if self.overview_lanes.get(author) != lane:
                    self.overview_lanes[author] = lane
                    moved.add(author)
        radius = SHARING_MAP_DOT_RADIUS if self.is_sharing_map else 2
        for author in moved | (visible - self.overview_nodes.keys()):
            x, y = position(author)
            bounds = (x - radius, y - radius, x + radius, y + radius)
            if author in self.overview_nodes:
                self.graph.coords(self.overview_nodes[author], *bounds)
            else:
                self.overview_nodes[author] = self.graph.create_oval(*bounds, outline="", tags="account-dot")
        for author in visible:
            fill = RECENT_DOT if author in recent else ACCOUNT_DOT
            if author in linked:
                fill = story_colors.get(author, fill)
            if self.overview_fills.get(author) != fill:
                self.graph.itemconfigure(self.overview_nodes[author], fill=fill)
                self.overview_fills[author] = fill

        self._draw_story_links(story_pairs, position, moved, story_colors)
        positions = {author: position(author) for author in colors}
        self._draw_edges(alert_pairs, positions, colors)
        for author, (x, y) in positions.items():
            color = colors[author]
            radius = 6
            self.graph.create_oval(x - radius, y - radius, x + radius, y + radius, fill=PANEL, outline=color,
                                   width=2, tags="overlay")
            radius /= 2
            self.graph.create_oval(x - radius, y - radius, x + radius, y + radius, fill=color, outline="",
                                   tags="overlay")

        if self.is_sharing_map and self.selected_pair in story_pairs:
            self._draw_selected_sharing_edge(self.selected_pair, position)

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
        if self.audit_timeline is not None:
            self._draw_privacy_audit(width, height, self.audit_timeline)
            return
        if self.is_alert_comparison:
            self._draw_alert_comparison(width, height)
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
            self.overview_fills.clear()
            self.overview_links.clear()
            self.sharing_points.clear()
            self._prepare_sharing_points(width, height)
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
        story_groups = [] if self.sharing_layout else self.session.stories.multi_story_groups()
        legend = f"{seen:,} accounts · {len(story_groups)} shared-story groups · {groups} alert clusters"
        if self.lead and self.session.finished:
            legend = f"{seen:,} accounts · Archive review lead"
        if not seen:
            canvas.create_text(width / 2, height / 2, text="Play to watch accounts arrive", fill=MUTED, tags="overlay")
        else:
            self._draw_overview(width, height, story_groups)
        if self.sharing_layout:
            if self.sharing_group:
                legend = f"{self.sharing_group.label} · {len(self.sharing_group.pairs):,} drawn links"
            else:
                total_links = len(self.session.stories.pair_posts)
                legend = (f"{len(self.overview_nodes):,} of {seen:,} accounts shown"
                          f" · {len(self.overview_links):,} of {total_links:,} links shown")
            if groups:
                legend += f" · {groups} alert clusters"
            legend += "\nThicker lines represent more distinct shared URLs."
        self.graph_legend.set(legend)

    def _draw_alert_comparison(self, width: int, height: int) -> None:
        canvas = self.graph
        canvas.delete("all")
        self.graph_edges.clear()
        row_height = (height - 24) / len(ALERT_COMPARISON_CONTEXT)
        seen = self.session.authors_seen
        for index, (pair, (label, _)) in enumerate(ALERT_COMPARISON_CONTEXT.items()):
            top = 8 + index * row_height
            middle = top + row_height / 2
            left, right = width * 0.25, width * 0.75
            flagged = pair in self.edges
            selected = pair == self.selected_pair
            color = ACCENT if flagged else MUTED
            title = f"Pair {index + 1}"
            if pair in self.revealed_alert_pairs:
                title = f"{title} · {label}"
            items = [
                canvas.create_rectangle(8, top, width - 8, top + row_height - 8, fill=BACKGROUND,
                                        outline=TEXT if selected else LINE, width=2 if selected else 1),
                canvas.create_text(width / 2, top + 18, text=title, fill=TEXT,
                                   font=("TkDefaultFont", 11, "bold")),
            ]
            if all(author in seen for author in pair):
                items.append(canvas.create_line(left, middle, right, middle, fill=color, width=4 if flagged else 1))
            for author, x in zip(pair, (left, right)):
                active = author in seen
                items.append(canvas.create_oval(x - 5, middle - 5, x + 5, middle + 5,
                                                fill=color if active else BACKGROUND, outline=color))
                items.append(canvas.create_text(x, middle + 17, text=author, fill=TEXT if active else MUTED))
            if flagged:
                items.append(canvas.create_text(width / 2, middle + 18, text="Two-link alert", fill=color))
                self.graph_edges.update((item, pair) for item in items)
        self.graph_legend.set(f"{len(self.session.link_pairs)} flagged pairs · Click an alert to inspect")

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

    def _draw_privacy_audit(self, width: int, height: int, timeline: ActivityTimeline) -> None:
        canvas = self.graph
        canvas.delete("all")
        self.graph_edges.clear()
        self.audit_items.clear()
        self.audit_cursor = None
        counts = self.privacy_counts
        reviewed, total = self.session.position, len(self.session.posts)
        self.graph_legend.set(f"{reviewed:,} of {total:,} archived posts reviewed")

        left, right = 42, width - 20
        top, bottom = 76, height - 32
        if right <= left or bottom <= top:
            return
        self.audit_plot_x = left, right

        def x_at(elapsed: float) -> float:
            return left + (right - left) * elapsed / timeline.span_seconds

        hours = timeline.bin_seconds // 3600
        unit = "hour" if hours == 1 else f"{hours} hours"
        canvas.create_text(left, 20, text=f"Posts per {unit}", fill=TEXT, anchor="w",
                           font=("Segoe UI", 12, "bold"))
        legend = [(f"●  {counts['alerts'] - counts['likely']:,} candidates", LEAD_COLOR),
                  (f"●  {counts['suppressed']:,} suppressed", MUTED)]
        if self.likely_positions:
            legend.insert(0, (f"◆  {counts['likely']:,} likely disclosures", ACCENT))
        legend_x = left
        for label, color in legend:
            item = canvas.create_text(legend_x, 43, text=label, fill=color, anchor="w", font=("Segoe UI", 10))
            legend_x = canvas.bbox(item)[2] + 16

        def y_at(volume: int) -> float:
            return bottom - (bottom - top) * volume / self.audit_peak

        for value in sorted({0, self.audit_peak // 2, self.audit_peak}):
            y = y_at(value)
            canvas.create_line(left, y, right, y, fill=LINE)
            canvas.create_text(left - 7, y, text=f"{value:,}", fill=MUTED, anchor="e", font=("Segoe UI", 9))

        bin_count = len(timeline.totals)
        bar_width = (right - left) / bin_count
        for index, volume in enumerate(self.audit_volume):
            if volume:
                x = left + index * bar_width
                canvas.create_rectangle(x, y_at(volume), x + bar_width * 0.8, bottom,
                                        fill="#5b8cb5", outline="", tags="privacy-volume-bar")

        for index in sorted({round(bin_count * step / 4) for step in range(5)}):
            x = x_at(index * timeline.bin_seconds)
            day, hour = divmod(index * hours, 24)
            caption = f"{day}d {hour}h" if day and hour else f"{day}d" if day else f"{hour}h"
            canvas.create_line(x, bottom, x, bottom + 4, fill=LINE)
            canvas.create_text(x, bottom + 15, text=caption, fill=MUTED, font=("Segoe UI", 9))

        self.audit_cursor = canvas.create_line(left, top - 14, left, bottom, fill=ACCENT, tags="privacy-replay-cursor")
        self._update_audit_cursor()

        pins: list[tuple[float, float, int, Finding]] = []
        pin_rows = range(top - 14, bottom - 4, 10)
        for elapsed, position, finding in self.audit_markers:
            if position > reviewed:
                break
            x = x_at(elapsed)
            bar_top = y_at(self.audit_volume[timeline.bin_index(elapsed)])
            # Stagger nearby pins vertically while keeping their x positions at the actual post times.
            nearby = [y for pin_x, y, _, _ in pins if x - pin_x < 10]
            preferred = bar_top - 9
            free_rows = (row for row in pin_rows if all(abs(row - y) >= 10 for y in nearby))
            y = min(free_rows, key=lambda row: abs(row - preferred), default=preferred)
            pins.append((x, y, position, finding))
            stem_color = ACCENT if finding.review_note else "#aa805d" if finding.alerts else "#75899d"
            canvas.create_line(x, y, x, min(bar_top + 2, bottom), fill=stem_color, tags="privacy-pattern-stem")

        for x, y, position, finding in pins:
            if finding.review_note is not None:
                marker = canvas.create_polygon(x, y - 5, x + 5, y, x, y + 5, x - 5, y, fill=ACCENT,
                                               activefill=TEXT, outline=PANEL,
                                               tags=("privacy-pattern-marker", "reviewed-disclosure"))
            else:
                color = LEAD_COLOR if finding.alerts else MUTED
                marker = canvas.create_oval(x - 4, y - 4, x + 4, y + 4, fill=color, activefill=TEXT,
                                            outline=PANEL, tags="privacy-pattern-marker")
            self.audit_items[marker] = position

    def _update_audit_cursor(self) -> None:
        if self.audit_cursor is None or self.audit_timeline is None:
            return
        left, right = self.audit_plot_x
        x = left + (right - left) * self.clock.elapsed_seconds / self.audit_timeline.span_seconds
        _, top, _, bottom = self.graph.coords(self.audit_cursor)
        self.graph.coords(self.audit_cursor, x, top, x, bottom)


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
