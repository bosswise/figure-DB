-- =====================================================================
-- 샐러맨더 — 피규어 아카이브 — Supabase 회원 시스템 1차 스키마 (회원 + 컬렉션 + 위시리스트)
-- 작성: 2026-12-15 · 설계: docs/community_ads_plan.md
--
-- 사용법:
--   Supabase 대시보드 → SQL Editor → New query → 이 파일 전체를 붙여넣고 Run.
--   한 번만 실행하면 됩니다. 다시 실행해도 안전하게 만들었습니다(멱등).
--
-- 보안 원칙:
--   - 프론트엔드에는 publishable(anon) key만 들어갑니다. 보안은 아래 RLS 정책이 담당합니다.
--   - secret(service_role) key는 절대 프론트엔드/깃허브에 넣지 마세요.
--   - 피규어 마스터 데이터(2,750점)는 여기 두지 않습니다. figure_uid(고정 uid)로만 연결합니다.
-- =====================================================================

-- ---------------------------------------------------------------------
-- 1. 테이블
-- ---------------------------------------------------------------------

-- 회원 프로필: auth.users와 1:1. 닉네임은 공개, 이메일은 여기 저장하지 않음(최소 수집).
create table if not exists public.profiles (
  id          uuid primary key references auth.users (id) on delete cascade,
  nickname    text unique,
  avatar_url  text,
  bio         text,
  role        text not null default 'user' check (role in ('user', 'admin')),
  -- 마케팅(신제품 알림 등) 수신 동의는 가입 동의와 분리한 선택 항목
  marketing_opt_in boolean not null default false,
  -- 선택 입력·비공개 (schema6.sql). 공개 조회 컬럼에서 제외합니다.
  gender      text check (gender is null or gender in ('female', 'male', 'other', 'prefer_not_to_say')),
  birth_date  date check (birth_date is null or (birth_date >= date '1900-01-01' and birth_date <= current_date)),
  created_at  timestamptz not null default now(),
  updated_at  timestamptz not null default now()
);

alter table public.profiles
  add column if not exists gender text,
  add column if not exists birth_date date;

-- 내 컬렉션(보유): 회원 1명 × 피규어 1점은 한 행. 기본값 비공개.
create table if not exists public.collections (
  user_id        uuid not null references auth.users (id) on delete cascade,
  figure_uid     integer not null check (figure_uid > 0),
  purchase_price integer check (purchase_price is null or purchase_price >= 0),
  purchased_at   date,
  memo           text,
  is_public      boolean not null default false,
  created_at     timestamptz not null default now(),
  primary key (user_id, figure_uid)
);

-- 위시리스트(갖고 싶은 것)
create table if not exists public.wishlist (
  user_id    uuid not null references auth.users (id) on delete cascade,
  figure_uid integer not null check (figure_uid > 0),
  is_public  boolean not null default false,
  created_at timestamptz not null default now(),
  primary key (user_id, figure_uid)
);

-- 조회용 인덱스 (공개 컬렉션 목록, 피규어별 보유자 수 집계 대비)
create index if not exists collections_figure_uid_idx on public.collections (figure_uid);
create index if not exists wishlist_figure_uid_idx    on public.wishlist (figure_uid);
create index if not exists collections_user_idx       on public.collections (user_id, created_at desc);
create index if not exists wishlist_user_idx          on public.wishlist (user_id, created_at desc);

-- ---------------------------------------------------------------------
-- 2. 가입 시 프로필 자동 생성 트리거
--    회원가입 폼에서 넘긴 닉네임(user_metadata.nickname)을 프로필에 넣습니다.
--    닉네임이 겹치면 가입 자체가 실패하지 않도록 임시 닉네임으로 대체합니다.
-- ---------------------------------------------------------------------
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

-- 프로필 수정 시각 자동 갱신
create or replace function public.touch_updated_at()
returns trigger
language plpgsql
as $$
begin
  new.updated_at := now();
  return new;
end;
$$;

drop trigger if exists profiles_touch_updated_at on public.profiles;
create trigger profiles_touch_updated_at
  before update on public.profiles
  for each row execute function public.touch_updated_at();

-- ---------------------------------------------------------------------
-- 3. RLS (Row Level Security) 정책
--    정책이 없는 동작은 전부 차단됩니다.
-- ---------------------------------------------------------------------
alter table public.profiles    enable row level security;
alter table public.collections enable row level security;
alter table public.wishlist    enable row level security;

-- 재실행 안전: 기존 정책을 지우고 다시 만듭니다.
drop policy if exists "profiles_select_public"  on public.profiles;
drop policy if exists "profiles_insert_own"     on public.profiles;
drop policy if exists "profiles_update_own"     on public.profiles;
drop policy if exists "profiles_delete_own"     on public.profiles;
drop policy if exists "collections_select"      on public.collections;
drop policy if exists "collections_insert_own"  on public.collections;
drop policy if exists "collections_update_own"  on public.collections;
drop policy if exists "collections_delete_own"  on public.collections;
drop policy if exists "wishlist_select"         on public.wishlist;
drop policy if exists "wishlist_insert_own"     on public.wishlist;
drop policy if exists "wishlist_update_own"     on public.wishlist;
drop policy if exists "wishlist_delete_own"     on public.wishlist;

-- profiles: 닉네임·아바타는 누구나 읽기 가능(댓글/게시판 표시용).
--           쓰기는 본인 행만. role(관리자 권한)은 본인이 바꿀 수 없게 막습니다.
create policy "profiles_select_public"
  on public.profiles for select
  using (true);

create policy "profiles_insert_own"
  on public.profiles for insert
  with check (auth.uid() = id and role = 'user');

create policy "profiles_update_own"
  on public.profiles for update
  using (auth.uid() = id)
  with check (
    auth.uid() = id
    and role = (select p.role from public.profiles p where p.id = auth.uid())
  );

create policy "profiles_delete_own"
  on public.profiles for delete
  using (auth.uid() = id);

-- collections: 본인 행 전부 + is_public=true인 행만 읽기. 쓰기는 본인만.
create policy "collections_select"
  on public.collections for select
  using (auth.uid() = user_id or is_public = true);

create policy "collections_insert_own"
  on public.collections for insert
  with check (auth.uid() = user_id);

create policy "collections_update_own"
  on public.collections for update
  using (auth.uid() = user_id)
  with check (auth.uid() = user_id);

create policy "collections_delete_own"
  on public.collections for delete
  using (auth.uid() = user_id);

-- wishlist: collections와 동일
create policy "wishlist_select"
  on public.wishlist for select
  using (auth.uid() = user_id or is_public = true);

create policy "wishlist_insert_own"
  on public.wishlist for insert
  with check (auth.uid() = user_id);

create policy "wishlist_update_own"
  on public.wishlist for update
  using (auth.uid() = user_id)
  with check (auth.uid() = user_id);

create policy "wishlist_delete_own"
  on public.wishlist for delete
  using (auth.uid() = user_id);

-- ---------------------------------------------------------------------
-- 4. 권한(grants): RLS가 최종 관문이지만, 테이블 접근 권한 자체도 최소로.
--    anon(비로그인)은 공개 프로필/공개 컬렉션 읽기만, 쓰기는 로그인 회원만.
-- ---------------------------------------------------------------------
-- profiles는 공개 컬럼만 직접 조회 허용합니다(gender/birth_date/marketing_opt_in 제외).
-- 본인 전체 프로필은 schema6.sql의 get_my_profile() RPC로 조회합니다.
revoke select on table public.profiles from anon, authenticated;
grant select (id, nickname, avatar_url, bio, role, created_at, updated_at)
  on table public.profiles to anon, authenticated;
grant insert, update, delete on table public.profiles to authenticated;
grant select on public.collections, public.wishlist to anon;
grant select, insert, update, delete
  on public.collections, public.wishlist to authenticated;

-- =====================================================================
-- 끝. 실행 후 확인할 것:
--   Table Editor에 profiles / collections / wishlist 3개 테이블이 보이면 성공.
--   Authentication → Providers → Email에서 "Confirm email"이 켜져 있으면
--   가입 후 인증 메일을 눌러야 로그인됩니다(기본값 켜짐).
--   Authentication → URL Configuration에 사이트 주소(Site URL)와
--   Redirect URLs(예: https://bosswise.github.io/figure-DB/**)를 등록하세요.
-- =====================================================================
