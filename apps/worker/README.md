# AI Clip Studio Worker

Long-running Docker worker that polls Supabase jobs, analyzes authorized video sources, renders vertical clips and stores them in Supabase Storage.

## Required environment variables

- `SUPABASE_URL`
- `SUPABASE_SERVICE_ROLE_KEY` (server-side only)

Optional:
- `SOURCE_VIDEO_BUCKET` (default: `source-videos`)
- `OUTPUT_VIDEO_BUCKET` (default: `generated-clips`)
- `WHISPER_MODEL` (default: `base`)
- `WHISPER_DEVICE` (default: `cpu`)
- `WHISPER_COMPUTE_TYPE` (default: `int8`)
- `WORKER_POLL_SECONDS` (default: `8`)
- `MAX_SOURCE_BYTES` (default: 2 GiB)
- `WORKER_JOB_TIMEOUT_SECONDS` (default: 6 hours)
- `WORKER_COMMAND_TIMEOUT_SECONDS` (default: 4 hours)

## Analysis and rendering

1. Download the primary authorized source into temporary worker storage. If retrieval fails and the job has `fallback_source_url`, automatically retry that alternate source in the same job and report both errors if both fail.
2. Extract mono 16 kHz audio and transcribe with Faster-Whisper word timestamps.
3. Score 45-second candidate windows using transcript reactions, speech density, RMS energy, peaks, audio variation and raised-voice energy.
4. Sample low-resolution video frames for optical-flow motion and scene-change signals.
5. Detect a recurring face when possible; otherwise choose a stable motion focal point for vertical framing.
6. Select exactly five non-overlapping candidates with the highest total score; videos under 125 seconds are rejected.
7. Render 1080x1920 MP4 clips with word-synchronised karaoke captions and thumbnails.

## Known limits

- Motion and scene-cut signals are heuristics, not semantic understanding of gameplay.
- No general public VOD chat replay endpoint is used. Live chat spikes require authorized platform integration.
- Public platform URLs may be blocked by platform-side bot protection. Jobs can include an optional alternate authorized HTTPS source; the worker automatically tries it if the primary source fails. This is a fallback to a user-supplied alternate, not automatic discovery of another copy of the same stream. The worker does not bypass login restrictions, DRM or bot checks.
- CPU transcription and visual sampling can be slow on multi-hour videos.
- Supabase Free Storage caps individual uploads at 50 MB.

## Deploy on Railway

The repository-root `railway.json` selects `apps/worker/Dockerfile`. Keep all service-role credentials in Railway secrets, never in frontend environment variables.


## Official Twitch VOD fallback (optional)

When ordinary Twitch VOD section retrieval fails, the worker can fall back to Twitch's
official Create Clip From VOD and Get Clips Download APIs. This requires a Twitch
application and an authorized broadcaster/editor token; it does not work for arbitrary
channels without permission.

Set these server-only Railway variables on the worker:
- `TWITCH_CLIENT_ID`
- `TWITCH_ACCESS_TOKEN` (user token with `editor:manage:clips` or `channel:manage:clips`, or an app token where the user has already authorized the app for that scope)
- `TWITCH_EDITOR_ID` (the Twitch user ID represented by the token)

The fallback creates a Twitch clip for each selected moment (5–60 seconds), polls for
its temporary official download URL, then imports it for the normal vertical render.
Tokens must be kept secret and refreshed before expiry. No token is requested from the
browser or stored in the database.

YouTube's official Data API does not provide downloadable media or timestamped VOD
exports. For YouTube, use an authorized original file or a direct media URL you control;
the app will not bypass bot checks, login walls, or DRM.
