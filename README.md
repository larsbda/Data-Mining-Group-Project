# Real-time Detection of Coordinated Accounts and Privacy Risks on Reddit

AI3602 Data Mining final group project.

## Idea
We combine our two pilot projects into one system that watches a stream of Reddit posts. It flags groups of accounts that seem to be working together, and users who are giving away personal information.

The local stream replay is available. Both detectors and their evaluation are still placeholders.

## Course project brief

The [AI3602 course project arrangements](COURSE_PROJECT_ARRANGEMENTS.md) cover team formation, suggested topics, grading, and Canvas submission requirements. This project builds on the course topics in streaming data algorithms and privacy protection.

## Final Project Showcase announcement

> Dear students,
>
> The Final Project Showcase will take place on Tuesday, December 1, during periods 9–10 in Room 405, Dongxiayuan (东下院). To help us assign presentation spaces, please have one member of each group enter the group’s project topic and presentation format in the spreadsheet by 24:00 on November 25 (Beijing time). Please choose one of the following four formats:
>
> 1. Live demo
> 2. Slides
> 3. Portrait poster
> 4. Landscape poster
>
> If your group chooses a live demo or slides, please bring your own laptop. If your group chooses a poster, please bring clear tape that can be removed without leaving marks or residue, scissors, and any other supplies needed to put up your poster. Thank you!

## Structure
```
data/raw/        downloaded datasets (not committed)
data/interim/    processed data (not committed)
src/
  stream.py        replay posts as a stream
  coordination.py  coordinated-account detection
  privacy.py       personal-information detection
  evaluate.py      evaluation of both parts
notebooks/       exploration
demo/            showcase demo
poster/          poster and slides
output/          results (not committed)
```

## Setup
```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
```

## Run the local replay

From the repository root with Python 3.10 or newer:

```sh
python -m src.stream demo/fixtures/viral.jsonl
python -m src.stream demo/fixtures/coordination.jsonl --speed 5
```

The CLI emits one JSON object per line in timestamp order. The default runs without a delay. `--speed 5` plays at five times the original rate while preserving the event timestamps. Fixtures use timezone-aware ISO 8601 timestamps, and the replay outputs them in UTC. Posts with identical timestamps keep their file order.

For detector integration, use `from src.stream import load_posts, replay` and iterate over `replay(load_posts(path))` to receive `Post` records. The two fixtures are synthetic showcase inputs. The viral case shares one link, and the second adds repeated sharing by `ash`, `birch`, and `cedar` plus a synthetic email disclosure in post `c09`.

## Timeline
| Date | Goal |
| --- | --- |
| Nov 25, 24:00 Beijing time | One group member enters the project topic and presentation format in the showcase spreadsheet |
| Dec 1, periods 9–10 | In-class showcase in Room 405, Dongxiayuan (东下院) |
| Dec 6 | Submit showcase materials, source code, and the AI usage report on Canvas |
| Dec 6 (tentative) | Online voting deadline from the course brief |

## Showcase build plan

**Proposed format: Live demo.** Run a local, resettable replay on the showcase laptop. Each post updates the detectors as it arrives in replay order. Use post timestamps for detection windows and measure processing time separately from the on-screen replay speed.

### The 60-second demo

1. Ask visitors which of two bursts they would flag. Start with a viral link shared around the same time by many accounts. Switch to a replay where the same small group shares several different links in quick succession.
2. As the second replay progresses, show links forming between accounts in a small graph. Click one edge to reveal which links the accounts shared, how often they did so, and how close together the posts were. Describe the alert as evidence of repeated behavior and leave intent open.
3. Pause on a synthetic post that contains a contact detail. Show the detected category and the redacted preview. Close with one chart comparing coordination detection on the two kinds of bursts and one example the privacy detector gets wrong.

### Workstreams

| Proposed owner | Deliverable |
| --- | --- |
| Coordination | In `src/coordination.py`, build a sliding-window account graph. For the timing-only baseline, connect pairs that post close together in time. For the proposed detector, connect pairs that share multiple distinct links close together in time. For both methods, surface groups as connected components and retain the matching events as evidence. |
| Privacy | In `src/privacy.py`, detect email addresses and phone numbers with pattern matching. Use a few context cues, such as first-person contact phrases and support-contact language, to help distinguish personal disclosure from public contact details. Return categories and a redacted preview. Use synthetic contact details in the showcase. |
| Replay and integration | In `src/stream.py`, replay local fixtures in timestamp order. In `src/evaluate.py`, run both detectors on labeled fixtures and produce the comparison chart and metrics. In `demo/`, build one screen with scenario selection, pause, reset, and clickable graph evidence. Detector owners supply labels and review errors. |

Agree on one input record before implementation: `post_id`, `author_id` (an alias in the showcase), `timestamp`, `subreddit`, `text`, and `urls`. Each detector processes one record at a time. The demo renders the resulting alerts and redacted evidence. Keep the core replay and detectors runnable without internet access.

### Evaluation

- **Coordination.** Create labeled scenarios for ordinary traffic, a viral burst, and planted groups with varied group sizes and posting intervals. Include a recurring benign pattern to see where repeated sharing still produces alerts. Choose windows and thresholds on development scenarios, then freeze them for held-out replays. Report the share of benign scenarios flagged, precision and recall on account pairs, and time from the first planted event to the first flagged pair within each planted group. Include missed groups in the results. If a suitable Reddit sample from the pilot is available, use it as background traffic with aliased authors and sanitized text. The planted groups supply the positive labels.
- **Privacy.** Compare pattern matching alone with pattern matching plus context on held-out synthetic posts labeled for email or phone disclosure. Include obfuscated contacts, order IDs, and public support contacts. Report per-category precision and recall for disclosure alerts, and show one false positive or false negative with its cause.
- **Showcase checks.** Replay both scenarios from reset on the showcase laptop with networking off. Confirm the same alerts appear each run, the edge evidence matches the replay, and the privacy alert masks the full detected span. Record a short backup walkthrough once the demo is stable.

### Build milestones

| Target | Checkpoint |
| --- | --- |
| Nov 25–26 | Assign owners, agree on the input record, and prepare development and held-out fixtures. |
| Nov 27–28 | Run both detectors end to end from the command line. Produce baseline results and inspect representative misses and false alarms. |
| Nov 29 | Connect the results to a single demo screen. If the graph is unfinished, use a clickable table of account pairs and keep the same evidence walkthrough. |
| Nov 30 | Freeze the replay, rehearse the 60-second walkthrough, test offline on the showcase laptop, and record the backup. |
| Dec 1 | Present the live demo and have the results chart ready for follow-up questions. |
| Dec 2–6 | Package the showcase materials and source code, finish the AI usage report, and submit on Canvas. Keep a record of AI-assisted decisions, prompts, and validation as work happens. |
