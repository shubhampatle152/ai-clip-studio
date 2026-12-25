-- Optional alternate source used automatically if the primary URL cannot be retrieved.
alter table public.jobs
  add column if not exists fallback_source_url text;

comment on column public.jobs.fallback_source_url is
  'Optional authorized HTTPS video URL retried automatically if source_url retrieval fails.';
