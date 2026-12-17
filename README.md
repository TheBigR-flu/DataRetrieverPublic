# TikTok Metadata Retriever

Part of **Algorithmic Attitudes**, a high school research project on TikTok feeds and political polarization.
This tool collects the public text around a TikTok video so a classifier can label it.
It does not download videos or collect anything about the people who watch them.

## What it does

| File | Job |
| --- | --- |
| `scrape.py` | Takes a list of video IDs, loads each public video page, and saves one line of metadata per video |
| `extract.py` | Keeps only the fields the study uses and builds the text block the classifier reads |
| `captions.py` | Fetches TikTok's own auto-captions (the CC track), when a video has them |

Flow: **video ID → public page → metadata → captions → one JSON line**

## What it collects

- Description, hashtags, on-screen text
- Creator username, display name, bio, verified flag, follower count
- TikTok's own topic labels and suggested searches
- View, like, comment and share counts
- The auto-caption text, if TikTok made one

## What it does not collect

- The video or audio files
- Comments, or anything about viewers
- Anything behind a login: it uses no account, cookies or tokens
- Signed media links or profile pictures (`extract.slim()` drops them)

## How it treats TikTok's servers

- One page request per video, plus one caption request when asked
- A random wait of 0.75 to 1.25 seconds between videos
- Stops at once on HTTP 403 (blocked) or 429 (rate limited), with no retries, proxies or workarounds
- Resumable: a rerun skips videos it already finished, so nothing is fetched twice

## Use

```
pip install -r requirements.txt
python scrape.py my_ids.txt scraped.jsonl --limit 5 --captions
```

`my_ids.txt` holds video IDs or links, one per line. Each output line looks like:

```
{"video_id": "...", "status": "ok", "slim": {...}, "text": "...", "transcript": "...", "caption_status": "ok"}
```

## Data

No study data is in this repository. Participants' watch histories, video IDs from their feeds,
scraped output and hand-coded labels stay on the researcher's own machine.

## AI use disclosure

Originally written by Ronan Waters and his father. Later edited with Claude (Anthropic):
timing and jitter, resuming, block handling, field mapping and the caption fetcher.
Every prompt is recorded in the project's AI prompt log (rows 17–18), as the ISEF Generative AI rules require.
