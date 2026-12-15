#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Pravaah Hand #1: Real-Time Insta + YT + Web Trend Analyzer & Detailed Blueprint Generator
- Uses YOUTUBE_API_KEY first for public search.list (avoids upload-only OAuth 403s)
- Uses Gemini Google Search grounding + live signals + latest Insight Analyzer learnings
- Generates richly detailed physics, lighting, camera, loop-closure & stereo acoustic blueprints
"""
import os
import re
import sys
import json
import base64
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


URL_GEMINI = host("generativelanguage", "googleapis", "com")
URL_GOOGLE_API = host("www", "googleapis", "com")
URL_GOOGLE_OAUTH = host("oauth2", "googleapis", "com")
URL_YOUTUBE = host("www", "youtube", "com")
URL_REDDIT = host("www", "reddit", "com")
URL_GOOGLE_NEWS = host("news", "google", "com")

try:
    import scripts.gemini_engine as ge
except ModuleNotFoundError:
    import gemini_engine as ge

ge.GEMINI_BASE_URL = f"{URL_GEMINI}/v1beta"
GeminiEngine = ge.GeminiEngine
rotated = ge.rotated
redact = ge.redact

USER_AGENT = "Mozilla/5.0 (compatible; PravaahTrendAnalyzer/3.0)"


def env_clean(name, default=""):
    return os.getenv(name, default).strip().strip('"').strip("'")


def derive_search_terms(niche, instructions):
    stop = {
        "the", "and", "for", "with", "that", "this", "from", "into", "videos", "video",
        "reels", "shorts", "viral", "trending", "latest", "find", "create", "make",
        "channel", "pair", "insta", "instagram", "youtube", "around", "seconds", "720p",
        "scout", "generate", "prompts", "prompt", "content", "using", "best", "top",
        "insight", "directive", "analyze", "blueprints", "seamless",
    }

    def tokens(text):
        cleaned = re.sub(r"[^a-z0-9\s]", " ", str(text or "").lower())
        return [w for w in cleaned.split() if len(w) > 2 and w not in stop]

    niche_toks = list(dict.fromkeys(tokens(niche)))
    inst_toks = list(dict.fromkeys(tokens(instructions)))
    combined = list(dict.fromkeys(niche_toks + inst_toks))

    core_niche = " ".join(niche_toks[:4]) or re.sub(r"\s+", " ", niche).strip().lower()
    yt_queries = [f"{core_niche} shorts"]
    if len(inst_toks) >= 2:
        yt_queries.append(f"{' '.join(inst_toks[:3])} shorts")
    if len(combined) >= 2:
        yt_queries.append(f"{' '.join(combined[:3])} viral")
    yt_queries = list(dict.fromkeys(q.strip() for q in yt_queries if q.strip()))[:3]

    hashtags = []
    if len(niche_toks) >= 2:
        hashtags.append("".join(niche_toks[:2]))
    if "satisfying" in combined and "oddlysatisfying" not in hashtags:
        hashtags.insert(0, "oddlysatisfying")
    for w in combined:
        if w not in hashtags and len(w) >= 3:
            hashtags.append(w)
    if not hashtags:
        hashtags = ["trending", "viral"]

    return yt_queries, hashtags[:9]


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


def fetch_youtube_trends(yt_queries):
    items, seen = [], set()
    api_key = env_clean("YOUTUBE_API_KEY") or env_clean("GOOGLE_API_KEY")
    oauth_tok = yt_access_token()

    def yt_get(endpoint, params):
        # 1. Try dedicated YOUTUBE_API_KEY first (immune to upload-only OAuth scopes)
        if api_key:
            q = dict(params, key=api_key)
            r = requests.get(
                f"{URL_GOOGLE_API}/youtube/v3/{endpoint}",
                headers={"User-Agent": USER_AGENT},
                params=q,
                timeout=15,
            )
            if r.status_code == 200:
                return r.json()
            print(f"[Signals] YouTube API key {endpoint} HTTP {r.status_code}; trying OAuth...", flush=True)

        # 2. Fallback to OAuth token if it has readonly scope
        if oauth_tok:
            r = requests.get(
                f"{URL_GOOGLE_API}/youtube/v3/{endpoint}",
                headers={"User-Agent": USER_AGENT, "Authorization": f"Bearer {oauth_tok}"},
                params=dict(params),
                timeout=15,
            )
            if r.status_code == 200:
                return r.json()
            print(f"[Signals] YouTube OAuth {endpoint} HTTP {r.status_code}", flush=True)
        return None

    now = datetime.now(timezone.utc)
    since = (now - timedelta(days=14)).strftime("%Y-%m-%dT%H:%M:%SZ")
    video_ids = []
    meta_map = {}

    if api_key or oauth_tok:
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
                    "maxResults": 12,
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
            velocity = round(views / age_hours, 1)
            items.append({
                "platform": "youtube_shorts",
                "id": vid,
                "title": info.get("title", ""),
                "channel": info.get("channel", ""),
                "views": views,
                "views_per_hour": velocity,
                "likes": info.get("likes", 0),
                "comments": info.get("comments", 0),
                "duration": info.get("duration", ""),
                "url": f"{URL_YOUTUBE}/shorts/{vid}",
                "matched_query": info.get("query", ""),
            })

    items.sort(key=lambda x: (x.get("views_per_hour", 0), x.get("views", 0)), reverse=True)
    return items[:15]


def fetch_instagram_trends(hashtags):
    ig_user_id = env_clean("IG_USER_ID")
    ig_token = env_clean("IG_ACCESS_TOKEN")
    ig_ver = env_clean("IG_API_VERSION", "v22.0")
    ig_host = env_clean("IG_GRAPH_HOST", "graph.facebook.com")
    if not (ig_user_id and ig_token):
        print("[Signals] Instagram skipped (IG_USER_ID / IG_ACCESS_TOKEN not set).", flush=True)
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
                err_msg = ((sr.json().get("error") or {}).get("message") or f"HTTP {sr.status_code}")
                print(f"[Signals] IG hashtag search skipped ({redact(err_msg, [ig_token])[:100]})", flush=True)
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
                        "limit": 10,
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
                    is_video = post.get("media_type") == "VIDEO"
                    score = (likes + comments * 4) * (1.5 if is_video else 1.0)
                    reels.append({
                        "platform": "instagram_reels",
                        "id": pid,
                        "feed": edge,
                        "caption": cap,
                        "hashtag": f"#{tag}",
                        "media_type": post.get("media_type", ""),
                        "likes": likes,
                        "comments": comments,
                        "permalink": post.get("permalink", ""),
                        "_rank": score,
                    })
        except Exception as e:
            print(f"[Signals] IG #{tag} skipped: {redact(e, [ig_token])[:100]}", flush=True)
            break

    reels.sort(key=lambda x: x.pop("_rank", 0), reverse=True)
    return reels[:15]


def fetch_web_signals(niche):
    signals, seen = [], set()
    q = urllib.parse.quote(niche)

    for sort_mode in ("top", "hot"):
        try:
            r = requests.get(
                f"{URL_REDDIT}/search.json?q={q}&sort={sort_mode}&t=week&limit=10",
                headers={"User-Agent": USER_AGENT},
                timeout=12,
            )
            if r.status_code == 200:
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

    try:
        r = requests.get(
            f"{URL_GOOGLE_NEWS}/rss/search?q={q}+when:7d&hl=en-US&gl=US&ceid=US:en",
            headers={"User-Agent": USER_AGENT},
            timeout=12,
        )
        if r.status_code == 200:
            root = ET.fromstring(r.content)
            for item in root.findall(".//item")[:8]:
                title = (item.findtext("title") or "").strip()
                if title and title not in seen:
                    seen.add(title)
                    signals.append({
                        "source": "google_news_7d",
                        "title": title[:180],
                        "score": 0,
                        "url": (item.findtext("link") or "").strip(),
                    })
    except Exception:
        pass

    signals.sort(key=lambda x: x.get("score", 0), reverse=True)
    return signals[:15]


def fetch_brain_memory(worker_url):
    if not worker_url:
        return {}
    try:
        r = requests.get(f"{worker_url.rstrip('/')}/state", timeout=15)
        if r.status_code == 200:
            return r.json()
    except Exception as e:
        print(f"[Brain] Could not fetch /state: {str(e)[:100]}", flush=True)
    return {}


def notify_brain_callback(worker_url, callback_secret, payload):
    if not worker_url:
        print("[Callback] PRAVAAH_WORKER_URL not set; skipping Brain callback.", flush=True)
        return
    headers = {"Content-Type": "application/json"}
    if callback_secret:
        headers["X-Pravaah-Secret"] = callback_secret
    r = requests.post(f"{worker_url.rstrip('/')}/callback", headers=headers, json=payload, timeout=65)
    print(f"[Callback] Worker /callback status={r.status_code} body={r.text[:300]}", flush=True)


def main():
    parser = argparse.ArgumentParser(description="Pravaah Dynamic Trend Analyzer & Content Blueprint Generator")
    parser.add_argument("--channel-pair", default=os.getenv("INPUT_CHANNEL_PAIR", "pair1"))
    parser.add_argument("--niche", default=os.getenv("INPUT_NICHE", "oddly satisfying physics and musical loop animations"))
    parser.add_argument(
        "--instructions",
        default=os.getenv(
            "INPUT_INSTRUCTIONS",
            "Find top viral short-form patterns right now and generate self-contained 15-18s 720p loop blueprints.",
        ),
    )
    parser.add_argument("--count", type=int, default=int(os.getenv("INPUT_COUNT", "3") or "3"))
    args = parser.parse_args()

    count = max(1, min(6, args.count))
    worker_url = clean_url(env_clean("PRAVAAH_WORKER_URL"))
    callback_secret = env_clean("PRAVAAH_CALLBACK_SECRET")

    print(f"[TrendAnalyzer] Pair={args.channel_pair} | Niche='{args.niche}' | Count={count}", flush=True)

    engine = GeminiEngine()
    yt_queries, hashtags = derive_search_terms(args.niche, args.instructions)
    print(f"[TrendAnalyzer] Derived YT queries={yt_queries} | IG hashtags={hashtags[:3]}", flush=True)

    with ThreadPoolExecutor(max_workers=4) as ex:
        fut_yt = ex.submit(fetch_youtube_trends, yt_queries)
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
    recent_titles = [p.get("concept_title", "") for p in previous_prompts[-25:] if isinstance(p, dict)]

    # Pull strategic learnings from Insight Analyzer if available
    pair_insights = ((brain_state.get("latest_insights") or {}).get(args.channel_pair) or {})
    strategic_learnings = pair_insights.get("strategic_analysis") or {}

    prompt = f"""
You are Pravaah's Principal Viral Content Strategist & Technical Visual/Acoustic Blueprint Architect.
DATE (UTC): {datetime.now(timezone.utc):%Y-%m-%d %H:%M}
TARGET CHANNEL PAIR: {args.channel_pair}
TARGET NICHE: {args.niche}
BRAIN INSTRUCTIONS: {args.instructions}

OUR OWN CHANNEL'S LATEST INSIGHT ANALYZER STRATEGIC FINDINGS (APPLY THESE STRICTLY):
{json.dumps(strategic_learnings, ensure_ascii=False)[:3500]}

REAL-TIME VIRAL YOUTUBE SHORTS (RANKED BY VIEWS/HOUR VELOCITY):
{json.dumps(yt_trends, ensure_ascii=False)[:4000]}

REAL-TIME VIRAL INSTAGRAM REELS (TOP & RECENT HASHTAG MEDIA):
{json.dumps(ig_trends, ensure_ascii=False)[:3000]}

REAL-TIME WEB / REDDIT / NEWS SIGNALS (LAST 7 DAYS):
{json.dumps(web_trends, ensure_ascii=False)[:2000]}

BRAIN CONSCIOUSNESS CONTEXT:
{str(brain_state.get("consciousness", ""))[:1500]}

RECENTLY GENERATED CONCEPTS (NEVER REPEAT):
{json.dumps(recent_titles, ensure_ascii=False)}

TASK:
1. Use Google Search + the real-time signals + our own channel's insight findings to identify the highest-retention visual mechanics, hook patterns, and ASMR/musical triggers right now in "{args.niche}".
2. Generate exactly {count} ultra-detailed, bespoke 720x1280 vertical procedural loop blueprints (15-18 seconds each).
3. CRITICAL: Another AI engineer (`video_generator.py`) will write custom Python/NumPy/SciPy/Pillow rendering + stereo DSP audio code directly from each blueprint you write here. Therefore, make `visual_spec` and `audio_spec` extraordinarily specific, mathematical, richly layered (foreground subjects, depth/parallax background, specular highlights, motion trails, collision/morph climax at u=0.5, and exact mathematical return to u=0.0 at u=1.0).

Return ONLY valid JSON matching this exact schema:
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

    analysis = engine.generate_json(prompt, use_search=True, temperature=0.8, timeout=150)
    analysis["generated_at_utc"] = datetime.now(timezone.utc).isoformat()
    analysis["signal_counts"] = {
        "youtube": len(yt_trends),
        "instagram": len(ig_trends),
        "web": len(web_trends),
    }

    with open("trend_analysis_output.json", "w", encoding="utf-8") as f:
        json.dump(analysis, f, indent=2, ensure_ascii=False)

    print(f"[TrendAnalyzer] Generated {len(analysis.get('content_prompts', []))} detailed blueprints.", flush=True)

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