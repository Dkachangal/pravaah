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


def cleanup_retired_drive_files(state):
    """Safely delete Pair 1 retired_old_niche / retired_legacy_2d MP4s and untracked Pair 1 orphans from Drive (never touches Pair 2 or active CinemaFlux files)."""
    p1_room = ((state.get("store_room") or {}).get("pair1")) or []
    targets = []
    target_ids = set()
    active_ids = set()
    for rec in p1_room:
        if not isinstance(rec, dict):
            continue
        fid = str(rec.get("drive_file_id") or "").strip()
        fname = str(rec.get("drive_file_name") or "")
        vid = str(rec.get("video_id") or "")
        st = str(rec.get("status") or "")
        if fid and st in ("ready_in_drive", "publishing", "partial_published"):
            active_ids.add(fid)
        if st not in ("retired_old_niche", "retired_legacy_2d"):
            continue
        if not fid or fid in target_ids:
            continue
        if re.search(r"bounc|pair2", f"{fname} {vid}", flags=re.IGNORECASE):
            continue
        target_ids.add(fid)
        targets.append({"video_id": vid, "drive_file_id": fid, "drive_file_name": fname, "reason": st})

    # Also detect untracked orphan Pair 1 MP4s sitting in Pair 1's Drive folder (never touch Pair 2 / bouncy files!)
    live_before = list_store_room_videos("pair1")
    for lf in live_before:
        fid = str(lf.get("drive_file_id") or "").strip()
        fname = str(lf.get("name") or "")
        if not fid or fid in active_ids or fid in target_ids:
            continue
        if re.search(r"bounc|pair2", fname, flags=re.IGNORECASE):
            continue
        if fname.lower().startswith("pair1_") or fname.lower().endswith(".mp4"):
            target_ids.add(fid)
            targets.append({"video_id": "orphan_drive_mp4", "drive_file_id": fid, "drive_file_name": fname, "reason": "untracked_orphan"})

    if not targets:
        return {
            "purged_drive_file_ids": [],
            "purged_videos": [],
            "errors": [],
            "drive_live_count": len(live_before),
            "drive_live_files": live_before,
            "note": "No retired or orphan Pair 1 MP4s remaining to purge.",
        }

    token = get_drive_access_token()
    purged_ids = []
    purged_videos = []
    errors = []
    for t in targets:
        fid = t["drive_file_id"]
        try:
            r = requests.delete(
                f"{URL_GOOGLE_API}/drive/v3/files/{fid}?supportsAllDrives=true",
                headers={"Authorization": f"Bearer {token}"},
                timeout=30,
            )
            if r.status_code in (200, 204, 404):
                purged_ids.append(fid)
                purged_videos.append({**t, "http_status": r.status_code})
                print(f"[CleanupDrive] Purged Pair 1 ({t['reason']}) {fid} ({t['drive_file_name'] or t['video_id']}) HTTP {r.status_code}", flush=True)
            else:
                errors.append(f"{fid}: HTTP {r.status_code} {r.text[:140]}")
        except Exception as exc:
            errors.append(f"{fid}: {str(exc)[:140]}")

    live = list_store_room_videos("pair1")
    return {
        "purged_drive_file_ids": purged_ids,
        "purged_videos": purged_videos,
        "errors": errors,
        "drive_live_count": len(live),
        "drive_live_files": live,
        "note": f"Purged {len(purged_ids)}/{len(targets)} retired/orphan Pair 1 file(s); live Pair 1 Drive files={len(live)}.",
    }


def optimize_stalled_shorts(pair, state, max_edits=2, max_views=200):
    creds = get_pair_credentials(pair)
    yt_tok = creds.get("yt_token")
    if not yt_tok:
        raise RuntimeError(f"Missing YouTube OAuth token for {pair}")
    access_token = refresh_youtube_access_token(yt_tok)
    headers = {"Authorization": f"Bearer {access_token}"}

    # Pull recent videos from insights in brain state & skip any Short already re-packaged within 7 days!
    ins = (state.get("latest_insights") or {}).get(pair) or {}
    yt_vids = ((ins.get("youtube") or {}).get("videos_compact")) or []
    winners = ((ins.get("strategic_analysis") or {}).get("winning_formulas")) or []
    prev_opt = ((state.get("strategy_state") or {}).get("optimized_video_ids")) or {}
    if not isinstance(prev_opt, dict):
        prev_opt = {}

    now = datetime.now(timezone.utc)
    def _recently_optimized(video_id):
        ts = prev_opt.get(video_id)
        if not ts:
            return False
        try:
            dt = datetime.fromisoformat(str(ts).replace("Z", "+00:00"))
            return (now - dt) < timedelta(days=7)
        except Exception:
            return False

    candidates = []
    skipped_recent = 0
    for v in yt_vids:
        if not isinstance(v, dict) or not v.get("id"):
            continue
        if _recently_optimized(v["id"]):
            skipped_recent += 1
            continue
        views = int(v.get("views") or 0)
        pub_s = str(v.get("published_at") or "").replace("Z", "+00:00")
        try:
            pub_dt = datetime.fromisoformat(pub_s)
        except Exception:
            continue
        age_h = (now - pub_dt).total_seconds() / 3600.0
        fast_rescue = (pair == "pair1" and 6.0 <= age_h < 24.0 and views < 40)
        if fast_rescue or (24.0 <= age_h <= 24.0 * 14 and views < max_views):
            v_copy = dict(v)
            v_copy["_age_h"] = round(age_h, 1)
            v_copy["_fast_rescue"] = fast_rescue
            candidates.append(v_copy)

    # Prioritize fresh Pair 1 6h flatlines first so new CinemaFlux Shorts get same-day shelf rescue
    candidates.sort(key=lambda x: (0 if x.get("_fast_rescue") else 1, int(x.get("views") or 0)))
    targets = candidates[:max(1, min(2, int(max_edits)))]
    if not targets:
        return {
            "pair": pair,
            "optimized": [],
            "newly_optimized_ids": [],
            "skipped_recently_optimized": skipped_recent,
            "note": f"No un-optimized stalled Shorts (<40v at 6-24h or <{max_views}v at 24h-14d) found on {pair} (skipped {skipped_recent} edited <7d ago).",
        }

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
        age_label = f"{cand.get('_age_h', 24)}h (FAST 6H FLATLINE RESCUE)" if cand.get("_fast_rescue") else ">24h"

        prompt = f"""You are a 10M-view viral YouTube Shorts packaging & CTR director.
This Short on {pair} stalled at {cand.get('views', 0)} views after {age_label}:
CURRENT TITLE: {cur_title}
CURRENT DESCRIPTION: {cur_desc[:400]}
CHANNEL WINNING FORMULAS: {json.dumps(winners, ensure_ascii=False)[:800]}

Rewrite the title, description, and tags to maximize 0.2s scroll-stop curiosity, rewatches, and comments.
STRICT RULES:
- KILL clinical/textbook jargon AND generic clickbait like "The Secret Mind Trick..." or "| ASMR Satisfying Loop"!
- Title MUST be <= 82 chars, concrete human-creator curiosity/stakes or viewer challenge faithful to the actual video (e.g. "Why Asking for a Small Favor Makes Enemies Trust You #Shorts" or "Your Brain Fails This 5-Second Test #Shorts"), 0-1 emoji, ending with `#Shorts`.
- Description MUST open with a crisp viewer question hook + 6-8 clean hashtags (ZERO "Send this to someone who needs a brain reset!" spam!).
- Tags: 8-12 concise search keywords (no # prefix).

Return ONLY JSON:
{{"title": "...", "description": "...", "tags": ["..."], "reason": "1 sentence why this packaging is stronger"}}"""

        try:
            new_pkg = engine.generate_json(prompt, use_search=False, temperature=0.55, timeout=90)
            new_title = str(new_pkg.get("title") or "").strip()[:100]
            if not new_title:
                continue
            if "#shorts" not in new_title.lower():
                new_title = f"{new_title[:91].rstrip()} #Shorts"
            else:
                new_title = re.sub(r"#shorts\b", "#Shorts", new_title, flags=re.IGNORECASE)[:100]
            new_desc = re.sub(r"send\s+this\s+to\s+someone\s+who\s+needs\s+(?:a|their)\s+brain\s+(?:reset|refreshed)[!.\s]*", "", str(new_pkg.get("description") or cur_desc), flags=re.I).strip()[:4500]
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

    return {
        "pair": pair,
        "optimized": optimized,
        "newly_optimized_ids": [x["youtube_video_id"] for x in optimized],
        "skipped_recently_optimized": skipped_recent,
        "errors": errors,
    }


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
        elif args.mode == "cleanup_drive":
            state = fetch_brain_state(worker_url) if worker_url else {}
            res = cleanup_retired_drive_files(state)
            out = {"status": "ok", "mode": "cleanup_drive", "channel_pair": "pair1", **res}
        else:
            state = fetch_brain_state(worker_url) if worker_url else {}
            res = optimize_stalled_shorts(args.channel_pair, state, max_edits=args.max_edits, max_views=args.max_views)
            out = {"status": "ok", "mode": "optimize_stalled", "channel_pair": args.channel_pair, **res}

        with open("optimizer_output.json", "w", encoding="utf-8") as f:
            json.dump(out, f, indent=2, ensure_ascii=False)

        post_callback(worker_url, secret, {
            "hand": "channel_optimizer",
            "channel_pair": "pair1" if args.mode in ("trash_drive_file", "cleanup_drive") else args.channel_pair,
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
