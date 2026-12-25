"""Authorized video ingestion for direct files and public platform VODs.

Only accept public, non-authenticated URLs from supported platforms. This does
not bypass private streams, DRM, login walls, or platform access controls.
"""
import base64
import ipaddress
import os
import socket
import subprocess
import tempfile
from pathlib import Path
from urllib.parse import urlparse

import requests

MAX_REDIRECTS = 5
CHUNK_SIZE = 1024 * 1024
PLATFORM_HOSTS = {
    "youtube.com", "www.youtube.com", "m.youtube.com", "youtu.be",
    "twitch.tv", "www.twitch.tv", "m.twitch.tv", "clips.twitch.tv",
    "kick.com", "www.kick.com", "m.kick.com",
}
PLATFORM_SUFFIXES = (".youtube.com", ".twitch.tv", ".kick.com")


def platform_for_url(url):
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower().rstrip(".")
    if host in {"youtube.com", "www.youtube.com", "m.youtube.com", "youtu.be"} or host.endswith(".youtube.com"):
        return "youtube"
    if host in {"twitch.tv", "www.twitch.tv", "m.twitch.tv", "clips.twitch.tv"} or host.endswith(".twitch.tv"):
        return "twitch"
    if host in {"kick.com", "www.kick.com", "m.kick.com"} or host.endswith(".kick.com"):
        return "kick"
    return None


def _validate_public_https_url(url):
    parsed = urlparse(url)
    if parsed.scheme != "https" or not parsed.hostname:
        raise RuntimeError("Video links must use a public HTTPS URL.")
    if parsed.username or parsed.password:
        raise RuntimeError("Video URLs containing embedded credentials are not accepted.")
    host = parsed.hostname.lower().rstrip(".")
    if host in PLATFORM_HOSTS or host.endswith(PLATFORM_SUFFIXES):
        raise RuntimeError("Platform watch-page URLs must use the platform VOD downloader.")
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


def _yt_dlp_command(url, output_template, cookie_args, client_args=()):
    return [
        "yt-dlp", "--ignore-config", "--no-warnings", "--no-progress",
        "--no-playlist", "--match-filter", "!is_live", *cookie_args,
        "--no-cache-dir", "--force-ipv4", "--socket-timeout", "30",
        "--retries", "2", "--fragment-retries", "2",
        *client_args,
        "--format", "best", "--print", "after_move:filepath",
        "--output", output_template, url,
    ]


def download_platform_vod(url, target, max_bytes):
    """Fetch a public VOD server-side into temporary worker storage.

    Uses yt-dlp's normal extractor first, then rotates supported YouTube player
    clients when YouTube returns its bot-verification challenge. This is a
    compatibility retry, not an authentication or access-control bypass.
    """
    platform = platform_for_url(url)
    if not platform:
        raise RuntimeError("Only YouTube, Twitch and Kick public video links are supported.")
    output_template = str(target.parent / "platform-source.%(ext)s")
    cookie_path = None
    cookie_args = ["--no-cookies"]
    cookie_secret = os.getenv("YOUTUBE_COOKIES_BASE64", "").strip()
    if platform == "youtube" and cookie_secret:
        try:
            cookie_bytes = base64.b64decode(cookie_secret, validate=True)
            if not cookie_bytes or b"\t" not in cookie_bytes or b"\n" not in cookie_bytes:
                raise ValueError("not a Netscape-format cookie file")
            handle = tempfile.NamedTemporaryFile(prefix="yt-cookies-", suffix=".txt", delete=False)
            cookie_path = handle.name
            try:
                os.chmod(cookie_path, 0o600)
                handle.write(cookie_bytes)
            finally:
                handle.close()
            cookie_args = ["--cookies", cookie_path]
        except Exception as exc:
            if cookie_path:
                Path(cookie_path).unlink(missing_ok=True)
            raise RuntimeError("YOUTUBE_COOKIES_BASE64 is invalid. Supply a base64-encoded Netscape cookies.txt export.") from exc

    attempts = [("default", ())]
    if platform == "youtube":
        attempts.extend([
            ("iOS", ("--extractor-args", "youtube:player_client=ios")),
            ("mobile web", ("--extractor-args", "youtube:player_client=mweb")),
            ("TV", ("--extractor-args", "youtube:player_client=tv")),
            ("Safari web", ("--extractor-args", "youtube:player_client=web_safari")),
            ("embedded web", ("--extractor-args", "youtube:player_client=web_embedded")),
            ("Android VR", ("--extractor-args", "youtube:player_client=android_vr")),
        ])

    result = None
    try:
        for index, (label, client_args) in enumerate(attempts):
            # Remove partial outputs from a failed attempt before trying another
            # player client so an incomplete file cannot be mistaken for success.
            for stale in target.parent.glob("platform-source.*"):
                if stale.is_file():
                    stale.unlink(missing_ok=True)
            command = _yt_dlp_command(url, output_template, cookie_args, client_args)
            log_prefix = f"yt-dlp attempt {index + 1}/{len(attempts)} ({label})"
            print(f"[clip-worker] {log_prefix}", flush=True)
            result = subprocess.run(
                command, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                text=True, timeout=1200,
            )
            if result.returncode == 0:
                break
            detail = ((result.stderr or "") + "\\n" + (result.stdout or "")).lower()
            # Only rotate player clients for the known YouTube verification
            # challenge. Other failures should be surfaced without masking them.
            if platform != "youtube" or "confirm you" not in detail:
                break
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError("The platform video download timed out (20-minute limit).") from exc
    finally:
        if cookie_path:
            Path(cookie_path).unlink(missing_ok=True)

    if result is None or result.returncode:
        detail = (result.stderr or result.stdout or "yt-dlp could not read this video").strip() if result else "yt-dlp did not start"
        detail = detail[-1800:]
        raise RuntimeError(
            "Could not download this public VOD. YouTube or the platform may be blocking "
            "server-side access, or the video may be private, age/login restricted, unavailable, "
            "or an active live stream. Tried the supported YouTube player-client fallbacks. "
            + detail
        )
    candidates = [
        p for p in target.parent.glob("platform-source.*")
        if p.is_file() and p.stat().st_size > 0
    ]
    if not candidates:
        detail = (result.stdout or result.stderr or "No output file was reported by yt-dlp").strip()
        raise RuntimeError("The platform extractor completed without producing a media file. " + detail[-1200:])
    source = max(candidates, key=lambda p: p.stat().st_size)
    if source.stat().st_size > max_bytes:
        source.unlink(missing_ok=True)
        raise RuntimeError("The downloaded source video exceeds the worker size limit.")
    source.replace(target)




def download_platform_full_fallback(url, target, max_bytes):
    """Fallback import path inspired by NeonClipping's yt-dlp link importer.

    Used only when audio-only or selected-section retrieval fails. It downloads
    a capped, <=720p source into worker temp storage; it never bypasses login,
    DRM, private-video, or bot-verification controls.
    """
    import yt_dlp

    target = Path(target)
    workdir = target.parent / (target.stem + "-full-import")
    workdir.mkdir(parents=True, exist_ok=True)
    options = {
        "noplaylist": True,
        "format": "best[height<=720][ext=mp4]/bestvideo[height<=720][ext=mp4]+bestaudio[ext=m4a]/best[height<=720]",
        "outtmpl": str(workdir / "source.%(ext)s"),
        "merge_output_format": "mp4",
        "socket_timeout": 20,
        "retries": 3,
        "fragment_retries": 3,
        "extractor_retries": 2,
        "max_filesize": max_bytes,
        "continuedl": False,
        "nopart": True,
        "quiet": True,
        "no_warnings": True,
    }
    try:
        with yt_dlp.YoutubeDL(options) as downloader:
            downloader.download([url])
    except Exception as exc:
        raise RuntimeError(
            "The alternate full-VOD importer also failed. The platform may be "
            "blocking server-side access or the VOD may be restricted. "
            + str(exc)[-1200:]
        ) from exc

    candidates = [p for p in workdir.iterdir()
                  if p.is_file() and p.suffix.lower() in {".mp4", ".mkv", ".webm"}]
    if not candidates:
        raise RuntimeError("The alternate VOD importer produced no playable video.")
    downloaded = max(candidates, key=lambda p: p.stat().st_size)
    if downloaded.stat().st_size > max_bytes:
        raise RuntimeError("The full VOD exceeds the worker source-size limit.")
    if downloaded.suffix.lower() == ".mp4":
        downloaded.replace(target)
    else:
        result = subprocess.run(
            ["ffmpeg", "-y", "-v", "error", "-i", str(downloaded),
             "-c:v", "libx264", "-preset", "veryfast", "-crf", "23",
             "-c:a", "aac", "-movflags", "+faststart", str(target)],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=3600,
        )
        if result.returncode:
            raise RuntimeError("Could not convert the alternate VOD import: " + (result.stderr or "")[-1000:])
    return target

def _platform_client_attempts(platform):
    attempts = [("default", ())]
    if platform == "youtube":
        attempts.extend([
            ("iOS", ("--extractor-args", "youtube:player_client=ios")),
            ("mobile web", ("--extractor-args", "youtube:player_client=mweb")),
            ("TV", ("--extractor-args", "youtube:player_client=tv")),
            ("Safari web", ("--extractor-args", "youtube:player_client=web_safari")),
            ("embedded web", ("--extractor-args", "youtube:player_client=web_embedded")),
            ("Android VR", ("--extractor-args", "youtube:player_client=android_vr")),
        ])
    return attempts

def _run_platform_attempts(url, platform, build_command, timeout=1200):
    last_result = None
    attempts = _platform_client_attempts(platform)
    for index, (label, client_args) in enumerate(attempts):
        command = build_command(client_args)
        print(f"[clip-worker] platform extraction {index + 1}/{len(attempts)} ({label})", flush=True)
        try:
            last_result = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                         text=True, timeout=timeout)
        except subprocess.TimeoutExpired as exc:
            raise RuntimeError("The platform extraction timed out.") from exc
        if last_result.returncode == 0:
            return last_result
        detail = ((last_result.stderr or "") + "\\n" + (last_result.stdout or "")).lower()
        # YouTube player clients can return different format sets (including
        # DRM-only formats). Try the next supported client before declaring the
        # VOD unavailable; this does not decrypt or bypass DRM-protected media.
        if platform != "youtube":
            break
        terminal_errors = ("video unavailable", "private video", "members-only",
                           "this live event will begin", "has been removed")
        if any(marker in detail for marker in terminal_errors):
            break
    detail = (last_result.stderr or last_result.stdout or "Platform extractor failed").strip() if last_result else "Platform extractor did not start"
    lowered = detail.lower()
    if "drm protected" in lowered or "requested format is not available" in lowered:
        raise RuntimeError(
            "This VOD did not expose a usable downloadable format to the worker (it may be DRM-protected). "
            "The app cannot decrypt or bypass DRM. Try another public VOD or use an authorized MP4 upload. "
            + detail[-1200:]
        )
    raise RuntimeError("Could not access this public VOD from the worker. The platform may be blocking server-side access, or the VOD may be unavailable/login-restricted. " + detail[-1600:])


def platform_video_duration(url):
    """Read VOD duration without downloading its video stream."""
    platform = platform_for_url(url)
    if not platform:
        raise RuntimeError("Unsupported platform URL.")
    result = _run_platform_attempts(
        url, platform,
        lambda client_args: ["yt-dlp", "--ignore-config", "--no-warnings", "--no-progress",
            "--no-playlist", "--skip-download", "--print", "%(duration)s",
            "--no-cache-dir", "--force-ipv4", "--socket-timeout", "30",
            "--retries", "2", *client_args, url],
        timeout=180,
    )
    values = [line.strip() for line in (result.stdout or "").splitlines() if line.strip()]
    try:
        duration = float(values[-1])
    except (ValueError, IndexError) as exc:
        raise RuntimeError("The platform did not provide a usable VOD duration.") from exc
    if not (duration > 0):
        raise RuntimeError("The platform returned an invalid VOD duration.")
    return duration


def _platform_media_file(url, output_template, format_selector, extra_args=(), timeout=1200):
    platform = platform_for_url(url)
    if not platform:
        raise RuntimeError("Unsupported platform URL.")
    def command(client_args):
        return ["yt-dlp", "--ignore-config", "--no-warnings", "--no-progress",
            "--no-playlist", "--match-filter", "!is_live", "--no-cookies",
            "--no-cache-dir", "--force-ipv4", "--socket-timeout", "30",
            "--retries", "2", "--fragment-retries", "2",
            "--format", format_selector, *extra_args, *client_args,
            "--print", "after_move:filepath", "--output", output_template, url]
    result = _run_platform_attempts(url, platform, command, timeout=timeout)
    reported = [Path(line.strip()) for line in (result.stdout or "").splitlines() if line.strip()]
    candidates = [p for p in reported if p.is_file() and p.stat().st_size > 0]
    if not candidates:
        candidates = [p for p in Path(output_template).parent.glob("platform-media.*")
                      if p.is_file() and p.stat().st_size > 0]
    if not candidates:
        raise RuntimeError("The platform extractor finished without producing a media file.")
    return max(candidates, key=lambda p: p.stat().st_size)


def download_platform_audio(url, target, max_bytes):
    """Download only the VOD audio stream for transcript/highlight analysis."""
    output_template = str(target.parent / "platform-media.%(ext)s")
    for stale in target.parent.glob("platform-media.*"):
        if stale.is_file():
            stale.unlink(missing_ok=True)
    source = _platform_media_file(url, output_template, "bestaudio")
    if source.stat().st_size > max_bytes:
        source.unlink(missing_ok=True)
        raise RuntimeError("The VOD audio stream exceeds the worker size limit.")
    source.replace(target)
    return target


def download_platform_section(url, start, end, target, max_bytes):
    """Fetch only a selected VOD time range, not the full video."""
    if end <= start or start < 0:
        raise RuntimeError("Invalid highlight time range.")
    output_template = str(target.parent / f"{target.stem}.%(ext)s")
    for stale in target.parent.glob(f"{target.stem}.*"):
        if stale.is_file():
            stale.unlink(missing_ok=True)
    section = f"*{max(0.0, float(start)):.3f}-{float(end):.3f}"
    try:
        source = _platform_media_file(
            url, output_template, "bestvideo*+bestaudio/best",
            extra_args=("--download-sections", section, "--force-keyframes-at-cuts",
                        "--merge-output-format", "mp4"),
            timeout=1800,
        )
    except RuntimeError as extraction_error:
        if platform_for_url(url) != "twitch":
            raise
        try:
            from twitch_official import download_vod_clip
            source = download_vod_clip(url, start, end, target.parent, max_bytes)
            print("[clip-worker] Twitch official VOD clip fallback succeeded.", flush=True)
        except Exception as official_error:
            raise RuntimeError(
                f"Standard Twitch section retrieval failed: {extraction_error}. "
                f"Official Twitch fallback unavailable: {official_error}"
            ) from official_error
    if source.stat().st_size > max_bytes:
        source.unlink(missing_ok=True)
        raise RuntimeError("A selected video section exceeds the worker size limit.")
    source.replace(target)
    return target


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
