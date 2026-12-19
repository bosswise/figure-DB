# 시트 id 고정값화 + 제휴링크 전환 실행 절차 (승인 후 실행)

운영 시트(FIGURE-DB, DB 탭)를 수정하는 작업이다. **사용자 승인 전에는 실행하지 않는다.**
2026-12-15 읽기 전용 확인 기준 현황:

- DB 탭 데이터 2,750행(시트 행 2~2751), A열 값 1~2750 연속, 빈칸·중복 없음.
- A2에만 `=ARRAYFORMULA(IF(B2:B="","",ROW(B2:B)-1))` 수식이 있고 나머지는 그 결과값이다.
  즉 지금은 행을 삽입/삭제/정렬하면 모든 id가 밀린다.
- T열(제휴링크)은 행마다 `="https://figure-museum.co.kr/?id=" & (ROW() - 1)` 수식이다.
  만료된 도메인 + 옛 `?id=` 형식 + 행 번호 기반이라 셋 다 바꿔야 한다.
- Google Sheets 커넥터 연결 상태 `connected`. 아래 절차는 커넥터
  (`/opt/hatch/bin/hatch_gws_cli sheets ...`)로 전부 실행 가능하다.

## 목표 상태

- A2:A2751 = 고정 숫자 1~2750 (수식 없음). 이후 행을 옮겨도 id가 따라간다.
  삭제된 uid는 재사용하지 않는다. 새 행은 `MAX(A:A)+1`을 사람이/검수 절차가 넣는다.
- T2:T2751 = `="https://bosswise.github.io/figure-DB/figures/"&A2&".html"` 형식 수식
  (행마다 자기 A값을 참조). 도메인을 나중에 사면 이 수식의 앞부분만 일괄 교체한다.
- 다른 열(B~S, U~V)과 사용설명서 탭은 건드리지 않는다.

## 실행 전 체크리스트

1. [ ] 사용자 승인 (이 문서의 A열/T열 변경 범위 명시)
2. [ ] 백업: Drive에서 FIGURE-DB 사본 만들기 (파일 > 사본 만들기,
       이름 예: `FIGURE-DB 백업 2026-12-15 id고정 전`). 사본이 생겼는지 확인.
3. [ ] 변경 전 스냅샷 저장: A2:A2751 값과 T2:T2751 수식을 읽어
       `data/sheet_before_id_freeze.json`으로 보관 (아래 검증 해시 포함).
4. [ ] 동시 편집 중단: 실행 중 사용자가 시트를 편집하지 않기로 합의.
5. [ ] 사전 대조: A값이 1~2750 연속인지, 데이터 마지막 행이 2751인지 재확인.
       다르면 중단하고 범위를 다시 계산한다.

## 실행 (커넥터)

스프레드시트 ID는 FIGURE-DB의 ID를 쓴다(문서에 적지 않음, 실행 시 확인).

1. A열 고정값 쓰기 — `values update`, 범위 `DB!A2:A2751`,
   `valueInputOption=RAW`, 값 `[[1],[2],...,[2750]]`.
   한 번에 2,750행이면 요청 본문이 크므로 500행씩 6회로 나눠 쓴다
   (A2:A501, A502:A1001, ...). 각 응답의 `updatedCells`가 500인지 확인.
2. T열 수식 쓰기 — `values update`, 범위 `DB!T2:T2751`,
   `valueInputOption=USER_ENTERED`,
   값은 행마다 `="https://bosswise.github.io/figure-DB/figures/"&A<행>&".html"`.
   마찬가지로 500행씩 나눠 쓰고 `updatedCells` 확인.
3. 중간에 실패하면: 이미 쓴 구간은 그대로 두고(값 자체는 목표와 동일하므로
   부분 적용 상태도 데이터가 깨지지 않는다), 실패 구간부터 재실행한다.
   A열만 바뀌고 T열이 옛 수식인 상태가 길어지면 제휴링크가 행 번호 기준이라
   같은 작업 세션 안에서 T열까지 마친다.

명령 형태(예시, ID는 실행 시 대입):

```bash
/opt/hatch/bin/hatch_gws_cli sheets spreadsheets values update \
  --params '{"spreadsheetId":"<ID>","range":"DB!A2:A501","valueInputOption":"RAW"}' \
  --json '{"values":[[1],[2],...,[500]]}'
/opt/hatch/bin/hatch_gws_cli sheets spreadsheets values update \
  --params '{"spreadsheetId":"<ID>","range":"DB!T2:T501","valueInputOption":"USER_ENTERED"}' \
  --json '{"values":[["=\"https://bosswise.github.io/figure-DB/figures/\"&A2&\".html\""], ...]}'
```

## 변경 후 검증 (전부 통과해야 완료)

1. A열 수식 제거 확인: `DB!A1:A2751`을 `valueRenderOption=FORMULA`로 읽어
   `=`로 시작하는 셀이 0개인지 확인.
2. A열 값 대조: `DB!A2:A2751` 값이 변경 전 스냅샷과 동일하고 1~2750 연속,
   중복 0, 빈칸 0. 해시(값들을 줄바꿈으로 이은 SHA-256 앞 16자)가
   변경 전 `a33095f40c84f405`(2026-12-15 기준)와 같은지 확인.
   단, 실행 시점에 행이 늘었으면 해시는 그 시점 스냅샷 기준으로 다시 계산한다.
3. T열 전수 확인: `DB!T2:T2751` 값이 행마다
   `https://bosswise.github.io/figure-DB/figures/<그 행 A값>.html`와 일치하는지
   스크립트로 전수 대조(표본 아님). FORMULA 렌더로 수식이 A열 참조인지도 확인.
4. 표본 눈 확인: uid 1401(시로) 행의 T값이 `.../figures/1401.html`,
   마지막 행(uid 2750 럭스)이 `.../figures/2750.html`인지 확인.
5. 빌드 연동: 게시 CSV를 받아 `python3 build.py --csv <파일>` 실행,
   uid 중복/누락 검증 통과와 상세 2,750개 생성을 확인.
6. 다른 열 무변경 확인: B~S, U~V 표본 행(첫/중간/마지막)이 변경 전과 같은지 대조.

## 롤백

- 백업 사본이 있으므로 최악의 경우 사본으로 되돌릴 수 있다.
- 부분 롤백: A2에 원래 ARRAYFORMULA를, T열에 원래 수식을 다시 쓰면
  이전 상태로 돌아간다(단, 그 사이 행 삽입이 있었다면 id가 다시 밀린다).

## 이후 운영 규칙

- 새 피규어 행 추가 시 A열에 `기존 최대 uid + 1`을 넣는다. 빈칸으로 두면
  빌드 검증에서 걸린다(uid 누락 시 배포 중단).
- 행 삭제 시 그 uid는 영구 결번. 정렬해도 id는 행을 따라가므로 안전하다.
- 검수 대기열 후보 승인 시 uid 부여도 이 규칙(MAX+1)을 따른다.
- 항목 삭제(2026-12-20 비피규어 118건): 시트 행은 지우지 않고 값만 비워
  uid+1행 위치를 보존하고, `data/deleted_uids.json`에 삭제 uid를 기록한다.
  빌드는 이 목록을 항상 제외하고, 새 uid 부여 시 삭제분까지 포함해 최대값을
  잡으므로 삭제 uid는 재사용되지 않는다. 옛 주소 매핑
  (`data/legacy_id_map.json`)도 동결본으로 유지해 삭제 후에도 다른 피규어를
  열지 않는다.
