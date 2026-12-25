#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Pravaah Hand #3: Brain-Directed Multi-Channel Publisher (Google Drive -> YouTube Shorts & Instagram Reels)
- Idempotent on partial retries (skips platforms already marked 'published' on that video)
- Scrubs #Shorts completely from Instagram captions
- Supports both Google Drive OAuth (GDRIVE_TOKEN_JSON) and Service Account (GDRIVE_SERVICE_ACCOUNT_JSON)
- Deletes published MP4 from Drive and syncs live Drive Store Room count back to Brain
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

IG_API_VERSION = os.getenv("IG_API_VERSION", "v22.0").strip() or "v22.0"

try:
    from scripts.gdrive_uploader import list_store_room_videos, get_drive_access_token
except ModuleNotFoundError:
    from gdrive_uploader import list_store_room_videos, get_drive_access_token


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


def get_pair_credentials(channel_pair):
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


def download_video_from_drive(drive_file_id, out_path):
    if not drive_file_id:
        raise RuntimeError("Missing drive_file_id for target video.")

    token = get_drive_access_token()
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

    token = get_drive_access_token()
    url = f"{URL_GOOGLE_API}/drive/v3/files/{drive_file_id}?supportsAllDrives=true"
    r = requests.delete(
        url,
        headers={"Authorization": f"Bearer {token}"},
        timeout=30,
    )
    if r.status_code not in (200, 204, 404):
        raise RuntimeError(f"Drive delete failed ({r.status_code}): {r.text[:260]}")
    return True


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

    return tags[:15]

try:
    from scripts.gemini_engine import GeminiEngine
except ModuleNotFoundError:
    try:
        from gemini_engine import GeminiEngine
    except ModuleNotFoundError:
        GeminiEngine = None


GENERIC_CAPTION_PATTERNS = (
    r"send\s+this\s+to\s+someone\s+who\s+needs\s+(?:a|their)\s+brain\s+reset[!.\s]*",
    r"needs\s+(?:a|their)\s+brain\s+reset[!.\s]*",
    r"send\s+this\s+to\s+someone\s+who\s+needs\s+(?:a|their)\s+brain\s+refreshed[!.\s]*",
    r"send\s+this\s+to\s+someone\s+who\s+loves\s+[^.!?]*[.!?]*\s*",
)


def _scrub_generic_spam(text):
    s = str(text or "")
    for pat in GENERIC_CAPTION_PATTERNS:
        s = re.sub(pat, "", s, flags=re.IGNORECASE)
    return re.sub(r"\s{2,}", " ", s).strip()


def _extract_and_strip_inline_hashtags(text):
    """Extracts any inline #hashtags from caption prose and returns (clean_body, extracted_tags)."""
    s = str(text or "")
    tag_re = r"#[A-Za-z0-9_]*[A-Za-z][A-Za-z0-9_]*"
    found = re.findall(tag_re, s)
    clean = re.sub(tag_re, "", s)
    clean = re.sub(r"[ \t]{2,}", " ", clean)
    clean = re.sub(r"\n{3,}", "\n\n", clean).strip(" .|-")
    return clean, found


def _is_weak_caption(text, concept_title):
    clean, _ = _extract_and_strip_inline_hashtags(_scrub_generic_spam(text))
    if not clean or len(clean) < 28:
        return True
    if clean.lower() == str(concept_title or "").strip().lower():
        return True
    # Weak if no engagement question, challenge, or callout exists
    has_hook = bool(re.search(r"(\?|comment|guess|pick|predict|watch|catch|rate|team|second|0:|before|which|who|did you|would you|tag a friend)", clean, flags=re.I))
    return not has_hook


def _is_weak_yt_title(title):
    t = str(title or "").strip()
    if not t or len(t) < 12:
        return True
    return bool(re.search(r"\b(the\s+secret\s+mind\s+trick|this\s+psychological\s+trick|mind\s+trick\s+that|hypnotic\s+visual\s+loop|oddly\s+satisfying\s+video\s*#?\d*)\b", t, flags=re.I))


def _synthesize_native_packaging(concept, base_caption, prompt_rec, hashtags, channel_pair):
    """Generates bespoke YT Shorts curiosity title/desc + IG Reels comment-hook caption via strict 4-model GeminiEngine."""
    if GeminiEngine is None or not (env_clean("GEMINI_API_KEYS") or env_clean("GEMINI_API_KEY")):
        return None
    try:
        engine = GeminiEngine()
        brief = prompt_rec.get("scene_brief") if isinstance(prompt_rec.get("scene_brief"), dict) else {}
        hook_line = str(prompt_rec.get("hook_text") or prompt_rec.get("hook_line") or "")
        dna = prompt_rec.get("dna") or prompt_rec.get("dna_intent") or {}
        prompt = f"""You are an elite viral short-form packaging strategist for {channel_pair} (@loop.smooth — Satisfy Lab: 60fps Oddly-Satisfying Physics & Musical ASMR).
Craft platform-native, high-engagement metadata for this exact 60fps procedural physics Short:
- CONCEPT TITLE: {concept}
- ARCHETYPE / MECHANISM: {str(brief.get("mechanism") or dna.get("archetype") or "")[:240]}
- OPENING HOOK: {hook_line or "(none)"}
- SOUND DESIGN: {str(brief.get("sound_idea") or dna.get("sound_material") or "")[:160]}
- PAYOFF: {str(brief.get("payoff") or "")[:180]}
- EXISTING DRAFT CAPTION: {base_caption[:260]}
- HASHTAGS: {" ".join(hashtags[:10])}

STRICT RULES:
1. BANNED CLICHES: NEVER write "Send this to someone who needs a brain reset" OR generic filler like "Oddly Satisfying Video #1" or "Hypnotic Visual Loop"!
2. YouTube Shorts (`yt_title`, `yt_description`):
   - `yt_title`: <= 70 chars, concrete sensory curiosity or tension hook faithful to this contraption (e.g. "Wait Until The Gate Drops On 150 Marbles #Shorts" or "Watch This Marble Run Play A Song #Shorts"), ending with `#Shorts`.
   - `yt_description`: 1-2 short punchy lines + a playful viewer question + clean hashtags.
3. Instagram Reels (`ig_caption`):
   - Strictly ZERO `#Shorts` or `#Short` anywhere!
   - Open on Line 1 (<75 chars) with a sharp, playful question or prediction challenge tailored to THIS contraption (e.g. "Rate that sound 1–10 — which bin fills up first?"). Put hashtags ONCE at the end.

Return ONLY valid JSON:
{{"yt_title": "...", "yt_description": "...", "ig_caption": "..."}}"""
        res = engine.generate_json(prompt, use_search=False, temperature=0.65, timeout=45)
        if isinstance(res, dict) and (res.get("ig_caption") or res.get("yt_title")):
            return res
    except Exception as exc:
        print(f"[Uploader] Native packaging Gemini assist skipped (using clean fallback): {exc}", flush=True)
    return None


def build_aesthetic_metadata(video_rec, prompt_rec, override_title="", override_caption="", override_hashtags="", channel_pair="pair1"):
    concept = str(
        override_title
        or video_rec.get("yt_title")
        or prompt_rec.get("yt_title")
        or video_rec.get("title")
        or video_rec.get("concept_title")
        or prompt_rec.get("concept_title")
        or video_rec.get("prompt_id")
        or "Hypnotic Visual Loop"
    ).strip()

    hook = str(prompt_rec.get("on_screen_hook") or prompt_rec.get("screen_heading") or "").strip()
    stored_caption = str(video_rec.get("caption") or prompt_rec.get("caption") or "").strip()
    ov_caption = str(override_caption or "").strip()

    # Never let a weaker/generic dispatch override clobber a stronger blueprint comment hook!
    if ov_caption and stored_caption and _is_weak_caption(ov_caption, concept) and not _is_weak_caption(stored_caption, concept):
        print("[Uploader] Preserving strong blueprint caption over weaker generic override.", flush=True)
        chosen_raw_caption = stored_caption
        used_strong_override = False
    else:
        chosen_raw_caption = ov_caption or stored_caption
        used_strong_override = bool(ov_caption and not _is_weak_caption(ov_caption, concept))

    scrubbed_caption = _scrub_generic_spam(chosen_raw_caption)
    base_caption, inline_tags = _extract_and_strip_inline_hashtags(scrubbed_caption)

    hashtags = normalize_hashtags(
        override_hashtags or video_rec.get("hashtags"),
        prompt_tags=(list(prompt_rec.get("hashtags") or []) + inline_tags),
    )
    hashtag_line = " ".join(hashtags)

    # Upgrade weak/generic/spam captions OR generic flatline YT titles via Gemini when available
    ai_pkg = None
    weak_title = str(channel_pair or "pair1").lower() == "pair1" and _is_weak_yt_title(concept)
    if weak_title or _is_weak_caption(chosen_raw_caption, concept) or re.search(r"brain\s+(?:reset|refresh)", chosen_raw_caption, flags=re.I):
        if weak_title:
            print(f"[Uploader] Anti-flatline guard triggered on generic Pair 1 title: '{concept[:70]}'", flush=True)
        ai_pkg = _synthesize_native_packaging(concept, base_caption, prompt_rec or {}, hashtags, channel_pair)

    if ai_pkg and ai_pkg.get("yt_title") and (weak_title or not override_title):
        clean_title = re.sub(r"\s+", " ", str(ai_pkg["yt_title"])).strip(" .|-")
    else:
        clean_title = re.sub(r"\s+", " ", concept).strip(" .|-")

    if "#shorts" not in clean_title.lower():
        suffix = " #Shorts"
        if len(clean_title) + len(suffix) <= 100:
            yt_title = f"{clean_title}{suffix}"
        else:
            yt_title = f"{clean_title[: 100 - len(suffix)].rstrip()}{suffix}"
    else:
        yt_title = re.sub(r"#shorts\b", "#Shorts", clean_title, flags=re.IGNORECASE)[:100]

    if ai_pkg and ai_pkg.get("yt_description") and not used_strong_override:
        yt_body, yt_ai_tags = _extract_and_strip_inline_hashtags(_scrub_generic_spam(str(ai_pkg["yt_description"])))
        yt_all_tags = normalize_hashtags(yt_ai_tags, prompt_tags=hashtags)
        yt_description = f"{yt_body}\n\n{' '.join(yt_all_tags)}".strip()[:4900]
    else:
        yt_desc_parts = [clean_title]
        if str(channel_pair or "pair1").lower() == "pair1":
            spoken_hook = str(prompt_rec.get("hook_line") or "").strip()
            debate_q = str(prompt_rec.get("debate_question") or "").strip()
            if spoken_hook and spoken_hook.lower() not in clean_title.lower():
                yt_desc_parts.append(spoken_hook)
            if base_caption and base_caption.lower() != clean_title.lower() and not base_caption.lower().startswith(clean_title.lower()[:32]):
                yt_desc_parts.append(base_caption)
            elif debate_q and debate_q.lower() not in clean_title.lower():
                yt_desc_parts.append(debate_q)
        else:
            if base_caption and base_caption.lower() != clean_title.lower() and not base_caption.lower().startswith(clean_title.lower()[:32]):
                yt_desc_parts.append(base_caption)
            if hook and hook.lower() not in clean_title.lower() and hook.lower() not in base_caption.lower():
                yt_desc_parts.append(f"Loop focus: {hook}")
        if hashtag_line:
            yt_desc_parts.append(hashtag_line)
        yt_description = "\n\n".join(yt_desc_parts)[:4900]

    # Strip #Shorts / #Short completely from Instagram title, body, and hashtags (ZERO duplicate tag blocks or duplicate titles!)
    ig_tags = [t for t in hashtags if t.lower() not in ("#shorts", "#short")][:12]
    if ai_pkg and ai_pkg.get("ig_caption") and not used_strong_override:
        ig_body, ig_ai_tags = _extract_and_strip_inline_hashtags(
            re.sub(r"#shorts?\b", "", _scrub_generic_spam(str(ai_pkg["ig_caption"])), flags=re.IGNORECASE)
        )
        merged_ig_tags = [t for t in normalize_hashtags(ig_ai_tags, prompt_tags=ig_tags) if t.lower() not in ("#shorts", "#short")][:12]
        ig_caption = (f"{ig_body}\n\n.\n.\n{' '.join(merged_ig_tags)}" if merged_ig_tags else ig_body).strip()[:2150]
    else:
        ig_clean_title = re.sub(r"#shorts?\b", "", clean_title, flags=re.IGNORECASE)
        ig_clean_title = re.sub(r"\s*\|\s*(?:asmr|satisfying|loop)[^|\n]*$", "", ig_clean_title, flags=re.IGNORECASE).strip(" ✨.|-")
        ig_clean_body = re.sub(r"#shorts?\b", "", base_caption, flags=re.IGNORECASE).strip()
        body_has_hook = bool(
            ig_clean_body
            and (
                "?" in ig_clean_body
                or re.search(r"\b(pick|picked|bet|guess|vote|team|comment|tell us|let me know|be honest|did you|which|second|0:\d\d|rate)\b", ig_clean_body, flags=re.IGNORECASE)
            )
        )
        # Hook-first above Instagram's 70-char mobile fold (mirrors Pair 2's 9.4x IG packaging lift)
        if body_has_hook:
            ig_parts = [ig_clean_body]
        elif ig_clean_body and ig_clean_body.lower().startswith(ig_clean_title.lower()[:30]):
            ig_parts = [ig_clean_body]
        else:
            ig_parts = [ig_clean_title] if ig_clean_title else []
            if ig_clean_body and ig_clean_body.lower() != ig_clean_title.lower():
                ig_parts.append(ig_clean_body)
            elif "?" not in ig_clean_title:
                ig_parts.append("Did you catch the exact climax second? Drop your timestamp below!")
        if ig_tags:
            ig_parts.append(".\n.\n" + " ".join(ig_tags))
        ig_caption = "\n\n".join(ig_parts)[:2150]

    plain_tags = [t.lstrip("#") for t in hashtags]
    if str(channel_pair or "pair1").lower() == "pair1":
        arch = str((prompt_rec.get("dna") or prompt_rec.get("dna_intent") or {}).get("archetype") or "").replace("_", " ").strip()
        for kw in [arch, "oddly satisfying", "satisfying video", "physics simulation", "asmr sounds", "marble run", "shorts"]:
            if kw and kw.lower() not in {x.lower() for x in plain_tags}:
                plain_tags.append(kw)
    plain_tags = plain_tags[:20]

    return {
        "yt_title": yt_title,
        "yt_description": yt_description,
        "yt_tags": plain_tags,
        "ig_caption": ig_caption,
        "hashtags": hashtags,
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


def upload_to_youtube_shorts(file_path, yt_tok, meta, privacy_status="public", category_id="24", channel_pair="pair1"):
    access_token = refresh_youtube_access_token(yt_tok)
    file_size = os.path.getsize(file_path)

    is_pair1 = str(channel_pair or "pair1").strip().lower() == "pair1"
    resolved_cat = "27" if (is_pair1 and str(category_id or "24") == "24") else str(category_id or "24")
    snippet = {
        "title": meta["yt_title"],
        "description": meta["yt_description"],
        "tags": meta["yt_tags"],
        "categoryId": resolved_cat,
    }
    if is_pair1:
        snippet["defaultLanguage"] = "en"
        snippet["defaultAudioLanguage"] = "en"

    init_url = f"{URL_GOOGLE_API}/upload/youtube/v3/videos?uploadType=resumable&part=snippet,status"
    body = {
        "snippet": snippet,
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


def upload_to_instagram_reels(file_path, ig_user_id, ig_access_token, meta, channel_pair="pair1"):
    if not ig_user_id or not ig_access_token:
        raise RuntimeError("Missing IG_USER_ID or IG_ACCESS_TOKEN for this channel pair.")

    is_ig_login = ig_access_token.startswith("IG")
    graph_host = URL_IG_GRAPH if is_ig_login else URL_FB_GRAPH
    graph_base = f"{graph_host}/{IG_API_VERSION}"

    ig_payload = {
        "media_type": "REELS",
        "upload_type": "resumable",
        "caption": meta["ig_caption"],
        "share_to_feed": "true",
        "access_token": ig_access_token,
    }
    if str(channel_pair or "pair1").strip().lower() == "pair1":
        ig_payload["thumb_offset"] = "0"

    create_res = requests.post(
        f"{graph_base}/{ig_user_id}/media",
        data=ig_payload,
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


def classify_error(err_text):
    low = str(err_text or "").lower()
    if any(k in low for k in ("401", "403", "invalid_grant", "unauthorized", "expired", "oauthexception", "permissions", "token", "missing ig_user_id", "missing youtube oauth")):
        return "auth_error"
    if any(k in low for k in ("429", "quota", "rate limit", "too many requests", "uploadlimitexceeded")):
        return "quota_or_rate_limit"
    return "transient"


def fetch_brain_state(worker_url):
    tok = env_clean("APP_SECRET") or env_clean("PRAVAAH_CALLBACK_SECRET")
    headers = {"X-Pravaah-Secret": tok, "Authorization": f"Bearer {tok}"} if tok else {}
    r = requests.get(f"{worker_url.rstrip('/')}/state", headers=headers, timeout=20)
    r.raise_for_status()
    return r.json()


def notify_brain_callback(worker_url, callback_secret, payload):
    if not worker_url:
        print("[Callback] PRAVAAH_WORKER_URL not set; skipping Brain callback.", flush=True)
        return
    headers = {"Content-Type": "application/json"}
    if callback_secret:
        headers["X-Pravaah-Secret"] = callback_secret
        headers["Authorization"] = f"Bearer {callback_secret}"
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
        for status_pref in ("publishing", "ready_in_drive", "partial_published"):
            for item in store_room:
                if isinstance(item, dict) and item.get("prompt_id") == prompt_id and item.get("status") == status_pref:
                    target = dict(item)
                    break
            if target is not None:
                break
        if target is None:
            for item in store_room:
                if isinstance(item, dict) and item.get("prompt_id") == prompt_id:
                    target = dict(item)
                    break

    if target is None:
        if channel_pair == "pair1":
            def _is_satisfy(it):
                return (
                    str(it.get("production_mode") or "").lower() == "vc_bouncing_60fps"
                    or "vc_bouncing" in str(it.get("generation_mode") or "").lower()
                    or str(it.get("pillar") or "").lower() == "vc_bouncing"
                    or bool(str(it.get("vc_command") or "").strip())
                )
            for status_pref in ("publishing", "ready_in_drive", "partial_published"):
                cands = [it for it in store_room if isinstance(it, dict) and it.get("status") == status_pref and _is_satisfy(it)]
                if cands:
                    target = dict(cands[0])
                    break
        else:
            for status_pref in ("publishing", "ready_in_drive", "partial_published"):
                for item in store_room:
                    if isinstance(item, dict) and item.get("status") == status_pref:
                        target = dict(item)
                        break
                if target is not None:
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

        prior_platforms = video_rec.get("platforms") if isinstance(video_rec.get("platforms"), dict) else {}
        yt_already_done = (prior_platforms.get("youtube") or {}).get("status") == "published"
        ig_already_done = (prior_platforms.get("instagram") or {}).get("status") == "published"

        # Hard zero-duplicate guard: never publish a video whose drive_file_id, prompt_id, or vc_signature was ALREADY published!
        store_room = (state.get("store_room") or {}).get(args.channel_pair) or []
        cur_sig = str(video_rec.get("vc_signature") or (video_rec.get("dna") or {}).get("vc_signature") or "").strip().lower()
        for other in store_room:
            if not isinstance(other, dict) or other is video_rec:
                continue
            if str(other.get("video_id") or "") == str(video_id):
                continue
            if other.get("status") != "published":
                continue
            other_did = str(other.get("drive_file_id") or "").strip()
            other_pid = str(other.get("prompt_id") or "").strip()
            other_sig = str(other.get("vc_signature") or (other.get("dna") or {}).get("vc_signature") or "").strip().lower()
            if (drive_file_id and other_did == drive_file_id) or (prompt_id and other_pid == prompt_id) or (cur_sig and other_sig == cur_sig):
                # Cleanly remove duplicate file from Drive so it never clogs stock again
                if drive_file_id:
                    try:
                        delete_video_from_drive(drive_file_id)
                    except Exception:
                        pass
                raise RuntimeError(f"Duplicate upload blocked: matches already-published video '{other.get('video_id')}' (prompt_id={other_pid})")

        print(f"[Uploader] Pair={args.channel_pair} | Video='{video_id}' | DriveID='{drive_file_id}'", flush=True)

        local_mp4 = f"{video_id}.mp4"
        print("[Uploader] Downloading MP4 from Google Drive Store Room...", flush=True)
        size_bytes = download_video_from_drive(drive_file_id, local_mp4)
        print(f"[Uploader] Downloaded {size_bytes} bytes -> {local_mp4}", flush=True)

        # Hard pre-upload 1080x1920 (primary) or 720x1280 (fallback) @ 60fps verification
        import shutil, subprocess
        src_w, src_h = 0, 0
        if shutil.which("ffprobe"):
            pr = subprocess.run(
                ["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height,avg_frame_rate,r_frame_rate", "-of", "json", local_mp4],
                capture_output=True, text=True, check=True,
            )
            vs = (json.loads(pr.stdout).get("streams") or [{}])[0]
            vw, vh = int(vs.get("width") or 0), int(vs.get("height") or 0)
            src_w, src_h = vw, vh
            def _u_rate(rs):
                s = str(rs or "0/1")
                if "/" in s:
                    n, d = s.split("/", 1)
                    return (float(n or 0) / float(d or 1)) if float(d or 0) > 0 else 0.0
                return float(s or 0)
            afps, rfps = _u_rate(vs.get("avg_frame_rate")), _u_rate(vs.get("r_frame_rate"))
            print(f"[Uploader QA] {video_id}: {vw}x{vh} @ avg={afps:.2f}fps r={rfps:.2f}fps", flush=True)
            res_ok = (vw == 1080 and vh == 1920) or (vw == 720 and vh == 1280)
            if not res_ok or afps < 59.5 or rfps < 59.5:
                raise RuntimeError(f"Upload blocked: mandatory 1080x1920 or 720x1280 @ 60fps required, got {vw}x{vh} @ avg={afps:.2f}fps r={rfps:.2f}fps")

        fallback_720_cache = {"path": None}

        def _get_720p60_fallback():
            if fallback_720_cache["path"] and os.path.exists(fallback_720_cache["path"]):
                return fallback_720_cache["path"]
            if not shutil.which("ffmpeg"):
                return None
            out720 = f"{video_id}_fallback_720p60.mp4"
            subprocess.run([
                "ffmpeg", "-y", "-loglevel", "error", "-i", local_mp4,
                "-vf", "scale=720:1280:out_color_matrix=bt709:out_range=tv,format=yuv420p",
                "-c:v", "libx264", "-preset", "medium", "-crf", "19",
                "-profile:v", "high", "-level:v", "4.2", "-pix_fmt", "yuv420p",
                "-fps_mode", "cfr", "-r", "60", "-video_track_timescale", "60000",
                "-g", "60", "-keyint_min", "60", "-sc_threshold", "0",
                "-bf", "2", "-refs", "3",
                "-maxrate", "4800k", "-bufsize", "9600k",
                "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709",
                "-c:a", "aac", "-ar", "48000", "-ac", "2", "-b:a", "128k",
                "-movflags", "+faststart", out720,
            ], check=True)
            fallback_720_cache["path"] = out720
            return out720

        meta = build_aesthetic_metadata(
            video_rec,
            prompt_rec,
            override_title=args.title,
            override_caption=args.caption,
            override_hashtags=args.hashtags,
            channel_pair=args.channel_pair,
        )
        print(f"[Uploader] Title='{meta['yt_title']}' | Hashtags={' '.join(meta['hashtags'])}", flush=True)

        creds = get_pair_credentials(args.channel_pair)
        results = dict(prior_platforms)
        errors = {}

        if want_yt:
            if yt_already_done:
                print(f"[Uploader] YouTube already published ({results['youtube'].get('url')}); skipping duplicate.", flush=True)
            else:
                try:
                    print(f"[Uploader] Publishing to YouTube Shorts ({args.channel_pair}, {src_w}x{src_h}@60fps)...", flush=True)
                    results["youtube"] = upload_to_youtube_shorts(
                        local_mp4,
                        yt_tok=creds["yt_token"],
                        meta=meta,
                        privacy_status=args.privacy,
                        channel_pair=args.channel_pair,
                    )
                    results["youtube"]["uploaded_resolution"] = f"{src_w}x{src_h}" if src_w else "1080x1920"
                    print(f"[Uploader] YouTube published: {results['youtube']['url']}", flush=True)
                except Exception as yt_err:
                    err_kind = classify_error(yt_err)
                    if src_w > 720 and err_kind not in ("auth", "quota"):
                        print(f"[Uploader YT] 1080p60 failed ({yt_err}); running single 720p60 fallback try...", flush=True)
                        try:
                            fb720 = _get_720p60_fallback()
                            if not fb720:
                                raise yt_err
                            results["youtube"] = upload_to_youtube_shorts(
                                fb720,
                                yt_tok=creds["yt_token"],
                                meta=meta,
                                privacy_status=args.privacy,
                                channel_pair=args.channel_pair,
                            )
                            results["youtube"]["uploaded_resolution"] = "720x1280"
                            print(f"[Uploader] YouTube published via 720p60 fallback: {results['youtube']['url']}", flush=True)
                        except Exception as yt_err2:
                            errors["youtube"] = str(yt_err2)
                            results["youtube"] = {"status": "failed", "error": str(yt_err2), "error_type": classify_error(yt_err2)}
                            print(f"[Uploader YT ERROR (720p fallback)] {yt_err2}", file=sys.stderr, flush=True)
                    else:
                        errors["youtube"] = str(yt_err)
                        results["youtube"] = {"status": "failed", "error": str(yt_err), "error_type": err_kind}
                        print(f"[Uploader YT ERROR] {yt_err}", file=sys.stderr, flush=True)

        if want_ig:
            if ig_already_done:
                print(f"[Uploader] Instagram already published ({results['instagram'].get('url')}); skipping duplicate.", flush=True)
            else:
                try:
                    ig_mp4 = local_mp4
                    ig_res_label = f"{src_w}x{src_h}" if src_w else "1080x1920"
                    if shutil.which("ffprobe") and shutil.which("ffmpeg"):
                        try:
                            pr_ig = subprocess.run(
                                ["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", local_mp4],
                                capture_output=True, text=True, check=True,
                            )
                            info_ig = json.loads(pr_ig.stdout)
                            st_ig = info_ig.get("streams") or []
                            vs_ig = next((s for s in st_ig if s.get("codec_type") == "video"), {})
                            as_ig = next((s for s in st_ig if s.get("codec_type") == "audio"), {})
                            br_ig = int(vs_ig.get("bit_rate") or (info_ig.get("format") or {}).get("bit_rate") or 0)
                            ar_ig = int(as_ig.get("sample_rate") or 0)
                            tb_ig = str(vs_ig.get("time_base") or "")
                            bf_ig = int(vs_ig.get("has_b_frames") or 0)
                            pix_ig = str(vs_ig.get("pix_fmt") or "")
                            is_1080 = (src_w >= 1080)
                            max_br = 9_600_000 if is_1080 else 5_400_000
                            ig_ok = (pix_ig == "yuv420p" and ar_ig == 48000 and tb_ig == "1/60000" and bf_ig <= 2 and 0 < br_ig <= max_br)
                            print(f"[Uploader IG 60fps Check] {ig_res_label} br={br_ig/1e6:.2f}Mbps ar={ar_ig}Hz tb={tb_ig} bf={bf_ig} -> compliant={ig_ok}", flush=True)
                            if not ig_ok:
                                target_w, target_h = (1080, 1920) if is_1080 else (720, 1280)
                                target_max = "8500k" if is_1080 else "4800k"
                                target_buf = "17000k" if is_1080 else "9600k"
                                ig_mp4 = f"{video_id}_ig60_{target_w}.mp4"
                                subprocess.run([
                                    "ffmpeg", "-y", "-loglevel", "error", "-i", local_mp4,
                                    "-vf", f"scale={target_w}:{target_h}:out_color_matrix=bt709:out_range=tv,format=yuv420p",
                                    "-c:v", "libx264", "-preset", "medium", "-crf", "19",
                                    "-profile:v", "high", "-level:v", "4.2", "-pix_fmt", "yuv420p",
                                    "-fps_mode", "cfr", "-r", "60", "-video_track_timescale", "60000",
                                    "-g", "60", "-keyint_min", "60", "-sc_threshold", "0",
                                    "-bf", "2", "-refs", "3",
                                    "-maxrate", target_max, "-bufsize", target_buf,
                                    "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709",
                                    "-c:a", "aac", "-ar", "48000", "-ac", "2", "-b:a", "128k",
                                    "-movflags", "+faststart", ig_mp4,
                                ], check=True)
                                print(f"[Uploader IG 60fps Normalizer] Ready ({target_w}x{target_h}) -> {ig_mp4}", flush=True)
                        except Exception as norm_err:
                            print(f"[Uploader IG 60fps Normalizer] Warning: {norm_err}", flush=True)
                            ig_mp4 = local_mp4
                    print(f"[Uploader] Publishing to Instagram Reels ({args.channel_pair}, {ig_res_label}@60fps)...", flush=True)
                    results["instagram"] = upload_to_instagram_reels(
                        ig_mp4,
                        ig_user_id=creds["ig_user_id"],
                        ig_access_token=creds["ig_access_token"],
                        meta=meta,
                        channel_pair=args.channel_pair,
                    )
                    results["instagram"]["uploaded_resolution"] = ig_res_label
                    print(f"[Uploader] Instagram published: {results['instagram']['url']}", flush=True)
                except Exception as ig_err:
                    err_kind = classify_error(ig_err)
                    if src_w > 720 and err_kind not in ("auth", "quota"):
                        print(f"[Uploader IG] 1080p60 failed ({ig_err}); running single 720p60 fallback try...", flush=True)
                        try:
                            fb720 = _get_720p60_fallback()
                            if not fb720:
                                raise ig_err
                            results["instagram"] = upload_to_instagram_reels(
                                fb720,
                                ig_user_id=creds["ig_user_id"],
                                ig_access_token=creds["ig_access_token"],
                                meta=meta,
                                channel_pair=args.channel_pair,
                            )
                            results["instagram"]["uploaded_resolution"] = "720x1280"
                            print(f"[Uploader] Instagram published via 720p60 fallback: {results['instagram']['url']}", flush=True)
                        except Exception as ig_err2:
                            errors["instagram"] = str(ig_err2)
                            results["instagram"] = {"status": "failed", "error": str(ig_err2), "error_type": classify_error(ig_err2)}
                            print(f"[Uploader IG ERROR (720p fallback)] {ig_err2}", file=sys.stderr, flush=True)
                    else:
                        errors["instagram"] = str(ig_err)
                        results["instagram"] = {"status": "failed", "error": str(ig_err), "error_type": err_kind}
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

        live_drive_files = []
        try:
            live_drive_files = list_store_room_videos(args.channel_pair)
        except Exception as list_err:
            print(f"[Uploader Drive List WARNING] {list_err}", file=sys.stderr, flush=True)

        yt_res = results.get("youtube") if isinstance(results.get("youtube"), dict) else {}
        ig_res = results.get("instagram") if isinstance(results.get("instagram"), dict) else {}
        publish_record = {
            "video_id": video_id,
            "prompt_id": prompt_id,
            "drive_file_id": drive_file_id,
            "drive_deleted": drive_deleted,
            "drive_live_count": len(live_drive_files),
            "drive_live_files": live_drive_files,
            "channel_pair": args.channel_pair,
            "title": meta["yt_title"],
            "caption": meta["ig_caption"],
            "hashtags": meta["hashtags"],
            "platforms": results,
            "yt_video_id": yt_res.get("youtube_video_id") or "",
            "ig_media_id": ig_res.get("instagram_media_id") or "",
            "status": overall_status,
            "published_at": datetime.now(timezone.utc).isoformat(),
        }
        if isinstance(video_rec, dict):
            if video_rec.get("archetype"):
                publish_record["archetype"] = video_rec["archetype"]
            if isinstance(video_rec.get("dna"), dict):
                publish_record["dna"] = video_rec["dna"]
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