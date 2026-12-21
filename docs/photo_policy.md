# 사진 출처 표기 정책

결정: 2026-12-15 사용자 승인 — 공식 제품 사진은 출처를 명시한 뒤 게시한다.
개정: 2026-12-21 사용자 승인 — 사진 비중을 줄이고 행사·정보를 강화한다.

## 0. 작은 썸네일 게시 규칙 (2026-12-21부터)

- 공식 피규어 사진은 항목당 식별용 작은 썸네일 1장만 게시한다. 최대 변 400px WebP가 상한이다.
- 로컬 사진은 `optimized_images/thumb/`의 대표 1장만 게시본에 넣는다. `optimized_images/full/`과 두 번째 이후 사진은 삭제하지 않고 저장소에 보존하되 게시본(`dist/images/full/` 등)에는 넣지 않는다.
- 외부 공식 사진은 원본 URL을 핫링크하지 않는다. `python3 build.py` 후 `python3 scripts/make_official_thumbnails.py`로 `optimized_images/thumb_external/uid-<uid>.webp` 또는 `candidate-<candidate_id>.webp`를 만들고 다시 빌드한다. 썸네일이 없으면 placeholder와 공식 페이지 링크만 보여준다.
- 상세 페이지에는 대표 썸네일만 작게 표시하고 클릭 확대·라이트박스·공식 갤러리를 두지 않는다. 큰 사진은 데이터에 공식 제품 페이지 URL이 있을 때만 “공식 페이지에서 크게 보기”로 연결한다. 없는 URL은 지어내지 않는다. 링크 전용 공식 페이지는 `data/official_links.json`에 따로 기록하며, 링크가 있어도 사진 게시 권한으로 해석하지 않는다.
- OG·구조화 데이터·검색 썸네일도 같은 작은 썸네일만 쓴다. 성인 항목은 OG에서 제외하고 블러·배지·자기선언 게이트·noindex를 유지한다.
- `rights_status=removed`(타이토 등)는 썸네일도 게시하지 않는다.
- 커뮤니티 사용자 이미지와 행사 안내 이미지는 이 규칙의 대상이 아니며 기존 표시·확대를 유지한다.
- 작게 게시해도 허락이 보장되는 것은 아니다. 출처 표기와 삭제 창구를 유지하고, 거절·삭제 요청이 오면 해당 제조사 사진을 내린다.
- 신규 등록·후보 수집 뒤에는 위 썸네일 생성 스크립트를 실행하고 생성 파일을 함께 push해야 한다. 빌드 테스트가 큰 사진 게시와 외부 원본 핫링크를 막는다.
구현: `build.py`의 `load_photo_credits()` / `apply_photo_credits()` / `photo_credit_html()`,
데이터: `data/photo_credits.json` (사이드카).

## 1. 표기 규칙

- 모든 상세 페이지(`figures/<uid>.html`) 갤러리 아래에 "사진 출처 · Photo Credit" 영역을 둔다.
- 기존 사진(사이드카에 항목 없음): `사진: <제조사> 공식 제품 사진`으로 표기한다.
  제조사 값이 비어 있으면 `사진: 제조사 공식 제품 사진`.
- 수집·보강으로 들어온 사진(사이드카에 항목 있음):
  - `attribution`이 있으면 그 문구를 그대로 쓴다 ("사진:" 접두가 없으면 빌드가 붙인다).
  - 없으면 `source_type`에 따라 `사진: <제조사> 공식 제품 사진 / 보도자료 사진 /
    판매처 제공 사진 / 제보 사진`으로 생성한다. 공식이 아닌 사진을 공식이라고 표기하지 않는다.
  - `page_url`(공식 제품 페이지)이 있으면 “공식 페이지에서 크게 보기” 링크를 건다. `source_url`(사진 원본)은 내부 기록용이며 게시 페이지에 직접 링크하지 않는다. `http(s)://`가 아닌 URL은 빌드가 버린다.
- 목록 썸네일·히어로 대표 사진은 상세 페이지 출처 표기를 정본으로 한다.
  히어로에는 `사진: <제조사> 공식 제품 사진` 한 줄을 함께 표시한다.
- 푸터에 권리 귀속과 삭제·수정 요청 창구를 상시 안내한다.

## 2. 데이터 필드와 스테이징 연결 지점

게시 출처의 정본은 `data/photo_credits.json`이다. 시트 열을 늘리지 않으므로
시트 스냅샷 재빌드에도 출처가 사라지지 않는다.

```json
{
  "version": 1,
  "credits": {
    "<uid>": {
      "manufacturer": "GOODSMILE",
      "source_type": "official_page",
      "rights_status": "official",
      "page_url": "https://www.goodsmile.com/en/product/...",
      "source_url": "https://.../photo.jpg",
      "attribution": "출처: Good Smile Company 공식 제품 페이지 / © ...",
      "images": {
        "<파일명.jpg>": {"source_url": "https://.../photo2.jpg", "rights_status": "official"}
      }
    }
  }
}
```

- 항목 단위 필드가 기본이고, `images.<파일명>`으로 장별 출처를 덮어쓸 수 있다.
- 연결 지점 (수집 쪽 코드는 이 문서 범위 밖, 승인 단계가 아래 변환을 맡는다):
  - 신규 후보: `data/candidates.jsonl` 각 후보의 `images[]`
    (`source_url`, `page_url`, `attribution`, `rights_status`, `source_type`,
    `proposed_filename`) → 승인·uid 확정 시 `credits["<uid>"]`로 옮긴다.
    장별 출처가 다르면 `proposed_filename` 기준 `images` 맵에 넣는다.
  - 기존 항목 보강: `scripts/enrich_official.py` 결과 레코드의 `images[]`
    (같은 필드 구성) → 해당 uid의 `credits` 항목으로 옮긴다.
    보강 표본(`data/enrichment_sample.json`)의 `photo_urls`/`source_url`/`photo_source`는
    옛 형식이라, 게시 전 위 필드명으로 변환해야 한다.
- 빌드 결과 `data/items.json`의 각 항목에도 해결된 `photo_credit`이 실려 나가므로,
  목록·외부 소비자가 같은 출처를 재사용할 수 있다.

## 3. 권리 상태 기록

`rights_status` 값:

| 값 | 의미 | 게시 |
| --- | --- | --- |
| `legacy_official` | 기존 보유 사진. 빌드가 기본값으로 부여 (사이드카에 직접 쓰지 않음) | 출처 표기 후 게시 |
| `official` | 제조사 공식 페이지/프레스킷 사진 | 출처 URL + 표기 후 게시 |
| `press` | 보도자료 사진 | 출처 URL + 표기 후 게시 |
| `licensed` | 허락·라이선스 확보 | 출처 URL + 표기 후 게시 |
| `user_submitted` | 제보 사진 (제보자 동의 확인 전제) | 출처 표기 후 게시 |
| `unknown` | 수집 단계 기본값. 권리 판단 전 | **게시 금지** |
| `removed` | 권리자 요청 등으로 내림 | 게시 중단 (아래 4절) |

- 수집 단계는 지금처럼 `rights_status: unknown`으로 URL만 기록하고 파일을 복제하지 않는다.
- 게시로 넘어가는 승인 단계에서 사람이 `official` 등으로 확정하고 출처 URL을 남긴다.
- 빌드는 사이드카 항목 중 게시 조건이 안 맞는 경우(미확정 권리 상태, 출처 URL 누락,
  없는 uid)를 `photo_credit_warnings`로 출력하고 검증 보고서에도 남긴다.
  경고가 있으면 게시 전에 해소한다. (기존 사진 기본 표기는 경고 대상이 아니다.)

## 4. 삭제 요청 처리

- 창구: 사이트 푸터와 상세 출처 영역의 제보 폼 링크 (`config/site_config.json`의
  `report_form_url`, 기존 공개 값). 요청 시 등록 번호(No.)를 함께 받는다.
- 처리 순서:
  1. 요청 접수 확인 후 해당 uid를 `data/photo_credits.json`에
     `{"rights_status": "removed"}`로 기록한다. 특정 장만이면
     `images.<파일명>.rights_status`를 `removed`로 둔다.
  2. 재빌드하면 그 사진이 상세·목록 썸네일(`available_images`)에서 빠지고,
     상세에는 "사진 미게시 / 제조사 정책에 따라 사진을 게시하지 않습니다" placeholder가 표기된다. (2026-12-20 타이토 32건 적용: 공식 약관이 개인 사이트 전재를 기본 거절)
  3. 재빌드 시 삭제 지정 사진 썸네일 파일도 게시본에서 빠진다.
     단, 다른 항목이 같은 파일을 참조하면 그 파일은 유지되므로,
     요청 범위가 파일 단위인지 항목 단위인지 확인한다.
  4. 같은 제조사·출처의 다른 사진도 요청 범위에 포함되는지 확인해 일괄 조치한다.
     출처 URL이 기록돼 있어 출처별 일괄 처리가 가능하다.
- 삭제 기록(`removed`)은 지우지 않고 남겨, 재수집 시 같은 사진이 되살아나지 않게 한다.

## 5. 수집 사진 게시 조건 (체크리스트)

1. 후보/보강 레코드에 사진 장마다 `source_url`과 `page_url`이 있다.
2. `attribution`(출처 문구, 가능하면 © 표기)이 있다.
3. 검수에서 `rights_status`가 `official`/`press`/`licensed`/`user_submitted` 중 하나로 확정됐다.
4. 승인 시 위 값이 `data/photo_credits.json`의 해당 uid로 옮겨졌다.
5. 재빌드 출력의 `photo_credit_warnings`가 비어 있다.
6. 상세 페이지에서 출처 표기와 링크가 실제로 보이는지 확인했다.

## 사진 순서 규칙 (2026-12-16 확정)

- 1번 사진(목록 썸네일·상세 메인)은 반드시 **본체 전신 사진**이어야 한다.
- 받침대/스탠드 부품, 박스, 부품 나열, 설명서·도면, 특전(키링·배지·아크릴 스탠드·일러스트 카드) 사진은 뒤로 보낸다.
- 수집 어댑터는 URL 키워드(stand/base/box/parts/manual/bonus 등)로 의심 사진을 뒤로 보내고, 검수 경고에 순서 확인을 남긴다. 최종 확인은 검수자가 눈으로 한다.
- 기존 항목 교정은 `data/photo_order_overrides.json`에 uid별 순서를 기록하면 빌드가 적용한다. 시트 원본도 같은 순서로 맞춘다.
- 2026-12-16 전수 탐지: 메인 사진이 형제 사진보다 현저히 옅은 항목 79건을 추려 27건을 눈으로 확인, 11건(uid 604, 816, 2659, 2676, 2691, 2705, 2722, 2725, 2726, 2732, 2745)을 교정했다. 의심 목록은 `data/photo_order_suspects_2026-12-16.json`.
