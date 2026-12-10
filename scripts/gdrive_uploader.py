#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Google Drive Store Room Uploader for Pravaah
- Supports OAuth2 refresh token JSON (GDRIVE_TOKEN_JSON) or Service Account JSON (GDRIVE_SERVICE_ACCOUNT_JSON)
- Organizes rendered videos inside GDRIVE_FOLDER_ID or auto-creates Pravaah_StoreRoom/<channel_pair>
- Uses Drive REST API v3 multipart upload (zero heavy google-api-python-client dependency)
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
    cid = tok.get("client_id") or client.get("client_id")
    csec = tok.get("client_secret") or client.get("client_secret")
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
    return r.json().get("access_token")


def get_drive_access_token():
    token = _token_from_oauth() or _token_from_service_account()
    if not token:
        raise RuntimeError(
            "No Google Drive credentials found. Set GDRIVE_TOKEN_JSON (OAuth) or GDRIVE_SERVICE_ACCOUNT_JSON."
        )
    return token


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
        params={"q": " and ".join(q_parts), "fields": "files(id,name)", "pageSize": 5},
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
        f"{URL_GOOGLE_API}/drive/v3/files",
        headers={**headers, "Content-Type": "application/json"},
        json=meta,
        timeout=15,
    )
    if cr.status_code not in (200, 201):
        raise RuntimeError(f"Failed to create Drive folder '{folder_name}': {cr.text[:200]}")
    return cr.json()["id"]


def upload_video_to_drive(file_path, drive_filename, channel_pair="pair1", description=""):
    token = get_drive_access_token()
    base_folder_id = _env_clean("GDRIVE_FOLDER_ID")

    if not base_folder_id:
        base_folder_id = _find_or_create_folder(token, "Pravaah_StoreRoom")
    pair_folder_id = _find_or_create_folder(token, channel_pair, parent_id=base_folder_id)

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
        f"{URL_GOOGLE_API}/upload/drive/v3/files?uploadType=multipart&fields=id,name,size,webViewLink,webContentLink",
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

    # Best-effort public read permission so preview/download links work across devices
    try:
        requests.post(
            f"{URL_GOOGLE_API}/drive/v3/files/{file_id}/permissions",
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