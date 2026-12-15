# 피규어 박물관 — 회원·커뮤니티·광고 설계

작성: 2026-12-15 · 상태: 1차(회원+컬렉션+위시리스트) 테이블 생성 완료, 2차(평점·댓글·게시판·신고·차단) 구현 완료·schema2 실행 대기 · 미리보기: `preview4.html` (데모), `preview7.html` (실연결 테스트), `preview11.html` (커뮤니티 데모+연결 상태)
구현 파일: `supabase/schema.sql`, `supabase/schema2.sql`, `assets/member.js`, `assets/community.js`, 빌드 산출물 `mypage.html`/`privacy.html`/`terms.html`/`board.html`/`post.html`

## 0. 결론 요약

- 사이트 본체는 지금처럼 **GitHub Pages 정적 호스팅(무료)** 을 유지한다. 도감·목록·상세·검색은 정적 파일이 빠르고 싸다.
- 회원·댓글·게시판처럼 **데이터가 쌓이는 기능만 Supabase 무료 플랜**을 백엔드로 붙인다. 정적 페이지에서 Supabase JS 클라이언트로 직접 호출하는 구조라 서버를 따로 운영하지 않는다.
- 광고(AdSense)는 **커스텀 도메인을 붙이는 시점에 본격화**한다. 그 전에는 제휴 링크와 자체 배너 자리만 설계해 둔다.
- 순서는 배포+SEO → 회원+컬렉션 → 댓글/게시판 → 도메인+AdSense. 커뮤니티는 회원이 모인 뒤에 여는 게 운영 부담이 적다.

## 1. 아키텍처

```
[방문자 브라우저]
   ├─ 정적 페이지 (GitHub Pages) ── 도감 목록/상세/검색, 신제품 후보 표시
   └─ Supabase JS 클라이언트 ────── Auth(로그인) / Postgres(회원 데이터) / Storage(인증샷)
[GitHub Actions] ── 매시간 신제품 수집, 매일 빌드·배포 (기존 파이프라인 유지)
```

- 정적 페이지에 Supabase **anon key**를 넣는 것은 정상적인 사용법이다. 보안은 키 숨김이 아니라 **RLS(Row Level Security) 정책**으로 건다. service_role 키는 절대 프론트에 넣지 않는다.
- 피규어 마스터 데이터(2,750점)는 지금처럼 시트→빌드 파이프라인이 원본이다. Supabase에는 회원 데이터만 두고, 피규어 참조는 `figure_uid`(고정 uid) 숫자로만 연결한다. 도감 데이터가 바뀌어도 회원 데이터가 깨지지 않는다.
- 신제품 후보 검수 대기열도 당분간 기존 파일 기반을 유지하고, 관리자 화면이 필요해지는 시점에 Supabase 테이블로 옮긴다.

### Supabase 무료 플랜 한도 (2026-12 확인, 공식 가격 페이지 기준)

| 항목 | 무료 한도 | 우리에게 의미 |
|---|---|---|
| 월 활성 사용자(MAU) | 50,000 | 초기 규모에서는 충분 |
| DB 크기 | 500MB | 댓글·게시글 텍스트 위주면 수십만 건 가능 |
| 파일 스토리지 | 1GB (파일당 50MB) | 인증샷 업로드가 가장 먼저 닿는 한도. 업로드 시 리사이즈 필수 |
| 전송량(egress) | 5GB + 캐시 5GB/월 | 이미지 직접 서빙을 피하고 썸네일 사용 |
| 비활성 일시정지 | **1주일간 활동이 적으면 프로젝트 일시정지** | 초기 트래픽이 적으면 로그인·댓글이 멈출 수 있음. 복원은 대시보드에서 수동 |
| 자동 백업 | 없음 | 주기적으로 DB 덤프를 내려받는 루틴 필요 (Actions로 자동화 가능) |
| 인증 메일 | 기본 발송 한도 낮음(시간당 수 통 수준) | 회원가입이 늘면 **커스텀 SMTP 연결 필수** (예: Resend, Gmail SMTP 등) |
| 활성 프로젝트 | 2개 | 운영 1 + 테스트 1 구성 가능 |

유료 전환(Pro 월 $25부터)은 일시정지 해제·백업·용량 확장이 필요해지는 시점에 검토한다. 지금 결정할 필요는 없다.

## 2. 회원 기능 설계

### 로그인 방식
- 1순위: **이메일 + 비밀번호** (Supabase Auth 기본). 가입 시 이메일 인증.
- 2순위: 소셜 로그인(Google, Kakao). Kakao는 Supabase 기본 제공이 아니라 커스텀 OAuth 설정이 필요할 수 있어 2단계에서 검토.
- 닉네임은 가입 후 프로필에서 설정, 중복 불가. 실명·전화번호는 받지 않는다(최소 수집).

### 기능 목록
| 기능 | 설명 | 단계 |
|---|---|---|
| 프로필 | 닉네임, 아바타, 소개, 보유 수·위시 수 표시 | 2 |
| 내 컬렉션 | 피규어 상세에서 "보유 중" 체크, 구매가·구매일·메모(본인만 공개 선택) | 2 |
| 위시리스트 | "갖고 싶어요" 체크, 발매·재판 알림 대상 | 2 |
| 평점 | 피규어별 별점(1~5), 상세에 평균·인원 표시 | 3 |
| 댓글 | 피규어 상세 댓글, 대댓글 1단계, 좋아요 | 3 |
| 게시판 | 자유 / 질문 / 인증샷 카테고리, 글·댓글·이미지 첨부 | 3 |
| 신고·차단 | 댓글·게시글 신고, 사용자 차단 | 3 |
| 관리자 검수 | 신고 큐 처리, 글 숨김, 회원 정지, 신제품 후보 승인 | 3 |

컬렉션·위시리스트를 먼저 여는 이유: 도감 사이트의 핵심 가치가 "내 수집 기록"이라 가입 동기가 가장 강하고, 운영 부담(분쟁·스팸)이 게시판보다 훨씬 적다.

## 3. DB 스키마 초안 (Postgres)

```sql
profiles        (id uuid PK = auth.users.id, nickname text unique, avatar_url text,
                 bio text, role text default 'user', created_at)
collections     (user_id uuid, figure_uid int, purchase_price int, purchased_at date,
                 memo text, is_public boolean default false, created_at,
                 PK(user_id, figure_uid))
wishlist        (user_id uuid, figure_uid int, created_at, PK(user_id, figure_uid))
ratings         (user_id uuid, figure_uid int, score int 1..5, created_at,
                 PK(user_id, figure_uid))
comments        (id bigint PK, figure_uid int, user_id uuid, parent_id bigint null,
                 body text, is_hidden boolean default false, created_at)
posts           (id bigint PK, category text, user_id uuid, title text, body text,
                 view_count int, is_hidden boolean default false, created_at)
post_images     (id bigint PK, post_id bigint, storage_path text, sort int)
post_comments   (id bigint PK, post_id bigint, user_id uuid, body text, created_at)
likes           (user_id uuid, target_type text, target_id bigint, PK 3개)
reports         (id bigint PK, reporter_id uuid, target_type text, target_id bigint,
                 reason text, status text default 'open', created_at)
blocks          (user_id uuid, blocked_id uuid, PK(user_id, blocked_id))
notifications   (id bigint PK, user_id uuid, type text, payload jsonb, is_read boolean, created_at)
```

### RLS 정책 방향
- `profiles`: 읽기는 전체 공개(닉네임·아바타), 쓰기는 본인 행만.
- `collections`/`wishlist`: 읽기는 `is_public=true`인 행 + 본인, 쓰기는 본인만.
- `comments`/`posts`: 읽기는 숨김 아닌 행 전체, 쓰기·수정·삭제는 본인만, 숨김 처리는 관리자(role='admin')만.
- `reports`: 삽입은 로그인 사용자, 읽기는 관리자만.
- 모든 테이블 RLS 활성화가 기본값. 정책 없는 테이블은 접근 불가 상태로 둔다.
- 스팸 방지: 가입 직후 일정 시간 글쓰기 제한, 링크 포함 글 검수, 신고 누적 시 자동 숨김 같은 규칙은 3단계에서 조정.

## 4. 개인정보·법적 준비 (일반 수준)

- **최소 수집**: 이메일, 닉네임, (선택) 아바타만. 비밀번호는 Supabase Auth가 해시로 보관하므로 우리가 원본을 갖지 않는다.
- **개인정보처리방침·이용약관 페이지**를 회원가입 오픈 전에 게시하고, 가입 화면에서 동의를 받는다. 수집 항목·목적·보유 기간·파기·제3자 제공(없음)·처리 위탁(Supabase 등)을 명시한다.
- **마케팅 수신 동의는 가입 동의와 분리**해서 선택 항목으로 받는다. 신제품 알림 메일을 보내려면 이 동의가 있어야 한다.
- **탈퇴/삭제**: 회원 탈퇴 시 프로필·컬렉션·위시리스트 삭제, 댓글·게시글은 삭제 또는 익명화 중 정책을 정해 약관에 명시한다.
- **국외 이전 고지**: Supabase 서버가 해외에 있을 수 있어 개인정보처리방침에 이전 국가·업체를 적는 것이 안전하다.
- **커뮤니티 운영 정책**: 금지 행위(욕설·도배·불법 복제 거래·개인정보 노출), 신고 처리 절차, 제재 단계를 공지한다. 불법 정보 신고가 들어오면 신속히 숨김 처리할 수 있는 관리자 도구가 필요하다.
- 위 내용은 일반 설계 수준이며, 실제 오픈 전에는 약관 문안을 한 번 검토하는 것이 좋다.

## 5. 광고 설계

### AdSense 현황과 제약
- 기존 AdSense 코드와 `ads.txt`는 보유 중이고 게시본에 포함돼 있다.
- 문제는 주소다. `bosswise.github.io/figure-DB` 같은 **github.io 하위 주소는 AdSense 사이트 승인이 불확실**하고, `ads.txt`도 도메인 루트(`github.io/ads.txt`)에 둘 수 없어 우리 파일이 인정받지 못한다.
- 따라서 **커스텀 도메인 연결 시점에 AdSense를 본격화**한다. 그때 할 일: 도메인 루트에 ads.txt 배치, AdSense에 사이트 추가·승인 신청, 자동 광고 vs 수동 단위 결정.

### 그 전까지의 수익 자리
- **제휴 링크**: 상세 페이지의 쇼핑 검색 링크(기존 6곳)를 제휴 프로그램 링크로 교체하면 도메인 없이도 시작할 수 있다. 제휴 표기 문구("이 링크를 통해 구매 시 수수료를 받을 수 있습니다")를 함께 단다.
- **자체 배너 자리**: 목록·상세에 배너 슬롯을 미리 설계해 두고, 초기에는 자체 홍보(신제품 알림, 커뮤니티 안내)를 채운다. 나중에 AdSense 단위로 교체만 하면 된다.

### 배치 원칙 (UX를 해치지 않기)
- 목록: 그리드 중간(예: 24개마다 1칸)에 콘텐츠와 같은 폭의 슬롯. 첫 화면 히어로에는 넣지 않는다.
- 상세: 스펙 표 아래, 관련 피규어 위에 1개. 갤러리·댓글 사이에는 넣지 않는다.
- 게시판: 글 목록 상단 1개까지. 글 본문 중간 삽입은 하지 않는다.
- 모든 광고 슬롯에 "광고" 라벨 표기, 광고 차단 시에도 레이아웃이 무너지지 않게 고정 높이 예약.
- 팝업·전면 광고는 쓰지 않는다. 도감의 신뢰감이 자산이다.

## 6. 홍보 설계

- **SEO**: sitemap 2,751 URL과 상세 정적 페이지가 이미 있어 검색 유입 기반은 갖춰져 있다. 도메인 연결 후 Search Console 등록과 sitemap 제출이 첫 작업이다. 상세 제목·설명에 제품번호와 시리즈를 넣어 롱테일 검색("넨도로이드 3225")을 잡는다.
- **신제품 실시간 콘텐츠**: 매시간 수집되는 후보를 "오늘 발표된 피규어" 목록으로 공개하면 재방문 이유가 된다. 검수 전 후보는 "발표 정보"로 표시하고 확정 정보와 구분한다.
- **공유 카드(OG)**: 상세 페이지 OG 이미지를 공식 사진으로 채워 SNS·커뮤니티 공유 시 사진이 보이게 한다. 출처 표기는 페이지 안에 유지한다.
- **커뮤니티 채널**: 피규어 관련 국내 커뮤니티·SNS에 신제품 정리 글을 주기적으로 올리고 사이트로 연결한다. 도배가 아니라 정보 제공 형태로 운영한다.
- **회원 알림**: 위시리스트 피규어의 발매·재판 소식을 메일로 보내는 것이 재방문 장치다. 마케팅 동의 분리(4절)가 전제다.

## 7. 단계별 로드맵

### 1단계 — 배포 + SEO (지금)
- 사용자 작업: 교체 zip으로 PC에서 push, GitHub Pages 소스를 Actions로 변경, 시크릿 `SHEET_CSV_URL` 등록.
- 결과: 사이트 공개, 매시간 신제품 수집 가동, 검색 색인 시작.

### 2단계 — 회원 + 컬렉션
- 사용자 작업: **Supabase 계정 생성과 프로젝트 생성**(무료), 프로젝트 URL과 anon key를 Muse에게 전달(anon key는 공개 가능), 커스텀 SMTP 연결 여부 결정.
- Muse 작업: 스키마·RLS 적용, 가입/로그인/프로필/컬렉션/위시리스트 화면, 개인정보처리방침·약관 페이지 초안.
- 주의: 무료 프로젝트 1주 비활성 일시정지 — 초기에는 주기적 접속이나 Actions 핑으로 깨워 두는 운영이 필요하다.

### 3단계 — 댓글·게시판·관리자
- 평점·댓글 → 게시판(자유/질문/인증샷) → 신고·차단·관리자 검수 순서로 연다.
- 인증샷 업로드는 Storage 1GB 한도 때문에 업로드 시 자동 리사이즈(긴 변 1200px, WebP)를 강제한다.

### 4단계 — 도메인 + AdSense 본격화
- 사용자 작업: 도메인 구매·연결, AdSense 사이트 추가 신청, Search Console 등록.
- Muse 작업: canonical 전환(설정값 1개), ads.txt 루트 배치, 광고 슬롯 활성화, 제휴 링크 교체.

## 8. 결정이 필요한 것 (진짜 궁금한 것만)

1. 소셜 로그인(카카오 등)을 2단계에 같이 넣을지, 이메일만으로 시작할지.
2. 컬렉션 공개 범위 기본값: 비공개로 시작해 본인이 공개로 바꾸는 방식이 안전한데, 이대로 갈지.
3. 게시판 카테고리 구성(자유/질문/인증샷)이 맞는지, 거래 게시판은 넣지 않는 방향이 맞는지.
