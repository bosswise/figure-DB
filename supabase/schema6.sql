-- =====================================================================
-- 샐러맨더 — 피규어 아카이브 — Supabase 6차 스키마
-- 가입 시 성별·생년월일 선택 입력 + 비공개 프로필 항목 보호
-- 작성: 2026-12-20 · 전제: schema.sql ~ schema5.sql 실행 완료
--
-- 원칙:
--   - gender / birth_date는 선택 입력이며 비워 둘 수 있습니다.
--   - profiles에 저장하되 공개 조회 대상이 아닙니다. anon/authenticated의
--     테이블 전체 SELECT 권한을 회수하고 공개 컬럼만 다시 허용합니다.
--   - 본인의 비공개 항목(marketing_opt_in 포함)은 get_my_profile() RPC로만
--     조회합니다. 운영 통계는 개인을 식별하지 않는 집계로만 이용합니다.
--   - 멱등하게 만들었으므로 다시 실행해도 안전합니다.
-- =====================================================================

alter table public.profiles
  add column if not exists gender text,
  add column if not exists birth_date date;

alter table public.profiles
  drop constraint if exists profiles_gender_check,
  drop constraint if exists profiles_birth_date_check;

alter table public.profiles
  add constraint profiles_gender_check
    check (gender is null or gender in ('female', 'male', 'other', 'prefer_not_to_say')),
  add constraint profiles_birth_date_check
    check (birth_date is null or (birth_date >= date '1900-01-01' and birth_date <= current_date));

comment on column public.profiles.gender is
  '선택 입력. 공개 프로필에 표시하지 않으며 연령·성별 분포 등 비식별 통계와 서비스 개선에만 이용';
comment on column public.profiles.birth_date is
  '선택 입력. 공개 프로필에 표시하지 않으며 연령대 분포 등 비식별 통계와 서비스 개선에만 이용';

-- 가입 메타데이터를 프로필로 옮깁니다. 잘못된 값은 가입을 막지 않고 비웁니다.
create or replace function public.handle_new_user()
returns trigger
language plpgsql
security definer
set search_path = public
as $$
declare
  v_nickname text := nullif(trim(new.raw_user_meta_data ->> 'nickname'), '');
  v_gender text := nullif(trim(new.raw_user_meta_data ->> 'gender'), '');
  v_birth_date date := null;
begin
  if v_gender not in ('female', 'male', 'other', 'prefer_not_to_say') then
    v_gender := null;
  end if;
  begin
    if coalesce(new.raw_user_meta_data ->> 'birth_date', '') ~ '^[0-9]{4}-[0-9]{2}-[0-9]{2}$' then
      v_birth_date := (new.raw_user_meta_data ->> 'birth_date')::date;
      if v_birth_date < date '1900-01-01' or v_birth_date > current_date then
        v_birth_date := null;
      end if;
    end if;
  exception when others then
    v_birth_date := null;
  end;

  begin
    insert into public.profiles (id, nickname, marketing_opt_in, gender, birth_date)
    values (
      new.id,
      v_nickname,
      coalesce((new.raw_user_meta_data ->> 'marketing_opt_in')::boolean, false),
      v_gender,
      v_birth_date
    )
    on conflict (id) do nothing;
  exception when unique_violation then
    insert into public.profiles (id, nickname, marketing_opt_in, gender, birth_date)
    values (
      new.id,
      null,
      coalesce((new.raw_user_meta_data ->> 'marketing_opt_in')::boolean, false),
      v_gender,
      v_birth_date
    )
    on conflict (id) do nothing;
  end;
  return new;
end;
$$;

drop trigger if exists on_auth_user_created on auth.users;
create trigger on_auth_user_created
  after insert on auth.users
  for each row execute function public.handle_new_user();

-- 본인 프로필 전체 조회. security definer이지만 auth.uid() 본인 행만 반환합니다.
create or replace function public.get_my_profile()
returns table (
  id uuid,
  nickname text,
  avatar_url text,
  bio text,
  role text,
  marketing_opt_in boolean,
  gender text,
  birth_date date,
  plan text,
  created_at timestamptz,
  updated_at timestamptz
)
language sql
stable
security definer
set search_path = public
as $$
  select p.id, p.nickname, p.avatar_url, p.bio, p.role,
         p.marketing_opt_in, p.gender, p.birth_date, p.plan,
         p.created_at, p.updated_at
  from public.profiles p
  where p.id = auth.uid();
$$;

revoke all on function public.get_my_profile() from public, anon;
grant execute on function public.get_my_profile() to authenticated;

-- 공개 컬럼만 직접 SELECT 허용. gender/birth_date/marketing_opt_in은 제외합니다.
revoke select on table public.profiles from anon, authenticated;
grant select (id, nickname, avatar_url, bio, role, plan, created_at, updated_at)
  on table public.profiles to anon, authenticated;

-- 쓰기는 기존 RLS(본인 행만, role/plan 변경 차단)를 그대로 사용합니다.
grant insert, update, delete on table public.profiles to authenticated;

-- =====================================================================
-- 끝. 확인:
--   - anon 키로 profiles?select=nickname 은 가능
--   - anon 키로 profiles?select=gender 또는 birth_date 는 권한 오류
--   - 로그인 회원은 rpc/get_my_profile 로 본인 값만 조회 가능
-- =====================================================================
