"""Read-only views of the posts that support an edge or a privacy flag."""

import tkinter as tk
from collections import Counter
from dataclasses import dataclass
from tkinter import ttk


@dataclass(frozen=True)
class PostComparison:
    title: str
    accounts: tuple[str, str]
    columns: tuple[str, str]


def _post_text(parent: tk.Widget, *, width: int, height: int) -> tk.Text:
    style = ttk.Style(parent)
    background = style.lookup("Panel.TLabel", "background")
    foreground = style.lookup("Panel.TLabel", "foreground")
    return tk.Text(parent, wrap="word", width=width, height=height, padx=12, pady=12, borderwidth=0,
                   highlightthickness=0, font="TkDefaultFont", background=background, foreground=foreground)


def _panel(parent: tk.Widget) -> tk.Text:
    container = ttk.Frame(parent)
    container.pack(fill="both", expand=True)
    text = _post_text(container, width=38, height=14)
    scrollbar = ttk.Scrollbar(container, orient="vertical", command=text.yview)
    text.configure(yscrollcommand=scrollbar.set)
    scrollbar.pack(side="right", fill="y")
    text.pack(side="left", fill="both", expand=True)
    return text


def _write(widget: tk.Text, value: str) -> None:
    widget.configure(state="normal")
    widget.delete("1.0", "end")
    widget.insert("1.0", value)
    widget.configure(state="disabled")


def _show_stacked_comparisons(window: tk.Toplevel, comparisons: list[PostComparison]) -> None:
    window.geometry("900x660")
    window.minsize(560, 340)
    outer = ttk.Frame(window, padding=12)
    outer.pack(fill="both", expand=True)
    count = len(comparisons)
    label = "Matching post pair" if count == 1 else f"{count} matching post pairs"
    ttk.Label(outer, text=label, style="PanelTitle.TLabel").pack(anchor="w", fill="x", pady=(0, 10))

    background = ttk.Style(window).lookup("TFrame", "background")
    canvas = tk.Canvas(outer, background=background, highlightthickness=0, yscrollincrement=24)
    scrollbar = ttk.Scrollbar(outer, orient="vertical", command=canvas.yview)
    canvas.configure(yscrollcommand=scrollbar.set)
    scrollbar.pack(side="right", fill="y")
    canvas.pack(side="left", fill="both", expand=True)
    content = ttk.Frame(canvas)
    listing = canvas.create_window(0, 0, window=content, anchor="nw")
    canvas.bind("<Configure>", lambda event: canvas.itemconfigure(listing, width=event.width))
    content.bind("<Configure>", lambda _event: canvas.configure(scrollregion=canvas.bbox(listing)))

    def scroll(event: tk.Event) -> str:
        if event.num in (4, 5):
            steps = -1 if event.num == 4 else 1
        else:
            steps = int(-event.delta / 120) or (-1 if event.delta > 0 else 1)
        canvas.yview_scroll(steps * 3, "units")
        return "break"

    def fit_height(event: tk.Event) -> None:
        text = event.widget
        if event.width > 24:
            height = int(text.tk.call(str(text), "count", "-update", "-displaylines", "1.0", "end"))
            if int(text.cget("height")) != height:
                text.configure(height=height)

    wheel_events = ("<MouseWheel>", "<Button-4>", "<Button-5>")
    for sequence in wheel_events:
        window.bind(sequence, scroll)
    for comparison in comparisons:
        row = ttk.Frame(content, padding=10, style="Panel.TFrame")
        row.pack(fill="x", pady=(0, 10))
        ttk.Label(row, text=comparison.title, style="PanelTitle.TLabel").grid(
            row=0, column=0, columnspan=2, sticky="w", pady=(0, 6),
        )
        for index, (account, preview) in enumerate(zip(comparison.accounts, comparison.columns)):
            row.columnconfigure(index, weight=1, uniform="posts")
            column = ttk.Frame(row, style="Panel.TFrame")
            column.grid(row=1, column=index, sticky="nsew", padx=(0, 5) if index == 0 else (5, 0))
            ttk.Label(column, text=account, style="Panel.TLabel").pack(anchor="w")
            text = _post_text(column, width=1, height=5)
            _write(text, preview)
            text.pack(fill="x")
            text.bind("<Configure>", fit_height)
            for sequence in wheel_events:
                text.bind(sequence, scroll)


def show_comparisons(parent: tk.Tk, comparisons: list[PostComparison], *, stacked: bool = False) -> None:
    if not comparisons:
        return
    window = tk.Toplevel(parent)
    window.title("Posts behind the selected edge")
    if stacked:
        _show_stacked_comparisons(window, comparisons)
        return
    window.geometry("820x520")
    outer = ttk.Frame(window, padding=12)
    outer.pack(fill="both", expand=True)
    titles = Counter(item.title for item in comparisons)
    choices = ttk.Combobox(outer, state="readonly", values=[
        f"{index}. {item.title}" if titles[item.title] > 1 else item.title
        for index, item in enumerate(comparisons, 1)
    ])
    choices.pack(fill="x", pady=(0, 8))
    row = ttk.Frame(outer)
    row.pack(fill="both", expand=True)
    headers, panels = [], []
    for index in range(2):
        row.columnconfigure(index, weight=1, uniform="posts")
        column = ttk.Frame(row)
        column.grid(row=0, column=index, sticky="nsew", padx=(0, 5) if index == 0 else (5, 0))
        header = ttk.Label(column)
        header.pack(anchor="w")
        headers.append(header)
        panels.append(_panel(column))
    row.rowconfigure(0, weight=1)

    def update(_event: tk.Event | None = None) -> None:
        item = comparisons[choices.current()]
        for label, panel, account, text in zip(headers, panels, item.accounts, item.columns):
            label.configure(text=account)
            _write(panel, text)

    choices.current(0)
    choices.bind("<<ComboboxSelected>>", update)
    update()


def show_redacted_post(parent: tk.Tk, text: str) -> None:
    window = tk.Toplevel(parent)
    window.title("Redacted archived post")
    window.geometry("680x370")
    outer = ttk.Frame(window, padding=12)
    outer.pack(fill="both", expand=True)
    _write(_panel(outer), text)
