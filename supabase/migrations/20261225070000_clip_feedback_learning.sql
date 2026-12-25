alter table public.clips add column if not exists feature_vector jsonb not null default '{}'::jsonb;
create table if not exists public.clip_feedback (
  id uuid primary key default gen_random_uuid(),
  clip_id uuid not null references public.clips(id) on delete cascade,
  user_id uuid not null references auth.users(id) on delete cascade,
  rating smallint not null check (rating between 1 and 5),
  note text,
  feature_vector jsonb not null default '{}'::jsonb,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  unique (clip_id, user_id)
);
alter table public.clip_feedback enable row level security;
create policy "Users can read own clip feedback" on public.clip_feedback for select to authenticated using ((select auth.uid()) = user_id);
create policy "Users can create own clip feedback for owned clips" on public.clip_feedback for insert to authenticated with check ((select auth.uid()) = user_id and exists (select 1 from public.clips c where c.id = clip_id and c.user_id = (select auth.uid())));
create policy "Users can update own clip feedback" on public.clip_feedback for update to authenticated using ((select auth.uid()) = user_id) with check ((select auth.uid()) = user_id);
grant select, insert, update on public.clip_feedback to authenticated;
create index if not exists clip_feedback_created_at_idx on public.clip_feedback(created_at desc);
create index if not exists clip_feedback_clip_id_idx on public.clip_feedback(clip_id);
