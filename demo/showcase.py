"""Offline showcase for synthetic and prepared archive replays."""

import argparse
import math
import time
import tkinter as tk
from collections import Counter
from pathlib import Path
from tkinter import ttk

from src.coordination import Match, Pair, connected_groups
from src.stream import load_posts

from .evidence_view import EvidenceView
from .prepare_evidence import EvidenceCase, load_cases
from .prepare_replay import FIXTURES, is_planted
from .session import ReplayFrame, ReplaySession


SCENARIOS = {
    "Viral burst": FIXTURES / "viral.jsonl",
    "Repeated coordination": FIXTURES / "coordination.jsonl",
}
SPEED = 5
ARCHIVE_TICKS = 270
ARCHIVE_INTERVAL = 0.1
FEED_ROWS = 140
CLUSTER_COLORS = ("#82e2c1", "#f4bb73", "#9bbaff")
BACKGROUND = "#111821"
PANEL = "#192430"
TEXT = "#edf3f9"
MUTED = "#acbfd1"
ACCENT = "#82e2c1"
LINE = "#354b60"
ACCOUNT_DOT = "#40556b"
RECENT_DOT = "#a1c5ef"


class Showcase:
    def __init__(self, root: tk.Tk, fixture: Path | None = None, evidence: list[EvidenceCase] | None = None) -> None:
        self.root = root
        self.evidence_cases = evidence
        self.evidence_window: tk.Toplevel | None = None
        self.scenarios = SCENARIOS.copy()
        initial_scenario = "Viral burst"
        if fixture is not None:
            initial_scenario = "Archive showcase"
            self.scenarios[initial_scenario] = fixture
        self.scenario = tk.StringVar(value=initial_scenario)
        self.status = tk.StringVar()
        self.timing_count = tk.StringVar()
        self.link_count = tk.StringVar()
        self.privacy_status = tk.StringVar()
        self.evidence = tk.StringVar()
        self.graph_mode = tk.StringVar()
        self.graph_legend = tk.StringVar()
        self.selected_pair: Pair | None = None
        self.edges: dict[Pair, tuple[Match, ...]] = {}
        self.graph_edges: dict[int, Pair] = {}
        self.overview_nodes: dict[str, int] = {}
        self.overview_lanes: dict[str, int] = {}
        self.recent_dots: set[str] = set()
        self.graph_view: tuple[str, int, int] | None = None
        self.timer: str | None = None
        self.deadline = 0.0
        self.remaining = 0.0
        self.playing = False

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
        style.configure("Muted.TLabel", foreground=MUTED)
        style.configure("Panel.TLabel", background=PANEL)
        style.configure("PanelTitle.TLabel", background=PANEL, font=("TkDefaultFont", 13, "bold"))
        style.configure("Legend.TLabel", background=PANEL, foreground=MUTED, font=("TkDefaultFont", 9))
        style.configure("Count.TLabel", background=PANEL, foreground=ACCENT, font=("TkDefaultFont", 23, "bold"))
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
        ttk.Label(layout, text="Reddit replay", style="Title.TLabel").pack(anchor="w")
        ttk.Label(layout, text="Which burst would you flag?", style="Muted.TLabel").pack(anchor="w", pady=(2, 14))

        controls = ttk.Frame(layout)
        controls.pack(fill="x", pady=(0, 12))
        choice = ttk.Combobox(controls, textvariable=self.scenario, values=tuple(self.scenarios), state="readonly", width=23)
        choice.pack(side="left", padx=(0, 8))
        choice.bind("<<ComboboxSelected>>", self.reset)
        self.play_button = ttk.Button(controls, text="Play", command=self.toggle_play)
        self.play_button.pack(side="left", padx=(0, 5))
        self.step_button = ttk.Button(controls, text="Next post", command=self.step)
        self.step_button.pack(side="left", padx=(0, 5))
        ttk.Button(controls, text="Reset", command=self.reset).pack(side="left")
        if self.evidence_cases:
            ttk.Button(controls, text="Archive evidence", command=self.open_evidence).pack(side="left", padx=(5, 0))
        ttk.Label(controls, textvariable=self.status, style="Muted.TLabel").pack(side="right")

        body = ttk.Frame(layout)
        body.pack(fill="both", expand=True)
        body.columnconfigure(0, weight=3, uniform="body")
        body.columnconfigure(1, weight=2, uniform="body")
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

        ttk.Label(feed_panel, text="Privacy alert", style="PanelTitle.TLabel").pack(anchor="w", pady=(12, 4))
        privacy = ttk.Label(feed_panel, textvariable=self.privacy_status, style="Panel.TLabel", anchor="nw", justify="left")
        privacy.pack(fill="x")
        privacy.bind("<Configure>", lambda event: privacy.configure(wraplength=event.width))

        graph_panel = ttk.Frame(body, padding=14, style="Panel.TFrame")
        graph_panel.grid(row=0, column=1, sticky="nsew", padx=(7, 0))
        ttk.Label(graph_panel, text="Account graph", style="PanelTitle.TLabel").pack(anchor="w")
        graph_header = ttk.Frame(graph_panel, style="Panel.TFrame")
        graph_header.pack(fill="x", pady=(4, 0))
        self.mode_buttons = {}
        for mode in ("All accounts", "Subreddits", "Clusters"):
            button = ttk.Button(graph_header, text=mode, command=lambda name=mode: self._set_graph_mode(name))
            button.pack(side="left", padx=(0, 4))
            self.mode_buttons[mode] = button
        counters = ttk.Frame(graph_panel, style="Panel.TFrame")
        counters.pack(fill="x", pady=(5, 4))
        for title, value in (("Timing-only pairs", self.timing_count), ("Repeated-link pairs", self.link_count)):
            counter = ttk.Frame(counters, style="Panel.TFrame")
            counter.pack(side="left", fill="x", expand=True)
            ttk.Label(counter, textvariable=value, style="Count.TLabel").pack(anchor="w")
            ttk.Label(counter, text=title, style="Panel.TLabel").pack(anchor="w")

        self.graph = tk.Canvas(graph_panel, background=PANEL, highlightthickness=0, height=130)
        self.graph.pack(fill="both", expand=True)
        self.graph.bind("<Configure>", self._draw_graph)
        self.graph.bind("<Button-1>", self._select_edge)
        ttk.Label(graph_panel, textvariable=self.graph_legend, style="Legend.TLabel").pack(anchor="w", pady=(0, 8))

        ttk.Label(graph_panel, text="Select an edge or account pair", style="PanelTitle.TLabel").pack(anchor="w")
        pair_area = ttk.Frame(graph_panel, style="Panel.TFrame")
        pair_area.pack(fill="x", pady=(5, 6))
        self.pairs = ttk.Treeview(pair_area, columns=("pair", "links"), show="headings", height=3, selectmode="browse")
        self.pairs.heading("pair", text="Account pair")
        self.pairs.heading("links", text="Shared links")
        self.pairs.column("pair", width=150)
        self.pairs.column("links", width=90, minwidth=90, stretch=False, anchor="center")
        self.pairs.pack(side="left", fill="x", expand=True)
        pair_scrollbar = ttk.Scrollbar(pair_area, orient="vertical", command=self.pairs.yview)
        pair_scrollbar.pack(side="right", fill="y")
        self.pairs.configure(yscrollcommand=pair_scrollbar.set)
        self.pairs.bind("<<TreeviewSelect>>", self._select_row)
        self.pair_rows: dict[str, Pair] = {}
        evidence = ttk.Label(graph_panel, textvariable=self.evidence, style="Panel.TLabel", anchor="nw", justify="left")
        evidence.pack(fill="x")
        evidence.bind("<Configure>", lambda event: evidence.configure(wraplength=event.width))

    def open_evidence(self) -> None:
        if not self.evidence_cases:
            return
        self._pause()
        self._update_controls()
        if self.evidence_window is not None and self.evidence_window.winfo_exists():
            self.evidence_window.lift()
            return
        self.evidence_window = tk.Toplevel(self.root)
        EvidenceView(self.evidence_window, self.evidence_cases)

    def reset(self, _event: tk.Event | None = None) -> None:
        self._pause()
        self.remaining = 0
        self.session = ReplaySession(load_posts(self.scenarios[self.scenario.get()]))
        self.archive_mode = len(self.session.posts) > 80
        self.batch_size = max(1, math.ceil(len(self.session.posts) / ARCHIVE_TICKS))
        self.authors = sorted({post.author_id for post in self.session.posts})
        communities = Counter(post.subreddit for post in self.session.posts if not is_planted(post))
        self.primary_communities = tuple(community for community, _ in communities.most_common(2))
        self.community_count = len(communities)
        self.overview_positions = self._overview_positions()
        self.graph_view = None
        self.graph_mode.set("All accounts" if self.archive_mode else "Clusters")
        self._update_mode_buttons()
        self.edges = {}
        self.selected_pair = None
        self.feed.delete(*self.feed.get_children())
        self.privacy_status.set("No disclosure alerts yet.")
        self._refresh_graph()
        self._update_controls()

    def _update_controls(self) -> None:
        state = "Complete" if self.session.finished else "Playing" if self.playing else "Ready" if not self.session.position else "Paused"
        count = f"{self.session.position:,}/{len(self.session.posts):,} posts"
        pace = f"+{self._clock(self.session.elapsed_seconds)}" if self.archive_mode else f"{SPEED}×"
        self.status.set(f"{state} · {count} · {pace}")
        self.play_button.configure(text="Pause" if self.playing else "Play", state="disabled" if self.session.finished else "normal")
        self.step_button.configure(state="disabled" if self.playing or self.session.finished else "normal")

    def toggle_play(self) -> None:
        if self.playing:
            self._pause()
        elif not self.session.finished:
            self.playing = True
            self._schedule()
        self._update_controls()

    def _pause(self) -> None:
        if self.timer is not None:
            self.root.after_cancel(self.timer)
            self.timer = None
            self.remaining = max(0, self.deadline - time.monotonic())
        self.playing = False

    def _schedule(self) -> None:
        self.deadline = time.monotonic() + self.remaining
        self.timer = self.root.after(round(self.remaining * 1000), self._tick)

    def _tick(self) -> None:
        self.timer = None
        self._advance(self.batch_size if self.archive_mode else 1)
        if self.playing:
            self._schedule()

    def step(self) -> None:
        self._advance(1)

    def _advance(self, limit: int) -> None:
        for index in range(limit):
            next_post = self.session.next_post
            if next_post is None:
                break
            planted = is_planted(next_post)
            if planted and index:
                break
            frame = self.session.advance()
            if frame is None:
                break
            self._show_frame(frame)
            if self.archive_mode and planted:
                if frame.privacy.alerts:
                    self._pause()
                break
        rows = self.feed.get_children()
        if len(rows) > FEED_ROWS:
            self.feed.delete(*rows[:-FEED_ROWS])
        if rows:
            self.feed.see(rows[-1])
        self._refresh_graph()
        next_post = self.session.next_post
        if self.archive_mode and next_post is not None:
            self.remaining = ARCHIVE_INTERVAL
            if is_planted(next_post):
                self.remaining = min(0.85, max(0.25, self.session.next_delay(SPEED)))
        else:
            self.remaining = self.session.next_delay(SPEED)
        if self.session.finished:
            self.playing = False
        self._update_controls()

    @staticmethod
    def _clock(seconds: int) -> str:
        days, remainder = divmod(seconds, 86400)
        clock = f"{remainder // 3600:02d}:{remainder // 60 % 60:02d}:{remainder % 60:02d}"
        return f"{days}d {clock}" if days else clock

    def _show_frame(self, frame: ReplayFrame) -> None:
        post = frame.post
        preview = " ".join(frame.privacy.redacted_text.split())
        planted = is_planted(post)
        summary = f"Planted · {preview}" if planted else preview
        tags = ("disclosure",) if frame.privacy.alerts else ("planted",) if planted else ()
        timestamp = self._clock(self.session.elapsed_seconds) if self.archive_mode else post.timestamp.strftime("%H:%M:%S")
        self.feed.insert("", "end", values=(timestamp, post.author_id, summary), tags=tags)
        if frame.privacy.alerts:
            categories = ", ".join(sorted({alert.category for alert in frame.privacy.alerts}))
            self.privacy_status.set(f"{post.author_id} · {categories}\n{preview}")
        self.edges = frame.edges

    def _refresh_graph(self) -> None:
        self.timing_count.set(str(len(self.session.timing_pairs)))
        self.link_count.set(str(len(self.session.link_pairs)))
        self.pairs.delete(*self.pairs.get_children())
        self.pair_rows.clear()
        if self.selected_pair not in self.edges:
            self.selected_pair = None
        self.visible_edges = self._focused_edges()
        for pair, matches in sorted(self.visible_edges.items()):
            links = {url for match in matches for url in match.urls}
            row = self.pairs.insert("", "end", values=(" ↔ ".join(pair), len(links)))
            self.pair_rows[row] = pair
            if pair == self.selected_pair:
                self.pairs.selection_set(row)
        self._show_evidence()
        self._draw_graph()

    def _focused_edges(self) -> dict[Pair, tuple[Match, ...]]:
        if not self.archive_mode:
            return self.edges
        ranked = sorted(self.edges, key=lambda pair: (
            pair == self.selected_pair, self.edges[pair][-1].second.timestamp, pair,
        ), reverse=True)
        visible = {}
        accounts = set()
        for pair in ranked:
            expanded = accounts.union(pair)
            if len(expanded) <= 16:
                accounts = expanded
                visible[pair] = self.edges[pair]
            if len(visible) == 24:
                break
        return visible

    def _select_row(self, _event: tk.Event) -> None:
        selected = self.pairs.selection()
        pair = self.pair_rows.get(selected[0]) if selected else None
        if pair is not None and pair != self.selected_pair:
            self.selected_pair = pair
            self._pause()
            self._update_controls()
            self._show_evidence()
            self._draw_graph()

    def _select_edge(self, _event: tk.Event) -> None:
        current = self.graph.find_withtag("current")
        pair = self.graph_edges.get(current[0]) if current else None
        for row, row_pair in self.pair_rows.items():
            if row_pair == pair:
                self.pairs.selection_set(row)
                self.pairs.see(row)
                break

    def _show_evidence(self) -> None:
        matches = self.edges.get(self.selected_pair, ())
        if not matches:
            self.evidence.set("No pair selected." if self.edges else "No repeated-link alerts yet.")
            return
        lines = []
        if self.graph_mode.get() == "Subreddits":
            cross = [match for match in matches if match.first.subreddit != match.second.subreddit]
            if cross:
                communities = sorted({community for match in cross for community in (match.first.subreddit, match.second.subreddit)})
                lines.append("Cross-subreddit evidence · " + " / ".join(communities))
        for match in matches[-4:]:
            if self.archive_mode:
                origin = self.session.posts[0].timestamp
                when = self._clock(int((match.second.timestamp - origin).total_seconds()))
                gap = (match.second.timestamp - match.first.timestamp).total_seconds()
                stories = ", ".join(self._story_name(url) for url in match.urls)
                lines.append(f"+{when} · {gap:g}s apart · {stories}")
            else:
                start = match.first.timestamp.strftime("%H:%M:%S")
                end = match.second.timestamp.strftime("%H:%M:%S")
                lines.append(f"{start} / {end} UTC  ·  {', '.join(match.urls)}")
        self.evidence.set("\n".join(lines))

    def _set_graph_mode(self, mode: str) -> None:
        self.graph_mode.set(mode)
        self._update_mode_buttons()
        self._show_evidence()
        self._draw_graph()

    def _update_mode_buttons(self) -> None:
        for mode, button in self.mode_buttons.items():
            unavailable = mode == "Subreddits" and len(self.primary_communities) < 2
            button.configure(state="disabled" if mode == self.graph_mode.get() or unavailable else "normal")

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
        if url.startswith("story.example/archive/"):
            return f"Story {url.rsplit('/', 1)[-1]}"
        return url.removeprefix("story.example/planted/").capitalize()

    def _graph_positions(self, width: int, height: int) -> tuple[dict, dict]:
        positions = {}
        if not self.archive_mode:
            for index, author in enumerate(self.authors):
                if author not in self.session.authors_seen:
                    continue
                angle = 2 * math.pi * index / len(self.authors) - math.pi / 2
                positions[author] = (
                    width / 2 + width * 0.35 * math.cos(angle),
                    height / 2 + height * 0.32 * math.sin(angle),
                )
            return positions, {}

        groups = connected_groups(self.visible_edges)
        colors = {}
        for index, group in enumerate(groups):
            columns = min(3, len(groups))
            rows = math.ceil(len(groups) / columns)
            cell_width = width / columns
            cell_height = height * 0.72 / rows
            center_x = (index % columns + 0.5) * cell_width
            center_y = (index // columns + 0.5) * cell_height + 8
            for member, author in enumerate(group):
                angle = 2 * math.pi * member / len(group) - math.pi / 2
                positions[author] = (
                    center_x + min(cell_width * 0.35, 65) * math.cos(angle),
                    center_y + min(cell_height * 0.34, 55) * math.sin(angle),
                )
                colors[author] = CLUSTER_COLORS[index % len(CLUSTER_COLORS)]
        recent = [author for author in dict.fromkeys(self.session.recent_authors) if author not in positions][:5]
        for index, author in enumerate(recent, start=1):
            positions[author] = (width * index / (len(recent) + 1), height * (0.85 if groups else 0.52))
        return positions, colors

    def _draw_edges(self, positions: dict[str, tuple[float, float]], colors: dict[str, str]) -> None:
        for pair in self.visible_edges:
            (x1, y1), (x2, y2) = (positions[author] for author in pair)
            stroke = TEXT if pair == self.selected_pair else colors.get(pair[0], ACCENT)
            matches = self.visible_edges[pair]
            strength = len({url for match in matches for url in match.urls})
            cross_subreddit = any(match.first.subreddit != match.second.subreddit for match in matches)
            dash = (7, 4) if self.graph_mode.get() == "Subreddits" and cross_subreddit else ()
            edge = self.graph.create_line(
                x1, y1, x2, y2, fill=stroke, width=min(6, 2 + strength), activewidth=8, dash=dash, tags="overlay",
            )
            self.graph_edges[edge] = pair

    def _draw_overview(self, width: int, height: int) -> None:
        recent = set(self.session.recent_authors)
        colors = {
            author: CLUSTER_COLORS[index % len(CLUSTER_COLORS)]
            for index, group in enumerate(connected_groups(self.visible_edges))
            for author in group
        }

        subreddit_view = self.graph_mode.get() == "Subreddits"

        def position(author: str) -> tuple[float, float]:
            x, y = self.overview_positions[author]
            if subreddit_view:
                lane = self.overview_lanes[author]
                left, right = self._lane_bounds(lane, width)
                return left + 8 + x * (right - left - 16), 32 + y * max(1, height - 44)
            return x * width, y * height

        moved = set()
        if subreddit_view:
            left, right = self.primary_communities
            for author, memberships in self.session.communities_by_author.items():
                lane = 0 if memberships == {left} else 2 if memberships == {right} else 1
                if self.overview_lanes.get(author) != lane:
                    self.overview_lanes[author] = lane
                    moved.add(author)
        for author in moved | (self.session.authors_seen - self.overview_nodes.keys()):
            x, y = position(author)
            bounds = (x - 2, y - 2, x + 2, y + 2)
            if author in self.overview_nodes:
                self.graph.coords(self.overview_nodes[author], *bounds)
            else:
                self.overview_nodes[author] = self.graph.create_oval(*bounds, fill=ACCOUNT_DOT, outline="")
        for author in recent ^ self.recent_dots:
            fill = RECENT_DOT if author in recent else ACCOUNT_DOT
            self.graph.itemconfigure(self.overview_nodes[author], fill=fill)
        self.recent_dots = recent

        positions = {author: position(author) for author in colors}
        self._draw_edges(positions, colors)
        for author, (x, y) in positions.items():
            color = colors[author]
            self.graph.create_oval(x - 6, y - 6, x + 6, y + 6, fill=PANEL, outline=color, width=2, tags="overlay")
            self.graph.create_oval(x - 3, y - 3, x + 3, y + 3, fill=color, outline="", tags="overlay")

    @staticmethod
    def _lane_bounds(lane: int, width: int) -> tuple[float, float]:
        boundaries = (0, 0.37, 0.63, 1)
        return boundaries[lane] * width + 3, boundaries[lane + 1] * width - 3

    def _draw_lanes(self, width: int, height: int) -> None:
        left, right = self.primary_communities
        middle = "Both" if self.community_count == 2 else "Both / other"
        for lane, title in enumerate((left, middle, right)):
            x1, x2 = self._lane_bounds(lane, width)
            self.graph.create_rectangle(x1, 5, x2, height - 8, fill=BACKGROUND, outline=LINE)
            self.graph.create_text((x1 + x2) / 2, 19, text=title, fill=MUTED, width=max(1, x2 - x1 - 8))

    def _draw_graph(self, _event: tk.Event | None = None) -> None:
        canvas = self.graph
        width, height = canvas.winfo_width(), canvas.winfo_height()
        mode = self.graph_mode.get()
        view = (mode, width, height)
        if self.graph_view != view:
            canvas.delete("all")
            self.graph_view = view
            self.overview_nodes.clear()
            self.overview_lanes.clear()
            self.recent_dots.clear()
            if mode == "Subreddits":
                self._draw_lanes(width, height)
        canvas.delete("overlay")
        self.graph_edges.clear()
        seen = len(self.session.authors_seen)
        if mode == "All accounts":
            legend = f"{seen:,} seen · Pale blue: recent · Bright edges: alerts"
        elif mode == "Subreddits":
            legend = f"{seen:,} seen · Dashed edge: shared across subreddits"
        else:
            legend = f"{seen:,} seen · Colored edges: repeated shared links"
        self.graph_legend.set(legend)
        if not seen:
            canvas.create_text(width / 2, height / 2, text="Accounts appear as posts arrive", fill=MUTED, tags="overlay")
            return
        if mode in {"All accounts", "Subreddits"}:
            self._draw_overview(width, height)
            return
        positions, colors = self._graph_positions(width, height)
        self._draw_edges(positions, colors)
        for author, (x, y) in positions.items():
            color = colors.get(author, LINE)
            canvas.create_oval(x - 19, y - 19, x + 19, y + 19, fill=BACKGROUND, outline=color, width=2, tags="overlay")
            label = author.removesuffix(" (plant)").replace("Account ", "#")
            fill = TEXT if author in colors or not self.archive_mode else MUTED
            canvas.create_text(x, y, text=label, fill=fill, tags="overlay")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fixture", type=Path, help="add a demo-safe replay JSONL file")
    parser.add_argument("--evidence", type=Path, help="add the archive evidence view using an aliased evidence export")
    args = parser.parse_args()
    root = tk.Tk()
    try:
        evidence = load_cases(args.evidence) if args.evidence else None
        Showcase(root, args.fixture, evidence)
    except (OSError, ValueError, KeyError, TypeError) as error:
        root.destroy()
        parser.exit(1, f"{parser.prog}: {error}\n")
    root.mainloop()


if __name__ == "__main__":
    main()
