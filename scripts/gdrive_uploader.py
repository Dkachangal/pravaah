#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Google Drive Store Room Manager for Pravaah
- Supports OAuth2 refresh token JSON (GDRIVE_TOKEN_JSON) or Service Account JSON (GDRIVE_SERVICE_ACCOUNT_JSON)
- Organizes rendered videos inside GDRIVE_FOLDER_ID or auto-creates Pravaah_StoreRoom/<channel_pair>
- Lists live MP4 inventory in Store Room so Brain KV stockpile count never drifts from reality
"""
import os
import json
import time
import base64
import requests

SCHEME = "https:" + "//"


def _host(*parts):
    return SCHEME + ".".join(parts)


URL_GOOGLE_API = _host("www", "googleapis", "com")
URL_GOOGLE_OAUTH = _host("oauth2", "googleapis", "com")
URL_DRIVE_WEB = _host("drive", "google", "com")


def _env_clean(name, default=""):
    return os.getenv(name, default).strip().strip('"').strip("'")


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


def _token_from_oauth():
    tok = _parse_json_secret(_env_clean("GDRIVE_TOKEN_JSON") or _env_clean("GOOGLE_DRIVE_TOKEN_JSON"))
    if not tok:
        return None
    sec = _parse_json_secret(_env_clean("GDRIVE_CLIENT_SECRETS_JSON") or _env_clean("YT_CLIENT_SECRETS_JSON"))
    client = sec.get("installed") or sec.get("web") or sec
    cid = tok.get("client_id") or _env_clean("GDRIVE_CLIENT_ID") or client.get("client_id")
    csec = tok.get("client_secret") or _env_clean("GDRIVE_CLIENT_SECRET") or client.get("client_secret")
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


def _token_from_service_account():
    sa = _parse_json_secret(_env_clean("GDRIVE_SERVICE_ACCOUNT_JSON") or _env_clean("GOOGLE_SERVICE_ACCOUNT_JSON"))
    if not sa or sa.get("type") != "service_account":
        return None
    try:
        from cryptography.hazmat.primitives import hashes, serialization
        from cryptography.hazmat.primitives.asymmetric import padding
    except ImportError as e:
        raise RuntimeError("cryptography package required for Service Account auth") from e

    now = int(time.time())
    header = {"alg": "RS256", "typ": "JWT"}
    claim = {
        "iss": sa["client_email"],
        "scope": f"{URL_GOOGLE_API}/auth/drive.file {URL_GOOGLE_API}/auth/drive",
        "aud": f"{URL_GOOGLE_OAUTH}/token",
        "iat": now,
        "exp": now + 3600,
    }

    def b64url(data):
        return base64.urlsafe_b64encode(json.dumps(data, separators=(",", ":")).encode()).rstrip(b"=")

    signing_input = b64url(header) + b"." + b64url(claim)
    private_key = serialization.load_pem_private_key(sa["private_key"].encode("utf-8"), password=None)
    signature = private_key.sign(signing_input, padding.PKCS1v15(), hashes.SHA256())
    jwt_assertion = (signing_input + b"." + base64.urlsafe_b64encode(signature).rstrip(b"=")).decode("utf-8")

    r = requests.post(
        f"{URL_GOOGLE_OAUTH}/token",
        data={
            "grant_type": "urn:ietf:params:oauth:grant-type:jwt-bearer",
            "assertion": jwt_assertion,
        },
        timeout=20,
    )
    if r.status_code != 200:
        raise RuntimeError(f"Service account token exchange failed ({r.status_code}): {r.text[:220]}")
    return r.json().get("access_token"), sa.get("client_email", "")


def get_drive_auth():
    oauth_tok = _token_from_oauth()
    if oauth_tok:
        return oauth_tok, "oauth", ""
    sa_res = _token_from_service_account()
    if sa_res:
        return sa_res[0], "service_account", sa_res[1]
    raise RuntimeError("No Google Drive credentials found. Set GDRIVE_TOKEN_JSON or GDRIVE_SERVICE_ACCOUNT_JSON.")


def get_drive_access_token():
    return get_drive_auth()[0]


def _find_shared_root_folder(token):
    headers = {"Authorization": f"Bearer {token}"}
    r = requests.get(
        f"{URL_GOOGLE_API}/drive/v3/files",
        headers=headers,
        params={
            "q": "mimeType = 'application/vnd.google-apps.folder' and trashed = false and sharedWithMe = true",
            "fields": "files(id,name)",
            "pageSize": 10,
            "includeItemsFromAllDrives": "true",
            "supportsAllDrives": "true",
        },
        timeout=15,
    )
    if r.status_code == 200:
        files = r.json().get("files") or []
        for f in files:
            if "pravaah" in f.get("name", "").lower():
                return f["id"]
        if files:
            return files[0]["id"]
    return None


def _find_or_create_folder(token, folder_name, parent_id=None):
    headers = {"Authorization": f"Bearer {token}"}
    q_parts = [
        f"name = '{folder_name}'",
        "mimeType = 'application/vnd.google-apps.folder'",
        "trashed = false",
    ]
    if parent_id:
        q_parts.append(f"'{parent_id}' in parents")

    r = requests.get(
        f"{URL_GOOGLE_API}/drive/v3/files",
        headers=headers,
        params={
            "q": " and ".join(q_parts),
            "fields": "files(id,name)",
            "pageSize": 5,
            "includeItemsFromAllDrives": "true",
            "supportsAllDrives": "true",
        },
        timeout=15,
    )
    if r.status_code == 200:
        files = r.json().get("files") or []
        if files:
            return files[0]["id"]

    meta = {"name": folder_name, "mimeType": "application/vnd.google-apps.folder"}
    if parent_id:
        meta["parents"] = [parent_id]
    cr = requests.post(
        f"{URL_GOOGLE_API}/drive/v3/files?supportsAllDrives=true",
        headers={**headers, "Content-Type": "application/json"},
        json=meta,
        timeout=15,
    )
    if cr.status_code not in (200, 201):
        raise RuntimeError(f"Failed to create Drive folder '{folder_name}': {cr.text[:220]}")
    return cr.json()["id"]


def _resolve_pair_folder_id(token, auth_mode, sa_email, channel_pair):
    base_folder_id = _env_clean("GDRIVE_FOLDER_ID")
    if not base_folder_id and auth_mode == "service_account":
        base_folder_id = _find_shared_root_folder(token)
        if not base_folder_id:
            raise RuntimeError(
                f"Service Account ({sa_email}) has 0 GB personal Drive quota and no shared folder was found."
            )
    if not base_folder_id:
        base_folder_id = _find_or_create_folder(token, "Pravaah_StoreRoom")
    return _find_or_create_folder(token, channel_pair, parent_id=base_folder_id)


def list_store_room_videos(channel_pair="pair1"):
    """Lists all actual non-trashed MP4 videos inside Pravaah_StoreRoom/<channel_pair>."""
    token, auth_mode, sa_email = get_drive_auth()
    pair_folder_id = _resolve_pair_folder_id(token, auth_mode, sa_email, channel_pair)
    headers = {"Authorization": f"Bearer {token}"}
    q = f"'{pair_folder_id}' in parents and mimeType = 'video/mp4' and trashed = false"
    r = requests.get(
        f"{URL_GOOGLE_API}/drive/v3/files",
        headers=headers,
        params={
            "q": q,
            "fields": "files(id,name,size,createdTime,webViewLink)",
            "orderBy": "createdTime asc",
            "pageSize": 50,
            "includeItemsFromAllDrives": "true",
            "supportsAllDrives": "true",
        },
        timeout=20,
    )
    if r.status_code != 200:
        raise RuntimeError(f"Drive file listing failed ({r.status_code}): {r.text[:240]}")

    files_out = []
    for f in r.json().get("files") or []:
        fid = f.get("id")
        if not fid:
            continue
        files_out.append({
            "drive_file_id": fid,
            "name": f.get("name", ""),
            "size_bytes": int(f.get("size", 0) or 0),
            "created_time": f.get("createdTime", ""),
            "web_view_link": f.get("webViewLink") or f"{URL_DRIVE_WEB}/file/d/{fid}/view",
        })
    return files_out


def upload_video_to_drive(file_path, drive_filename, channel_pair="pair1", description=""):
    token, auth_mode, sa_email = get_drive_auth()
    pair_folder_id = _resolve_pair_folder_id(token, auth_mode, sa_email, channel_pair)

    metadata = {
        "name": drive_filename,
        "parents": [pair_folder_id],
        "description": description[:1000],
    }

    boundary = "pravaah_multipart_boundary_720p"
    with open(file_path, "rb") as f:
        video_bytes = f.read()

    body = (
        f"--{boundary}\r\n"
        "Content-Type: application/json; charset=UTF-8\r\n\r\n"
        f"{json.dumps(metadata)}\r\n"
        f"--{boundary}\r\n"
        "Content-Type: video/mp4\r\n\r\n"
    ).encode("utf-8") + video_bytes + f"\r\n--{boundary}--\r\n".encode("utf-8")

    r = requests.post(
        f"{URL_GOOGLE_API}/upload/drive/v3/files?uploadType=multipart&supportsAllDrives=true&fields=id,name,size,webViewLink,webContentLink",
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": f"multipart/related; boundary={boundary}",
        },
        data=body,
        timeout=120,
    )
    if r.status_code not in (200, 201):
        raise RuntimeError(f"Drive upload failed ({r.status_code}): {r.text[:300]}")

    info = r.json()
    file_id = info["id"]

    try:
        requests.post(
            f"{URL_GOOGLE_API}/drive/v3/files/{file_id}/permissions?supportsAllDrives=true",
            headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
            json={"role": "reader", "type": "anyone"},
            timeout=15,
        )
    except Exception:
        pass

    return {
        "drive_file_id": file_id,
        "drive_file_name": info.get("name", drive_filename),
        "folder_id": pair_folder_id,
        "size_bytes": int(info.get("size", len(video_bytes)) or len(video_bytes)),
        "web_view_link": info.get("webViewLink") or f"{URL_DRIVE_WEB}/file/d/{file_id}/view",
        "download_url": f"{URL_GOOGLE_API}/drive/v3/files/{file_id}?alt=media",
    }