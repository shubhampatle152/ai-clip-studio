"""Safe ingestion for authorized, directly downloadable video files.

Platform watch-page URLs are intentionally not treated as media URLs. Use a
platform-approved export/API or an owner-authorized direct media URL instead.
"""
import ipaddress
import socket
from urllib.parse import urlparse

import requests

MAX_REDIRECTS = 5
CHUNK_SIZE = 1024 * 1024
PLATFORM_HOSTS = {
    "youtube.com", "www.youtube.com", "m.youtube.com", "youtu.be",
    "twitch.tv", "www.twitch.tv", "clips.twitch.tv",
}


def _validate_public_https_url(url):
    parsed = urlparse(url)
    if parsed.scheme != "https" or not parsed.hostname:
        raise RuntimeError("Video links must use a public HTTPS URL.")
    if parsed.username or parsed.password:
        raise RuntimeError("Video URLs containing embedded credentials are not accepted.")
    host = parsed.hostname.lower().rstrip(".")
    if host in PLATFORM_HOSTS or host.endswith(".youtube.com") or host.endswith(".twitch.tv"):
        raise RuntimeError(
            "This is a platform watch-page link, not a direct video file. "
            "YouTube/Twitch watch links need a platform-approved or owner-authorized source integration."
        )
    try:
        addresses = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
    except socket.gaierror as exc:
        raise RuntimeError("The video host could not be resolved.") from exc
    if not addresses:
        raise RuntimeError("The video host could not be resolved.")
    for item in addresses:
        ip = ipaddress.ip_address(item[4][0])
        if not ip.is_global:
            raise RuntimeError("Private or local network video hosts are blocked.")
    return host


def download_authorized_direct_url(url, target, max_bytes):
    """Stream an authorized public video file to disk with redirect/SSRF guards."""
    current = url
    session = requests.Session()
    session.headers.update({"User-Agent": "AI-Clip-Studio-Worker/1.0"})
    response = None
    try:
        for redirect_count in range(MAX_REDIRECTS + 1):
            _validate_public_https_url(current)
            response = session.get(
                current, stream=True, timeout=(15, 60), allow_redirects=False
            )
            if response.is_redirect or response.is_permanent_redirect:
                location = response.headers.get("Location")
                response.close()
                if not location or redirect_count == MAX_REDIRECTS:
                    raise RuntimeError("The video URL redirected too many times.")
                from urllib.parse import urljoin
                current = urljoin(current, location)
                continue
            response.raise_for_status()
            content_type = response.headers.get("Content-Type", "").split(";")[0].lower()
            if not (content_type.startswith("video/") or content_type == "application/octet-stream"):
                raise RuntimeError(
                    "The link did not return a video file. Use a direct authorized MP4/WebM/MOV URL."
                )
            length = response.headers.get("Content-Length")
            if length and int(length) > max_bytes:
                raise RuntimeError("The source video exceeds the worker size limit.")
            total = 0
            with target.open("wb") as output:
                for chunk in response.iter_content(chunk_size=CHUNK_SIZE):
                    if not chunk:
                        continue
                    total += len(chunk)
                    if total > max_bytes:
                        raise RuntimeError("The source video exceeds the worker size limit.")
                    output.write(chunk)
            if total == 0:
                raise RuntimeError("The direct video URL returned an empty file.")
            return
        raise RuntimeError("Could not resolve the video URL.")
    except requests.RequestException as exc:
        raise RuntimeError(f"Could not fetch the authorized video URL: {exc}") from exc
    finally:
        if response is not None:
            response.close()
        session.close()
