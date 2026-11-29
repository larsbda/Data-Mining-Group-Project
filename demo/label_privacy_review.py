"""Interactive Tkinter helper to label a blinded privacy-review packet."""

import argparse
import json
import re
import tempfile
import tkinter as tk
from pathlib import Path
from tkinter import ttk

from .privacy_review import LABEL_GUIDE


BACKGROUND = "#111821"
PANEL = "#192430"
TEXT = "#edf3f9"
MUTED = "#acbfd1"
LINE = "#354b60"
ACCENT = "#82e2c1"

LABEL_ORDER = (
    ("1", "likely_personal", "Likely personal", "#ff9f6b"),
    ("2", "other_contact", "Other contact", "#9bbaff"),
    ("3", "no_contact", "No contact", "#82e2c1"),
    ("4", "uncertain", "Uncertain", "#f4bb73"),
)
LABEL_COLORS = {key: color for _, key, _, color in LABEL_ORDER}
LABEL_TITLES = {key: title for _, key, title, _ in LABEL_ORDER}
REDACTED_TOKEN = re.compile(r"\[(EMAIL|PHONE|LINK|ACCOUNT|IP) REDACTED\]")


def save_packet(path: Path, packet: dict) -> None:
    """Atomically save the reviewer packet preserving exact schema."""
    content = json.dumps(packet, indent=2, ensure_ascii=False) + "\n"
    with tempfile.NamedTemporaryFile(
        mode="w", encoding="utf-8", dir=path.parent, delete=False
    ) as tmp:
        tmp.write(content)
        tmp_path = Path(tmp.name)
    tmp_path.replace(path)


class ReviewLabeler:
    def __init__(self, root: tk.Tk, packet_path: Path) -> None:
        self.root = root
        self.packet_path = packet_path
        self.packet = json.loads(packet_path.read_text(encoding="utf-8"))
        self.cases: list[dict] = self.packet["cases"]
        self.labels_guide: dict[str, str] = self.packet.get("labels", LABEL_GUIDE)
        self.index = next(
            (i for i, case in enumerate(self.cases) if case.get("label") not in LABEL_COLORS),
            0,
        )

        root.title(f"Blinded Privacy Review | {packet_path.name}")
        root.geometry("920x680")
        root.minsize(760, 560)
        root.configure(background=BACKGROUND)
        self._style()
        self._build()
        self._bind_keys()
        self._render()

    def _style(self) -> None:
        style = ttk.Style(self.root)
        style.theme_use("clam")
        style.configure("TFrame", background=BACKGROUND)
        style.configure("Panel.TFrame", background=PANEL)
        style.configure("TLabel", background=BACKGROUND, foreground=TEXT, font=("TkDefaultFont", 11))
        style.configure("Title.TLabel", background=BACKGROUND, foreground=TEXT, font=("TkDefaultFont", 18, "bold"))
        style.configure("Muted.TLabel", background=BACKGROUND, foreground=MUTED, font=("TkDefaultFont", 10))
        style.configure("Panel.TLabel", background=PANEL, foreground=TEXT, font=("TkDefaultFont", 11))
        style.configure("TButton", padding=(12, 8), background=LINE, foreground=TEXT, borderwidth=0)
        style.map("TButton", background=[("active", "#45637d"), ("disabled", PANEL)], foreground=[("disabled", MUTED)])
        style.configure("Horizontal.TProgressbar", troughcolor=PANEL, background=ACCENT, borderwidth=0)

    def _build(self) -> None:
        outer = ttk.Frame(self.root, padding=18)
        outer.pack(fill="both", expand=True)

        header = ttk.Frame(outer)
        header.pack(fill="x", pady=(0, 8))
        self.title_var = tk.StringVar()
        ttk.Label(header, textvariable=self.title_var, style="Title.TLabel").pack(side="left")
        self.status_badge = tk.Label(
            header, text="", bg=PANEL, fg=TEXT, padx=12, pady=4, font=("TkDefaultFont", 10, "bold")
        )
        self.status_badge.pack(side="right")

        progress_row = ttk.Frame(outer)
        progress_row.pack(fill="x", pady=(0, 12))
        self.progress_var = tk.StringVar()
        ttk.Label(progress_row, textvariable=self.progress_var, style="Muted.TLabel").pack(side="left")
        self.save_var = tk.StringVar(value=f"Auto-saving to {self.packet_path.name}")
        ttk.Label(progress_row, textvariable=self.save_var, style="Muted.TLabel").pack(side="right")

        self.progress_bar = ttk.Progressbar(outer, mode="determinate", maximum=max(len(self.cases), 1))
        self.progress_bar.pack(fill="x", pady=(0, 14))

        text_frame = ttk.Frame(outer, style="Panel.TFrame", padding=2)
        text_frame.pack(fill="both", expand=True, pady=(0, 14))
        self.text = tk.Text(
            text_frame,
            wrap="word",
            bg=PANEL,
            fg=TEXT,
            insertbackground=TEXT,
            padx=16,
            pady=14,
            borderwidth=0,
            highlightthickness=0,
            font=("TkDefaultFont", 12),
            spacing1=3,
            spacing3=4,
        )
        scrollbar = ttk.Scrollbar(text_frame, orient="vertical", command=self.text.yview)
        self.text.configure(yscrollcommand=scrollbar.set)
        scrollbar.pack(side="right", fill="y")
        self.text.pack(side="left", fill="both", expand=True)

        self.text.tag_configure("contact_redacted", background="#4d2619", foreground="#ffb38a", font=("TkDefaultFont", 12, "bold"))
        self.text.tag_configure("other_redacted", background="#1f354d", foreground="#9bbaff", font=("TkDefaultFont", 12, "bold"))

        buttons = ttk.Frame(outer)
        buttons.pack(fill="x", pady=(0, 10))
        self.choice_buttons: dict[str, tk.Button] = {}
        for col, (shortcut, key, title, color) in enumerate(LABEL_ORDER):
            buttons.columnconfigure(col, weight=1, uniform="choices")
            desc = self.labels_guide.get(key, "")
            btn = tk.Button(
                buttons,
                text=f"[{shortcut}] {title}\n{desc}",
                wraplength=190,
                justify="left",
                anchor="nw",
                bg=PANEL,
                fg=TEXT,
                activebackground="#26384a",
                activeforeground=TEXT,
                highlightthickness=2,
                highlightbackground=LINE,
                relief="flat",
                padx=10,
                pady=10,
                font=("TkDefaultFont", 10),
                command=lambda k=key: self.choose(k),
            )
            btn.grid(row=0, column=col, sticky="nsew", padx=(0 if col == 0 else 6, 0))
            self.choice_buttons[key] = btn

        nav = ttk.Frame(outer)
        nav.pack(fill="x")
        ttk.Button(nav, text="← Previous", command=self.prev_case).pack(side="left")
        ttk.Button(nav, text="Next →", command=self.next_case).pack(side="left", padx=(8, 0))
        ttk.Button(nav, text="Next unlabeled (N)", command=self.next_unlabeled).pack(side="left", padx=(8, 0))
        ttk.Button(nav, text="Clear label (0)", command=lambda: self.choose(None)).pack(side="left", padx=(8, 0))
        ttk.Label(nav, text="Shortcuts: 1–4 label & advance · ←/→ browse · N next unlabeled", style="Muted.TLabel").pack(side="right")

    def _bind_keys(self) -> None:
        for shortcut, key, _, _ in LABEL_ORDER:
            self.root.bind(shortcut, lambda _e, k=key: self.choose(k))
        self.root.bind("0", lambda _e: self.choose(None))
        self.root.bind("<BackSpace>", lambda _e: self.choose(None))
        self.root.bind("<Left>", lambda _e: self.prev_case())
        self.root.bind("<Right>", lambda _e: self.next_case())
        self.root.bind("n", lambda _e: self.next_unlabeled())
        self.root.bind("N", lambda _e: self.next_unlabeled())

    def _render(self) -> None:
        case = self.cases[self.index]
        labeled = sum(1 for item in self.cases if item.get("label") in LABEL_COLORS)
        total = len(self.cases)
        self.title_var.set(f"Case {case['id']}  ({self.index + 1} of {total})")
        done_note = " — ALL DONE! Ready to compare." if labeled == total else ""
        self.progress_var.set(f"Labeled: {labeled} / {total}{done_note}")
        self.progress_bar["value"] = labeled

        current = case.get("label")
        if current in LABEL_COLORS:
            self.status_badge.configure(text=f"Label: {LABEL_TITLES[current]}", bg=LABEL_COLORS[current], fg=BACKGROUND)
        else:
            self.status_badge.configure(text="Unlabeled", bg=LINE, fg=MUTED)

        for key, btn in self.choice_buttons.items():
            color = LABEL_COLORS[key]
            btn.configure(highlightbackground=color if current == key else LINE, bg="#223244" if current == key else PANEL)

        self.text.configure(state="normal")
        self.text.delete("1.0", "end")
        raw = case["redacted_text"]
        cursor = 0
        for match in REDACTED_TOKEN.finditer(raw):
            if match.start() > cursor:
                self.text.insert("end", raw[cursor:match.start()])
            tag = "contact_redacted" if match.group(1) in {"EMAIL", "PHONE"} else "other_redacted"
            self.text.insert("end", match.group(0), tag)
            cursor = match.end()
        if cursor < len(raw):
            self.text.insert("end", raw[cursor:])
        self.text.configure(state="disabled")
        self.text.yview_moveto(0.0)

    def choose(self, label: str | None) -> None:
        self.cases[self.index]["label"] = label
        save_packet(self.packet_path, self.packet)
        self.save_var.set(f"Saved {self.cases[self.index]['id']} → {label or 'unlabeled'}")
        if label is not None and self.index + 1 < len(self.cases):
            self.index += 1
        self._render()

    def prev_case(self) -> None:
        if self.index > 0:
            self.index -= 1
            self._render()

    def next_case(self) -> None:
        if self.index + 1 < len(self.cases):
            self.index += 1
            self._render()

    def next_unlabeled(self) -> None:
        total = len(self.cases)
        for offset in range(1, total + 1):
            candidate = (self.index + offset) % total
            if self.cases[candidate].get("label") not in LABEL_COLORS:
                self.index = candidate
                self._render()
                return


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "packet",
        type=Path,
        nargs="?",
        default=Path("data/interim/showcase-privacy-review/reviewer-a.json"),
        help="Path to reviewer-a.json or reviewer-b.json",
    )
    args = parser.parse_args()
    if not args.packet.is_file():
        parser.exit(1, f"Packet not found: {args.packet}\n")
    root = tk.Tk()
    ReviewLabeler(root, args.packet)
    root.mainloop()


if __name__ == "__main__":
    main()
