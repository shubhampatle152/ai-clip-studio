# AI Clip Studio

AI-assisted video clipping workspace built with Next.js, Supabase and a separate processing worker.

## Current status

- [x] Initial Next.js web app shell
- [x] Responsive dark dashboard landing page
- [ ] Supabase authentication and project history
- [ ] Secure job creation API
- [ ] Separate video-processing worker
- [ ] AI highlight detection and transcription
- [ ] 9:16 crop and animated captions
- [ ] Clip gallery, previews and downloads

## Web app

The Next.js app lives in `apps/web`.

For Vercel, set the project **Root Directory** to `apps/web`.

## Local setup

1. Install Node.js 22 or newer.
2. Open a terminal in `apps/web`.
3. Run `npm install`.
4. Copy `.env.example` to `.env.local`.
5. Add your Supabase Project URL and Publishable Key to `.env.local`.
6. Run `npm run dev`.

Never put a Supabase Secret or service-role key in a `NEXT_PUBLIC_` variable or browser code.

## Processing architecture

Video processing will run in a separate worker service, not inside Vercel request functions. Only process videos the account owner owns or has permission to use, or content the platform explicitly permits the app to process.
