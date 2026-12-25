#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Pravaah Hand #4: Full-Channel Multi-Pair Video & Account Insights + Strategic Observation Engine
- Collects full-channel YouTube Data/Analytics (Shorts + Long-Form + Lifetime & Window) + viewer comments
- Collects full-account Instagram Graph API v22+ Reels, Feed Videos, Carousels & Image metrics + comments
- Computes deterministic Python totals & per-type breakdowns before LLM synthesis
- Enforces strict grounding & callback authentication verification
"""
import os
import re
import sys
import json
import base64
import argparse
from statistics import median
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
        return list(dict.fromkeys(pairs)) or ["pair1", "pair2"]

    # Always include pair1 and pair2 by default so active Pair 2 is never silently skipped
    discovered = ["pair1", "pair2"]

    channels_map = parse_json_secret(env_clean("PRAVAAH_CHANNELS_JSON"))
    for k in channels_map.keys():
        k_norm = str(k).strip().lower()
        if k_norm and k_norm not in discovered:
            discovered.append(k_norm)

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
                k_norm = str(k).strip().lower()
                if k_norm and k_norm not in discovered:
                    discovered.append(k_norm)

    return discovered


def get_pair_credentials(channel_pair):
    pair_norm = str(channel_pair or "pair1").strip().lower()
    pair_key = re.sub(r"[^A-Z0-9]", "_", pair_norm.upper())
    channels_map = parse_json_secret(env_clean("PRAVAAH_CHANNELS_JSON"))
    pair_cfg = (
        channels_map.get(pair_norm)
        if isinstance(channels_map.get(pair_norm), dict)
        else (channels_map.get(channel_pair) if isinstance(channels_map.get(channel_pair), dict) else {})
    )

    yt_raw = (
        pair_cfg.get("yt_token_json")
        or pair_cfg.get("yt_token")
        or env_clean(f"{pair_key}_YT_TOKEN_JSON")
        or (env_clean("BOUNCY_YT_TOKEN_JSON") if pair_norm == "pair2" else "")
        or (env_clean("YT_TOKEN_JSON") if pair_norm == "pair1" else "")
        or (env_clean("YOUTUBE_TOKEN_JSON") if pair_norm == "pair1" else "")
    )
    yt_tok = yt_raw if isinstance(yt_raw, dict) else parse_json_secret(yt_raw)

    yt_client_sec = parse_json_secret(
        env_clean(f"{pair_key}_YT_CLIENT_SECRETS_JSON")
        or (env_clean("BOUNCY_YT_CLIENT_SECRETS_JSON") if pair_norm == "pair2" else "")
        or env_clean("YT_CLIENT_SECRETS_JSON")
        or env_clean("GDRIVE_CLIENT_SECRETS_JSON")
    )
    yt_client = yt_client_sec.get("installed") or yt_client_sec.get("web") or yt_client_sec

    # Support split YouTube secrets (e.g. PAIR2_YT_CLIENT_ID / SECRET / REFRESH_TOKEN)
    split_cid = (
        pair_cfg.get("yt_client_id")
        or env_clean(f"{pair_key}_YT_CLIENT_ID")
        or (env_clean("BOUNCY_YT_CLIENT_ID") if pair_norm == "pair2" else "")
        or env_clean("YT_CLIENT_ID")
        or yt_client.get("client_id")
    )
    split_csec = (
        pair_cfg.get("yt_client_secret")
        or env_clean(f"{pair_key}_YT_CLIENT_SECRET")
        or (env_clean("BOUNCY_YT_CLIENT_SECRET") if pair_norm == "pair2" else "")
        or env_clean("YT_CLIENT_SECRET")
        or yt_client.get("client_secret")
    )
    split_rtok = (
        pair_cfg.get("yt_refresh_token")
        or env_clean(f"{pair_key}_YT_REFRESH_TOKEN")
        or (env_clean("BOUNCY_YT_REFRESH_TOKEN") if pair_norm == "pair2" else "")
        or env_clean("YT_REFRESH_TOKEN")
    )

    if not yt_tok and split_rtok:
        yt_tok = {"refresh_token": split_rtok}

    if yt_tok:
        yt_tok = dict(yt_tok)
        if split_cid:
            yt_tok.setdefault("client_id", split_cid)
        if split_csec:
            yt_tok.setdefault("client_secret", split_csec)
        if split_rtok:
            yt_tok.setdefault("refresh_token", split_rtok)

    ig_user_id = str(
        pair_cfg.get("ig_user_id")
        or env_clean(f"{pair_key}_IG_USER_ID")
        or (env_clean("BOUNCY_IG_USER_ID") if pair_norm == "pair2" else "")
        or (env_clean("IG_USER_ID") if pair_norm == "pair1" else "")
        or ""
    ).strip()

    ig_access_token = str(
        pair_cfg.get("ig_access_token")
        or env_clean(f"{pair_key}_IG_ACCESS_TOKEN")
        or (env_clean("BOUNCY_IG_ACCESS_TOKEN") if pair_norm == "pair2" else "")
        or (env_clean("IG_ACCESS_TOKEN") if pair_norm == "pair1" else "")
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


def _classify_yt_video_type(title, duration_sec, tags):
    t_lower = str(title or "").lower()
    tag_str = " ".join(str(x).lower() for x in (tags or []))
    if "#short" in t_lower or "#short" in tag_str or (0 < duration_sec <= 60):
        return "short"
    if duration_sec > 60:
        return "long_form"
    return "short"


def _fetch_yt_video_comments(video_id, headers):
    api_key = env_clean("YOUTUBE_API_KEY") or env_clean("GOOGLE_API_KEY")
    params = {
        "part": "snippet",
        "videoId": video_id,
        "maxResults": 10,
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


def _compute_yt_summary(videos):
    total_vids = len(videos)
    total_views = sum(safe_int(v.get("views")) for v in videos)
    total_likes = sum(safe_int(v.get("likes")) for v in videos)
    total_comments = sum(safe_int(v.get("comments")) for v in videos)
    views_list = [safe_int(v.get("views")) for v in videos]

    by_type = {}
    by_privacy = {}
    for v in videos:
        vtype = v.get("video_type") or "unknown"
        priv = v.get("privacy") or "unknown"
        by_privacy[priv] = by_privacy.get(priv, 0) + 1

        bucket = by_type.setdefault(
            vtype,
            {"count": 0, "total_views": 0, "total_likes": 0, "total_comments": 0, "views_list": []},
        )
        vw = safe_int(v.get("views"))
        lk = safe_int(v.get("likes"))
        cm = safe_int(v.get("comments"))
        bucket["count"] += 1
        bucket["total_views"] += vw
        bucket["total_likes"] += lk
        bucket["total_comments"] += cm
        bucket["views_list"].append(vw)

    by_type_clean = {}
    for vtype, b in by_type.items():
        cnt = max(1, b["count"])
        by_type_clean[vtype] = {
            "count": b["count"],
            "total_views": b["total_views"],
            "avg_views": round(b["total_views"] / cnt, 1),
            "median_views": round(median(b["views_list"]), 1) if b["views_list"] else 0,
            "total_likes": b["total_likes"],
            "total_comments": b["total_comments"],
            "avg_like_rate_pct": round((b["total_likes"] / max(1, b["total_views"])) * 100.0, 2)
            if b["total_views"]
            else 0.0,
        }

    ranked = sorted(videos, key=lambda x: safe_int(x.get("views")), reverse=True)
    top_5 = [
        {
            "youtube_video_id": v.get("youtube_video_id", ""),
            "title": v.get("title", ""),
            "video_type": v.get("video_type", ""),
            "published_at": v.get("published_at", ""),
            "views": safe_int(v.get("views")),
            "likes": safe_int(v.get("likes")),
            "comments": safe_int(v.get("comments")),
            "like_rate_pct": v.get("like_rate_pct", 0.0),
            "avg_view_percentage": (v.get("analytics_window") or {}).get("avg_view_percentage"),
        }
        for v in ranked[:5]
    ]
    bottom_5 = [
        {
            "youtube_video_id": v.get("youtube_video_id", ""),
            "title": v.get("title", ""),
            "video_type": v.get("video_type", ""),
            "published_at": v.get("published_at", ""),
            "views": safe_int(v.get("views")),
            "likes": safe_int(v.get("likes")),
            "comments": safe_int(v.get("comments")),
            "like_rate_pct": v.get("like_rate_pct", 0.0),
            "avg_view_percentage": (v.get("analytics_window") or {}).get("avg_view_percentage"),
        }
        for v in list(reversed(ranked[-5:]))
    ]

    return {
        "total_videos_analyzed": total_vids,
        "total_views_sum": total_views,
        "avg_views_per_video": round(total_views / max(1, total_vids), 1) if total_vids else 0,
        "median_views_per_video": round(median(views_list), 1) if views_list else 0,
        "total_likes_sum": total_likes,
        "total_comments_sum": total_comments,
        "overall_like_rate_pct": round((total_likes / max(1, total_views)) * 100.0, 2) if total_views else 0.0,
        "by_video_type": by_type_clean,
        "by_privacy": by_privacy,
        "top_5_by_views": top_5,
        "bottom_5_by_views": bottom_5,
    }


def collect_youtube_insights(yt_tok, known_yt_ids=None, lookback_days=28, max_videos=200):
    if not yt_tok:
        return {
            "status": "missing_credentials",
            "error": "No YouTube OAuth token JSON configured for this pair in Repo 1 GitHub Secrets.",
            "videos_fetched": 0,
            "videos": [],
        }

    access_token = refresh_youtube_access_token(yt_tok)
    headers = {"Authorization": f"Bearer {access_token}"}
    warnings = []

    channel_info = {}
    uploads_playlist_id = ""
    video_ids = []
    max_limit = max(1, int(max_videos))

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
        warnings.append(f"channels?mine=true returned {ch_res.status_code} (add youtube.readonly scope for full playlist)")

    # Paginate uploads playlist so ALL past channel videos/shorts are collected
    if uploads_playlist_id:
        page_token = ""
        seen_tokens = set()
        while len(video_ids) < max_limit:
            params = {
                "part": "contentDetails",
                "playlistId": uploads_playlist_id,
                "maxResults": min(50, max_limit - len(video_ids)),
            }
            if page_token:
                params["pageToken"] = page_token
            pl_res = requests.get(
                f"{URL_GOOGLE_API}/youtube/v3/playlistItems",
                headers=headers,
                params=params,
                timeout=20,
            )
            if pl_res.status_code != 200:
                warnings.append(f"playlistItems returned {pl_res.status_code}")
                break
            pl_json = pl_res.json()
            for item in pl_json.get("items") or []:
                vid = (item.get("contentDetails") or {}).get("videoId")
                if vid and vid not in video_ids:
                    video_ids.append(vid)
            next_tok = pl_json.get("nextPageToken") or ""
            if not next_tok or next_tok in seen_tokens:
                break
            seen_tokens.add(next_tok)
            page_token = next_tok

    for kv in known_yt_ids or []:
        if kv and kv not in video_ids and len(video_ids) < max_limit:
            video_ids.append(kv)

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
                dur_sec = _parse_iso_duration_sec(cdet.get("duration"))
                tags = (snip.get("tags") or [])[:12]
                title = snip.get("title", "")
                vtype = _classify_yt_video_type(title, dur_sec, tags)
                sample_comments = _fetch_yt_video_comments(vid, headers) if comm_cnt > 0 else []
                videos_map[vid] = {
                    "youtube_video_id": vid,
                    "url": f"{URL_YT_WATCH}/shorts/{vid}" if vtype == "short" else f"{URL_YT_WATCH}/watch?v={vid}",
                    "video_type": vtype,
                    "title": title,
                    "published_at": snip.get("publishedAt", ""),
                    "privacy": st.get("privacyStatus", ""),
                    "duration_sec": dur_sec,
                    "tags": tags,
                    "views": views,
                    "likes": likes,
                    "comments": comm_cnt,
                    "like_rate_pct": round((likes / max(1, views)) * 100.0, 2) if views else 0.0,
                    "viewer_comments": sample_comments,
                }

    end_dt = datetime.now(timezone.utc).date()
    start_dt = end_dt - timedelta(days=max(1, int(lookback_days)))
    analytics_summary = {}
    analytics_lifetime_summary = {}
    retention_available = False

    # Lookback window channel analytics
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

        # Lifetime channel analytics
        ch_pub = (channel_info.get("published_at") or "2020-01-01")[:10]
        an_life = requests.get(
            f"{URL_YT_ANALYTICS}/v2/reports",
            headers=headers,
            params={
                "ids": "channel==MINE",
                "startDate": ch_pub,
                "endDate": end_dt.isoformat(),
                "metrics": "views,estimatedMinutesWatched,averageViewDuration,averageViewPercentage,likes,comments,shares,subscribersGained",
            },
            timeout=25,
        )
        if an_life.status_code == 200:
            ld = an_life.json()
            l_cols = [c.get("name") for c in (ld.get("columnHeaders") or [])]
            l_rows = ld.get("rows") or []
            if l_rows and l_cols:
                analytics_lifetime_summary = dict(zip(l_cols, l_rows[0]))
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
            "maxResults": min(200, max_limit),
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

    computed_summary = _compute_yt_summary(ordered_videos)

    return {
        "status": "ok",
        "lookback_days": int(lookback_days),
        "retention_data_available": retention_available,
        "channel": channel_info,
        "analytics_window_summary": analytics_summary,
        "analytics_lifetime_summary": analytics_lifetime_summary,
        "computed_summary": computed_summary,
        "videos_fetched": len(ordered_videos),
        "videos": ordered_videos,
        "warnings": warnings,
    }


def _fetch_ig_media_insights(graph_base, media_id, media_product_type, access_token):
    prod = str(media_product_type or "REELS").upper()
    if prod == "REELS":
        metric_list = [
            "views",
            "reach",
            "saved",
            "shares",
            "likes",
            "comments",
            "ig_reels_avg_watch_time",
            "ig_reels_video_view_total_time",
        ]
    elif prod == "STORY":
        metric_list = ["views", "reach", "shares", "replies"]
    else:
        # FEED (IMAGE, VIDEO, CAROUSEL_ALBUM) — avoid Reels-only watch-time metrics that trigger 400
        metric_list = ["views", "reach", "saved", "shares", "likes", "comments"]

    r = requests.get(
        f"{graph_base}/{media_id}/insights",
        params={"metric": ",".join(metric_list), "access_token": access_token},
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

    for single in metric_list:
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
        params={"fields": "text", "limit": 10, "access_token": access_token},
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


def _compute_ig_summary(media_list):
    total_items = len(media_list)
    total_views = sum(safe_int(m.get("views")) for m in media_list)
    total_reach = sum(safe_int(m.get("reach")) for m in media_list)
    total_likes = sum(safe_int(m.get("likes")) for m in media_list)
    total_comments = sum(safe_int(m.get("comments")) for m in media_list)
    total_shares = sum(safe_int(m.get("shares")) for m in media_list)
    total_saved = sum(safe_int(m.get("saved")) for m in media_list)

    watch_vals = [safe_float(m.get("avg_watch_time_sec")) for m in media_list if safe_float(m.get("avg_watch_time_sec")) > 0]
    views_list = [safe_int(m.get("views")) for m in media_list]

    by_format = {}
    for m in media_list:
        fmt = f"{m.get('media_product_type') or 'UNKNOWN'}:{m.get('media_type') or 'UNKNOWN'}"
        b = by_format.setdefault(
            fmt,
            {
                "count": 0,
                "total_views": 0,
                "total_reach": 0,
                "total_likes": 0,
                "total_comments": 0,
                "total_shares": 0,
                "total_saved": 0,
                "watch_times": [],
            },
        )
        b["count"] += 1
        b["total_views"] += safe_int(m.get("views"))
        b["total_reach"] += safe_int(m.get("reach"))
        b["total_likes"] += safe_int(m.get("likes"))
        b["total_comments"] += safe_int(m.get("comments"))
        b["total_shares"] += safe_int(m.get("shares"))
        b["total_saved"] += safe_int(m.get("saved"))
        if safe_float(m.get("avg_watch_time_sec")) > 0:
            b["watch_times"].append(safe_float(m.get("avg_watch_time_sec")))

    by_format_clean = {}
    for fmt, b in by_format.items():
        denom = max(1, b["total_reach"] or b["total_views"])
        by_format_clean[fmt] = {
            "count": b["count"],
            "total_views": b["total_views"],
            "avg_views": round(b["total_views"] / max(1, b["count"]), 1),
            "total_reach": b["total_reach"],
            "total_likes": b["total_likes"],
            "total_comments": b["total_comments"],
            "total_shares": b["total_shares"],
            "total_saved": b["total_saved"],
            "save_rate_pct": round((b["total_saved"] / denom) * 100.0, 2) if (b["total_reach"] or b["total_views"]) else 0.0,
            "share_rate_pct": round((b["total_shares"] / denom) * 100.0, 2) if (b["total_reach"] or b["total_views"]) else 0.0,
            "avg_watch_time_sec": round(sum(b["watch_times"]) / len(b["watch_times"]), 2) if b["watch_times"] else 0.0,
        }

    ranked = sorted(media_list, key=lambda x: safe_int(x.get("views") or x.get("reach")), reverse=True)
    top_5 = [
        {
            "instagram_media_id": m.get("instagram_media_id", ""),
            "permalink": m.get("permalink", ""),
            "format": f"{m.get('media_product_type', '')}:{m.get('media_type', '')}",
            "timestamp": m.get("timestamp", ""),
            "caption_preview": str(m.get("caption") or "")[:90],
            "views": safe_int(m.get("views")),
            "reach": safe_int(m.get("reach")),
            "likes": safe_int(m.get("likes")),
            "shares": safe_int(m.get("shares")),
            "saved": safe_int(m.get("saved")),
            "avg_watch_time_sec": m.get("avg_watch_time_sec", 0.0),
        }
        for m in ranked[:5]
    ]
    bottom_5 = [
        {
            "instagram_media_id": m.get("instagram_media_id", ""),
            "permalink": m.get("permalink", ""),
            "format": f"{m.get('media_product_type', '')}:{m.get('media_type', '')}",
            "timestamp": m.get("timestamp", ""),
            "caption_preview": str(m.get("caption") or "")[:90],
            "views": safe_int(m.get("views")),
            "reach": safe_int(m.get("reach")),
            "likes": safe_int(m.get("likes")),
            "shares": safe_int(m.get("shares")),
            "saved": safe_int(m.get("saved")),
            "avg_watch_time_sec": m.get("avg_watch_time_sec", 0.0),
        }
        for m in list(reversed(ranked[-5:]))
    ]

    denom_all = max(1, total_reach or total_views)
    return {
        "total_media_analyzed": total_items,
        "total_views_sum": total_views,
        "avg_views_per_post": round(total_views / max(1, total_items), 1) if total_items else 0,
        "median_views_per_post": round(median(views_list), 1) if views_list else 0,
        "total_reach_sum": total_reach,
        "total_likes_sum": total_likes,
        "total_comments_sum": total_comments,
        "total_shares_sum": total_shares,
        "total_saved_sum": total_saved,
        "overall_save_rate_pct": round((total_saved / denom_all) * 100.0, 2) if (total_reach or total_views) else 0.0,
        "overall_share_rate_pct": round((total_shares / denom_all) * 100.0, 2) if (total_reach or total_views) else 0.0,
        "overall_avg_watch_time_sec": round(sum(watch_vals) / len(watch_vals), 2) if watch_vals else 0.0,
        "by_media_format": by_format_clean,
        "top_5_by_views": top_5,
        "bottom_5_by_views": bottom_5,
    }


def collect_instagram_insights(ig_user_id, ig_access_token, lookback_days=28, max_videos=200):
    if not ig_user_id or not ig_access_token:
        return {
            "status": "missing_credentials",
            "error": "No Instagram User ID or Access Token configured for this pair in Repo 1 GitHub Secrets.",
            "media_fetched": 0,
            "media": [],
        }

    is_ig_login = ig_access_token.startswith("IG")
    graph_host = URL_IG_GRAPH if is_ig_login else URL_FB_GRAPH
    graph_base = f"{graph_host}/{IG_API_VERSION}"
    warnings = []
    max_limit = max(1, int(max_videos))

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

    # Paginate /{ig_user_id}/media to fetch ALL past Reels, Videos, Carousels & Image posts
    media_items = []
    next_url = f"{graph_base}/{ig_user_id}/media"
    next_params = {
        "fields": "id,caption,media_type,media_product_type,permalink,timestamp,like_count,comments_count",
        "limit": min(50, max_limit),
        "access_token": ig_access_token,
    }
    seen_pages = set()
    while next_url and len(media_items) < max_limit:
        if next_url in seen_pages:
            break
        seen_pages.add(next_url)
        media_res = requests.get(next_url, params=next_params, timeout=25)
        if media_res.status_code != 200:
            raise RuntimeError(f"Instagram media list failed ({media_res.status_code}): {media_res.text[:260]}")
        m_json = media_res.json()
        for item in m_json.get("data") or []:
            if len(media_items) < max_limit:
                media_items.append(item)
        next_url = ((m_json.get("paging") or {}).get("next")) or ""
        next_params = None  # paging.next already embeds query params + access_token

    reels_out = []
    for m in media_items:
        mid = m.get("id", "")
        prod_type = m.get("media_product_type", "")
        ins = _fetch_ig_media_insights(graph_base, mid, prod_type, ig_access_token) if mid else {}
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
            "media_product_type": prod_type,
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

    computed_summary = _compute_ig_summary(reels_out)

    return {
        "status": "ok",
        "lookback_days": int(lookback_days),
        "account": account_info,
        "account_window_summary": account_window,
        "computed_summary": computed_summary,
        "media_fetched": len(reels_out),
        "media": reels_out,
        "warnings": warnings,
    }


def enrich_with_pravaah_metadata(state, channel_pair, yt_report, ig_report):
    by_yt_id = {}
    by_ig_id = {}
    by_title = {}

    if channel_pair == "pair2":
        bouncy_list = state.get("bouncy_history") or []
        for item in bouncy_list:
            if not isinstance(item, dict):
                continue
            meta = {
                "video_id": item.get("id", ""),
                "signature": item.get("signature", ""),
                "concept_title": item.get("title") or item.get("signature") or "",
                "cli_command": item.get("cli_command", ""),
            }
            if item.get("yt_video_id"):
                by_yt_id[item["yt_video_id"]] = meta
            if item.get("ig_media_id"):
                by_ig_id[item["ig_media_id"]] = meta
            norm_t = re.sub(r"[^a-z0-9]+", " ", meta["concept_title"].lower()).strip()
            if norm_t:
                by_title[norm_t] = meta
    else:
        store_room = (state.get("store_room") or {}).get(channel_pair) or []
        queues = (state.get("prompt_queues") or {}).get(channel_pair) or []
        prompt_by_id = {q.get("prompt_id"): q for q in queues if isinstance(q, dict) and q.get("prompt_id")}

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
                "production_mode": item.get("production_mode") or p_spec.get("production_mode") or "",
                "generation_mode": item.get("generation_mode") or "",
                "pillar": item.get("pillar") or p_spec.get("pillar") or "",
                "flux_shots": item.get("flux_shots"),
                "hook_line": item.get("hook_line") or p_spec.get("hook_line") or "",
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


IST_OFFSET = timedelta(hours=5, minutes=30)


def _parse_iso_to_ist(ts_str):
    s = str(ts_str or "").strip()
    if not s:
        return None
    try:
        # Handle +0000 (Instagram format) and Z (YouTube format)
        if s.endswith("Z"):
            s = s[:-1] + "+00:00"
        elif re.search(r"[+-]\d{4}$", s):
            s = s[:-5] + s[-5:-2] + ":" + s[-2:]
        dt = datetime.fromisoformat(s)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone(IST_OFFSET))
    except Exception:
        return None


def _compute_ist_timing_matrix(items, ts_key="published_at", views_key="views", likes_key="likes", ret_getter=None):
    """Groups videos/reels by 3-hour IST posting window to prove which upload times drive views."""
    buckets = {}
    for item in items or []:
        dt_ist = _parse_iso_to_ist(item.get(ts_key))
        if not dt_ist:
            continue
        slot_start = (dt_ist.hour // 3) * 3
        slot_end = slot_start + 3
        label = f"{slot_start:02d}:00-{slot_end:02d}:00 IST"
        b = buckets.setdefault(label, {"count": 0, "views": [], "likes": [], "ret": [], "hours": []})
        vw = safe_int(item.get(views_key))
        lk = safe_int(item.get(likes_key))
        b["count"] += 1
        b["views"].append(vw)
        b["likes"].append(lk)
        b["hours"].append(f"{dt_ist.hour:02d}:{dt_ist.minute:02d}")
        if ret_getter:
            rv = ret_getter(item)
            if rv is not None and rv > 0:
                b["ret"].append(float(rv))

    out = []
    for slot, b in buckets.items():
        tot_v = sum(b["views"])
        tot_l = sum(b["likes"])
        out.append({
            "ist_window": slot,
            "count": b["count"],
            "avg_views": round(tot_v / max(1, b["count"]), 1),
            "median_views": round(median(b["views"]), 1) if b["views"] else 0,
            "max_views": max(b["views"]) if b["views"] else 0,
            "avg_likes": round(tot_l / max(1, b["count"]), 1),
            "like_rate_pct": round((tot_l / max(1, tot_v)) * 100.0, 2) if tot_v else 0.0,
            "avg_retention_or_watch": round(sum(b["ret"]) / len(b["ret"]), 2) if b["ret"] else None,
        })
    out.sort(key=lambda x: (x["median_views"], x["avg_views"]), reverse=True)
    return out


def _compute_duration_matrix(videos):
    buckets = {}
    for v in videos or []:
        d = safe_int(v.get("duration_sec"))
        if d <= 0:
            continue
        if d <= 15:
            lbl = "<=15s"
        elif d <= 18:
            lbl = "16-18s"
        elif d <= 22:
            lbl = "19-22s"
        elif d <= 30:
            lbl = "23-30s"
        else:
            lbl = ">30s"
        b = buckets.setdefault(lbl, {"count": 0, "views": [], "ret": []})
        b["count"] += 1
        b["views"].append(safe_int(v.get("views")))
        rv = (v.get("analytics_window") or {}).get("avg_view_percentage")
        if rv is not None and float(rv) > 0:
            b["ret"].append(float(rv))
    return {
        k: {
            "count": b["count"],
            "avg_views": round(sum(b["views"]) / max(1, b["count"]), 1),
            "median_views": round(median(b["views"]), 1) if b["views"] else 0,
            "avg_retention_pct": round(sum(b["ret"]) / len(b["ret"]), 2) if b["ret"] else None,
        }
        for k, b in buckets.items()
    }


def _extract_cli_flag(cmd, flag):
    m = re.search(rf"(?:^|\s)--{re.escape(flag)}(?:=|\s+)(\"[^\"]+\"|'[^']+'|\S+)", str(cmd or ""))
    return m.group(1).strip("\"'").lower() if m else ""


def _compute_bouncy_feature_matrix(yt_videos):
    """Correlates Pair 2 Bouncy CLI parameters (theme, shape, sounds, ball-style, physics) against YouTube views."""
    dims = ("theme", "shape", "sounds", "ball-style", "physics", "bg-style")
    stats = {d: {} for d in dims}
    for v in yt_videos or []:
        cmd = (v.get("pravaah_meta") or {}).get("cli_command") or ""
        if not cmd:
            continue
        vw = safe_int(v.get("views"))
        lk = safe_int(v.get("likes"))
        for d in dims:
            val = _extract_cli_flag(cmd, d)
            if not val and d == "shape" and "--polygon" in cmd:
                val = "custom_polygon"
            if not val:
                continue
            b = stats[d].setdefault(val, {"count": 0, "views": [], "likes": []})
            b["count"] += 1
            b["views"].append(vw)
            b["likes"].append(lk)

    out = {}
    for d, mapping in stats.items():
        if not mapping:
            continue
        rows = []
        for val, b in mapping.items():
            tv = sum(b["views"])
            tl = sum(b["likes"])
            rows.append({
                "value": val,
                "count": b["count"],
                "avg_views": round(tv / max(1, b["count"]), 1),
                "median_views": round(median(b["views"]), 1),
                "like_rate_pct": round((tl / max(1, tv)) * 100.0, 2) if tv else 0.0,
            })
        rows.sort(key=lambda x: (x["median_views"], x["avg_views"]), reverse=True)
        out[d] = rows
    return out


def _compute_pair1_creative_matrix(yt_videos, ig_media):
    """Deterministic Pair 1 creative attribution: correlates Mind Lab pillar / legacy archetype, hook style & velocity against views."""
    now_utc = datetime.now(timezone.utc)
    archetype_rules = [
        ("dark_psychology", r"dark psychology|manipulat|isolat|narciss|silent|respect|control|toxic|politely|respect"),
        ("interactive_mind_test", r"test|stare|illusion|blink|dot|brain.*lie|seconds|hear|optical|reflex|perception"),
        ("neuroscience_habit", r"dopamine|cortisol|brain|sleep|3 am|phone|habit|willpower|procrastin|memory|neuro"),
        ("social_body_language", r"body language|lips|eye contact|silence|conversation|friend|text|seen|ghost|social"),
        ("cognitive_bias_paradox", r"bias|paradox|effect|trick|casino|game theory|decision|trap|rule"),
        ("legacy_physics_ring", r"ring|escape|lock|slotted|concentric|orbit|spiral|race|plinko|funnel|pendulum|piston|valve"),
    ]
    by_arch = {}
    velocity_rows = []
    for v in yt_videos or []:
        title = str(v.get("title") or "")
        meta = (v.get("pravaah_meta") or {})
        blob = f"{title} {meta.get('pillar', '')} {meta.get('director_notes', '')} {meta.get('prompt_id', '')}".lower()
        arch = "other_mind"
        for name, pat in archetype_rules:
            if re.search(pat, blob):
                arch = name
                break
        vw = safe_int(v.get("views"))
        lk = safe_int(v.get("likes"))
        cm = safe_int(v.get("comments"))
        ret = (v.get("analytics_window") or {}).get("avg_view_percentage")
        b = by_arch.setdefault(arch, {"count": 0, "views": [], "likes": [], "comments": [], "rets": []})
        b["count"] += 1
        b["views"].append(vw)
        b["likes"].append(lk)
        b["comments"].append(cm)
        if ret is not None:
            b["rets"].append(float(ret))
        try:
            pub_dt = datetime.fromisoformat(str(v.get("published_at") or "").replace("Z", "+00:00"))
            age_h = max(1.0, (now_utc - pub_dt).total_seconds() / 3600.0)
            if age_h <= 24.0 * 7:
                velocity_rows.append({"id": v.get("youtube_video_id"), "title": title[:65], "arch": arch, "views": vw, "views_per_hr": round(vw / age_h, 1)})
        except Exception:
            pass

    arch_rows = []
    for name, b in by_arch.items():
        tv = sum(b["views"])
        arch_rows.append({
            "archetype": name,
            "count": b["count"],
            "avg_views": round(tv / max(1, b["count"]), 1),
            "median_views": round(median(b["views"]), 1),
            "avg_retention_pct": round(sum(b["rets"]) / len(b["rets"]), 1) if b["rets"] else None,
            "total_comments": sum(b["comments"]),
            "like_rate_pct": round((sum(b["likes"]) / max(1, tv)) * 100.0, 2) if tv else 0.0,
        })
    arch_rows.sort(key=lambda x: (x["median_views"], x["avg_views"]), reverse=True)
    velocity_rows.sort(key=lambda x: x["views_per_hr"], reverse=True)

    ig_with_q = [safe_int(m.get("views")) for m in (ig_media or []) if "?" in str(m.get("caption") or "")]
    ig_no_q = [safe_int(m.get("views")) for m in (ig_media or []) if "?" not in str(m.get("caption") or "")]
    return {
        "by_physics_archetype": arch_rows,
        "top_7d_velocity": velocity_rows[:5],
        "ig_question_hook_vs_statement": {
            "with_question_count": len(ig_with_q),
            "with_question_avg_views": round(sum(ig_with_q) / len(ig_with_q), 1) if ig_with_q else 0.0,
            "without_question_count": len(ig_no_q),
            "without_question_avg_views": round(sum(ig_no_q) / len(ig_no_q), 1) if ig_no_q else 0.0,
        },
    }


def _compute_platform_health(yt_data, ig_data):
    issues = []
    yt_ok = yt_data.get("status") == "ok"
    ig_ok = ig_data.get("status") == "ok"
    if not yt_ok:
        issues.append(f"YouTube insights {yt_data.get('status')}: {yt_data.get('error')}")
    elif not yt_data.get("retention_data_available"):
        issues.append("YouTube Analytics retention unavailable (likely 403 - missing yt-analytics.readonly scope)")
    if not ig_ok:
        issues.append(f"Instagram insights {ig_data.get('status')}: {ig_data.get('error')}")
    else:
        ig_sum = ig_data.get("computed_summary") or {}
        if ig_sum.get("total_media_analyzed", 0) > 0 and ig_sum.get("total_views_sum", 0) == 0 and ig_sum.get("total_reach_sum", 0) == 0:
            issues.append("Instagram views & reach are 0 across all posts (token likely missing instagram_manage_insights permission or insights endpoint restricted)")
    return {
        "youtube_ok": yt_ok,
        "youtube_retention_ok": bool(yt_data.get("retention_data_available")),
        "instagram_ok": ig_ok,
        "instagram_insights_ok": ig_ok and not any("views & reach are 0" in x for x in issues),
        "issues": issues,
    }


PAIR1_MIND_LAB_PIVOT_UTC = datetime(2026, 12, 21, 19, 45, 0, tzinfo=timezone.utc)


def _is_pair1_vc_bouncing(item):
    meta = (item.get("pravaah_meta") or {}) if isinstance(item, dict) else {}
    if str(meta.get("production_mode") or "").lower() == "vc_bouncing_60fps":
        return True
    if "vc_bouncing" in str(meta.get("generation_mode") or "").lower():
        return True
    if str(meta.get("pillar") or "").lower() == "vc_bouncing" or meta.get("vc_command"):
        return True
    return False


def _is_pair1_harmonic_sculpture(item):
    meta = (item.get("pravaah_meta") or {}) if isinstance(item, dict) else {}
    if str(meta.get("production_mode") or "").lower() == "harmonic_sculpture_60fps":
        return True
    if "harmonic_sculpture" in str(meta.get("generation_mode") or "").lower():
        return True
    if str(meta.get("pillar") or "").lower() == "harmonic_sculpture":
        return True
    return False


def _is_pair1_satisfy_sim(item):
    meta = (item.get("pravaah_meta") or {}) if isinstance(item, dict) else {}
    if str(meta.get("production_mode") or "").lower() == "satisfy_sim_60fps":
        return True
    if "satisfy_sim" in str(meta.get("generation_mode") or "").lower():
        return True
    if str(meta.get("pillar") or "").lower() == "satisfy_physics":
        return True
    return False


def _is_pair1_cinema_flux(item):
    meta = (item.get("pravaah_meta") or {}) if isinstance(item, dict) else {}
    if str(meta.get("production_mode") or "").lower() == "cinema_flux_60fps":
        return True
    if "cinema_flux" in str(meta.get("generation_mode") or "").lower():
        return True
    try:
        return int(meta.get("flux_shots") or 0) > 0
    except Exception:
        return False


def _is_pair1_post_pivot(item, ts_key="published_at"):
    if _is_pair1_cinema_flux(item):
        return True
    meta = (item.get("pravaah_meta") or {}) if isinstance(item, dict) else {}
    if str(meta.get("production_mode") or "").lower() == "cinema_mind_60fps":
        return True
    if "cinema_mind" in str(meta.get("generation_mode") or "").lower():
        return True
    raw_ts = str((item or {}).get(ts_key) or "").strip()
    if raw_ts:
        try:
            dt = datetime.fromisoformat(raw_ts.replace("Z", "+00:00"))
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            if dt >= PAIR1_MIND_LAB_PIVOT_UTC:
                return True
        except Exception:
            pass
    return False


def _pair1_era(item, ts_key="published_at"):
    """Era tag: vc_bouncing_60fps (ACTIVE video_creator.py) / retired_mind_lab / pre_pivot_legacy."""
    if _is_pair1_vc_bouncing(item):
        return "vc_bouncing_60fps"
    if _is_pair1_harmonic_sculpture(item) or _is_pair1_satisfy_sim(item) or _is_pair1_cinema_flux(item) or _is_pair1_post_pivot(item, ts_key):
        return "retired_mind_lab"
    return "pre_pivot_legacy"


def _era_stats(items, views_key="views", ret_getter=None, dur_key=None):
    n = len(items)
    if not n:
        return {"count": 0}
    views = [float(i.get(views_key) or 0) for i in items]
    likes = [float(i.get("likes") or 0) for i in items]
    out = {
        "count": n,
        "total_views": int(sum(views)),
        "avg_views": round(sum(views) / n, 1),
        "max_views": int(max(views)),
        "avg_likes": round(sum(likes) / n, 2),
    }
    if ret_getter:
        rets = [float(r) for r in (ret_getter(i) for i in items) if r not in (None, "")]
        if rets:
            out["avg_retention_metric"] = round(sum(rets) / len(rets), 2)
    if dur_key:
        durs = [float(i.get(dur_key) or 0) for i in items if i.get(dur_key)]
        if durs:
            out["avg_duration_sec"] = round(sum(durs) / len(durs), 2)
    return out


def _build_llm_digest(yt_data, ig_data, channel_pair="pair1"):
    """Builds a compact, un-truncated digest of ALL videos/reels + IST timing & feature matrices."""
    yt_videos = yt_data.get("videos") or []
    ig_media = ig_data.get("media") or []

    yt_timing = _compute_ist_timing_matrix(
        yt_videos,
        ts_key="published_at",
        views_key="views",
        likes_key="likes",
        ret_getter=lambda v: (v.get("analytics_window") or {}).get("avg_view_percentage"),
    )
    ig_timing = _compute_ist_timing_matrix(
        ig_media,
        ts_key="timestamp",
        views_key="views",
        likes_key="likes",
        ret_getter=lambda m: m.get("avg_watch_time_sec"),
    )
    if channel_pair == "pair1":
        p1_vc_yt = [v for v in yt_videos if _pair1_era(v, "published_at") == "vc_bouncing_60fps"]
        p1_mind_yt = [v for v in yt_videos if _pair1_era(v, "published_at") == "retired_mind_lab"]
        p1_pre_yt = [v for v in yt_videos if _pair1_era(v, "published_at") == "pre_pivot_legacy"]
        p1_vc_ig = [m for m in ig_media if _pair1_era(m, "timestamp") == "vc_bouncing_60fps"]
        p1_mind_ig = [m for m in ig_media if _pair1_era(m, "timestamp") == "retired_mind_lab"]
        p1_pre_ig = [m for m in ig_media if _pair1_era(m, "timestamp") == "pre_pivot_legacy"]
        duration_matrix = (
            _compute_duration_matrix(p1_vc_yt)
            if p1_vc_yt
            else [{"note": "0 vc_bouncing_60fps (video_creator.py) YT uploads with metrics yet — fresh start! Evaluate future shapes, palettes, backgrounds, textures, floors & sounds strictly from video_creator.py runs."}]
        )
        era_summary = {
            "vc_bouncing_60fps": {
                "youtube": _era_stats(
                    p1_vc_yt,
                    ret_getter=lambda v: (v.get("analytics_window") or {}).get("avg_view_percentage"),
                    dur_key="duration_sec",
                ),
                "instagram": _era_stats(
                    p1_vc_ig,
                    ret_getter=lambda m: m.get("avg_watch_time_sec"),
                ),
            },
            "retired_mind_lab": {
                "youtube": _era_stats(
                    p1_mind_yt,
                    ret_getter=lambda v: (v.get("analytics_window") or {}).get("avg_view_percentage"),
                    dur_key="duration_sec",
                ),
                "instagram": _era_stats(
                    p1_mind_ig,
                    ret_getter=lambda m: m.get("avg_watch_time_sec"),
                ),
            },
            "pre_pivot_legacy_retired": {
                "youtube": _era_stats(
                    p1_pre_yt,
                    ret_getter=lambda v: (v.get("analytics_window") or {}).get("avg_view_percentage"),
                    dur_key="duration_sec",
                ),
                "instagram": _era_stats(
                    p1_pre_ig,
                    ret_getter=lambda m: m.get("avg_watch_time_sec"),
                ),
            },
            "satisfy_sim_yt_count": len(p1_sat_yt),
            "satisfy_sim_ig_count": len(p1_sat_ig),
            "retired_mind_lab_yt_count": len(p1_mind_yt),
            "pre_pivot_legacy_yt_count": len(p1_pre_yt),
        }
    else:
        duration_matrix = _compute_duration_matrix(yt_videos)
        era_summary = {}

    bouncy_features = _compute_bouncy_feature_matrix(yt_videos) if channel_pair == "pair2" else {}
    pair1_creative = _compute_pair1_creative_matrix(yt_videos, ig_media) if channel_pair == "pair1" else {}
    platform_health = _compute_platform_health(yt_data, ig_data)

    yt_compact = {
        "status": yt_data.get("status"),
        "error": yt_data.get("error"),
        "retention_data_available": yt_data.get("retention_data_available"),
        "channel": yt_data.get("channel"),
        "analytics_window_summary": yt_data.get("analytics_window_summary"),
        "analytics_lifetime_summary": yt_data.get("analytics_lifetime_summary"),
        "computed_summary": yt_data.get("computed_summary"),
        "ist_posting_time_performance": yt_timing,
        "duration_performance": duration_matrix,
        **({"pair1_era_split": era_summary} if era_summary else {}),
        "bouncy_feature_performance": bouncy_features,
        "pair1_creative_attribution": pair1_creative,
        "warnings": yt_data.get("warnings"),
        "all_videos": [
            {
                "id": v.get("youtube_video_id"),
                "type": v.get("video_type"),
                **({"era": _pair1_era(v, "published_at"), "engine": (v.get("pravaah_meta") or {}).get("production_mode") or ""} if channel_pair == "pair1" else {}),
                "title": v.get("title"),
                "pub_utc": str(v.get("published_at") or "")[:19],
                "pub_ist": _parse_iso_to_ist(v.get("published_at")).strftime("%Y-%m-%d %H:%M IST") if _parse_iso_to_ist(v.get("published_at")) else "",
                "dur_s": v.get("duration_sec"),
                "views": v.get("views"),
                "likes": v.get("likes"),
                "comm": v.get("comments"),
                "like_pct": v.get("like_rate_pct"),
                "ret_pct": (v.get("analytics_window") or {}).get("avg_view_percentage"),
                "avg_dur_s": (v.get("analytics_window") or {}).get("avg_view_duration_sec"),
                "shares": (v.get("analytics_window") or {}).get("shares"),
                "subs": (v.get("analytics_window") or {}).get("subscribers_gained"),
                "meta": (v.get("pravaah_meta") or {}).get("signature") or (v.get("pravaah_meta") or {}).get("pillar") or (v.get("pravaah_meta") or {}).get("director_notes") or "",
                "comments_sample": v.get("viewer_comments") or [],
            }
            for v in yt_videos
        ],
    }

    ig_compact = {
        "status": ig_data.get("status"),
        "error": ig_data.get("error"),
        "account": ig_data.get("account"),
        "account_window_summary": ig_data.get("account_window_summary"),
        "computed_summary": ig_data.get("computed_summary"),
        "ist_posting_time_performance": ig_timing,
        "warnings": ig_data.get("warnings"),
        "all_media": [
            {
                "id": m.get("instagram_media_id"),
                "fmt": f"{m.get('media_product_type')}:{m.get('media_type')}",
                **({"era": _pair1_era(m, "timestamp"), "engine": (m.get("pravaah_meta") or {}).get("production_mode") or ""} if channel_pair == "pair1" else {}),
                "pub_utc": str(m.get("timestamp") or "")[:19],
                "pub_ist": _parse_iso_to_ist(m.get("timestamp")).strftime("%Y-%m-%d %H:%M IST") if _parse_iso_to_ist(m.get("timestamp")) else "",
                "caption": str(m.get("caption") or "")[:90],
                "views": m.get("views"),
                "reach": m.get("reach"),
                "likes": m.get("likes"),
                "comm": m.get("comments"),
                "shares": m.get("shares"),
                "saved": m.get("saved"),
                "save_pct": m.get("save_rate_pct"),
                "share_pct": m.get("share_rate_pct"),
                "avg_watch_s": m.get("avg_watch_time_sec"),
                "meta": (m.get("pravaah_meta") or {}).get("signature") or (m.get("pravaah_meta") or {}).get("pillar") or (m.get("pravaah_meta") or {}).get("director_notes") or "",
                "comments_sample": m.get("viewer_comments") or [],
            }
            for m in ig_media
        ],
    }
    return yt_compact, ig_compact, {
        "yt_ist_timing": yt_timing,
        "ig_ist_timing": ig_timing,
        "duration_performance": duration_matrix,
        **({"pair1_era_split": era_summary} if era_summary else {}),
        "bouncy_feature_performance": bouncy_features,
        "pair1_creative_attribution": pair1_creative,
        "platform_health": platform_health,
    }


def derive_strategic_observations(engine, channel_pair, yt_data, ig_data, note="", brain_context=None):
    """Uses Gemini to derive strictly grounded, brutal cause-and-effect viral growth conclusions."""
    yt_digest, ig_digest, deterministic_matrices = _build_llm_digest(yt_data, ig_data, channel_pair=channel_pair)
    pair_label = (
        "Pair 1 (Oddly Satisfying 1080p 60fps Concentric Bead-Shape Bouncing Melodies powered by video_creator.py CLI — Zero On-Screen Text - @loop.smooth)"
        if channel_pair == "pair1"
        else ("Pair 2 (Bouncy 3D harmonic particle-sheet wave & polyphonic ASMR - @balls.bouncy)" if channel_pair == "pair2" else channel_pair)
    )

    bc = brain_context if isinstance(brain_context, dict) else {}
    active_rules = [str(r).strip() for r in (bc.get("self_rules") or []) if str(r).strip()][:16]
    active_kills = [str(k).strip() for k in (bc.get("kill_list") or []) if str(k).strip()][:10]
    dna_lift_text = str(bc.get("dna_lift_text") or "").strip()
    rules_block = ""
    if active_rules or active_kills:
        rules_block = (
            "\nACTIVE BRAIN SELF-RULES & CREATIVE BANS (MUST STRICTLY OBEY — NEVER CONTRADICT OR RE-INTRODUCE BANNED SOUNDS/STYLES):\n"
            + (f"- SELF RULES:\n  " + "\n  ".join(f"* {r}" for r in active_rules) + "\n" if active_rules else "")
            + (f"- CURRENT KILL LIST:\n  " + "\n  ".join(f"* {k}" for k in active_kills) + "\n" if active_kills else "")
            + "CRITICAL: If an active self_rule bans sharp/high-frequency/metallic/crystal/bell clinks or favors deep jelly/rubber/bubble/handpan/marimba acoustics, NEVER recommend banned sounds in `next_trend_analyzer_directive`, `winning_formulas`, or `creative_experiments` — even if an older historical video used them! Extract transferable pacing/contrast/timing lessons instead.\n"
        )
    dna_block = f"\nPAIR 1 VIDEO_CREATOR.PY DNA ATTRIBUTE LIFT TABLE:\n{dna_lift_text}\n" if (channel_pair == "pair1" and dna_lift_text) else ""

    pair_rules = (
        """PAIR 1 SPECIFIC CONSTRAINTS (@loop.smooth — `vc_bouncing_60fps` via `video_creator.py` CLI):
- Pair 1's FINAL locked engine is DK's `video_creator.py` (`vc_bouncing_60fps`): **1080x1920 @ 60 FPS** (1-try 720p60 fallback for both YT & IG), **25–35s**, **ZERO on-screen text**, customizable via exact CLI flags:
  - Shapes (`--shape`): presets (`tulip, circle, heart, star, flower, butterfly, infinity, leaf, drop, cloud`), parameterized (`polygon:N, star:N, flower:N`), alternating pairs (`"a|b"`), seeded `random --seed N`, custom math equations (`polar:r(t)`, `param:x(t);y(t)`), custom coordinates (`points:file.json`), or vector paths (`svg:file.svg`).
  - Colors: `--palette` (`rainbow, neon, pastel, fire, ocean, gold, candy, mono`) or custom `--colors "#hex1,#hex2,..."` with `--color-mode` (`ring, around, spin, alternate, beads`).
  - Environment: `--bg` (`default, solid:#hex, gradient:#top,#bot, radial:#in,#out`), `--texture` (`none, grain, stars, grid, dots, paper, waves, bokeh`), `--floor` (`#hex`), `--floor-shape` (`disc, square`).
  - Physics & Sound: `--rings, --size, --bead, --gap, --period, --spread, --height, --skip`, `--sound` (`kalimba, marimba, bell, glass, sharp, click, soft, body, deep, drum, 8bit, piano, pluck, harmonics:...`), `--scale` / `--root` / `--melody` / `--decay` / `--brightness` / `--reverb`.
- STRICT ERA ISOLATION (check `pair1_era_split` and each item's `era`):
  1. `era="vc_bouncing_60fps"`: THE ONLY ACTIVE PRODUCTION ENGINE. Judge shapes, palettes/colors, color-modes, backgrounds, textures, floors, sounds, scales/melodies, and 25–35s durations ONLY from `vc_bouncing_60fps` uploads and the DNA lift table!
  2. `era="retired_harmonic_sculpture"`, `era="retired_mind_lab"`, and `era="pre_pivot_legacy"`: COMPLETELY RETIRED. NEVER recommend legacy scripts, voiceovers, or on-screen text. Extract ONLY transferable IST posting-window, visual contrast, and audience engagement lessons from historical uploads.
- In `next_trend_analyzer_directive`, `winning_formulas`, and `creative_experiments`, double down on the highest-view `video_creator.py` **color schemes, color-modes, backgrounds, textures, floors, sound timbres/melodies & pacing** while maintaining 100% shape novelty (never repeating a video or CLI signature) and aligning creatively with the current time of year or live cultural moment."""
        if channel_pair == "pair1"
        else """PAIR 2 SPECIFIC CONSTRAINTS (@balls.bouncy — EXTENDED UNIQUENESS LAW):
- Pair 2 has 18 visual themes (`classic`, `neon-night`, `synthwave`, `candy`, `ocean`, `galaxy`, `sunset`, `forest`, `lava`, `ice`, `gold`, `pastel`, `monochrome`, `cyberpunk`, `aurora-ice`, `volcanic`, `emerald-matrix`, `vapor-sunset`), 33+ shapes + custom polygons, and 30 sound materials (including 10 deep jelly & tactile ASMR materials: `jelly`, `mochi`, `slime`, `handpan`, `bongo`, `tongue-drum`, `velvet`, `raindrop`, `bamboo`, `sub-marimba`, plus `rubber`, `bubble`, `thock`, `drum`, `boing`, `felt`, `marimba`, `wood`, `water`, `kalimba`, `piano`).
- NON-NEGOTIABLE UNIQUENESS RULE: A theme MUST NOT repeat within 10 videos and a shape MUST NOT repeat within 15 videos (ZERO on-screen text ever).
- NEVER write restrictive directives like "use ONLY neon-night or galaxy themes" or "use ONLY circle or star shapes" — that violates the uniqueness firewall!
- Instead, extract TRANSFERABLE winning traits (e.g., high-contrast dark luminous palettes, lush deep/warm non-sharp ASMR acoustics obeying active `self_rules`, optimal duration bracket, dynamic bounce/cloth pacing, prime IST windows) and direct Brain to apply those traits across FRESH, UNUSED themes and non-repeating shapes/custom polygons."""
    )

    prompt = f"""
You are Pravaah's Chief Viral Growth Scientist. You are BRUTALLY honest, obsessed with making channels go viral, and strictly grounded in data.
Analyze the COMPLETE YouTube and Instagram performance dataset below for "{pair_label}", including the pre-computed IST posting-time windows, duration brackets, and feature matrices.

OPTIONAL FOCUS NOTE: {note}

YOUTUBE COMPLETE DATASET (with IST timing & feature matrices):
{json.dumps(yt_digest, ensure_ascii=False)}

INSTAGRAM COMPLETE DATASET (with IST timing matrix):
{json.dumps(ig_digest, ensure_ascii=False)}

PLATFORM HEALTH DIAGNOSTICS:
{json.dumps(deterministic_matrices["platform_health"], ensure_ascii=False)}

{pair_rules}
{dna_block}
{rules_block}

STRICT TRUTHFULNESS & ANTI-HALLUCINATION RULES:
1. Every single number you cite MUST come verbatim from `computed_summary`, `ist_posting_time_performance`, `duration_performance`, `bouncy_feature_performance`, `channel`/`account`, or `all_videos`/`all_media` above. NEVER invent, estimate, or round up numbers.
2. If `status` is `missing_credentials` or `failed`, or if `retention_data_available` is `false`, or if IG views=0 due to permissions, state that explicitly and honestly.
3. Explicitly analyze:
   - WHAT CONTENT WORKED BEST & WHY (transferable visual contrast/energy, pacing, audio resonance, duration, title packaging)
   - WHAT FLOPPED & MUST BE KILLED IMMEDIATELY
   - WHAT IST POSTING TIMES WORKED BEST vs WORST (cite exact IST windows & median/avg views!)
   - WHAT NEW HYPOTHESES / EXPERIMENTS TO TEST NEXT (keeping 100% uniqueness — zero repetition!)

Return ONLY valid JSON matching this exact schema:
{{
  "executive_diagnosis": "3-4 blunt, high-signal sentences citing exact numbers explaining what is growing, what is stalling, and the #1 viral lever right now",
  "cross_platform_gap": "Specific comparison using exact numbers between YouTube and Instagram",
  "timing_conclusions": "Exact IST posting window analysis: which IST windows got highest views/engagement vs lowest, and whether to shift or test new windows",
  "recommended_publish_slots_ist": ["HH:MM strings derived strictly from the IST timing performance data above (2-4 peak IST windows when multiple windows perform well; empty [] if insufficient data)"],
  "recommended_daily_posts": 3,
  "per_video_autopsies": [
    {{
      "title_or_id": "Exact video title or ID",
      "verdict": "winner | promising | stalled",
      "root_cause": "Specific creative/hook/audio/timing/duration reason grounded in exact metrics",
      "actionable_fix": "Concrete tweak for future videos"
    }}
  ],
  "winning_formulas": ["Specific proven visual + audio + hook + timing patterns backed by numbers (transferable traits, never locking Pair 2 to 1-2 themes/shapes)"],
  "kill_list": ["Specific visual styles, themes, durations, or posting habits proven weak — STOP immediately"],
  "creative_experiments": ["2-3 concrete, totally fresh viral experiments to run next (zero similarity to past flops or repeats)"],
  "next_trend_analyzer_directive": "One dense, concrete creative + audio + hook + duration directive for upcoming content generation that strictly honors Pair 1 Satisfy Lab (`satisfy_sim_60fps` physics-sandbox + musical ASMR) or Pair 2 10-theme/15-shape uniqueness",
  "whatsapp_brief_for_dk": "3-4 crisp, candid human sentences with exact verified numbers, best IST timing insight, and the next strategic pivot for DK"
}}
"""
    try:
        res = engine.generate_json(prompt, use_search=False, temperature=0.2, timeout=140)
        res["deterministic_matrices"] = deterministic_matrices
        return res
    except Exception as e:
        return {
            "executive_diagnosis": f"Raw metrics collected successfully; automated Gemini synthesis skipped ({str(e)[:120]}).",
            "timing_conclusions": "See deterministic_matrices.yt_ist_timing and ig_ist_timing.",
            "recommended_publish_slots_ist": [],
            "recommended_daily_posts": None,
            "winning_formulas": [],
            "kill_list": [],
            "creative_experiments": [],
            "next_trend_analyzer_directive": "",
            "whatsapp_brief_for_dk": "",
            "deterministic_matrices": deterministic_matrices,
        }


def fetch_brain_state(worker_url):
    tok = env_clean("APP_SECRET") or env_clean("PRAVAAH_CALLBACK_SECRET")
    headers = {"X-Pravaah-Secret": tok, "Authorization": f"Bearer {tok}"} if tok else {}
    r = requests.get(f"{worker_url.rstrip('/')}/state", headers=headers, timeout=20)
    r.raise_for_status()
    return r.json()


def notify_brain_callback(worker_url, callback_secret, payload):
    if not worker_url:
        raise RuntimeError("PRAVAAH_WORKER_URL is not set; cannot deliver insights to Worker.")
    secret = str(callback_secret or "").strip()
    print(
        f"[Callback] Posting to {worker_url.rstrip('/')}/callback | secret_configured={bool(secret)} (len={len(secret)})",
        flush=True,
    )
    headers = {"Content-Type": "application/json"}
    if secret:
        headers["X-Pravaah-Secret"] = secret
        headers["Authorization"] = f"Bearer {secret}"
    r = requests.post(f"{worker_url.rstrip('/')}/callback", headers=headers, json=payload, timeout=75)
    print(f"[Callback] Worker /callback status={r.status_code} body={r.text[:320]}", flush=True)
    if r.status_code >= 400:
        raise RuntimeError(
            f"Worker /callback rejected payload with HTTP {r.status_code}: {r.text[:240]}. "
            f"Verify PRAVAAH_CALLBACK_SECRET in Repo 1 GitHub Secrets matches Cloudflare Worker PRAVAAH_CALLBACK_SECRET."
        )


def main():
    parser = argparse.ArgumentParser(description="Pravaah Deep Multi-Channel Video Insights & Strategic Analyzer")
    parser.add_argument("--channel-pair", default=os.getenv("INPUT_CHANNEL_PAIR", "all"))
    parser.add_argument("--lookback-days", type=int, default=int(os.getenv("INPUT_LOOKBACK_DAYS") or "28"))
    parser.add_argument("--max-videos", type=int, default=int(os.getenv("INPUT_MAX_VIDEOS") or "200"))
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

            # Gather known YT IDs from store_room (pair1) OR bouncy_history (pair2)
            known_yt_ids = []
            if pair == "pair2":
                for b in state.get("bouncy_history") or []:
                    if isinstance(b, dict) and b.get("yt_video_id"):
                        known_yt_ids.append(b["yt_video_id"])
            else:
                store_room = (state.get("store_room") or {}).get(pair) or []
                for v in store_room:
                    if isinstance(v, dict):
                        yid = ((v.get("platforms") or {}).get("youtube") or {}).get("youtube_video_id")
                        if yid:
                            known_yt_ids.append(yid)

            try:
                yt_data = collect_youtube_insights(
                    creds["yt_token"],
                    known_yt_ids=known_yt_ids,
                    lookback_days=args.lookback_days,
                    max_videos=args.max_videos,
                )
            except Exception as yt_err:
                yt_data = {"status": "failed", "error": str(yt_err), "videos_fetched": 0, "videos": []}
                print(f"[Insights YT ERROR] ({pair}) {yt_err}", file=sys.stderr, flush=True)

            try:
                ig_data = collect_instagram_insights(
                    creds["ig_user_id"],
                    creds["ig_access_token"],
                    lookback_days=args.lookback_days,
                    max_videos=args.max_videos,
                )
            except Exception as ig_err:
                ig_data = {"status": "failed", "error": str(ig_err), "media_fetched": 0, "media": []}
                print(f"[Insights IG ERROR] ({pair}) {ig_err}", file=sys.stderr, flush=True)

            if yt_data.get("status") == "ok" or ig_data.get("status") == "ok":
                any_platform_ok = True

            enrich_with_pravaah_metadata(state, pair, yt_data, ig_data)
            strat_all = state.get("strategy") or state.get("strategy_state") or {}
            pair_strat = strat_all.get(pair) if isinstance(strat_all, dict) else {}
            dna_lift = None
            dna_lift_text = ""
            if pair == "pair1":
                try:
                    try:
                        from scripts import satisfy_dna as sdna
                    except ModuleNotFoundError:
                        import satisfy_dna as sdna
                    p1_sr = (state.get("store_room") or {}).get("pair1") or []
                    dna_lift = sdna.compute_dna_lift(p1_sr, yt_data.get("videos") or [], ig_data.get("media") or [])
                    dna_lift_text = sdna.format_lift_for_prompt(dna_lift, max_chars=1600)
                except Exception as dl_err:
                    print(f"[Insights] DNA lift warning: {dl_err}", flush=True)
            brain_ctx = {
                "self_rules": state.get("self_rules") or [],
                "kill_list": (pair_strat.get("kill_list") if isinstance(pair_strat, dict) else []) or [],
                "last_directive": (pair_strat.get("last_directive") if isinstance(pair_strat, dict) else "") or "",
                "dna_lift_text": dna_lift_text,
            }
            strategic_analysis = derive_strategic_observations(
                engine=engine,
                channel_pair=pair,
                yt_data=yt_data,
                ig_data=ig_data,
                note=args.note,
                brain_context=brain_ctx,
            )

            pairs_report[pair] = {
                "youtube": yt_data,
                "instagram": ig_data,
                "strategic_analysis": strategic_analysis,
                **({"dna_lift": dna_lift} if dna_lift is not None else {}),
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
            "max_videos": args.max_videos,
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