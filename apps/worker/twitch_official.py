"""Authorized Twitch Helix VOD clip fallback.

Uses Twitch's official VOD clip creation and download endpoints. Requires an
authorized token; never scrapes Twitch pages or bypasses access controls.
"""
import os
import re
import time
from pathlib import Path
from urllib.parse import urlparse

import requests

API = "https://api.twitch.tv/helix"


def _config():
    client_id = os.getenv("TWITCH_CLIENT_ID", "").strip()
    token = os.getenv("TWITCH_ACCESS_TOKEN", "").strip()
    editor_id = os.getenv("TWITCH_EDITOR_ID", "").strip()
    if not (client_id and token and editor_id):
        raise RuntimeError(
            "Twitch official fallback is not connected. Configure TWITCH_CLIENT_ID, "
            "TWITCH_ACCESS_TOKEN and TWITCH_EDITOR_ID on the worker. The token must "
            "have editor:manage:clips or channel:manage:clips authorization."
        )
    return client_id, token, editor_id


def _request(method, path, client_id, token, **kwargs):
    headers = {
        "Client-Id": client_id,
        "Authorization": f"Bearer {token}",
        "Accept": "application/json",
    }
    response = requests.request(method, f"{API}{path}", headers=headers,
                                timeout=(10, 30), **kwargs)
    if response.status_code >= 400:
        detail = response.text[:800]
        raise RuntimeError(f"Twitch API {response.status_code}: {detail}")
    return response.json()


def _vod_id(url):
    host = (urlparse(url).hostname or "").lower()
    if not (host == "twitch.tv" or host.endswith(".twitch.tv")):
        raise RuntimeError("Not a Twitch VOD URL.")
    match = re.search(r"/videos/(\d+)", urlparse(url).path)
    if not match:
        raise RuntimeError("Twitch official fallback currently supports /videos/<id> VOD links.")
    return match.group(1)


def download_vod_clip(url, start, end, workdir, max_bytes):
    client_id, token, editor_id = _config()
    duration = min(60.0, max(5.0, float(end) - float(start)))
    if duration < 5 or float(start) < 0:
        raise RuntimeError("Twitch VOD clip range must be between 5 and 60 seconds.")
    vod_id = _vod_id(url)
    video_data = _request("GET", "/videos", client_id, token,
                          params={"id": vod_id}).get("data") or []
    if not video_data:
        raise RuntimeError("Twitch could not find this VOD with the connected authorization.")
    broadcaster_id = str(video_data[0].get("user_id") or "")
    if not broadcaster_id:
        raise RuntimeError("Twitch did not return the VOD broadcaster ID.")

    # Twitch's vod_offset is the end point of the requested clip.
    vod_offset = int(round(float(end)))
    if vod_offset < duration:
        raise RuntimeError("Selected Twitch clip range is outside the VOD.")
    created = _request(
        "POST", "/videos/clips", client_id, token,
        params={
            "editor_id": editor_id,
            "broadcaster_id": broadcaster_id,
            "vod_id": vod_id,
            "vod_offset": vod_offset,
            "duration": round(duration, 1),
            "title": "AI Clip Studio highlight",
        },
    ).get("data") or []
    if not created or not created[0].get("id"):
        raise RuntimeError("Twitch did not create a VOD clip.")
    clip_id = str(created[0]["id"])

    download_url = None
    for _ in range(12):
        downloads = _request(
            "GET", "/clips/downloads", client_id, token,
            params={
                "editor_id": editor_id,
                "broadcaster_id": broadcaster_id,
                "clip_id": clip_id,
            },
        ).get("data") or []
        if downloads:
            download_url = downloads[0].get("landscape_download_url")
            if download_url:
                break
        time.sleep(5)
    if not download_url:
        raise RuntimeError("Twitch did not provide a clip download URL within 60 seconds.")

    parsed = urlparse(download_url)
    if parsed.scheme != "https" or not parsed.hostname:
        raise RuntimeError("Twitch returned an invalid temporary download URL.")
    response = requests.get(download_url, stream=True, timeout=(15, 60))
    try:
        response.raise_for_status()
        content_type = response.headers.get("Content-Type", "").split(";")[0].lower()
        if not (content_type.startswith("video/") or content_type == "application/octet-stream"):
            raise RuntimeError("Twitch clip URL did not return a video file.")
        output = Path(workdir) / "twitch-official-clip.mp4"
        total = 0
        with output.open("wb") as handle:
            for chunk in response.iter_content(chunk_size=1024 * 1024):
                if not chunk:
                    continue
                total += len(chunk)
                if total > max_bytes:
                    raise RuntimeError("Twitch official clip exceeds the worker size limit.")
                handle.write(chunk)
        if total == 0:
            raise RuntimeError("Twitch official clip download was empty.")
        return output
    finally:
        response.close()
