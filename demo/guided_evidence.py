"""A three-step archive walkthrough for the live showcase."""

import math
import tkinter as tk

from .prepare_evidence import EvidenceCase
from .evidence_view import AMBER, INK, LINE, MUTED, PANEL, TEAL, TEXT, _label, duration


class GuidedEvidence:
    def __init__(self, window: tk.Tk | tk.Toplevel, activity: EvidenceCase, historical: EvidenceCase) -> None:
        self.window = window
        self.activity = activity.activity
        self.historical = historical
        self.step = 0
        window.title("Reddit replay | Showcase walkthrough")
        screen_width, screen_height = window.winfo_screenwidth(), window.winfo_screenheight()
        width, height = min(1120, screen_width - 48), min(680, screen_height - 90)
        window.geometry(f"{width}x{height}+{(screen_width - width) // 2}+{(screen_height - height - 44) // 2}")
        window.minsize(min(830, width), min(530, height))
        window.configure(bg=INK)

        frame = tk.Frame(window, bg=INK, padx=34, pady=26)
        frame.pack(fill="both", expand=True)
        self.title = _label(frame, "", 27, bold=True)
        self.title.pack(fill="x")
        self.subtitle = _label(frame, "", 12, MUTED)
        self.subtitle.pack(fill="x", pady=(4, 18))
        self.chart = tk.Canvas(frame, bg=PANEL, highlightthickness=0)
        self.chart.pack(fill="both", expand=True)
        self.chart.bind("<Configure>", self.draw)
        footer = tk.Frame(frame, bg=INK)
        footer.pack(fill="x", pady=(16, 0))
        self.progress = _label(footer, "", 10, MUTED)
        self.progress.pack(side="left")
        self.action = tk.Button(footer, command=self.advance, bg=TEAL, fg=INK, activebackground=TEXT,
                                relief="flat", font=("Segoe UI", 12, "bold"), padx=20, pady=9, cursor="hand2")
        self.action.pack(side="right")
        self.action.bind("<Return>", lambda _event: self.advance())
        self.action.focus_set()
        self.show_step()

    def advance(self) -> None:
        self.step = (self.step + 1) % 3
        self.show_step()

    def show_step(self) -> None:
        activity = self.activity
        if activity is None:
            return
        route = f"r/{activity.source} → r/{activity.target}"
        hours = len(activity.linked_members) * activity.interval_minutes / 120
        stages = (
            ("Did the cross-link bring in a wave?", f"{route}  ·  {hours:g} hours on either side of the link", "Reveal the share"),
            ("How much did their share change?", route, "See the historical pair"),
            ("A pair surfaced in historical review", "Two rare-link matches  ·  Time between posts on a logarithmic scale", "Restart walkthrough"),
        )
        title, subtitle, action = stages[self.step]
        self.title.configure(text=title)
        self.subtitle.configure(text=subtitle)
        self.action.configure(text=action)
        self.progress.configure(text=f"{self.step + 1} of 3")
        self.draw()

    def draw(self, _event: tk.Event | None = None) -> None:
        self.chart.delete("all")
        width, height = self.chart.winfo_width(), self.chart.winfo_height()
        if width <= 1 or height <= 1:
            return
        if self.step == 2:
            self._timing(width, height)
        else:
            self._activity(width, height)

    def _text(self, x: float, y: float, value: str, size: int, color: str = TEXT, *, anchor: str = "w") -> None:
        self.chart.create_text(x, y, text=value, fill=color, anchor=anchor, font=("Segoe UI", size, "bold" if size >= 18 else "normal"))

    def _activity(self, width: int, height: int) -> None:
        activity = self.activity
        if activity is None:
            return
        midpoint = len(activity.linked_members) // 2
        counts = sum(activity.linked_members[:midpoint]), sum(activity.linked_members[midpoint:])
        totals = sum(activity.linked_identified[:midpoint]), sum(activity.linked_identified[midpoint:])
        ratios = tuple(count / total for count, total in zip(counts, totals))
        labels = tuple(f"{count:,}" for count in counts) if self.step == 0 else tuple(f"{ratio:.1%}" for ratio in ratios)
        fractions = tuple(count / max(1, *counts) for count in counts) if self.step == 0 else ratios
        qualifier = "Comments from people previously active in the source community" if self.step == 0 else "Source-community share of all identifiable comments"
        self._text(width / 2, height * 0.12, qualifier, 12, MUTED, anchor="center")
        for index, (label, fraction, color) in enumerate(zip(labels, fractions, (MUTED, TEAL))):
            center = width * (0.28 if index == 0 else 0.72)
            self._text(center, height * 0.27, "Before the link" if index == 0 else "After the link", 12, MUTED, anchor="center")
            self._text(center, height * 0.47, label, min(60, height // 6), color, anchor="center")
            left, right = center - width * 0.16, center + width * 0.16
            y = height * 0.64
            self.chart.create_rectangle(left, y, right, y + 12, fill=LINE, outline="")
            if fraction:
                self.chart.create_rectangle(left, y, left + (right - left) * fraction, y + 12, fill=color, outline="")
            if self.step == 1:
                self._text(center, height * 0.77, f"{counts[index]:,} of {totals[index]:,} comments", 12, MUTED, anchor="center")
        if self.step == 1:
            points = (ratios[1] - ratios[0]) * 100
            self._text(width / 2, height * 0.91, f"Change in share: {points:+.1f} percentage points", 13, TEAL, anchor="center")

    def _timing(self, width: int, height: int) -> None:
        rows = self.historical.comparisons[:2]
        left, right = width * 0.16, width * 0.86
        limit = max(14 * 86400, *(row.gap_seconds for row in rows))

        def position(seconds: float) -> float:
            return left + (right - left) * math.log10(max(1, seconds)) / math.log10(limit)

        for seconds, label in ((5, "5s live cutoff"), (60, "1m"), (3600, "1h"), (86400, "1d"), (14 * 86400, "14d")):
            x = position(seconds)
            color = AMBER if seconds == 5 else LINE
            self.chart.create_line(x, height * 0.23, x, height * 0.74, fill=color, dash=(4, 5))
            self._text(x, height * 0.17, label, 11, AMBER if seconds == 5 else MUTED, anchor="center")
        for index, row in enumerate(rows):
            y = height * (0.41 + index * 0.21)
            x = position(row.gap_seconds)
            self._text(left - 17, y, f"Link {index + 1}", 12, MUTED, anchor="e")
            self.chart.create_line(left, y, x, y, fill=TEAL, width=4)
            self.chart.create_oval(x - 6, y - 6, x + 6, y + 6, fill=TEAL, outline="")
            self._text(x, y - 23, duration(row.gap_seconds), 19, TEAL, anchor="center")
        self._text(width / 2, height * 0.89, "Repeated sharing surfaced in historical review. The live rule missed it.", 12, MUTED, anchor="center")
