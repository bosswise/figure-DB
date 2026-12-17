# 샐러맨더 PWA · 플레이스토어(TWA) 등록 준비

준비일: 2026-12-17. 사용자는 플레이 개발자 계정을 이미 보유.

## 1. PWA (완료, 라이브 반영 대상)

- `static/manifest.webmanifest` — 이름 샐러맨더, standalone, 시작 주소 `.`(=/figure-DB/),
  테마 #1B1710, 배경 #F3EFE6, 바로가기(신제품·갈래보기·커뮤니티)
- `static/sw.js` — 서비스워커. 페이지 네트워크 우선+캐시 폴백, 정적 자산
  stale-while-revalidate, 사진 캐시 우선(상한 300장), 다른 출처·비GET 요청은 통과
- `static/offline.html` — 오프라인 안내 페이지
- `assets/icons/` — 텍스트 로고 아이콘(마스코트 금지). 192/512/maskable-512/
  apple-touch(180)/favicon(64). 생성 스크립트 `scripts/make_icons.py`
- `assets/pwa.js` — 서비스워커 등록 + 설치 배너(닫으면 14일 숨김, iOS 수동 안내)
- `app.html` — 앱 설치 안내 페이지(푸터 링크, sitemap 포함)
- 전 페이지 head에 manifest·theme-color·아이콘 연결(build.py `pwa_head`)

manifest의 start_url/scope는 상대 경로(`.`)라 커스텀 도메인 루트에서도 그대로 동작한다.

## 2. 플레이스토어 방식: TWA

TWA(Trusted Web Activity)는 사이트를 전체 화면으로 여는 얇은 안드로이드 앱이다.
콘텐츠는 웹사이트 그대로라, 사이트를 업데이트하면 앱도 자동으로 최신이 된다.
패키지(.aab) 생성 방법은 두 가지:

- **PWABuilder(권장, 설치 없음)**: pwabuilder.com에서
  `https://salamanderfigure.co.kr/` 입력 → Android 패키지 다운로드.
  .aab, assetlinks.json, 서명 키스토어가 함께 나온다.
- **Bubblewrap(CLI)**: Node 필요. 준비된 `playstore/twa-manifest.json` 사용.
  `bubblewrap build`가 .aab와 서명 키를 만든다.

패키지 이름(제안, 한 번 정하면 변경 불가): `io.github.bosswise.salamander`

서명 키스토어와 비밀번호는 사용자가 보관한다. 잃어버리면 앱 업데이트를 못 올린다.
비밀번호를 채팅에 보내지 말 것.

## 3. Digital Asset Links (주소창 제거에 필수)

파일 위치는 반드시 새 도메인 루트다 (2026-12-17 도메인 연결 후):

```
https://salamanderfigure.co.kr/.well-known/assetlinks.json
```

figure-DB 저장소의 `static/.well-known/assetlinks.json`에 넣으면 빌드가
dist 루트로 복사한다 (build.py 정적 폴더 복사). 지문 수령 후 Muse가 올린다.
템플릿: `playstore/assetlinks.template.json`. 앱은 새 도메인 기준으로 재포장 필요
(twa-manifest.json은 새 도메인으로 갱신됨, 패키지·서명 키 동일).

지문은 두 개를 함께 넣는다:

1. 업로드 키 SHA-256 (PWABuilder/Bubblewrap이 만든 키)
2. **플레이 앱 서명 키 SHA-256** — 플레이 콘솔 → 설정 → 앱 무결성(App integrity)
   → 앱 서명에서 복사. 구글이 앱을 다시 서명하므로 이게 빠지면 주소창이 뜬다.

## 4. 등록 순서 (사용자 계정 작업)

1. PWABuilder에서 Android 패키지(.aab) 다운로드, 키스토어 안전하게 보관
2. 플레이 콘솔에서 앱 만들기: 이름 `샐러맨더 — 피규어 아카이브`, 기본 언어 한국어,
   앱/무료 선택
3. 스토어 등록정보: `playstore/listing.md` 문구 복사, 아이콘·피처 그래픽·
   스크린샷 4장 업로드(playstore/ 폴더)
4. 앱 콘텐츠 설문:
   - 개인정보처리방침: https://salamanderfigure.co.kr/privacy.html
   - 광고 포함: 아니요 (현재 자체 배너만. AdSense 붙이면 갱신)
   - 콘텐츠 등급 설문: 사용자 생성 콘텐츠(게시판·댓글) 있음, 신고·차단 있음으로 답함
   - 타겟층: 만 13세 이상 (아동 대상 아님)
   - 데이터 보안: 회원가입 시 이메일·닉네임 수집, 게시글·댓글·제보 등 사용자 콘텐츠,
     보유·위시리스트 기록. 전송 중 암호화 예, 삭제 요청 가능으로 답함
   - 계정 삭제 URL: https://salamanderfigure.co.kr/delete-account.html
     (로그인 없이 가입 이메일로 요청 가능, feedback의 account_delete 유형으로 접수)
5. .aab 업로드 (내부 테스트 → 비공개 테스트 → 프로덕션 순 권장)
6. 앱 서명 키 지문을 Muse에게 전달 → assetlinks.json을 루트 저장소에 업로드
   (지문은 비밀이 아니므로 채팅으로 보내도 됨. 키스토어 비밀번호는 금지)
7. 실기기에서 설치해 주소창 없이 열리는지 확인

## 5. 비공개 테스트 요건 확인

2023-11-13 이후 만든 개인 개발자 계정은 프로덕션 공개 전에 비공개 테스트에서
테스터 12명 이상이 14일 연속 참여해야 한다. 계정이 그 이전에 만들어졌거나
조직 계정이면 해당 없다. 플레이 콘솔 대시보드에서 프로덕션 메뉴가 잠겨 있는지로
확인할 수 있다. 해당되면 지인 15명쯤(중도 이탈 대비)을 모아 14일을 채운 뒤
프로덕션 액세스를 신청한다.

## 6. 심사 리스크 메모

- 최소 기능 정책: 단순 웹사이트 래퍼로 보이면 거절될 수 있다. 샐러맨더는
  오프라인 열람, 회원 컬렉션, 커뮤니티, 제보 등 앱다운 기능이 있어 설명문에
  이를 명시했다.
- 피규어 사진: 스토어 스크린샷은 노출이 적은 넨도로이드 중심으로 구성했다.
  성인 항목은 현재 0건이고, 앞으로 등록돼도 블러+자기 선언 게이트가 적용된다
  (docs/adult_policy.md).
- 사진 권리: 제조사 공식 사진 출처 표기 중. 권리자 요청 시 삭제 경로 안내 중.
