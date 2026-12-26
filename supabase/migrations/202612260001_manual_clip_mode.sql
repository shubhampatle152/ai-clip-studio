alter table public.jobs
  add column if not exists clip_mode text not null default 'ai',
  add column if not exists manual_start_seconds double precision,
  add column if not exists manual_end_seconds double precision;

alter table public.jobs
  add constraint jobs_clip_mode_check check (clip_mode in ('ai', 'manual'));

alter table public.jobs
  add constraint jobs_manual_range_check check (
    clip_mode <> 'manual' or (
      manual_start_seconds is not null and manual_end_seconds is not null
      and manual_start_seconds >= 0 and manual_end_seconds > manual_start_seconds
      and manual_end_seconds - manual_start_seconds <= 600
    )
  );
