# AI Clip Studio Worker

This is a separate, long-running Docker worker. It polls Supabase for queued jobs, processes uploaded videos, and saves five vertical Shorts.

## Environment variables

- `SUPABASE_URL`: Supabase project URL.
- `SUPABASE_SERVICE_ROLE_KEY`: Supabase service-role secret. Server-side only; never add to the Next.js app or any `NEXT_PUBLIC_*` variable.
- `SOURCE_VIDEO_BUCKET`: defaults to `source-videos`.
- `OUTPUT_VIDEO_BUCKET`: defaults to `generated-clips`.
- `WHISPER_MODEL`: defaults to `base` (downloads the model on first start).
- `WHISPER_DEVICE`: defaults to `cpu`.
- `WHISPER_COMPUTE_TYPE`: defaults to `int8`.
- `WORKER_POLL_SECONDS`: defaults to `8`.

## Deploy on Railway

Create a Railway service from this GitHub repository and set the service root directory to the repository root. The repository-root `railway.json` selects `apps/worker/Dockerfile`. Add the environment variables above in Railway. Do not expose the service-role secret to the browser.

## Current processing support

- Private Supabase Storage uploads using `storage://...` job source paths.
- Authorized public HTTPS direct video-file URLs (video/* or application/octet-stream), streamed to temporary worker disk with size, redirect, and private-network protections.
- Five non-overlapping highlights, scored using Whisper transcript signals and audio energy.
- 9:16 center crop, burned-in captions, MP4 exports, and thumbnails.

YouTube/Twitch watch-page URLs are not media-file URLs and are deliberately rejected. The YouTube Data API does not provide a watch-page video download endpoint. To process a YouTube source, connect a platform-approved export/source or provide a direct media URL that you own or are authorized to use. Do not bypass platform restrictions or download protections.
