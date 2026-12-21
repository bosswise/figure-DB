# 피규어 박물관 — 광고 자리·SEO·홍보 패키지

작성: 2026-12-16 · 미리보기: `preview14.html` · 설계 원본: `docs/community_ads_plan.md` 5~6절

## 1. 광고 자리 (구현 완료, 자체 배너 placeholder)

배치 원칙 그대로 구현했다. 팝업·전면 광고 없음, 히어로와 댓글 사이에는 넣지 않는다.

| 자리 | 위치 | 구현 |
|---|---|---|
| 목록 | 카드 24개마다 1칸 (그리드 전체 폭) | `assets/app.js` `adCardHTML()` — 페이지마다 자체 배너 2종 번갈아 표시 |
| 상세 | 스펙/공식 제원 아래, 관련 피규어 위 1개 | `build.py` `ad_slot(cfg, "detail", ...)` |
| 목록 하단·신제품 | 섹션 끝 1개 | `ad_slot(cfg, "list", ...)` |

- 모든 자리에 "광고 · 자체 안내" 라벨, 최소 높이 예약으로 레이아웃 흔들림 방지.
- 지금 내용은 자체 배너 2종(신제품 발표 안내 / 커뮤니티 안내)이다.
- **AdSense 교체 방법**: 커스텀 도메인 연결 + AdSense 승인 후
  `config/site_config.json`에 아래 두 값을 넣고 재빌드하면 같은 자리가 광고 단위로 바뀐다.
  ```json
  "adsense_enabled": true,
  "adsense_slots": {"detail": "상세 슬롯 ID", "list": "목록 슬롯 ID"}
  ```
  목록 그리드 안 자리(app.js)는 정적 HTML이 아니라서, 활성화 시점에 app.js의
  `adCardHTML`을 AdSense `<ins>`로 바꾸는 작은 수정이 한 번 필요하다.
- 기존 `adsense_block`은 제거했다. github.io 하위 주소에서는 승인이 불확실해
  광고 스크립트를 미리 싣지 않는 쪽이 맞다. `ads.txt`는 게시본에 그대로 포함된다.

## 2. 제휴 링크 고지 (구현 완료)

- 상세 페이지 쇼핑 검색 링크 6곳에 `rel="sponsored noopener"` 적용.
- 링크 아래 고지 문구: "위 쇼핑 검색 링크는 제휴 링크로, 링크를 통해 구매하시면
  운영자에게 수수료가 지급될 수 있습니다."
- 실제 제휴 프로그램 링크로 교체할 때는 `build.py`의 `SHOPS` URL 템플릿만 바꾸면 된다.

## 3. SEO (구현 완료)

- 상세 페이지: 메타 설명에 제조사·시리즈·제품명·종류·크기·발매일·기록가 포함
  (롱테일 검색 "넨도로이드 653 시로" 대응), canonical, OG 전체 세트
  (site_name/locale/title/description/type/url/image/image:alt),
  Twitter 카드(summary_large_image), Product 구조화 데이터(JSON-LD).
  - Search Console 제품 스니펫 오류(offers/review/aggregateRating 중 하나 필요)를
    해소하기 위해, 기록가가 있는 항목은 페이지에 보이는 기록가를
    `offers.price`(KRW)로 명시한다. 실제 판매 재고는 알 수 없어
    `availability`는 임의로 넣지 않는다. 기록가가 없는 항목은 `Product`가 아닌
    `Thing`으로 선언해 같은 오류가 생기지 않게 한다.
- 홈: OG 이미지(오늘의 소장품 사진), WebSite 구조화 데이터.
- 게시판/신제품/약관 등 단순 페이지: 페이지별 canonical·설명 분리
  (기존에는 전부 홈 주소로 canonical이 걸려 있었다).
- sitemap: 홈 + 신제품 + 게시판 + 상세 2,750 = **2,753 URL** (기존 2,752에서 +1).
- robots.txt: 전체 허용, 마이페이지·게시글은 제외, sitemap 위치 명시.
  단, github.io 하위 주소에서는 robots.txt가 도메인 루트가 아니라 크롤러가
  읽지 못할 수 있다. 커스텀 도메인 연결 시점에 효력이 생긴다.
- 도메인 연결 후 할 일: Search Console 등록 + sitemap 제출, canonical 전환
  (설정값 `canonical_base` 1개), AdSense 사이트 추가 신청.

## 4. 홍보 콘텐츠 — "오늘 발표된 피규어" (구현 완료)

- `new.html`을 빌드 때 수집 후보 큐(`data/candidates.jsonl`, 현재 62건)에서 자동 생성.
  매시간 수집 워크플로가 돌면 빌드·배포 때 새 발표가 자동으로 반영된다.
- 검수 전 후보라 카드마다 "발표 정보" 배지와 수집일을 표시하고, 공식 페이지 링크와
  사진 출처(attribution)를 함께 단다. 확정 정보(도감 등록)와 구분된다.
- 헤더 내비게이션에 "신제품" 링크 추가, sitemap 포함.
- 자체 배너(목록·상세 광고 자리)가 이 페이지로 연결돼 재방문 동선이 된다.

## 5. 공유 카드 OG 이미지 규칙

- 상세: 식별용 작은 썸네일 1장(`images/thumb/` 또는 `images/thumb_external/`, 최대 400px 절대 URL), alt는 제품명.
  사진이 없는 항목은 og:image 없이 summary 카드로 떨어진다.
- 홈: 오늘의 소장품 대표 사진. 신제품: 최신 후보 공식 사진 URL.
- 권장 비율은 1.91:1(1200×630)이나, 현재 사진은 원본 비율 그대로 쓴다.
  공유 카드 전용 크롭 이미지를 만들면 용량이 늘어나므로, 도메인 연결 후
  유입 데이터를 보고 결정한다.
- 사진 출처 표기는 페이지 본문(Photo Credit)에 유지한다. OG 이미지는
  공유 미리보기 용도로만 쓰이며 권리는 각 제조사·원작 권리자에게 있다.
