import os
import re
import time
import math
import signal
import threading
from datetime import datetime, timezone
import tempfile
import subprocess
from pathlib import Path

import numpy as np
from faster_whisper import WhisperModel
from supabase import create_client
from ingestion import (download_authorized_direct_url, download_platform_vod, platform_for_url, platform_video_duration, download_platform_audio, download_platform_section, download_platform_full_fallback)
from visual_analysis import analyze_video

SUPABASE_URL = os.environ["SUPABASE_URL"].rstrip("/")
SUPABASE_SERVICE_ROLE_KEY = os.environ["SUPABASE_SERVICE_ROLE_KEY"]
SOURCE_BUCKET = os.getenv("SOURCE_VIDEO_BUCKET", "source-videos")
OUTPUT_BUCKET = os.getenv("OUTPUT_VIDEO_BUCKET", "generated-clips")
POLL_SECONDS = int(os.getenv("WORKER_POLL_SECONDS", "8"))
WHISPER_MODEL = os.getenv("WHISPER_MODEL", "base")
WHISPER_DEVICE = os.getenv("WHISPER_DEVICE", "cpu")
WHISPER_COMPUTE = os.getenv("WHISPER_COMPUTE_TYPE", "int8")
WHISPER_BEAM_SIZE = int(os.getenv("WHISPER_BEAM_SIZE", "1"))
CPU_THREADS = int(os.getenv("WORKER_CPU_THREADS", str(min(4, os.cpu_count() or 2))))
HEARTBEAT_SECONDS = int(os.getenv("WORKER_HEARTBEAT_SECONDS", "15"))
JOB_TIMEOUT_SECONDS = int(os.getenv("WORKER_JOB_TIMEOUT_SECONDS", "21600"))
COMMAND_TIMEOUT_SECONDS = int(os.getenv("WORKER_COMMAND_TIMEOUT_SECONDS", "14400"))
MAX_SOURCE_BYTES = int(os.getenv("MAX_SOURCE_BYTES", str(2 * 1024 * 1024 * 1024)))

supabase = create_client(SUPABASE_URL, SUPABASE_SERVICE_ROLE_KEY)
model = None
heartbeat_stop = threading.Event()
heartbeat_thread = None

def utc_now():
    return datetime.now(timezone.utc).isoformat()

def log(message):
    print(f"[clip-worker] {message}", flush=True)

def run(command):
    result = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=COMMAND_TIMEOUT_SECONDS)
    if result.returncode:
        raise RuntimeError((result.stderr or result.stdout or "Command failed")[-3000:])
    return result.stdout.strip()

def update_job(job_id, **values):
    supabase.table("jobs").update(values).eq("id", job_id).execute()

def ensure_not_cancelled(job_id):
    rows = supabase.table("jobs").select("status").eq("id", job_id).limit(1).execute().data or []
    if not rows or rows[0].get("status") == "cancelled":
        raise InterruptedError("Processing cancelled by user.")

def claim_job():
    # Recover every active stage after a worker crash. A live worker refreshes its
    # heartbeat every few seconds, so only abandoned leases are eligible.
    stale_before = datetime.fromtimestamp(time.time() - 180, timezone.utc).isoformat()
    active_states = ["downloading", "analyzing", "cropping", "captioning", "uploading"]

    exhausted = (supabase.table("jobs").update({
        "status": "failed",
        "current_stage": "Processing stopped after repeated worker crashes",
        "error_message": "The worker repeatedly stopped before completing this job. Please create a new job.",
        "worker_id": None,
        "locked_at": None,
        "heartbeat_at": utc_now()
    }).in_("status", active_states).lt("heartbeat_at", stale_before)
      .gte("attempts", 3).execute().data or [])
    if exhausted:
        log(f"Marked {len(exhausted)} abandoned job(s) failed after exhausting retries.")

    recovered = (supabase.table("jobs").update({
        "status": "queued",
        "progress": 2,
        "current_stage": "Requeued after worker heartbeat timeout",
        "worker_id": None,
        "locked_at": None,
        "heartbeat_at": utc_now()
    }).in_("status", active_states).lt("heartbeat_at", stale_before)
      .lt("attempts", 3).execute().data or [])
    if recovered:
        log(f"Requeued {len(recovered)} stale job(s) after worker heartbeat timeout.")

    pending = (supabase.table("jobs").select("*")
               .eq("status", "queued").lt("attempts", 3)
               .order("created_at").limit(1).execute().data or [])
    if not pending:
        return None
    candidate = pending[0]
    claimed = (supabase.table("jobs").update({
        "status": "downloading",
        "progress": 2,
        "current_stage": "Worker claimed the job",
        "worker_id": os.getenv("RAILWAY_REPLICA_ID", "clip-worker"),
        "locked_at": utc_now(),
        "heartbeat_at": utc_now(),
        "attempts": int(candidate.get("attempts") or 0) + 1
    }).eq("id", candidate["id"]).eq("status", "queued")
      .lt("attempts", 3).execute().data or [])
    return claimed[0] if claimed else None

def _download_one_source(source, target):
    source = (source or "").strip()
    target.unlink(missing_ok=True)
    if source.startswith("storage://"):
        object_path = source[len("storage://"):]
        if not object_path or object_path.startswith("/") or ".." in Path(object_path).parts:
            raise RuntimeError("The stored source-video path is invalid.")
        data = supabase.storage.from_(SOURCE_BUCKET).download(object_path)
        if len(data) > MAX_SOURCE_BYTES:
            raise RuntimeError("The source video exceeds the worker size limit.")
        target.write_bytes(data)
    elif source.startswith("https://"):
        platform = platform_for_url(source)
        if platform:
            log(f"Downloading authorized public {platform} VOD.")
            download_platform_vod(source, target, MAX_SOURCE_BYTES)
        else:
            download_authorized_direct_url(source, target, MAX_SOURCE_BYTES)
    else:
        raise RuntimeError("Unsupported source. Use a private Storage upload or a public HTTPS video link.")
    if not target.exists() or target.stat().st_size == 0:
        raise RuntimeError("The source video could not be retrieved.")


def download_source(job, target):
    primary = (job.get("source_url") or "").strip()
    backup = (job.get("fallback_source_url") or "").strip()
    try:
        _download_one_source(primary, target)
        return
    except Exception as primary_error:
        if not backup or backup == primary:
            raise
        log(f"Primary source failed; automatically trying the configured backup source: {primary_error}")
        try:
            _download_one_source(backup, target)
            update_job(
                job["id"],
                current_stage="Primary source unavailable; backup source retrieved",
                error_message=None,
                heartbeat_at=utc_now(),
            )
            log("Backup source retrieval succeeded.")
        except Exception as backup_error:
            target.unlink(missing_ok=True)
            raise RuntimeError(
                f"Primary source failed: {primary_error}. "
                f"Backup source also failed: {backup_error}"
            ) from backup_error

def media_duration(path):
    raw = run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
               "-of", "default=noprint_wrappers=1:nokey=1", str(path)])
    return float(raw)

def extract_audio(video, wav):
    run(["ffmpeg", "-y", "-i", str(video), "-vn", "-ac", "1", "-ar", "16000",
         "-c:a", "pcm_s16le", str(wav)])

def load_whisper_model():
    global model
    if model is None:
        log(f"Loading Whisper model once at worker startup: {WHISPER_MODEL} ({WHISPER_DEVICE}/{WHISPER_COMPUTE}, threads={CPU_THREADS})")
        model = WhisperModel(WHISPER_MODEL, device=WHISPER_DEVICE, compute_type=WHISPER_COMPUTE, cpu_threads=CPU_THREADS, num_workers=1)
        log("Whisper model loaded and cached in worker memory.")
    return model

def transcribe(wav, job_id, duration):
    active_model = load_whisper_model()
    log("Starting transcription with fast CPU settings and word-level timestamps.")
    segments_iter, info = active_model.transcribe(str(wav), beam_size=WHISPER_BEAM_SIZE, best_of=1, word_timestamps=True, vad_filter=True, condition_on_previous_text=False)
    result = []
    last_update = time.monotonic()
    last_progress = 25
    for segment in segments_iter:
        text = (segment.text or "").strip()
        if text:
            word_items = []
            for word in (getattr(segment, "words", None) or []):
                token = (getattr(word, "word", "") or "").strip()
                if token:
                    word_items.append({"start": float(word.start), "end": float(word.end), "text": token})
            result.append({"start": float(segment.start), "end": float(segment.end), "text": text, "words": word_items})
        now = time.monotonic()
        progress = min(43, 25 + int(18 * min(1.0, float(segment.end) / max(1.0, duration))))
        if now - last_update >= 5 or progress >= last_progress + 2:
            update_job(job_id, progress=max(25, progress), current_stage=f"Transcribing audio ({min(100, int(100 * segment.end / max(1.0, duration)))}%)", heartbeat_at=utc_now())
            last_update = now
            last_progress = progress
    update_job(job_id, progress=43, current_stage="Transcription complete; scoring highlights", heartbeat_at=utc_now())
    log(f"Transcription complete: {len(result)} speech segments.")
    return result, info

def audio_energy(wav):
    """Compute two-second RMS windows without loading a multi-hour WAV into RAM."""
    import wave
    values = []
    with wave.open(str(wav), "rb") as f:
        rate = f.getframerate()
        channels = f.getnchannels()
        hop_frames = rate * 2
        while True:
            frames = f.readframes(hop_frames)
            if not frames:
                break
            samples = np.frombuffer(frames, dtype=np.int16).astype(np.float32) / 32768.0
            if channels > 1:
                samples = samples.reshape(-1, channels).mean(axis=1)
            values.append(float(np.sqrt(np.mean(samples * samples))) if samples.size else 0.0)
    return values


def audio_shout(wav):
    """Estimate raised-voice energy in the 2–4 kHz band in two-second chunks."""
    import wave
    values = []
    with wave.open(str(wav), "rb") as f:
        rate = f.getframerate()
        channels = f.getnchannels()
        hop_frames = rate * 2
        while True:
            frames = f.readframes(hop_frames)
            if not frames:
                break
            samples = np.frombuffer(frames, dtype=np.int16).astype(np.float32) / 32768.0
            if channels > 1:
                samples = samples.reshape(-1, channels).mean(axis=1)
            if samples.size < 8:
                values.append(0.0)
                continue
            spectrum = np.abs(np.fft.rfft(samples * np.hanning(samples.size))) ** 2
            frequencies = np.fft.rfftfreq(samples.size, d=1.0 / rate)
            total = float(np.sum(spectrum)) + 1e-9
            band = float(np.sum(spectrum[(frequencies >= 2000) & (frequencies <= 4000)]))
            rms = float(np.sqrt(np.mean(samples * samples)))
            values.append(rms * band / total)
    return values

HYPE = {
    "wow", "what", "no", "bro", "crazy", "insane", "amazing", "unbelievable",
    "wait", "really", "seriously", "never", "impossible", "lets go", "let's go",
    "oh my god", "omg", "funny", "hilarious", "laugh", "lmao", "haha", "help",
    "clutch", "win", "won", "fail", "failed", "screaming", "surprise", "shocked",
    "arre", "yaar", "bhaago", "bachao", "kya", "pakad", "police", "maar diya",
    "oh shit", "no way", "what the hell", "lets gooo"
}
HYPE_HINDI = {
    "अरे", "यार", "भागो", "बचाओ", "क्या", "पकड़", "पुलिस", "मार", "दिया",
    "वाह", "नहीं", "चलो", "भाई", "मारा", "कहाँ", "बाप", "रे", "सच",
}

def clean_title(text, number):
    text = re.sub(r"\s+", " ", text).strip(" .,!?:;-")
    if not text:
        return f"Highlight {number}"
    words = text.split()
    title = " ".join(words[:9])
    return title[:90] or f"Highlight {number}"

def learned_feature_weights():
    """Fit a small preference model from explicit ratings; fall back until enough feedback exists."""
    baseline = np.asarray([0.28, 0.14, 0.12, 0.08, 0.14, 0.24], dtype=np.float64)
    try:
        rows = (supabase.table("clip_feedback").select("rating,feature_vector").order("updated_at", desc=True).limit(400).execute().data or [])
        samples, labels = [], []
        for row in rows:
            rating = int(row.get("rating") or 3)
            if rating == 3: continue
            features = row.get("feature_vector") or {}
            vector = [float(features.get(key, 0.0)) for key in ("speech", "energy", "peak", "dynamic", "voice", "visual")]
            if len(vector) == 6 and all(math.isfinite(value) for value in vector):
                samples.append(vector); labels.append(1.0 if rating >= 4 else 0.0)
        if len(samples) < 8 or len(set(labels)) < 2: return baseline
        x = np.clip(np.asarray(samples, dtype=np.float64), 0.0, 1.0); y = np.asarray(labels, dtype=np.float64)
        weights = baseline.copy(); bias = 0.0
        for _ in range(350):
            logits = np.clip(x @ weights + bias, -20.0, 20.0)
            probabilities = 1.0 / (1.0 + np.exp(-logits)); error = probabilities - y
            weights -= 0.08 * ((x.T @ error) / len(y) + 0.015 * (weights - baseline))
            bias -= 0.08 * float(np.mean(error))
        weights = np.maximum(weights, 0.01); weights /= float(np.sum(weights))
        log(f"Preference model trained from {len(samples)} rated clips.")
        return weights
    except Exception as exc:
        log(f"Preference learning unavailable; using default weights: {exc}")
        return baseline

def choose_windows(segments, energy, duration, shout=None, visual=None, learned_weights=None):
    """Return only distinct high-signal moments (0-5), never quota-filling time slices."""
    if duration < 25:
        return []
    candidates = []
    window_size = min(45.0, duration)
    for start in np.arange(0.0, max(0.0, duration - window_size) + 0.01, 2.0):
        end = min(duration, start + window_size)
        overlapping = [seg for seg in segments if seg["end"] > start and seg["start"] < end]
        transcript_text = " ".join(seg["text"] for seg in overlapping).lower()
        words = re.findall(r"[a-z']+", transcript_text)
        hindi_words = re.findall(r"[\w']+", transcript_text, flags=re.UNICODE)
        hype_hits = sum(1 for word in words if word in HYPE)
        hype_hits += sum(1 for word in hindi_words if word in HYPE_HINDI)
        phrase_hits = sum(
            len(re.findall(r"(?<!\w)" + re.escape(phrase) + r"(?!\w)", transcript_text))
            for phrase in ("oh my god", "oh shit", "no way", "what the hell", "lets go", "let's go", "maar diya", "भागो", "बचाओ", "मार दिया", "क्या हुआ", "अरे भाई", "वाह")
        )
        laugh_hits = sum(1 for word in words if word in {"haha", "hahaha", "lol", "lmao", "laugh", "laughing"})
        density = len(words) / max(1.0, end - start)
        speech_signal = min(1.0, density / 2.2 + hype_hits * 0.12 + phrase_hits * 0.18 + laugh_hits * 0.22)
        lo = max(0, int(start // 2))
        hi = min(len(energy), int(math.ceil(end / 2)))
        local = np.asarray(energy[lo:hi], dtype=np.float32)
        local_shout = np.asarray((shout or [])[lo:hi], dtype=np.float32)
        if local.size:
            mean_energy = float(np.mean(local))
            peak = float(np.max(local))
            variation = float(np.std(local))
            energy_signal = min(1.0, mean_energy * 5.0)
            peak_signal = min(1.0, peak * 3.0)
            dynamic_signal = min(1.0, variation * 10.0)
        else:
            energy_signal = peak_signal = dynamic_signal = 0.0
        shout_signal = min(1.0, float(np.mean(local_shout)) * 35.0) if local_shout.size else 0.0
        shout_peak = min(1.0, float(np.max(local_shout)) * 55.0) if local_shout.size else 0.0
        voice_signal = min(1.0, 0.7 * shout_signal + 0.3 * shout_peak)

        visual_step = float((visual or {}).get("step", 2.0))
        visual_lo = max(0, int(start // visual_step))
        visual_hi = min(len((visual or {}).get("motion", [])), int(math.ceil(end / visual_step)))
        visual_motion = np.asarray((visual or {}).get("motion", [])[visual_lo:visual_hi], dtype=np.float32)
        visual_cuts = np.asarray((visual or {}).get("cuts", [])[visual_lo:visual_hi], dtype=np.float32)
        motion_signal = min(1.0, float(np.mean(visual_motion))) if visual_motion.size else 0.0
        motion_peak = min(1.0, float(np.max(visual_motion))) if visual_motion.size else 0.0
        cut_signal = min(1.0, float(np.sum(visual_cuts)) / 2.0) if visual_cuts.size else 0.0
        visual_signal = min(1.0, 0.55 * motion_signal + 0.25 * motion_peak + 0.20 * cut_signal)

        features = {"speech": speech_signal, "energy": energy_signal, "peak": peak_signal,
                    "dynamic": dynamic_signal, "voice": voice_signal, "visual": visual_signal}
        weights = learned_weights.copy() if learned_weights is not None else np.asarray(
            [0.28, 0.14, 0.12, 0.08, 0.14, 0.24] if visual_motion.size
            else [0.36, 0.20, 0.18, 0.10, 0.16, 0.0], dtype=np.float64)
        if not visual_motion.size:
            weights[5] = 0.0
            weights /= max(1e-9, float(np.sum(weights)))
        score = 100.0 * sum(float(weights[i]) * list(features.values())[i] for i in range(6))
        candidates.append({"start": float(start), "end": float(end), "score": round(score, 2),
                           "text": " ".join(seg["text"] for seg in overlapping), "features": features})
    candidates.sort(key=lambda item: item["score"], reverse=True)
    if not candidates or candidates[0]["score"] < 18.0:
        log("No sufficiently strong highlight detected; refusing filler clips.")
        return []
    threshold = max(18.0, candidates[0]["score"] * 0.62)
    chosen = []
    for candidate in candidates:
        if candidate["score"] < threshold:
            break
        if any(not (candidate["end"] <= item["start"] or candidate["start"] >= item["end"]) for item in chosen):
            continue
        chosen.append(candidate)
        if len(chosen) == 5:
            break
    return sorted(chosen, key=lambda item: item["start"])


def ass_time(seconds):
    cs = max(0, int(round(seconds * 100)))
    h, rem = divmod(cs, 360000)
    m, rem = divmod(rem, 6000)
    s, c = divmod(rem, 100)
    return f"{h}:{m:02d}:{s:02d}.{c:02d}"

def ass_escape(value):
    return value.replace("\\", r"\\").replace("{", r"\{").replace("}", r"\}")

def make_ass(segments, start, end, path):
    lines = [
        "[Script Info]", "ScriptType: v4.00+", "PlayResX: 1080", "PlayResY: 1920",
        "WrapStyle: 2", "ScaledBorderAndShadow: yes", "",
        "[V4+ Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding",
        "Style: Default,Arial,58,&H00FFFFFF,&H0000D7FF,&H00101010,&H80000000,-1,0,0,0,100,100,0,0,1,4,1,2,70,70,170,1",
        "", "[Events]",
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text"
    ]
    timed_words = []
    for segment in segments:
        for word in segment.get("words", []):
            a = max(start, float(word["start"]))
            b = min(end, float(word["end"]))
            token = (word.get("text") or "").strip()
            if token and b > a:
                timed_words.append((a, b, token))
    if timed_words:
        for offset in range(0, len(timed_words), 3):
            group = timed_words[offset:offset + 3]
            a, b = group[0][0], group[-1][1]
            parts = []
            for word_start, word_end, token in group:
                duration_cs = max(1, int(round((word_end - word_start) * 100)))
                parts.append("{\\k" + str(duration_cs) + "}" + ass_escape(token))
            caption = " ".join(parts)
            lines.append(f"Dialogue: 0,{ass_time(a-start)},{ass_time(b-start)},Default,,0,0,0,,{caption}")
    else:
        for segment in segments:
            a = max(start, segment["start"])
            b = min(end, segment["end"])
            if b <= a:
                continue
            caption = ass_escape(segment["text"].strip())
            if caption:
                lines.append(f"Dialogue: 0,{ass_time(a-start)},{ass_time(b-start)},Default,,0,0,0,,{caption}")
    path.write_text("\n".join(lines), encoding="utf-8")


def heartbeat_loop(job_id):
    # Use a dedicated Supabase client: the worker's main thread performs long
    # Whisper/FFmpeg operations and must not share a synchronous HTTP client
    # with the heartbeat thread.
    heartbeat_client = create_client(SUPABASE_URL, SUPABASE_SERVICE_ROLE_KEY)
    while not heartbeat_stop.wait(HEARTBEAT_SECONDS):
        try:
            heartbeat_client.table("jobs").update({
                "heartbeat_at": utc_now()
            }).eq("id", job_id).in_("status", [
                "downloading", "analyzing", "cropping", "captioning", "uploading"
            ]).execute()
        except Exception as exc:
            log(f"Heartbeat update failed for {job_id}: {exc}")

def start_heartbeat(job_id):
    global heartbeat_thread
    heartbeat_stop.clear()
    heartbeat_thread = threading.Thread(target=heartbeat_loop, args=(job_id,), daemon=True)
    heartbeat_thread.start()

def stop_heartbeat():
    heartbeat_stop.set()
    if heartbeat_thread and heartbeat_thread.is_alive():
        heartbeat_thread.join(timeout=2)

def job_timeout_handler(signum, frame):
    raise TimeoutError(f"Processing exceeded {JOB_TIMEOUT_SECONDS} seconds and was stopped.")

def process_manual_clip_job(job):
    """Render one user-selected timestamp range without AI highlight selection."""
    job_id, user_id = job["id"], job["user_id"]
    start = float(job.get("manual_start_seconds") or 0)
    end = float(job.get("manual_end_seconds") or 0)
    if start < 0 or end <= start or end - start > 600:
        raise RuntimeError("Invalid manual clip timestamp range (maximum 10 minutes).")
    source_url = (job.get("source_url") or "").strip()
    platform = platform_for_url(source_url)
    ensure_not_cancelled(job_id)
    start_heartbeat(job_id)
    previous_handler = signal.signal(signal.SIGALRM, job_timeout_handler)
    signal.alarm(JOB_TIMEOUT_SECONDS)
    try:
        with tempfile.TemporaryDirectory(prefix="manual-clip-") as temp:
            root = Path(temp)
            section = root / "exact-section.mp4"
            update_job(job_id, status="downloading", progress=10,
                       current_stage="Downloading only your selected timestamp range",
                       heartbeat_at=utc_now())
            if platform:
                download_platform_section(source_url, start, end, section, MAX_SOURCE_BYTES)
            else:
                full = root / "source-video.mp4"
                download_authorized_direct_url(source_url, full, MAX_SOURCE_BYTES)
                duration = media_duration(full)
                if end > duration:
                    raise RuntimeError(f"End time exceeds video duration ({duration:.0f} seconds).")
                run(["ffmpeg", "-y", "-ss", str(start), "-i", str(full), "-t", str(end-start),
                     "-map", "0:v:0", "-map", "0:a?", "-c", "copy", str(section)])
            ensure_not_cancelled(job_id)
            actual = media_duration(section)
            if actual < 5:
                raise RuntimeError("The platform returned a clip shorter than 5 seconds.")
            update_job(job_id, status="cropping", progress=55,
                       current_stage="Rendering MP4 clip", heartbeat_at=utc_now())
            output = root / "manual-clip.mp4"
            run(["ffmpeg", "-y", "-i", str(section), "-map", "0:v:0", "-map", "0:a?",
                 "-c:v", "libx264", "-preset", "veryfast", "-crf", "23",
                 "-c:a", "aac", "-b:a", "128k", "-movflags", "+faststart", str(output)])
            thumb = root / "thumb.jpg"
            run(["ffmpeg", "-y", "-ss", str(min(1.0, actual/3)), "-i", str(output),
                 "-frames:v", "1", "-q:v", "3", str(thumb)])
            update_job(job_id, status="uploading", progress=85,
                       current_stage="Saving your MP4 clip", heartbeat_at=utc_now())
            video_path = f"{user_id}/{job_id}/manual-clip.mp4"
            thumb_path = f"{user_id}/{job_id}/manual-clip.jpg"
            supabase.storage.from_(OUTPUT_BUCKET).upload(video_path, output.read_bytes(),
                file_options={"content-type": "video/mp4", "upsert": "true"})
            supabase.storage.from_("clip-thumbnails").upload(thumb_path, thumb.read_bytes(),
                file_options={"content-type": "image/jpeg", "upsert": "true"})
            supabase.table("clips").insert({
                "job_id": job_id, "user_id": user_id, "title": "Manual clip",
                "description": "User-selected timestamp clip", "start_seconds": start,
                "end_seconds": end, "duration_seconds": actual, "viral_score": 0,
                "feature_vector": {}, "caption_text": "",
                "caption_style": {"preset": "clean-white", "burned_in": False},
                "video_path": video_path, "thumbnail_path": thumb_path, "status": "ready"
            }).execute()
            update_job(job_id, status="completed", progress=100,
                       current_stage="Your exact MP4 clip is ready", error_message=None,
                       heartbeat_at=utc_now())
            log(f"Manual clip job {job_id} completed ({actual:.1f}s).")
    finally:
        signal.alarm(0)
        signal.signal(signal.SIGALRM, previous_handler)
        stop_heartbeat()

def process_job(job):
    job_id = job["id"]
    user_id = job["user_id"]
    source_url = (job.get("source_url") or "").strip()
    platform = platform_for_url(source_url)
    ensure_not_cancelled(job_id)
    start_heartbeat(job_id)
    previous_handler = signal.signal(signal.SIGALRM, job_timeout_handler)
    signal.alarm(JOB_TIMEOUT_SECONDS)
    try:
        with tempfile.TemporaryDirectory(prefix="clip-job-") as temp:
            root = Path(temp)
            source = root / "source-video.mp4"
            wav = root / "audio.wav"
            if platform:
                update_job(job_id, status="downloading", progress=5,
                           current_stage="Reading VOD duration and fetching audio only",
                           heartbeat_at=utc_now())
                duration = platform_video_duration(source_url)
                if duration < 25:
                    raise RuntimeError("Video is shorter than 25 seconds; there is not enough footage for a Short.")
                audio_source = root / "source-audio"
                full_vod_source = None
                try:
                    download_platform_audio(source_url, audio_source, MAX_SOURCE_BYTES)
                    analysis_source = audio_source
                    log("Fast Mode: audio-only VOD import succeeded.")
                except Exception as audio_error:
                    log(f"Audio-only import failed; trying the NeonClipping-style full VOD importer: {audio_error}")
                    full_vod_source = root / "full-vod-source.mp4"
                    download_platform_full_fallback(source_url, full_vod_source, MAX_SOURCE_BYTES)
                    duration = media_duration(full_vod_source)
                    analysis_source = full_vod_source
                update_job(job_id, progress=15, current_stage="Extracting audio for AI analysis",
                           heartbeat_at=utc_now())
                extract_audio(analysis_source, wav)
                visual = {"motion": [], "cuts": [], "step": 4.0, "crop_center": 0.5}
                if full_vod_source:
                    log("Fallback full VOD imported; video will be reused for every selected clip.")
                else:
                    log("Fast Mode: audio-only source retrieved; selected video sections will be fetched after analysis.")
            else:
                download_source(job, source)
                duration = media_duration(source)
                if duration < 25:
                    raise RuntimeError("Video is shorter than 25 seconds; there is not enough footage for a Short.")
                update_job(job_id, progress=15, current_stage="Extracting audio for AI analysis", heartbeat_at=utc_now())
                extract_audio(source, wav)
                visual = None

            update_job(job_id, status="analyzing", progress=25,
                       current_stage="Transcribing and scoring moments", heartbeat_at=utc_now())
            segments, info = transcribe(wav, job_id, duration)
            energy = audio_energy(wav)
            shout = audio_shout(wav)

            if not platform:
                update_job(job_id, progress=44, current_stage="Analyzing gameplay motion and scene changes",
                           heartbeat_at=utc_now())
                visual = analyze_video(source, duration)
                log(f"Visual analysis complete; smart crop center={visual.get('crop_center', 0.5):.2f}")
            else:
                log("Fast Mode: scoring audio, speech and transcript signals before any video-section download.")

            moments = choose_windows(segments, energy, duration, shout, visual, learned_feature_weights())
            if not moments:
                raise RuntimeError("No clear high-energy or interesting moment was detected. No filler clips were created.")
            ensure_not_cancelled(job_id)
            update_job(job_id, progress=45, current_stage=f"Selected {len(moments)} strong highlight(s)",
                       heartbeat_at=utc_now())
            created = []
            full_vod_fallback = full_vod_source if platform else None

            for index, moment in enumerate(moments, start=1):
                ensure_not_cancelled(job_id)
                start_seconds, end_seconds = moment["start"], moment["end"]
                clip_duration = end_seconds - start_seconds
                render_source = source
                seek_seconds = start_seconds
                if platform:
                    update_job(job_id, status="downloading",
                               progress=45 + int((index - 1) / len(moments) * 10),
                               current_stage=f"Fetching selected video section {index} of {len(moments)}",
                               heartbeat_at=utc_now())
                    if full_vod_fallback is not None:
                        render_source = full_vod_fallback
                        seek_seconds = start_seconds
                    else:
                        render_source = root / f"selected-section-{index}.mp4"
                        try:
                            download_platform_section(source_url, start_seconds, end_seconds,
                                                      render_source, MAX_SOURCE_BYTES)
                            seek_seconds = 0.0
                        except Exception as section_error:
                            log(f"Selected-section extraction failed; trying full VOD fallback: {section_error}")
                            full_vod_fallback = root / "full-vod-fallback.mp4"
                            download_platform_full_fallback(source_url, full_vod_fallback, MAX_SOURCE_BYTES)
                            render_source = full_vod_fallback
                            seek_seconds = start_seconds
                    actual_duration = media_duration(render_source)
                    if actual_duration < 25:
                        raise RuntimeError(f"Selected section {index} is shorter than 25 seconds after platform trimming.")
                    clip_duration = min(clip_duration, actual_duration)

                ass = root / f"captions-{index}.ass"
                make_ass(segments, start_seconds, end_seconds, ass)
                output = root / f"short-{index}.mp4"
                base_output = root / f"base-short-{index}.mp4"
                thumb = root / f"thumb-{index}.jpg"
                update_job(job_id, status="cropping",
                           progress=55 + int((index - 1) / len(moments) * 25),
                           current_stage=f"Rendering Short {index} of {len(moments)}",
                           heartbeat_at=utc_now())

                probe = run(["ffprobe", "-v", "error", "-select_streams", "v:0",
                             "-show_entries", "stream=width,height", "-of", "csv=s=x:p=0",
                             str(render_source)])
                try:
                    source_width, source_height = [int(value) for value in probe.splitlines()[0].split("x")]
                    scaled_width = max(1080, int(1920 * source_width / max(1, source_height)))
                    crop_center = float((visual or {}).get("crop_center", 0.5))
                    crop_x = int(max(0, min(scaled_width - 1080, crop_center * scaled_width - 540)))
                except Exception:
                    crop_x = "(iw-1080)/2"
                crop_filter = f"scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920:{crop_x}:(ih-1920)/2"

                run(["ffmpeg", "-y", "-ss", str(seek_seconds), "-i", str(render_source),
                     "-t", str(clip_duration), "-vf", crop_filter,
                     "-map", "0:v:0", "-map", "0:a?", "-c:v", "libx264", "-preset", "veryfast",
                     "-crf", "23", "-c:a", "aac", "-b:a", "128k", "-movflags", "+faststart",
                     str(base_output)])
                run(["ffmpeg", "-y", "-i", str(base_output),
                     "-vf", f"subtitles={ass}:fontsdir=/usr/share/fonts/truetype/dejavu",
                     "-map", "0:v:0", "-map", "0:a?", "-c:v", "libx264", "-preset", "veryfast",
                     "-crf", "23", "-c:a", "aac", "-b:a", "128k", "-movflags", "+faststart",
                     str(output)])
                run(["ffmpeg", "-y", "-ss", str(min(1.0, clip_duration / 3)), "-i", str(output),
                     "-frames:v", "1", "-q:v", "3", str(thumb)])
                ensure_not_cancelled(job_id)
                update_job(job_id, status="uploading",
                           progress=80 + int(index / len(moments) * 15),
                           current_stage=f"Saving highlight {index} of {len(moments)}",
                           heartbeat_at=utc_now())

                video_path = f"{user_id}/{job_id}/short-{index}.mp4"
                thumb_path = f"{user_id}/{job_id}/short-{index}.jpg"
                base_video_path = f"{user_id}/{job_id}/base-short-{index}.mp4"
                supabase.storage.from_(OUTPUT_BUCKET).upload(base_video_path, base_output.read_bytes(),
                    file_options={"content-type": "video/mp4", "upsert": "true"})
                supabase.storage.from_(OUTPUT_BUCKET).upload(video_path, output.read_bytes(),
                    file_options={"content-type": "video/mp4", "upsert": "true"})
                supabase.storage.from_("clip-thumbnails").upload(thumb_path, thumb.read_bytes(),
                    file_options={"content-type": "image/jpeg", "upsert": "true"})
                caption_text = " ".join(s["text"] for s in segments
                                         if s["end"] > start_seconds and s["start"] < end_seconds)
                supabase.table("clips").insert({
                    "job_id": job_id,
                    "user_id": user_id,
                    "title": clean_title(caption_text, index),
                    "description": "AI-selected highlight",
                    "start_seconds": round(start_seconds, 2),
                    "end_seconds": round(end_seconds, 2),
                    "duration_seconds": round(clip_duration, 2),
                    "viral_score": round(moment["score"], 2),
                    "feature_vector": moment.get("features", {}),
                    "caption_text": caption_text,
                    "caption_style": {"preset": "bold-white-bottom", "burned_in": True},
                    "video_path": video_path,
                    "base_video_path": base_video_path,
                    "thumbnail_path": thumb_path,
                    "status": "ready"
                }).execute()
                created.append(video_path)

            update_job(job_id, status="completed", progress=100,
                       current_stage=f"{len(created)} highlight(s) ready",
                       error_message=None, heartbeat_at=utc_now())
            log(f"Completed job {job_id}: created {len(created)} highlight(s) using {'audio-first selected-section mode' if platform else 'uploaded/direct-file mode'}.")
    finally:
        signal.alarm(0)
        signal.signal(signal.SIGALRM, previous_handler)
        stop_heartbeat()

def make_custom_ass(caption_text, duration, style, path):
    presets = {"bold-white-bottom": ("Arial", 58, "&H00FFFFFF", 4), "yellow-pop": ("Arial", 60, "&H0000D7FF", 5), "clean-white": ("Arial", 48, "&H00FFFFFF", 2)}
    font, size, color, outline = presets.get(style, presets["bold-white-bottom"])
    lines = ["[Script Info]", "ScriptType: v4.00+", "PlayResX: 1080", "PlayResY: 1920", "WrapStyle: 2", "ScaledBorderAndShadow: yes", "", "[V4+ Styles]",
             "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding",
             f"Style: Default,{font},{size},{color},&H0000D7FF,&H00101010,&H80000000,-1,0,0,0,100,100,0,0,1,{outline},1,2,70,70,170,1", "", "[Events]", "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text"]
    words = (caption_text or "").split()
    chunks = [words[i:i + 4] for i in range(0, len(words), 4)] or [[" "]]
    for index, chunk in enumerate(chunks):
        start = duration * index / len(chunks); end = duration * (index + 1) / len(chunks)
        caption = ass_escape(" ".join(chunk))
        lines.append(f"Dialogue: 0,{ass_time(start)},{ass_time(end)},Default,,0,0,0,,{caption}")
    path.write_text("\n".join(lines), encoding="utf-8")

def claim_render_job():
    stale_before = datetime.fromtimestamp(time.time() - 900, timezone.utc).isoformat()
    supabase.table("clip_render_jobs").update({"status": "queued", "updated_at": utc_now()}).eq("status", "processing").lt("updated_at", stale_before).execute()
    pending = (supabase.table("clip_render_jobs").select("*").eq("status", "queued").order("created_at").limit(1).execute().data or [])
    if not pending: return None
    row = pending[0]
    claimed = (supabase.table("clip_render_jobs").update({"status": "processing", "updated_at": utc_now()}).eq("id", row["id"]).eq("status", "queued").execute().data or [])
    return claimed[0] if claimed else None

def process_render_job(task):
    task_id = task["id"]
    try:
        rows = (supabase.table("clips").select("id,video_path,base_video_path,duration_seconds").eq("id", task["clip_id"]).eq("user_id", task["user_id"]).limit(1).execute().data or [])
        if not rows: raise RuntimeError("Clip no longer exists.")
        clip = rows[0]
        if not clip.get("base_video_path"): raise RuntimeError("This older clip has no clean master; regenerate it to enable caption re-rendering.")
        with tempfile.TemporaryDirectory(prefix="clip-edit-") as temp:
            root = Path(temp); base = root / "base.mp4"; ass = root / "custom-captions.ass"; output = root / "edited.mp4"
            base.write_bytes(supabase.storage.from_(OUTPUT_BUCKET).download(clip["base_video_path"]))
            duration = float(clip.get("duration_seconds") or media_duration(base))
            preset = (task.get("caption_style") or {}).get("preset", "bold-white-bottom")
            make_custom_ass(task.get("caption_text", ""), duration, preset, ass)
            run(["ffmpeg", "-y", "-i", str(base), "-vf", f"subtitles={ass}:fontsdir=/usr/share/fonts/truetype/dejavu", "-map", "0:v:0", "-map", "0:a?", "-c:v", "libx264", "-preset", "veryfast", "-crf", "23", "-c:a", "aac", "-b:a", "128k", "-movflags", "+faststart", str(output)])
            supabase.storage.from_(OUTPUT_BUCKET).upload(clip["video_path"], output.read_bytes(), file_options={"content-type": "video/mp4", "upsert": "true"})
        supabase.table("clips").update({"title": task.get("title"), "caption_text": task.get("caption_text", ""), "caption_style": task.get("caption_style") or {"preset": "bold-white-bottom", "burned_in": True}}).eq("id", clip["id"]).execute()
        supabase.table("clip_render_jobs").update({"status": "completed", "updated_at": utc_now(), "error_message": None}).eq("id", task_id).execute()
        log("Re-rendered clip " + clip["id"] + " with custom captions.")
    except Exception as exc:
        log("Clip render " + task_id + " failed: " + str(exc))
        supabase.table("clip_render_jobs").update({"status": "failed", "error_message": str(exc)[:1000], "updated_at": utc_now()}).eq("id", task_id).execute()

def main():
    log("Worker starting.")
    load_whisper_model()
    log("Worker ready. Whisper model is warm and cached for subsequent jobs.")
    while True:
        try:
            render_task = claim_render_job()
            if render_task:
                process_render_job(render_task)
                continue
            job = claim_job()
            if not job:
                time.sleep(POLL_SECONDS)
                continue
            log(f"Claimed job {job['id']}")
            try:
                if job.get('clip_mode') == 'manual':\n                    process_manual_clip_job(job)\n                else:\n                    process_job(job)
            except Exception as exc:
                signal.alarm(0)
                stop_heartbeat()
                log(f"Job {job['id']} stopped: {exc}")
                try:
                    current = supabase.table("jobs").select("status").eq("id", job["id"]).limit(1).execute().data or []
                    if current and current[0].get("status") == "cancelled":
                        log(f"Job {job['id']} cancellation confirmed.")
                    else:
                        update_job(job["id"], status="failed", error_message=str(exc)[:1500],
                                   current_stage="Processing failed", heartbeat_at=utc_now())
                except Exception as update_exc:
                    log(f"Could not mark job failed: {update_exc}")
        except Exception as exc:
            log(f"Polling error: {exc}")
            time.sleep(POLL_SECONDS)

if __name__ == "__main__":
    main()
