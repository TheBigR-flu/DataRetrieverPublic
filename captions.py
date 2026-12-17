"""Fetch a TikTok video's auto-caption (CC) and return it as plain text.

Use right after your scraper fetches a video's page, with the SAME requests.Session
(caption links expire within hours and may need the page's cookies).

    import requests, captions
    session = requests.Session()
    # ... your scraper fetches the page with `session` and gets `raw` (the item dict) ...
    text, status = captions.fetch_transcript(raw, session)
    record["transcript"] = text            # None if no caption
    record["caption_status"] = status      # "ok", "no_caption", "http_403", "error: ..." etc.

Test on one saved scraper file (links must still be fresh, so scrape it again first):

    python captions.py scraper_output.json
"""
import json
import sys
import time

import extract

PREFERRED_LANG = ("eng-US", "en")


def caption_urls(raw):
    """All candidate caption URLs for one video, English first, de-duplicated."""
    video = raw.get("video") or {}
    found = []
    for c in (video.get("claInfo") or {}).get("captionInfos") or []:
        if isinstance(c, dict):
            lang = c.get("language") or c.get("languageCode")
            for u in [c.get("url")] + list(c.get("urlList") or []):
                found.append((lang, u))
    for s in video.get("subtitleInfos") or []:
        if isinstance(s, dict):
            found.append((s.get("LanguageCodeName"), s.get("Url")))
    found.sort(key=lambda x: 0 if x[0] in PREFERRED_LANG else 1)
    out = []
    for _, u in found:
        if u and u not in out:
            out.append(u)
    return out


def fetch_transcript(raw, session, timeout=15, headers=None):
    """Return (text or None, status string). Tries each caption URL until one works."""
    urls = caption_urls(raw)
    if not urls:
        return None, "no_caption"
    last = "error"
    for url in urls:
        try:
            r = session.get(url, timeout=timeout, headers=headers)
        except Exception as e:  # network errors: try the next mirror
            last = f"error: {type(e).__name__}"
            continue
        if r.status_code == 200 and "-->" in r.text:
            text = extract.vtt_to_text(r.text)
            return (text or None), ("ok" if text else "empty")
        last = f"http_{r.status_code}"
        if r.status_code in (403, 429):   # blocked or rate-limited: stop, don't hammer mirrors
            break
    return None, last


if __name__ == "__main__":
    import random
    import requests

    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    data = json.load(open(sys.argv[1], encoding="utf-8"))
    session = requests.Session()
    session.headers["User-Agent"] = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                                     "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36")
    for rec in data if isinstance(data, list) else [data]:
        raw = rec.get("raw", rec)
        text, status = fetch_transcript(raw, session)
        print(raw.get("id"), status, "|", (text or "")[:300])
        time.sleep(1 + random.random())
