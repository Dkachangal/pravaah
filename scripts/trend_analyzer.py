#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Pravaah Hand #1: Dynamic Insta + YT + Web Trend Analyzer & Content Prompt Generator
- Zero hardcoded niches or prompts: driven entirely by Brain inputs (--channel-pair, --niche, --instructions)
- Gathers live signals from YouTube Data API v3, Instagram Graph API top_media, Reddit, and Google News RSS
- Uses GeminiEngine to synthesize viral Content Prompts and pushes results back to Cloudflare Worker /callback
"""
import os
import re
import sys
import json
import time
import base64
import argparse
import urllib.parse
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from concurrent.futures import ThreadPoolExecutor

import requests
from scripts.gemini_engine import GeminiEngine, rotated, redact

USER_AGENT = "Mozilla/5.0 (compatible; PravaahTrendAnalyzer/1.0)"
try:
    from scripts.gemini_engine import GeminiEngine, rotated, redact
except ModuleNotFoundError:
    from gemini_engine import GeminiEngine, rotated, redact

def env_clean(name, default=""):
    return os.getenv(name, default).strip().strip('"').strip("'")


def derive_search_terms(niche, instructions):
    """Derives clean YouTube queries and Instagram hashtags dynamically from Brain inputs."""
    raw = f"{niche} {instructions}".lower()
    cleaned = re.sub(r"[^a-z0-9\s]", " ", raw)
    stop = {
        "the", "and", "for", "with", "that", "this", "from", "into", "videos", "video",
        "reels", "shorts", "viral", "trending", "latest", "find", "create", "make",
        "channel", "pair", "insta", "instagram", "youtube", "around", "seconds", "720p",
    }
    words = [w for w in cleaned.split() if len(w) > 2 and w not in stop]
    unique_words = list(dict.fromkeys(words))

    base_niche = re.sub(r"\s+", " ", re.sub(r"[^a-zA-Z0-9\s]", " ", niche)).strip()
    yt_queries = [
        f"{base_niche} shorts",
        f"{base_niche} viral",
    ]
    if len(unique_words) >= 2:
        yt_queries.append(" ".join(unique_words[:3]) + " shorts")
    yt_queries = list(dict.fromkeys(q.strip() for q in yt_queries if q.strip()))[:3]

    # Build valid alphanumeric Instagram hashtags from the niche words
    niche_tokens = [w for w in re.sub(r"[^a-z0-9\s]", " ", niche.lower()).split() if len(w) > 2 and w not in stop]
    hashtags = []
    if len(niche_tokens) >= 2:
        hashtags.append("".join(niche_tokens[:2]))
    for w in niche_tokens + unique_words:
        if w not in hashtags and len(w) >= 3:
            hashtags.append(w)
    if not hashtags:
        hashtags = ["trending", "viral"]

    return yt_queries, hashtags[:8]


def yt_access_token():
    raw_tok = env_clean("YT_TOKEN_JSON")
    raw_sec = env_clean("YT_CLIENT_SECRETS_JSON")
    if not raw_tok:
        return None
    for dec in (lambda x: x, lambda x: base64.b64decode(x).decode("utf-8")):
        try:
            tok = json.loads(dec(raw_tok))
            break
        except Exception:
            tok = {}
    sec = {}
    if raw_sec:
        for dec in (lambda x: x, lambda x: base64.b64decode(x).decode("utf-8")):
            try:
                sec = json.loads(dec(raw_sec))
                break
            except Exception:
                sec = {}
    client = sec.get("installed") or sec.get("web") or sec
    cid = tok.get("client_id") or client.get("client_id")
    csec = tok.get("client_secret") or client.get("client_secret")
    rtok = tok.get("refresh_token")
    if not (cid and csec and rtok):
        return None
    r = requests.post(
        "[https://oauth2.googleapis.com/token](https://oauth2.googleapis.com/token)",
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
    return None


def fetch_youtube_trends(yt_queries, api_keys):
    items, seen = [], set()
    oauth_tok = yt_access_token()
    api_key = api_keys[0] if api_keys else ""
    if not oauth_tok and not api_key:
        print("[Signals] YouTube skipped (no YT_TOKEN_JSON or GEMINI_API_KEYS).", flush=True)
        return []

    since = (datetime.now(timezone.utc) - timedelta(days=14)).strftime("%Y-%m-%dT%H:%M:%SZ")

    def yt_get(endpoint, params):
        headers = {"User-Agent": USER_AGENT}
        q = dict(params)
        if oauth_tok:
            headers["Authorization"] = f"Bearer {oauth_tok}"
        else:
            q["key"] = api_key
        r = requests.get(f"[https://www.googleapis.com/youtube/v3/](https://www.googleapis.com/youtube/v3/){endpoint}", headers=headers, params=q, timeout=15)
        return r.json() if r.status_code == 200 else None

    video_ids = []
    meta_map = {}
    for query in yt_queries:
        data = yt_get(
            "search",
            {
                "part": "snippet",
                "type": "video",
                "videoDuration": "short",
                "order": "viewCount",
                "publishedAfter": since,
                "q": query,
                "maxResults": 10,
            },
        )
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

    # Hydrate real view/like counts via videos.list
    if video_ids:
        vdata = yt_get("videos", {"part": "statistics,contentDetails", "id": ",".join(video_ids[:25])})
        for v in (vdata or {}).get("items", []):
            vid = v.get("id")
            if vid in meta_map:
                stats = v.get("statistics") or {}
                meta_map[vid]["views"] = int(stats.get("viewCount", 0) or 0)
                meta_map[vid]["likes"] = int(stats.get("likeCount", 0) or 0)
                meta_map[vid]["duration"] = (v.get("contentDetails") or {}).get("duration", "")

    for vid, info in meta_map.items():
        items.append({
            "platform": "youtube",
            "id": vid,
            "title": info.get("title", ""),
            "channel": info.get("channel", ""),
            "views": info.get("views", 0),
            "likes": info.get("likes", 0),
            "duration": info.get("duration", ""),
            "url": f"[https://www.youtube.com/shorts/](https://www.youtube.com/shorts/){vid}",
            "matched_query": info.get("query", ""),
        })

    items.sort(key=lambda x: x.get("views", 0), reverse=True)
    return items[:15]


def fetch_instagram_trends(hashtags):
    ig_user_id = env_clean("IG_USER_ID")
    ig_token = env_clean("IG_ACCESS_TOKEN")
    ig_ver = env_clean("IG_API_VERSION", "v24.0")
    ig_host = env_clean("IG_GRAPH_HOST", "graph.facebook.com")
    if not (ig_user_id and ig_token):
        print("[Signals] Instagram skipped (no IG_USER_ID / IG_ACCESS_TOKEN).", flush=True)
        return []

    root = f"https://{ig_host}/{ig_ver}"
    reels, seen = [], set()

    # Rotate max 3 hashtags per run to stay well within Meta's 30 unique hashtags / 7 days cap
    for tag in rotated(hashtags)[:3]:
        try:
            sr = requests.get(
                f"{root}/ig_hashtag_search",
                params={"user_id": ig_user_id, "q": tag, "access_token": ig_token},
                timeout=12,
            )
            if sr.status_code != 200:
                continue
            hid = ((sr.json().get("data") or [{}])[0]).get("id")
            if not hid:
                continue

            mr = requests.get(
                f"{root}/{hid}/top_media",
                params={
                    "user_id": ig_user_id,
                    "fields": "id,caption,media_type,like_count,comments_count,permalink",
                    "limit": 12,
                    "access_token": ig_token,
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
                reels.append({
                    "platform": "instagram",
                    "id": pid,
                    "caption": cap,
                    "hashtag": f"#{tag}",
                    "media_type": post.get("media_type", ""),
                    "likes": likes,
                    "comments": comments,
                    "engagement": likes + comments * 3,
                    "permalink": post.get("permalink", ""),
                })
        except Exception as e:
            print(f"[Signals] IG #{tag} skipped: {redact(e, [ig_token])[:100]}", flush=True)

    reels.sort(key=lambda x: x.get("engagement", 0), reverse=True)
    return reels[:12]


def fetch_web_signals(niche):
    signals = []
    q = urllib.parse.quote(niche)
    # 1. Reddit viral posts in niche
    try:
        r = requests.get(
            f"[https://www.reddit.com/search.json?q=](https://www.reddit.com/search.json?q=){q}&sort=top&t=week&limit=10",
            headers={"User-Agent": USER_AGENT},
            timeout=12,
        )
        if r.status_code == 200:
            for child in (r.json().get("data") or {}).get("children", []):
                d = child.get("data") or {}
                if d.get("title"):
                    signals.append({
                        "source": f"reddit/r/{d.get('subreddit', '')}",
                        "title": d["title"][:180],
                        "score": d.get("score", 0),
                        "url": f"[https://reddit.com](https://reddit.com){d.get('permalink', '')}",
                    })
    except Exception:
        pass

    # 2. Google News RSS for niche
    try:
        r = requests.get(
            f"[https://news.google.com/rss/search?q=](https://news.google.com/rss/search?q=){q}&hl=en-US&gl=US&ceid=US:en",
            headers={"User-Agent": USER_AGENT},
            timeout=12,
        )
        if r.status_code == 200:
            root = ET.fromstring(r.content)
            for item in root.findall(".//item")[:8]:
                title = (item.findtext("title") or "").strip()
                if title:
                    signals.append({
                        "source": "google_news",
                        "title": title[:180],
                        "score": 0,
                        "url": (item.findtext("link") or "").strip(),
                    })
    except Exception:
        pass

    return signals[:15]


def fetch_brain_memory(worker_url):
    if not worker_url:
        return {}
    try:
        r = requests.get(f"{worker_url.rstrip('/')}/state", timeout=15)
        if r.status_code == 200:
            return r.json()
    except Exception as e:
        print(f"[Brain] Could not fetch /state: {e}", flush=True)
    return {}


def notify_brain_callback(worker_url, callback_secret, payload):
    if not worker_url:
        print("[Callback] PRAVAAH_WORKER_URL not set; skipping Brain callback.", flush=True)
        return
    headers = {"Content-Type": "application/json"}
    if callback_secret:
        headers["X-Pravaah-Secret"] = callback_secret
    r = requests.post(f"{worker_url.rstrip('/')}/callback", headers=headers, json=payload, timeout=25)
    print(f"[Callback] Worker /callback status={r.status_code} body={r.text[:300]}", flush=True)


def main():
    parser = argparse.ArgumentParser(description="Pravaah Dynamic Trend Analyzer & Content Prompt Generator")
    parser.add_argument("--channel-pair", default=os.getenv("INPUT_CHANNEL_PAIR", "pair1"))
    parser.add_argument("--niche", default=os.getenv("INPUT_NICHE", "oddly satisfying physics and musical loop animations"))
    parser.add_argument("--instructions", default=os.getenv("INPUT_INSTRUCTIONS", "Find top viral short-form patterns and generate self-contained 15-20s 720p loop prompts."))
    parser.add_argument("--count", type=int, default=int(os.getenv("INPUT_COUNT", "3") or "3"))
    args = parser.parse_args()

    count = max(1, min(6, args.count))
    worker_url = env_clean("PRAVAAH_WORKER_URL")
    callback_secret = env_clean("PRAVAAH_CALLBACK_SECRET")

    print(f"[TrendAnalyzer] Pair={args.channel_pair} | Niche='{args.niche}' | Count={count}", flush=True)

    engine = GeminiEngine()
    yt_queries, hashtags = derive_search_terms(args.niche, args.instructions)
    print(f"[TrendAnalyzer] Derived YT queries={yt_queries} | IG hashtags={hashtags[:3]}", flush=True)

    with ThreadPoolExecutor(max_workers=4) as ex:
        fut_yt = ex.submit(fetch_youtube_trends, yt_queries, engine.api_keys)
        fut_ig = ex.submit(fetch_instagram_trends, hashtags)
        fut_web = ex.submit(fetch_web_signals, args.niche)
        fut_mem = ex.submit(fetch_brain_memory, worker_url)

        yt_trends = fut_yt.result()
        ig_trends = fut_ig.result()
        web_trends = fut_web.result()
        brain_state = fut_mem.result()

    print(
        f"[Signals] Gathered yt={len(yt_trends)}, ig={len(ig_trends)}, web={len(web_trends)}",
        flush=True,
    )

    previous_prompts = (brain_state.get("prompt_queues") or {}).get(args.channel_pair, [])
    recent_titles = [p.get("concept_title", "") for p in previous_prompts[-15:] if isinstance(p, dict)]

    prompt = f"""
You are Pravaah's Insta + YT Trend Analyzer & Content Prompt Generator.
DATE (UTC): {datetime.now(timezone.utc):%Y-%m-%d %H:%M}
TARGET CHANNEL PAIR: {args.channel_pair}
TARGET NICHE: {args.niche}
BRAIN INSTRUCTIONS: {args.instructions}

LIVE YOUTUBE SHORTS / VIDEOS DATA:
{json.dumps(yt_trends, ensure_ascii=False)[:4000]}

LIVE INSTAGRAM TOP MEDIA DATA:
{json.dumps(ig_trends, ensure_ascii=False)[:3500]}

LIVE WEB / REDDIT / NEWS SIGNALS:
{json.dumps(web_trends, ensure_ascii=False)[:2500]}

BRAIN CONSCIOUSNESS CONTEXT:
{str(brain_state.get("consciousness", ""))[:1500]}

RECENTLY GENERATED CONCEPTS (DO NOT REPEAT):
{json.dumps(recent_titles, ensure_ascii=False)}

TASK:
1. Analyze what hooks, visual structures, pacing, and audio triggers are winning right now in "{args.niche}" across YouTube Shorts and Instagram Reels.
2. Generate exactly {count} distinct, high-retention Content Prompts tailored to "{args.niche}" and the Brain's instructions.
3. For procedural/satisfaction niches, make each prompt self-contained for a 720x1280 vertical loop (14-22 seconds) with exact visual geometry/physics rules, color palette, synchronized ASMR/musical audio synthesis cues, and a short scroll-stopping on-screen hook (2-5 words). For narrated/footage niches, specify clear scene beats and search queries.

Return ONLY valid JSON matching this schema:
{{
  "channel_pair": "{args.channel_pair}",
  "niche": "{args.niche}",
  "trend_summary": "3-4 crisp sentences summarizing what is winning right now and why",
  "winning_patterns": {{
    "hooks": ["top hook patterns observed"],
    "visual_mechanics": ["top visual styles/mechanics"],
    "audio_triggers": ["top sound/music/ASMR triggers"],
    "optimal_duration_sec": 18
  }},
  "content_prompts": [
    {{
      "prompt_id": "unique-kebab-case-id",
      "concept_title": "Specific catchy title",
      "production_mode": "procedural_loop or narrated_visual",
      "duration_sec": 18,
      "resolution": "720x1280",
      "on_screen_hook": "2-5 POWERFUL WORDS",
      "bottom_tag": "subtle 1-3 word tag or empty string",
      "visual_spec": {{
        "mechanic": "detailed physics/animation/scene breakdown",
        "background_style": "dark_neon or pastel_mirror or custom description",
        "color_palette": ["#hex1", "#hex2", "#hex3"],
        "loop_closure": "how the final 1.5s connects seamlessly back to frame 1"
      }},
      "audio_spec": {{
        "style": "harmonic_plinko_chimes or asmr_click_ripple or custom description",
        "scale_or_bpm": "musical scale / tempo / event-triggered sound mapping",
        "sync_rule": "exact visual-to-sound trigger rule"
      }},
      "caption": "Engaging IG Reels + YT Shorts caption with comment trigger",
      "hashtags": ["#tag1", "#tag2", "#tag3", "#tag4", "#tag5"],
      "trend_reference": "Which signal/pattern inspired this"
    }}
  ]
}}
"""

    analysis = engine.generate_json(prompt, timeout=140)
    analysis["generated_at_utc"] = datetime.now(timezone.utc).isoformat()
    analysis["signal_counts"] = {
        "youtube": len(yt_trends),
        "instagram": len(ig_trends),
        "web": len(web_trends),
    }

    with open("trend_analysis_output.json", "w", encoding="utf-8") as f:
        json.dump(analysis, f, indent=2, ensure_ascii=False)

    print(f"[TrendAnalyzer] Generated {len(analysis.get('content_prompts', []))} prompts.", flush=True)

    notify_brain_callback(
        worker_url,
        callback_secret,
        {
            "hand": "trend_analyzer",
            "channel_pair": args.channel_pair,
            "niche": args.niche,
            "data": analysis,
        },
    )


if __name__ == "__main__":
    main()