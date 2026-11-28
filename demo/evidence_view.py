"""Show measured timing and engagement in real archive cases."""

import argparse
import math
import tkinter as tk
from pathlib import Path

from src.mobilization import ThreadActivity
from .prepare_evidence import DomainTrail, EvidenceCase, Observation, load_cases


INK = "#101923"
PANEL = "#192735"
LINE = "#334b60"
TEXT = "#ecf3f9"
MUTED = "#adc0d0"
TEAL = "#82e2c1"
AMBER = "#ffc283"


def duration(seconds: float) -> str:
    days, remainder = divmod(int(seconds), 86400)
    hours, remainder = divmod(remainder, 3600)
    minutes, seconds = divmod(remainder, 60)
    if days:
        return f"{days}d {hours}h"
    if hours:
        return f"{hours}h {minutes}m"
    if minutes:
        return f"{minutes}m {seconds}s"
    return f"{seconds}s"


def _label(parent: tk.Widget, text: str, size: int = 11, color: str = TEXT, bold: bool = False) -> tk.Label:
    weight = "bold" if bold else "normal"
    return tk.Label(parent, text=text, bg=parent.cget("bg"), fg=color, font=("Segoe UI", size, weight), anchor="w", justify="left")


class EvidenceView:
    def __init__(self, window: tk.Tk | tk.Toplevel, cases: list[EvidenceCase]) -> None:
        self.window = window
        self.cases = cases
        self.case = cases[0]
        self.selected = 0
        self.row_height = 0.0
        self.show_all_comments = False
        window.title("Reddit replay | Archive evidence")
        screen_width, screen_height = window.winfo_screenwidth(), window.winfo_screenheight()
        width, height = min(1120, screen_width - 48), min(700, screen_height - 90)
        window.geometry(f"{width}x{height}+{(screen_width - width) // 2}+{(screen_height - height - 44) // 2}")
        window.minsize(min(890, width), min(600, height))
        window.configure(bg=INK)

        main = tk.Frame(window, bg=INK, padx=24, pady=20)
        main.pack(fill="both", expand=True)
        tabs = tk.Frame(main, bg=INK)
        tabs.pack(fill="x", pady=(0, 12))
        self.tabs = []
        for index, case in enumerate(cases):
            button = tk.Button(
                tabs, text=case.name, command=lambda selected=index: self.show_case(selected),
                font=("Segoe UI", 10, "bold"), padx=14, pady=6, relief="flat", borderwidth=0,
                activebackground=LINE, activeforeground=TEXT, cursor="hand2",
            )
            button.pack(side="left", padx=(0, 6))
            self.tabs.append(button)

        self.heading = _label(main, "", 25, bold=True)
        self.heading.pack(fill="x")
        self.summary = _label(main, "", color=MUTED)
        self.summary.pack(fill="x", pady=(3, 12))
        self.summary.bind("<Configure>", lambda event: self.summary.configure(wraplength=event.width))
        self.metrics = tk.Frame(main, bg=INK)
        self.metrics.pack(fill="x", pady=(0, 14))

        body = tk.Frame(main, bg=INK)
        body.pack(fill="both", expand=True)
        body.columnconfigure(0, weight=3, uniform="body")
        body.columnconfigure(1, weight=2, uniform="body")
        body.rowconfigure(0, weight=1)
        plot_panel = tk.Frame(body, bg=PANEL, padx=13, pady=12)
        plot_panel.grid(row=0, column=0, sticky="nsew", padx=(0, 7))
        self.plot_title = _label(plot_panel, "", 14, bold=True)
        self.plot_title.pack(fill="x")
        self.plot_caption = _label(plot_panel, "", 9, MUTED)
        self.plot_caption.pack(fill="x")
        self.activity_toggle = tk.Button(plot_panel, command=self._toggle_activity, relief="flat", bg=LINE, fg=TEXT,
                                         activebackground=TEAL, activeforeground=INK, padx=9, pady=4)
        self.plot = tk.Canvas(plot_panel, bg=PANEL, highlightthickness=0, takefocus=True, height=125)
        self.plot.pack(fill="both", expand=True, pady=(7, 0))
        self.plot.bind("<Configure>", self.draw)
        self.plot.bind("<Button-1>", self._choose_row)
        self.plot.bind("<Up>", lambda _event: self._move_selection(-1))
        self.plot.bind("<Down>", lambda _event: self._move_selection(1))

        self.detail = tk.Frame(body, bg=PANEL, padx=14, pady=13)
        self.detail.grid(row=0, column=1, sticky="nsew", padx=(7, 0))
        self.show_case(0)

    def show_case(self, index: int) -> None:
        self.case = self.cases[index]
        self.selected = 0
        self.show_all_comments = False
        self.heading.configure(text=self.case.heading)
        self.summary.configure(text=self.case.summary)
        for offset, button in enumerate(self.tabs):
            button.configure(bg=TEAL if index == offset else PANEL, fg=INK if index == offset else TEXT)
        for card in self.metrics.winfo_children():
            card.destroy()
        columns = len(self.case.metrics)
        for column, (label, value) in enumerate(self.case.metrics.items()):
            self.metrics.columnconfigure(column, weight=1, uniform="metrics")
            card = tk.Frame(self.metrics, bg=PANEL, padx=10, pady=6)
            card.grid(row=0, column=column, padx=(0, 5 if column < columns - 1 else 0), sticky="ew")
            _label(card, f"{value:,}", 20, TEAL, True).pack(fill="x")
            _label(card, label, 9, MUTED).pack(fill="x")
        for column in range(columns, 8):
            self.metrics.columnconfigure(column, weight=0, uniform="")
        if self.case.activity:
            self.plot_title.configure(text="Comments around the cross-link")
            self.plot_caption.configure(text="Each bar covers the same amount of time in both threads.")
            self.activity_toggle.configure(text="Show all identifiable comments")
            self.activity_toggle.pack(anchor="w", pady=(6, 0), before=self.plot)
        elif self.case.name == "Domain sharing":
            self.plot_title.configure(text="Accounts, articles, publisher")
            self.plot_caption.configure(text="Each article label represents a distinct normalized URL.")
            self.activity_toggle.pack_forget()
        else:
            self.plot_title.configure(text="Time between posts")
            self.plot_caption.configure(text="Select a row to see both posts. Horizontal scale is logarithmic.")
            self.activity_toggle.pack_forget()
        self.draw()
        self._show_detail()

    def draw(self, _event: tk.Event | None = None) -> None:
        canvas = self.plot
        canvas.delete("all")
        width, height = canvas.winfo_width(), canvas.winfo_height()
        if self.case.activity:
            self.row_height = 0
            self._draw_activity(self.case.activity, width, height)
            return
        if self.case.domain_trail:
            self.row_height = 0
            self._draw_domain_trail(self.case.domain_trail, width, height)
            return
        rows = self.case.comparisons
        if not rows:
            self.row_height = 0
            canvas.create_text(8, 16, anchor="w", text="No shared-post evidence in this sample.", fill=MUTED)
            if self.case.footprint:
                self._draw_footprint(width, 49)
            return
        reserved = 130 if self.case.footprint else 0
        self.row_height = min(82, max(18, (height - 44 - reserved) / len(rows)))
        left, right = 124, max(125, width - 39)
        top = 34
        bottom = top + self.row_height * len(rows)
        ticks = (5, 60, 3600, 86400, 14 * 86400)
        scale_max = max(ticks[-1], *(row.gap_seconds for row in rows))

        def x_for(seconds: float) -> float:
            return left + (right - left) * math.log10(max(1, seconds)) / math.log10(scale_max)

        for seconds, label in zip(ticks, ("5s live gap", "1m", "1h", "1d", "14d")):
            x = x_for(seconds)
            reference = seconds == 5
            canvas.create_line(x, top - 4, x, bottom, fill=AMBER if reference else LINE, dash=(3, 5))
            canvas.create_text(x, 14, text=label, fill=AMBER if reference else MUTED, font=("Segoe UI", 9))
        for index, row in enumerate(rows):
            y = top + (index + 0.5) * self.row_height
            selected = index == self.selected
            color = AMBER if selected else TEAL
            if selected:
                canvas.create_rectangle(0, y - self.row_height / 2 + 2, width, y + self.row_height / 2 - 2,
                                        fill="#233749", outline="")
                x = x_for(5)
                canvas.create_line(x, y - self.row_height / 2 + 2, x, y + self.row_height / 2 - 2,
                                   fill=AMBER, dash=(3, 5))
            canvas.create_text(7, y, text=row.story, anchor="w", fill=TEXT if selected else MUTED, font=("Segoe UI", 9))
            x = x_for(row.gap_seconds)
            canvas.create_line(left, y, x, y, fill=color, width=3)
            canvas.create_oval(x - 4, y - 4, x + 4, y + 4, fill=color, outline="")
            anchor, label_x, label_y = ("se", x - 5, y - 3) if x > width - 80 else ("w", x + 7, y)
            canvas.create_text(label_x, label_y, text=duration(row.gap_seconds), anchor=anchor, fill=color,
                               font=("Segoe UI", 9, "bold"))
        if self.case.footprint:
            self._draw_footprint(width, bottom + 13)

    def _draw_footprint(self, width: int, top: float) -> None:
        footprint = self.case.footprint
        if footprint is None:
            return
        canvas = self.plot
        canvas.create_text(7, top, anchor="nw", text="Where this account posted", fill=TEXT, font=("Segoe UI", 10, "bold"))
        names = footprint.communities[:7]
        if len(footprint.communities) > 7:
            names.append(f"+{len(footprint.communities) - 7} more")
        hub_x, hub_y = 65, top + 72
        column_width = (width - 140) / 2
        community_positions = []
        for index, community in enumerate(names):
            x = 127 + index % 2 * column_width
            y = top + 29 + index // 2 * 22
            canvas.create_line(hub_x, hub_y, x + 3, y, fill=LINE)
            community_positions.append((community, x, y))
        for community, x, y in community_positions:
            canvas.create_rectangle(x, y - 9, x + column_width - 8, y + 9, fill=INK, outline=LINE)
            canvas.create_text(x + 8, y, text=community, anchor="w", fill=MUTED, font=("Segoe UI", 9))
        canvas.create_rectangle(7, hub_y - 12, 118, hub_y + 12, fill=TEAL, outline="")
        canvas.create_text(hub_x, hub_y, text=footprint.account, fill=INK, font=("Segoe UI", 9, "bold"))

    def _choose_row(self, event: tk.Event) -> None:
        if self.row_height and event.y >= 34:
            index = int((event.y - 34) / self.row_height)
            if index < len(self.case.comparisons):
                self.plot.focus_set()
                self._select(index)

    def _move_selection(self, offset: int) -> None:
        if self.case.comparisons:
            self._select(max(0, min(len(self.case.comparisons) - 1, self.selected + offset)))

    def _select(self, index: int) -> None:
        self.selected = index
        self.draw()
        self._show_detail()

    def _show_detail(self) -> None:
        for child in self.detail.winfo_children():
            child.destroy()
        if self.case.activity:
            self._activity_detail(self.case.activity)
            return
        if self.case.domain_trail:
            self._domain_detail(self.case.domain_trail)
            return
        if not self.case.comparisons:
            _label(self.detail, "No matching posts", 14, bold=True).pack(fill="x")
            return
        row = self.case.comparisons[self.selected]
        identity = "Same account" if row.first.account == row.second.account else "Two distinct accounts"
        _label(self.detail, row.story, 17, bold=True).pack(fill="x")
        description = row.kind if row.kind in {"Same-account repost", "Different-account share"} else f"{identity} · {row.kind}"
        _label(self.detail, description, 10, TEAL).pack(fill="x", pady=(2, 8))
        self._observation(row.first, "Earlier post", TEAL)
        _label(self.detail, f"↓  {duration(row.gap_seconds)} later", 12, AMBER, True).pack(fill="x", pady=(3, 4))
        self._observation(row.second, "Later post", TEAL if row.first.account == row.second.account else AMBER)
        _label(self.detail, "Net scores and comment counts are archive snapshots.", 9, MUTED).pack(fill="x", pady=(7, 0))

    def _observation(self, post: Observation, label: str, color: str) -> None:
        card = tk.Frame(self.detail, bg=INK, padx=10, pady=5)
        card.pack(fill="x")
        _label(card, label, 9, MUTED).pack(fill="x")
        _label(card, f"{post.account}   ·   {post.community}", 12, color, True).pack(fill="x")
        score = "—" if post.score is None else f"{post.score:,}"
        comments = "—" if post.comments is None else f"{post.comments:,}"
        _label(card, f"Net score {score}     Comments {comments}", 10).pack(fill="x")

    def _toggle_activity(self) -> None:
        self.show_all_comments = not self.show_all_comments
        self.activity_toggle.configure(text="Show source-member comments" if self.show_all_comments else "Show all identifiable comments")
        self.draw()
        self._show_detail()

    def _draw_activity(self, activity: ThreadActivity, width: int, height: int) -> None:
        canvas = self.plot
        target = activity.linked_identified if self.show_all_comments else activity.linked_members
        comparison = activity.comparison_identified if self.show_all_comments else activity.comparison_members
        left, right, top, bottom = 35, max(36, width - 10), 58, max(59, height - 37)
        midpoint = len(target) // 2
        step = (right - left) / len(target)
        maximum = max(1, *target, *comparison)
        tick_step = max(1, math.ceil(maximum / 4))
        ceiling = math.ceil(maximum / tick_step) * tick_step
        every = max(2, 2 * math.ceil(len(target) / 12))
        for value in range(0, ceiling + 1, tick_step):
            y = bottom - (bottom - top) * value / ceiling
            canvas.create_line(left, y, right, y, fill=LINE)
            canvas.create_text(left - 6, y, text=str(value), anchor="e", fill=MUTED, font=("Segoe UI", 9))
        for index, pair in enumerate(zip(target, comparison)):
            center = left + (index + 0.5) * step
            bar_width = max(2, step * 0.28)
            for offset, (value, color) in enumerate(zip(pair, (TEAL, AMBER))):
                x = center + (offset - 1) * bar_width + (offset - 0.5) * 3
                if value:
                    y = bottom - (bottom - top) * value / ceiling
                    canvas.create_rectangle(x, y, x + bar_width, bottom, fill=color, outline="")
            minute = (index - midpoint) * activity.interval_minutes
            if index % every == 0:
                tick = f"{minute // 60:+d}h" if minute % 60 == 0 else f"{minute:+d}m"
                canvas.create_text(left + index * step, bottom + 12, text=tick, fill=MUTED, font=("Segoe UI", 9))
        event_x = left + midpoint * step
        canvas.create_line(event_x, top - 9, event_x, bottom, fill=TEXT, dash=(4, 4))
        canvas.create_text(event_x, top - 19, text="Cross-link", fill=TEXT, font=("Segoe UI", 9, "bold"))
        canvas.create_text(left, 12, text="Linked thread", fill=TEAL, anchor="w", font=("Segoe UI", 10, "bold"))
        canvas.create_text(left + 117, 12, text="Comparison thread", fill=AMBER, anchor="w", font=("Segoe UI", 10, "bold"))

    def _activity_detail(self, activity: ThreadActivity) -> None:
        midpoint = len(activity.linked_members) // 2
        _label(self.detail, f"r/{activity.source}  →  r/{activity.target}", 15, bold=True).pack(fill="x", pady=(0, 10))
        if self.show_all_comments:
            series = activity.linked_identified, activity.comparison_identified
            label = "Archived comments with identifiable authors"
        else:
            series = activity.linked_members, activity.comparison_members
            label = "Comments from accounts with prior source activity and no observed target activity"
        note = _label(self.detail, label, 10, MUTED)
        note.pack(fill="x", pady=(0, 8))
        note.bind("<Configure>", lambda event: note.configure(wraplength=event.width))
        for title, values, color in zip(("Linked thread", "Comparison thread"), series, (TEAL, AMBER)):
            card = tk.Frame(self.detail, bg=INK, padx=10, pady=6)
            card.pack(fill="x", pady=(0, 6))
            _label(card, title, 10, color, True).pack(fill="x")
            _label(card, f"{sum(values[:midpoint]):,} before    →    {sum(values[midpoint:]):,} after", 13, bold=True).pack(fill="x")
        reference = "Comparison aligned by thread age." if activity.age_aligned else "Both threads use the same clock time."
        explanation = _label(self.detail, reference, 9, MUTED)
        explanation.pack(fill="x", pady=(3, 0))
        explanation.bind("<Configure>", lambda event: explanation.configure(wraplength=event.width))
        before, after = sum(activity.linked_identified[:midpoint]), sum(activity.linked_identified[midpoint:])
        if before and after:
            percentages = (
                sum(activity.linked_members[:midpoint]) / before, sum(activity.linked_members[midpoint:]) / after,
            )
            _label(self.detail, f"Linked-thread source share: {percentages[0]:.1%} → {percentages[1]:.1%}",
                   10, TEAL).pack(fill="x", pady=(6, 0))
        if activity.comments_screened:
            summary = f"Co-commenting: {activity.co_commenting_pairs:,} pairs across {activity.threads_screened} threads."
            _label(self.detail, summary, 9, MUTED).pack(fill="x", pady=(6, 0))

    def _draw_domain_trail(self, trail: DomainTrail, width: int, height: int) -> None:
        canvas = self.plot
        left, middle, right = width * 0.16, width * 0.5, width * 0.84
        publisher_y = height * 0.51
        for x, title in ((left, "Accounts"), (middle, "Articles"), (right, "Publisher")):
            canvas.create_text(x, 25, text=title, fill=MUTED, font=("Segoe UI", 10, "bold"))
        nodes = []
        for index, (articles, color) in enumerate(zip(trail.articles_by_account, (TEAL, AMBER)), start=1):
            row_y = height * (0.3 if index == 1 else 0.72)
            visible = articles[:4]
            if len(articles) > 4:
                visible = [*visible, f"+{len(articles) - 4} more"]
            for article_index, article in enumerate(visible):
                y = row_y + (article_index - (len(visible) - 1) / 2) * 27
                canvas.create_line(left, row_y, middle, y, fill=color, width=2)
                canvas.create_line(middle, y, right, publisher_y, fill=LINE, width=2)
                nodes.append((middle, y, article, color))
            nodes.append((left, row_y, f"Account {index:02}", color))
        nodes.append((right, publisher_y, trail.publisher, TEXT))
        for x, y, title, color in nodes:
            half_width = min(60, width * 0.14)
            canvas.create_rectangle(x - half_width, y - 11, x + half_width, y + 11, fill=INK, outline=color)
            canvas.create_text(x, y, text=title, fill=color, font=("Segoe UI", 10, "bold"))

    def _domain_detail(self, trail: DomainTrail) -> None:
        _label(self.detail, trail.publisher, 17, bold=True).pack(fill="x", pady=(0, 7))
        for index, (articles, color) in enumerate(zip(trail.articles_by_account, (TEAL, AMBER)), start=1):
            card = tk.Frame(self.detail, bg=INK, padx=10, pady=6)
            card.pack(fill="x", pady=(0, 6))
            _label(card, f"Account {index:02}", 11, color, True).pack(fill="x")
            _label(card, f"{len(articles)} distinct article URLs", 11).pack(fill="x")
        note = _label(self.detail, "A publisher in common gives a reviewer a lead. Independent readers can share the same source.",
                      10, MUTED)
        note.pack(fill="x", pady=(4, 0))
        note.bind("<Configure>", lambda event: note.configure(wraplength=event.width))


def open_evidence_view(window: tk.Tk | tk.Toplevel, cases: list[EvidenceCase], *, explore: bool = False) -> None:
    if not explore:
        activity = None
        for case in cases:
            if case.activity is not None:
                counts = case.activity.linked_identified
                midpoint = len(counts) // 2
                if any(counts[:midpoint]) and any(counts[midpoint:]):
                    activity = case
                    break
        historical = next((case for case in cases if case.name == "Historical case" and len(case.comparisons) == 2
                           and case.metrics.get("Live rule pairs") == 0
                           and all(row.kind == "Rare shared link" and row.gap_seconds > 5 for row in case.comparisons)), None)
        if activity and historical:
            from .guided_evidence import GuidedEvidence

            GuidedEvidence(window, activity, historical)
            return
    EvidenceView(window, cases)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("evidence", type=Path, help="aliased archive evidence exported by demo.prepare_evidence")
    parser.add_argument("--explore", action="store_true", help="open the full archive explorer")
    args = parser.parse_args()
    try:
        cases = load_cases(args.evidence)
    except (OSError, ValueError, KeyError, TypeError) as error:
        parser.exit(1, f"{parser.prog}: {error}\n")
    window = tk.Tk()
    open_evidence_view(window, cases, explore=args.explore)
    window.mainloop()


if __name__ == "__main__":
    main()
