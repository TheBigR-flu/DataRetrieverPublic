"""Polite TikTok metadata scraper for the study (one request per video, plus one for its caption).

Reads video IDs, fetches each public video page, pulls the video's data out of the page,
slims it with extract.slim(), optionally fetches the auto-caption, and appends one JSON line
per video to the output file. Safe to stop and restart: finished IDs are skipped.

Usage (from the folder holding scrape.py, extract.py, captions.py):

    # test first
    python scrape.py my_ids.txt scraped.jsonl --limit 5 --captions

    # your coded videos, skipping the ones you marked unavailable
    python scrape.py coding_results.csv scraped.jsonl --captions --skip-unavailable

    # in a notebook cell, prefix with !   e.g.  !python scrape.py ...

Output line (one per video):
  {"video_id", "status": "ok"|"gone"|"no_data"|"http_<code>"|"error: ...",
   "http": <code>, "fetched_at", "slim": {...}, "text": "...", "transcript": "..."|null,
   "caption_status": "...", "raw": {...} only with --keep-raw}

Stops immediately on HTTP 429 (rate limited) or 403 (blocked). Wait a while before restarting.
"""
import argparse
import csv
import datetime as dt
import json
import os
import random
import re
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import extract   # noqa: E402

ID_RE = re.compile(r"(?<!\d)(\d{15,25})(?!\d)")
DATA_RE = re.compile(
    r'<script[^>]+id="(?:__UNIVERSAL_DATA_FOR_REHYDRATION__|SIGI_STATE)"[^>]*>(.*?)</script>', re.S)
PAGE = "https://www.tiktok.com/@/video/{id}"
HEADERS = {
    "User-Agent": ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                   "(KHTML, like Gecko) Chrome/131.0 Safari/537.36"),
    "Accept-Language": "en-US,en;q=0.9",
}


def read_ids(path, skip_unavailable=False):
    """IDs in file order. For a coding_results.csv, optionally drop rows marked unavailable."""
    if path.lower().endswith(".csv"):
        with open(path, newline="", encoding="utf-8-sig") as fh:
            rows = list(csv.DictReader(fh))
        if rows and "video_id" in rows[0]:
            out, seen = [], set()
            for r in rows:
                v = (r.get("video_id") or "").strip()
                if not v.isdigit() or v in seen:
                    continue
                if skip_unavailable and str(r.get("unavailable", "")).strip() in ("1", "1.0", "True"):
                    continue
                seen.add(v)
                out.append(v)
            return out
    with open(path, encoding="utf-8-sig", errors="replace") as fh:
        text = fh.read()
    out, seen = [], set()
    for m in ID_RE.finditer(text):
        if m.group(1) not in seen:
            seen.add(m.group(1))
            out.append(m.group(1))
    return out


def done_ids(out_path):
    """IDs with a final answer (ok, deleted). Blocks, errors and unreadable pages are retried."""
    done = set()
    if os.path.exists(out_path):
        with open(out_path, encoding="utf-8") as fh:
            for line in fh:
                try:
                    r = json.loads(line)
                except ValueError:
                    continue
                if r.get("status") in ("ok", "gone", "http_404"):
                    done.add(r.get("video_id"))
    return done


def find_item(page_html):
    """Return (item dict or None, reason). Handles TikTok's two known page layouts."""
    m = DATA_RE.search(page_html)
    if not m:
        return None, "no_data"
    try:
        data = json.loads(m.group(1))
    except ValueError:
        return None, "no_data"
    scope = data.get("__DEFAULT_SCOPE__", {})
    detail = scope.get("webapp.video-detail")
    if isinstance(detail, dict):
        item = (detail.get("itemInfo") or {}).get("itemStruct")
        if item and item.get("id"):
            return item, "ok"
        return None, "gone"          # page loaded but video deleted/private (statusCode != 0)
    items = (data.get("ItemModule") or {})   # older SIGI_STATE layout
    if items:
        return next(iter(items.values())), "ok"
    return None, "no_data"


def scrape_one(session, vid, want_captions):
    rec = {"video_id": vid, "fetched_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")}
    try:
        r = session.get(PAGE.format(id=vid), headers=HEADERS, timeout=20)
    except Exception as e:
        rec["status"] = f"error: {type(e).__name__}"
        return rec
    rec["http"] = r.status_code
    rec["bytes"] = len(r.content)
    if r.status_code != 200:
        rec["status"] = f"http_{r.status_code}"
        return rec
    item, why = find_item(r.text)
    rec["status"] = why
    if item is None:
        return rec
    s = extract.slim(item)
    transcript, cap = None, "skipped"
    if want_captions:
        import captions
        transcript, cap = captions.fetch_transcript(item, session, headers=HEADERS)
    rec.update({"slim": s, "text": extract.classifier_text(s, transcript=transcript),
                "transcript": transcript, "caption_status": cap, "_raw": item})
    return rec


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("input", help="txt/csv of IDs or links, or coding_results.csv")
    ap.add_argument("output", help="output .jsonl (appended; rerun to resume)")
    ap.add_argument("--captions", action="store_true", help="also fetch each video's auto-caption")
    ap.add_argument("--skip-unavailable", action="store_true", help="drop rows coded unavailable (coding_results.csv)")
    ap.add_argument("--keep-raw", action="store_true", help="also store TikTok's full item (~26 KB each)")
    ap.add_argument("--limit", type=int, default=0, help="stop after N videos (for testing)")
    ap.add_argument("--target-ok", type=int, default=0, help="stop once N videos (total in output) scraped ok")
    ap.add_argument("--min-delay", type=float, default=0.75)
    ap.add_argument("--max-delay", type=float, default=1.25)
    a = ap.parse_args(argv)

    import requests
    ids = read_ids(a.input, a.skip_unavailable)
    done = done_ids(a.output)
    todo = [v for v in ids if v not in done]
    if a.limit:
        todo = todo[:a.limit]
    print(f"{len(ids)} IDs, {len(done)} already done, {len(todo)} to scrape")

    session = requests.Session()
    counts, t0 = {}, time.time()
    ok_total = 0
    if a.target_ok and os.path.exists(a.output):
        with open(a.output, encoding="utf-8") as fh:
            ok_total = sum(1 for line in fh if '"status": "ok"' in line)
    with open(a.output, "a", encoding="utf-8") as out:
        for n, vid in enumerate(todo, 1):
            rec = scrape_one(session, vid, a.captions)
            raw = rec.pop("_raw", None)
            if a.keep_raw and raw is not None:
                rec["raw"] = raw
            out.write(json.dumps(rec, ensure_ascii=False) + "\n")
            out.flush()
            counts[rec["status"]] = counts.get(rec["status"], 0) + 1
            if n % 25 == 0 or n == len(todo):
                rate = (time.time() - t0) / n
                left = (len(todo) - n) * rate / 3600
                print(f"  {n}/{len(todo)}  {counts}  {rate:.1f}s/video  ~{left:.1f}h left", flush=True)
            ok_total += rec["status"] == "ok"
            if a.target_ok and ok_total >= a.target_ok:
                print(f"Reached target: {ok_total} ok videos.")
                break
            if rec.get("http") in (403, 429):
                print(f"STOPPED: HTTP {rec['http']} (blocked or rate-limited). Wait before restarting.")
                break
            time.sleep(random.uniform(a.min_delay, a.max_delay))
    print("done:", counts)


if __name__ == "__main__":
    main()
