-- =====================================================================
-- 샐러맨더 — 피규어 아카이브 — Supabase 4차 스키마 (가격 이력 + 프리미엄)
-- 작성: 2026-12-16 · 전제: schema.sql(1차), schema2.sql(2차, is_admin) 실행 완료
--
-- 사용법: Supabase 대시보드 → SQL Editor → 이 파일 전체 붙여넣고 Run.
-- 멱등하게 만들었으므로 다시 실행해도 안전합니다.
--
-- 설계:
--   - 가격 이력 원본은 저장소 data/price_history.jsonl 이고, 매일 자동 작업이
--     이 테이블에도 동기화한다(스크립트: scripts/collect_price_history.py).
--   - 무료/비로그인: 최근 30일 포인트만 조회 가능.
--   - 프리미엄(profiles.plan='premium')/관리자: 전체 이력 조회 가능.
--   - 결제 연동은 아직 없다. plan 변경은 관리자만 할 수 있다
--     (본인이 자기 plan을 premium으로 바꿀 수 없게 RLS로 막는다).
-- =====================================================================

alter table public.profiles
  add column if not exists plan text not null default 'free'
  check (plan in ('free', 'premium'));

create or replace function public.is_premium()
returns boolean
language sql
stable
security definer
set search_path = public
as $$
  select exists (
    select 1 from public.profiles
    where id = auth.uid() and (plan = 'premium' or role = 'admin')
  );
$$;

create table if not exists public.price_history (
  id          bigint generated always as identity primary key,
  figure_uid  integer not null check (figure_uid > 0),
  observed_on date not null,
  price       integer not null check (price > 0),
  kind        text not null default 'record' check (kind in ('record', 'market')),
  source      text not null,
  created_at  timestamptz not null default now(),
  unique (figure_uid, observed_on, kind, source)
);

create index if not exists price_history_uid_date_idx
  on public.price_history (figure_uid, observed_on);

alter table public.price_history enable row level security;

drop policy if exists price_history_select_free on public.price_history;
create policy price_history_select_free on public.price_history
  for select to anon, authenticated
  using (observed_on >= current_date - interval '30 days' or public.is_premium());

drop policy if exists price_history_write_admin on public.price_history;
create policy price_history_write_admin on public.price_history
  for all to authenticated
  using (public.is_admin())
  with check (public.is_admin());

-- profiles.plan 본인 변경 차단: 기존 update 정책이 role만 막으므로,
-- plan이 바뀌는 update는 관리자만 허용하는 정책을 추가한다.
-- (기존 정책과 OR로 결합되므로, plan 변경 차단은 트리거로 강제한다.)
create or replace function public.guard_profile_plan()
returns trigger
language plpgsql
security definer
set search_path = public
as $$
begin
  if new.plan is distinct from old.plan and not public.is_admin() then
    raise exception 'plan 변경은 관리자만 할 수 있습니다';
  end if;
  return new;
end;
$$;

drop trigger if exists profiles_guard_plan on public.profiles;
create trigger profiles_guard_plan
  before update on public.profiles
  for each row execute function public.guard_profile_plan();
