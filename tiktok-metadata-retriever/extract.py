"""Reduce one raw TikTok item (the scraper's `raw` object) to the fields the study uses.

slim()            - small JSON-safe dict to store; drops signed media URLs and avatars.
classifier_text() - one labelled text block per video, the classifier's input.
"""

def _uniq(seq):
    out = []
    for x in seq:
        if isinstance(x, str):
            x = x.strip()
            if x and x not in out:
                out.append(x)
    return out


def _int(x):
    try:
        return int(x)
    except (TypeError, ValueError):
        return None


def slim(raw):
    author = raw.get("author") or {}
    music = raw.get("music") or {}
    stats = raw.get("statsV2") or raw.get("stats") or {}
    astats = raw.get("authorStatsV2") or raw.get("authorStats") or {}
    video = raw.get("video") or {}

    hashtags = [c.get("title") for c in raw.get("challenges") or [] if isinstance(c, dict)]
    hashtags += [t.get("hashtagName") for t in raw.get("textExtra") or [] if isinstance(t, dict)]

    stickers = []
    for s in raw.get("stickersOnItem") or []:
        if isinstance(s, dict):
            stickers += s.get("stickerText") or []

    caption = None
    for c in (video.get("claInfo") or {}).get("captionInfos") or []:
        if isinstance(c, dict) and c.get("url"):
            caption = {"url": c["url"], "expire": _int(c.get("expire")),
                       "lang": c.get("languageCode"), "auto": bool(c.get("isAutoGen"))}
            break
    if caption is None:
        for s in video.get("subtitleInfos") or []:
            if isinstance(s, dict) and s.get("Url"):
                caption = {"url": s["Url"], "expire": _int(s.get("UrlExpire")),
                           "lang": s.get("LanguageCodeName"), "auto": s.get("Source") == "ASR"}
                break

    return {
        "video_id": str(raw.get("id") or ""),
        "create_time": _int(raw.get("createTime")),
        "description": (raw.get("desc") or "").strip(),
        "hashtags": _uniq(hashtags),
        "on_screen_text": _uniq(stickers),
        "diversification_labels": _uniq(raw.get("diversificationLabels") or []),
        "diversification_id": raw.get("diversificationId"),
        "category_type": raw.get("CategoryType"),
        "suggested_words": _uniq(raw.get("suggestedWords") or []),
        "text_language": raw.get("textLanguage"),
        "location_created": raw.get("locationCreated"),
        "duration": _int(video.get("duration")),
        "is_ad": bool(raw.get("isAd")),
        "is_aigc": bool(raw.get("IsAigc")),
        "author": {
            "id": str(author.get("id") or ""),
            "username": author.get("uniqueId"),
            "nickname": author.get("nickname"),
            "bio": (author.get("signature") or "").strip(),
            "verified": bool(author.get("verified")),
            "followers": _int(astats.get("followerCount")),
        },
        "music": {"title": music.get("title"), "author": music.get("authorName"),
                  "original": bool(music.get("original"))},
        "stats": {k: _int(stats.get(k + "Count")) for k in ("play", "digg", "comment", "share", "collect")},
        "caption": caption,
    }


def classifier_text(s, transcript=None, max_transcript_chars=1500):
    """Build the classifier input from a slim() record. Empty fields are left out."""
    a = s["author"]
    parts = [
        ("Description", s["description"]),
        ("On-screen text", " | ".join(s["on_screen_text"])),
        ("Hashtags", " ".join("#" + h for h in s["hashtags"])),
        ("Creator", " ".join(filter(None, ["@" + a["username"] if a["username"] else "", a["nickname"],
                                           "(verified)" if a["verified"] else ""]))),
        ("Creator bio", a["bio"]),
        ("TikTok labels", ", ".join(s["diversification_labels"])),
        ("Suggested searches", ", ".join(s["suggested_words"])),
        ("Spoken", (transcript or "")[:max_transcript_chars]),
    ]
    return "\n".join(f"{k}: {v}" for k, v in parts if v)


def vtt_to_text(vtt):
    """Flatten a WebVTT caption file to plain spoken text."""
    out = []
    for line in vtt.splitlines():
        line = line.strip()
        if not line or line == "WEBVTT" or "-->" in line or line.isdigit() or line.startswith(("NOTE", "Kind:", "Language:")):
            continue
        if not out or out[-1] != line:
            out.append(line)
    return " ".join(out)


if __name__ == "__main__":
    import json, sys
    data = json.load(open(sys.argv[1], encoding="utf-8"))
    for rec in data if isinstance(data, list) else [data]:
        raw = rec.get("raw", rec)
        s = slim(raw)
        print(json.dumps(s, ensure_ascii=False, indent=1))
        print("--- classifier text ---")
        print(classifier_text(s))
