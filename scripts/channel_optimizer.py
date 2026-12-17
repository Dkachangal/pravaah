#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Pravaah Hand #6: Viral Packaging Optimizer & Store-Room Maintenance Arm
Modes:
  - optimize_stalled: Finds published YouTube Shorts (24h to 14d old) with low views (< threshold)
    on Pair 1 or Pair 2, generates a sharper scroll-stop title + description + tags via Gemini,
    and updates them via YouTube Data API (max 2 videos per run to stay well within free quota).
  - trash_drive_file: Safely deletes a corrupted/rejected MP4 from Pair 1's Google Drive Store Room
    and returns the reconciled live Drive inventory to Worker /callback.
"""
import os
import re
import sys
import json
import argparse
from datetime import datetime, timedelta, timezone

import requests

SCHEME = "https:" + "//"
URL_GOOGLE_API = SCHEME + "www.googleapis.com"

try:
    from scripts.gemini_engine import GeminiEngine
    from scripts.gdrive_uploader import list_store_room_videos, get_drive_access_token
    from scripts.insight_analyzer import get_pair_credentials, refresh_youtube_access_token
except ModuleNotFoundError:
    from gemini_engine import GeminiEngine
    from gdrive_uploader import list_store_room_videos, get_drive_access_token
    from insight_analyzer import get_pair_credentials, refresh_youtube_access_token


def env_clean(name, default=""):
    return os.getenv(name, default).strip().strip('"').strip("'")


def clean_url(raw):
    s = re.sub(r"\[([^\]]+)\]\(([^)]+)\)", r"\1", str(raw or "").strip())
    return s.replace(SCHEME + SCHEME, SCHEME).strip()


def fetch_brain_state(worker_url):
    tok = env_clean("APP_SECRET") or env_clean("PRAVAAH_CALLBACK_SECRET")
    headers = {"X-Pravaah-Secret": tok, "Authorization": f"Bearer {tok}"} if tok else {}
    r = requests.get(f"{worker_url.rstrip('/')}/state", headers=headers, timeout=20)
    r.raise_for_status()
    return r.json()


def post_callback(worker_url, secret, payload):
    if not worker_url:
        return
    headers = {"Content-Type": "application/json"}
    if secret:
        headers["X-Pravaah-Secret"] = secret
        headers["Authorization"] = f"Bearer {secret}"
    r = requests.post(f"{worker_url.rstrip('/')}/callback", headers=headers, json=payload, timeout=65)
    print(f"[Callback] status={r.status_code} body={r.text[:280]}", flush=True)


def trash_drive_file(drive_file_id):
    if not drive_file_id:
        raise RuntimeError("drive_file_id is required for trash_drive_file mode.")
    token = get_drive_access_token()
    r = requests.delete(
        f"{URL_GOOGLE_API}/drive/v3/files/{drive_file_id}?supportsAllDrives=true",
        headers={"Authorization": f"Bearer {token}"},
        timeout=30,
    )
    if r.status_code not in (200, 204, 404):
        raise RuntimeError(f"Drive delete HTTP {r.status_code}: {r.text[:200]}")
    live = list_store_room_videos("pair1")
    return {"deleted_drive_file_id": drive_file_id, "drive_live_count": len(live), "drive_live_files": live}


def optimize_stalled_shorts(pair, state, max_edits=2, max_views=200):
    creds = get_pair_credentials(pair)
    yt_tok = creds.get("yt_token")
    if not yt_tok:
        raise RuntimeError(f"Missing YouTube OAuth token for {pair}")
    access_token = refresh_youtube_access_token(yt_tok)
    headers = {"Authorization": f"Bearer {access_token}"}

    # Pull recent videos from insights in brain state
    ins = (state.get("latest_insights") or {}).get(pair) or {}
    yt_vids = ((ins.get("youtube") or {}).get("videos_compact")) or []
    winners = ((ins.get("strategic_analysis") or {}).get("winning_formulas")) or []

    now = datetime.now(timezone.utc)
    candidates = []
    for v in yt_vids:
        if not isinstance(v, dict) or not v.get("id"):
            continue
        views = int(v.get("views") or 0)
        pub_s = str(v.get("published_at") or "").replace("Z", "+00:00")
        try:
            pub_dt = datetime.fromisoformat(pub_s)
        except Exception:
            continue
        age_h = (now - pub_dt).total_seconds() / 3600.0
        if 24.0 <= age_h <= 24.0 * 14 and views < max_views:
            candidates.append(v)

    candidates.sort(key=lambda x: int(x.get("views") or 0))
    targets = candidates[:max(1, min(2, int(max_edits)))]
    if not targets:
        return {"pair": pair, "optimized": [], "note": f"No stalled Shorts (<{max_views} views, 24h-14d old) found on {pair}."}

    engine = GeminiEngine()
    optimized = []
    errors = []

    for cand in targets:
        vid = cand["id"]
        # Fetch current snippet so we preserve categoryId safely
        get_r = requests.get(f"{URL_GOOGLE_API}/youtube/v3/videos", headers=headers, params={"part": "snippet", "id": vid}, timeout=20)
        if get_r.status_code != 200 or not (get_r.json().get("items") or []):
            errors.append(f"{vid}: could not fetch current snippet")
            continue
        cur_snip = get_r.json()["items"][0].get("snippet") or {}
        cat_id = cur_snip.get("categoryId") or "24"
        cur_title = cur_snip.get("title") or cand.get("title") or ""
        cur_desc = cur_snip.get("description") or ""

        prompt = f"""You are a viral YouTube Shorts packaging & CTR expert.
This Short on {pair} stalled at {cand.get('views', 0)} views after >24h:
CURRENT TITLE: {cur_title}
CURRENT DESCRIPTION: {cur_desc[:400]}
CHANNEL WINNING FORMULAS: {json.dumps(winners, ensure_ascii=False)[:800]}

Rewrite the title, description, and tags to maximize curiosity, scroll-stop intrigue, and comment/rewatch engagement.
Rules:
- Title MUST be <= 90 chars, punchy, natural, and end with `#Shorts` (never clickbait lies; stay faithful to the visual physics/ASMR loop).
- Description MUST include a crisp comment-bait question + 6-8 clean hashtags.
- Tags: 8-12 concise search keywords (no # prefix).

Return ONLY JSON:
{{"title": "...", "description": "...", "tags": ["..."], "reason": "1 sentence why this packaging is stronger"}}"""

        try:
            new_pkg = engine.generate_json(prompt, use_search=False, temperature=0.5, timeout=90)
            new_title = str(new_pkg.get("title") or "").strip()[:100]
            if not new_title:
                continue
            if "#shorts" not in new_title.lower():
                new_title = f"{new_title[:91].rstrip()} #Shorts"
            new_desc = str(new_pkg.get("description") or cur_desc).strip()[:4500]
            new_tags = [re.sub(r"^#+", "", str(t)).strip() for t in (new_pkg.get("tags") or []) if str(t).strip()][:15]

            upd_body = {
                "id": vid,
                "snippet": {
                    "title": new_title,
                    "description": new_desc,
                    "tags": new_tags,
                    "categoryId": cat_id,
                },
            }
            put_r = requests.put(
                f"{URL_GOOGLE_API}/youtube/v3/videos",
                headers={**headers, "Content-Type": "application/json"},
                params={"part": "snippet"},
                json=upd_body,
                timeout=25,
            )
            if put_r.status_code == 200:
                optimized.append({
                    "youtube_video_id": vid,
                    "old_title": cur_title,
                    "new_title": new_title,
                    "views_before": cand.get("views", 0),
                    "reason": str(new_pkg.get("reason") or "")[:180],
                })
                print(f"[Optimizer] Updated {vid}: '{cur_title}' -> '{new_title}'", flush=True)
            else:
                errors.append(f"{vid}: YouTube videos.update HTTP {put_r.status_code}: {put_r.text[:140]}")
        except Exception as e:
            errors.append(f"{vid}: {str(e)[:140]}")

    return {"pair": pair, "optimized": optimized, "errors": errors}


def main():
    ap = argparse.ArgumentParser(description="Pravaah Viral Packaging Optimizer & Drive Maintainer")
    ap.add_argument("--mode", default=env_clean("INPUT_MODE", "optimize_stalled"))
    ap.add_argument("--channel-pair", default=env_clean("INPUT_CHANNEL_PAIR", "pair1"))
    ap.add_argument("--drive-file-id", default=env_clean("INPUT_DRIVE_FILE_ID", ""))
    ap.add_argument("--max-edits", type=int, default=int(env_clean("INPUT_MAX_EDITS", "2") or 2))
    ap.add_argument("--max-views", type=int, default=int(env_clean("INPUT_MAX_VIEWS", "200") or 200))
    args = ap.parse_args()

    worker_url = clean_url(env_clean("PRAVAAH_WORKER_URL"))
    secret = env_clean("PRAVAAH_CALLBACK_SECRET")

    try:
        if args.mode == "trash_drive_file":
            res = trash_drive_file(args.drive_file_id)
            out = {"status": "ok", "mode": args.mode, "channel_pair": "pair1", **res}
        else:
            state = fetch_brain_state(worker_url) if worker_url else {}
            res = optimize_stalled_shorts(args.channel_pair, state, max_edits=args.max_edits, max_views=args.max_views)
            out = {"status": "ok", "mode": "optimize_stalled", "channel_pair": args.channel_pair, **res}

        with open("optimizer_output.json", "w", encoding="utf-8") as f:
            json.dump(out, f, indent=2, ensure_ascii=False)

        post_callback(worker_url, secret, {
            "hand": "channel_optimizer",
            "channel_pair": args.channel_pair,
            "data": out,
        })
    except Exception as err:
        fail = {"status": "failed", "mode": args.mode, "error": str(err)[:300]}
        with open("optimizer_output.json", "w", encoding="utf-8") as f:
            json.dump(fail, f, indent=2, ensure_ascii=False)
        try:
            post_callback(worker_url, secret, {
                "hand": "channel_optimizer_failed",
                "channel_pair": args.channel_pair,
                "data": fail,
            })
        except Exception:
            pass
        print(f"[Optimizer ERROR] {err}", file=sys.stderr, flush=True)
        sys.exit(1)


if __name__ == "__main__":
    main()
