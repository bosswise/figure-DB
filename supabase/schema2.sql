-- =====================================================================
-- 샐러맨더 — 피규어 아카이브 — Supabase 커뮤니티 2차 스키마 (평점·댓글·게시판·신고·차단)
-- 작성: 2026-12-16 · 설계: docs/community_ads_plan.md · 전제: schema.sql(1차) 실행 완료
--
-- 사용법:
--   Supabase 대시보드 → SQL Editor → New query → 이 파일 전체를 붙여넣고 Run.
--   한 번만 실행하면 됩니다. 다시 실행해도 안전하게 만들었습니다(멱등).
--
-- 보안 원칙:
--   - 프론트엔드에는 publishable(anon) key만 들어갑니다. 보안은 아래 RLS 정책이 담당합니다.
--   - 읽기: 숨김(is_hidden) 아닌 글·댓글은 누구나. 숨김 글은 작성자 본인과 관리자만.
--   - 쓰기: 로그인한 본인 행만. 숨김 처리는 관리자(profiles.role='admin')만.
--   - 신고(reports)는 신고자 본인과 관리자만 조회할 수 있습니다.
--   - user_id는 profiles를 참조합니다(닉네임 조인용). 프로필은 가입 트리거가 자동 생성합니다.
--   - 피규어 참조는 figure_uid(고정 uid) 숫자로만 연결합니다.
-- =====================================================================

-- ---------------------------------------------------------------------
-- 0. 관리자 판정 함수 (RLS 정책에서 재사용)
--    security definer라 profiles 조회가 정책에 막히지 않습니다.
-- ---------------------------------------------------------------------
create or replace function public.is_admin()
returns boolean
language sql
stable
security definer
set search_path = public
as $$
  select exists (
    select 1 from public.profiles
    where id = auth.uid() and role = 'admin'
  );
$$;

-- 프로필 수정 시각 함수(1차와 동일, 재실행 안전용으로 다시 정의)
create or replace function public.touch_updated_at()
returns trigger
language plpgsql
as $$
begin
  new.updated_at := now();
  return new;
end;
$$;

-- ---------------------------------------------------------------------
-- 1. 테이블
-- ---------------------------------------------------------------------

-- 피규어 평점: 회원 1명 × 피규어 1점은 한 행(다시 누르면 수정)
create table if not exists public.ratings (
  user_id    uuid not null references public.profiles (id) on delete cascade,
  figure_uid integer not null check (figure_uid > 0),
  score      integer not null check (score between 1 and 5),
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  primary key (user_id, figure_uid)
);

-- 피규어 댓글: 대댓글 1단계(parent_id). 숨김은 관리자만.
create table if not exists public.comments (
  id         bigint generated always as identity primary key,
  figure_uid integer not null check (figure_uid > 0),
  user_id    uuid not null references public.profiles (id) on delete cascade,
  parent_id  bigint references public.comments (id) on delete cascade,
  body       text not null check (char_length(trim(body)) between 1 and 2000),
  is_hidden  boolean not null default false,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

-- 게시판 글: 자유/질문/인증샷 (거래 게시판은 운영 정책상 제외)
create table if not exists public.posts (
  id         bigint generated always as identity primary key,
  category   text not null check (category in ('free', 'question', 'photo')),
  user_id    uuid not null references public.profiles (id) on delete cascade,
  title      text not null check (char_length(trim(title)) between 1 and 120),
  body       text not null check (char_length(trim(body)) between 1 and 10000),
  view_count integer not null default 0 check (view_count >= 0),
  is_hidden  boolean not null default false,
  is_pinned  boolean not null default false,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

-- 게시글 댓글
create table if not exists public.post_comments (
  id         bigint generated always as identity primary key,
  post_id    bigint not null references public.posts (id) on delete cascade,
  user_id    uuid not null references public.profiles (id) on delete cascade,
  parent_id  bigint references public.post_comments (id) on delete cascade,
  body       text not null check (char_length(trim(body)) between 1 and 2000),
  is_hidden  boolean not null default false,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

-- 좋아요: 대상은 피규어 댓글/게시글/게시글 댓글
create table if not exists public.likes (
  user_id     uuid not null references public.profiles (id) on delete cascade,
  target_type text not null check (target_type in ('comment', 'post', 'post_comment')),
  target_id   bigint not null,
  created_at  timestamptz not null default now(),
  primary key (user_id, target_type, target_id)
);

-- 신고: 신고자 본인과 관리자만 조회. 상태는 관리자만 변경.
create table if not exists public.reports (
  id          bigint generated always as identity primary key,
  reporter_id uuid not null references public.profiles (id) on delete cascade,
  target_type text not null check (target_type in ('comment', 'post', 'post_comment', 'user')),
  target_id   bigint,
  target_user uuid references public.profiles (id) on delete set null,
  reason      text not null check (char_length(trim(reason)) between 1 and 500),
  status      text not null default 'open' check (status in ('open', 'resolved', 'rejected')),
  created_at  timestamptz not null default now(),
  updated_at  timestamptz not null default now(),
  check (target_id is not null or target_user is not null)
);

-- 차단: 본인 목록만. 차단한 사용자의 글·댓글은 화면에서 가립니다.
create table if not exists public.blocks (
  user_id    uuid not null references public.profiles (id) on delete cascade,
  blocked_id uuid not null references public.profiles (id) on delete cascade,
  created_at timestamptz not null default now(),
  primary key (user_id, blocked_id),
  check (user_id <> blocked_id)
);

-- 조회용 인덱스
create index if not exists ratings_figure_idx       on public.ratings (figure_uid);
create index if not exists comments_figure_idx      on public.comments (figure_uid, created_at);
create index if not exists comments_parent_idx      on public.comments (parent_id);
create index if not exists posts_category_idx       on public.posts (category, is_pinned desc, created_at desc);
create index if not exists posts_user_idx           on public.posts (user_id, created_at desc);
create index if not exists post_comments_post_idx   on public.post_comments (post_id, created_at);
create index if not exists post_comments_parent_idx on public.post_comments (parent_id);
create index if not exists likes_target_idx         on public.likes (target_type, target_id);
create index if not exists reports_status_idx       on public.reports (status, created_at);

-- 수정 시각 자동 갱신 트리거
drop trigger if exists ratings_touch_updated_at on public.ratings;
create trigger ratings_touch_updated_at before update on public.ratings
  for each row execute function public.touch_updated_at();
drop trigger if exists comments_touch_updated_at on public.comments;
create trigger comments_touch_updated_at before update on public.comments
  for each row execute function public.touch_updated_at();
drop trigger if exists posts_touch_updated_at on public.posts;
create trigger posts_touch_updated_at before update on public.posts
  for each row execute function public.touch_updated_at();
drop trigger if exists post_comments_touch_updated_at on public.post_comments;
create trigger post_comments_touch_updated_at before update on public.post_comments
  for each row execute function public.touch_updated_at();
drop trigger if exists reports_touch_updated_at on public.reports;
create trigger reports_touch_updated_at before update on public.reports
  for each row execute function public.touch_updated_at();

-- 조회수 증가: 누구나 호출 가능하되 +1만 가능(직접 수정은 RLS가 막음)
create or replace function public.increment_post_view(p_post_id bigint)
returns void
language sql
security definer
set search_path = public
as $$
  update public.posts set view_count = view_count + 1
  where id = p_post_id and is_hidden = false;
$$;

-- ---------------------------------------------------------------------
-- 2. RLS (Row Level Security) 정책
--    정책이 없는 동작은 전부 차단됩니다.
-- ---------------------------------------------------------------------
alter table public.ratings       enable row level security;
alter table public.comments      enable row level security;
alter table public.posts         enable row level security;
alter table public.post_comments enable row level security;
alter table public.likes         enable row level security;
alter table public.reports       enable row level security;
alter table public.blocks        enable row level security;

-- 재실행 안전: 기존 정책을 지우고 다시 만듭니다.
drop policy if exists "ratings_select_public"      on public.ratings;
drop policy if exists "ratings_insert_own"         on public.ratings;
drop policy if exists "ratings_update_own"         on public.ratings;
drop policy if exists "ratings_delete_own"         on public.ratings;
drop policy if exists "comments_select"            on public.comments;
drop policy if exists "comments_insert_own"        on public.comments;
drop policy if exists "comments_update"            on public.comments;
drop policy if exists "comments_delete"            on public.comments;
drop policy if exists "posts_select"               on public.posts;
drop policy if exists "posts_insert_own"           on public.posts;
drop policy if exists "posts_update"               on public.posts;
drop policy if exists "posts_delete"               on public.posts;
drop policy if exists "post_comments_select"       on public.post_comments;
drop policy if exists "post_comments_insert_own"   on public.post_comments;
drop policy if exists "post_comments_update"       on public.post_comments;
drop policy if exists "post_comments_delete"       on public.post_comments;
drop policy if exists "likes_select_public"        on public.likes;
drop policy if exists "likes_insert_own"           on public.likes;
drop policy if exists "likes_delete_own"           on public.likes;
drop policy if exists "reports_select"             on public.reports;
drop policy if exists "reports_insert_own"         on public.reports;
drop policy if exists "reports_update_admin"       on public.reports;
drop policy if exists "reports_delete_admin"       on public.reports;
drop policy if exists "blocks_select_own"          on public.blocks;
drop policy if exists "blocks_insert_own"          on public.blocks;
drop policy if exists "blocks_delete_own"          on public.blocks;

-- ratings: 평균 계산을 위해 누구나 읽기. 쓰기는 본인만.
create policy "ratings_select_public" on public.ratings for select using (true);
create policy "ratings_insert_own"    on public.ratings for insert with check (auth.uid() = user_id);
create policy "ratings_update_own"    on public.ratings for update
  using (auth.uid() = user_id) with check (auth.uid() = user_id);
create policy "ratings_delete_own"    on public.ratings for delete using (auth.uid() = user_id);

-- comments: 숨김 아닌 댓글은 누구나, 숨김은 본인·관리자만 읽기.
--           작성은 본인 명의로만(숨김 상태로 만들 수 없음).
--           수정은 본인(숨김 해제는 불가) 또는 관리자(숨김 처리 포함).
create policy "comments_select" on public.comments for select
  using (is_hidden = false or auth.uid() = user_id or public.is_admin());
create policy "comments_insert_own" on public.comments for insert
  with check (auth.uid() = user_id and is_hidden = false);
create policy "comments_update" on public.comments for update
  using (auth.uid() = user_id or public.is_admin())
  with check (
    (auth.uid() = user_id and is_hidden = false)
    or public.is_admin()
  );
create policy "comments_delete" on public.comments for delete
  using (auth.uid() = user_id or public.is_admin());

-- posts: comments와 동일 + 고정(is_pinned)은 관리자만 켤 수 있음.
create policy "posts_select" on public.posts for select
  using (is_hidden = false or auth.uid() = user_id or public.is_admin());
create policy "posts_insert_own" on public.posts for insert
  with check (auth.uid() = user_id and is_hidden = false and is_pinned = false);
create policy "posts_update" on public.posts for update
  using (auth.uid() = user_id or public.is_admin())
  with check (
    (auth.uid() = user_id and is_hidden = false and is_pinned = false)
    or public.is_admin()
  );
create policy "posts_delete" on public.posts for delete
  using (auth.uid() = user_id or public.is_admin());

-- post_comments: comments와 동일
create policy "post_comments_select" on public.post_comments for select
  using (is_hidden = false or auth.uid() = user_id or public.is_admin());
create policy "post_comments_insert_own" on public.post_comments for insert
  with check (auth.uid() = user_id and is_hidden = false);
create policy "post_comments_update" on public.post_comments for update
  using (auth.uid() = user_id or public.is_admin())
  with check (
    (auth.uid() = user_id and is_hidden = false)
    or public.is_admin()
  );
create policy "post_comments_delete" on public.post_comments for delete
  using (auth.uid() = user_id or public.is_admin());

-- likes: 개수는 누구나 읽기. 누르기/취소는 본인만.
create policy "likes_select_public" on public.likes for select using (true);
create policy "likes_insert_own"    on public.likes for insert with check (auth.uid() = user_id);
create policy "likes_delete_own"    on public.likes for delete using (auth.uid() = user_id);

-- reports: 신고는 로그인 회원 누구나(본인 명의), 조회는 신고자 본인·관리자,
--          상태 변경·삭제는 관리자만.
create policy "reports_select" on public.reports for select
  using (auth.uid() = reporter_id or public.is_admin());
create policy "reports_insert_own" on public.reports for insert
  with check (auth.uid() = reporter_id and status = 'open');
create policy "reports_update_admin" on public.reports for update
  using (public.is_admin()) with check (public.is_admin());
create policy "reports_delete_admin" on public.reports for delete
  using (public.is_admin());

-- blocks: 본인 목록만 보고 관리
create policy "blocks_select_own" on public.blocks for select using (auth.uid() = user_id);
create policy "blocks_insert_own" on public.blocks for insert with check (auth.uid() = user_id);
create policy "blocks_delete_own" on public.blocks for delete using (auth.uid() = user_id);

-- ---------------------------------------------------------------------
-- 3. 권한(grants): RLS가 최종 관문이지만, 테이블 접근 권한 자체도 최소로.
--    anon(비로그인)은 공개 콘텐츠 읽기만, 쓰기는 로그인 회원만.
-- ---------------------------------------------------------------------
grant select on public.ratings, public.comments, public.posts,
                public.post_comments, public.likes to anon;
grant select, insert, update, delete
  on public.ratings, public.comments, public.posts, public.post_comments,
     public.likes, public.reports, public.blocks to authenticated;
grant execute on function public.increment_post_view(bigint) to anon, authenticated;
grant execute on function public.is_admin() to anon, authenticated;

-- =====================================================================
-- 끝. 실행 후 확인할 것:
--   Table Editor에 ratings / comments / posts / post_comments / likes /
--   reports / blocks 7개 테이블이 보이면 성공.
--   관리자 지정은 Table Editor → profiles에서 본인 행의 role을
--   'admin'으로 바꾸면 됩니다(본인 계정으로 가입·인증 완료 후).
-- =====================================================================
