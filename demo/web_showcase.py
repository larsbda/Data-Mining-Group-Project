"""Build a 100% offline, self-contained HTML showcase from local replay data."""

import argparse
import json
import math
from collections import Counter
from pathlib import Path

from src.coordination import connected_groups, normalize_url
from src.stream import Post, load_posts

from .evidence_view import duration
from .prepare_lead import ArchiveLead
from .prepare_replay import FIXTURES, is_planted
from .privacy_audit import load_findings
from .session import ReplaySession
from .showcase import ARCHIVE_STORY_PREFIX, _default_scenarios
from .stress_results import StressComparison


def _story_name(url: str) -> str:
    key = url.removeprefix("https://")
    if key.startswith(ARCHIVE_STORY_PREFIX):
        return f"Story {key.removeprefix(ARCHIVE_STORY_PREFIX)}"
    return key.removeprefix("story.example/planted/").capitalize()


def _clock(seconds: int) -> str:
    days, remainder = divmod(max(0, int(seconds)), 86400)
    clock = f"{remainder // 3600:02d}:{remainder // 60 % 60:02d}:{remainder % 60:02d}"
    return f"{days}d {clock}" if days else clock


def _overview_positions(posts: tuple[Post, ...]) -> dict[str, list[float]]:
    authors = tuple(dict.fromkeys(post.author_id for post in posts))
    if not authors:
        return {}
    golden_angle = math.pi * (3 - math.sqrt(5))
    positions = {}
    for index, author in enumerate(authors):
        radius = math.sqrt((index + 0.5) / len(authors))
        angle = index * golden_angle
        positions[author] = [
            round(0.5 + 0.46 * radius * math.cos(angle), 5),
            round(0.5 + 0.43 * radius * math.sin(angle), 5),
        ]
    return positions


def _evidence_links(
    post: Post,
    evidence: tuple[str, ...],
    post_urls: dict[str, dict[str, list[str]]],
    story_urls: dict[str, list[str]],
) -> list[str]:
    blocks = []
    posted = post_urls.get(post.post_id, {})
    for url in post.urls:
        key = normalize_url(url)
        if key is None or key not in evidence:
            continue
        if key.startswith(ARCHIVE_STORY_PREFIX):
            story = key.removeprefix(ARCHIVE_STORY_PREFIX)
            if story in posted:
                blocks.append("\n".join((f"Story {story} · Posted URL", *posted[story])))
            elif story in story_urls:
                blocks.append("\n".join((f"Story {story} · Observed URL variants", *story_urls[story])))
        else:
            blocks.append(f"Posted URL\n{url}")
    return blocks


def _post_preview(
    post: Post,
    origin: Post,
    archive_mode: bool,
    findings_present: bool,
    post_previews: dict[str, str],
    post_urls: dict[str, dict[str, list[str]]],
    story_urls: dict[str, list[str]],
    evidence: tuple[str, ...] = (),
) -> str:
    if archive_mode:
        elapsed = int((post.timestamp - origin.timestamp).total_seconds())
        when = f"Replay +{_clock(elapsed)}"
    else:
        when = post.timestamp.strftime("%H:%M:%S UTC")
    stories = ", ".join(_story_name(url) for url in post.urls)
    metadata = " · ".join(part for part in (post.subreddit, when, stories) if part)
    preview = post_previews.get(post.post_id, post.text)
    if not findings_present and post.post_id.startswith("archive-") and post.post_id not in post_previews:
        preview = f"Archived text unavailable.\n{preview}"
    return "\n\n".join((metadata, *_evidence_links(post, evidence, post_urls, story_urls), preview))


def export_scene(name: str, fixture: Path) -> dict:
    posts = load_posts(fixture)
    sidecar = fixture.with_suffix(".lead.json")
    lead = ArchiveLead.load(sidecar, posts) if sidecar.is_file() else None
    audit_path = fixture.with_suffix(".privacy.json")
    findings = load_findings(audit_path, posts) if audit_path.is_file() else None
    eval_path = fixture.with_suffix(".evaluation.json")
    stress = (
        StressComparison.load(eval_path, len(posts))
        if findings is None and lead is None and eval_path.is_file()
        else None
    )
    lookup_path = fixture.with_suffix(".urls.json")
    urls_raw = json.loads(lookup_path.read_text(encoding="utf-8")) if findings is None and lookup_path.is_file() else {}
    post_urls = urls_raw.get("posts", {})
    story_urls = {} if "posts" in urls_raw else urls_raw
    previews_path = fixture.with_suffix(".posts.json")
    post_previews = json.loads(previews_path.read_text(encoding="utf-8")) if previews_path.is_file() else {}

    session = ReplaySession(posts)
    archive_mode = len(session.posts) > 80
    origin = session.posts[0]

    communities_counter = Counter(post.subreddit for post in session.posts if not is_planted(post))
    ordered_communities = [community for community, _ in communities_counter.most_common()]
    community_indices = {community: idx for idx, community in enumerate(ordered_communities)}
    positions = _overview_positions(session.posts)

    events = []
    # Run the exact Python detectors once and record per-event frames for instant, deterministic browser replay.
    total_posts = len(session.posts)
    tail_cutoff = max(0, total_posts - 180)
    pair_edge_comparisons: dict[str, list[dict]] = {}

    while not session.finished:
        frame = session.advance()
        assert frame is not None
        post = frame.post
        pos = session.position
        elapsed = session.elapsed_seconds
        planted = is_planted(post)
        finding = findings.get(post.post_id) if findings is not None else None
        live_alerts = frame.privacy.alerts if findings is None else ()

        preview_flat = " ".join(frame.privacy.redacted_text.split())
        if len(preview_flat) > 150:
            preview_flat = preview_flat[:147].rsplit(" ", 1)[0] + "…"
        summary = f"Planted · {preview_flat}" if planted else preview_flat
        ts_str = _clock(elapsed) if archive_mode else post.timestamp.strftime("%H:%M:%S")

        row: dict = {
            "p": pos,
            "id": post.post_id,
            "t": ts_str,
            "e": elapsed,
            "a": post.author_id,
            "s": post.subreddit,
            "v": summary,
        }
        if planted:
            row["pl"] = 1
        if live_alerts:
            row["la"] = sorted({alert.category for alert in live_alerts})
            row["rt"] = frame.privacy.redacted_text
        if finding is not None:
            row["f"] = {
                "cats": list(finding.categories),
                "alerts": list(finding.alerts),
                "dec": finding.decision,
                "full": _post_preview(post, origin, archive_mode, True, post_previews, post_urls, story_urls),
            }
        elif findings is not None and pos > tail_cutoff:
            # Keep full text for the visible tail rows so clicking any visible row shows the full post.
            row["full"] = _post_preview(post, origin, archive_mode, True, post_previews, post_urls, story_urls)

        if findings is None and frame.edges:
            edge_items = []
            for pair, matches in frame.edges.items():
                key = f"{pair[0]}|||{pair[1]}"
                strength = len({url for m in matches for url in m.urls})
                cross = any(m.first.subreddit != m.second.subreddit for m in matches)
                last = matches[-1]
                gap_s = (last.second.timestamp - last.first.timestamp).total_seconds()
                story_list = [_story_name(u) for u in last.urls]
                edge_items.append([pair[0], pair[1], strength, 1 if cross else 0, round(gap_s, 1), story_list])
                # Record active alert comparisons
                comps = []
                for m in reversed(matches):
                    by_acc = {
                        p.author_id: _post_preview(p, origin, archive_mode, False, post_previews, post_urls, story_urls, m.urls)
                        for p in (m.first, m.second)
                    }
                    g = duration((m.second.timestamp - m.first.timestamp).total_seconds())
                    comps.append({
                        "title": f"{', '.join(_story_name(u) for u in m.urls)} · {g} apart",
                        "accounts": [pair[0], pair[1]],
                        "columns": [by_acc[pair[0]], by_acc[pair[1]]],
                    })
                pair_edge_comparisons[key] = comps
            row["ae"] = edge_items

        if findings is None and post.urls:
            # Record story links newly created by this post
            new_links = []
            for pair, url_map in session.stories.pair_posts.items():
                for url, (first_p, second_p) in url_map.items():
                    if second_p.post_id == post.post_id:
                        new_links.append([pair[0], pair[1], _story_name(url)])
            if new_links:
                row["sl"] = new_links

        events.append(row)

    # Precompute story comparisons for every observed pair in graph scenes
    story_comparisons: dict[str, list[dict]] = {}
    story_summaries: dict[str, list[str]] = {}
    story_groups: list[list[str]] = []
    sharing_totals = None
    top_overlap = None

    if findings is None:
        story_groups = [list(g) for g in session.stories.multi_story_groups()]
        if archive_mode and lead is None:
            sharing_totals = list(session.stories.sharing_counts())
        overlap = session.stories.community_overlap.most_common(1)
        if overlap:
            (first_c, second_c), count = overlap[0]
            totals = session.stories.community_story_counts
            union = totals[first_c] + totals[second_c] - count
            top_overlap = {"a": first_c, "b": second_c, "shared": count, "union": union}

        for pair, url_map in session.stories.pair_posts.items():
            key = f"{pair[0]}|||{pair[1]}"
            comps = list(pair_edge_comparisons.get(key, []))
            seen_titles = {c["title"] for c in comps}
            details = []
            for url in sorted(url_map):
                first_p, second_p = url_map[url]
                g = duration((second_p.timestamp - first_p.timestamp).total_seconds())
                details.append(f"{_story_name(url)} · {g} apart")
                title = f"{_story_name(url)} · {g} apart"
                if title not in seen_titles:
                    by_acc = {
                        p.author_id: _post_preview(p, origin, archive_mode, False, post_previews, post_urls, story_urls, (url,))
                        for p in (first_p, second_p)
                    }
                    comps.append({
                        "title": title,
                        "accounts": [pair[0], pair[1]],
                        "columns": [by_acc[pair[0]], by_acc[pair[1]]],
                    })
            story_comparisons[key] = comps
            story_summaries[key] = details

    lead_payload = None
    if lead is not None:
        a, b = lead.pair
        first_arts, second_arts = lead.articles
        posts_a = [p for p in session.posts if p.author_id == a and any(u.rsplit("/", 1)[-1] in first_arts for u in p.urls)]
        posts_b = [p for p in session.posts if p.author_id == b and any(u.rsplit("/", 1)[-1] in second_arts for u in p.urls)]
        gap = min(abs((pa.timestamp - pb.timestamp).total_seconds()) for pa in posts_a for pb in posts_b)
        sep = "\n\n────────────────────\n\n"
        col_a = sep.join(
            _post_preview(p, origin, archive_mode, False, post_previews, post_urls, story_urls, tuple(f"{ARCHIVE_STORY_PREFIX}{s}" for s in first_arts))
            for p in posts_a
        )
        col_b = sep.join(
            _post_preview(p, origin, archive_mode, False, post_previews, post_urls, story_urls, tuple(f"{ARCHIVE_STORY_PREFIX}{s}" for s in second_arts))
            for p in posts_b
        )
        lead_payload = {
            "pair": [a, b],
            "articles": [list(first_arts), list(second_arts)],
            "gap": duration(gap),
            "subreddit_day": {
                "equal_or_stronger": lead.subreddit_day.equal_or_stronger,
                "trials": lead.subreddit_day.trials,
                "shufflable_posts": lead.subreddit_day.shufflable_posts,
                "same_pair_ties": lead.subreddit_day.same_pair_ties,
                "unusual": lead.subreddit_day.unusual,
            },
            "publisher_matched": (
                {
                    "equal_or_stronger": lead.publisher_matched.equal_or_stronger,
                    "trials": lead.publisher_matched.trials,
                    "shufflable_posts": lead.publisher_matched.shufflable_posts,
                    "same_pair_ties": lead.publisher_matched.same_pair_ties,
                    "unusual": lead.publisher_matched.unusual,
                }
                if lead.publisher_matched is not None
                else None
            ),
            "comparison": {
                "title": "Different articles · same publisher",
                "accounts": [a, b],
                "columns": [col_a, col_b],
            },
            "live_alert_pairs": len(session.link_pairs),
        }

    stress_payload = None
    if stress is not None:
        stress_payload = {
            "trials": stress.trials,
            "days": stress.days,
            "rows": [list(r) for r in stress.rows],
        }

    return {
        "name": name,
        "kind": "privacy" if findings is not None else "graph",
        "archive_mode": archive_mode,
        "total_posts": total_posts,
        "communities": ordered_communities,
        "community_indices": community_indices,
        "positions": positions if findings is None else {},
        "story_groups": story_groups,
        "sharing_totals": sharing_totals,
        "top_overlap": top_overlap,
        "lead": lead_payload,
        "stress": stress_payload,
        "comparisons": story_comparisons,
        "story_summaries": story_summaries,
        "events": events,
    }


HTML_TEMPLATE = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Reddit Replay · AI3602 Live Showcase</title>
<style>
  :root {
    --bg: #111821;
    --panel: #192430;
    --panel-hi: #213040;
    --line: #354b60;
    --text: #edf3f9;
    --muted: #acbfd1;
    --accent: #82e2c1;
    --lead: #ffc283;
    --blue: #9bbaff;
    --coral: #ff7b72;
  }
  * { box-sizing: border-box; margin: 0; padding: 0; }
  html, body {
    height: 100%;
    background: var(--bg);
    color: var(--text);
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif;
    overflow: hidden;
  }
  .app {
    height: 100vh;
    display: flex;
    flex-direction: column;
    padding: 18px 22px 16px;
    gap: 10px;
  }
  .header {
    display: flex;
    justify-content: space-between;
    align-items: baseline;
    gap: 16px;
  }
  .header h1 { font-size: 26px; font-weight: 800; letter-spacing: -0.02em; }
  .status-pill {
    font-size: 13px;
    color: var(--muted);
    background: var(--panel);
    border: 1px solid var(--line);
    padding: 5px 12px;
    border-radius: 999px;
    font-variant-numeric: tabular-nums;
  }
  .tabs {
    display: flex;
    flex-wrap: wrap;
    gap: 8px;
    align-items: center;
  }
  .tab {
    background: var(--panel);
    color: var(--muted);
    border: 1px solid var(--line);
    border-radius: 8px;
    padding: 7px 14px;
    font-size: 13px;
    font-weight: 600;
    cursor: pointer;
    transition: background 0.12s, color 0.12s, border-color 0.12s;
  }
  .tab:hover { background: var(--panel-hi); color: var(--text); }
  .tab.active {
    background: #244054;
    color: var(--accent);
    border-color: var(--accent);
  }
  .toolbar {
    display: flex;
    align-items: center;
    gap: 8px;
    flex-wrap: wrap;
  }
  .btn {
    background: var(--line);
    color: var(--text);
    border: none;
    border-radius: 7px;
    padding: 7px 14px;
    font-size: 13px;
    font-weight: 600;
    cursor: pointer;
    transition: background 0.12s, transform 0.06s;
  }
  .btn:hover { background: #44607a; }
  .btn:active { transform: scale(0.98); }
  .btn.primary { background: var(--accent); color: #0e171f; }
  .btn.primary:hover { background: #9cebd0; }
  .btn.amber { background: var(--lead); color: #1a1208; }
  .btn.amber:hover { background: #ffd3a3; }
  .btn.subtle { background: var(--panel); border: 1px solid var(--line); color: var(--muted); }
  .btn.subtle:hover { color: var(--text); background: var(--panel-hi); }
  .hint { margin-left: auto; font-size: 12px; color: var(--muted); }

  .main {
    flex: 1;
    min-height: 0;
    display: grid;
    grid-template-columns: 2fr 3fr;
    gap: 14px;
  }
  .panel {
    background: var(--panel);
    border: 1px solid #26384a;
    border-radius: 12px;
    padding: 14px 16px;
    display: flex;
    flex-direction: column;
    min-height: 0;
  }
  .panel-header {
    display: flex;
    justify-content: space-between;
    align-items: center;
    margin-bottom: 10px;
  }
  .panel-title { font-size: 15px; font-weight: 700; }
  .panel-sub { font-size: 12px; color: var(--muted); }

  /* Stream table */
  .feed-wrap {
    flex: 1;
    min-height: 0;
    overflow-y: auto;
    border-radius: 8px;
    background: #141e28;
    border: 1px solid #253647;
  }
  table.feed {
    width: 100%;
    border-collapse: collapse;
    font-size: 12.5px;
    table-layout: fixed;
  }
  table.feed thead th {
    position: sticky;
    top: 0;
    background: #233344;
    color: var(--text);
    text-align: left;
    padding: 7px 9px;
    font-weight: 600;
    border-bottom: 1px solid var(--line);
    z-index: 2;
  }
  table.feed th.col-time { width: 88px; }
  table.feed th.col-acc { width: 104px; }
  table.feed td {
    padding: 6px 9px;
    border-bottom: 1px solid #1d2a38;
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
    vertical-align: middle;
  }
  table.feed tbody tr { cursor: default; }
  table.feed tbody tr.clickable { cursor: pointer; }
  table.feed tbody tr.clickable:hover { background: #213447; }
  table.feed tbody tr.disclosure td { color: var(--accent); font-weight: 600; }
  table.feed tbody tr.suppressed td { color: var(--blue); }
  table.feed tbody tr.planted td { color: var(--lead); font-weight: 600; }

  .privacy-box {
    margin-top: 10px;
    padding: 10px 12px;
    border-radius: 8px;
    background: #141e28;
    border: 1px solid #253647;
    font-size: 12.5px;
    line-height: 1.42;
    color: var(--text);
    min-height: 54px;
    white-space: pre-wrap;
    overflow-y: auto;
    max-height: 112px;
  }
  .privacy-box.empty { color: var(--muted); }

  /* Right pane canvas & audit */
  .viz-wrap {
    flex: 1;
    min-height: 0;
    position: relative;
    border-radius: 8px;
    overflow: hidden;
    background: var(--bg);
    border: 1px solid #253647;
  }
  canvas#graph {
    width: 100%;
    height: 100%;
    display: block;
  }
  .tooltip {
    position: absolute;
    pointer-events: none;
    background: rgba(17, 24, 33, 0.95);
    color: var(--text);
    border: 1px solid var(--accent);
    border-radius: 6px;
    padding: 5px 9px;
    font-size: 12px;
    white-space: nowrap;
    display: none;
    z-index: 5;
  }
  .evidence-box {
    margin-top: 10px;
    padding: 10px 12px;
    border-radius: 8px;
    background: #141e28;
    border: 1px solid #253647;
    font-size: 12.8px;
    line-height: 1.45;
    white-space: pre-wrap;
    min-height: 58px;
  }
  .actions {
    margin-top: 10px;
    display: flex;
    gap: 8px;
    flex-wrap: wrap;
    align-items: center;
    min-height: 34px;
  }

  /* Privacy Audit Dashboard */
  .audit-view {
    height: 100%;
    padding: 20px 24px;
    display: flex;
    flex-direction: column;
    justify-content: space-between;
  }
  .audit-big { font-size: 38px; font-weight: 800; font-variant-numeric: tabular-nums; line-height: 1; }
  .audit-sub { font-size: 13px; color: var(--muted); margin-top: 4px; }
  .timeline-wrap {
    position: relative;
    height: 38px;
    display: flex;
    align-items: center;
    margin: 12px 0;
  }
  .timeline-track {
    position: relative;
    width: 100%;
    height: 8px;
    border-radius: 4px;
    background: var(--line);
  }
  .timeline-fill {
    height: 100%;
    border-radius: 4px;
    background: var(--accent);
    width: 0%;
  }
  .marker {
    position: absolute;
    top: -10px;
    width: 12px;
    height: 28px;
    margin-left: -6px;
    cursor: pointer;
    display: flex;
    justify-content: center;
    align-items: center;
  }
  .marker::after {
    content: "";
    width: 3px;
    height: 22px;
    border-radius: 2px;
    background: var(--text);
    transition: transform 0.1s, width 0.1s;
  }
  .marker.alert::after { background: var(--lead); }
  .marker:hover::after, .marker.active::after { width: 6px; transform: scaleY(1.18); }
  .audit-rows { display: flex; flex-direction: column; gap: 10px; }
  .audit-row {
    display: flex;
    justify-content: space-between;
    align-items: center;
    padding: 10px 0;
    border-bottom: 1px solid #26384a;
  }
  .audit-row .lbl { font-size: 14px; font-weight: 600; }
  .audit-row .val { font-size: 24px; font-weight: 800; font-variant-numeric: tabular-nums; }
  .audit-foot { font-size: 12.5px; color: var(--muted); }

  /* Modals */
  .modal-backdrop {
    position: fixed;
    inset: 0;
    background: rgba(8, 13, 19, 0.78);
    display: none;
    align-items: center;
    justify-content: center;
    z-index: 50;
    padding: 24px;
  }
  .modal-backdrop.open { display: flex; }
  .modal {
    background: var(--panel);
    border: 1px solid var(--line);
    border-radius: 12px;
    width: min(900px, 95vw);
    max-height: 84vh;
    display: flex;
    flex-direction: column;
    overflow: hidden;
    box-shadow: 0 24px 64px rgba(0, 0, 0, 0.6);
  }
  .modal.narrow { width: min(540px, 94vw); }
  .modal-head {
    display: flex;
    justify-content: space-between;
    align-items: center;
    padding: 14px 18px;
    border-bottom: 1px solid #26384a;
    background: #141e28;
  }
  .modal-head h2 { font-size: 16px; font-weight: 700; }
  .modal-body {
    padding: 16px 18px;
    overflow-y: auto;
    flex: 1;
  }
  .compare-nav {
    display: flex;
    align-items: center;
    gap: 8px;
    margin-bottom: 12px;
  }
  .compare-grid {
    display: grid;
    grid-template-columns: 1fr 1fr;
    gap: 14px;
  }
  .compare-col h3 { font-size: 13.5px; color: var(--accent); margin-bottom: 6px; }
  .post-pre {
    background: #111821;
    border: 1px solid #26384a;
    border-radius: 8px;
    padding: 12px 14px;
    font-size: 13px;
    line-height: 1.5;
    white-space: pre-wrap;
    word-break: break-word;
    max-height: 52vh;
    overflow-y: auto;
  }
  .badge-email, .badge-phone {
    background: #4d2619;
    color: #ffb38a;
    padding: 1px 5px;
    border-radius: 4px;
    font-weight: 700;
  }
  .badge-other {
    background: #1f354d;
    color: #9bbaff;
    padding: 1px 5px;
    border-radius: 4px;
    font-weight: 600;
  }
  table.stress {
    width: 100%;
    border-collapse: collapse;
    margin: 12px 0;
    font-size: 14px;
  }
  table.stress th, table.stress td {
    padding: 10px 12px;
    border-bottom: 1px solid #26384a;
    text-align: left;
  }
  table.stress th { color: var(--muted); font-size: 12.5px; text-transform: uppercase; letter-spacing: 0.04em; }
  table.stress td.num, table.stress th.num { text-align: center; font-weight: 700; }
</style>
</head>
<body>
<div class="app">
  <div class="header">
    <h1>Reddit replay <span style="font-weight:400;color:var(--muted);font-size:18px;">| AI3602 live showcase</span></h1>
    <div id="statusPill" class="status-pill">Ready</div>
  </div>

  <div id="tabs" class="tabs"></div>

  <div class="toolbar">
    <button id="playBtn" class="btn primary">Play</button>
    <button id="nextBtn" class="btn">Next demo →</button>
    <button id="skipBtn" class="btn subtle">Skip to end</button>
    <button id="resetBtn" class="btn subtle">Reset</button>
    <span class="hint">Space: Play/Pause · 1–4: Switch scene · Esc: Close popup</span>
  </div>

  <div class="main">
    <div class="panel">
      <div class="panel-header">
        <span class="panel-title">Post stream</span>
        <span id="feedSub" class="panel-sub"></span>
      </div>
      <div id="feedWrap" class="feed-wrap">
        <table class="feed">
          <thead>
            <tr>
              <th class="col-time">Replay time</th>
              <th class="col-acc">Account</th>
              <th>Post preview</th>
            </tr>
          </thead>
          <tbody id="feedBody"></tbody>
        </table>
      </div>
      <div id="privacyBox" class="privacy-box empty">Alerts and selected post details appear here.</div>
    </div>

    <div class="panel">
      <div class="panel-header">
        <span id="vizTitle" class="panel-title">Account graph</span>
        <span id="vizLegend" class="panel-sub"></span>
      </div>
      <div id="vizWrap" class="viz-wrap">
        <canvas id="graph"></canvas>
        <div id="tooltip" class="tooltip"></div>
        <div id="auditView" class="audit-view" style="display:none;"></div>
      </div>
      <div id="evidenceBox" class="evidence-box"></div>
      <div id="actions" class="actions"></div>
    </div>
  </div>
</div>

<!-- Modal -->
<div id="modalBackdrop" class="modal-backdrop">
  <div id="modalCard" class="modal">
    <div class="modal-head">
      <h2 id="modalTitle">Details</h2>
      <button id="modalClose" class="btn subtle">Close (Esc)</button>
    </div>
    <div id="modalBody" class="modal-body"></div>
  </div>
</div>

<script>
const SCENES = __SCENES_JSON__;
const CLUSTER_COLORS = ["#82e2c1", "#f4bb73", "#9bbaff"];
const STORY_GROUP_COLORS = ["#4f91c7", "#9272bc", "#648c7c", "#a88163"];
const ARCHIVE_TICKS = 140;
const FEED_LIMIT = 140;

let sceneIdx = 0;
let pos = 0;
let playing = false;
let rafTimer = null;
let selectedPair = null;
let hoveredPair = null;
let publisherRevealed = false;
let activeMarkerIdx = -1;

// Per-scene runtime state
let seenAuthors = new Set();
let recentAuthors = [];
let authorCommCounts = new Map();
let authorCommunities = new Map();
let activeEdges = new Map();       // pairKey -> {a, b, strength, cross, gap, stories}
let storyEdges = new Map();        // pairKey -> {a, b, stories: Set}
let drawnEdges = [];               // [{pairKey, a, b, x1, y1, x2, y2, priority}]
let privacyCounts = { patterns: 0, alerts: 0, suppressed: 0, email: 0, phone: 0 };
let auditMarkers = [];             // [{pos, alerted, event}]

const $ = (id) => document.getElementById(id);
const canvas = $("graph");
const ctx = canvas.getContext("2d");

function scene() { return SCENES[sceneIdx]; }

function escHtml(s) {
  return String(s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
}

function highlightRedactions(text) {
  return escHtml(text).replace(/\[(EMAIL|PHONE|LINK|ACCOUNT|IP) REDACTED\]/g, (m, kind) => {
    const cls = (kind === "EMAIL" || kind === "PHONE") ? "badge-email" : "badge-other";
    return `<span class="${cls}">${m}</span>`;
  });
}

function formatClock(seconds) {
  const s = Math.max(0, Math.floor(seconds));
  const d = Math.floor(s / 86400);
  const rem = s % 86400;
  const hh = String(Math.floor(rem / 3600)).padStart(2, "0");
  const mm = String(Math.floor((rem % 3600) / 60)).padStart(2, "0");
  const ss = String(rem % 60).padStart(2, "0");
  return d ? `${d}d ${hh}:${mm}:${ss}` : `${hh}:${mm}:${ss}`;
}

function buildTabs() {
  const wrap = $("tabs");
  wrap.innerHTML = "";
  SCENES.forEach((sc, i) => {
    const btn = document.createElement("button");
    btn.className = "tab" + (i === sceneIdx ? " active" : "");
    btn.textContent = `${i + 1}. ${sc.name}`;
    btn.onclick = () => selectScene(i);
    wrap.appendChild(btn);
  });
}

function selectScene(i) {
  sceneIdx = (i + SCENES.length) % SCENES.length;
  resetScene();
}

function stopTimer() {
  if (rafTimer !== null) {
    clearTimeout(rafTimer);
    rafTimer = null;
  }
  playing = false;
}

function resetScene() {
  stopTimer();
  pos = 0;
  selectedPair = null;
  hoveredPair = null;
  publisherRevealed = false;
  activeMarkerIdx = -1;
  seenAuthors = new Set();
  recentAuthors = [];
  authorCommCounts = new Map();
  authorCommunities = new Map();
  activeEdges = new Map();
  storyEdges = new Map();
  drawnEdges = [];
  privacyCounts = { patterns: 0, alerts: 0, suppressed: 0, email: 0, phone: 0 };
  auditMarkers = [];

  $("feedBody").innerHTML = "";
  $("privacyBox").textContent = scene().kind === "privacy"
    ? "Click any timeline marker or a row in the post stream to inspect redacted text."
    : "Privacy alerts from live posts appear here.";
  $("privacyBox").className = "privacy-box empty";

  const isPriv = scene().kind === "privacy";
  $("vizTitle").textContent = isPriv ? "Privacy audit" : "Account graph";
  $("feedSub").textContent = isPriv ? "Click a row to read redacted post" : "";
  canvas.style.display = isPriv ? "none" : "block";
  $("auditView").style.display = isPriv ? "flex" : "none";
  $("tooltip").style.display = "none";

  buildTabs();
  renderAll();
}

function togglePlay() {
  if (playing) {
    stopTimer();
    renderStatus();
    return;
  }
  if (pos >= scene().events.length) {
    resetScene();
  }
  playing = true;
  tick();
}

function skipToEnd() {
  stopTimer();
  const sc = scene();
  while (pos < sc.events.length) {
    applyEvent(sc.events[pos++], false);
  }
  rebuildFeedTail();
  if (sc.lead) selectedPair = `${sc.lead.pair[0]}|||${sc.lead.pair[1]}`;
  renderAll();
}

function tick() {
  if (!playing) return;
  const sc = scene();
  const batch = sc.archive_mode ? Math.max(1, Math.ceil(sc.events.length / ARCHIVE_TICKS)) : 1;
  let pausedOnPlanted = false;
  let appended = 0;
  for (let i = 0; i < batch && pos < sc.events.length; i++) {
    const ev = sc.events[pos];
    if (ev.pl && i > 0) break;
    pos++;
    applyEvent(ev, true);
    appended++;
    if (sc.archive_mode && ev.pl) {
      if (ev.la && ev.la.length) {
        stopTimer();
        pausedOnPlanted = true;
      }
      break;
    }
  }
  if (appended) trimFeed();
  if (pos >= sc.events.length) {
    stopTimer();
    if (sc.lead && !selectedPair) {
      selectedPair = `${sc.lead.pair[0]}|||${sc.lead.pair[1]}`;
    }
  }
  renderAll();
  if (playing && !pausedOnPlanted) {
    let delay = 45;
    if (!sc.archive_mode && pos < sc.events.length) {
      const gap = sc.events[pos].e - sc.events[pos - 1].e;
      delay = Math.max(140, Math.min(750, gap * 120));
    }
    rafTimer = setTimeout(tick, delay);
  }
}

function applyEvent(ev, appendDom) {
  const sc = scene();
  seenAuthors.add(ev.a);
  recentAuthors.unshift(ev.a);
  if (recentAuthors.length > 20) recentAuthors.pop();

  if (!authorCommCounts.has(ev.a)) authorCommCounts.set(ev.a, new Map());
  const cm = authorCommCounts.get(ev.a);
  cm.set(ev.s, (cm.get(ev.s) || 0) + 1);
  if (!authorCommunities.has(ev.a)) authorCommunities.set(ev.a, new Set());
  authorCommunities.get(ev.a).add(ev.s);

  if (ev.sl) {
    for (const [a, b, st] of ev.sl) {
      const key = `${a}|||${b}`;
      if (!storyEdges.has(key)) storyEdges.set(key, { a, b, stories: new Set() });
      storyEdges.get(key).stories.add(st);
    }
  }
  if (ev.ae) {
    activeEdges.clear();
    for (const [a, b, strength, cross, gap, stories] of ev.ae) {
      activeEdges.set(`${a}|||${b}`, { a, b, strength, cross: !!cross, gap, stories });
    }
  }
  if (ev.la && ev.la.length) {
    $("privacyBox").className = "privacy-box";
    $("privacyBox").textContent = `Privacy alert · ${ev.a} · ${ev.la.join(", ")}\n${ev.rt || ev.v}`;
  }
  if (ev.f) {
    privacyCounts.patterns++;
    if (ev.f.alerts.length) privacyCounts.alerts++;
    else privacyCounts.suppressed++;
    for (const c of ev.f.cats) privacyCounts[c] = (privacyCounts[c] || 0) + 1;
    auditMarkers.push({ pos: ev.p, alerted: ev.f.alerts.length > 0, event: ev });
    $("privacyBox").className = "privacy-box";
    $("privacyBox").textContent = `Last contact pattern · ${ev.s} · ${ev.f.cats.join(", ")}\n${ev.f.dec}\n${ev.v}`;
  }
  if (appendDom) appendFeedRow(ev);
}

function appendFeedRow(ev) {
  const tr = document.createElement("tr");
  const isPriv = scene().kind === "privacy";
  if (ev.la || (ev.f && ev.f.alerts.length)) tr.className = "disclosure";
  else if (ev.f) tr.className = "suppressed";
  else if (ev.pl) tr.className = "planted";

  if (isPriv && (ev.f || ev.full)) {
    tr.classList.add("clickable");
    tr.onclick = () => openRedactedModal(ev);
  }
  tr.innerHTML = `<td>${escHtml(ev.t)}</td><td>${escHtml(ev.a)}</td><td title="${escHtml(ev.v)}">${escHtml(ev.v)}</td>`;
  $("feedBody").appendChild(tr);
}

function trimFeed() {
  const body = $("feedBody");
  while (body.children.length > FEED_LIMIT) {
    body.removeChild(body.firstChild);
  }
  const wrap = $("feedWrap");
  wrap.scrollTop = wrap.scrollHeight;
}

function rebuildFeedTail() {
  const sc = scene();
  const body = $("feedBody");
  body.innerHTML = "";
  const start = Math.max(0, pos - FEED_LIMIT);
  for (let i = start; i < pos; i++) {
    appendFeedRow(sc.events[i]);
  }
  $("feedWrap").scrollTop = $("feedWrap").scrollHeight;
}

function renderStatus() {
  const sc = scene();
  const done = pos >= sc.events.length;
  const state = done ? "Complete" : playing ? "Playing" : pos === 0 ? "Ready" : "Paused";
  const elapsed = pos > 0 ? sc.events[pos - 1].e : 0;
  const pace = sc.archive_mode ? `+${formatClock(elapsed)}` : "10×";
  $("statusPill").textContent = `${state} · ${pos.toLocaleString()}/${sc.total_posts.toLocaleString()} posts · ${pace}`;
  $("playBtn").textContent = playing ? "Pause" : done ? "Replay" : "Play";
}

function renderAll() {
  renderStatus();
  renderEvidenceAndActions();
  if (scene().kind === "privacy") renderAuditView();
  else drawGraph();
}

function renderEvidenceAndActions() {
  const sc = scene();
  const done = pos >= sc.events.length;
  const actions = $("actions");
  actions.innerHTML = "";

  if (sc.kind === "privacy") {
    $("evidenceBox").textContent =
      "Click any timeline marker above (amber = detector candidate, white = suppressed by context) or click a post row to read its redacted text.";
    if (auditMarkers.length) {
      const prev = document.createElement("button");
      prev.className = "btn";
      prev.textContent = "← Prev marker";
      prev.onclick = () => stepMarker(-1);
      const next = document.createElement("button");
      next.className = "btn";
      next.textContent = "Next marker →";
      next.onclick = () => stepMarker(1);
      actions.append(prev, next);
    }
    return;
  }

  const lead = sc.lead;
  const leadKey = lead ? `${lead.pair[0]}|||${lead.pair[1]}` : null;
  const leadSelected = !!(lead && done && selectedPair === leadKey);
  const hasComp = selectedPair && (leadSelected || (sc.comparisons[selectedPair] && sc.comparisons[selectedPair].length));

  if (hasComp) {
    const btn = document.createElement("button");
    btn.className = "btn primary";
    btn.textContent = "Inspect posts";
    btn.onclick = () => openPairModal(selectedPair, leadSelected);
    actions.appendChild(btn);
  }
  if (done && sc.stress) {
    const btn = document.createElement("button");
    btn.className = "btn amber";
    btn.textContent = "Compare link rules";
    btn.onclick = () => openStressModal(sc.stress);
    actions.appendChild(btn);
  }
  if (leadSelected && lead.publisher_matched && !publisherRevealed) {
    const btn = document.createElement("button");
    btn.className = "btn amber";
    btn.textContent = "Reveal publisher control";
    btn.onclick = () => { publisherRevealed = true; renderAll(); };
    actions.appendChild(btn);
  }

  // Evidence text
  if (leadSelected) {
    const lines = ["Archive review lead · Different articles from one publisher"];
    lead.pair.forEach((acc, idx) => {
      const arts = lead.articles[idx];
      const shown = arts.slice(0, 4).join(", ") + (arts.length > 4 ? ` and ${arts.length - 4} more` : "");
      lines.push(`${acc} · Story IDs ${shown}`);
    });
    lines.push(`Closest gap between different articles: ${lead.gap}`);
    const sd = lead.subreddit_day;
    lines.push(`Subreddit + day · ${sd.equal_or_stronger}/${sd.trials} shuffles matched or exceeded the lead · ${sd.shufflable_posts}/${sc.total_posts} posts shufflable`);
    if (publisherRevealed && lead.publisher_matched) {
      const pm = lead.publisher_matched;
      lines.push(`Subreddit + day + publisher mix · ${pm.equal_or_stronger}/${pm.trials} shuffles matched or exceeded the lead · ${pm.shufflable_posts}/${sc.total_posts} posts shufflable`);
      lines.push(pm.same_pair_ties === pm.trials
        ? "The same pair kept its score in every run — the publisher counts were held fixed."
        : (pm.unusual ? "Lead remains unusual under both controls." : "Lead falls within the publisher-matched baseline."));
    } else if (lead.publisher_matched) {
      lines.push("Click 'Reveal publisher control' to hold publisher use fixed.");
    }
    lines.push(`${lead.live_alert_pairs} live alert pairs`);
    $("evidenceBox").textContent = lines.join("\n");
    return;
  }

  if (selectedPair && activeEdges.has(selectedPair)) {
    const e = activeEdges.get(selectedPair);
    $("evidenceBox").textContent =
      `Active alert · ${e.a} ↔ ${e.b}\n` +
      `${e.gap}s apart · ${e.stories.join(", ")}${e.cross ? " · Cross-subreddit" : ""}\n` +
      `Click 'Inspect posts' to compare both accounts side by side.`;
    return;
  }
  if (selectedPair && storyEdges.has(selectedPair)) {
    const se = storyEdges.get(selectedPair);
    const details = (sc.story_summaries[selectedPair] || []).slice(0, 3);
    $("evidenceBox").textContent =
      `${se.a} ↔ ${se.b} · ${se.stories.size} shared URL(s)\n` + details.join("\n");
    return;
  }
  if (lead) {
    $("evidenceBox").textContent = "Play the archive — the retrospective domain-sharing lead appears when playback finishes.";
    return;
  }
  if (done && sc.sharing_totals) {
    const [shared, repeated] = sc.sharing_totals;
    const ov = sc.top_overlap ? `\nStrongest overlap · ${sc.top_overlap.a} ↔ ${sc.top_overlap.b}: ${sc.top_overlap.shared} / ${sc.top_overlap.union} URLs (${((100 * sc.top_overlap.shared) / sc.top_overlap.union).toFixed(1)}%)` : "";
    $("evidenceBox").textContent =
      `${shared.toLocaleString()} URLs shared by multiple accounts · ${repeated.toLocaleString()} account pairs shared 2+ URLs${ov}\nClick any edge to inspect posts, or open 'Compare link rules'.`;
    return;
  }
  if (sc.top_overlap && pos > 0) {
    const ov = sc.top_overlap;
    $("evidenceBox").textContent = `Click any edge on the graph to inspect the shared posts behind it.`;
    return;
  }
  $("evidenceBox").textContent = "Press Play (or Space) to start the replay, or click any edge to inspect shared links.";
}

function renderAuditView() {
  const sc = scene();
  const pct = sc.total_posts ? (100 * pos / sc.total_posts) : 0;
  $("vizLegend").textContent = `${pos.toLocaleString()} of ${sc.total_posts.toLocaleString()} archived posts reviewed`;
  const view = $("auditView");
  view.innerHTML = `
    <div>
      <div class="audit-big">${pos.toLocaleString()}</div>
      <div class="audit-sub">Posts screened across 7 technical-support subreddits (Aug 1–28, 2024)</div>
    </div>
    <div class="timeline-wrap">
      <div class="timeline-track" id="timelineTrack">
        <div class="timeline-fill" style="width:${pct.toFixed(2)}%"></div>
      </div>
    </div>
    <div class="audit-rows">
      <div class="audit-row"><span class="lbl">Pattern-matched posts</span><span class="val">${privacyCounts.patterns.toLocaleString()}</span></div>
      <div class="audit-row"><span class="lbl" style="color:var(--accent)">Detector candidates (for human review)</span><span class="val" style="color:var(--accent)">${privacyCounts.alerts.toLocaleString()}</span></div>
      <div class="audit-row"><span class="lbl" style="color:var(--muted)">Suppressed by context cues</span><span class="val" style="color:var(--muted)">${privacyCounts.suppressed.toLocaleString()}</span></div>
    </div>
    <div class="audit-foot">Email patterns: ${(privacyCounts.email || 0).toLocaleString()} &nbsp;·&nbsp; Phone patterns: ${(privacyCounts.phone || 0).toLocaleString()} &nbsp;·&nbsp; Manual review of 58 candidates yielded 2 likely personal email exposures.</div>
  `;
  const track = $("timelineTrack");
  auditMarkers.forEach((m, idx) => {
    const el = document.createElement("div");
    el.className = "marker" + (m.alerted ? " alert" : "") + (idx === activeMarkerIdx ? " active" : "");
    el.style.left = `${(100 * m.pos / sc.total_posts).toFixed(3)}%`;
    el.title = `${m.event.s} · ${m.event.f.dec}`;
    el.onclick = () => {
      activeMarkerIdx = idx;
      stopTimer();
      openRedactedModal(m.event);
      renderAll();
    };
    track.appendChild(el);
  });
}

function stepMarker(delta) {
  if (!auditMarkers.length) return;
  activeMarkerIdx = activeMarkerIdx < 0 ? 0 : (activeMarkerIdx + delta + auditMarkers.length) % auditMarkers.length;
  stopTimer();
  openRedactedModal(auditMarkers[activeMarkerIdx].event);
  renderAll();
}

// Graph geometry & rendering
function authorLane(author) {
  const sc = scene();
  const n = sc.communities.length;
  if (n === 2) {
    const comms = authorCommunities.get(author) || new Set();
    if (comms.size === 1 && comms.has(sc.communities[0])) return 0;
    if (comms.size === 1 && comms.has(sc.communities[1])) return 2;
    return 1;
  }
  const counts = authorCommCounts.get(author);
  if (!counts) return 0;
  let bestC = sc.communities[0], bestN = -1;
  for (const [c, v] of counts.entries()) {
    if (v > bestN) { bestN = v; bestC = c; }
  }
  return sc.community_indices[bestC] ?? 0;
}

function tileBounds(idx, total, w, h) {
  const cols = Math.ceil(Math.sqrt(total));
  const rows = Math.ceil(total / cols);
  const cx = idx % cols, cy = Math.floor(idx / cols);
  const cw = w / cols, ch = h / rows;
  return [cx * cw + 4, cy * ch + 4, (cx + 1) * cw - 4, (cy + 1) * ch - 4];
}

function laneBounds(lane, w) {
  const b = [0, 0.37, 0.63, 1];
  return [b[lane] * w + 4, b[lane + 1] * w - 4];
}

function authorPos(author, w, h) {
  const sc = scene();
  const [rx, ry] = sc.positions[author] || [0.5, 0.5];
  const n = sc.communities.length;
  if (n === 2) {
    const [l, r] = laneBounds(authorLane(author), w);
    return [l + 8 + rx * (r - l - 16), 30 + ry * Math.max(1, h - 42)];
  }
  if (n > 2) {
    const [l, t, r, b] = tileBounds(authorLane(author), n, w, h);
    return [l + rx * (r - l), t + 20 + ry * Math.max(1, b - t - 20)];
  }
  return [rx * w, ry * h];
}

function drawGraph() {
  const sc = scene();
  const rect = canvas.getBoundingClientRect();
  if (rect.width < 2 || rect.height < 2) return;
  const dpr = window.devicePixelRatio || 1;
  canvas.width = Math.round(rect.width * dpr);
  canvas.height = Math.round(rect.height * dpr);
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  const w = rect.width, h = rect.height;

  ctx.fillStyle = "#111821";
  ctx.fillRect(0, 0, w, h);

  // Tiles / lanes
  const n = sc.communities.length;
  ctx.font = "600 11.5px -apple-system, BlinkMacSystemFont, sans-serif";
  ctx.textAlign = "center";
  if (n === 2) {
    [sc.communities[0], "Both", sc.communities[1]].forEach((title, lane) => {
      const [x1, x2] = laneBounds(lane, w);
      ctx.fillStyle = "#141e28";
      ctx.strokeStyle = "#2b3f52";
      ctx.lineWidth = 1;
      ctx.fillRect(x1, 6, x2 - x1, h - 12);
      ctx.strokeRect(x1, 6, x2 - x1, h - 12);
      ctx.fillStyle = "#acbfd1";
      ctx.fillText(title, (x1 + x2) / 2, 21);
    });
  } else if (n > 2) {
    sc.communities.forEach((comm, idx) => {
      const [l, t, r, b] = tileBounds(idx, n, w, h);
      ctx.fillStyle = "#141e28";
      ctx.strokeStyle = "#2b3f52";
      ctx.lineWidth = 1;
      ctx.fillRect(l, t, r - l, b - t);
      ctx.strokeRect(l, t, r - l, b - t);
      ctx.fillStyle = "#acbfd1";
      ctx.fillText(comm, (l + r) / 2, t + 15);
    });
  }

  const done = pos >= sc.events.length;
  $("vizLegend").textContent = (sc.lead && done)
    ? `${seenAuthors.size.toLocaleString()} accounts · Archive review lead`
    : `${seenAuthors.size.toLocaleString()} accounts · ${sc.story_groups.length} shared-story groups · ${activeEdges.size} alert edges`;

  drawnEdges = [];
  if (seenAuthors.size === 0) {
    ctx.fillStyle = "#acbfd1";
    ctx.font = "500 14px -apple-system, BlinkMacSystemFont, sans-serif";
    ctx.fillText("Click Play (or press Space) to watch accounts arrive", w / 2, h / 2);
    return;
  }

  // Story group colors
  const storyColor = new Map();
  sc.story_groups.forEach((grp, idx) => {
    const col = STORY_GROUP_COLORS[idx % STORY_GROUP_COLORS.length];
    grp.forEach((a) => storyColor.set(a, col));
  });

  // 1. Story edges
  for (const [key, se] of storyEdges.entries()) {
    if (activeEdges.has(key)) continue;
    const [x1, y1] = authorPos(se.a, w, h);
    const [x2, y2] = authorPos(se.b, w, h);
    const isSel = selectedPair === key;
    const isHov = hoveredPair === key;
    ctx.beginPath();
    ctx.moveTo(x1, y1);
    ctx.lineTo(x2, y2);
    ctx.setLineDash([]);
    ctx.strokeStyle = isSel ? "#ffffff" : isHov ? "#82e2c1" : (storyColor.get(se.a) || "#3a556e");
    ctx.lineWidth = isSel ? 3 : isHov ? 3 : 1.3;
    ctx.stroke();
    drawnEdges.push({ pairKey: key, a: se.a, b: se.b, x1, y1, x2, y2, priority: 1 });
  }

  // 2. Account dots
  const recentSet = new Set(recentAuthors);
  for (const a of seenAuthors) {
    const [x, y] = authorPos(a, w, h);
    const sCol = storyColor.get(a);
    ctx.beginPath();
    ctx.arc(x, y, sCol ? 3.2 : 2.1, 0, Math.PI * 2);
    ctx.fillStyle = sCol || (recentSet.has(a) ? "#a1c5ef" : "#40556b");
    ctx.fill();
  }

  // 3. Active alert edges
  const alertAuthors = new Set();
  for (const [key, e] of activeEdges.entries()) {
    const [x1, y1] = authorPos(e.a, w, h);
    const [x2, y2] = authorPos(e.b, w, h);
    const isSel = selectedPair === key;
    const isHov = hoveredPair === key;
    ctx.beginPath();
    ctx.moveTo(x1, y1);
    ctx.lineTo(x2, y2);
    ctx.setLineDash(e.cross ? [7, 4] : []);
    ctx.strokeStyle = isSel ? "#ffffff" : isHov ? "#b5f7df" : "#82e2c1";
    ctx.lineWidth = isSel || isHov ? 5 : Math.min(6, 2.5 + e.strength);
    ctx.stroke();
    ctx.setLineDash([]);
    alertAuthors.add(e.a);
    alertAuthors.add(e.b);
    drawnEdges.push({ pairKey: key, a: e.a, b: e.b, x1, y1, x2, y2, priority: 0 });
  }
  for (const a of alertAuthors) {
    const [x, y] = authorPos(a, w, h);
    ctx.beginPath();
    ctx.arc(x, y, 6, 0, Math.PI * 2);
    ctx.fillStyle = "#192430";
    ctx.fill();
    ctx.strokeStyle = "#82e2c1";
    ctx.lineWidth = 2;
    ctx.stroke();
    ctx.fillStyle = "#edf3f9";
    ctx.font = "600 11px -apple-system, BlinkMacSystemFont, sans-serif";
    ctx.fillText(a, x, y + 17);
  }

  // 4. Archive lead edge
  if (sc.lead && done) {
    const [a, b] = sc.lead.pair;
    const key = `${a}|||${b}`;
    const [x1, y1] = authorPos(a, w, h);
    const [x2, y2] = authorPos(b, w, h);
    const pm = publisherRevealed ? sc.lead.publisher_matched : null;
    const col = (pm && !pm.unusual) ? "#acbfd1" : "#ffc283";
    const isHov = hoveredPair === key;
    ctx.beginPath();
    ctx.moveTo(x1, y1);
    ctx.lineTo(x2, y2);
    ctx.setLineDash([]);
    ctx.strokeStyle = isHov ? "#ffffff" : col;
    ctx.lineWidth = isHov ? 6 : 4.5;
    ctx.stroke();
    drawnEdges.push({ pairKey: key, a, b, x1, y1, x2, y2, priority: 0 });
    [[a, x1, y1], [b, x2, y2]].forEach(([name, x, y]) => {
      ctx.beginPath();
      ctx.arc(x, y, 6.5, 0, Math.PI * 2);
      ctx.fillStyle = col;
      ctx.fill();
      ctx.strokeStyle = "#111821";
      ctx.lineWidth = 2;
      ctx.stroke();
      ctx.fillStyle = col;
      ctx.font = "700 11.5px -apple-system, BlinkMacSystemFont, sans-serif";
      ctx.fillText(name, x, y + 18);
    });
  }
}

function segDist(px, py, x1, y1, x2, y2) {
  const dx = x2 - x1, dy = y2 - y1;
  const l2 = dx * dx + dy * dy;
  if (!l2) return Math.hypot(px - x1, py - y1);
  const t = Math.max(0, Math.min(1, ((px - x1) * dx + (py - y1) * dy) / l2));
  return Math.hypot(px - (x1 + t * dx), py - (y1 + t * dy));
}

function hitEdge(x, y) {
  const radius = 12;
  let best = null;
  let bestScore = [2, radius + 1];
  for (const e of drawnEdges) {
    const d = segDist(x, y, e.x1, e.y1, e.x2, e.y2);
    if (d <= radius) {
      if (e.priority < bestScore[0] || (e.priority === bestScore[0] && d < bestScore[1])) {
        bestScore = [e.priority, d];
        best = e;
      }
    }
  }
  return best;
}

canvas.addEventListener("mousemove", (ev) => {
  const rect = canvas.getBoundingClientRect();
  const x = ev.clientX - rect.left, y = ev.clientY - rect.top;
  const hit = hitEdge(x, y);
  const nextKey = hit ? hit.pairKey : null;
  canvas.style.cursor = hit ? "pointer" : "default";
  const tip = $("tooltip");
  if (hit) {
    tip.style.display = "block";
    tip.textContent = `${hit.a} ↔ ${hit.b} · click to inspect`;
    tip.style.left = `${Math.min(rect.width - 210, x + 12)}px`;
    tip.style.top = `${Math.max(8, y - 30)}px`;
  } else {
    tip.style.display = "none";
  }
  if (nextKey !== hoveredPair) {
    hoveredPair = nextKey;
    drawGraph();
  }
});

canvas.addEventListener("mouseleave", () => {
  $("tooltip").style.display = "none";
  if (hoveredPair !== null) { hoveredPair = null; drawGraph(); }
});

canvas.addEventListener("click", (ev) => {
  const rect = canvas.getBoundingClientRect();
  const hit = hitEdge(ev.clientX - rect.left, ev.clientY - rect.top);
  if (!hit) return;
  selectedPair = hit.pairKey;
  stopTimer();
  renderAll();
});

// Modals
function openModal(title, html, narrow = false) {
  $("modalTitle").textContent = title;
  $("modalBody").innerHTML = html;
  $("modalCard").className = narrow ? "modal narrow" : "modal";
  $("modalBackdrop").classList.add("open");
}

function closeModal() {
  $("modalBackdrop").classList.remove("open");
}

function openRedactedModal(ev) {
  const dec = ev.f ? `<div style="color:var(--accent);font-weight:700;margin-bottom:10px;">${escHtml(ev.f.dec)}</div>` : "";
  const full = (ev.f && ev.f.full) || ev.full || ev.rt || ev.v;
  openModal(`Redacted archived post · ${ev.s}`, `${dec}<div class="post-pre">${highlightRedactions(full)}</div>`);
}

function openPairModal(pairKey, isLead) {
  const sc = scene();
  const comps = isLead ? [sc.lead.comparison] : (sc.comparisons[pairKey] || []);
  if (!comps.length) return;
  let idx = 0;
  function renderComp() {
    const c = comps[idx];
    const nav = comps.length > 1
      ? `<div class="compare-nav"><button id="cPrev" class="btn">← Prev</button><button id="cNext" class="btn">Next →</button><span style="color:var(--muted);font-size:13px;">(${idx + 1}/${comps.length}) ${escHtml(c.title)}</span></div>`
      : `<div style="color:var(--muted);font-size:13px;margin-bottom:10px;">${escHtml(c.title)}</div>`;
    const html = `${nav}<div class="compare-grid">
      <div class="compare-col"><h3>${escHtml(c.accounts[0])}</h3><div class="post-pre">${highlightRedactions(c.columns[0])}</div></div>
      <div class="compare-col"><h3>${escHtml(c.accounts[1])}</h3><div class="post-pre">${highlightRedactions(c.columns[1])}</div></div>
    </div>`;
    openModal("Posts behind the selected edge", html);
    if (comps.length > 1) {
      $("cPrev").onclick = () => { idx = (idx - 1 + comps.length) % comps.length; renderComp(); };
      $("cNext").onclick = () => { idx = (idx + 1) % comps.length; renderComp(); };
    }
  }
  renderComp();
}

function openStressModal(stress) {
  const rows = stress.rows.map(([label, caught, mixed]) => `
    <tr>
      <td><strong>${escHtml(label)}</strong></td>
      <td class="num" style="color:var(--accent)">${caught}/${stress.trials}</td>
      <td class="num" style="color:${mixed ? "var(--coral)" : "var(--accent)"}">${mixed}</td>
    </tr>
  `).join("");
  openModal("One link or two?", `
    <p style="color:var(--muted);margin-bottom:8px;">${stress.trials} planted trials across ${stress.days} archive days (1,496 real posts)</p>
    <table class="stress">
      <thead><tr><th>Live rule</th><th class="num">Planted pairs caught</th><th class="num">Mixed flags</th></tr></thead>
      <tbody>${rows}</tbody>
    </table>
    <p style="color:var(--muted);font-size:13px;line-height:1.45;">Mixed flags link a planted account to an innocent archived user. Requiring two distinct shared URLs eliminates all mixed flags at the cost of missing widely spaced rounds.</p>
  `, true);
}

// Wire toolbar & shortcuts
$("playBtn").onclick = togglePlay;
$("nextBtn").onclick = () => selectScene(sceneIdx + 1);
$("skipBtn").onclick = skipToEnd;
$("resetBtn").onclick = resetScene;
$("modalClose").onclick = closeModal;
$("modalBackdrop").addEventListener("click", (e) => { if (e.target === $("modalBackdrop")) closeModal(); });

window.addEventListener("resize", () => { if (scene().kind === "graph") drawGraph(); });
window.addEventListener("keydown", (e) => {
  if (e.key === "Escape") { closeModal(); return; }
  if ($("modalBackdrop").classList.contains("open")) return;
  if (e.key === " ") { e.preventDefault(); togglePlay(); }
  else if (e.key >= "1" && e.key <= String(SCENES.length)) { selectScene(Number(e.key) - 1); }
});

resetScene();
</script>
</body>
</html>
"""


def build_html(interim: Path, output: Path) -> Path:
    scenarios = _default_scenarios(interim)
    scenes = [export_scene(name, path) for name, path in scenarios.items()]
    payload = json.dumps(scenes, ensure_ascii=False).replace("</", "<\\/")
    html = HTML_TEMPLATE.replace("__SCENES_JSON__", payload)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(html, encoding="utf-8")
    return output


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--interim",
        type=Path,
        default=FIXTURES.parent.parent / "data" / "interim",
        help="directory containing prepared showcase replays",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=FIXTURES.parent.parent / "data" / "interim" / "showcase-web.html",
        help="local HTML destination (keep local in data/interim/)",
    )
    args = parser.parse_args()
    out = build_html(args.interim, args.output)
    size_kb = out.stat().st_size / 1024
    print(f"Built offline HTML showcase ({size_kb:.0f} KB) at {out}")


if __name__ == "__main__":
    main()
