"""Generate dark-theme presentation charts for the AI3602 showcase."""

import json
import os
from pathlib import Path

os.environ.setdefault("MPLCONFIGDIR", "/tmp/mplconfig")

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np


ROOT = Path(__file__).resolve().parent.parent
INTERIM = ROOT / "data" / "interim"
OUT_DIR = Path(__file__).resolve().parent / "charts"

# Match demo/showcase.py palette
BG = "#111821"
PANEL = "#192430"
TEXT = "#edf3f9"
MUTED = "#acbfd1"
GRID = "#2b3d4f"
MINT = "#82e2c1"
AMBER = "#f4bb73"
BLUE = "#9bbaff"
CORAL = "#ff7b72"
PURPLE = "#c297ff"


def apply_style() -> None:
    plt.rcParams.update({
        "figure.facecolor": BG,
        "axes.facecolor": PANEL,
        "axes.edgecolor": GRID,
        "axes.labelcolor": TEXT,
        "axes.titlecolor": TEXT,
        "xtick.color": MUTED,
        "ytick.color": MUTED,
        "text.color": TEXT,
        "grid.color": GRID,
        "grid.linestyle": "--",
        "grid.alpha": 0.5,
        "font.sans-serif": ["DejaVu Sans", "Helvetica", "Arial"],
        "font.size": 10.5,
    })


def load_eval() -> dict:
    path = INTERIM / "showcase-four-subreddits.evaluation.json"
    return json.loads(path.read_text(encoding="utf-8"))


def load_lead() -> dict:
    path = INTERIM / "showcase-real-lead.lead.json"
    return json.loads(path.read_text(encoding="utf-8"))


def load_privacy_audit() -> dict:
    path = INTERIM / "showcase-privacy-expanded.privacy.json"
    return json.loads(path.read_text(encoding="utf-8"))


def chart_archive_stress(report: dict) -> None:
    methods = [
        ("timing", "Timing only\n(≤5s gap)"),
        ("single_link", "1 shared URL\n(≤5s gap)"),
        ("links", "2 distinct URLs\n(≤5s, 60s win)"),
        ("temporal_archive", "Time-weighted\n(offline score)"),
    ]
    labels = [label for _, label in methods]
    tight, spaced, delayed, mixed, arch_only = [], [], [], [], []
    for key, _ in methods:
        stress = report[key]["archive_stress"]
        cases = stress["cases_by_profile"]
        tight.append(sum(c["planted_pairs_found"] for c in cases if c["timing_profile"] == "tight"))
        spaced.append(sum(c["planted_pairs_found"] for c in cases if c["timing_profile"] == "spaced_rounds"))
        delayed.append(sum(c["planted_pairs_found"] for c in cases if c["timing_profile"] == "delayed"))
        mixed.append(sum(c["mixed_pairs"] for c in cases))
        arch_only.append(report[key]["unlabeled_background"]["unique_flagged_pairs"])

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(12.2, 4.9), gridspec_kw={"width_ratios": [1.15, 1]})
    fig.suptitle(
        "Archive Stress Test: 27 Planted Trials Inside 1,496 Real Subreddit Posts",
        fontsize=14, fontweight="bold", y=0.98,
    )

    x = np.arange(len(labels))
    w = 0.25
    b1 = ax1.bar(x - w, tight, width=w, color=MINT, label="Tight (0/2/30/33s) · max 9")
    b2 = ax1.bar(x, spaced, width=w, color=BLUE, label="Spaced (0/2/90/93s) · max 9")
    b3 = ax1.bar(x + w, delayed, width=w, color=PURPLE, label="Delayed (0/16/34/52s) · max 9")
    ax1.set_title("Planted Pairs Caught (by Timing Profile)", fontsize=11.5, fontweight="bold", pad=10)
    ax1.set_xticks(x)
    ax1.set_xticklabels(labels, fontsize=9.5)
    ax1.set_ylim(0, 11.2)
    ax1.set_ylabel("Pairs caught (out of 9 per profile)")
    ax1.grid(axis="y")
    ax1.set_axisbelow(True)
    ax1.legend(loc="upper right", frameon=True, facecolor=BG, edgecolor=GRID, fontsize=8.5)
    for bars in (b1, b2, b3):
        for bar in bars:
            val = int(bar.get_height())
            ax1.text(bar.get_x() + bar.get_width() / 2, val + 0.22, str(val),
                     ha="center", va="bottom", fontsize=8.5, fontweight="bold", color=TEXT if val else MUTED)

    w2 = 0.34
    c1 = ax2.bar(x - w2 / 2, mixed, width=w2, color=CORAL, label="Mixed flags (planted ↔ real user)")
    c2 = ax2.bar(x + w2 / 2, arch_only, width=w2, color=AMBER, label="Archive-only flags (untouched day)")
    ax2.set_title("Collateral & Background Flags (Lower Is Better)", fontsize=11.5, fontweight="bold", pad=10)
    ax2.set_xticks(x)
    ax2.set_xticklabels(labels, fontsize=9.5)
    ax2.set_ylim(0, 66)
    ax2.set_ylabel("Flagged account pairs")
    ax2.grid(axis="y")
    ax2.set_axisbelow(True)
    ax2.legend(loc="upper right", frameon=True, facecolor=BG, edgecolor=GRID, fontsize=8.5)
    for bars in (c1, c2):
        for bar in bars:
            val = int(bar.get_height())
            ax2.text(bar.get_x() + bar.get_width() / 2, val + 1.0, str(val),
                     ha="center", va="bottom", fontsize=9, fontweight="bold",
                     color=MINT if val == 0 else TEXT)

    fig.text(
        0.5, 0.015,
        "Key trade-off: 1-link catches 18/27 planted pairs with 15 mixed flags; 2-link catches 9/27 (all 9/9 tight) with 0 mixed and 0 archive-only flags.",
        ha="center", fontsize=9.5, color=MUTED,
    )
    plt.tight_layout(rect=(0, 0.05, 1, 0.93))
    fig.savefig(OUT_DIR / "01_archive_stress_tradeoff.png", dpi=220)
    plt.close(fig)


def chart_synthetic_holdout(report: dict) -> None:
    methods = [
        ("timing", "Timing only"),
        ("single_link", "1 shared URL"),
        ("links", "2 distinct URLs"),
        ("temporal_archive", "Time-weighted\n(offline)"),
    ]
    labels = [label for _, label in methods]
    tp = [report[k]["holdout"]["true_positive_pairs"] for k, _ in methods]
    fp = [report[k]["holdout"]["false_positive_pairs"] for k, _ in methods]
    f1 = [report[k]["holdout"]["pair_f1"] * 100 for k, _ in methods]
    prec = [report[k]["holdout"]["pair_precision"] * 100 for k, _ in methods]
    rec = [report[k]["holdout"]["pair_recall"] * 100 for k, _ in methods]

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(11.8, 4.7), gridspec_kw={"width_ratios": [1.05, 1]})
    fig.suptitle(
        "Held-Out Synthetic Evaluation: 8 Scenarios (7 Planted Pairs in 5 Groups)",
        fontsize=14, fontweight="bold", y=0.98,
    )

    x = np.arange(len(labels))
    w = 0.34
    b_tp = ax1.bar(x - w / 2, tp, width=w, color=MINT, label="True positive pairs (max 7)")
    b_fp = ax1.bar(x + w / 2, fp, width=w, color=CORAL, label="False positive pairs")
    ax1.axhline(7, color=MINT, linestyle=":", linewidth=1.2, alpha=0.7)
    ax1.set_title("Pair Detections vs. False Alarms", fontsize=11.5, fontweight="bold", pad=10)
    ax1.set_xticks(x)
    ax1.set_xticklabels(labels, fontsize=9.5)
    ax1.set_ylim(0, 18)
    ax1.set_ylabel("Account pairs")
    ax1.grid(axis="y")
    ax1.set_axisbelow(True)
    ax1.legend(loc="upper right", frameon=True, facecolor=BG, edgecolor=GRID, fontsize=8.8)
    for bar in b_tp:
        val = int(bar.get_height())
        ax1.text(bar.get_x() + bar.get_width() / 2, val + 0.35, f"{val}/7",
                 ha="center", va="bottom", fontsize=9, fontweight="bold", color=MINT)
    for bar in b_fp:
        val = int(bar.get_height())
        ax1.text(bar.get_x() + bar.get_width() / 2, val + 0.35, str(val),
                 ha="center", va="bottom", fontsize=9, fontweight="bold", color=CORAL)

    w3 = 0.24
    ax2.bar(x - w3, prec, width=w3, color=BLUE, label="Precision (%)")
    ax2.bar(x, rec, width=w3, color=AMBER, label="Recall (%)")
    b_f1 = ax2.bar(x + w3, f1, width=w3, color=MINT, label="Pair F1 (%)")
    ax2.set_title("Precision, Recall & Pair F1", fontsize=11.5, fontweight="bold", pad=10)
    ax2.set_xticks(x)
    ax2.set_xticklabels(labels, fontsize=9.5)
    ax2.set_ylim(0, 102)
    ax2.set_ylabel("Score (%)")
    ax2.grid(axis="y")
    ax2.set_axisbelow(True)
    ax2.legend(loc="upper left", frameon=True, facecolor=BG, edgecolor=GRID, fontsize=8.8)
    for bar, val in zip(b_f1, f1):
        ax2.text(bar.get_x() + bar.get_width() * 0.65, val + 2.2, f"{val:.1f}%",
                 ha="center", va="bottom", fontsize=8.2, fontweight="bold", color=MINT)

    fig.text(
        0.5, 0.015,
        "Thresholds tuned on 3 dev scenarios (5s gap selected for all live rules). Median alert delay: 2s (timing / 1-link) vs. 35s (2-link).",
        ha="center", fontsize=9.5, color=MUTED,
    )
    plt.tight_layout(rect=(0, 0.05, 1, 0.93))
    fig.savefig(OUT_DIR / "02_synthetic_holdout.png", dpi=220)
    plt.close(fig)


def chart_shuffle_controls(lead: dict) -> None:
    sub_day = lead["subreddit_day"]
    pub = lead["publisher_matched"]
    trials = sub_day["trials"]

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(11.8, 4.5), gridspec_kw={"width_ratios": [1.1, 1]})
    fig.suptitle(
        "Archive Calibration: Why Choosing the Right Shuffle Control Matters",
        fontsize=14, fontweight="bold", y=0.98,
    )

    controls = ["Subreddit + Day\nshuffle control", "Publisher-matched\nshuffle control"]
    other_ge = [
        sub_day["equal_or_stronger"] - sub_day["same_pair_ties"],
        pub["equal_or_stronger"] - pub["same_pair_ties"],
    ]
    same_ties = [sub_day["same_pair_ties"], pub["same_pair_ties"]]
    below = [
        trials - sub_day["equal_or_stronger"],
        trials - pub["equal_or_stronger"],
    ]

    y = np.arange(len(controls))
    h = 0.44
    ax1.barh(y, same_ties, height=h, color=AMBER, label="Same pair ties original score")
    ax1.barh(y, other_ge, left=same_ties, height=h, color=CORAL, label="Different pair ≥ original score")
    ax1.barh(y, below, left=np.array(same_ties) + np.array(other_ge), height=h, color="#253647", label="Shuffles with no pair ≥ score")
    ax1.set_yticks(y)
    ax1.set_yticklabels(controls, fontsize=10, fontweight="bold")
    ax1.set_ylim(1.95, -0.5)
    ax1.set_xlim(0, trials + 58)
    ax1.set_xlabel(f"Outcomes across {trials} random shuffles")
    ax1.set_title("Secondary Infektion 230-Post Domain Lead", fontsize=11.5, fontweight="bold", pad=10)
    ax1.grid(axis="x")
    ax1.set_axisbelow(True)
    ax1.legend(loc="lower center", frameon=True, facecolor=BG, edgecolor=GRID, fontsize=8.3, ncol=1)

    ax1.text(trials + 5, 0, f"{sub_day['equal_or_stronger']}/{trials}\n(p = 0.010)",
             va="center", fontsize=9.5, fontweight="bold", color=MINT)
    ax1.text(trials + 5, 1, f"{pub['equal_or_stronger']}/{trials}\n(p = 1.000)",
             va="center", fontsize=9.5, fontweight="bold", color=AMBER)

    # Right panel: cross-dataset reality check summary
    ax2.axis("off")
    ax2.set_title("Reality Check Across 4 Real Archives", fontsize=11.5, fontweight="bold", pad=10)
    rows = [
        ("4-Subreddit Map (1,496 posts)", "50 shared URLs · 0 repeat-sharing pairs (even w/o timing)", MINT),
        ("IRA Cohort Mixed (947 posts)", "Live 2-link: 0 pairs · Offline lead matched in 91/199 shuffles", BLUE),
        ("News Pilot (395 posts)", "Live 2-link: 0 pairs · Domain lead matched in 23/199 shuffles", BLUE),
        ("Secondary Infektion (230 posts)", "Sub+Day: 1/199 · Publisher-matched: 199/199 ties (fixed block)", AMBER),
    ]
    y_pos = 0.89
    for title, desc, color in rows:
        ax2.add_patch(plt.Rectangle((0.02, y_pos - 0.13), 0.96, 0.195, facecolor=PANEL, edgecolor=color, linewidth=1.4, transform=ax2.transAxes))
        ax2.text(0.05, y_pos + 0.01, title, fontsize=10, fontweight="bold", color=color, transform=ax2.transAxes, va="center")
        ax2.text(0.05, y_pos - 0.075, desc, fontsize=8.8, color=TEXT, transform=ax2.transAxes, va="center")
        y_pos -= 0.24

    fig.text(
        0.5, 0.015,
        "Takeaway: Naive subreddit-day shuffles can make routine niche-publisher sharing look anomalous; publisher-matched controls expose what is held fixed.",
        ha="center", fontsize=9.5, color=MUTED,
    )
    plt.tight_layout(rect=(0, 0.05, 1, 0.93))
    fig.savefig(OUT_DIR / "03_shuffle_controls.png", dpi=220)
    plt.close(fig)


def chart_privacy(report: dict, audit: dict) -> None:
    p_only = report["privacy"]["patterns_only"]["categories"]
    p_ctx = report["privacy"]["with_context"]["categories"]

    total_posts = audit["posts"]
    matched = len(audit["findings"])
    flagged = sum(bool(item["alerts"]) for item in audit["findings"].values())
    suppressed = matched - flagged

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(12.0, 4.7), gridspec_kw={"width_ratios": [1.05, 1.1]})
    fig.suptitle(
        "Privacy Disclosure Detection: Context Filtering & 8,803-Post Real Archive Audit",
        fontsize=14, fontweight="bold", y=0.98,
    )

    metrics = ["Email\nPrecision", "Email\nRecall", "Phone\nPrecision", "Phone\nRecall"]
    vals_pat = [
        p_only["email"]["precision"] * 100,
        p_only["email"]["recall"] * 100,
        p_only["phone"]["precision"] * 100,
        p_only["phone"]["recall"] * 100,
    ]
    vals_ctx = [
        p_ctx["email"]["precision"] * 100,
        p_ctx["email"]["recall"] * 100,
        p_ctx["phone"]["precision"] * 100,
        p_ctx["phone"]["recall"] * 100,
    ]
    x = np.arange(len(metrics))
    w = 0.34
    b1 = ax1.bar(x - w / 2, vals_pat, width=w, color=AMBER, label="Pattern matching only")
    b2 = ax1.bar(x + w / 2, vals_ctx, width=w, color=MINT, label="Pattern + context cues")
    ax1.set_title("Synthetic Holdout (11 Labeled Posts)", fontsize=11.5, fontweight="bold", pad=10)
    ax1.set_xticks(x)
    ax1.set_xticklabels(metrics, fontsize=9.5)
    ax1.set_ylim(0, 118)
    ax1.set_ylabel("Score (%)")
    ax1.grid(axis="y")
    ax1.set_axisbelow(True)
    ax1.legend(loc="lower right", frameon=True, facecolor=BG, edgecolor=GRID, fontsize=8.8)
    for bars in (b1, b2):
        for bar in bars:
            val = bar.get_height()
            ax1.text(bar.get_x() + bar.get_width() / 2, val + 2.2, f"{val:.0f}%",
                     ha="center", va="bottom", fontsize=9, fontweight="bold")

    # Right panel: Real archive audit funnel (log/visual stage bars)
    stages = [
        f"Screened posts\n(7 tech subreddits, Aug 2024)",
        f"Pattern-matched posts\n(email / phone regex)",
        f"Suppressed by context\n(support, examples, IDs)",
        f"Detector candidates\n(sent to human review)",
        f"Likely personal emails\n(manual audit outcome)",
    ]
    counts = [total_posts, matched, suppressed, flagged, 2]
    colors = [BLUE, AMBER, PURPLE, MINT, CORAL]
    # Use sqrt/visual log scale for readability while printing exact counts
    visual = [np.log10(c + 1) for c in counts]
    y = np.arange(len(stages))
    bars = ax2.barh(y, visual, height=0.55, color=colors)
    ax2.set_yticks(y)
    ax2.set_yticklabels(stages, fontsize=9)
    ax2.invert_yaxis()
    ax2.set_xlim(0, 4.9)
    ax2.set_xticks([])
    ax2.set_title("Real Archive Screening Funnel (Log Scale)", fontsize=11.5, fontweight="bold", pad=10)
    for bar, count in zip(bars, counts):
        ax2.text(bar.get_width() + 0.1, bar.get_y() + bar.get_height() / 2, f"{count:,}",
                 va="center", fontsize=10, fontweight="bold", color=TEXT)

    fig.text(
        0.5, 0.015,
        "Context cues eliminated all 3 synthetic false positives (support contacts & order IDs) and suppressed 13/71 archive matches; obfuscated contacts remain a known miss.",
        ha="center", fontsize=9.2, color=MUTED,
    )
    plt.tight_layout(rect=(0, 0.05, 1, 0.93))
    fig.savefig(OUT_DIR / "04_privacy_context_audit.png", dpi=220)
    plt.close(fig)


def main() -> None:
    apply_style()
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    report = load_eval()
    lead = load_lead()
    audit = load_privacy_audit()
    chart_archive_stress(report)
    chart_synthetic_holdout(report)
    chart_shuffle_controls(lead)
    chart_privacy(report, audit)
    print(f"Generated 4 charts in {OUT_DIR}")


if __name__ == "__main__":
    main()
