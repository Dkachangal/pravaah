#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Pravaah Hand #10: Autonomous Multi-Channel Comment Engager (YouTube Shorts + Instagram Reels)
Makes Pravaah act like a real, charismatic viral creator across ALL 4 channels (@loop.smooth & @balls.bouncy):
  - mode=post_first_comment: Drops 1 concept-specific debate/poll/timestamp first comment on freshly published videos
  - mode=reply_comments: Replies naturally & playfully to unanswered real viewer comments (zero spam/bot feel)
  - mode=auto (default): Runs first-comment seeding on recent uncommented uploads + replies to unanswered viewers
Strictly preserves:
  - 4-model Gemini policy via GeminiEngine
  - Free-tier quota discipline (hard cap max_actions per run, KV-deduped IDs)
  - Graceful handling of platform comment-scope restrictions (never breaks healthy platforms)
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
    from scripts.insight_analyzer import get_pair_credentials, refresh_youtube_access_token
except ModuleNotFoundError:
    from gemini_engine import GeminiEngine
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


def _ig_graph_base(token):
    host = "graph.instagram.com" if str(token or "").startswith("IG") else "graph.facebook.com"
    ver = env_clean("IG_API_VERSION", "v22.0") or "v22.0"
    return f"{SCHEME}{host}/{ver}"


def _is_spam_comment(text):
    t = str(text or "").strip()
    if len(t) < 2 or len(t) > 500:
        return True
    if re.search(r"(https?://|www\.|\.com\b|t\.me/|whatsapp|telegram|crypto|forex|dm me for promo|sub4sub)", t, flags=re.I):
        return True
    return False


def _recent_published_targets(state, pair, explicit_yt_id="", explicit_ig_id="", max_age_hours=72):
    """Collects recent published YT video IDs & IG media IDs with title/concept context."""
    now = datetime.now(timezone.utc)
    cutoff = now - timedelta(hours=max_age_hours)
    yt_targets = []
    ig_targets = []
    seen_yt, seen_ig = set(), set()

    def _add_yt(vid, title, caption=""):
        if vid and vid not in seen_yt:
            seen_yt.add(vid)
            yt_targets.append({"id": vid, "title": str(title or vid)[:140], "caption": str(caption or "")[:240]})

    def _add_ig(mid, title, caption=""):
        if mid and mid not in seen_ig:
            seen_ig.add(mid)
            ig_targets.append({"id": mid, "title": str(title or mid)[:140], "caption": str(caption or "")[:240]})

    if explicit_yt_id:
        _add_yt(explicit_yt_id, explicit_yt_id)
    if explicit_ig_id:
        _add_ig(explicit_ig_id, explicit_ig_id)

    def _recent_enough(ts_str):
        if not ts_str:
            return True
        try:
            dt = datetime.fromisoformat(str(ts_str).replace("Z", "+00:00"))
            return dt >= cutoff
        except Exception:
            return True

    def _ts_epoch(ts_str):
        if not ts_str:
            return 0.0
        try:
            return datetime.fromisoformat(str(ts_str).replace("Z", "+00:00")).timestamp()
        except Exception:
            return 0.0

    if pair == "pair1":
        room = (state.get("store_room") or {}).get("pair1") or []
        pub_p1 = [
            v for v in room
            if isinstance(v, dict)
            and v.get("status") in ("published", "partial_published")
            and _recent_enough(v.get("published_at"))
        ]
        pub_p1.sort(key=lambda v: _ts_epoch(v.get("published_at")), reverse=True)
        for v in pub_p1:
            plats = v.get("platforms") or {}
            yt_id = (plats.get("youtube") or {}).get("youtube_video_id") or ""
            ig_id = (plats.get("instagram") or {}).get("instagram_media_id") or ""
            title = v.get("concept_title") or v.get("title") or v.get("prompt_id") or ""
            cap = v.get("caption") or ""
            if yt_id:
                _add_yt(yt_id, title, cap)
            if ig_id:
                _add_ig(ig_id, title, cap)
    elif pair == "pair2":
        hist = state.get("bouncy_history") or []
        pub_p2 = [
            v for v in hist
            if isinstance(v, dict)
            and (v.get("yt_video_id") or v.get("ig_media_id"))
            and _recent_enough(v.get("published_at_utc") or v.get("uploaded_at") or v.get("published_at"))
        ]
        pub_p2.sort(key=lambda v: _ts_epoch(v.get("published_at_utc") or v.get("uploaded_at") or v.get("published_at")), reverse=True)
        for v in pub_p2:
            title = v.get("title") or v.get("id") or ""
            cap = v.get("caption") or ""
            if v.get("yt_video_id"):
                _add_yt(v["yt_video_id"], title, cap)
            if v.get("ig_media_id"):
                _add_ig(v["ig_media_id"], title, cap)

    # Also include latest videos from insights so reply sweeps catch real comments on recent videos
    ins = (state.get("latest_insights") or {}).get(pair) or {}
    for v in ((ins.get("youtube") or {}).get("videos_compact") or [])[:6]:
        if isinstance(v, dict) and v.get("id"):
            _add_yt(v["id"], v.get("title") or v["id"])
    for m in ((ins.get("instagram") or {}).get("media_compact") or [])[:6]:
        if isinstance(m, dict) and m.get("id"):
            _add_ig(m["id"], m.get("caption") or m["id"], m.get("caption") or "")

    return yt_targets[:8], ig_targets[:8]


def _generate_first_comment(engine, pair, platform, title, caption):
    handle = "@loop.smooth" if pair == "pair1" else "@balls.bouncy"
    prompt = f"""You are the charismatic human creator running {handle} on {platform}.
Write ONE super-natural, scroll-stopping first/pinned comment to drop right under your own newly uploaded short video to spark real viewer debate, predictions, or timestamp checks.
VIDEO TITLE: {title}
VIDEO CAPTION: {caption}

STRICT RULES:
- Sound 100% like an authentic, playful human creator — NEVER corporate, NEVER AI-sounding, NEVER say "brain reset"!
- Keep it super crisp: 1 short sentence (<= 115 chars), max 1-2 emojis.
- Make it SPECIFIC to this video's visual/sound/race/sync moment (e.g., team prediction, "did you hear the pitch shift at 0:12?", "be honest: 1-10 how satisfying was that sound?").

Return ONLY JSON: {{"comment": "..."}}"""
    res = engine.generate_json(prompt, use_search=False, temperature=0.8, timeout=45)
    txt = re.sub(r"\s+", " ", str(res.get("comment") or "")).strip()
    return txt[:180]


def _generate_viewer_reply(engine, pair, platform, title, viewer_author, viewer_text):
    handle = "@loop.smooth" if pair == "pair1" else "@balls.bouncy"
    prompt = f"""You are the witty, warm human creator behind {handle} replying to a real viewer comment on your {platform} short.
VIDEO TITLE: {title}
VIEWER ({viewer_author}): "{viewer_text}"

STRICT RULES:
- Reply like a real friendly human creator (1 short playful sentence, <= 120 chars, 0-1 emoji).
- Acknowledge what the viewer specifically said — NEVER generic "Thanks for watching!" or robotic AI phrasing.
- If they requested a shape/color/sound/idea, hype it up!

Return ONLY JSON: {{"reply": "..."}}"""
    res = engine.generate_json(prompt, use_search=False, temperature=0.75, timeout=45)
    txt = re.sub(r"\s+", " ", str(res.get("reply") or "")).strip()
    return txt[:180]


def engage_youtube(pair, yt_targets, commented_ids, replied_ids, engine, mode, budget):
    creds = get_pair_credentials(pair)
    yt_tok = creds.get("yt_token")
    posted_first, posted_replies, new_cids, new_rids, warnings = [], [], [], [], []
    if not yt_tok:
        warnings.append(f"{pair}_yt: missing OAuth token")
        return posted_first, posted_replies, new_cids, new_rids, warnings

    try:
        access_token = refresh_youtube_access_token(yt_tok)
    except Exception as exc:
        warnings.append(f"{pair}_yt token refresh failed: {exc}")
        return posted_first, posted_replies, new_cids, new_rids, warnings

    headers = {"Authorization": f"Bearer {access_token}", "Content-Type": "application/json"}

    # Fetch our own channel ID so we never reply to ourselves
    my_channel_id = ""
    try:
        ch_r = requests.get(f"{URL_GOOGLE_API}/youtube/v3/channels", headers=headers, params={"part": "id", "mine": "true"}, timeout=15)
        if ch_r.status_code == 200 and (ch_r.json().get("items") or []):
            my_channel_id = ch_r.json()["items"][0].get("id") or ""
    except Exception:
        pass

    # 1. Seed first comment on freshly published Shorts (only top 2 newest uncommented)
    if mode in ("auto", "post_first_comment") and budget["left"] > 0:
        uncommented_yt = [t for t in yt_targets if f"yt:{t['id']}" not in commented_ids][:2]
        for t in uncommented_yt:
            if budget["left"] <= 0:
                break
            cid_key = f"yt:{t['id']}"
            try:
                # Check if our channel already commented on this video
                lst = requests.get(
                    f"{URL_GOOGLE_API}/youtube/v3/commentThreads",
                    headers=headers,
                    params={"part": "snippet", "videoId": t["id"], "maxResults": 10},
                    timeout=15,
                )
                if lst.status_code == 200:
                    items = lst.json().get("items") or []
                    if any(((it.get("snippet", {}).get("topLevelComment", {}).get("snippet", {}).get("authorChannelId") or {}).get("value") == my_channel_id and my_channel_id) for it in items):
                        new_cids.append(cid_key)
                        continue
                comment_text = _generate_first_comment(engine, pair, "YouTube Shorts", t["title"], t["caption"])
                if not comment_text:
                    continue
                ins = requests.post(
                    f"{URL_GOOGLE_API}/youtube/v3/commentThreads",
                    headers=headers,
                    params={"part": "snippet"},
                    json={"snippet": {"videoId": t["id"], "topLevelComment": {"snippet": {"textOriginal": comment_text}}}},
                    timeout=20,
                )
                if ins.status_code in (200, 201):
                    budget["left"] -= 1
                    new_cids.append(cid_key)
                    posted_first.append({"pair": pair, "platform": "youtube", "video_id": t["id"], "comment": comment_text})
                    print(f"[CommentEngager] Posted YT first comment on {t['id']}: {comment_text}", flush=True)
                elif ins.status_code in (401, 403):
                    warnings.append(f"{pair}_yt write scope missing (HTTP {ins.status_code} — needs youtube.force-ssl): {ins.text[:160]}")
                    break
                else:
                    warnings.append(f"{pair}_yt comment HTTP {ins.status_code} on {t['id']}: {ins.text[:140]}")
            except Exception as exc:
                warnings.append(f"{pair}_yt first comment error on {t['id']}: {exc}")

    # 2. Reply to unanswered real viewer comments
    if mode in ("auto", "reply_comments") and budget["left"] > 0:
        for t in yt_targets[:5]:
            if budget["left"] <= 0:
                break
            try:
                lst = requests.get(
                    f"{URL_GOOGLE_API}/youtube/v3/commentThreads",
                    headers=headers,
                    params={"part": "snippet,replies", "videoId": t["id"], "maxResults": 10, "order": "time"},
                    timeout=15,
                )
                if lst.status_code != 200:
                    continue
                for it in lst.json().get("items") or []:
                    if budget["left"] <= 0:
                        break
                    top = (it.get("snippet") or {}).get("topLevelComment") or {}
                    top_id = top.get("id") or it.get("id") or ""
                    snip = top.get("snippet") or {}
                    author_ch = (snip.get("authorChannelId") or {}).get("value") or ""
                    text = snip.get("textOriginal") or snip.get("textDisplay") or ""
                    if not top_id or (my_channel_id and author_ch == my_channel_id) or _is_spam_comment(text):
                        continue
                    rkey = f"yt_c:{top_id}"
                    if rkey in replied_ids:
                        continue
                    existing_replies = (it.get("replies") or {}).get("comments") or []
                    if any(((rc.get("snippet", {}).get("authorChannelId") or {}).get("value") == my_channel_id and my_channel_id) for rc in existing_replies):
                        new_rids.append(rkey)
                        continue
                    reply_text = _generate_viewer_reply(engine, pair, "YouTube Shorts", t["title"], snip.get("authorDisplayName") or "viewer", text)
                    if not reply_text:
                        continue
                    rep = requests.post(
                        f"{URL_GOOGLE_API}/youtube/v3/comments",
                        headers=headers,
                        params={"part": "snippet"},
                        json={"snippet": {"parentId": top_id, "textOriginal": reply_text}},
                        timeout=20,
                    )
                    if rep.status_code in (200, 201):
                        budget["left"] -= 1
                        new_rids.append(rkey)
                        posted_replies.append({"pair": pair, "platform": "youtube", "video_id": t["id"], "viewer": text[:80], "reply": reply_text})
                        print(f"[CommentEngager] Replied YT comment on {t['id']}: {reply_text}", flush=True)
                    elif rep.status_code in (401, 403):
                        warnings.append(f"{pair}_yt reply scope missing (HTTP {rep.status_code} — needs youtube.force-ssl)")
                        return posted_first, posted_replies, new_cids, new_rids, warnings
            except Exception as exc:
                warnings.append(f"{pair}_yt reply error on {t['id']}: {exc}")

    return posted_first, posted_replies, new_cids, new_rids, warnings


def engage_instagram(pair, ig_targets, commented_ids, replied_ids, engine, mode, budget):
    creds = get_pair_credentials(pair)
    ig_uid = creds.get("ig_user_id") or ""
    ig_tok = creds.get("ig_access_token") or ""
    posted_first, posted_replies, new_cids, new_rids, warnings = [], [], [], [], []
    if not (ig_uid and ig_tok):
        warnings.append(f"{pair}_ig: missing IG credentials")
        return posted_first, posted_replies, new_cids, new_rids, warnings

    base = _ig_graph_base(ig_tok)
    my_username = "loop.smooth" if pair == "pair1" else "balls.bouncy"
    try:
        me = requests.get(f"{base}/{ig_uid}", params={"fields": "username", "access_token": ig_tok}, timeout=12)
        if me.status_code == 200 and me.json().get("username"):
            my_username = str(me.json()["username"]).lower()
    except Exception:
        pass

    # 1. Seed first comment on freshly published Reels (top 2 newest uncommented)
    if mode in ("auto", "post_first_comment") and budget["left"] > 0:
        uncommented_ig = [t for t in ig_targets if f"ig:{t['id']}" not in commented_ids][:2]
        for t in uncommented_ig:
            if budget["left"] <= 0:
                break
            cid_key = f"ig:{t['id']}"
            try:
                lst = requests.get(
                    f"{base}/{t['id']}/comments",
                    params={"fields": "id,username,text", "limit": 10, "access_token": ig_tok},
                    timeout=15,
                )
                if lst.status_code == 200:
                    existing = lst.json().get("data") or []
                    if any(str(c.get("username") or "").lower() == my_username for c in existing):
                        new_cids.append(cid_key)
                        continue
                comment_text = _generate_first_comment(engine, pair, "Instagram Reels", t["title"], t["caption"])
                if not comment_text:
                    continue
                ins = requests.post(
                    f"{base}/{t['id']}/comments",
                    data={"message": comment_text, "access_token": ig_tok},
                    timeout=20,
                )
                if ins.status_code in (200, 201) and ins.json().get("id"):
                    budget["left"] -= 1
                    new_cids.append(cid_key)
                    posted_first.append({"pair": pair, "platform": "instagram", "media_id": t["id"], "comment": comment_text})
                    print(f"[CommentEngager] Posted IG first comment on {t['id']}: {comment_text}", flush=True)
                else:
                    warnings.append(f"{pair}_ig comment HTTP {ins.status_code} on {t['id']}: {ins.text[:160]}")
                    if ins.status_code in (400, 401, 403) and re.search(r"permission|scope|oauth|(#10|#200)", ins.text, flags=re.I):
                        break
            except Exception as exc:
                warnings.append(f"{pair}_ig first comment error on {t['id']}: {exc}")

    # 2. Reply to unanswered real viewer comments
    if mode in ("auto", "reply_comments") and budget["left"] > 0:
        for t in ig_targets[:5]:
            if budget["left"] <= 0:
                break
            try:
                lst = requests.get(
                    f"{base}/{t['id']}/comments",
                    params={"fields": "id,text,username,replies{id,username}", "limit": 10, "access_token": ig_tok},
                    timeout=15,
                )
                if lst.status_code != 200:
                    continue
                for c in lst.json().get("data") or []:
                    if budget["left"] <= 0:
                        break
                    cid = c.get("id") or ""
                    user = str(c.get("username") or "").lower()
                    text = c.get("text") or ""
                    if not cid or user == my_username or _is_spam_comment(text):
                        continue
                    rkey = f"ig_c:{cid}"
                    if rkey in replied_ids:
                        continue
                    reps = (c.get("replies") or {}).get("data") or []
                    if any(str(rp.get("username") or "").lower() == my_username for rp in reps):
                        new_rids.append(rkey)
                        continue
                    reply_text = _generate_viewer_reply(engine, pair, "Instagram Reels", t["title"], user or "viewer", text)
                    if not reply_text:
                        continue
                    rep = requests.post(
                        f"{base}/{cid}/replies",
                        data={"message": reply_text, "access_token": ig_tok},
                        timeout=20,
                    )
                    if rep.status_code in (200, 201) and rep.json().get("id"):
                        budget["left"] -= 1
                        new_rids.append(rkey)
                        posted_replies.append({"pair": pair, "platform": "instagram", "media_id": t["id"], "viewer": text[:80], "reply": reply_text})
                        print(f"[CommentEngager] Replied IG comment on {t['id']}: {reply_text}", flush=True)
                    elif rep.status_code in (400, 401, 403):
                        warnings.append(f"{pair}_ig reply HTTP {rep.status_code}: {rep.text[:150]}")
                        return posted_first, posted_replies, new_cids, new_rids, warnings
            except Exception as exc:
                warnings.append(f"{pair}_ig reply error on {t['id']}: {exc}")

    return posted_first, posted_replies, new_cids, new_rids, warnings


def main():
    ap = argparse.ArgumentParser(description="Pravaah Hand #10: Multi-Channel Comment Engager")
    ap.add_argument("--mode", default=env_clean("INPUT_MODE", "auto") or "auto")
    ap.add_argument("--channel-pair", default=env_clean("INPUT_CHANNEL_PAIR", "all") or "all")
    ap.add_argument("--max-actions", type=int, default=int(env_clean("INPUT_MAX_ACTIONS", "5") or 5))
    ap.add_argument("--video-id", default=env_clean("INPUT_VIDEO_ID", ""))
    ap.add_argument("--ig-media-id", default=env_clean("INPUT_IG_MEDIA_ID", ""))
    args = ap.parse_args()

    mode = args.mode.strip().lower()
    if mode not in ("auto", "post_first_comment", "reply_comments"):
        mode = "auto"
    max_actions = max(1, min(8, int(args.max_actions)))
    worker_url = clean_url(env_clean("PRAVAAH_WORKER_URL"))
    secret = env_clean("PRAVAAH_CALLBACK_SECRET")

    try:
        state = fetch_brain_state(worker_url) if worker_url else {}
        eng_state = state.get("engagement_state") or {}
        commented_ids = set(eng_state.get("commented_ids") or [])
        replied_ids = set(eng_state.get("replied_ids") or [])
        prev_blocked = eng_state.get("write_blocked") if isinstance(eng_state.get("write_blocked"), dict) else {}
        pairs = ["pair1", "pair2"] if args.channel_pair.lower() == "all" else [args.channel_pair.lower()]

        def _is_scope_blocked(plat_key):
            rec = prev_blocked.get(plat_key)
            if not isinstance(rec, dict) or not rec.get("at_utc"):
                return False
            try:
                dt = datetime.fromisoformat(str(rec["at_utc"]).replace("Z", "+00:00"))
                return (datetime.now(timezone.utc) - dt) < timedelta(days=7)
            except Exception:
                return False

        def _extract_scope_block(warnings_list):
            for w in warnings_list or []:
                if re.search(r"(401|403|scope|permission|oauth|force-ssl|#10|#200|missing OAuth|missing IG)", str(w), flags=re.I):
                    return str(w)[:180]
            return ""

        engine = GeminiEngine()
        budget = {"left": max_actions}
        all_first, all_replies, all_cids, all_rids, all_warnings = [], [], [], [], []
        blocked_platforms = {}
        platform_stats = {}

        for pair in pairs:
            if budget["left"] <= 0:
                break
            yt_targets, ig_targets = _recent_published_targets(
                state,
                pair,
                explicit_yt_id=args.video_id if len(pairs) == 1 else "",
                explicit_ig_id=args.ig_media_id if len(pairs) == 1 else "",
            )
            yt_key = f"{pair}_yt"
            if _is_scope_blocked(yt_key) and not args.video_id:
                platform_stats[yt_key] = {"first": 0, "replies": 0, "skipped_blocked": True}
            else:
                f1, r1, c1, ri1, w1 = engage_youtube(pair, yt_targets, commented_ids, replied_ids, engine, mode, budget)
                all_first.extend(f1); all_replies.extend(r1); all_cids.extend(c1); all_rids.extend(ri1); all_warnings.extend(w1)
                blk1 = _extract_scope_block(w1)
                if blk1 and not (f1 or r1):
                    blocked_platforms[yt_key] = blk1
                platform_stats[yt_key] = {"first": len(f1), "replies": len(r1), "blocked": bool(blk1 and not (f1 or r1))}

            ig_key = f"{pair}_ig"
            if budget["left"] > 0:
                if _is_scope_blocked(ig_key) and not args.ig_media_id:
                    platform_stats[ig_key] = {"first": 0, "replies": 0, "skipped_blocked": True}
                else:
                    f2, r2, c2, ri2, w2 = engage_instagram(pair, ig_targets, commented_ids, replied_ids, engine, mode, budget)
                    all_first.extend(f2); all_replies.extend(r2); all_cids.extend(c2); all_rids.extend(ri2); all_warnings.extend(w2)
                    blk2 = _extract_scope_block(w2)
                    if blk2 and not (f2 or r2):
                        blocked_platforms[ig_key] = blk2
                    platform_stats[ig_key] = {"first": len(f2), "replies": len(r2), "blocked": bool(blk2 and not (f2 or r2))}

        result = {
            "mode": mode,
            "channel_pair": args.channel_pair,
            "first_comments_posted": all_first,
            "replies_posted": all_replies,
            "newly_commented_ids": list(dict.fromkeys(all_cids)),
            "newly_replied_ids": list(dict.fromkeys(all_rids)),
            "scope_warnings": all_warnings[:8],
            "blocked_platforms": blocked_platforms,
            "platform_stats": platform_stats,
            "ran_at_utc": datetime.now(timezone.utc).isoformat(),
        }
        with open("comment_engager_output.json", "w", encoding="utf-8") as fh:
            json.dump(result, fh, indent=2, ensure_ascii=False)

        post_callback(worker_url, secret, {
            "hand": "comment_engager",
            "channel_pair": args.channel_pair,
            "data": result,
        })
        print(f"[CommentEngager] Done: {len(all_first)} first comment(s), {len(all_replies)} reply(ies), {len(all_warnings)} warning(s), blocked={list(blocked_platforms.keys())}.", flush=True)

    except Exception as err:
        err_msg = f"comment_engager failed: {err}"
        print(f"[CommentEngager ERROR] {err_msg}", file=sys.stderr, flush=True)
        try:
            post_callback(worker_url, secret, {
                "hand": "comment_engager_failed",
                "channel_pair": args.channel_pair,
                "data": {"error": err_msg[:300], "mode": mode},
            })
        except Exception as cb_err:
            print(f"[Callback ERROR] {cb_err}", file=sys.stderr, flush=True)
        sys.exit(1)


if __name__ == "__main__":
    main()
