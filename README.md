# Real-time Detection of Coordinated Accounts and Privacy Risks on Reddit

AI3602 Data Mining final group project.

## Idea
We combine our two pilot projects into one system that watches a stream of Reddit posts. It flags groups of accounts that seem to be working together, and users who are giving away personal information.

The four modules under `src/` are placeholders for the stream replay, both detectors, and their evaluation.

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

## Timeline
| Date | Goal |
| --- | --- |
| Nov 25, 24:00 Beijing time | One group member enters the project topic and presentation format in the showcase spreadsheet |
| Dec 1, periods 9–10 | In-class showcase in Room 405, Dongxiayuan (东下院) |
| Dec 6 | Submit showcase materials, source code, and the AI usage report on Canvas |
| Dec 6 (tentative) | Online voting deadline from the course brief |

## Split
- Coordinated accounts: TODO
- Privacy risks: TODO
- Stream, evaluation and demo: TODO

## Open questions
- Which dataset? It needs authors and timestamps for the coordination part.
- How do we get ground truth for coordinated accounts?
- What counts as "real-time" for the demo?
