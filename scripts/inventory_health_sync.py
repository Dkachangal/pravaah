#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Pravaah Hand #5: Live Inventory Reconciler & Multi-Channel Health Probe
- Lists ACTUAL live MP4 files in Pair 1's Google Drive Store Room so Brain stock count is 100% ground truth
- Probes live token/scope health across:
    * Pair 1 Google Drive
    * Pair 1 YouTube Data + YouTube Analytics
    * Pair 1 Instagram Graph API + Insights permission
    * Pair 2 YouTube Data + YouTube Analytics
    * Pair 2 Instagram Graph API + Insights permission
    * Gemini API Keys
- Delivers structured health + live Drive inventory back to Worker /callback so Pravaah:
    * Never hallucinates stock counts
    * Immediately detects broken tokens/permissions and alerts DK
    * Auto-resumes paused flows the instant DK fixes them
"""
import os
import re
import sys
import json
import argparse
from datetime import datetime, timezone

import requests

SCHEME = "https:" + "//"
URL_GOOGLE_API = SCHEME + "www.googleapis.com"
URL_YT_ANALYTICS = SCHEME + "youtubeanalytics.googleapis.com"
URL_FB_GRAPH = SCHEME + "graph.facebook.com"
URL_IG_GRAPH = SCHEME + "graph.instagram.com"
IG_API_VERSION = os.getenv("IG_API_VERSION", "v22.0").strip() or "v22.0"

try:
    from scripts.gdrive_uploader import list_store_room_videos, get_drive_auth
    from scripts.insight_analyzer import get_pair_credentials, refresh_youtube_access_token
except ModuleNotFoundError:
    from gdrive_uploader import list_store_room_videos, get_drive_auth
    from insight_analyzer import get_pair_credentials, refresh_youtube_access_token


def env_clean(name, default=""):
    return os.getenv(name, default).strip().strip('"').strip("'")


def clean_url(raw):
    s = re.sub(r"\[([^\]]+)\]\(([^)]+)\)", r"\1", str(raw or "").strip())
    return s.replace(SCHEME + SCHEME, SCHEME).strip()


def probe_youtube(pair):
    creds = get_pair_credentials(pair)
    yt_tok = creds.get("yt_token")
    if not yt_tok:
        return {"ok": False, "analytics_ok": False, "error_type": "missing_credentials", "error": f"No YouTube OAuth token configured for {pair}"}
    try:
        token = refresh_youtube_access_token(yt_tok)
    except Exception as e:
        return {"ok": False, "analytics_ok": False, "error_type": "auth_error", "error": str(e)[:220]}

    headers = {"Authorization": f"Bearer {token}"}
    ch = requests.get(f"{URL_GOOGLE_API}/youtube/v3/channels", headers=headers, params={"part": "snippet,statistics", "mine": "true"}, timeout=15)
    if ch.status_code != 200:
        return {"ok": False, "analytics_ok": False, "error_type": "auth_error" if ch.status_code in (401, 403) else "api_error", "error": f"channels?mine=true HTTP {ch.status_code}: {ch.text[:140]}"}

    items = ch.json().get("items") or []
    ch_title = ((items[0].get("snippet") or {}).get("title") if items else "") or ""

    today = datetime.now(timezone.utc).date().isoformat()
    an = requests.get(
        f"{URL_YT_ANALYTICS}/v2/reports",
        headers=headers,
        params={"ids": "channel==MINE", "startDate": today, "endDate": today, "metrics": "views"},
        timeout=15,
    )
    analytics_ok = an.status_code == 200
    analytics_warn = None if analytics_ok else f"YouTube Analytics HTTP {an.status_code} (add yt-analytics.readonly scope)"
    return {
        "ok": True,
        "analytics_ok": analytics_ok,
        "channel_title": ch_title,
        "warning": analytics_warn,
    }


def probe_instagram(pair):
    creds = get_pair_credentials(pair)
    uid = creds.get("ig_user_id")
    tok = creds.get("ig_access_token")
    if not uid or not tok:
        return {"ok": False, "insights_ok": False, "error_type": "missing_credentials", "error": f"Missing IG_USER_ID or IG_ACCESS_TOKEN for {pair}"}

    is_ig = tok.startswith("IG")
    base = f"{URL_IG_GRAPH if is_ig else URL_FB_GRAPH}/{IG_API_VERSION}"
    r = requests.get(f"{base}/{uid}", params={"fields": "id,username,media_count", "access_token": tok}, timeout=15)
    if r.status_code != 200:
        return {"ok": False, "insights_ok": False, "error_type": "auth_error" if r.status_code in (400, 401, 403) else "api_error", "error": f"IG profile HTTP {r.status_code}: {r.text[:180]}"}
    prof = r.json()

    # Check if media insights work on latest post (if any)
    insights_ok = True
    insights_warn = None
    mr = requests.get(f"{base}/{uid}/media", params={"fields": "id,media_product_type", "limit": 1, "access_token": tok}, timeout=15)
    if mr.status_code == 200:
        mdata = mr.json().get("data") or []
        if mdata:
            mid = mdata[0].get("id")
            ir = requests.get(f"{base}/{mid}/insights", params={"metric": "views,reach", "access_token": tok}, timeout=15)
            if ir.status_code != 200:
                insights_ok = False
                insights_warn = f"IG media insights HTTP {ir.status_code}: {ir.text[:160]}"
    return {
        "ok": True,
        "insights_ok": insights_ok,
        "username": prof.get("username", ""),
        "media_count": prof.get("media_count", 0),
        "warning": insights_warn,
    }


def probe_gemini():
    raw = env_clean("GEMINI_API_KEYS") + "," + env_clean("GEMINI_API_KEY")
    keys = list(dict.fromkeys(k.strip() for k in re.split(r"[,;\s]+", raw) if len(k.strip()) > 20))
    if not keys:
        return {"ok": False, "healthy_keys": 0, "total_keys": 0, "error": "No GEMINI_API_KEY(S) configured"}
    healthy = 0
    for k in keys[:5]:
        try:
            r = requests.get(SCHEME + "generativelanguage.googleapis.com/v1beta/models", params={"pageSize": 5}, headers={"x-goog-api-key": k}, timeout=12)
            if r.status_code == 200:
                healthy += 1
        except Exception:
            pass
    return {
        "ok": healthy > 0,
        "healthy_keys": healthy,
        "total_keys": len(keys),
        "error": None if healthy > 0 else "All probed Gemini API keys rejected or unreachable",
    }


def post_callback(worker_url, secret, payload):
    if not worker_url:
        return
    headers = {"Content-Type": "application/json"}
    if secret:
        headers["X-Pravaah-Secret"] = secret
        headers["Authorization"] = f"Bearer {secret}"
    r = requests.post(f"{worker_url.rstrip('/')}/callback", headers=headers, json=payload, timeout=65)
    print(f"[Callback] status={r.status_code} body={r.text[:280]}", flush=True)
    if r.status_code >= 400:
        raise RuntimeError(f"Callback rejected ({r.status_code}): {r.text[:200]}")


def main():
    ap = argparse.ArgumentParser(description="Pravaah Inventory & Multi-Channel Health Probe")
    ap.add_argument("--channel-pair", default=env_clean("INPUT_CHANNEL_PAIR", "pair1"))
    ap.add_argument("--note", default=env_clean("INPUT_NOTE", ""))
    args = ap.parse_args()

    worker_url = clean_url(env_clean("PRAVAAH_WORKER_URL"))
    secret = env_clean("PRAVAAH_CALLBACK_SECRET")

    drive_health = {"ok": False, "error": None}
    live_files = []
    try:
        _, auth_mode, _ = get_drive_auth()
        live_files = list_store_room_videos("pair1")
        drive_health = {"ok": True, "auth_mode": auth_mode, "file_count": len(live_files)}
    except Exception as e:
        drive_health = {"ok": False, "error_type": "auth_error", "error": str(e)[:240]}

    health = {
        "checked_at_utc": datetime.now(timezone.utc).isoformat(),
        "pair1_drive": drive_health,
        "pair1_youtube": probe_youtube("pair1"),
        "pair1_instagram": probe_instagram("pair1"),
        "pair2_youtube": probe_youtube("pair2"),
        "pair2_instagram": probe_instagram("pair2"),
        "gemini": probe_gemini(),
    }

    out = {
        "status": "ok",
        "checked_at_utc": health["checked_at_utc"],
        "channel_pair": "pair1",
        "drive_live_count": len(live_files),
        "drive_live_files": live_files,
        "health": health,
        "note": args.note,
    }

    with open("health_sync_output.json", "w", encoding="utf-8") as f:
        json.dump(out, f, indent=2, ensure_ascii=False)

    print(f"[HealthSync] Pair1 Drive={drive_health.get('ok')} ({len(live_files)} MP4s) | "
          f"P1 YT={health['pair1_youtube']['ok']} IG={health['pair1_instagram']['ok']} | "
          f"P2 YT={health['pair2_youtube']['ok']} IG={health['pair2_instagram']['ok']} | "
          f"Gemini={health['gemini']['healthy_keys']}/{health['gemini']['total_keys']}", flush=True)

    post_callback(worker_url, secret, {
        "hand": "inventory_health_sync",
        "channel_pair": "pair1",
        "data": out,
    })


if __name__ == "__main__":
    main()
