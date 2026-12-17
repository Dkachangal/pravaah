#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Pravaah Hand #1: Trend Analyzer & Blueprint Generator (simple version)

Signals : YouTube Shorts (API key, else keyless scrape), YT/Google autocomplete,
          Instagram hashtags (if token allows), Google News, Reddit (if not blocked)
Gemini  : only stable "gemini-X-flash" / "gemini-X-flash-lite" models (no preview/omni/pro/latest),
          found via models.list, at most MAX_ATTEMPTS calls in total (default 3). No retry loops.
Output  : trend_analysis_output.json (signals are saved first, blueprints added after Gemini)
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

S = "https:" + "//"
GEMINI = S + "generativelanguage.googleapis.com/v1beta"
YT = S + "www.youtube.com"
UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"
OUT = "trend_analysis_output.json"


def log(m):
    print(m, flush=True)


def env(name, default=""):
    return os.getenv(name, default).strip().strip('"').strip("'")


def clean_url(raw):
    s = re.sub(r"\[([^\]]+)\]\(([^)]+)\)", r"\1", str(raw or "").strip())
    return s.replace(S + S, S).strip()


# ---------------------------------------------------------------- search terms
STOP = set("""the and for with that this from into videos video reels reel shorts short viral trending
latest find create make channel pair insta instagram youtube around seconds 720p scout generate prompts
prompt content using best top insight directive analyze blueprints blueprint seamless niche patterns pattern
loop loops animations animation right now number how what are all new more very also one get can you your
our have has brain self contained each per then than""".split())


def tokens(text):
    words = re.sub(r"[^a-z0-9\s]", " ", str(text or "").lower()).split()
    return list(dict.fromkeys(w for w in words if len(w) > 2 and w not in STOP and not re.fullmatch(r"\d+[sp]?", w)))


def derive_search_terms(niche):
    t = tokens(niche)
    core = " ".join(t[:4]) or str(niche).lower()
    queries = [f"{core} shorts"]
    if len(t) >= 2:
        queries.append(f"{' '.join(t[:2])} #shorts")
    if len(t) >= 3:
        tail = t[1:4]
        queries.append(" ".join(tail) + ("" if "satisfying" in tail else " satisfying") + " viral")
    tags = [a + b for a, b in zip(t, t[1:])]
    if "satisfying" in t:
        tags.insert(0, "oddlysatisfying")
    tags += [w for w in t if w != "oddly" and len(w) >= 4]
    return list(dict.fromkeys(queries))[:3], list(dict.fromkeys(tags)) or ["trending"]


# ---------------------------------------------------------------- YouTube
def json_secret(raw):
    for dec in (lambda x: x, lambda x: base64.b64decode(x).decode()):
        try:
            o = json.loads(dec(raw))
            if isinstance(o, dict):
                return o
        except Exception:
            pass
    return {}


def yt_oauth_token():
    tok = json_secret(env("YT_TOKEN_JSON"))
    sec = json_secret(env("YT_CLIENT_SECRETS_JSON"))
    cl = sec.get("installed") or sec.get("web") or sec
    cid = tok.get("client_id") or cl.get("client_id")
    csec = tok.get("client_secret") or cl.get("client_secret")
    rt = tok.get("refresh_token")
    if not (cid and csec and rt):
        return None
    try:
        r = requests.post(S + "oauth2.googleapis.com/token", timeout=20, data={
            "client_id": cid, "client_secret": csec, "refresh_token": rt, "grant_type": "refresh_token"})
        return r.json().get("access_token") if r.status_code == 200 else None
    except Exception:
        return None


def parse_views(text):
    m = re.search(r"([\d][\d,\.]*)\s*(thousand|million|billion|[KMB])?\s*views?", str(text or ""), re.I)
    if not m:
        return 0
    mult = {"thousand": 1e3, "k": 1e3, "million": 1e6, "m": 1e6, "billion": 1e9, "b": 1e9}
    try:
        return int(float(m.group(1).replace(",", "")) * mult.get((m.group(2) or "").lower(), 1))
    except ValueError:
        return 0


def parse_age_hours(text):
    m = re.search(r"(\d+)\s*(second|minute|hour|day|week|month|year)s?\s+ago", str(text or ""), re.I)
    if not m:
        return None
    unit = {"second": 1 / 3600, "minute": 1 / 60, "hour": 1, "day": 24, "week": 168, "month": 720, "year": 8760}
    return max(1.0, int(m.group(1)) * unit[m.group(2).lower()])


def yt_scrape(query):
    """Keyless YouTube search scrape. Returns list of {id,title,channel,views,age_h}."""
    try:
        q = query if "#shorts" in query else query + " #shorts"
        r = requests.get(YT + "/results", params={"search_query": q, "sp": "EgIYAQ%3D%3D"},
                         headers={"User-Agent": UA, "Accept-Language": "en-US,en;q=0.9"},
                         cookies={"CONSENT": "YES+1", "SOCS": "CAI"}, timeout=20)
        data = json.loads(re.search(r"var ytInitialData = (\{.*?\});</script>", r.text, re.S).group(1))
    except Exception:
        return []
    found = []

    def walk(o):
        if isinstance(o, dict):
            for k in ("videoRenderer", "shortsLockupViewModel"):
                if k in o:
                    found.append((k, o[k]))
            for v in o.values():
                walk(v)
        elif isinstance(o, list):
            for v in o:
                walk(v)

    walk(data)
    out = []
    for kind, o in found:
        try:
            if kind == "shortsLockupViewModel":
                acc = o.get("accessibilityText", "")
                m = re.search(r"shorts-shelf-item-([\w-]{11})", o.get("entityId", ""))
                if not m:
                    continue
                parts = acc.rsplit(", ", 2)
                out.append({"id": m.group(1), "title": parts[0] if len(parts) == 3 else acc, "channel": "",
                            "views": parse_views(acc), "age_h": parse_age_hours(acc)})
            else:
                length = (o.get("lengthText") or {}).get("simpleText", "")
                if not re.fullmatch(r"0?:?\d{1,2}:\d{2}", length or "") or int(length.split(":")[-2]) > 1:
                    continue  # keep only <= ~1 min videos
                out.append({
                    "id": o["videoId"],
                    "title": "".join(x.get("text", "") for x in o["title"]["runs"]),
                    "channel": "".join(x.get("text", "") for x in (o.get("ownerText") or {}).get("runs", [])),
                    "views": parse_views((o.get("viewCountText") or {}).get("simpleText", "")),
                    "age_h": parse_age_hours((o.get("publishedTimeText") or {}).get("simpleText", "")),
                })
        except Exception:
            continue
    return out


def fetch_youtube(queries):
    items, seen = [], set()
    key = env("YOUTUBE_API_KEY") or env("GOOGLE_API_KEY")
    tok = yt_oauth_token()
    now = datetime.now(timezone.utc)
    since = (now - timedelta(days=14)).strftime("%Y-%m-%dT%H:%M:%SZ")
    api_ok = {"v": bool(key)}

    def get(endpoint, params):
        if api_ok["v"]:
            try:
                r = requests.get(f"{S}www.googleapis.com/youtube/v3/{endpoint}", params=dict(params, key=key), timeout=15)
                if r.status_code == 200:
                    return r.json()
                api_ok["v"] = False
                log(f"[YT] API key HTTP {r.status_code}; using fallback")
            except Exception:
                api_ok["v"] = False
        if tok:
            try:
                r = requests.get(f"{S}www.googleapis.com/youtube/v3/{endpoint}", params=dict(params),
                                 headers={"Authorization": f"Bearer {tok}"}, timeout=15)
                if r.status_code == 200:
                    return r.json()
            except Exception:
                pass
        return None

    meta = {}
    if key or tok:
        for q in queries:
            d = get("search", {"part": "snippet", "type": "video", "videoDuration": "short", "order": "viewCount",
                               "publishedAfter": since, "q": q, "maxResults": 12})
            for v in (d or {}).get("items", []):
                vid = (v.get("id") or {}).get("videoId")
                if vid and vid not in meta:
                    sn = v.get("snippet") or {}
                    meta[vid] = {"title": sn.get("title", ""), "channel": sn.get("channelTitle", ""),
                                 "published": sn.get("publishedAt", "")}
        if meta:
            d = get("videos", {"part": "statistics", "id": ",".join(list(meta)[:30])})
            for v in (d or {}).get("items", []):
                st = v.get("statistics") or {}
                meta[v["id"]]["views"] = int(st.get("viewCount", 0) or 0)
                meta[v["id"]]["likes"] = int(st.get("likeCount", 0) or 0)
        for vid, m in meta.items():
            try:
                age = max(1.0, (now - datetime.fromisoformat(m["published"].replace("Z", "+00:00"))).total_seconds() / 3600)
            except Exception:
                age = 24.0
            views = m.get("views", 0)
            seen.add(vid)
            items.append({"id": vid, "title": m["title"], "channel": m["channel"], "views": views,
                          "likes": m.get("likes", 0), "views_per_hour": round(views / age, 1),
                          "url": f"{YT}/shorts/{vid}"})

    if len(items) < 8:  # keyless fallback
        for q in queries:
            for v in yt_scrape(q):
                age = v["age_h"] or 24.0
                if v["id"] in seen or age > 24 * 45:
                    continue
                seen.add(v["id"])
                items.append({"id": v["id"], "title": v["title"], "channel": v["channel"], "views": v["views"],
                              "views_per_hour": round(v["views"] / age, 1), "url": f"{YT}/shorts/{v['id']}"})
    items.sort(key=lambda x: (x["views_per_hour"], x["views"]), reverse=True)
    return items[:15]


def fetch_autocomplete(niche):
    out, seen = [], set()
    words = str(niche).lower().split()
    for seed in dict.fromkeys([" ".join(words[:2]), " ".join(words[:3])]):
        for ds in ("yt", ""):
            try:
                p = {"client": "firefox", "q": seed}
                if ds:
                    p["ds"] = ds
                r = requests.get(S + "suggestqueries.google.com/complete/search", params=p,
                                 headers={"User-Agent": UA}, timeout=10)
                for q in (r.json()[1] or [])[:8]:
                    if q not in seen:
                        seen.add(q)
                        out.append(q)
            except Exception:
                pass
    return out[:20]


# ---------------------------------------------------------------- Instagram / web
def fetch_instagram(tags):
    uid, tok = env("IG_USER_ID"), env("IG_ACCESS_TOKEN")
    if not (uid and tok):
        return []
    root = f"{S}{env('IG_GRAPH_HOST', 'graph.facebook.com')}/{env('IG_API_VERSION', 'v22.0')}"
    posts, seen = [], set()
    for tag in random.sample(tags, min(3, len(tags))):
        try:
            sr = requests.get(f"{root}/ig_hashtag_search", params={"user_id": uid, "q": tag, "access_token": tok}, timeout=12)
            if sr.status_code != 200:
                msg = ""
                try:
                    msg = sr.json()["error"]["message"][:90]
                except Exception:
                    pass
                log(f"[IG] hashtag search unavailable: {msg}")
                break
            hid = ((sr.json().get("data") or [{}])[0]).get("id")
            if not hid:
                continue
            for edge in ("top_media", "recent_media"):
                mr = requests.get(f"{root}/{hid}/{edge}", timeout=12, params={
                    "user_id": uid, "limit": 10, "access_token": tok,
                    "fields": "id,caption,media_type,like_count,comments_count,permalink"})
                if mr.status_code != 200:
                    continue
                for p in mr.json().get("data", []):
                    cap = re.sub(r"\s+", " ", p.get("caption") or "").strip()[:200]
                    if cap and p["id"] not in seen:
                        seen.add(p["id"])
                        posts.append({"hashtag": "#" + tag, "caption": cap, "type": p.get("media_type", ""),
                                      "likes": p.get("like_count", 0) or 0, "comments": p.get("comments_count", 0) or 0,
                                      "url": p.get("permalink", "")})
        except Exception:
            break
    posts.sort(key=lambda x: x["likes"] + 4 * x["comments"], reverse=True)
    return posts[:15]


def fetch_web(niche):
    sig, seen = [], set()
    q = urllib.parse.quote(" ".join(tokens(niche)[:4]) or niche)
    try:
        r = requests.get(f"{S}www.reddit.com/search.json?q={q}&sort=top&t=week&limit=10",
                         headers={"User-Agent": UA}, timeout=12)
        if r.status_code == 200:
            for c in r.json()["data"]["children"]:
                d = c["data"]
                if d["title"] not in seen:
                    seen.add(d["title"])
                    sig.append({"source": "reddit/r/" + d.get("subreddit", ""), "title": d["title"][:160], "score": d.get("score", 0)})
    except Exception:
        pass
    try:
        r = requests.get(f"{S}news.google.com/rss/search?q={q}+when:7d&hl=en-US&gl=US&ceid=US:en",
                         headers={"User-Agent": UA}, timeout=12)
        if r.status_code == 200:
            for it in ET.fromstring(r.content).findall(".//item")[:8]:
                t = (it.findtext("title") or "").strip()
                if t and t not in seen:
                    seen.add(t)
                    sig.append({"source": "google_news_7d", "title": t[:160], "score": 0})
    except Exception:
        pass
    return sig


def fetch_brain(worker_url):
    if not worker_url:
        return {}
    try:
        tok = env("APP_SECRET") or env("PRAVAAH_CALLBACK_SECRET")
        headers = {"X-Pravaah-Secret": tok} if tok else {}
        r = requests.get(worker_url.rstrip("/") + "/state", headers=headers, timeout=15)
        if r.status_code != 200:
            log(f"[Brain] /state HTTP {r.status_code}")
            return {}
        return r.json()
    except Exception as e:
        log(f"[Brain] /state error: {type(e).__name__}")
        return {}


# ---------------------------------------------------------------- Gemini (few attempts, stable models only)
STABLE = re.compile(r"^gemini-(\d+(?:\.\d+)?)-flash(-lite)?$")  # no preview / exp / omni / pro / latest aliases


def pick_models(key):
    """Newest stable flash + newest stable flash-lite that this key can use for generateContent."""
    try:
        r = requests.get(GEMINI + "/models", params={"pageSize": 200}, headers={"x-goog-api-key": key}, timeout=20)
    except Exception:
        return None
    if r.status_code != 200:
        return None
    best = {}
    for m in r.json().get("models", []):
        name = m.get("name", "").replace("models/", "")
        mm = STABLE.match(name)
        if mm and "generateContent" in (m.get("supportedGenerationMethods") or []):
            kind = "lite" if mm.group(2) else "flash"
            ver = float(mm.group(1))
            if kind not in best or ver > best[kind][0]:
                best[kind] = (ver, name)
    return [best[k][1] for k in ("flash", "lite") if k in best]


def extract_json(text):
    t = re.sub(r"^```(?:json)?\s*|\s*```$", "", (text or "").strip(), flags=re.I | re.M).strip()
    s, e = t.find("{"), t.rfind("}")
    for c in (t, t[s:e + 1] if s != -1 and e > s else ""):
        try:
            return json.loads(re.sub(r",\s*([}\]])", r"\1", c))
        except Exception:
            pass
    return None


def valid(d):
    cp = d.get("content_prompts") if isinstance(d, dict) else None
    return bool(cp) and all(isinstance(p, dict) and p.get("concept_title") and p.get("visual_spec") for p in cp)


def call_gemini(prompt, max_attempts, timeout, use_search):
    raw = env("GEMINI_API_KEYS") + "," + env("GEMINI_API_KEY")
    keys = list(dict.fromkeys(k for k in re.split(r"[,;\s]+", raw) if len(k) > 20))
    if not keys:
        raise RuntimeError("no Gemini key set (GEMINI_API_KEYS / GEMINI_API_KEY)")
    random.shuffle(keys)

    pinned = [m.strip() for m in env("GEMINI_MODELS").split(",") if m.strip()]
    plan, dead = [], []  # (key_index, model)
    models = None
    for i, k in enumerate(keys):
        ms = pinned or pick_models(k)
        if ms is None:
            dead.append(i + 1)  # key rejected / unreachable
            continue
        models = models or ms
        plan.append((k, i + 1, ms))
    if dead:
        log(f"[Gemini] skipped bad key(s): {dead}")
    if not plan or not models:
        raise RuntimeError("no usable key/model (all keys rejected or no stable flash model available)")

    # attempt order: best model on each key first, then the lite model on each key
    order = [(k, n, m) for idx in range(max(len(p[2]) for p in plan)) for (k, n, ms) in plan for m in ms[idx:idx + 1]]
    last = "no attempt made"
    dead_models = set()
    tried = 0
    for k, n, m in order:
        if m in dead_models:
            continue
        if tried >= max_attempts:
            break
        tried += 1
        body = {"contents": [{"role": "user", "parts": [{"text": prompt}]}],
                "generationConfig": {"temperature": 0.8, "maxOutputTokens": 16384}}
        if use_search:
            body["tools"] = [{"google_search": {}}]
        else:
            body["generationConfig"]["responseMimeType"] = "application/json"
        try:
            r = requests.post(f"{GEMINI}/models/{m}:generateContent", headers={"x-goog-api-key": k},
                              json=body, timeout=timeout)
        except requests.exceptions.RequestException as e:
            last = f"{m} key#{n}: {type(e).__name__}"
            log(f"[Gemini] {last}")
            continue
        if r.status_code == 200:
            try:
                parts = r.json()["candidates"][0]["content"]["parts"]
                data = extract_json("".join(p.get("text", "") for p in parts if not p.get("thought")))
            except Exception:
                data = None
            if valid(data):
                log(f"[Gemini] ok: {m} key#{n}")
                return data
            last = f"{m} key#{n}: unusable output"
        else:
            last = f"{m} key#{n}: HTTP {r.status_code}"
            if r.status_code in (404, 503):
                # Model unavailable or overloaded -> immediately skip this model and fail over to next healthy model!
                dead_models.add(m)
                log(f"[Gemini] {last} (skipping overloaded/unavailable model {m})")
                time.sleep(1.5)
                continue
            if r.status_code == 429:
                m2 = re.search(r'"retryDelay":\s*"([\d\.]+)s"', r.text)
                time.sleep(min(float(m2.group(1)), 15) if m2 else 4)
        log(f"[Gemini] {last}")
    raise RuntimeError(f"Gemini failed after {tried} attempt(s); last: {last}")


def _concept_tokens(text):
    words = re.sub(r"[^a-z0-9\s]", " ", str(text or "").lower()).split()
    drop = {"the", "and", "for", "with", "loop", "asmr", "satisfying", "physics", "harmonic", "wave", "shorts", "reels", "video"}
    return set(w for w in words if len(w) > 2 and w not in drop)


def _filter_novel_prompts(prompts, existing_titles):
    """Drops or flags prompts that have >= 50% token overlap with any prior or sibling concept."""
    seen_sets = [_concept_tokens(t) for t in existing_titles if t]
    out = []
    for p in prompts or []:
        if not isinstance(p, dict) or not p.get("concept_title"):
            continue
        title = str(p.get("concept_title", ""))
        scene = str((p.get("visual_spec") or {}).get("scene_concept", ""))[:140]
        cur = _concept_tokens(f"{title} {scene}")
        dup = False
        for prev in seen_sets:
            if not prev or not cur:
                continue
            inter = len(cur & prev)
            union = len(cur | prev)
            if union and (inter / union) >= 0.45:
                dup = True
                break
        if dup:
            log(f"[TrendAnalyzer] Filtered out near-duplicate concept: '{title}'")
            continue
        seen_sets.append(cur)
        out.append(p)
    return out


def _post_callback(worker, secret, payload):
    if not worker:
        return
    headers = {"Content-Type": "application/json"}
    if secret:
        headers["X-Pravaah-Secret"] = secret
        headers["Authorization"] = f"Bearer {secret}"
    try:
        r = requests.post(worker.rstrip("/") + "/callback", headers=headers, json=payload, timeout=65)
        log(f"[Callback] status={r.status_code}")
    except Exception as e:
        log(f"[Callback] failed: {type(e).__name__}: {e}")


# ---------------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--channel-pair", default=env("INPUT_CHANNEL_PAIR") or "pair1")
    ap.add_argument("--niche", default=env("INPUT_NICHE") or "oddly satisfying physics and musical loop animations")
    ap.add_argument("--instructions", default=env("INPUT_INSTRUCTIONS") or
                    "Find top viral short-form patterns right now and generate self-contained 15-18s 720p loop blueprints.")
    ap.add_argument("--count", type=int, default=int(env("INPUT_COUNT", "3") or 3))
    a = ap.parse_args()
    count = max(1, min(6, a.count))
    worker = clean_url(env("PRAVAAH_WORKER_URL"))
    secret = env("PRAVAAH_CALLBACK_SECRET")

    log(f"[TrendAnalyzer] pair={a.channel_pair} niche='{a.niche}' count={count}")
    queries, tags = derive_search_terms(a.niche)

    with ThreadPoolExecutor(max_workers=5) as ex:
        f = [ex.submit(fetch_youtube, queries), ex.submit(fetch_instagram, tags), ex.submit(fetch_web, a.niche),
             ex.submit(fetch_autocomplete, a.niche), ex.submit(fetch_brain, worker)]
        res = []
        for fut, default in zip(f, ([], [], [], [], {})):
            try:
                res.append(fut.result())
            except Exception:
                res.append(default)
    yt, ig, web, auto, brain = res
    brain = brain or {}
    counts = {"youtube": len(yt), "instagram": len(ig), "web": len(web), "autocomplete": len(auto)}
    log(f"[Signals] {counts}")

    signals = {"youtube_shorts": yt, "instagram_reels": ig, "web_news": web, "search_autocomplete": auto}
    with open(OUT, "w", encoding="utf-8") as fh:  # saved first, so the artifact exists even if Gemini fails
        json.dump({"status": "signals_only", "channel_pair": a.channel_pair, "niche": a.niche,
                   "signal_counts": counts, "signals": signals, "content_prompts": []}, fh, indent=2, ensure_ascii=False)

    prev_q = (brain.get("prompt_queues") or {}).get(a.channel_pair, [])
    prev_sr = (brain.get("store_room") or {}).get(a.channel_pair, [])
    recent_titles = list(dict.fromkeys(
        [p.get("concept_title", "") for p in prev_q[-40:] if isinstance(p, dict) and p.get("concept_title")]
        + [v.get("concept_title", "") for v in prev_sr[-40:] if isinstance(v, dict) and v.get("concept_title")]
    ))
    learn = (((brain.get("latest_insights") or {}).get(a.channel_pair) or {}).get("strategic_analysis")) or {}
    strategy_pair = ((brain.get("strategy_state") or {}).get(a.channel_pair)) or {}
    self_rules = brain.get("self_rules") or []
    active_exps = [e for e in (brain.get("experiments") or []) if isinstance(e, dict) and e.get("status") == "active"]

    prompt = f"""You are a viral short-form content strategist and technical blueprint writer for Pravaah.
DATE (UTC): {datetime.now(timezone.utc):%Y-%m-%d}
CHANNEL PAIR: {a.channel_pair}
NICHE: {a.niche}
INSTRUCTIONS: {a.instructions}

BRAIN'S SELF-LEARNED VIRAL RULES (strictly obey): {json.dumps(self_rules, ensure_ascii=False)[:1400]}
BRAIN'S ACTIVE EXPERIMENTS TO TEST: {json.dumps(active_exps, ensure_ascii=False)[:1000]}
OUR CHANNEL'S INSIGHT FINDINGS (apply strictly): {json.dumps(learn, ensure_ascii=False)[:2500]}
ACTIVE STRATEGY (winners, kill list): {json.dumps(strategy_pair, ensure_ascii=False)[:1600]}
VIRAL YOUTUBE SHORTS (by views/hour): {json.dumps(yt[:12], ensure_ascii=False)[:3200]}
INSTAGRAM REELS SIGNALS: {json.dumps(ig[:10], ensure_ascii=False)[:2000] if ig else "unavailable this run - rely on your knowledge of current Reels trends in this niche"}
SEARCH AUTOCOMPLETE (what people search now): {json.dumps(auto, ensure_ascii=False)[:900]}
WEB/NEWS/REDDIT: {json.dumps(web[:15], ensure_ascii=False)[:1800]}
BRAIN CONTEXT: {str(brain.get("consciousness", ""))[:1000]}
ALL PAST CONCEPTS (ZERO SIMILARITY ALLOWED — NEVER REPEAT ANY MECHANISM, MATERIAL, OR VISUAL MOTIF):
{json.dumps(recent_titles, ensure_ascii=False)}

STRICT UNIQUENESS & VIRAL CRAFT RULES:
1. Every single blueprint MUST use a COMPLETELY DIFFERENT physical mechanism, material/aesthetic, color palette, camera geometry, and sound family from ALL past concepts AND from the other blueprints in this batch.
2. Ban generic repetition: do NOT recycle "gyroscope", "porcelain rocker", "hexagonal cascade", "concentric rings", or any concept already listed above. Invent wild, hyper-visual, mathematically crisp kinetic illusions (e.g., domino spiral waterfalls, magnetic ferrofluid spikes, origami tessellation folding, pendulum sand-drawing harmonograph, billiard chaos-to-order convergence, clockwork escapement marble elevator, acoustic Chladni cymatics plate, domino chain kaleidoscope, laser mirror labyrinth, kinetic gear-tooth guillotine, etc.).
3. Scroll-stop 0.0-1.5s hook: frame 0 must already show dramatic motion & high contrast. Include an intriguing 2-5 word on_screen_hook and a debate/share-trigger caption.
4. Another AI will write vectorized Python/NumPy/Pillow render + stereo DSP audio code straight from each blueprint (must render in <35ms/frame on CPU), so make visual_spec and audio_spec mathematically exact, clean, and achievable with geometric primitives & NumPy fields, with climax at u=0.5 and exact seamless closure at u=1.0.

Return ONLY one valid JSON object with this schema:
{{"channel_pair":"{a.channel_pair}","niche":"{a.niche}",
"trend_summary":"3-4 sentences on what is trending now and what we are testing",
"winning_patterns":{{"hooks":[""],"visual_mechanics":[""],"audio_triggers":[""],"optimal_duration_sec":16}},
"content_prompts":[{{"prompt_id":"unique-kebab-case-id","concept_title":"","production_mode":"procedural_loop","duration_sec":16,
"resolution":"720x1280","on_screen_hook":"2-5 WORDS","bottom_tag":"@loop.smooth",
"visual_spec":{{"scene_concept":"","physics_and_math_model":"","lighting_and_shaders":"","camera_choreography":"",
"background_style":"","color_palette":["#hex","#hex","#hex","#hex","#hex"],"loop_closure":""}},
"audio_spec":{{"style":"","scale_or_bpm":"","sync_rule":""}},
"caption":"engaging caption with a comment or DM-share trigger (no #Shorts)","hashtags":["#a","#b","#c","#d","#e","#f"],
"trend_reference":"which signal inspired this"}}]}}
"""
    try:
        analysis = call_gemini(prompt, int(env("GEMINI_MAX_ATTEMPTS", "6") or 6), 180, env("TREND_USE_SEARCH") == "1")
    except Exception as e:
        log(f"[TrendAnalyzer] FAILED: {e}")
        log("[TrendAnalyzer] Signals saved in trend_analysis_output.json (status=signals_only).")
        _post_callback(worker, secret, {
            "hand": "trend_analyzer_failed",
            "channel_pair": a.channel_pair,
            "niche": a.niche,
            "data": {"error": str(e)[:300], "signal_counts": counts},
        })
        sys.exit(1)

    filtered = _filter_novel_prompts(analysis.get("content_prompts") or [], recent_titles)
    if filtered:
        analysis["content_prompts"] = filtered
    analysis.update({"status": "ok", "generated_at_utc": datetime.now(timezone.utc).isoformat(),
                     "signal_counts": counts, "signals": signals})
    with open(OUT, "w", encoding="utf-8") as fh:
        json.dump(analysis, fh, indent=2, ensure_ascii=False)
    log(f"[TrendAnalyzer] {len(analysis['content_prompts'])} novel blueprints generated.")

    _post_callback(worker, secret, {
        "hand": "trend_analyzer",
        "channel_pair": a.channel_pair,
        "niche": a.niche,
        "data": {k: v for k, v in analysis.items() if k != "signals"},
    })


if __name__ == "__main__":
    main()
