alter table public.clips add column if not exists base_video_path text;
create table if not exists public.clip_render_jobs (
 id uuid primary key default gen_random_uuid(),
 clip_id uuid not null references public.clips(id) on delete cascade,
 user_id uuid not null references auth.users(id) on delete cascade,
 title text,
 caption_text text not null default '',
 caption_style jsonb not null default '{"preset":"bold-white-bottom"}'::jsonb,
 status text not null default 'queued' check (status in ('queued','processing','completed','failed')),
 error_message text,
 created_at timestamptz not null default now(),
 updated_at timestamptz not null default now()
);
alter table public.clip_render_jobs enable row level security;
create policy "Users can read own clip render jobs" on public.clip_render_jobs for select to authenticated using ((select auth.uid()) = user_id);
create policy "Users can queue renders for owned clips" on public.clip_render_jobs for insert to authenticated with check ((select auth.uid()) = user_id and exists (select 1 from public.clips c where c.id = clip_id and c.user_id = (select auth.uid()) and c.base_video_path is not null));
grant select, insert on public.clip_render_jobs to authenticated;
create index if not exists clip_render_jobs_status_created_idx on public.clip_render_jobs(status, created_at);
create unique index if not exists one_active_render_per_clip on public.clip_render_jobs(clip_id) where status in ('queued','processing');
