# AI Clip Studio

AI-assisted video clipping workspace built with Next.js, Supabase and a separate Railway worker.

## Current processing pipeline

- Private Supabase Storage uploads and authorized public direct-media URLs.
- Best-effort public VOD ingestion for supported platforms (platform-side bot protection can prevent retrieval).
- Faster-Whisper transcription with word-level timestamps.
- Transcript and Hinglish reaction phrase signals, RMS audio energy and raised-voice detection.
- OpenCV optical-flow motion and scene-change analysis on sampled low-resolution frames.
- Face-aware / motion-aware focal point for 9:16 vertical framing.
- Exactly five non-overlapping highlights of 25-45 seconds (needs at least 125 seconds of footage); weaker moments get lower scores.
- Word-synchronised karaoke-style captions, MP4 previews and thumbnails.

## Important limitations

- Visual analysis is heuristic: motion and scene changes are not semantic gameplay understanding. It cannot reliably identify a kill, clutch, joke, or game event by itself.
- Automatic chat-spike detection is not enabled. Twitch live chat requires broadcaster-authorized EventSub access; replay chat is not available as a general public VOD API.
- Platform URLs can fail when the platform blocks server-side access. No login-wall, DRM or bot-protection bypass is performed.
- Supabase Free Storage has a 50 MB global upload cap; the web form intentionally matches that limit.
- The worker uses CPU Whisper by default. Very long sources can exceed available processing time, disk, or memory limits.

## Web app

The Next.js app lives in `apps/web`. For Vercel, set the project Root Directory to `apps/web`.

## Worker

The worker lives in `apps/worker`. Railway uses the repository-root `railway.json` and `apps/worker/Dockerfile`.

Required server-only environment variables:
- `SUPABASE_URL`
- `SUPABASE_SERVICE_ROLE_KEY`

Optional processing variables include `WHISPER_MODEL`, `WHISPER_DEVICE`, `WHISPER_COMPUTE_TYPE`, `WORKER_CPU_THREADS`, `MAX_SOURCE_BYTES`, `WORKER_JOB_TIMEOUT_SECONDS` and `WORKER_COMMAND_TIMEOUT_SECONDS`.

Never expose the Supabase service-role key in browser code or a `NEXT_PUBLIC_*` variable. Process only content you own or are authorized to use.
