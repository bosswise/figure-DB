-- =====================================================================
-- 샐러맨더 — 피규어 아카이브 Supabase 5차 스키마 (계정 삭제 요청)
-- 작성: 2026-12-17 · 전제: schema3.sql(feedback 테이블) 실행 완료
--
-- Google Play 데이터 보안의 계정 삭제 웹 링크(delete-account.html)에서
-- 들어오는 요청을 일반 제보와 구분하기 위해 feedback.type에
-- 'account_delete'를 추가합니다. 여러 번 실행해도 안전합니다.
-- =====================================================================

alter table public.feedback
  drop constraint if exists feedback_type_check;

alter table public.feedback
  add constraint feedback_type_check
  check (type in ('info_error', 'photo_error', 'new_figure', 'other', 'account_delete'));
