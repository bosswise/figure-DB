-- =====================================================================
-- 샐러맨더 — 피규어 아카이브 — Supabase 제보 3차 스키마 (자체 제보하기)
-- 작성: 2026-12-16 · 전제: schema.sql(1차), schema2.sql(2차, is_admin 함수) 실행 완료
--
-- 사용법:
--   Supabase 대시보드 → SQL Editor → New query → 이 파일 전체를 붙여넣고 Run.
--   한 번만 실행하면 됩니다. 다시 실행해도 안전하게 만들었습니다(멱등).
--
-- 설계 원칙:
--   - 구글 설문지 없이 사이트(report.html)에서 바로 제보를 받습니다.
--   - 로그인하지 않아도 제보할 수 있습니다(연락처는 선택). 로그인 상태면
--     user_id가 자동으로 연결됩니다.
--   - 읽기는 관리자(profiles.role='admin')만 가능합니다. 제보 내용은 공개되지
--     않으며, 매일 자동 작업이 관리자 권한으로 읽어 보고서로 정리합니다.
--   - 스팸 방지: 내용 길이 제한(10~2,000자), 유형 화이트리스트, 프론트엔드의
--     허니팟·제출 간격 제한. 도배가 심해지면 로그인 필수로 바꿀 수 있습니다
--     (아래 insert 정책의 to anon, authenticated를 authenticated로 변경).
-- =====================================================================

create table if not exists public.feedback (
  id          uuid primary key default gen_random_uuid(),
  type        text not null check (type in ('info_error', 'photo_error', 'new_figure', 'other', 'account_delete')),
  figure_uid  integer check (figure_uid is null or figure_uid > 0),
  figure_name text check (figure_name is null or char_length(figure_name) <= 200),
  content     text not null check (char_length(content) between 10 and 2000),
  contact     text check (contact is null or char_length(contact) <= 200),
  user_id     uuid references public.profiles (id) on delete set null,
  status      text not null default 'new'
              check (status in ('new', 'reviewing', 'done', 'rejected')),
  admin_note  text,
  created_at  timestamptz not null default now(),
  updated_at  timestamptz not null default now()
);

create index if not exists feedback_status_created_idx
  on public.feedback (status, created_at desc);
create index if not exists feedback_figure_uid_idx
  on public.feedback (figure_uid);

-- updated_at 자동 갱신 (함수는 schema2.sql에서 정의, 재실행 안전용 재정의)
create or replace function public.touch_updated_at()
returns trigger
language plpgsql
as $$
begin
  new.updated_at := now();
  return new;
end;
$$;

drop trigger if exists feedback_touch on public.feedback;
create trigger feedback_touch
  before update on public.feedback
  for each row execute function public.touch_updated_at();

alter table public.feedback enable row level security;

-- 누구나 제보 작성 가능. 단, 남의 user_id를 사칭할 수 없고
-- status/admin_note를 미리 채워 넣을 수 없습니다.
drop policy if exists "feedback_insert_anyone" on public.feedback;
create policy "feedback_insert_anyone"
  on public.feedback for insert
  to anon, authenticated
  with check (
    (user_id is null or user_id = auth.uid())
    and status = 'new'
    and admin_note is null
  );

-- 읽기는 관리자만 (제보자 본인도 목록 조회 불가 — 연락처 보호)
drop policy if exists "feedback_select_admin" on public.feedback;
create policy "feedback_select_admin"
  on public.feedback for select
  to authenticated
  using (public.is_admin());

-- 상태 변경·메모·삭제도 관리자만
drop policy if exists "feedback_update_admin" on public.feedback;
create policy "feedback_update_admin"
  on public.feedback for update
  to authenticated
  using (public.is_admin())
  with check (public.is_admin());

drop policy if exists "feedback_delete_admin" on public.feedback;
create policy "feedback_delete_admin"
  on public.feedback for delete
  to authenticated
  using (public.is_admin());

grant insert on public.feedback to anon, authenticated;
grant select, update, delete on public.feedback to authenticated;
