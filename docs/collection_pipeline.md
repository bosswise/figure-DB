# 실시간 수집 파이프라인 (제조사 공식 페이지 감시)

최종 목표(실시간 신규 피규어 자동 등록 + 제원/사진)의 수집 단계 구현이다.
**자동 게시는 하지 않는다.** 수집기는 후보를 검수 대기열
(`data/candidates.jsonl`, `status=pending_review`)까지만 만든다.
설계 배경은 `docs/auto_registration.md`, 후보 스키마는 `data/candidate_schema.json`.

## 1. 제조사 분포와 우선순위 (기존 2,750점, `data/items.json` 집계)

제조사 표기는 85종으로 흩어져 있지만 상위 집중도가 극단적이다.
종류 기준으로는 넨도로이드 2,350점(85.5%), Scale 315점, figma 21점이다.

| 순위 | 제조사(표기 통합) | 점수 | 비중 | 수집 경로 | 상태 |
|---|---|---:|---:|---|---|
| 1 | GOODSMILE (+컴퍼니 표기 4) | 2,087 | 75.9% | goodsmile.com 공식 스토어 | ✅ 구현·검증 |
| 2 | Orange Rouge | 182 | 6.6% | 〃 (같은 스토어) | ✅ 굿스마일 어댑터로 커버 |
| 3 | Max Factory | 80 | 2.9% | 〃 | ✅ 〃 |
| 4 | FuRyu | 38 | 1.4% | furyu-hm.com 공식몰 + furyuprize.com | ✅ 구현·검증 |
| 5 | FREEing | 34 | 1.2% | goodsmile.com | ✅ 굿스마일 어댑터로 커버 |
| 6 | TAITO | 32 | 1.2% | taito.co.jp/prize (JS 목록) | ⏳ 보류(아래 사유) |
| 7 | APEX (+AEPX 오표기 9 등) | 27 | 1.0% | apex-toys.com 공식 | ✅ 구현·검증 |
| 8 | Medicos (+엔터테인먼트 2) | 26 | 0.9% | medicos-e.net GALLERY | ✅ 구현·검증 |
| 9 | miHoYo/HoYoverse | 23 | 0.8% | 알터/APEX 등 제조사 경유 | 부분 커버 |
| 10 | Hobby-sakura | 22 | 0.8% | 공식 스토어 확인 필요 | ⏳ 계획 |
| 11 | GOODSMILE 상하이 계열(표기 5종) | 21 | 0.8% | goodsmile.com | ✅ 굿스마일 어댑터로 커버 |
| 12 | Kotobukiya | 10 | 0.4% | 공식 사이트 403 차단 | 🚫 막힘(아래) |
| 13 | Phat! | 8 | 0.3% | goodsmile.com | ✅ 커버 |
| 14 | SEGA | 5 | 0.2% | 프라이즈 채널 | ⏳ 후순위 |
| 15 | Alter | 4 | 0.1% | alter-web.jp 공식 | ✅ 구현·검증 |
| - | BANPRESTO | 1 | 0.04% | 반다이 스피리츠 | 후순위 |

핵심 판단:

- **굿스마일 어댑터 1개가 기존 아카이브의 약 88%(2,412점)를 커버한다.**
  Orange Rouge·Max Factory·FREEing·Phat!·상하이 계열 제품이 전부
  goodsmile.com 공식 스토어에 제품 페이지로 올라오기 때문이다.
  반다이/반프레스토는 이 아카이브에 1점뿐이라 우선순위가 가장 낮다.
- 알터는 비중은 작지만 스케일 피규어 제원(작품명/발매월/가격/사이즈/소재)이
  가장 구조화돼 있고 miHoYo 계열과 겹쳐 3호 어댑터로 구현했다.
- 표기 흔들림(AEPX/APEX, 상하이 계열 5종, SENTINEL/SENTINAL 등)은 수집 단계에서
  DB 대표 표기로 정규화한다(`scripts/collectors/base.py`의 `MANUFACTURER_MAP`).

## 2. 어댑터 구조

```
config/collectors.json          제조사별 감시 URL·간격·상태(구현/막힘/계획)
scripts/collect_candidates.py   실행기: 감시 → 신규만 수집 → 대기열 적재
scripts/collectors/base.py      공통: robots/간격/캐시 HTTP, 정규화, 중복 검사
scripts/collectors/manufacturers.py  제조사 어댑터 (goodsmile/apex/alter/medicos/furyu)
data/candidates.jsonl           검수 대기열 (pending_review만)
data/collector_state.json       이미 본 제품 URL (재수집 방지)
.github/workflows/collect-candidates.yml  매시간 스케줄
```

어댑터 인터페이스(`Adapter`): `discover()`가 공식 목록에서 제품 URL을 찾고,
`parse()`가 제품 페이지에서 제원을 추출한다. 공통 단계는 실행기가 맡는다.

1. **수집**: watch URL(공식 메인/목록) → 새 제품 URL만 제품 페이지 GET.
   이미 본 URL은 `collector_state.json`으로 건너뛰고, 대기열에 이미 있는
   후보는 `candidate_id`(제품 URL 해시)로 중복 적재를 막는다.
2. **정규화**: 제조사 표기를 DB 대표 표기로, 크기(mm)를 DB `scale` 관례로,
   종류(Nendoroid/figma/Scale 등)를 추정한다. 한국어 제품명/시리즈 변환,
   가격 통화(JPY/CNY/USD → 원화 기록가), 발매월→확정일 같은 판단이 필요한
   항목은 지어내지 않고 `extraction_warnings`로 검수자에게 넘긴다.
   원문 제원(가격+통화, 발매월, 스케일 비율, 소재, 원형사, © 표기)은
   후보의 `extracted`에 그대로 남는다.
3. **중복 검사**: 기존 2,750점과 1차 키(제조사+시리즈+제품명+크기),
   제품명 유사도 0.85 이상, 영문명 완전일치를 검사해
   `new / possible_duplicate / duplicate(기존 uid 명시)`를 붙인다.
4. **검수 대기열 적재**: `pending_review`로만 쌓는다. uid는 승인 시점에 부여.

사진: 제품 페이지 갤러리에서 **최대 6장**의 공식 이미지 URL을 기록한다
(목표 3장 이상, 3장 미만이면 경고). 각 사진에 `source_url`(이미지),
`page_url`(공식 제품 페이지), `attribution`(예: "출처: Good Smile Company
공식 제품 페이지 / © …"), `rights_status: unknown`,
`proposed_filename`(자동 생성 파일명)을 남긴다. **이미지 파일은 내려받지 않는다.**

### 요청 예절 (robots/약관/과부하 방지)

- 호스트마다 `robots.txt`를 먼저 확인한다. 금지 경로는 읽지 않고,
  `Crawl-delay`가 설정 간격보다 크면 그 값을 따른다(예: 타이토 20초).
  robots가 403이면 그 호스트는 막힌 것으로 보고 중단한다(우회 없음).
- User-Agent에 수집기 이름과 사이트 주소를 명시한다.
- 같은 호스트 요청 간격 기본 3초, 어댑터별 1회 실행 신규 상한
  (굿스마일 10, APEX/알터 각 6).
- 캐시: 목록 30분, 제품 페이지 7일(`.cache/collectors/`, Actions cache 재사용).
  정상 상태에서는 매시간 watch URL 5개 + robots 3개 + 신규 제품 페이지만 읽는다.
- 429/503은 `Retry-After`를 존중해 1회만 재시도하고, 그래도 막히면
  해당 어댑터만 실패로 기록한다. 로그인·프록시 회전·차단 우회는 하지 않는다.
- robots.txt가 없다고(굿스마일·알터는 404) 수집이 허락된 것은 아니다.
  각 사이트 이용약관 확인과 아래 저작권 정책 결정이 게시 전 전제다.

## 3. 검증 결과 (2026-12-15 실제 실행)

`python3 scripts/collect_candidates.py --adapter all --limit 5` 실행 결과,
세 제조사 모두 후보가 검수 대기열에 적재됐다(전부 `pending_review`,
기존 2,750점과 중복 검사 `new`, 사진 6장씩). 자동 게시 0건.

| 어댑터 | 발견 | 적재 | 예시 후보 | 추출된 제원 |
|---|---:|---:|---|---|
| goodsmile | 21 | 5 | Nendoroid 3225 Ibuki Mioda (GOODSMILE), figma Racing Miku 2026 ver. (Max Factory), Nendoroid 2957 Otoya Ittoki (Orange Rouge) | 시리즈, 스펙(소재/높이 mm), 가격 JPY, 제조사, © 표기, 사진 6장. 발매일은 영문 페이지에 없어 경고 |
| apex | 9 | 5 | SYMPHORIA (1/7, 310mm, 899 CNY, 2027-09), Chapayev「Melody of the White Cavalier」Ver. | 제품명, 원작, 스케일 비율/높이, 발매월, 가격+통화, 사진 6장 |
| alter | 7 | 5 | Phainon (붕괴: 스타레일, 1/7, 520mm, 47,080 JPY, 2028-06), Kasugano Sora | 작품명(일/영), 발매월, 가격, 사이즈, 소재(PVC&ABS), 원형사, © 표기, 사진 6장 |
| furyu | 40 | 8 | 久世しずか&雲母坂まりな 1/7(공식몰), ムチュートフィギュア キャンチョメ(프라이즈), nazoQ ぬーどるストッパー 桜ミク | 작품명/제품명/SKU/크기/소재/원형/채색/브랜드, 가격 JPY(공식몰), 발송·등장 월, 사진 최대 6장. 발매예정 티저 3건은 제원 미공개 경고 |

주의: 첫 실행들은 현재 목록에 올라 있는 제품부터 상한만큼씩 채우는
백필(backfill)이다. 목록이 소진된 뒤부터는 새로 올라온 제품만 후보가 된다.
알터 사진 순서는 페이지 갤러리 순서라 대표 컷이 첫 장이 아닐 수 있어
검수 시 3장을 고르는 단계가 필요하다.

### 막힌 곳과 대안

| 제조사 | 상태 | 확인 내용 | 대안 |
|---|---|---|---|
| Kotobukiya | 🚫 403 | `www.kotobukiya.co.jp/product/`, `en.kotobukiya.co.jp` 모두 robots.txt 포함 403 (2026-12-15) | 우회하지 않음. 공식 SNS/보도 발표 링크를 `candidate_intake.py`로 수동 입력, 또는 프레스/제휴 피드 문의 |
| TAITO | ⏳ 보류 | robots `Allow: /` + `Crawl-delay: 20`. `/prize` 목록 JS 템플릿, sitemap.xml에도 제품 URL 사실상 없음(템플릿 URL만, 2026-12-15 확인). 제품 상세(`/prize/<10자리ID>`)는 정적이나 이름+등장일 수준으로 제원·사진 빈약 | 내부 API 역추적 안 함. 공식 발표 링크 수동 입력(`candidate_intake.py`)으로 보류 |
| FuRyu | ✅ 구현 | 공식몰 `furyu-hm.com`(Shopify, robots Allow) 신착/발매예정 컬렉션 + 프라이즈 `furyuprize.com/schedule`(피규어 항목만). 공식몰 비피규어(Blu-ray 등)는 제목 키워드로 제외, 발매예정 티저 페이지는 제원 미공개 경고와 함께 후보화 | 2026-12-15 후보 8건 적재(전부 new). 기존 DB 후류 38점(Scale 31 + Noodle Stopper 7, 1.4%)이라 커버리지 영향은 작지만 NIKKE·미쿠 프라이즈/스케일 신작을 놓치지 않게 됨 |
| Medicos | ✅ 구현 | 공식 숍(medicos-e-shop.net)은 robots 포함 403이라 읽지 않음. 공식 사이트 GALLERY 제품 상세에서 제원·사진 수집, 가격/JAN은 검수 항목 | 2026-12-15 후보 6건 적재(전부 new, 사진 5~6장) |
| Hobby-sakura / SEGA / 반다이 | ⏳ 후순위 | 비중 낮음 | 비중·발표 빈도 보고 추가 |

기존 `collect_goodsmile_candidates.py` + `goodsmile-candidates.yml`(수동 URL 목록,
매일)은 이 파이프라인으로 대체할 수 있다. 수동 지정 URL 경로는
`config/goodsmile_watch.json` 방식으로 남겨 두거나, 링크 입력은
`candidate_intake.py`를 쓰면 된다.

## 4. "실시간"의 현실적 주기

- GitHub Actions `schedule` 최소 간격은 **5분**이지만, 부하 시 실행이
  지연되거나 누락될 수 있고, 스케줄은 기본 브랜치에서만 돌며,
  저장소 활동이 오래 없으면 비활성화될 수 있다. 초 단위 실시간은 불가능하다.
- 제조사 발표 패턴상 그럴 필요도 없다. 신제품 발표·예약 개시는 주로
  평일 낮(일본 시간)에 몰리고, 예약 기간은 수 주, 발매는 수개월 뒤다.
  **매시간 감시(`23 * * * *`)면 발표 후 최대 약 1시간 안에 후보가 대기열에
  들어온다.** 검수·게시까지의 시간은 검수 정책이 정한다.
- 요청량: 정상 상태에서 시간당 watch 5 + robots 3 + 신규 제품 수 건 수준이라
  제조사 서버에 부담이 되지 않는다. 더 줄이려면 3시간 주기로 바꿔도
  체감 차이는 거의 없다(워크플로 cron 한 줄 수정).
- 워크플로는 후보/상태 파일만 커밋하고 빌드·배포하지 않는다.
  승인된 후보가 시트에 반영된 뒤 기존 deploy 워크플로가 게시한다.

## 5. 검수 흐름

1. 수집기가 후보를 `pending_review`로 쌓는다(중복 판정·경고 포함).
2. 검수자가 후보별로 확인한다: 한국어 제품명/시리즈 변환, 가격(원화 기록가),
   발매 확정일, 사진 3장 선택과 출처 표기, 재판/재업 여부(possible_duplicate).
3. 승인 → 시트 DB에 한 행 추가(uid는 그 시점 최대값+1) → 기존 빌드/배포.
   반려/중복 → 후보 상태만 바꾸고 uid를 소비하지 않는다.
   반려된 제품 URL은 상태 파일에 남아 다시 후보로 올라오지 않는다.
4. 어댑터별 정확도가 쌓이기 전에는 조건부 자동 승인을 켜지 않는다.

## 6. 리스크: 저작권·출처 표기

- 공식 제품 사진·설명문의 권리는 제조사와 원작 권리자에게 있다.
  수집 단계에서는 URL과 출처만 기록하고 파일을 복제하지 않으므로
  리스크가 낮지만, **게시 단계에서 사진을 복사해 쓰는 순간 별도 판단이 필요하다.**
- 후보마다 `attribution`(출처 문구 + © 표기)과 `page_url`을 남겨 두어,
  게시 시 출처 표기를 그대로 붙이고, 삭제 요청이 오면 출처별로 일괄 조치할 수 있다.
- `rights_status`는 정책 결정 전까지 전부 `unknown`이다. 선택지는
  `docs/auto_registration.md`의 이미지 출처 정책(프레스킷만 / 공식 페이지+출처 표기 /
  쇼핑몰 제휴 / 직접 촬영) 중 하나로 확정해야 하며, 확정 전에는
  수집된 사진 URL을 사이트에 게시하지 않는다.
- 제원 사실 정보(제품명, 가격, 발매월 등) 자체는 사실 데이터지만,
  제품 설명문 전문 복사는 하지 않는다(후보에는 스펙 한 줄과 원문 제원만 기록).
- 사이트 개편으로 어댑터가 깨지면 빈 필드·경고가 늘어난 후보가 쌓일 수 있다.
  검수 대기열 구조라 잘못된 데이터가 바로 공개되지는 않으며,
  경고 비율이 급증하면 해당 어댑터를 `config/collectors.json`에서 끄고 고친다.
