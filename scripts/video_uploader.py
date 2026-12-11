#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Pravaah Hand #3: Brain-Directed Multi-Channel Publisher (Google Drive -> YouTube Shorts & Instagram Reels)
- Zero hardcoded videos, titles, hashtags, or channel tokens
- Reads target video & overrides from Brain /state + workflow inputs (INPUT_CHANNEL_PAIR, INPUT_VIDEO_ID, etc.)
- Resolves per-pair YouTube & Instagram credentials dynamically (PAIR1_*, PAIR2_*, or PRAVAAH_CHANNELS_JSON)
- Downloads MP4 from Google Drive via Drive API v3, publishes via resumable uploads on YouTube & Instagram,
  and deletes the video from Google Drive once publishing succeeds
"""
import os
import re
import sys
import json
import time
import base64
import argparse
from datetime import datetime, timezone

import requests

SCHEME = "https:" + "//"


def _host(*parts):
    return SCHEME + ".".join(parts)


URL_GOOGLE_API = _host("www", "googleapis", "com")
URL_GOOGLE_OAUTH = _host("oauth2", "googleapis", "com")
URL_YT_WATCH = _host("www", "youtube", "com")
URL_FB_GRAPH = _host("graph", "facebook", "com")
URL_IG_GRAPH = _host("graph", "instagram", "com")
URL_IG_WEB = _host("www", "instagram", "com")

IG_API_VERSION = "v22.0"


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


# ==============================================================================
# DYNAMIC PER-PAIR CREDENTIAL RESOLVER
# ==============================================================================
def get_pair_credentials(channel_pair):
    """
    Resolves YouTube & Instagram credentials for any channel pair (pair1, pair2, ...)
    without hardcoding channel IDs or secrets.
    Lookup order:
      1. PRAVAAH_CHANNELS_JSON[channel_pair]
      2. <PAIR_KEY>_YT_TOKEN_JSON / <PAIR_KEY>_IG_USER_ID / <PAIR_KEY>_IG_ACCESS_TOKEN
      3. Fallback YT_TOKEN_JSON / IG_USER_ID / IG_ACCESS_TOKEN
    """
    pair_key = re.sub(r"[^A-Z0-9]", "_", str(channel_pair or "pair1").upper())
    channels_map = parse_json_secret(env_clean("PRAVAAH_CHANNELS_JSON"))
    pair_cfg = channels_map.get(channel_pair) if isinstance(channels_map.get(channel_pair), dict) else {}

    yt_raw = (
        pair_cfg.get("yt_token_json")
        or pair_cfg.get("yt_token")
        or env_clean(f"{pair_key}_YT_TOKEN_JSON")
        or env_clean("YT_TOKEN_JSON")
        or env_clean("YOUTUBE_TOKEN_JSON")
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
        yt_tok.setdefault("client_id", pair_cfg.get("yt_client_id") or env_clean(f"{pair_key}_YT_CLIENT_ID") or env_clean("YT_CLIENT_ID") or yt_client.get("client_id"))
        yt_tok.setdefault("client_secret", pair_cfg.get("yt_client_secret") or env_clean(f"{pair_key}_YT_CLIENT_SECRET") or env_clean("YT_CLIENT_SECRET") or yt_client.get("client_secret"))

    ig_user_id = str(
        pair_cfg.get("ig_user_id")
        or env_clean(f"{pair_key}_IG_USER_ID")
        or env_clean("IG_USER_ID")
        or ""
    ).strip()

    ig_access_token = str(
        pair_cfg.get("ig_access_token")
        or env_clean(f"{pair_key}_IG_ACCESS_TOKEN")
        or env_clean("IG_ACCESS_TOKEN")
        or ""
    ).strip()

    return {
        "yt_token": yt_tok,
        "ig_user_id": ig_user_id,
        "ig_access_token": ig_access_token,
    }


# ==============================================================================
# GOOGLE DRIVE DOWNLOADER & CLEANUP
# ==============================================================================
def get_gdrive_access_token():
    tok = parse_json_secret(env_clean("GDRIVE_TOKEN_JSON") or env_clean("GOOGLE_DRIVE_TOKEN_JSON"))
    if not tok:
        raise RuntimeError("GDRIVE_TOKEN_JSON is missing; cannot authenticate to Google Drive.")

    sec = parse_json_secret(env_clean("GDRIVE_CLIENT_SECRETS_JSON") or env_clean("YT_CLIENT_SECRETS_JSON"))
    client = sec.get("installed") or sec.get("web") or sec
    cid = tok.get("client_id") or env_clean("GDRIVE_CLIENT_ID") or client.get("client_id")
    csec = tok.get("client_secret") or env_clean("GDRIVE_CLIENT_SECRET") or client.get("client_secret")
    rtok = tok.get("refresh_token")

    if not (cid and csec and rtok):
        raise RuntimeError("GDRIVE_TOKEN_JSON is missing client_id, client_secret, or refresh_token.")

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
        raise RuntimeError(f"Drive OAuth refresh failed ({r.status_code}): {r.text[:220]}")
    return r.json().get("access_token")


def download_video_from_drive(drive_file_id, out_path):
    if not drive_file_id:
        raise RuntimeError("Missing drive_file_id for target video.")

    token = get_gdrive_access_token()
    url = f"{URL_GOOGLE_API}/drive/v3/files/{drive_file_id}?alt=media&supportsAllDrives=true"
    r = requests.get(
        url,
        headers={"Authorization": f"Bearer {token}"},
        stream=True,
        timeout=120,
    )
    if r.status_code != 200:
        raise RuntimeError(f"Drive download failed ({r.status_code}): {r.text[:260]}")

    total_bytes = 0
    with open(out_path, "wb") as f:
        for chunk in r.iter_content(chunk_size=1024 * 256):
            if chunk:
                f.write(chunk)
                total_bytes += len(chunk)

    if total_bytes < 10240:
        raise RuntimeError(f"Downloaded file is too small ({total_bytes} bytes); likely not a valid MP4.")

    with open(out_path, "rb") as f:
        head = f.read(32)
    if b"ftyp" not in head:
        raise RuntimeError("Downloaded Drive file does not have a valid MP4 ftyp header.")

    return total_bytes


def delete_video_from_drive(drive_file_id):
    if not drive_file_id:
        return False

    token = get_gdrive_access_token()
    url = f"{URL_GOOGLE_API}/drive/v3/files/{drive_file_id}?supportsAllDrives=true"
    r = requests.delete(
        url,
        headers={"Authorization": f"Bearer {token}"},
        timeout=30,
    )
    if r.status_code not in (200, 204, 404):
        raise RuntimeError(f"Drive delete failed ({r.status_code}): {r.text[:260]}")
    return True


# ==============================================================================
# AESTHETIC TITLE, CAPTION & HASHTAG BUILDER
# ==============================================================================
def normalize_hashtags(raw_tags, prompt_tags=None):
    tags = []
    seen = set()

    def _add(item):
        s = re.sub(r"[^a-zA-Z0-9_]", "", str(item or "").lstrip("#").strip())
        if s and s.lower() not in seen:
            seen.add(s.lower())
            tags.append(f"#{s}")

    if isinstance(raw_tags, list):
        for t in raw_tags:
            _add(t)
    elif isinstance(raw_tags, str) and raw_tags.strip():
        for part in re.split(r"[\s,]+", raw_tags.strip()):
            _add(part)

    if isinstance(prompt_tags, list):
        for t in prompt_tags:
            _add(t)

    for fallback in ("#satisfying", "#oddlysatisfying", "#visualasmr", "#loop", "#shorts"):
        if len(tags) >= 12:
            break
        _add(fallback)

    return tags[:15]


def build_aesthetic_metadata(video_rec, prompt_rec, override_title="", override_caption="", override_hashtags=""):
    concept = str(
        override_title
        or video_rec.get("title")
        or video_rec.get("concept_title")
        or prompt_rec.get("concept_title")
        or video_rec.get("prompt_id")
        or "Hypnotic Visual Loop"
    ).strip()

    hook = str(prompt_rec.get("on_screen_hook") or "").strip()
    base_caption = str(
        override_caption
        or video_rec.get("caption")
        or prompt_rec.get("caption")
        or ""
    ).strip()

    hashtags = normalize_hashtags(
        override_hashtags or video_rec.get("hashtags"),
        prompt_tags=prompt_rec.get("hashtags"),
    )
    hashtag_line = " ".join(hashtags)

    clean_title = re.sub(r"\s+", " ", concept).strip(" .|-")
    if "#shorts" not in clean_title.lower():
        suffix = " ✨ #Shorts"
        if len(clean_title) + len(suffix) <= 100:
            yt_title = f"{clean_title}{suffix}"
        else:
            yt_title = f"{clean_title[: 100 - len(suffix)].rstrip()}{suffix}"
    else:
        yt_title = clean_title[:100]

    yt_desc_parts = [clean_title]
    if base_caption and base_caption.lower() != clean_title.lower():
        yt_desc_parts.append(base_caption)
    if hook and hook.lower() not in clean_title.lower():
        yt_desc_parts.append(f"Loop focus: {hook}")
    if hashtag_line:
        yt_desc_parts.append(hashtag_line)
    yt_description = "\n\n".join(yt_desc_parts)[:4900]

    ig_tags = [t for t in hashtags if t.lower() != "#shorts"][:15]
    ig_parts = [f"{clean_title} ✨"]
    if base_caption and base_caption.lower() != clean_title.lower():
        ig_parts.append(base_caption)
    if ig_tags:
        ig_parts.append(".\n.\n" + " ".join(ig_tags))
    ig_caption = "\n\n".join(ig_parts)[:2150]

    plain_tags = [t.lstrip("#") for t in hashtags][:20]

    return {
        "yt_title": yt_title,
        "yt_description": yt_description,
        "yt_tags": plain_tags,
        "ig_caption": ig_caption,
        "hashtags": hashtags,
    }


# ==============================================================================
# YOUTUBE SHORTS UPLOADER (YouTube Data API v3 Resumable Upload)
# ==============================================================================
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


def upload_to_youtube_shorts(file_path, yt_tok, meta, privacy_status="public", category_id="24"):
    access_token = refresh_youtube_access_token(yt_tok)
    file_size = os.path.getsize(file_path)

    init_url = f"{URL_GOOGLE_API}/upload/youtube/v3/videos?uploadType=resumable&part=snippet,status"
    body = {
        "snippet": {
            "title": meta["yt_title"],
            "description": meta["yt_description"],
            "tags": meta["yt_tags"],
            "categoryId": str(category_id or "24"),
        },
        "status": {
            "privacyStatus": privacy_status if privacy_status in ("public", "unlisted", "private") else "public",
            "selfDeclaredMadeForKids": False,
        },
    }

    init_res = requests.post(
        init_url,
        headers={
            "Authorization": f"Bearer {access_token}",
            "Content-Type": "application/json; charset=UTF-8",
            "X-Upload-Content-Length": str(file_size),
            "X-Upload-Content-Type": "video/mp4",
        },
        json=body,
        timeout=30,
    )
    if init_res.status_code not in (200, 201):
        raise RuntimeError(f"YouTube upload session init failed ({init_res.status_code}): {init_res.text[:300]}")

    upload_uri = init_res.headers.get("Location")
    if not upload_uri:
        raise RuntimeError("YouTube resumable upload response missing Location header.")

    with open(file_path, "rb") as f:
        up_res = requests.put(
            upload_uri,
            headers={
                "Content-Length": str(file_size),
                "Content-Type": "video/mp4",
            },
            data=f,
            timeout=240,
        )

    if up_res.status_code not in (200, 201):
        raise RuntimeError(f"YouTube binary upload failed ({up_res.status_code}): {up_res.text[:300]}")

    info = up_res.json()
    yt_video_id = info.get("id")
    if not yt_video_id:
        raise RuntimeError(f"YouTube upload succeeded but returned no video ID: {info}")

    return {
        "status": "published",
        "platform": "youtube",
        "youtube_video_id": yt_video_id,
        "url": f"{URL_YT_WATCH}/shorts/{yt_video_id}",
        "title": meta["yt_title"],
        "privacy": privacy_status,
    }


# ==============================================================================
# INSTAGRAM REELS UPLOADER (Graph API Resumable Binary Upload)
# ==============================================================================
def upload_to_instagram_reels(file_path, ig_user_id, ig_access_token, meta):
    if not ig_user_id or not ig_access_token:
        raise RuntimeError("Missing IG_USER_ID or IG_ACCESS_TOKEN for this channel pair.")

    is_ig_login = ig_access_token.startswith("IG")
    graph_host = URL_IG_GRAPH if is_ig_login else URL_FB_GRAPH
    graph_base = f"{graph_host}/{IG_API_VERSION}"

    create_res = requests.post(
        f"{graph_base}/{ig_user_id}/media",
        data={
            "media_type": "REELS",
            "upload_type": "resumable",
            "caption": meta["ig_caption"],
            "share_to_feed": "true",
            "access_token": ig_access_token,
        },
        timeout=30,
    )
    if create_res.status_code not in (200, 201):
        raise RuntimeError(f"Instagram container creation failed ({create_res.status_code}): {create_res.text[:300]}")

    create_data = create_res.json()
    container_id = create_data.get("id")
    upload_uri = create_data.get("uri")
    if not container_id:
        raise RuntimeError(f"Instagram did not return container ID: {create_data}")
    if not upload_uri:
        rupload_host = _host("rupload", "instagram", "com") if is_ig_login else _host("rupload", "facebook", "com")
        upload_uri = f"{rupload_host}/ig-api-upload/{IG_API_VERSION}/{container_id}"

    file_size = os.path.getsize(file_path)
    with open(file_path, "rb") as f:
        video_bytes = f.read()

    up_res = requests.post(
        upload_uri,
        headers={
            "Authorization": f"OAuth {ig_access_token}",
            "offset": "0",
            "file_size": str(file_size),
            "Content-Type": "application/octet-stream",
        },
        data=video_bytes,
        timeout=240,
    )
    if up_res.status_code not in (200, 201):
        raise RuntimeError(f"Instagram binary upload failed ({up_res.status_code}): {up_res.text[:300]}")

    status_code = "IN_PROGRESS"
    for _ in range(36):
        time.sleep(5)
        st_res = requests.get(
            f"{graph_base}/{container_id}",
            params={
                "fields": "status_code,status",
                "access_token": ig_access_token,
            },
            timeout=20,
        )
        if st_res.status_code == 200:
            st_data = st_res.json()
            status_code = str(st_data.get("status_code") or "").upper()
            if status_code == "FINISHED":
                break
            if status_code in ("ERROR", "EXPIRED"):
                raise RuntimeError(f"Instagram container processing failed ({status_code}): {st_data}")

    if status_code != "FINISHED":
        raise RuntimeError(f"Instagram container timed out before FINISHED (last status={status_code}).")

    pub_res = requests.post(
        f"{graph_base}/{ig_user_id}/media_publish",
        data={
            "creation_id": container_id,
            "access_token": ig_access_token,
        },
        timeout=30,
    )
    if pub_res.status_code not in (200, 201):
        raise RuntimeError(f"Instagram media_publish failed ({pub_res.status_code}): {pub_res.text[:300]}")

    media_id = pub_res.json().get("id")
    permalink = f"{URL_IG_WEB}/reel/{media_id}/"
    try:
        link_res = requests.get(
            f"{graph_base}/{media_id}",
            params={"fields": "id,permalink", "access_token": ig_access_token},
            timeout=15,
        )
        if link_res.status_code == 200 and link_res.json().get("permalink"):
            permalink = link_res.json()["permalink"]
    except Exception:
        pass

    return {
        "status": "published",
        "platform": "instagram",
        "instagram_media_id": media_id,
        "container_id": container_id,
        "url": permalink,
        "caption": meta["ig_caption"],
    }


# ==============================================================================
# BRAIN STATE & CALLBACK HELPERS
# ==============================================================================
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
    r = requests.post(f"{worker_url.rstrip('/')}/callback", headers=headers, json=payload, timeout=65)
    print(f"[Callback] Worker /callback status={r.status_code} body={r.text[:320]}", flush=True)


def select_target_video(state, channel_pair, video_id="", prompt_id="", drive_file_id=""):
    store_room = (state.get("store_room") or {}).get(channel_pair) or []
    queues = (state.get("prompt_queues") or {}).get(channel_pair) or []

    target = None

    if drive_file_id:
        for item in store_room:
            if isinstance(item, dict) and item.get("drive_file_id") == drive_file_id:
                target = dict(item)
                break
        if target is None:
            target = {
                "video_id": video_id or f"vid-{drive_file_id[:10]}",
                "prompt_id": prompt_id or "custom",
                "drive_file_id": drive_file_id,
                "status": "ready_in_drive",
            }

    if target is None and video_id:
        for item in store_room:
            if isinstance(item, dict) and item.get("video_id") == video_id:
                target = dict(item)
                break

    if target is None and prompt_id:
        for item in store_room:
            if isinstance(item, dict) and item.get("prompt_id") == prompt_id and item.get("status") == "ready_in_drive":
                target = dict(item)
                break
        if target is None:
            for item in store_room:
                if isinstance(item, dict) and item.get("prompt_id") == prompt_id:
                    target = dict(item)
                    break

    if target is None:
        for item in store_room:
            if isinstance(item, dict) and item.get("status") == "ready_in_drive":
                target = dict(item)
                break

    if not target:
        raise RuntimeError(
            f"No matching ready video found in store_room['{channel_pair}'] "
            f"(video_id='{video_id}', prompt_id='{prompt_id}', drive_file_id='{drive_file_id}')."
        )

    matched_prompt = {}
    pid = target.get("prompt_id") or prompt_id
    if pid:
        for q in queues:
            if isinstance(q, dict) and q.get("prompt_id") == pid:
                matched_prompt = q
                break

    return target, matched_prompt


def main():
    parser = argparse.ArgumentParser(description="Pravaah Brain-Directed Video Publisher (Drive -> YouTube & Instagram)")
    parser.add_argument("--channel-pair", default=os.getenv("INPUT_CHANNEL_PAIR", "pair1"))
    parser.add_argument("--video-id", default=os.getenv("INPUT_VIDEO_ID", ""))
    parser.add_argument("--prompt-id", default=os.getenv("INPUT_PROMPT_ID", ""))
    parser.add_argument("--drive-file-id", default=os.getenv("INPUT_DRIVE_FILE_ID", ""))
    parser.add_argument("--title", default=os.getenv("INPUT_TITLE", ""))
    parser.add_argument("--caption", default=os.getenv("INPUT_CAPTION", ""))
    parser.add_argument("--hashtags", default=os.getenv("INPUT_HASHTAGS", ""))
    parser.add_argument("--platforms", default=os.getenv("INPUT_PLATFORMS", "youtube,instagram"))
    parser.add_argument("--privacy", default=os.getenv("INPUT_PRIVACY", "public"))
    args = parser.parse_args()

    worker_url = clean_url(env_clean("PRAVAAH_WORKER_URL"))
    callback_secret = env_clean("PRAVAAH_CALLBACK_SECRET")

    raw_plat = str(args.platforms or "youtube,instagram").lower()
    if "both" in raw_plat or "all" in raw_plat:
        want_yt, want_ig = True, True
    else:
        want_yt = ("youtube" in raw_plat) or ("yt" in re.split(r"[\s,|]+", raw_plat))
        want_ig = ("instagram" in raw_plat) or ("ig" in re.split(r"[\s,|]+", raw_plat))

    video_id = args.video_id.strip()
    prompt_id = args.prompt_id.strip()
    drive_file_id = args.drive_file_id.strip()

    try:
        if not worker_url and not drive_file_id:
            raise RuntimeError("PRAVAAH_WORKER_URL (or --drive-file-id) is required.")

        state = fetch_brain_state(worker_url) if worker_url else {}
        video_rec, prompt_rec = select_target_video(
            state,
            channel_pair=args.channel_pair,
            video_id=video_id,
            prompt_id=prompt_id,
            drive_file_id=drive_file_id,
        )

        video_id = str(video_rec.get("video_id") or video_id or "unknown-video")
        prompt_id = str(video_rec.get("prompt_id") or prompt_id or "unknown-prompt")
        drive_file_id = str(video_rec.get("drive_file_id") or drive_file_id)

        print(f"[Uploader] Pair={args.channel_pair} | Video='{video_id}' | DriveID='{drive_file_id}'", flush=True)

        local_mp4 = f"{video_id}.mp4"
        print(f"[Uploader] Downloading MP4 from Google Drive Store Room...", flush=True)
        size_bytes = download_video_from_drive(drive_file_id, local_mp4)
        print(f"[Uploader] Downloaded {size_bytes} bytes -> {local_mp4}", flush=True)

        meta = build_aesthetic_metadata(
            video_rec,
            prompt_rec,
            override_title=args.title,
            override_caption=args.caption,
            override_hashtags=args.hashtags,
        )
        print(f"[Uploader] Title='{meta['yt_title']}' | Hashtags={' '.join(meta['hashtags'])}", flush=True)

        creds = get_pair_credentials(args.channel_pair)
        results = {}
        errors = {}

        if want_yt:
            try:
                print(f"[Uploader] Publishing to YouTube Shorts ({args.channel_pair})...", flush=True)
                results["youtube"] = upload_to_youtube_shorts(
                    local_mp4,
                    yt_tok=creds["yt_token"],
                    meta=meta,
                    privacy_status=args.privacy,
                )
                print(f"[Uploader] YouTube published: {results['youtube']['url']}", flush=True)
            except Exception as yt_err:
                errors["youtube"] = str(yt_err)
                results["youtube"] = {"status": "failed", "error": str(yt_err)}
                print(f"[Uploader YT ERROR] {yt_err}", file=sys.stderr, flush=True)

        if want_ig:
            try:
                print(f"[Uploader] Publishing to Instagram Reels ({args.channel_pair})...", flush=True)
                results["instagram"] = upload_to_instagram_reels(
                    local_mp4,
                    ig_user_id=creds["ig_user_id"],
                    ig_access_token=creds["ig_access_token"],
                    meta=meta,
                )
                print(f"[Uploader] Instagram published: {results['instagram']['url']}", flush=True)
            except Exception as ig_err:
                errors["instagram"] = str(ig_err)
                results["instagram"] = {"status": "failed", "error": str(ig_err)}
                print(f"[Uploader IG ERROR] {ig_err}", file=sys.stderr, flush=True)

        any_success = any(
            isinstance(v, dict) and v.get("status") == "published"
            for v in results.values()
        )
        overall_status = (
            "published" if (any_success and not errors)
            else ("partial_published" if any_success else "failed")
        )

        drive_deleted = False
        drive_delete_error = ""
        if overall_status == "published" and drive_file_id:
            try:
                print(f"[Uploader] Deleting published video '{drive_file_id}' from Google Drive Store Room...", flush=True)
                drive_deleted = delete_video_from_drive(drive_file_id)
                print(f"[Uploader] Deleted from Google Drive: {drive_file_id}", flush=True)
            except Exception as del_err:
                drive_delete_error = str(del_err)
                print(f"[Uploader Drive Delete WARNING] {del_err}", file=sys.stderr, flush=True)

        publish_record = {
            "video_id": video_id,
            "prompt_id": prompt_id,
            "drive_file_id": drive_file_id,
            "drive_deleted": drive_deleted,
            "channel_pair": args.channel_pair,
            "title": meta["yt_title"],
            "caption": meta["ig_caption"],
            "hashtags": meta["hashtags"],
            "platforms": results,
            "status": overall_status,
            "published_at": datetime.now(timezone.utc).isoformat(),
        }
        if drive_delete_error:
            publish_record["drive_delete_error"] = drive_delete_error

        with open("upload_output.json", "w", encoding="utf-8") as f:
            json.dump(publish_record, f, indent=2, ensure_ascii=False)

        notify_brain_callback(
            worker_url,
            callback_secret,
            {
                "hand": "publisher" if any_success else "publisher_failed",
                "channel_pair": args.channel_pair,
                "video_id": video_id,
                "prompt_id": prompt_id,
                "data": publish_record,
            },
        )

        if errors and not any_success:
            raise RuntimeError(f"All requested uploads failed: {errors}")

    except Exception as err:
        err_msg = f"Upload failed for {video_id or drive_file_id}: {err}"
        print(f"[Uploader ERROR] {err_msg}", file=sys.stderr, flush=True)
        fail_record = {
            "video_id": video_id,
            "prompt_id": prompt_id,
            "drive_file_id": drive_file_id,
            "channel_pair": args.channel_pair,
            "status": "failed",
            "error": err_msg,
            "failed_at": datetime.now(timezone.utc).isoformat(),
        }
        with open("upload_output.json", "w", encoding="utf-8") as f:
            json.dump(fail_record, f, indent=2, ensure_ascii=False)
        try:
            notify_brain_callback(
                worker_url,
                callback_secret,
                {
                    "hand": "publisher_failed",
                    "channel_pair": args.channel_pair,
                    "video_id": video_id,
                    "prompt_id": prompt_id,
                    "data": fail_record,
                },
            )
        except Exception as cb_err:
            print(f"[Callback ERROR] {cb_err}", file=sys.stderr, flush=True)
        sys.exit(1)


if __name__ == "__main__":
    main()