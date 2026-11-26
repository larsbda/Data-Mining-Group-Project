# Real-time Detection of Coordinated Accounts and Privacy Risks on Reddit

AI3602 Data Mining final group project.

## Idea
We combine our two pilot projects into one system that watches a stream of Reddit posts. It flags groups of accounts that seem to be working together, and users who are giving away personal information.

Local stream replay, coordination detection, and a synthetic coordination evaluation are available. Privacy detection is still a placeholder.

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
  import_arctic.py convert Arctic Shift samples to replay JSONL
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

### Replay an Arctic Shift sample

Save a small batch from the [Arctic Shift search API](https://github.com/ArthurHeitmann/arctic_shift/blob/master/api/README.md#search), then convert it offline. These commands request up to 12 submissions and 12 comments from r/Python on May 1, 2024. Use `curl.exe` in Windows PowerShell.

```sh
curl -fsSL 'https://arctic-shift.photon-reddit.com/api/posts/search?subreddit=Python&after=2024-05-01&before=2024-05-02&limit=12&sort=asc&fields=id,author,created_utc,subreddit,title,selftext,url' -o data/raw/arctic-posts.json
curl -fsSL 'https://arctic-shift.photon-reddit.com/api/comments/search?subreddit=Python&after=2024-05-01&before=2024-05-02&limit=12&sort=asc&fields=id,author,created_utc,subreddit,body' -o data/raw/arctic-comments.json
python -m src.import_arctic --posts data/raw/arctic-posts.json --comments data/raw/arctic-comments.json --output data/interim/arctic-python.jsonl
python -m src.stream data/interim/arctic-python.jsonl
```

The importer accepts either response or both together. Submissions combine title and body with a blank line. Comments use their body. The importer keeps links written in the text and submission destinations, excluding the submission's own permalink as a destination. It namespaces Reddit IDs, normalizes timestamps to UTC, and skips deleted or missing authors. Author aliases are consistent across both inputs within one conversion and can change when the input batch changes.

Keep the raw responses and converted files in the Git-ignored data directories. Aliases replace the author field. The text and URLs still come from real posts, so use the synthetic fixtures for the public walkthrough. The archive sample provides background traffic for integration and carries no coordination or privacy labels.

### Try coordination detection

```sh
python -m src.coordination demo/fixtures/viral.jsonl --mode timing
python -m src.coordination demo/fixtures/viral.jsonl --mode links
python -m src.coordination demo/fixtures/coordination.jsonl --mode links
```

The CLI emits one JSON alert per newly active account pair, with matching post IDs, timestamps, normalized URLs, and the current connected groups. The timing baseline connects distinct accounts that post within five seconds of each other. Link mode also requires at least two distinct shared URLs within a 60-second rolling window. These defaults are for trying the fixtures and can be changed with `--gap-seconds`, `--window-seconds`, and `--min-shared-links`.

For demo integration, call `CoordinationDetector.update(post)` for each replayed `Post`. It returns the active graph edges and their evidence. Use `connected_groups(edges)` for the current account groups and create a fresh detector on replay reset.

### Run the coordination evaluation

```sh
python -m src.evaluate
```

The evaluator chooses each method's posting-gap threshold from 2, 5, and 10 seconds using pair F1 on three development scenarios. It keeps the window at 60 seconds and the link threshold at two distinct URLs, then scores five separate synthetic scenarios. The JSON report includes pair precision and recall, flagged benign scenarios, and group alert delays. Add `--background path/to/replay.jsonl` to include a separate, unlabeled archive alert count.

In these synthetic scenarios, both methods recovered four of five planted pairs. Requiring repeated links reduced false pair alerts from twelve to one, while the median first alert for detected groups increased from 3 to 35 seconds. The remaining false alert came from repeated benign sharing. One planted group posted too far apart for either method to catch. These results describe the designed scenarios.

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
