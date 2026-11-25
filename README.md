# Real-time Detection of Coordinated Accounts and Privacy Risks on Reddit

AI3602 Data Mining final group project.

## Idea
We combine our two pilot projects into one system that watches a stream of Reddit posts. It flags groups of accounts that seem to be working together, and users who are giving away personal information.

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

## Timeline
| Date | Goal |
| --- | --- |
| Dec 1 | Showcase (offline demo + online voting) |
| Dec 6 | Submit slides/poster, code, AI usage report |

## Split
- Coordinated accounts: TODO
- Privacy risks: TODO
- Stream, evaluation and demo: TODO

## Open questions
- Which dataset? It needs authors and timestamps for the coordination part.
- How do we get ground truth for coordinated accounts?
- What counts as "real-time" for the demo?
