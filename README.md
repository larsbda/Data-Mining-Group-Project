# Real-time Detection of Coordinated Accounts and Privacy Risks on Reddit

AI3602 Data Mining final group project.

## Idea
We combine our two pilot projects into one system that watches a stream of Reddit posts. It flags groups of accounts that seem to be working together, and users who are giving away personal information.

Local stream replay, both detectors, synthetic evaluations, and the offline showcase are available.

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
  review_coordination.py  historical link and text matching
  benchmark_coordination.py  labeled-cohort archive benchmark
  community_signals.py  co-commenting and domain sharing
  mobilization.py  activity around a cross-subreddit link
notebooks/       exploration
demo/            showcase demo
poster/          poster and slides
output/          results (not committed)
```

## Setup

Use Python 3.10 or newer from the repository root. The detectors and exporters use the standard library. The desktop demo also requires Tkinter. Run `python -m tkinter` to verify that it opens a test window. The showcase uses local data files in `data/interim/` and falls back to the bundled synthetic scenes on a fresh checkout.

## Run the local replay

From the repository root with Python 3.10 or newer:

```sh
python -m src.stream demo/fixtures/viral.jsonl
python -m src.stream demo/fixtures/coordination.jsonl --speed 5
```

The CLI emits one JSON object per line in timestamp order. The default runs without a delay. `--speed 5` plays at five times the original rate while preserving the event timestamps. Fixtures use timezone-aware ISO 8601 timestamps, and the replay outputs them in UTC. Posts with identical timestamps keep their file order.

For detector integration, use `from src.stream import load_posts, replay` and iterate over `replay(load_posts(path))` to receive `Post` records. The two fixtures are synthetic showcase inputs. The viral case shares one link, and the second adds repeated sharing by `ash`, `birch`, and `cedar` plus a synthetic email disclosure in post `c09`.

### Launch the offline showcase

```sh
python -m demo.showcase
```

The default playlist opens on the four-subreddit sharing map. Select **Next demo** to reach **12 shared articles**, then continue through **Live alert + redaction** and the real privacy audit. Use **Play** to start each scene. The archive files live in `data/interim/`. The campaign scene appears when `showcase-ira-case.jsonl` is present. The July pilot files `showcase-privacy.jsonl` and `showcase-privacy.privacy.json` can stand in for the expanded audit. When the core archive playlist is incomplete, the app opens the bundled viral-burst and live-alert scenes. Pass `--fixture PATH` to open a single replay.

The clock runs from the first post in each replay. Posts appear when the clock reaches their recorded offsets. The sharing map and privacy audit pick fixed replay rates that aim to finish within 11 and 12 seconds, respectively. In archive scenes, after about 0.8 seconds without a post, the clock jumps to the next post and labels the skipped time. Synthetic scenes run at 10×. **Pause** freezes the clock and feed together.

Click a link-sharing edge to see every shared story and its posting gap in the fixed-height details panel. Scroll the panel for longer lists. Choose **Inspect posts** to compare the two accounts’ posts side by side. Each column shows the original URL variant that account posted when a lookup is available. For a historical sharing edge this is the closest observed pair for each story. For an active alert it includes the pairs that triggered the alert.

In **Real privacy audit**, the cursor follows replay time and each bar grows as posts arrive in its time bin. The expanded archive uses six-hour bins. Mint diamonds mark the two manually reviewed likely personal disclosures, amber pins mark other detector candidates, and gray pins mark patterns suppressed by context. Click a pin or double-click a stream row to read the redacted post. **Show likely disclosures** cycles through the reviewed examples without waiting for replay.

When the sharing map finishes, it counts URLs shared by multiple accounts and pairs that shared two or more URLs. It selects the drawn edge with the most shared URLs and breaks ties using the posting gaps. Use **Inspect posts** to open the posts for that edge.

In **Live alert + redaction**, both simulated pairs share two URLs with the same three-second gaps. Ask the audience to guess which pair coordinated intentionally, then click each alert to reveal the planted accounts and the independent bulletin feeds. The feed also masks a synthetic email. Launch the scene directly with `python -m demo.showcase --fixture demo/fixtures/alert-contrast.jsonl`.

### Share the offline showcase

Build a portable ZIP after preparing the data files above.

```sh
python -m demo.bundle
```

Share `output/AI3602-showcase.zip` with the team. Extract it, open a terminal in the `AI3602-showcase` folder, and run `python -m demo.showcase` with Python 3.10+ and Tkinter. The bundle contains the code, the playlist with the prepared campaign scene, article sidecars, and the companion slides. The portable privacy scene uses generated text and paraphrased examples with the original replay timeline and detector findings.

### Show the published influence-operation case

From **Real sharing map**, select **Next demo** and then **Play**. Each shared article appears as its own row between the two accounts, with both communities and the posting gap. Click a row to compare its archived titles and exact URLs, or choose **Inspect posts** to browse all the matches. You can also open [slide 6 of the companion deck](poster/slides.html#ira-case) or launch the 27-post clip directly:

```sh
python -m demo.showcase --fixture data/interim/showcase-ira-case.jsonl
```

The selected pair shared articles from four publishers across 18 communities in September 2016. The closest match was 77 seconds apart. The other 11 closest gaps ranged from 18 minutes 51 seconds to 4 hours 24 minutes 55 seconds. Six shared articles came from BlackMattersUS. Both accounts appear in Reddit’s published list of investigated accounts. The archive independently shows the sharing pattern and the platform’s investigation supplies the account attribution. [Reddit account roster](https://www.reddit.com/r/reddit.com/wiki/suspiciousaccounts/) · [Alizadeh et al.](https://pubmed.ncbi.nlm.nih.gov/32832674/) · [Replication data](https://doi.org/10.7910/DVN/PMY0KF)

From the first through the last replayed event (September 20 at 13:30:04 to September 29 at 11:30:31 UTC), the archive contains 45 submissions from Account 001 and 42 from Account 002. Each also matched the same third account, with six shared URLs for Account 001 and four for Account 002. For this comparison, require at least three distinct normalized URLs with a posting gap of at most 24 hours per URL and at most five observed sharing accounts per URL across the mixed archive.

#### Rebuild the offline coordination analysis

Save the [Dataverse submission file](https://dataverse.harvard.edu/api/access/datafile/3823408) as `data/raw/ira-dataverse-submissions.json`. The importer skips two records without a community, leaving 14,469 submissions from 328 accounts. The strict screen requires two distinct normalized URLs in the same 14 days, each shared within 24 hours, by the same pair on four distinct posts. Each URL must appear under at most five accounts in the supplied corpus.

```powershell
python -m src.import_arctic --posts data/raw/ira-dataverse-submissions.json --output data/interim/ira-dataverse-submissions.jsonl
python -m src.review_coordination data/interim/ira-dataverse-submissions.jsonl --rapid-link-hours 24 | Set-Content -Encoding UTF8 output/ira-expanded-strict.json
```

The cohort-only run returned 21 candidates. For a sensitivity check, sample the first 100 Arctic Shift submissions from each UTC day and community represented in the evidence for the two highest-ranked pairs. Request `id,author,created_utc,subreddit,title,selftext,url`. The 52 requests returned 1,475 rows, which contributed 1,192 new posts after filtering unavailable authors and deduplicating. Save responses under `data/raw/ira-dataverse-background-*.json`. The mixed run returned 21 cohort pairs and one pair with two unlabeled accounts. Same-era comparison traffic was deliberately sampled around the case evidence, so these counts cannot estimate population precision.

```powershell
$background = @(Get-ChildItem data/raw -Filter 'ira-dataverse-background-*.json' | Sort-Object Name | ForEach-Object { '--posts'; $_.FullName })
python -m src.import_arctic --posts data/raw/ira-dataverse-submissions.json @background --output data/interim/ira-dataverse-targeted.jsonl
python -m src.review_coordination data/interim/ira-dataverse-targeted.jsonl --cohort data/interim/ira-dataverse-submissions.jsonl --rapid-link-hours 24 | Set-Content -Encoding UTF8 output/ira-expanded-strict-targeted.json
python -m demo.prepare_replay data/interim/ira-dataverse-targeted.jsonl --review-report output/ira-expanded-strict-targeted.json --candidate-rank 2 --show-subreddits --save-original-urls --save-post-previews --output data/interim/showcase-ira-case.jsonl
python -m src.calibrate_coordination data/interim/ira-dataverse-targeted.jsonl --cohort data/interim/ira-dataverse-submissions.jsonl --decay-seconds 86400 --match-publishers --trials 199 | Set-Content -Encoding UTF8 output/ira-expanded-targeted-shuffle.json
```

The frozen live rule flagged zero pairs in the 15,661-post sample. The looser 24-hour posting gap in the offline screen surfaced sharing spread across hours and days. The selected pair ranked first on the separate time-weighted score across the complete sample. In the publisher-matched control, 176 of 199 shuffles matched or exceeded that score. The 12 links describe the strict screen’s selected window. The time-weighted score uses links across the complete archive, and its result does not support making campaign attributions from sharing alone. The replayed case shows submission activity. Reddit’s [2019 Secondary Infektion disclosure](https://www.reddit.com/r/RedditSafety/comments/e74nml/suspected_campaign_from_russia_on_reddit/) provides a separate documented case of vote manipulation using platform data.

Generate a local `.posts.json` alongside each archive replay with `--save-post-previews` on `demo.prepare_replay` or `demo.prepare_lead` to include original post text with recognized identifiers masked. Add `--save-original-urls` to export the `.urls.json` lookup. The showcase shows those URLs by default. Older lookups show variants grouped by story. Re-export them to show exactly which variant each account posted. Launch with `--no-original-urls` to hide the original links. Keep both sidecars local.

The privacy exporter automatically compiles the timeline markers, context decisions, and counts while scanning the archived text. The showcase plays back those results from the generated `.privacy.json` sidecar. Click a timeline mark to see why the detector retained or suppressed a match, or double-click a stream row to read its redacted title and body. The replay masks recognized contact spans, web links, Reddit handles, and IPv4-shaped strings. It aliases account names and keeps the surrounding prose. Automated masking can miss sensitive details such as names and street addresses. Keep the replay local and review the posts you plan to project.

### Prepare the expanded privacy replay

The August 1–28, 2024 follow-up screened 8,803 unique submissions from r/techsupport, r/sysadmin, r/learnprogramming, r/webdev, r/HomeNetworking, r/Outlook, and r/Office365. It uses the same rules as the 1,060-post July pilot. Pattern matching selected 71 posts, and context rules suppressed 13. For evaluation, manual inspection of the 58 remaining detector candidates yielded two likely personal email exposures. One author included what they described as their own address in an email spoofing question. Another included an address they described as belonging to their personal account in a sign-in question. Account ownership and intent are unknown. The sample emphasizes technical support and email discussions, so these counts describe this sample. The replay reads those optional labels from `data/interim/privacy-expanded-review.json`. The portable bundle preserves the labels and redacted paraphrases in its prepared replay files.

The import combines 112 bounded [Arctic Shift submissions responses](https://github.com/ArthurHeitmann/arctic_shift/blob/master/api/README.md#search), requesting `id,author,created_utc,subreddit,title,selftext` with an ascending sort and up to 100 results per window. For each community, use windows starting August 1, 8, 15, and 22 and additional one-day windows starting two, four, and six days after each date. Most of the four initial windows span seven days. The August 15 r/learnprogramming window spans one day. Import the saved `data/raw/privacy-expanded-*.json` responses together. The importer deduplicates overlapping windows.

```powershell
$privacyImportArgs = @(Get-ChildItem data/raw -Filter 'privacy-expanded-*.json' -File | Sort-Object Name | ForEach-Object { '--posts'; $_.FullName })
python -m src.import_arctic @privacyImportArgs --output data/interim/privacy-expanded-archive.jsonl
python -m demo.privacy_audit data/interim/privacy-expanded-archive.jsonl --output data/interim/showcase-privacy-expanded.jsonl
```

#### Screen a later privacy sample

The offline triage pass checks for direct ownership phrases next to an address or number and gives lower priority to quoted logs, illustrative or masked values, and unclear ownership. The October–November sample added 9,421 unique submissions from the same seven communities. Of 72 posts with pattern matches, 69 passed the original context filter. The strict pass prioritized one of those, a public offer of tutoring. Manual inspection also surfaced a sign-in question where the poster included an address they described as their own work account. That post used phrasing the strict pass missed. The two archives total 18,224 posts. These are review outcomes for bounded samples, with no independently adjudicated precision or recall.

For each community, request two-day windows starting on the 1st, 4th, 8th, 11th, 15th, 18th, 22nd and 25th of October and November 2024 UTC, using the same fields and up to 100 results as in August. The 112 requests included 80 capped windows. Save the responses as `data/raw/privacy-holdout-*.json`. The triage report exposes counts and replay positions.

```powershell
$holdout = @(Get-ChildItem data/raw -Filter 'privacy-holdout-*.json' | Sort-Object Name | ForEach-Object { '--posts'; $_.FullName })
python -m src.import_arctic @holdout --output data/interim/privacy-holdout-archive.jsonl
python -m src.privacy_triage data/interim/privacy-holdout-archive.jsonl | Set-Content -Encoding UTF8 output/privacy-holdout-triage.json
```

#### Explain the remaining privacy flags

[Slide 8](poster/slides.html#privacy-followup) groups all 143 pattern matches from 18,224 submissions by context and shows which posts the first pass kept. The second pass scored the 127 retained flags as 3 likely exposures, 14 likely false positives, and 110 inconclusive. The suspected false positives include 10 illustrative mailbox or domain patterns, two addresses marked as examples or replacements, one email-shaped MIME identifier, and one public tutoring offer. The original regex also caught three phone-shaped error codes that the first context filter had already suppressed.

```powershell
python -m src.privacy_followup data/interim/privacy-expanded-archive.jsonl data/interim/privacy-holdout-archive.jsonl | Set-Content -Encoding UTF8 output/privacy-followup.json
```

Use the normalized source archives with their original title and body text. The report contains aggregate counts and reason codes. The rules inspect each matched value and the surrounding text, including [reserved example domains](https://www.iana.org/help/example-domains), error labels, headers, and first-person ownership cues. A flagged post stays under review when any of its flagged values remains inconclusive. Posts with a likely exposure take precedence in the distribution. The slide uses paraphrased examples. These categories are rule estimates, and reviewers have yet to establish independently adjudicated labels for this sample.

### Run the larger archive showcase

```sh
python -m demo.showcase --fixture data/interim/showcase-archive.jsonl
```

The tested replay uses 1,230 archived submissions from r/technology and r/technews, sampled in bounded windows in May 2024, with 22 labeled synthetic events. Each arriving account adds a node. The graph groups accounts by subreddit activity, with accounts seen in both communities shown in the middle. For each shared URL, faint edges connect later authors to the first observed author. Bright edges show active repeated-link alerts, with a separate color for each connected alert cluster. Dashed alert edges have cross-subreddit evidence. The clock pauses at the planted privacy alert. Playback speed preserves the event timestamps used by the detectors.

To prepare another replay, save Arctic Shift responses as in the next section and pass one `--posts` for each response in the same import. The importer shares one alias map across sources. For example:

```sh
python -m src.import_arctic --posts data/raw/arctic-technology-2024-05-01.json --posts data/raw/arctic-technews-2024-05-01.json --output data/interim/archive.jsonl
python -m demo.prepare_replay data/interim/archive.jsonl --show-subreddits --output data/interim/showcase-custom.jsonl
python -m demo.showcase --fixture data/interim/showcase-custom.jsonl
```

The exporter replaces archive text, IDs, account names, URLs, and absolute dates with generated previews, labels, and relative replay times. It aliases community names by default, and `--show-subreddits` displays the original public subreddit names. Story labels preserve normalized link equality. Keep raw and derived archive files local, and pass only a reviewed export to `--fixture`.

The detector flagged no repeated-link account pairs on the unmodified 1,230-submission archive sample at the demo settings (five-second gap, 60-second window). Two exploratory settings, 30 seconds with a 10-minute window and two minutes with a one-hour window, also produced zero pairs. The archive is unlabeled, so those results document the rule's behavior on this sample. The demo's highlighted groups are planted.

### Compare four subreddits in one replay

**Real sharing map** uses 10,843 archived posts from r/news, r/worldnews, r/technology, and r/technews from July 5–25, 2024 UTC. Before playback starts, the app assigns each account to its most active subreddit in the archive and gives each sharing group a fixed color. Colored sharing groups are connected components containing at least two distinct shared URLs. Dots and links appear as the replay reaches the posts that support them.

The map opens in **All links** and draws each link as it arrives. Thicker, brighter lines represent pairs that shared more distinct URLs. A bright outline and account labels mark the selected pair. The dots include accounts on sharing links, recent posters, and a sample of background accounts. During playback the graph redraws at most ten times per second while the feed follows the replay clock. After playback, pick a group to isolate its accounts and select its strongest edge. **Inspect posts** compares the posts behind the selected edge.

Accounts can join a sharing group through other members. If one account shares a URL with a second account and the second shares a different URL with a third, all three form one group. The archive contains 32 groups, three of which have a drawn edge that represents a pair sharing multiple distinct URLs. Group 03 connects 13 accounts through two URLs, with zero repeat-sharing edges. Group 01 contains 245 accounts, 216 shared URLs, and nine repeat-sharing edges, including the selected three-URL example. The group colors help trace observed sharing, and the pair’s posting gaps give a more direct signal to inspect.

The expanded replay contains 4,232 accounts and 32 shared-story groups. In the full replay, 502 distinct URLs were shared by multiple accounts and 11 account pairs shared at least two distinct URLs. The totals include every pair. The graph connects each story’s later sharers to its first observed sharer. The live detector flagged zero pairs.

At the end of playback, the selected edge shows three shared URLs from three publishers, with closest observed posting gaps of 4 minutes 47 seconds, 5 minutes 12 seconds, and 30 minutes 32 seconds. Account 044 posted each URL first. Account 039 shared three of its four archived links with that account. The closest pair per URL is available in **Inspect posts** with redacted post titles and original URLs.

Group 01 is much larger because many sharing paths connect all four subreddits over the three-week window. Of its 245 accounts, 142 link to a single neighbor. Removing the three accounts with the most neighbors still leaves 195 accounts connected. The three-link pair has the highest time-weighted score in the archive. About seven in ten publisher-matched resamples produce an equally strong or stronger pair while preserving account activity by day, subreddit, and publisher. The archive gives us a repeated-sharing example to examine, with limited evidence about intent.

To rebuild the replay, save the first 100 submissions from each 12-hour UTC window for each community to `data/raw/sharing-expanded-*.json`, using ascending order and fields `id,author,created_utc,subreddit,title,selftext,url`. The 168 [Arctic Shift requests](https://github.com/ArthurHeitmann/arctic_shift/blob/master/api/README.md#search) yielded 11,177 rows, with 77 windows reaching the cap.

```powershell
$sharingInput = @(Get-ChildItem data/raw -Filter 'sharing-expanded-*.json' | Sort-Object Name | ForEach-Object { '--posts'; $_.FullName })
python -m src.import_arctic @sharingInput --output data/interim/sharing-expanded-archive.jsonl
python -m demo.prepare_replay data/interim/sharing-expanded-archive.jsonl --archive-only --show-subreddits --save-original-urls --preview-titles-only --output data/interim/showcase-four-subreddits.jsonl
```

The original July 5–9 pilot is the 1,496-post source for the controlled evaluation. It yielded 50 URLs shared by multiple accounts and zero repeat-sharing pairs.

### Explore real archive evidence

```sh
python -m demo.evidence_view data/interim/showcase-evidence.json
```

The guided walkthrough opens on the cross-link case. Reveal the source community's share, then compare the historical pair's posting gaps with the live threshold. Append `--explore` to open the full tabbed archive explorer. Exports without the two walkthrough cases open directly in the explorer.

The **Historical case** compares both shared-link gaps from the real reviewed pair against the live detector's five-second cutoff. **Documented cross-post** shows a single account's seven observed subreddit destinations and lets you inspect matched posts, including the r/news and r/worldnews comparison. **News archive** explores a separate July 5–6, 2024 pilot. Four capped Arctic Shift requests produced 395 usable submissions, seven shared URLs, and 11 accounts active in both communities. Three shared stories involved distinct accounts. The timing-only detector flagged ten pairs, and the repeated-link detector flagged zero.

List rows represent matched posts. Select one for account aliases, subreddit labels, the time gap, and archived net score and comment counts when available. These are engagement snapshots. The data contains neither voter identities nor individual vote timestamps.

**Thread activity** recreates the cross-link from r/conspiracy to r/Documentaries described by Kumar et al. on May 5, 2015. It bins archived comments by hour for 12 hours on each side. A source-community member has archived activity in r/conspiracy and no observed activity in r/Documentaries over the period 30 to three days before the link. The comparison is the closest in pre-event comment volume among five shortlisted r/Documentaries threads, aligned by thread age. [Stanford paper and data](https://snap.stanford.edu/conflict/)

The linked thread went from **45 to 72 source-member comments** and from **694 to 1,011 identifiable comments overall**. The source-member share moved from **6.5% to 7.1%**. The comparison went from 85 to 21 identifiable comments, with zero source-member comments in both windows. Its much lower starting volume makes this an exploratory comparison. Toggle **Show all identifiable comments** to see how total activity changes the interpretation.

**Domain sharing** compares two screens over the same 14-day window. The exact-link screen found zero pairs in the 395-post news pilot. The domain screen found one pair that shared four distinct article URLs from the same uncommon host, two per account. The broader domain signal surfaced nine candidate pairs in the 947-post historical sample, five involving two accounts in the published cohort and four involving one. These are exploratory leads from uneven archive samples. The co-commenting screen found zero qualifying pairs in 3,311 identifiable comments across six r/Documentaries threads.

To open the archive view from the desktop replay, add `--evidence`. The following fixture contains the same news sample with generated post previews and no planted events:

```sh
python -m demo.prepare_replay data/interim/news-pilot.jsonl --archive-only --show-subreddits --output data/interim/showcase-news.jsonl
python -m demo.showcase --fixture data/interim/showcase-news.jsonl --evidence data/interim/showcase-evidence.json
```

To rebuild the evidence file, import the saved r/news and r/worldnews responses together. Use the [Graphika cross-post account](https://secondaryinfektion.org/report/the-effort-and-the-impact/) to retrieve a separate archived submissions response for the documented case. Include `id,author,created_utc,subreddit,url,title,score,num_comments` in the requests. Import that account's response separately. The score files used by `--snapshot` are saved API responses. The option is repeatable. The exporter replaces archive usernames, post IDs, original text, and links with aliases and generated labels.

```sh
python -m demo.prepare_evidence --historical data/interim/ira-mixed-titled.jsonl --cohort data/interim/ira-cohort.jsonl --crossposts data/interim/documented-crossposts.jsonl --news data/interim/news-pilot.jsonl --output data/interim/showcase-evidence.json
```

Pass `--activity data/interim/crosslink-activity.json` to the evidence exporter to include the comment chart. To rebuild that file, save the Arctic Shift lookup for the source post `34wxgc`, the comment tree for target `34vlsi`, and the thread trees and submission metadata for the five comparison candidates (`34tqee`, `34y3hq`, `352nrd`, `34q2a1`, and `34pr6w`). Save author aggregates for r/conspiracy and r/Documentaries over the pre-event period described above. Run `python -m src.mobilization --help` for the input flags. The showcase uses `--hours 12 --bin-minutes 60` and exports aggregate counts only. [Arctic Shift comments and aggregation endpoints](https://github.com/ArthurHeitmann/arctic_shift/blob/master/api/README.md#comments-tree)

For the underlying archive signals, run `python -m src.community_signals --posts data/interim/news-pilot.jsonl` or pass saved comment responses with repeated `--comments` flags. The domain screen uses a 14-day window, considers hosts shared by at most five accounts in the input, and requires each account to share at least two articles and at least one the other account did not share. The co-commenting screen requires the pair to comment within five minutes of each other on at least two threads and reports the closest gap per thread.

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

### Try privacy detection

```sh
python -m src.privacy demo/fixtures/coordination.jsonl
```

The privacy CLI emits JSON review candidates with a masked preview and a reason. For demo integration, call `scan(post.text)` from `src.privacy`. It returns contact spans in the original text, disclosure alerts, and a preview that masks every recognized contact, including context-suppressed matches. The context rules suppress public contacts, illustrative addresses, reference numbers, and bare digit sequences without a phone cue. An unlabeled phone number written as plain digits can therefore be masked without raising an alert. `--patterns-only` on the CLI or `scan(text, use_context=False)` in Python disables context filtering.

The patterns cover ordinary email addresses and North American phone numbers. Nearby wording helps distinguish personal disclosures from support contacts and order references. Use synthetic posts on the public demo screen because obfuscated details, other phone formats, and other categories of personal information can remain visible in the preview.

### Run both evaluations

```sh
python -m src.evaluate
```

The evaluator compares timing alone, one shared URL, and two distinct shared URLs. It chooses each method's posting-gap threshold from 2, 5, and 10 seconds using pair F1 on three development scenarios. It uses a 60-second rolling alert window and scores eight separate synthetic scenarios with disjoint story URLs. The test cases include likely confounds such as scheduled syndication and planted groups that post slowly or in widely spaced rounds. Add `--background path/to/replay.jsonl` to include the number of flagged pairs in an unlabeled archive.

All three methods selected a five-second posting gap. The test set contains seven planted pairs in five groups.

| Rule | Planted pairs caught | False pair flags | Groups missed | Median first alert among detected groups |
| --- | ---: | ---: | ---: | ---: |
| Timing only | 5/7 | 15 | 2/5 | 2 s |
| One shared URL | 5/7 | 10 | 2/5 | 2 s |
| Two distinct shared URLs | 4/7 | 2 | 3/5 | 35 s |

The two-link rule misses the group that shares links in widely spaced rounds and still flags two cases of recurring benign sharing. Alert delay is measured in replay event time. With the 1,496-post sharing archive as unlabeled background, timing alone flagged 36 pairs and both link rules flagged zero.

The `temporal_archive` section scores the same scenarios after playback, using each story's full-scenario share count. It selects decay from 5, 15, or 60 seconds and a score cutoff from 0.25, 0.5, or 1.0 using development scenarios only. Ties favor a higher cutoff and then a shorter decay. The selected 5-second decay and 0.5 cutoff caught four of seven planted pairs, with two false alerts. The score caught the widely spaced pair and missed one edge inside the trio, so it missed two of five groups. End-of-scenario scores have no first-alert latency.

### Stress-test the frozen rules in archive traffic

```sh
python -m src.evaluate --background data/interim/four-subreddit-archive.jsonl --output data/interim/showcase-four-subreddits.evaluation.json
```

Each `archive_stress` report uses the settings selected on synthetic development data. For each UTC day, take a midpoint among archive posts with at least 93 seconds of observation left. Select two external article URLs already seen by that time from each available popularity group. The groups contain URLs shared by one archive account or by multiple archive accounts that day. Put two artificial accounts into three separate replays of the same day, sharing both articles at the same starting time. The timing profiles use offsets of 0/2/30/33 seconds for tight sharing, 0/16/34/52 for delayed sharing, and 0/2/90/93 for spaced rounds. Original archive records retain their timestamps, text, and authors.

The original 1,496-post pilot supplied 27 trials across five days and nine trials per timing profile. Four days had two eligible multi-account articles at the anchor. Mixed pairs contain one artificial and one archived account. Archive-only pairs come from untouched archive traffic and retain unknown coordination labels.

| Rule | Tight pairs caught | Delayed pairs caught | Spaced pairs caught | Mixed pairs | Archive-only pairs |
| --- | ---: | ---: | ---: | ---: | ---: |
| Timing only | 9/9 | 0/9 | 9/9 | 55 | 36 |
| One shared URL | 9/9 | 0/9 | 9/9 | 15 | 0 |
| Two distinct shared URLs | 9/9 | 0/9 | 0/9 | 0 | 0 |
| Time-weighted archive score | 5/9 | 0/9 | 5/9 | 3 | 0 |

The time-weighted score caught all ten tight or spaced pairs in the one-archive-account group and zero of eight in the multi-account group. Each article can contribute at most about 0.22 or 0.18 at gaps of 2 or 3 seconds when at least two archived accounts also shared it. The total falls below the frozen 0.5 cutoff. This exposes a limit of carrying a cutoff tuned on small synthetic scenarios into more popular news stories.

The companion slides use the same protocol and frozen settings on the expanded 10,843-post archive. All 21 days had eligible URLs in both popularity groups, for 126 trials and 42 per timing profile.

```sh
python -m src.evaluate --background data/interim/sharing-expanded-archive.jsonl --output output/sharing-expanded-evaluation.json
```

| Rule | Tight pairs caught | Delayed pairs caught | Spaced pairs caught | Mixed flags across trials | Unique flags in the unmodified archive |
| --- | ---: | ---: | ---: | ---: | ---: |
| Timing only | 42/42 | 0/42 | 42/42 | 268 | 502 |
| One shared URL | 42/42 | 0/42 | 42/42 | 13 | 4 |
| Two distinct shared URLs | 42/42 | 0/42 | 0/42 | 0 | 0 |
| Time-weighted archive score | 21/42 | 0/42 | 21/42 | 6 | 0 |

#### Vary timing and include labeled benign controls

```sh
python -m src.evaluate --background data/interim/sharing-expanded-archive.jsonl --varied-stress --output output/coordination-challenge.json
```

The additional challenge reuses both URL-popularity groups on each of the 21 archive days. A fixed seed varies the within-link gap (3–7 seconds), the spacing between rounds (55–65 seconds between completed matches), and the posting order of cross-community trios. The two benign controls simulate independent feeds with exactly the same observable timings and URLs as a paired planted trial, or a pair repeatedly sharing a single story. The live thresholds stay fixed. Archived accounts retain unknown labels.

| Simulated case | Trials with an alert, one-link rule | Trials with an alert, two-link rule |
| --- | ---: | ---: |
| Planted pair near the posting-gap cutoff | 35/42 | 15/42 |
| Benign syndication matched to that pair | 35/42 | 15/42 |
| Planted pair near the repeat window | 42/42 | 23/42 |
| Planted cross-community trio | 42/42 | 42/42 |
| Benign pair sharing one distinct story | 35/42 | 0/42 |

The two-link rule alerted on 85 of 126 possible trio edges and all three edges in 10 of 42 trios. It produced zero mixed flags in the 210 challenge trials. The matched controls isolate a limitation of the available signals. Both scenarios generate equivalent inputs to the link rule, even though their simulated intent differs. The control flag rates describe these constructed cases.

The `privacy` section compares pattern-only and contextual alerts on 11 labeled synthetic posts. In this set, context filtering removes three false category alerts while both modes miss one obfuscated email and one obfuscated phone number.

### Run an independent privacy review

```sh
python -m demo.privacy_review prepare data/interim/showcase-privacy-expanded.jsonl --output data/interim/showcase-privacy-review
```

The command creates two identical blank packets with randomized case order and redacted text. The default samples up to 15 posts in each detector stratum, which produced 15 flagged, 13 context-suppressed, and 15 unmatched posts in the expanded audit. The separate key holds the strata. Give each reviewer their own packet and keep the key with the person compiling the results. Each reviewer fills the `label` fields independently, using `uncertain` when the surviving context leaves the case unclear. Use a new output directory for a fresh packet.

```sh
python -m demo.privacy_review compare data/interim/showcase-privacy-review/strata-key.json data/interim/showcase-privacy-review/reviewer-a.json data/interim/showcase-privacy-review/reviewer-b.json
```

The comparison reports agreement, Cohen's kappa when defined, and the cases both reviewers judged likely personal by stratum. Interpret these counts within the stratified sample. The redaction markers may reveal that a pattern was detected. The packets omit detector decisions, original IDs, handles, and timestamps as metadata. Keep the packets local because the surviving text may contain details outside the redaction patterns.

### Historical coordination benchmark

The benchmark uses the 13 highest-karma accounts on [Reddit's published list of suspected influence-operation accounts](https://www.reddit.com/r/reddit.com/wiki/suspiciousaccounts/). Arctic Shift returned 680 submissions for eight of the 13 accounts within the requested January 2015 to April 2018 range. Six account queries reached the 100-submission cap. Seven of the eight queried subreddit-day windows with the most recovered cohort submissions provided same-era background traffic. The combined import contains 947 submissions, including 267 from outside the recovered cohort. Background accounts have unknown labels.

At the showcase thresholds, the detector flagged zero pairs in the combined replay. Ignoring timing, one recovered cohort pair shared two distinct links. The closest gaps for those links were about two and a half hours and ten days. The platform's account labels provide an independent reference, while pair-level coordination, archive completeness, and intent remain unverified.

```sh
python -m src.benchmark_coordination data/interim/ira-cohort.jsonl --mixed data/interim/ira-mixed.jsonl
```

To reproduce the imports, pass the account-specific Arctic Shift submissions responses to `src.import_arctic` to create the cohort replay. Pass those same files plus the background responses in one import to create the mixed replay. The benchmark resolves cohort membership by matching stable post IDs across the two imports. Its report contains aggregate counts.

### Review longer-term coordination

```sh
python -m src.review_coordination data/interim/ira-mixed-titled.jsonl --cohort data/interim/ira-cohort.jsonl
```

The offline review ranks pairs using evidence within a 14-day window. A rare link appears under at most five accounts in the input. Text matching compares adjacent word pairs after stripping URLs and requires at least six words and 0.8 Jaccard similarity. At least one shared word pair must appear under at most 15 accounts. A candidate needs multiple matching post pairs, supported by two distinct rare links, two text matches on separate posts, or a rare-link match plus a separate text match. Use the report's post references, time gaps, and matching signals for human review.

Use `--links-only` to run the exact-link screen over the same window without text similarity.

### Compare ranked candidates with a shuffle baseline

```sh
python -m src.calibrate_coordination data/interim/ira-mixed-titled.jsonl --cohort data/interim/ira-cohort.jsonl
```

The offline screen ranks rare-link and independent text matches ahead of shared-domain evidence. A domain can corroborate a link or text candidate when its window contains the candidate's matching posts and each account contributed an article beyond the candidate's exact shared links. Domain-only pairs remain leads for review.

The baseline shuffles account assignments within each subreddit and UTC day while preserving the timestamps, content, and each account's posting count in that block. Add `--match-publishers` to stratify by the set of external publishers in each post as well. This preserves how often each account posts from those publishers within each subreddit and day. The full search runs on every shuffle and compares each observed pair with the strongest shuffled pair. The report gives shuffle coverage and uses a 5% cutoff under the chosen control.

In 199 shuffles, the strongest pair in the 947-post historical sample was matched or exceeded 91 times. Only 361 posts could be shuffled. The news pilot's domain-only pair was matched or exceeded 23 times. In the second historical sample, one domain-only lead was exceeded or matched once. The two accounts shared four different articles from one domain, and neither account was in the recovered cohort. These outcomes are exploratory and provide limited evidence about manipulation.

Build and open the optional publisher-control replay with these commands.

```sh
python -m demo.prepare_lead data/interim/secondary-mixed.jsonl --save-original-urls --save-post-previews --output data/interim/showcase-real-lead.jsonl
python -m demo.showcase --fixture data/interim/showcase-real-lead.jsonl
```

Keep the generated `.lead.json` beside the `.jsonl` replay. At the end, the amber edge links the two review candidates. Under the subreddit-and-day shuffle, a different pair scored higher in **1/199** trials and the other 198 produced no eligible pair. Select **Reveal publisher control** to see the same pair tie its original score in **199/199** runs. The publisher-matched block contains four articles from one source and keeps each account's two posts from that source. Every assignment therefore gives the same domain-only score. The result illustrates which part of the evidence the shuffle holds fixed. Re-export older `.lead.json` files to include the same-pair tie count.

### Try the time-weighted archive prototype

```sh
python -m src.calibrate_coordination data/interim/ira-mixed-titled.jsonl --cohort data/interim/ira-cohort.jsonl --match-publishers --decay-seconds 86400
```

This offline experiment ranks pairs that share at least two distinct articles in the supplied archive. Each article contributes `exp(-closest_gap / decay_seconds) / (distinct_authors - 1)` once per pair. The closest posting gap rewards temporal alignment, and the author count downweights popular links. The example uses a fixed one-day decay and compares each score against the maximum score of every publisher-matched shuffle. The prototype uses complete archive counts. The live rule continues to use only posts seen so far. The scoring is inspired by time-aware collaboration weights in recent coordination research. [Iannucci et al., temporal coordination](https://arxiv.org/abs/2512.19677)

At that decay scale, the 947-post historical sample yielded one repeated-article pair. All 199 publisher-matched shuffles produced an equal or higher score. The original 1,496-post pilot contained 50 articles posted by multiple accounts, with zero pairs sharing two distinct articles. The 230-post archive lead also had zero pairs meeting that support requirement.

To build a titled replay, use the Arctic Shift [post lookup endpoint](https://github.com/ArthurHeitmann/arctic_shift/blob/master/api/README.md#id-lookup) with the post IDs from the mixed replay and request `id,author,created_utc,subreddit,url,title`. Save the batches and pass them to `src.import_arctic` together. The original cohort replay supplies the optional account labels through stable post IDs.

In the 947-post historical sample, all titles were recovered and 736 met the minimum text length. The review surfaced one pair from the published cohort based on two rare shared links. Text similarity added no candidates in this sample. The same-era comparison traffic has unknown labels. The report contains archived links and IDs for local review, so keep it out of the public showcase export.

For a second check, I used the same settings on [Reddit's 2019 Secondary Infektion case](https://www.reddit.com/r/RedditSafety/comments/e74nml/suspected_campaign_from_russia_on_reddit/). I queried the two accounts identified in the narrative and the first eight other accounts in the published table. Arctic Shift returned seven submissions from three accounts. I added 223 submissions sampled from the same subreddit-day windows. The review surfaced zero pairs. This limited check covers submission titles and links. Vote histories used in Reddit's investigation were outside the inputs.

```sh
python -m src.review_coordination data/interim/secondary-mixed.jsonl --cohort data/interim/secondary-cohort.jsonl
```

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

1. Play **Real sharing map**. Point out how many URLs recur across accounts and how many pairs shared multiple distinct URLs. Open **Inspect posts** on the selected edge to compare the titles and posting gaps.
2. Select **Next demo** for **12 shared articles** and inspect one of the matched URLs.
3. Play **Live alert + redaction**. Invite a vote on which pair coordinated intentionally, then click both alerts to show their context.
4. Play **Real privacy audit**. Open a mint diamond or use **Show likely disclosures**, then compare the evidence with an amber candidate pin.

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
