# 샐러맨더 — 피규어 아카이브

스프레드시트에 정보를 저장하고 GitHub에 코드와 사진을 넣던 기존 구조를,
규모가 커져도 운영이 가벼워지도록 다시 설계한 것이다.
시트 id 고정값화와 제휴링크 전환은 2026-12-15 완료. 저장소 교체 적용 절차는
`docs/apply_guide.md` 참고.

결정 사항:
- 호스팅은 **무료 GitHub Pages 유지** (Vercel 안 씀)
- 도메인 `figure-museum.co.kr`은 1년 계약을 이번에 끊어 **의도적으로 만료**된
  상태다. 살아 있는 검색 유입이 없어 상세 경로 전환 비용이 사실상 없다.
  같은 도메인 재등록 / 새 도메인 / GitHub 주소만 사용 중 무엇으로 갈지는 미정이다.
- 상세 경로는 **`/figures/<uid>.html`** 로 전환했다.
  옛 `items/N.html`(0~2749)은 uid N+1의 `/figures/` 주소로 리다이렉트하고,
  옛 `?id=N` 공유 링크도 변환표로 uid 상세로 보낸다.

## 무엇이 바뀌나

| | 기존 | 재구축 |
|---|---|---|
| 번호 | 시트 id / 상세 파일 / 사이트 주소가 서로 다름 (상세 52%가 다른 제품) | 시트 A열 값을 고정 uid로 삼아 전부 통일 |
| 데이터 | 브라우저가 매번 시트 CSV를 fetch | 빌드할 때 데이터 JSON으로 굳힘 |
| 상세 페이지 | 리다이렉트 껍데기 2,711개 + 카드형 39개 | `/figures/<uid>.html` 실제 콘텐츠 페이지 2,750개 전부 |
| 운영 | 시트 입력 → 사진 업로드 → 스크립트 수동 실행 → 2,750개 커밋 | 시트에 한 행 추가 + 사진 업로드 → 자동 빌드·배포 |
| 이미지 | 원본 JPG 7,909장 1.23GB가 저장소 안 | 썸네일(400px WebP)·상세용(1200px WebP)만 게시, 원본은 Drive 아카이브 |
| 가짜 기능 | 방명록·추천·실시간 시세가 localStorage/수동값 | 제거하고 기록가라고 정직하게 표시 |

## GitHub Pages 제약과 게시본 용량

- 게시 사이트 최대 **1GB**, 대역폭 월 100GB 소프트 제한.
  커스텀 Actions 워크플로로 배포하면 시간당 빌드 제한은 없다.
- 게시본(`dist/`)에는 최적화 WebP(썸네일+상세)만 들어간다.
  전체 변환 실측치는 `optimized_images/report.json`과 테스트 출력 참고.
  원본 JPG 1.23GB는 저장소에도 게시본에도 넣지 않는다.
- 배포 워크플로는 게시본이 1GB 이상이면 배포를 중단한다.

### 원본 사진 보관과 새 사진 흐름

- **원본 보관 위치: Google Drive 아카이브** (기존 공유 폴더의 zip이 원본 백업).
  원본은 지우지 않는다. 저장소에는 최적화 WebP만 커밋한다.
- 새 사진 추가 흐름:
  1. 원본 사진을 Drive 아카이브에 올린다 (파일명은 시트 `image` 열 값과 동일).
  2. 변환 스크립트로 썸네일·상세 WebP를 만든다:
     `python3 scripts/optimize_images.py --all --jobs 4 --out optimized_images`
     이미 변환된 파일은 건너뛰므로 중간에 멈춰도 같은 명령으로 재개된다.
  3. `optimized_images/` 변경만 커밋하면 자동 빌드·배포된다.
- 시트가 참조하지만 파일이 없는 이미지 27개는 상세에서 "이미지 준비 중"으로
  표시하고, 파일은 있는데 시트에 없는 이미지 129개(마스코트 포함)는
  변환은 해 두되 게시본에는 포함되므로, 정리할지는 별도 결정이다.
  내용 중복 이미지는 파일명이 각각 참조될 수 있어 변환본을 그대로 유지한다.

## 운영 방법 (적용 후 목표)

1. 시트 DB 탭 맨 아래에 한 행을 추가한다.
   - `id` 열에는 **다음 번호**를 적는다. 삭제한 번호는 다시 쓰지 않는다.
   - 행을 중간에 끼워 넣거나 정렬하지 않는다.
2. 사진을 위 흐름대로 올린다. 파일명은 시트 `image` 열 값과 같아야 하고,
   여러 장은 쉼표로 구분한다. 확장자는 적지 않는다.
3. 끝. GitHub Actions가 시트를 읽어 검증 → 빌드 → GitHub Pages 배포한다.
   uid 중복 같은 치명적 문제가 있으면 배포하지 않고 실패로 알린다.

## 도메인과 canonical

- canonical/sitemap/OG 주소의 기준은 `config/site_config.json`의
  `canonical_base` **하나**다. 2026-12-15 결정: 돈 쓰는 게 불확실하므로
  우선 GitHub 주소 `https://bosswise.github.io/figure-DB`로 시작한다.
- 나중에 도메인을 사면 이 값 하나만 새 도메인으로 바꾸고 다시 빌드하면
  canonical/sitemap/OG가 전부 따라간다. 그때 같이 할 것: GitHub Pages
  커스텀 도메인 설정, 검색 콘솔에 새 도메인 등록과 sitemap 제출,
  AdSense 사이트 추가, 시트 제휴링크 주소 변경.

## 로컬에서 빌드·확인하기

```bash
cd rebuild
python3 build.py                 # data/sheet_snapshot_raw.json 기준 빌드
python3 scripts/optimize_images.py --all --jobs 4 --out optimized_images
python3 scripts/make_preview.py  # preview.html 샘플 생성
python3 scripts/test_build.py    # 검증 테스트 (게시본 1GB 이하 포함)
python3 -m http.server 8000 --directory dist
# 브라우저: http://localhost:8000/  (미리보기는 preview.html 파일 직접 열기)
```

산출물:
- `dist/` — 게시본 (index, figures/<uid>.html 2,750개, items/ 리다이렉트 2,750개,
  images/thumb·full WebP, sitemap.xml 2,751 URL, robots.txt)
- `preview.html` — 목록/상세(시로·이미지 없음)/굿스마일 검수 카드 샘플
- `data/items.json` — uid 고정 스냅샷
- `data/validation_report.md/.json` — 데이터 품질 검증 결과
- `data/normalization_suggestions.json` — 표기 정규화 **제안** (자동 적용 안 함)
- `data/legacy_id_map.json`, `dist/redirects.json` — 옛 주소 변환표
- `optimized_images/` — 썸네일·상세 WebP 전체 변환본과 `report.json`

## 자동화 워크플로

- `.github/workflows/deploy.yml` — 시트 읽기(시크릿 `SHEET_CSV_URL`,
  없으면 스냅샷) → 검증 게이트 → 빌드 → 게시본 1GB 확인 → GitHub Pages 배포.
  수동 실행, 매일 03:00 KST, 관련 파일 push 시 실행.
- `.github/workflows/collect-candidates.yml` — 매시간 23분에 제조사 공식
  페이지(굿스마일/APEX/알터/Medicos/후류)를 감시해 후보를 **검수 대기열
  (`data/candidates.jsonl`, `pending_review`)에만** 쌓는다. 자동 게시는
  하지 않는다. 승인된 후보만 사람이 시트에 반영한다.
  (옛 `goodsmile-candidates.yml` 매일 수집은 이 워크플로로 대체돼 저장소에
  넣지 않았다. 수동 스크립트 `scripts/collect_goodsmile_candidates.py`와
  감시 목록 `config/goodsmile_watch.json`은 그대로 쓸 수 있다.)
- 실제 적용 전에 시트 공개 범위, 시크릿, Pages 설정을 확인해야 한다.

## 최종 목표: 자동 등록

실시간으로 나온 피규어가 제원과 사진까지 자동으로 등록되는 것이 최종 목표다.
테스트 범위는 굿스마일만 소량으로 좁혔고, 표본 후보 2건
(넨도로이드 3221 카가미네린 NT, 3222 카가미네렌 NT)이 검수 대기 상태다.
공식 페이지 수집기는 제원·가격·이미지 URL을 추출해 중복 검사까지 하지만,
한국어 변환·가격 환산·발매일·사진 출처는 검수 항목으로 남긴다.
자세한 설계는 `docs/auto_registration.md` 참고.

## 실제 적용 단계

1. **시트 id 고정값화** — 완료(2026-12-15). A열 고정값 1~2750.
2. **GitHub 접근** — 저장소에 새 빌드·최적화 이미지·워크플로를 넣는다.
   기존 사진 1.23GB를 저장소에서 빼는 방법(히스토리 정리 여부) 결정 필요.
3. **도메인** — 우선 GitHub 주소로 시작(2026-12-15 결정). 나중에 도메인을
   사면 `canonical_base` 하나만 바꾸고 위 도메인 절 체크리스트를 따른다.
4. **제휴링크 수식 변경** — 완료(2026-12-15). 시트 T열이 새 상세 주소를 가리킨다.
5. **표기 정규화 승인** — 제안 목록 중 적용할 매핑을 고른다.
6. **가격 수집 재개 여부** — 재개하면 시트 밖 배치로 빼는 것을 권장한다.
