# 수익화·성장 운영 가이드

목표: 한 달 10달러 이상. 순서는 모으기(검색 유입) → 붙잡기(회원·기록) →
수익화(프리미엄·광고). 가품 위험이 있는 마켓플레이스 제휴는 넣지 않는다.

## 1. 방문자 분석 (GoatCounter, 무료·쿠키리스)
- https://www.goatcounter.com 에서 무료 계정을 만들고 사이트 코드를 정한다
  (예: `salamander` → salamander.goatcounter.com).
- `config/site_config.json`의 `"goatcounter_code": ""`에 코드를 넣고 push하면
  전 페이지에 분석 스크립트가 붙는다. 비어 있으면 아무것도 로드하지 않는다.
- 쿠키를 쓰지 않아 동의 배너가 필요 없고, 개인정보처리방침에
  "방문 통계(GoatCounter, 쿠키 없음)" 한 줄을 추가하면 된다.

## 2. Search Console 제출 (사용자 작업 1회)
1. https://search.google.com/search-console 에서 URL 접두어 속성으로
   `https://bosswise.github.io/figure-DB/` 등록 (HTML 파일 검증 파일은 이미 배포됨).
2. 사이트맵 제출: `https://bosswise.github.io/figure-DB/sitemap.xml`
3. 네이버 서치어드바이저에도 같은 사이트맵 제출.
- 상세 2,772 + 갈래 + 발매월 + 가이드 페이지가 색인 대상이다.

## 3. 수익 자리
- 광고 슬롯(목록 24개마다, 상세, 갈래, 가이드): 지금은 자체 배너
  (신제품·커뮤니티·프리미엄 베타). AdSense 승인 후
  `adsense_enabled: true`와 슬롯 ID를 넣으면 같은 자리가 광고로 교체된다.
- AdSense: 2026-12-19 `salamanderfigure.co.kr`로 신청해 소유권 확인용
  코드 스니펫을 전 페이지 `<head>`에 삽입했다(`config/site_config.json`의
  `adsense_client`, `build.py`의 `adsense_head`). `static/ads.txt`도 같은
  pub ID다. 자동 광고는 콘솔에서 꺼 둔 상태라 승인돼도 슬롯을 켜기 전에는
  광고가 뜨지 않는다.
- 공식 스토어 링크: 상세 페이지에 제조사 공식 제품 페이지를 연결한다.
  제휴 계약이 생기면 `official_stores`에 제조사별 공식 스토어 검색 주소를
  등록한다. 정품 취급이 확인된 곳만 넣고, 제휴 고지 문구를 유지한다.
- 프리미엄: 베타 기간 전체 가격 이력 무료 개방(`premium_beta: true`).
  결제 연동은 사업자등록 + PG(토스페이먼츠 등) 심사 후. 베타 신청자는
  제보 페이지로 받는다.

## 4. 도메인 (수익화 전제)
- github.io 주소로는 AdSense 승인이 어렵다. 방문자가 붙기 시작하면
  도메인(연 1~2만 원)을 사서 canonical_base와 CNAME을 바꾸고 AdSense 신청.
- 그 전까지는 검색 유입과 회원 전환에 집중한다.

## 5. 월 10달러 경로 (현실 점검)
- 광고만으로 월 10달러는 대략 월 수천~1만 페이지뷰가 필요하다.
- 단기: 검색 색인 → 롱테일 유입(상세·발매월·가이드) → 회원 전환.
- 중기: 프리미엄 정식 출시(소액 구독) 또는 공식 스토어 제휴 수수료.
- 매일 자동 등록·가격 기록이 콘텐츠와 데이터 자산을 쌓는 엔진이다.
