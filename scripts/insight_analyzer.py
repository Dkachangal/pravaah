#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Pravaah Hand #4: Deep Multi-Channel Video & Account Insights + Strategic Observation Engine
- Collects YouTube Data/Analytics + recent viewer comments + Instagram Graph API v22+ Reels metrics & comments
- Computes derived diagnostic ratios (save rate, share rate, retention ratio, YT vs IG gap)
- Runs a Gemini Strategic Post-Mortem to extract real cause-and-effect observations, per-video autopsies,
  winning formulas, a kill-list, and an actionable directive automatically fed into trend-analyzer.yml
"""
import os
import re
import sys
import json
import base64
import argparse
from datetime import datetime, timedelta, timezone

import requests

SCHEME = "https:" + "//"


def _host(*parts):
    return SCHEME + ".".join(parts)


URL_GOOGLE_API = _host("www", "googleapis", "com")
URL_YT_ANALYTICS = _host("youtubeanalytics", "googleapis", "com")
URL_GOOGLE_OAUTH = _host("oauth2", "googleapis", "com")
URL_YT_WATCH = _host("www", "youtube", "com")
URL_FB_GRAPH = _host("graph", "facebook", "com")
URL_IG_GRAPH = _host("graph", "instagram", "com")

IG_API_VERSION = "v22.0"

try:
    from scripts.gemini_engine import GeminiEngine
except ModuleNotFoundError:
    from gemini_engine import GeminiEngine


def clean_url(raw):
    s = re.sub(r"\[([^\]]+)\]\(([^)]+)\)", r"\1", str(raw or "").strip())
    return s.replace(SCHEME + SCHEME, SCHEME).strip()


def env_clean(name, default=""):
    return os.getenv(name, default).strip().strip('"').strip("'")


def parse_json_secret(raw):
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


def safe_int(val, default=0):
    try:
        return int(float(val))
    except Exception:
        return default


def safe_float(val, default=0.0):
    try:
        return round(float(val), 4)
    except Exception:
        return default


def discover_target_pairs(requested_pair, state):
    raw = str(requested_pair or "all").strip().lower()
    if raw and raw not in ("all", "*", "both"):
        pairs = [p.strip() for p in re.split(r"[\s,|]+", raw) if p.strip()]
        return list(dict.fromkeys(pairs)) or ["pair1"]

    discovered = []
    channels_map = parse_json_secret(env_clean("PRAVAAH_CHANNELS_JSON"))
    for k in channels_map.keys():
        if k not in discovered:
            discovered.append(k)

    for env_key in sorted(os.environ.keys()):
        m = re.match(r"^(PAIR\d+)_(YT_TOKEN_JSON|IG_USER_ID|IG_ACCESS_TOKEN)$", env_key)
        if m and env_clean(env_key):
            pair_name = m.group(1).lower()
            if pair_name not in discovered:
                discovered.append(pair_name)

    for section in ("store_room", "prompt_queues", "reports", "insights"):
        sec_obj = state.get(section)
        if isinstance(sec_obj, dict):
            for k in sec_obj.keys():
                if k not in discovered:
                    discovered.append(k)

    return discovered or ["pair1"]


def get_pair_credentials(channel_pair):
    pair_key = re.sub(r"[^A-Z0-9]", "_", str(channel_pair or "pair1").upper())
    channels_map = parse_json_secret(env_clean("PRAVAAH_CHANNELS_JSON"))
    pair_cfg = channels_map.get(channel_pair) if isinstance(channels_map.get(channel_pair), dict) else {}

    yt_raw = (
        pair_cfg.get("yt_token_json")
        or pair_cfg.get("yt_token")
        or env_clean(f"{pair_key}_YT_TOKEN_JSON")
        or (env_clean("YT_TOKEN_JSON") if channel_pair == "pair1" else "")
        or (env_clean("YOUTUBE_TOKEN_JSON") if channel_pair == "pair1" else "")
    )
    yt_tok = yt_raw if isinstance(yt_raw, dict) else parse_json_secret(yt_raw)

    yt_client_sec = parse_json_secret(
        env_clean(f"{pair_key}_YT_CLIENT_SECRETS_JSON")
        or env_clean("YT_CLIENT_SECRETS_JSON")
        or env_clean("GDRIVE_CLIENT_SECRETS_JSON")
    )
    yt_client = yt_client_sec.get("installed") or yt_client_sec.get("web") or yt_client_sec

    if yt_tok:
        yt_tok = dict(yt_tok)
        yt_tok.setdefault(
            "client_id",
            pair_cfg.get("yt_client_id")
            or env_clean(f"{pair_key}_YT_CLIENT_ID")
            or env_clean("YT_CLIENT_ID")
            or yt_client.get("client_id"),
        )
        yt_tok.setdefault(
            "client_secret",
            pair_cfg.get("yt_client_secret")
            or env_clean(f"{pair_key}_YT_CLIENT_SECRET")
            or env_clean("YT_CLIENT_SECRET")
            or yt_client.get("client_secret"),
        )

    ig_user_id = str(
        pair_cfg.get("ig_user_id")
        or env_clean(f"{pair_key}_IG_USER_ID")
        or (env_clean("IG_USER_ID") if channel_pair == "pair1" else "")
        or ""
    ).strip()

    ig_access_token = str(
        pair_cfg.get("ig_access_token")
        or env_clean(f"{pair_key}_IG_ACCESS_TOKEN")
        or (env_clean("IG_ACCESS_TOKEN") if channel_pair == "pair1" else "")
        or ""
    ).strip()

    return {
        "yt_token": yt_tok,
        "ig_user_id": ig_user_id,
        "ig_access_token": ig_access_token,
    }


def refresh_youtube_access_token(yt_tok):
    if not yt_tok:
        raise RuntimeError("Missing YouTube OAuth token JSON for this channel pair.")
    cid = yt_tok.get("client_id")
    csec = yt_tok.get("client_secret")
    rtok = yt_tok.get("refresh_token")
    if not (cid and csec and rtok):
        raise RuntimeError("YouTube token JSON is missing client_id, client_secret, or refresh_token.")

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
    if r.status_code != 200:
        raise RuntimeError(f"YouTube OAuth refresh failed ({r.status_code}): {r.text[:240]}")
    return r.json().get("access_token")


def _parse_iso_duration_sec(dur_str):
    m = re.match(r"^PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?$", str(dur_str or ""))
    if not m:
        return 0
    return int(m.group(1) or 0) * 3600 + int(m.group(2) or 0) * 60 + int(m.group(3) or 0)


def _fetch_yt_video_comments(video_id, headers):
    api_key = env_clean("YOUTUBE_API_KEY") or env_clean("GOOGLE_API_KEY")
    params = {
        "part": "snippet",
        "videoId": video_id,
        "maxResults": 8,
        "order": "relevance",
        "textFormat": "plainText",
    }
    req_headers = dict(headers)
    if api_key:
        params["key"] = api_key
        req_headers = {}
    r = requests.get(f"{URL_GOOGLE_API}/youtube/v3/commentThreads", headers=req_headers, params=params, timeout=12)
    if r.status_code != 200:
        return []
    comments = []
    for item in r.json().get("items") or []:
        top = ((item.get("snippet") or {}).get("topLevelComment") or {}).get("snippet") or {}
        txt = re.sub(r"\s+", " ", str(top.get("textDisplay") or "")).strip()[:180]
        if txt:
            comments.append(txt)
    return comments


def collect_youtube_insights(yt_tok, known_yt_ids=None, lookback_days=28, max_videos=25):
    if not yt_tok:
        return {"status": "skipped", "reason": "No YouTube credentials configured for this pair."}

    access_token = refresh_youtube_access_token(yt_tok)
    headers = {"Authorization": f"Bearer {access_token}"}
    warnings = []

    channel_info = {}
    uploads_playlist_id = ""
    video_ids = []

    ch_res = requests.get(
        f"{URL_GOOGLE_API}/youtube/v3/channels",
        headers=headers,
        params={"part": "snippet,statistics,contentDetails", "mine": "true"},
        timeout=20,
    )
    if ch_res.status_code == 200:
        items = ch_res.json().get("items") or []
        if items:
            ch = items[0]
            snip = ch.get("snippet") or {}
            stats = ch.get("statistics") or {}
            rel = (ch.get("contentDetails") or {}).get("relatedPlaylists") or {}
            uploads_playlist_id = rel.get("uploads") or ""
            channel_info = {
                "channel_id": ch.get("id", ""),
                "title": snip.get("title", ""),
                "custom_url": snip.get("customUrl", ""),
                "published_at": snip.get("publishedAt", ""),
                "subscribers": safe_int(stats.get("subscriberCount")),
                "total_channel_views": safe_int(stats.get("viewCount")),
                "total_channel_videos": safe_int(stats.get("videoCount")),
            }
    else:
        warnings.append(f"channels?mine=true returned {ch_res.status_code} (add youtube.readonly scope)")

    if uploads_playlist_id:
        pl_res = requests.get(
            f"{URL_GOOGLE_API}/youtube/v3/playlistItems",
            headers=headers,
            params={
                "part": "contentDetails",
                "playlistId": uploads_playlist_id,
                "maxResults": min(50, max(1, int(max_videos))),
            },
            timeout=20,
        )
        if pl_res.status_code == 200:
            for item in pl_res.json().get("items") or []:
                vid = (item.get("contentDetails") or {}).get("videoId")
                if vid and vid not in video_ids:
                    video_ids.append(vid)

    for kv in known_yt_ids or []:
        if kv and kv not in video_ids:
            video_ids.append(kv)

    video_ids = video_ids[: max(1, int(max_videos))]

    videos_map = {}
    for i in range(0, len(video_ids), 50):
        batch = video_ids[i : i + 50]
        if not batch:
            continue
        v_res = requests.get(
            f"{URL_GOOGLE_API}/youtube/v3/videos",
            headers=headers,
            params={"part": "snippet,statistics,contentDetails,status", "id": ",".join(batch)},
            timeout=20,
        )
        if v_res.status_code == 200:
            for item in v_res.json().get("items") or []:
                vid = item.get("id", "")
                snip = item.get("snippet") or {}
                stats = item.get("statistics") or {}
                cdet = item.get("contentDetails") or {}
                st = item.get("status") or {}
                views = safe_int(stats.get("viewCount"))
                likes = safe_int(stats.get("likeCount"))
                comm_cnt = safe_int(stats.get("commentCount"))
                sample_comments = _fetch_yt_video_comments(vid, headers) if comm_cnt > 0 else []
                videos_map[vid] = {
                    "youtube_video_id": vid,
                    "url": f"{URL_YT_WATCH}/shorts/{vid}",
                    "title": snip.get("title", ""),
                    "published_at": snip.get("publishedAt", ""),
                    "privacy": st.get("privacyStatus", ""),
                    "duration_sec": _parse_iso_duration_sec(cdet.get("duration")),
                    "tags": (snip.get("tags") or [])[:12],
                    "views": views,
                    "likes": likes,
                    "comments": comm_cnt,
                    "like_rate_pct": round((likes / max(1, views)) * 100.0, 2) if views else 0.0,
                    "viewer_comments": sample_comments,
                }

    end_dt = datetime.now(timezone.utc).date()
    start_dt = end_dt - timedelta(days=max(1, int(lookback_days)))
    analytics_summary = {}
    retention_available = False

    an_ch = requests.get(
        f"{URL_YT_ANALYTICS}/v2/reports",
        headers=headers,
        params={
            "ids": "channel==MINE",
            "startDate": start_dt.isoformat(),
            "endDate": end_dt.isoformat(),
            "metrics": "views,estimatedMinutesWatched,averageViewDuration,averageViewPercentage,likes,comments,shares,subscribersGained",
        },
        timeout=25,
    )
    if an_ch.status_code == 200:
        retention_available = True
        an_data = an_ch.json()
        col_names = [c.get("name") for c in (an_data.get("columnHeaders") or [])]
        rows = an_data.get("rows") or []
        if rows and col_names:
            analytics_summary = dict(zip(col_names, rows[0]))
    else:
        warnings.append(f"YouTube Analytics API unavailable ({an_ch.status_code} - needs yt-analytics.readonly scope)")

    an_vid = requests.get(
        f"{URL_YT_ANALYTICS}/v2/reports",
        headers=headers,
        params={
            "ids": "channel==MINE",
            "startDate": start_dt.isoformat(),
            "endDate": end_dt.isoformat(),
            "dimensions": "video",
            "metrics": "views,estimatedMinutesWatched,averageViewDuration,averageViewPercentage,likes,comments,shares,subscribersGained",
            "sort": "-views",
            "maxResults": min(50, max(1, int(max_videos))),
        },
        timeout=25,
    )
    if an_vid.status_code == 200:
        retention_available = True
        v_data = an_vid.json()
        col_names = [c.get("name") for c in (v_data.get("columnHeaders") or [])]
        for row in v_data.get("rows") or []:
            row_dict = dict(zip(col_names, row))
            vid = row_dict.get("video")
            if vid:
                entry = videos_map.setdefault(vid, {"youtube_video_id": vid, "url": f"{URL_YT_WATCH}/shorts/{vid}"})
                entry["analytics_window"] = {
                    "views": safe_int(row_dict.get("views")),
                    "estimated_minutes_watched": safe_float(row_dict.get("estimatedMinutesWatched")),
                    "avg_view_duration_sec": safe_float(row_dict.get("averageViewDuration")),
                    "avg_view_percentage": safe_float(row_dict.get("averageViewPercentage")),
                    "likes": safe_int(row_dict.get("likes")),
                    "comments": safe_int(row_dict.get("comments")),
                    "shares": safe_int(row_dict.get("shares")),
                    "subscribers_gained": safe_int(row_dict.get("subscribersGained")),
                }

    ordered_videos = [videos_map[vid] for vid in video_ids if vid in videos_map]
    for vid, vobj in videos_map.items():
        if vid not in video_ids:
            ordered_videos.append(vobj)

    return {
        "status": "ok",
        "lookback_days": int(lookback_days),
        "retention_data_available": retention_available,
        "channel": channel_info,
        "analytics_window_summary": analytics_summary,
        "videos_fetched": len(ordered_videos),
        "videos": ordered_videos,
        "warnings": warnings,
    }


def _fetch_ig_media_insights(graph_base, media_id, access_token):
    primary_metrics = [
        "views",
        "reach",
        "saved",
        "shares",
        "likes",
        "comments",
        "ig_reels_avg_watch_time",
        "ig_reels_video_view_total_time",
    ]
    r = requests.get(
        f"{graph_base}/{media_id}/insights",
        params={"metric": ",".join(primary_metrics), "access_token": access_token},
        timeout=20,
    )
    metrics_out = {}
    if r.status_code == 200:
        for item in r.json().get("data") or []:
            name = item.get("name")
            vals = item.get("values") or []
            if name and vals:
                metrics_out[name] = vals[0].get("value")
        return metrics_out

    for single in ("views", "reach", "saved", "shares", "ig_reels_avg_watch_time", "ig_reels_video_view_total_time"):
        sr = requests.get(
            f"{graph_base}/{media_id}/insights",
            params={"metric": single, "access_token": access_token},
            timeout=15,
        )
        if sr.status_code == 200:
            for item in sr.json().get("data") or []:
                name = item.get("name")
                vals = item.get("values") or []
                if name and vals:
                    metrics_out[name] = vals[0].get("value")
    return metrics_out


def _fetch_ig_media_comments(graph_base, media_id, access_token):
    r = requests.get(
        f"{graph_base}/{media_id}/comments",
        params={"fields": "text", "limit": 8, "access_token": access_token},
        timeout=12,
    )
    if r.status_code != 200:
        return []
    out = []
    for c in r.json().get("data") or []:
        txt = re.sub(r"\s+", " ", str(c.get("text") or "")).strip()[:180]
        if txt:
            out.append(txt)
    return out


def collect_instagram_insights(ig_user_id, ig_access_token, lookback_days=28, max_videos=25):
    if not ig_user_id or not ig_access_token:
        return {"status": "skipped", "reason": "No Instagram credentials configured for this pair."}

    is_ig_login = ig_access_token.startswith("IG")
    graph_host = URL_IG_GRAPH if is_ig_login else URL_FB_GRAPH
    graph_base = f"{graph_host}/{IG_API_VERSION}"
    warnings = []

    account_info = {"ig_user_id": ig_user_id}
    prof_res = requests.get(
        f"{graph_base}/{ig_user_id}",
        params={
            "fields": "id,username,name,followers_count,follows_count,media_count",
            "access_token": ig_access_token,
        },
        timeout=20,
    )
    if prof_res.status_code == 200:
        p = prof_res.json()
        account_info.update({
            "username": p.get("username", ""),
            "name": p.get("name", ""),
            "followers": safe_int(p.get("followers_count")),
            "following": safe_int(p.get("follows_count")),
            "total_media_count": safe_int(p.get("media_count")),
        })
    else:
        raise RuntimeError(f"Instagram profile lookup failed ({prof_res.status_code}): {prof_res.text[:260]}")

    since_ts = int((datetime.now(timezone.utc) - timedelta(days=max(1, int(lookback_days)))).timestamp())
    until_ts = int(datetime.now(timezone.utc).timestamp())
    account_window = {}
    acct_in_res = requests.get(
        f"{graph_base}/{ig_user_id}/insights",
        params={
            "metric": "reach,views,accounts_engaged",
            "period": "day",
            "metric_type": "total_value",
            "since": since_ts,
            "until": until_ts,
            "access_token": ig_access_token,
        },
        timeout=20,
    )
    if acct_in_res.status_code == 200:
        for item in acct_in_res.json().get("data") or []:
            name = item.get("name")
            tv = (item.get("total_value") or {}).get("value")
            if name and tv is not None:
                account_window[name] = tv
    else:
        warnings.append(f"Instagram account-level insights skipped ({acct_in_res.status_code})")

    media_res = requests.get(
        f"{graph_base}/{ig_user_id}/media",
        params={
            "fields": "id,caption,media_type,media_product_type,permalink,timestamp,like_count,comments_count",
            "limit": min(50, max(1, int(max_videos))),
            "access_token": ig_access_token,
        },
        timeout=25,
    )
    if media_res.status_code != 200:
        raise RuntimeError(f"Instagram media list failed ({media_res.status_code}): {media_res.text[:260]}")

    media_items = media_res.json().get("data") or []
    reels_out = []
    for m in media_items:
        mid = m.get("id", "")
        ins = _fetch_ig_media_insights(graph_base, mid, ig_access_token) if mid else {}
        avg_watch_ms = safe_int(ins.get("ig_reels_avg_watch_time"))
        total_watch_ms = safe_int(ins.get("ig_reels_video_view_total_time"))
        views = safe_int(ins.get("views"))
        reach = safe_int(ins.get("reach"))
        likes = safe_int(ins.get("likes") if ins.get("likes") is not None else m.get("like_count"))
        comm_cnt = safe_int(ins.get("comments") if ins.get("comments") is not None else m.get("comments_count"))
        shares = safe_int(ins.get("shares"))
        saved = safe_int(ins.get("saved"))
        denom = max(1, reach or views)
        sample_comments = _fetch_ig_media_comments(graph_base, mid, ig_access_token) if comm_cnt > 0 else []

        reels_out.append({
            "instagram_media_id": mid,
            "permalink": m.get("permalink", ""),
            "media_type": m.get("media_type", ""),
            "media_product_type": m.get("media_product_type", ""),
            "timestamp": m.get("timestamp", ""),
            "caption": str(m.get("caption") or "")[:260],
            "views": views,
            "reach": reach,
            "likes": likes,
            "comments": comm_cnt,
            "shares": shares,
            "saved": saved,
            "save_rate_pct": round((saved / denom) * 100.0, 2) if (reach or views) else 0.0,
            "share_rate_pct": round((shares / denom) * 100.0, 2) if (reach or views) else 0.0,
            "avg_watch_time_sec": round(avg_watch_ms / 1000.0, 2) if avg_watch_ms else 0.0,
            "total_watch_time_sec": round(total_watch_ms / 1000.0, 2) if total_watch_ms else 0.0,
            "viewer_comments": sample_comments,
        })

    return {
        "status": "ok",
        "lookback_days": int(lookback_days),
        "account": account_info,
        "account_window_summary": account_window,
        "media_fetched": len(reels_out),
        "media": reels_out,
        "warnings": warnings,
    }


def enrich_with_pravaah_metadata(state, channel_pair, yt_report, ig_report):
    store_room = (state.get("store_room") or {}).get(channel_pair) or []
    queues = (state.get("prompt_queues") or {}).get(channel_pair) or []
    prompt_by_id = {q.get("prompt_id"): q for q in queues if isinstance(q, dict) and q.get("prompt_id")}

    by_yt_id = {}
    by_ig_id = {}
    by_title = {}

    for item in store_room:
        if not isinstance(item, dict):
            continue
        pid = item.get("prompt_id") or ""
        p_spec = prompt_by_id.get(pid) or {}
        meta = {
            "video_id": item.get("video_id", ""),
            "prompt_id": pid,
            "concept_title": item.get("concept_title") or p_spec.get("concept_title") or "",
            "director_notes": item.get("director_notes") or item.get("archetype") or "",
            "duration_sec": item.get("duration_sec", 0),
            "on_screen_hook": p_spec.get("on_screen_hook", ""),
            "audio_style": (p_spec.get("audio_spec") or {}).get("style", ""),
            "scale_or_bpm": (p_spec.get("audio_spec") or {}).get("scale_or_bpm", ""),
        }
        plats = item.get("platforms") if isinstance(item.get("platforms"), dict) else {}
        yt_id = (plats.get("youtube") or {}).get("youtube_video_id")
        ig_id = (plats.get("instagram") or {}).get("instagram_media_id")
        if yt_id:
            by_yt_id[yt_id] = meta
        if ig_id:
            by_ig_id[ig_id] = meta
        norm_t = re.sub(r"[^a-z0-9]+", " ", meta["concept_title"].lower()).strip()
        if norm_t:
            by_title[norm_t] = meta

    for v in (yt_report.get("videos") or []):
        vid = v.get("youtube_video_id")
        if vid and vid in by_yt_id:
            v["pravaah_meta"] = by_yt_id[vid]
        else:
            norm_t = re.sub(r"[^a-z0-9]+", " ", str(v.get("title") or "").lower()).strip()
            for kt, meta in by_title.items():
                if kt and kt in norm_t:
                    v["pravaah_meta"] = meta
                    break

    for m in (ig_report.get("media") or []):
        mid = m.get("instagram_media_id")
        if mid and mid in by_ig_id:
            m["pravaah_meta"] = by_ig_id[mid]
        else:
            norm_c = re.sub(r"[^a-z0-9]+", " ", str(m.get("caption") or "").lower()).strip()
            for kt, meta in by_title.items():
                if kt and kt in norm_c:
                    m["pravaah_meta"] = meta
                    break


def derive_strategic_observations(engine, channel_pair, yt_data, ig_data, note=""):
    """Uses Gemini to derive deep cause-and-effect observations beyond raw numbers."""
    prompt = f"""
You are Pravaah's Chief Growth Analyst & Content Scientist.
Analyze the complete YouTube Shorts and Instagram Reels performance data below for channel pair "{channel_pair}".
DO NOT just recite raw numbers back—derive **meaningful, actionable cause-and-effect observations** explaining *why* certain videos held attention, got saved/shared, or stalled, what viewer comments reveal, and exact creative changes for the next batch of videos.

OPTIONAL FOCUS NOTE: {note}

YOUTUBE DATA:
{json.dumps(yt_data, ensure_ascii=False)[:7500]}

INSTAGRAM DATA:
{json.dumps(ig_data, ensure_ascii=False)[:7500]}

CRITICAL INTEGRITY RULE:
- If `retention_data_available` is false or a metric is 0 due to missing API scope/new post age, state that honestly and base your diagnosis on the available watch-time, reach, save-rate, share-rate, duration, hook wording, and visual/audio metadata. Never invent fake retention percentages.

Return ONLY valid JSON matching this exact schema:
{{
  "executive_diagnosis": "3-4 plain-English sentences explaining what is actually working, what is underperforming, and the #1 bottleneck right now",
  "cross_platform_gap": "Specific insight comparing how the exact same loops perform on YouTube Shorts vs Instagram Reels (e.g. packaging, duration, hook, or hashtag sensitivity)",
  "per_video_autopsies": [
    {{
      "title_or_id": "Video title or ID",
      "verdict": "winner | promising | stalled",
      "root_cause": "Specific creative/hook/audio/duration reason why it performed this way",
      "actionable_fix": "Concrete tweak for future videos"
    }}
  ],
  "winning_formulas": ["Specific visual + audio + hook patterns to double down on"],
  "kill_list": ["Specific visual styles, hook phrasing, or durations to stop making"],
  "next_trend_analyzer_directive": "One dense, concrete instruction sentence that will be injected directly into trend-analyzer.yml on the next run",
  "whatsapp_brief_for_dk": "2-3 crisp, casual sentences summarizing the real strategic takeaways (not just raw counts) for DK"
}}
"""
    try:
        return engine.generate_json(prompt, use_search=False, temperature=0.4, timeout=130)
    except Exception as e:
        return {
            "executive_diagnosis": f"Raw metrics collected successfully; automated Gemini synthesis skipped ({str(e)[:120]}).",
            "winning_formulas": [],
            "kill_list": [],
            "next_trend_analyzer_directive": "",
            "whatsapp_brief_for_dk": "",
        }


def fetch_brain_state(worker_url):
    r = requests.get(f"{worker_url.rstrip('/')}/state", timeout=20)
    r.raise_for_status()
    return r.json()


def notify_brain_callback(worker_url, callback_secret, payload):
    if not worker_url:
        print("[Callback] PRAVAAH_WORKER_URL not set; skipping Brain callback.", flush=True)
        return
    headers = {"Content-Type": "application/json"}
    if callback_secret:
        headers["X-Pravaah-Secret"] = callback_secret
    r = requests.post(f"{worker_url.rstrip('/')}/callback", headers=headers, json=payload, timeout=75)
    print(f"[Callback] Worker /callback status={r.status_code} body={r.text[:320]}", flush=True)


def main():
    parser = argparse.ArgumentParser(description="Pravaah Deep Multi-Channel Video Insights & Strategic Analyzer")
    parser.add_argument("--channel-pair", default=os.getenv("INPUT_CHANNEL_PAIR", "all"))
    parser.add_argument("--lookback-days", type=int, default=int(os.getenv("INPUT_LOOKBACK_DAYS") or "28"))
    parser.add_argument("--max-videos", type=int, default=int(os.getenv("INPUT_MAX_VIDEOS") or "25"))
    parser.add_argument("--note", default=os.getenv("INPUT_NOTE", ""))
    args = parser.parse_args()

    worker_url = clean_url(env_clean("PRAVAAH_WORKER_URL"))
    callback_secret = env_clean("PRAVAAH_CALLBACK_SECRET")

    try:
        state = fetch_brain_state(worker_url) if worker_url else {}
        target_pairs = discover_target_pairs(args.channel_pair, state)
        print(
            f"[Insights] Target pairs={target_pairs} | Lookback={args.lookback_days}d | MaxVideos={args.max_videos}",
            flush=True,
        )

        engine = GeminiEngine()
        pairs_report = {}
        any_platform_ok = False

        for pair in target_pairs:
            creds = get_pair_credentials(pair)
            store_room = (state.get("store_room") or {}).get(pair) or []
            known_yt_ids = [
                ((v.get("platforms") or {}).get("youtube") or {}).get("youtube_video_id")
                for v in store_room
                if isinstance(v, dict)
            ]
            known_yt_ids = [x for x in known_yt_ids if x]

            try:
                yt_data = collect_youtube_insights(
                    creds["yt_token"],
                    known_yt_ids=known_yt_ids,
                    lookback_days=args.lookback_days,
                    max_videos=args.max_videos,
                )
            except Exception as yt_err:
                yt_data = {"status": "failed", "error": str(yt_err)}
                print(f"[Insights YT ERROR] ({pair}) {yt_err}", file=sys.stderr, flush=True)

            try:
                ig_data = collect_instagram_insights(
                    creds["ig_user_id"],
                    creds["ig_access_token"],
                    lookback_days=args.lookback_days,
                    max_videos=args.max_videos,
                )
            except Exception as ig_err:
                ig_data = {"status": "failed", "error": str(ig_err)}
                print(f"[Insights IG ERROR] ({pair}) {ig_err}", file=sys.stderr, flush=True)

            if yt_data.get("status") == "ok" or ig_data.get("status") == "ok":
                any_platform_ok = True

            enrich_with_pravaah_metadata(state, pair, yt_data, ig_data)
            strategic_analysis = derive_strategic_observations(
                engine=engine,
                channel_pair=pair,
                yt_data=yt_data,
                ig_data=ig_data,
                note=args.note,
            )

            pairs_report[pair] = {
                "youtube": yt_data,
                "instagram": ig_data,
                "strategic_analysis": strategic_analysis,
            }
            print(
                f"[Insights] {pair}: YT={yt_data.get('status')} ({yt_data.get('videos_fetched', 0)} videos) | "
                f"IG={ig_data.get('status')} ({ig_data.get('media_fetched', 0)} media) | "
                f"Diagnosis: {str(strategic_analysis.get('executive_diagnosis', ''))[:140]}",
                flush=True,
            )

        report_payload = {
            "requested_channel_pair": args.channel_pair,
            "analyzed_pairs": target_pairs,
            "lookback_days": args.lookback_days,
            "note": args.note,
            "collected_at_utc": datetime.now(timezone.utc).isoformat(),
            "pairs": pairs_report,
        }

        with open("insights_output.json", "w", encoding="utf-8") as f:
            json.dump(report_payload, f, indent=2, ensure_ascii=False)

        notify_brain_callback(
            worker_url,
            callback_secret,
            {
                "hand": "insight_analyzer" if any_platform_ok else "insight_analyzer_failed",
                "channel_pair": args.channel_pair,
                "data": report_payload,
            },
        )

        if not any_platform_ok:
            raise RuntimeError(f"Failed to collect insights from any channel across {target_pairs}.")

    except Exception as err:
        err_msg = f"Insights collection failed ({args.channel_pair}): {err}"
        print(f"[Insights ERROR] {err_msg}", file=sys.stderr, flush=True)
        fail_record = {
            "requested_channel_pair": args.channel_pair,
            "status": "failed",
            "error": err_msg,
            "failed_at": datetime.now(timezone.utc).isoformat(),
        }
        with open("insights_output.json", "w", encoding="utf-8") as f:
            json.dump(fail_record, f, indent=2, ensure_ascii=False)
        try:
            notify_brain_callback(
                worker_url,
                callback_secret,
                {
                    "hand": "insight_analyzer_failed",
                    "channel_pair": args.channel_pair,
                    "data": fail_record,
                },
            )
        except Exception as cb_err:
            print(f"[Callback ERROR] {cb_err}", file=sys.stderr, flush=True)
        sys.exit(1)


if __name__ == "__main__":
    main()