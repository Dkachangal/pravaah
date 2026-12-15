#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Pravaah Hand #1: Real-Time Insta + YT + Web Trend Analyzer & Detailed Blueprint Generator

v4 - what changed vs v3
  * Gemini calls no longer depend on scripts/gemini_engine.py (that module was the source of the
    endless "429 / 404 / failing over" loops). This file now has its own small, robust client that:
      - discovers which models each key can REALLY use (models.list) instead of guessing names
        -> no more HTTP 404 on models that do not exist for your key
      - drops dead keys (401/403) and dead (key, model) pairs (404 / daily-quota 429) immediately
      - honours Google's retryDelay on per-minute 429s instead of hammering every model
      - tries Google-Search-grounded mode first, then automatically falls back to plain mode
      - never combines google_search with JSON-mime mode (not allowed by the API) - JSON is parsed
        from the text and repaired if needed
  * Signals work WITHOUT paid/approved APIs:
      - YouTube Data API key if it works, otherwise keyless scraping of YouTube search (Shorts)
      - YouTube + Google autocomplete (what people are actually searching right now)
      - Google Trends daily trending searches, Google News (7d), Reddit (when not blocked)
      - Instagram hashtag API when your token is allowed; otherwise Gemini's Google-Search grounding
        is explicitly told to research Instagram Reels itself
  * Signals are saved into trend_analysis_output.json (["signals"]) so you can read the real trends
    even if you never look at the blueprints. The output file is ALWAYS written (artifact upload works).
  * Same CLI, same env vars, same output file, same Brain /state + /callback architecture.
"""
import os
import re
import sys
import json
import time
import base64
import random
import argparse
import urllib.parse
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from concurrent.futures import ThreadPoolExecutor

import requests

SCHEME = "https:" + "//"


def host(*parts):
    return SCHEME + ".".join(parts)


def clean_url(raw):
    s = re.sub(r"\[([^\]]+)\]\(([^)]+)\)", r"\1", str(raw or "").strip())
    return s.replace(SCHEME + SCHEME, SCHEME).strip()


URL_GEMINI = host("generativelanguage", "googleapis", "com") + "/v1beta"
URL_GOOGLE_API = host("www", "googleapis", "com")
URL_GOOGLE_OAUTH = host("oauth2", "googleapis", "com")
URL_YOUTUBE = host("www", "youtube", "com")
URL_REDDIT = host("www", "reddit", "com")
URL_OLD_REDDIT = host("old", "reddit", "com")
URL_GOOGLE_NEWS = host("news", "google", "com")
URL_GOOGLE_TRENDS = host("trends", "google", "com")
URL_SUGGEST = host("suggestqueries", "google", "com")

BROWSER_UA = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/124.0 Safari/537.36"
)
USER_AGENT = "Mozilla/5.0 (compatible; PravaahTrendAnalyzer/4.0)"
OUTPUT_FILE = "trend_analysis_output.json"
START_TS = time.time()


def log(msg):
    print(msg, flush=True)


def env_clean(name, default=""):
    return os.getenv(name, default).strip().strip('"').strip("'")


def rotated(seq):
    seq = list(seq)
    if seq:
        k = random.randrange(len(seq))
        seq = seq[k:] + seq[:k]
    return seq


def redact(text, secrets=()):
    s = str(text)
    for sec in secrets:
        if sec:
            s = s.replace(sec, "***")
    return s


# --------------------------------------------------------------------------------------
# Search term derivation
# --------------------------------------------------------------------------------------
STOP = {
    "the", "and", "for", "with", "that", "this", "from", "into", "videos", "video", "reels",
    "reel", "shorts", "short", "viral", "trending", "latest", "find", "create", "make",
    "channel", "pair", "insta", "instagram", "youtube", "around", "seconds", "720p", "scout",
    "generate", "prompts", "prompt", "content", "using", "best", "top", "insight", "directive",
    "analyze", "blueprints", "blueprint", "seamless", "niche", "patterns", "pattern", "loop",
    "loops", "animations", "animation", "right", "now", "number", "how", "what", "are", "all",
    "new", "more", "very", "also", "one", "get", "can", "you", "your", "our", "have", "has",
    "brain", "self", "contained", "yt", "ig", "post", "posts", "each", "per", "then", "than",
}


def _tokens(text):
    cleaned = re.sub(r"[^a-z0-9\s]", " ", str(text or "").lower())
    out = []
    for w in cleaned.split():
        if len(w) <= 2 or w in STOP or re.fullmatch(r"\d+s?|\d+p", w):
            continue
        out.append(w)
    return list(dict.fromkeys(out))


def derive_search_terms(niche, instructions):
    # niche words keep "loop"/"animations" out; but physics/music words stay.
    niche_toks = _tokens(niche)
    inst_toks = [t for t in _tokens(instructions) if t not in niche_toks]
    core = " ".join(niche_toks[:4]) or re.sub(r"\s+", " ", str(niche)).strip().lower()

    yt_queries = [f"{core} shorts"]
    if len(niche_toks) >= 2:
        yt_queries.append(f"{' '.join(niche_toks[:2])} #shorts")
    if len(niche_toks) >= 3:
        tail = niche_toks[1:4]
        yt_queries.append(f"{' '.join(tail)}{'' if 'satisfying' in tail else ' satisfying'} viral")
    elif inst_toks:
        yt_queries.append(f"{' '.join((niche_toks + inst_toks)[:3])} viral")
    yt_queries = list(dict.fromkeys(q.strip() for q in yt_queries if q.strip()))[:3]

    hashtags = []
    # adjacent word joins: oddly satisfying -> oddlysatisfying
    for a, b in zip(niche_toks, niche_toks[1:]):
        hashtags.append(a + b)
    if "satisfying" in niche_toks:
        hashtags.insert(0, "oddlysatisfying")
        hashtags.append("satisfyingvideos")
    for w in niche_toks:
        if w not in ("oddly",) and len(w) >= 4:
            hashtags.append(w)
    hashtags = list(dict.fromkeys(h for h in hashtags if h))
    if not hashtags:
        hashtags = ["trending", "viral"]
    return yt_queries, hashtags[:9]


# --------------------------------------------------------------------------------------
# YouTube
# --------------------------------------------------------------------------------------
def _parse_json_secret(raw):
    if not raw:
        return {}
    for dec in (lambda x: x, lambda x: base64.b64decode(x).decode("utf-8")):
        try:
            obj = json.loads(dec(raw))
            if isinstance(obj, dict):
                return obj
        except Exception:
            continue
    return {}


def yt_access_token():
    tok = _parse_json_secret(env_clean("YT_TOKEN_JSON"))
    if not tok:
        return None
    sec = _parse_json_secret(env_clean("YT_CLIENT_SECRETS_JSON"))
    client = sec.get("installed") or sec.get("web") or sec
    cid = tok.get("client_id") or client.get("client_id")
    csec = tok.get("client_secret") or client.get("client_secret")
    rtok = tok.get("refresh_token")
    if not (cid and csec and rtok):
        return None
    try:
        r = requests.post(
            f"{URL_GOOGLE_OAUTH}/token",
            data={
                "client_id": cid,
                "client_secret": csec,
                "refresh_token": rtok,
                "grant_type": "refresh_token",
            },
            timeout=20,
        )
        if r.status_code == 200:
            return r.json().get("access_token")
    except Exception:
        pass
    return None


_NUM_WORDS = {"thousand": 1e3, "k": 1e3, "million": 1e6, "m": 1e6, "billion": 1e9, "b": 1e9}
_AGE_HOURS = {
    "second": 1 / 3600, "minute": 1 / 60, "hour": 1, "day": 24, "week": 24 * 7,
    "month": 24 * 30, "year": 24 * 365,
}


def _parse_views(text):
    m = re.search(r"([\d][\d,\.]*)\s*(thousand|million|billion|[KMB])?\s*views?", str(text or ""), re.I)
    if not m:
        return 0
    try:
        n = float(m.group(1).replace(",", ""))
    except ValueError:
        return 0
    mult = _NUM_WORDS.get((m.group(2) or "").lower(), 1)
    return int(n * mult)


def _parse_age_hours(text):
    m = re.search(r"(\d+)\s*(second|minute|hour|day|week|month|year)s?\s+ago", str(text or ""), re.I)
    if not m:
        return None
    return max(1.0, int(m.group(1)) * _AGE_HOURS[m.group(2).lower()])


def _yt_scrape_search(query, max_items=20):
    """Keyless YouTube search scrape (Shorts shelf + videos). Returns list of dicts."""
    out = []
    try:
        r = requests.get(
            f"{URL_YOUTUBE}/results",
            params={"search_query": f"{query} #shorts" if "#shorts" not in query else query,
                    "sp": "EgIYAQ%3D%3D"},
            headers={"User-Agent": BROWSER_UA, "Accept-Language": "en-US,en;q=0.9"},
            cookies={"CONSENT": "YES+1", "SOCS": "CAI"},
            timeout=20,
        )
        m = re.search(r"var ytInitialData = (\{.*?\});</script>", r.text, re.S)
        if not m:
            return out
        data = json.loads(m.group(1))
    except Exception as e:
        log(f"[Signals] YouTube scrape '{query}' failed: {str(e)[:100]}")
        return out

    found = []

    def walk(o):
        if isinstance(o, dict):
            if "videoRenderer" in o:
                found.append(("v", o["videoRenderer"]))
            if "shortsLockupViewModel" in o:
                found.append(("s", o["shortsLockupViewModel"]))
            for v in o.values():
                walk(v)
        elif isinstance(o, list):
            for v in o:
                walk(v)

    walk(data)
    for kind, o in found:
        try:
            if kind == "s":
                acc = o.get("accessibilityText", "")
                vid = ((o.get("onTap") or {}).get("innertubeCommand") or {}).get("reelWatchEndpoint", {}).get("videoId")
                if not vid:
                    mm = re.search(r"shorts-shelf-item-([\w-]{11})", o.get("entityId", ""))
                    vid = mm.group(1) if mm else None
                if not vid:
                    continue
                parts = acc.rsplit(", ", 2)
                title = parts[0] if len(parts) == 3 else acc
                views = _parse_views(acc)
                age_h = _parse_age_hours(acc)
                out.append({"id": vid, "title": title.strip(), "channel": "", "views": views,
                            "age_hours": age_h, "is_short": True})
            else:
                vid = o.get("videoId")
                if not vid:
                    continue
                title = "".join(x.get("text", "") for x in (o.get("title") or {}).get("runs", []))
                views = _parse_views((o.get("viewCountText") or {}).get("simpleText", ""))
                age_h = _parse_age_hours((o.get("publishedTimeText") or {}).get("simpleText", ""))
                length = (o.get("lengthText") or {}).get("simpleText", "")
                secs = 0
                if re.fullmatch(r"\d+:\d+", length or ""):
                    mi, se = length.split(":")
                    secs = int(mi) * 60 + int(se)
                chan = "".join(x.get("text", "") for x in (o.get("ownerText") or {}).get("runs", []))
                out.append({"id": vid, "title": title.strip(), "channel": chan, "views": views,
                            "age_hours": age_h, "is_short": 0 < secs <= 70, "duration": length})
        except Exception:
            continue
        if len(out) >= max_items:
            break
    return out


def fetch_youtube_trends(yt_queries):
    items, seen = [], set()
    api_key = env_clean("YOUTUBE_API_KEY") or env_clean("GOOGLE_API_KEY")
    oauth_tok = yt_access_token()
    api_state = {"dead": False}

    def yt_get(endpoint, params):
        # 1. Dedicated API key (immune to upload-only OAuth scopes)
        if api_key and not api_state["dead"]:
            try:
                r = requests.get(
                    f"{URL_GOOGLE_API}/youtube/v3/{endpoint}",
                    headers={"User-Agent": USER_AGENT},
                    params=dict(params, key=api_key),
                    timeout=15,
                )
                if r.status_code == 200:
                    return r.json()
                reason = ""
                try:
                    reason = (r.json().get("error") or {}).get("message", "")[:90]
                except Exception:
                    pass
                log(f"[Signals] YouTube API key {endpoint} HTTP {r.status_code} {reason}")
                if r.status_code in (400, 403):
                    api_state["dead"] = True  # quota exhausted / API not enabled / bad key
            except Exception as e:
                log(f"[Signals] YouTube API key {endpoint} error: {str(e)[:80]}")
        # 2. OAuth token fallback
        if oauth_tok:
            try:
                r = requests.get(
                    f"{URL_GOOGLE_API}/youtube/v3/{endpoint}",
                    headers={"User-Agent": USER_AGENT, "Authorization": f"Bearer {oauth_tok}"},
                    params=dict(params),
                    timeout=15,
                )
                if r.status_code == 200:
                    return r.json()
                log(f"[Signals] YouTube OAuth {endpoint} HTTP {r.status_code}")
            except Exception:
                pass
        return None

    now = datetime.now(timezone.utc)
    since = (now - timedelta(days=14)).strftime("%Y-%m-%dT%H:%M:%SZ")
    meta_map, video_ids = {}, []

    if api_key or oauth_tok:
        for query in yt_queries:
            data = yt_get("search", {
                "part": "snippet", "type": "video", "videoDuration": "short",
                "order": "viewCount", "publishedAfter": since, "q": query, "maxResults": 12,
            })
            for v in (data or {}).get("items", []):
                vid = (v.get("id") or {}).get("videoId")
                if vid and vid not in seen:
                    seen.add(vid)
                    video_ids.append(vid)
                    snip = v.get("snippet") or {}
                    meta_map[vid] = {
                        "title": (snip.get("title") or "").strip(),
                        "channel": snip.get("channelTitle", ""),
                        "published_at": snip.get("publishedAt", ""),
                        "query": query,
                    }
        if video_ids:
            vdata = yt_get("videos", {"part": "statistics,contentDetails", "id": ",".join(video_ids[:30])})
            for v in (vdata or {}).get("items", []):
                vid = v.get("id")
                if vid in meta_map:
                    stats = v.get("statistics") or {}
                    meta_map[vid]["views"] = int(stats.get("viewCount", 0) or 0)
                    meta_map[vid]["likes"] = int(stats.get("likeCount", 0) or 0)
                    meta_map[vid]["comments"] = int(stats.get("commentCount", 0) or 0)
                    meta_map[vid]["duration"] = (v.get("contentDetails") or {}).get("duration", "")
        for vid, info in meta_map.items():
            views = info.get("views", 0)
            age_hours = 24.0
            if info.get("published_at"):
                try:
                    pub_dt = datetime.fromisoformat(info["published_at"].replace("Z", "+00:00"))
                    age_hours = max(1.0, (now - pub_dt).total_seconds() / 3600.0)
                except Exception:
                    pass
            items.append({
                "platform": "youtube_shorts", "id": vid, "title": info.get("title", ""),
                "channel": info.get("channel", ""), "views": views,
                "views_per_hour": round(views / age_hours, 1),
                "likes": info.get("likes", 0), "comments": info.get("comments", 0),
                "duration": info.get("duration", ""),
                "url": f"{URL_YOUTUBE}/shorts/{vid}", "matched_query": info.get("query", ""),
                "source": "youtube_data_api",
            })

    # Keyless fallback / top-up: scrape YouTube search
    if len(items) < 8:
        log("[Signals] Using keyless YouTube search scrape" + (" (API gave too little)" if api_key else ""))
        for query in yt_queries:
            for v in _yt_scrape_search(query):
                if v["id"] in seen or not v.get("is_short", True):
                    continue
                seen.add(v["id"])
                age_h = v.get("age_hours") or 24.0
                # ignore super-old uploads: trend = recent
                if age_h > 24 * 45:
                    continue
                items.append({
                    "platform": "youtube_shorts", "id": v["id"], "title": v["title"],
                    "channel": v.get("channel", ""), "views": v["views"],
                    "views_per_hour": round(v["views"] / age_h, 1),
                    "age_hours": round(age_h, 1),
                    "url": f"{URL_YOUTUBE}/shorts/{v['id']}", "matched_query": query,
                    "source": "youtube_scrape",
                })

    items.sort(key=lambda x: (x.get("views_per_hour", 0), x.get("views", 0)), reverse=True)
    return items[:15]


def fetch_autocomplete(niche, yt_queries):
    """What people actually type into YouTube / Google right now."""
    out, seen = [], set()
    seeds = list(dict.fromkeys([re.sub(r"\s+", " ", niche).strip().lower()] + [q.replace("#shorts", "").strip() for q in yt_queries]))
    for seed in seeds[:3]:
        short_seed = " ".join(seed.split()[:4])
        for ds, src in (("yt", "youtube_autocomplete"), ("", "google_autocomplete")):
            try:
                params = {"client": "firefox", "q": short_seed}
                if ds:
                    params["ds"] = ds
                r = requests.get(f"{URL_SUGGEST}/complete/search", params=params,
                                 headers={"User-Agent": BROWSER_UA}, timeout=10)
                if r.status_code == 200:
                    for s in (r.json()[1] or [])[:8]:
                        if s not in seen:
                            seen.add(s)
                            out.append({"source": src, "query": s})
            except Exception:
                pass
    return out[:24]


# --------------------------------------------------------------------------------------
# Instagram
# --------------------------------------------------------------------------------------
def fetch_instagram_trends(hashtags):
    ig_user_id = env_clean("IG_USER_ID")
    ig_token = env_clean("IG_ACCESS_TOKEN")
    ig_ver = env_clean("IG_API_VERSION", "v22.0")
    ig_host = env_clean("IG_GRAPH_HOST", "graph.facebook.com")
    if not (ig_user_id and ig_token):
        log("[Signals] Instagram skipped (IG_USER_ID / IG_ACCESS_TOKEN not set).")
        return []

    root = f"{SCHEME}{ig_host}/{ig_ver}"
    reels, seen = [], set()

    for tag in rotated(hashtags)[:3]:
        try:
            sr = requests.get(
                f"{root}/ig_hashtag_search",
                params={"user_id": ig_user_id, "q": tag, "access_token": ig_token},
                timeout=12,
            )
            if sr.status_code != 200:
                try:
                    err_msg = ((sr.json().get("error") or {}).get("message") or f"HTTP {sr.status_code}")
                except Exception:
                    err_msg = f"HTTP {sr.status_code}"
                log(f"[Signals] IG hashtag search skipped ({redact(err_msg, [ig_token])[:110]}). "
                    "Fix: token needs instagram_basic + 'Instagram Public Content Access' feature; "
                    "Gemini search grounding will cover Instagram meanwhile.")
                break
            hid = ((sr.json().get("data") or [{}])[0]).get("id")
            if not hid:
                continue
            for edge in ("top_media", "recent_media"):
                mr = requests.get(
                    f"{root}/{hid}/{edge}",
                    params={
                        "user_id": ig_user_id,
                        "fields": "id,caption,media_type,like_count,comments_count,permalink,timestamp",
                        "limit": 10, "access_token": ig_token,
                    },
                    timeout=12,
                )
                if mr.status_code != 200:
                    continue
                for post in mr.json().get("data", []):
                    pid = post.get("id")
                    cap = re.sub(r"\s+", " ", (post.get("caption") or "")).strip()[:220]
                    if not cap or pid in seen:
                        continue
                    seen.add(pid)
                    likes = int(post.get("like_count", 0) or 0)
                    comments = int(post.get("comments_count", 0) or 0)
                    is_video = post.get("media_type") == "VIDEO"
                    reels.append({
                        "platform": "instagram_reels", "id": pid, "feed": edge, "caption": cap,
                        "hashtag": f"#{tag}", "media_type": post.get("media_type", ""),
                        "likes": likes, "comments": comments,
                        "permalink": post.get("permalink", ""),
                        "_rank": (likes + comments * 4) * (1.5 if is_video else 1.0),
                    })
        except Exception as e:
            log(f"[Signals] IG #{tag} skipped: {redact(e, [ig_token])[:100]}")
            break

    reels.sort(key=lambda x: x.get("_rank", 0), reverse=True)
    for r_ in reels:
        r_.pop("_rank", None)
    return reels[:15]


# --------------------------------------------------------------------------------------
# Web / Reddit / Google News / Google Trends
# --------------------------------------------------------------------------------------
def fetch_web_signals(niche):
    signals, seen = [], set()
    q = urllib.parse.quote(niche)
    words = _tokens(niche)
    q_short = urllib.parse.quote(" ".join(words[:4]) or niche)

    # Reddit (often 403 from datacenter IPs - try a few hosts, never fail)
    reddit_ok = False
    for base in (URL_REDDIT, URL_OLD_REDDIT):
        if reddit_ok:
            break
        for sort_mode in ("top", "hot"):
            try:
                r = requests.get(
                    f"{base}/search.json?q={q_short}&sort={sort_mode}&t=week&limit=10",
                    headers={"User-Agent": BROWSER_UA}, timeout=12)
                if r.status_code != 200:
                    continue
                reddit_ok = True
                for child in (r.json().get("data") or {}).get("children", []):
                    d = child.get("data") or {}
                    title = (d.get("title") or "").strip()
                    if title and title not in seen:
                        seen.add(title)
                        signals.append({
                            "source": f"reddit/r/{d.get('subreddit', '')}",
                            "title": title[:180],
                            "score": int(d.get("score", 0) or 0),
                            "comments": int(d.get("num_comments", 0) or 0),
                            "url": f"{URL_REDDIT}{d.get('permalink', '')}",
                        })
            except Exception:
                pass
    if not reddit_ok:
        log("[Signals] Reddit blocked from this runner (HTTP 403) - skipped.")

    # Google News (last 7 days)
    for query in (q, q_short):
        try:
            r = requests.get(
                f"{URL_GOOGLE_NEWS}/rss/search?q={query}+when:7d&hl=en-US&gl=US&ceid=US:en",
                headers={"User-Agent": BROWSER_UA}, timeout=12)
            if r.status_code == 200:
                root = ET.fromstring(r.content)
                for item in root.findall(".//item")[:8]:
                    title = (item.findtext("title") or "").strip()
                    if title and title not in seen:
                        seen.add(title)
                        signals.append({"source": "google_news_7d", "title": title[:180], "score": 0,
                                        "url": (item.findtext("link") or "").strip()})
        except Exception:
            pass

    # Google Trends daily trending searches (general pulse - useful for topical hooks)
    try:
        r = requests.get(f"{URL_GOOGLE_TRENDS}/trending/rss?geo=US",
                         headers={"User-Agent": BROWSER_UA}, timeout=12)
        if r.status_code == 200:
            root = ET.fromstring(r.content)
            for item in root.findall(".//item")[:12]:
                title = (item.findtext("title") or "").strip()
                traffic = ""
                for ch in item:
                    if ch.tag.endswith("approx_traffic"):
                        traffic = (ch.text or "").strip()
                if title and title not in seen:
                    seen.add(title)
                    signals.append({"source": "google_trends_daily_US", "title": title[:120],
                                    "score": 0, "traffic": traffic})
    except Exception:
        pass

    signals.sort(key=lambda x: x.get("score", 0), reverse=True)
    return signals[:30]


# --------------------------------------------------------------------------------------
# Brain (Worker) memory + callback
# --------------------------------------------------------------------------------------
def fetch_brain_memory(worker_url):
    if not worker_url:
        return {}
    try:
        r = requests.get(f"{worker_url.rstrip('/')}/state", timeout=15)
        if r.status_code == 200:
            return r.json()
    except Exception as e:
        log(f"[Brain] Could not fetch /state: {str(e)[:100]}")
    return {}


def notify_brain_callback(worker_url, callback_secret, payload):
    if not worker_url:
        log("[Callback] PRAVAAH_WORKER_URL not set; skipping Brain callback.")
        return
    headers = {"Content-Type": "application/json"}
    if callback_secret:
        headers["X-Pravaah-Secret"] = callback_secret
    try:
        r = requests.post(f"{worker_url.rstrip('/')}/callback", headers=headers, json=payload, timeout=65)
        log(f"[Callback] Worker /callback status={r.status_code} body={r.text[:300]}")
    except Exception as e:
        log(f"[Callback] Failed: {str(e)[:160]}")


# --------------------------------------------------------------------------------------
# Robust Gemini client (self-contained)
# --------------------------------------------------------------------------------------
FALLBACK_MODELS = [
    "gemini-2.5-flash", "gemini-2.0-flash", "gemini-flash-latest", "gemini-2.5-flash-lite",
    "gemini-2.5-pro", "gemini-1.5-flash",
]
_BAD_MODEL_WORDS = (
    "embedding", "embed", "tts", "image", "imagen", "veo", "live", "audio", "aqa", "vision",
    "robotics", "computer-use", "native-audio", "learnlm", "gemma", "thinking-exp", "banana",
)


def _model_rank(name):
    """Lower = tried earlier. Stable flash first, then newer flash, lite, pro."""
    n = name.lower()
    m = re.search(r"gemini-(\d+(?:\.\d+)?)", n)
    ver = float(m.group(1)) if m else 0.0
    tier = 1
    if "lite" in n:
        tier = 2
    elif "pro" in n:
        tier = 3
    elif "flash" in n:
        tier = 0
    exp_pen = 1 if re.search(r"preview|exp|\d{2}-\d{2}", n) else 0
    # Prefer stable, then higher version
    return (tier, exp_pen, -ver, n)


class GeminiUnavailable(RuntimeError):
    pass


class RobustGemini:
    def __init__(self, deadline_ts):
        raw = ",".join([env_clean("GEMINI_API_KEYS"), env_clean("GEMINI_API_KEY")])
        keys = [k.strip().strip('"').strip("'") for k in re.split(r"[,;\s]+", raw)]
        self.keys = list(dict.fromkeys(k for k in keys if k and len(k) > 20))
        self.deadline = deadline_ts
        self.dead_keys = set()
        self.dead_pairs = set()       # (key_idx, model)
        self.no_search = set()        # models that rejected google_search tool
        self.cooldown = {}            # (key_idx, model) -> ts until which skip
        self.models_by_key = {}
        self.errors = []
        if not self.keys:
            raise GeminiUnavailable("No Gemini API key found. Set GEMINI_API_KEYS (comma separated) or GEMINI_API_KEY secret.")
        log(f"[Gemini] {len(self.keys)} API key(s) loaded")
        self._discover()

    def _hdr(self, i):
        return {"x-goog-api-key": self.keys[i], "Content-Type": "application/json"}

    def _note(self, msg):
        self.errors.append(msg)
        log(f"[Gemini] {msg}")

    def _discover(self):
        override = [m.strip() for m in env_clean("GEMINI_MODELS").split(",") if m.strip()]
        for i in range(len(self.keys)):
            models = []
            try:
                r = requests.get(f"{URL_GEMINI}/models", headers=self._hdr(i), params={"pageSize": 200}, timeout=20)
                if r.status_code == 200:
                    for m in r.json().get("models", []):
                        nm = m.get("name", "").replace("models/", "")
                        if "generateContent" not in (m.get("supportedGenerationMethods") or []):
                            continue
                        if not nm.startswith("gemini") or any(b in nm.lower() for b in _BAD_MODEL_WORDS):
                            continue
                        models.append(nm)
                    models = sorted(set(models), key=_model_rank)
                elif r.status_code in (401, 403):
                    msg = ""
                    try:
                        msg = (r.json().get("error") or {}).get("message", "")[:120]
                    except Exception:
                        pass
                    self.dead_keys.add(i)
                    self._note(f"key#{i + 1} rejected (HTTP {r.status_code}): {msg} -> skipping key "
                               "(wrong key, key restricted, or Generative Language API disabled on its project)")
                    continue
                else:
                    self._note(f"key#{i + 1} model list HTTP {r.status_code}; using fallback model list")
            except Exception as e:
                self._note(f"key#{i + 1} model list error {str(e)[:80]}; using fallback model list")
            if override:
                models = override
            elif not models:
                models = list(FALLBACK_MODELS)
            self.models_by_key[i] = models[:12]
            log(f"[Gemini] key#{i + 1} usable models: {self.models_by_key[i][:8]}")
        if len(self.dead_keys) == len(self.keys):
            raise GeminiUnavailable("All Gemini API keys were rejected (401/403). Create a NEW key in Google AI Studio "
                                    "(a key from a project where Generative Language API is enabled) and update GEMINI_API_KEYS.")

    @staticmethod
    def _retry_delay(resp):
        try:
            for d in (resp.json().get("error") or {}).get("details", []):
                rd = d.get("retryDelay")
                if rd:
                    return float(str(rd).rstrip("s"))
        except Exception:
            pass
        m = re.search(r"retry in ([\d\.]+)s", resp.text or "", re.I)
        return float(m.group(1)) if m else None

    def _post(self, i, model, body, timeout):
        return requests.post(f"{URL_GEMINI}/models/{model}:generateContent",
                             headers=self._hdr(i), json=body, timeout=timeout)

    @staticmethod
    def _text(resp_json):
        cands = resp_json.get("candidates") or []
        if not cands:
            return ""
        parts = (cands[0].get("content") or {}).get("parts") or []
        return "".join(p.get("text", "") for p in parts if isinstance(p, dict) and not p.get("thought"))

    def generate_json(self, prompt, use_search=True, temperature=0.8, timeout=150, validate=None):
        """Phase 1: grounded (search) ; Phase 2: plain. Returns parsed dict."""
        phases = [True, False] if use_search else [False]
        for phase_search in phases:
            if phase_search:
                log("[Gemini] Phase 1: Google-Search-grounded generation")
            else:
                log("[Gemini] Phase 2: plain generation (no search grounding)" if use_search else "[Gemini] Plain generation")
            result = self._run_phase(prompt, phase_search, temperature, timeout, validate)
            if result is not None:
                return result
        raise GeminiUnavailable("Gemini failed on every usable key/model. Last errors: " + " | ".join(self.errors[-6:]))

    def _run_phase(self, prompt, search, temperature, timeout, validate):
        pass_no = 0
        while time.time() < self.deadline:
            pass_no += 1
            tried_any = False
            soonest_cooldown = None
            for i in range(len(self.keys)):
                if i in self.dead_keys:
                    continue
                for model in self.models_by_key.get(i, []):
                    if time.time() >= self.deadline:
                        return None
                    if (i, model) in self.dead_pairs or (search and model in self.no_search):
                        continue
                    cd = self.cooldown.get((i, model), 0)
                    if cd > time.time():
                        soonest_cooldown = cd if soonest_cooldown is None else min(soonest_cooldown, cd)
                        continue
                    tried_any = True
                    out = self._attempt(i, model, prompt, search, temperature, timeout, validate)
                    if out is not None:
                        return out
                    if i in self.dead_keys:
                        break
            if not tried_any:
                if soonest_cooldown and soonest_cooldown - time.time() < 45 and pass_no < 6:
                    wait = max(1.0, soonest_cooldown - time.time()) + 0.5
                    log(f"[Gemini] All models rate-limited; waiting {wait:.0f}s for quota window...")
                    time.sleep(min(wait, 45))
                    continue
                return None
            if pass_no >= 3:
                return None
        return None

    def _attempt(self, i, model, prompt, search, temperature, timeout, validate):
        body = {
            "contents": [{"role": "user", "parts": [{"text": prompt}]}],
            "generationConfig": {"temperature": temperature, "maxOutputTokens": 32768},
        }
        if search:
            body["tools"] = [{"google_search": {}}]
        else:
            body["generationConfig"]["responseMimeType"] = "application/json"
        label = f"{model} (key#{i + 1}{', search' if search else ''})"
        try:
            remaining = max(20, min(timeout, self.deadline - time.time()))
            r = self._post(i, model, body, remaining)
        except requests.exceptions.Timeout:
            self._note(f"{label} timed out")
            return None
        except Exception as e:
            self._note(f"{label} network error {redact(e, self.keys)[:80]}")
            return None

        sc = r.status_code
        if sc == 200:
            try:
                text = self._text(r.json())
            except Exception:
                text = ""
            data = extract_json(text)
            if isinstance(data, dict) and (validate is None or validate(data)):
                log(f"[Gemini] OK via {label}")
                return data
            self._note(f"{label} returned unusable/invalid JSON; trying next")
            self.cooldown[(i, model)] = time.time() + 2
            return None
        if sc == 429:
            delay = self._retry_delay(r)
            low = (r.text or "").lower()
            if "perday" in low or "per day" in low or (delay is not None and delay > 120):
                self.dead_pairs.add((i, model))
                self._note(f"{label} daily quota exhausted -> skipping")
            else:
                self.cooldown[(i, model)] = time.time() + (delay if delay else 20)
                self._note(f"{label} 429 rate limit (retry in ~{delay or 20:.0f}s)")
            return None
        if sc in (401, 403):
            self.dead_keys.add(i)
            self._note(f"key#{i + 1} unauthorized ({sc}) -> skipping key")
            return None
        if sc == 404:
            self.dead_pairs.add((i, model))
            self._note(f"{label} HTTP 404 (model not available to this key) -> skipping")
            return None
        if sc == 400:
            low = (r.text or "").lower()
            if search and ("search" in low or "tool" in low):
                self.no_search.add(model)
                self._note(f"{label} does not support search grounding -> skipping in grounded phase")
            else:
                self.dead_pairs.add((i, model))
                self._note(f"{label} HTTP 400: {redact(r.text, self.keys)[:140]}")
            return None
        self.cooldown[(i, model)] = time.time() + 5
        self._note(f"{label} HTTP {sc}: {redact(r.text, self.keys)[:100]}")
        return None


def extract_json(text):
    """Parse JSON from model text (handles code fences, preamble, trailing commas, truncation)."""
    if not text:
        return None
    t = text.strip()
    t = re.sub(r"^```(?:json)?\s*|\s*```$", "", t, flags=re.I | re.M).strip()
    candidates = [t]
    s, e = t.find("{"), t.rfind("}")
    if s != -1 and e > s:
        candidates.append(t[s:e + 1])
    for c in candidates:
        for fixer in (lambda x: x, lambda x: re.sub(r",\s*([}\]])", r"\1", x)):
            try:
                return json.loads(fixer(c))
            except Exception:
                continue
    # truncated output: close open brackets
    if s != -1:
        frag = t[s:]
        stack, in_str, esc = [], False, False
        for ch in frag:
            if in_str:
                if esc:
                    esc = False
                elif ch == "\\":
                    esc = True
                elif ch == '"':
                    in_str = False
            elif ch == '"':
                in_str = True
            elif ch in "{[":
                stack.append("}" if ch == "{" else "]")
            elif ch in "}]" and stack:
                stack.pop()
        fixed = frag + ('"' if in_str else "")
        fixed = re.sub(r",\s*$", "", fixed) + "".join(reversed(stack))
        try:
            return json.loads(re.sub(r",\s*([}\]])", r"\1", fixed))
        except Exception:
            pass
    return None


def valid_analysis(d):
    cp = d.get("content_prompts")
    if not isinstance(cp, list) or not cp:
        return False
    return all(isinstance(p, dict) and p.get("concept_title") and p.get("visual_spec") for p in cp)


# --------------------------------------------------------------------------------------
# Reporting
# --------------------------------------------------------------------------------------
def fmt_num(n):
    n = int(n or 0)
    for div, suf in ((1e9, "B"), (1e6, "M"), (1e3, "K")):
        if n >= div:
            return f"{n / div:.1f}{suf}"
    return str(n)


def print_signal_report(yt, ig, web, auto):
    log("\n================ LIVE TREND SIGNALS ================")
    log(f"--- YouTube Shorts (top {min(8, len(yt))} by views/hour) ---")
    for v in yt[:8]:
        log(f"  {fmt_num(v.get('views')):>6} views | {fmt_num(v.get('views_per_hour')):>6}/h | {v.get('title', '')[:80]} | {v.get('url')}")
    log(f"--- Instagram ({len(ig)}) ---")
    for v in ig[:6]:
        log(f"  {v.get('likes')} likes | {v.get('hashtag')} | {v.get('caption', '')[:80]} | {v.get('permalink')}")
    log(f"--- Search autocomplete ({len(auto)}) ---")
    log("  " + " | ".join(a["query"] for a in auto[:14]))
    log(f"--- Web / News / Trends ({len(web)}) ---")
    for w in web[:8]:
        log(f"  [{w.get('source')}] {w.get('title', '')[:100]}")
    log("====================================================\n")


def write_output(obj):
    with open(OUTPUT_FILE, "w", encoding="utf-8") as f:
        json.dump(obj, f, indent=2, ensure_ascii=False)


def main():
    parser = argparse.ArgumentParser(description="Pravaah Dynamic Trend Analyzer & Content Blueprint Generator")
    parser.add_argument("--channel-pair", default=os.getenv("INPUT_CHANNEL_PAIR", "pair1") or "pair1")
    parser.add_argument("--niche", default=os.getenv("INPUT_NICHE", "oddly satisfying physics and musical loop animations")
                        or "oddly satisfying physics and musical loop animations")
    parser.add_argument(
        "--instructions",
        default=os.getenv("INPUT_INSTRUCTIONS", "") or
        "Find top viral short-form patterns right now and generate self-contained 15-18s 720p loop blueprints.",
    )
    parser.add_argument("--count", type=int, default=int(os.getenv("INPUT_COUNT", "3") or "3"))
    args = parser.parse_args()

    count = max(1, min(6, args.count))
    worker_url = clean_url(env_clean("PRAVAAH_WORKER_URL"))
    callback_secret = env_clean("PRAVAAH_CALLBACK_SECRET")

    log(f"[TrendAnalyzer] Pair={args.channel_pair} | Niche='{args.niche}' | Count={count}")

    yt_queries, hashtags = derive_search_terms(args.niche, args.instructions)
    log(f"[TrendAnalyzer] Derived YT queries={yt_queries} | IG hashtags={hashtags[:4]}")

    with ThreadPoolExecutor(max_workers=5) as ex:
        fut_yt = ex.submit(fetch_youtube_trends, yt_queries)
        fut_ig = ex.submit(fetch_instagram_trends, hashtags)
        fut_web = ex.submit(fetch_web_signals, args.niche)
        fut_auto = ex.submit(fetch_autocomplete, args.niche, yt_queries)
        fut_mem = ex.submit(fetch_brain_memory, worker_url)

        def safe(f, default):
            try:
                return f.result()
            except Exception as e:
                log(f"[Signals] a source failed: {str(e)[:120]}")
                return default

        yt_trends = safe(fut_yt, [])
        ig_trends = safe(fut_ig, [])
        web_trends = safe(fut_web, [])
        autocomplete = safe(fut_auto, [])
        brain_state = safe(fut_mem, {}) or {}

    log(f"[Signals] Gathered yt={len(yt_trends)}, ig={len(ig_trends)}, web={len(web_trends)}, autocomplete={len(autocomplete)}")
    print_signal_report(yt_trends, ig_trends, web_trends, autocomplete)

    signals_blob = {
        "youtube_shorts": yt_trends,
        "instagram_reels": ig_trends,
        "web_news_trends": web_trends,
        "search_autocomplete": autocomplete,
    }
    signal_counts = {
        "youtube": len(yt_trends), "instagram": len(ig_trends),
        "web": len(web_trends), "autocomplete": len(autocomplete),
    }

    # Always save the signals first, so the artifact is useful even if Gemini fails.
    write_output({
        "status": "signals_only",
        "channel_pair": args.channel_pair, "niche": args.niche,
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "signal_counts": signal_counts, "signals": signals_blob, "content_prompts": [],
    })

    previous_prompts = (brain_state.get("prompt_queues") or {}).get(args.channel_pair, [])
    recent_titles = [p.get("concept_title", "") for p in previous_prompts[-25:] if isinstance(p, dict)]
    pair_insights = ((brain_state.get("latest_insights") or {}).get(args.channel_pair) or {})
    strategic_learnings = pair_insights.get("strategic_analysis") or {}

    ig_note = ""
    if not ig_trends:
        ig_note = ("\nNOTE: Direct Instagram API data is unavailable this run. Use Google Search to research what Instagram Reels "
                   "are trending RIGHT NOW in this niche (top Reels formats, audio trends, hooks) and treat that as the IG signal.\n")
    if not yt_trends:
        ig_note += ("NOTE: Direct YouTube data is unavailable this run. Use Google Search to find currently viral YouTube Shorts "
                    "in this niche.\n")

    prompt = f"""
You are Pravaah's Principal Viral Content Strategist & Technical Visual/Acoustic Blueprint Architect.
DATE (UTC): {datetime.now(timezone.utc):%Y-%m-%d %H:%M}
TARGET CHANNEL PAIR: {args.channel_pair}
TARGET NICHE: {args.niche}
BRAIN INSTRUCTIONS: {args.instructions}
{ig_note}
OUR OWN CHANNEL'S LATEST INSIGHT ANALYZER STRATEGIC FINDINGS (APPLY THESE STRICTLY):
{json.dumps(strategic_learnings, ensure_ascii=False)[:3000]}

REAL-TIME VIRAL YOUTUBE SHORTS (RANKED BY VIEWS/HOUR VELOCITY):
{json.dumps(yt_trends[:12], ensure_ascii=False)[:3500]}

REAL-TIME VIRAL INSTAGRAM REELS (TOP & RECENT HASHTAG MEDIA):
{json.dumps(ig_trends[:10], ensure_ascii=False)[:2500]}

WHAT PEOPLE ARE SEARCHING RIGHT NOW (YouTube/Google autocomplete):
{json.dumps([a["query"] for a in autocomplete], ensure_ascii=False)[:1200]}

REAL-TIME WEB / REDDIT / NEWS / GOOGLE TRENDS SIGNALS (LAST 7 DAYS):
{json.dumps(web_trends[:20], ensure_ascii=False)[:2200]}

BRAIN CONSCIOUSNESS CONTEXT:
{str(brain_state.get("consciousness", ""))[:1200]}

RECENTLY GENERATED CONCEPTS (NEVER REPEAT):
{json.dumps(recent_titles, ensure_ascii=False)}

TASK:
1. Use Google Search (if available) + the real-time signals + our own channel's insight findings to identify the highest-retention visual mechanics, hook patterns, and ASMR/musical triggers right now in "{args.niche}".
2. Generate exactly {count} ultra-detailed, bespoke 720x1280 vertical procedural loop blueprints (15-18 seconds each).
3. CRITICAL: Another AI engineer (`video_generator.py`) will write custom Python/NumPy/SciPy/Pillow rendering + stereo DSP audio code directly from each blueprint you write here. Therefore, make `visual_spec` and `audio_spec` extraordinarily specific, mathematical, richly layered (foreground subjects, depth/parallax background, specular highlights, motion trails, collision/morph climax at u=0.5, and exact mathematical return to u=0.0 at u=1.0).

Return ONLY one valid JSON object (no markdown fences, no commentary) matching this exact schema:
{{
  "channel_pair": "{args.channel_pair}",
  "niche": "{args.niche}",
  "trend_summary": "3-4 crisp sentences summarizing what is going viral right now and how our channel learnings shaped these blueprints",
  "winning_patterns": {{
    "hooks": ["top hook patterns observed"],
    "visual_mechanics": ["top visual styles/mechanics"],
    "audio_triggers": ["top sound/music/ASMR triggers"],
    "optimal_duration_sec": 16
  }},
  "trending_now": {{
    "youtube": ["3-6 specific trending Shorts formats/titles/creators right now"],
    "instagram": ["3-6 specific trending Reels formats/audio/hooks right now"],
    "google_web": ["3-6 specific trending searches/topics/news relevant to the niche"]
  }},
  "content_prompts": [
    {{
      "prompt_id": "unique-kebab-case-id",
      "concept_title": "Specific catchy title",
      "production_mode": "procedural_loop",
      "duration_sec": 16,
      "resolution": "720x1280",
      "on_screen_hook": "2-5 POWERFUL WORDS",
      "bottom_tag": "subtle 1-3 word tag or empty string",
      "visual_spec": {{
        "scene_concept": "Detailed 3-4 sentence visual description of the 3D/2D physics world, materials, lighting, and payoff",
        "physics_and_math_model": "Exact mathematical rules: object counts, trajectories, collision geometry, harmonic ratios, easing curves, and how u in [0, 1) guarantees frame N matches frame 0",
        "lighting_and_shaders": "Background gradient colors, volumetric glow, specular highlights, motion trails, depth shadows, surface sheen",
        "camera_choreography": "Subtle breathing zoom, parallax drift, or rotational framing across u in [0, 1)",
        "background_style": "dark_obsidian_neon or luminous_pastel_glass or custom hex description",
        "color_palette": ["#bg_top", "#bg_bot", "#primary", "#secondary", "#accent"],
        "loop_closure": "Exact mathematical and visual mechanism closing the loop seamlessly in the final 1.5s"
      }},
      "audio_spec": {{
        "style": "harmonic_marimba_chimes or tactile_glass_asmr or sub_bass_kinetic_pulse or custom description",
        "scale_or_bpm": "Exact musical scale frequencies / tempo / stereo spatial panning rule",
        "sync_rule": "Exact visual event timestamps/triggers mapped to pitch, velocity, and stereo pan"
      }},
      "caption": "Engaging IG Reels + YT Shorts caption with natural comment trigger (no #Shorts in caption)",
      "hashtags": ["#tag1", "#tag2", "#tag3", "#tag4", "#tag5", "#tag6"],
      "trend_reference": "Which real-time YT/IG/web signal or channel insight inspired this"
    }}
  ]
}}
"""

    # Overall budget: stay well inside the workflow timeout (default 14 min).
    budget = float(env_clean("TREND_BUDGET_SECONDS", "720") or 720)
    deadline = START_TS + budget

    try:
        engine = RobustGemini(deadline)
        analysis = engine.generate_json(prompt, use_search=True, temperature=0.8, timeout=150, validate=valid_analysis)
    except GeminiUnavailable as e:
        log(f"\n[TrendAnalyzer] FAILED to generate blueprints: {e}")
        log("[TrendAnalyzer] Live signals were still saved to trend_analysis_output.json (status=signals_only).")
        sys.exit(1)

    analysis["channel_pair"] = analysis.get("channel_pair") or args.channel_pair
    analysis["niche"] = analysis.get("niche") or args.niche
    analysis["status"] = "ok"
    analysis["generated_at_utc"] = datetime.now(timezone.utc).isoformat()
    analysis["signal_counts"] = signal_counts
    analysis["signals"] = signals_blob
    write_output(analysis)

    log(f"[TrendAnalyzer] Generated {len(analysis.get('content_prompts', []))} detailed blueprints.")
    log(f"[TrendAnalyzer] Summary: {str(analysis.get('trend_summary', ''))[:600]}")
    tn = analysis.get("trending_now") or {}
    for k in ("youtube", "instagram", "google_web"):
        for line in (tn.get(k) or [])[:6]:
            log(f"  [{k}] {str(line)[:160]}")

    # The Brain callback gets the analysis without the bulky raw signals.
    cb_data = {k: v for k, v in analysis.items() if k != "signals"}
    notify_brain_callback(
        worker_url, callback_secret,
        {"hand": "trend_analyzer", "channel_pair": args.channel_pair, "niche": args.niche, "data": cb_data},
    )


if __name__ == "__main__":
    main()
