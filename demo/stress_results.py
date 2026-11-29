"""Show the one-link and two-link results from a saved archive evaluation."""

import json
import tkinter as tk
from dataclasses import dataclass
from pathlib import Path
from tkinter import ttk


@dataclass(frozen=True)
class StressComparison:
    trials: int
    days: int
    rows: tuple[tuple[str, int, int], ...]

    @classmethod
    def load(cls, path: Path, post_count: int) -> "StressComparison | None":
        report = json.loads(path.read_text(encoding="utf-8-sig"))
        rows = []
        totals = set()
        for key, label in (("single_link", "One shared URL"), ("links", "Two distinct URLs")):
            method = report.get(key, {})
            stress = method.get("archive_stress")
            if stress is None or method.get("unlabeled_background", {}).get("posts") != post_count:
                return None
            trials, days = stress["trials"], stress["utc_days"]
            cases = stress["cases_by_profile"]
            if trials <= 0 or days <= 0 or sum(case["trials"] for case in cases) != trials:
                return None
            caught = sum(case["planted_pairs_found"] for case in cases)
            mixed = sum(case["mixed_pairs"] for case in cases)
            if not 0 <= caught <= trials or mixed < 0:
                return None
            totals.add((trials, days))
            rows.append((label, caught, mixed))
        if len(totals) != 1:
            return None
        (trials, days), = totals
        return cls(trials, days, tuple(rows))


def show_stress_results(parent: tk.Tk, results: StressComparison) -> None:
    window = tk.Toplevel(parent)
    window.title("One link or two?")
    window.transient(parent)
    content = ttk.Frame(window, padding=16)
    content.pack(fill="both", expand=True)
    ttk.Label(content, text=f"{results.trials} planted trials across {results.days} archive days").pack(anchor="w", pady=(0, 10))

    table = ttk.Treeview(content, columns=("rule", "caught", "mixed"), show="headings", height=len(results.rows), selectmode="none")
    table.heading("rule", text="Live rule", anchor="w")
    table.heading("caught", text="Planted pairs caught")
    table.heading("mixed", text="Mixed flags")
    table.column("rule", width=155, anchor="w")
    table.column("caught", width=150, anchor="center")
    table.column("mixed", width=100, anchor="center")
    for label, caught, mixed in results.rows:
        table.insert("", "end", values=(label, f"{caught}/{results.trials}", mixed))
    table.pack(fill="both", expand=True)

    ttk.Label(content, text="Mixed flags link a planted account to an archived account.",
              wraplength=405, justify="left").pack(anchor="w", pady=(10, 0))
