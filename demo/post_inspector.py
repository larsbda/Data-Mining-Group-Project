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
    urls: tuple[str, ...] = ()


def _panel(parent: tk.Widget, *, height: int = 14) -> tk.Text:
    container = ttk.Frame(parent)
    container.pack(fill="both", expand=True)
    style = ttk.Style(parent)
    background = style.lookup("Panel.TLabel", "background")
    foreground = style.lookup("Panel.TLabel", "foreground")
    text = tk.Text(container, wrap="word", width=38, height=height, padx=12, pady=12, borderwidth=0,
                   highlightthickness=0, font="TkDefaultFont", background=background, foreground=foreground)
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


def show_comparisons(parent: tk.Tk, comparisons: list[PostComparison]) -> None:
    if not comparisons:
        return
    window = tk.Toplevel(parent)
    window.title("Posts behind the selected edge")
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
    links = ttk.Frame(outer)
    ttk.Label(links, text="Original URLs observed in the archive").pack(anchor="w")
    link_text = _panel(links, height=4)

    def update(_event: tk.Event | None = None) -> None:
        item = comparisons[choices.current()]
        for label, panel, account, text in zip(headers, panels, item.accounts, item.columns):
            label.configure(text=account)
            _write(panel, text)
        if item.urls:
            links.pack(fill="x", pady=(8, 0))
            _write(link_text, "\n".join(item.urls))
        else:
            links.pack_forget()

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
