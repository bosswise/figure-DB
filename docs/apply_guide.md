# 피규어 박물관 저장소 교체 적용 안내

재구축본(`figure-museum-repo-replacement.zip`, 2026-12-16 제작)을 기존 GitHub
저장소 `bosswise/figure-DB`에 적용하는 절차다. 저장소 주소와 사이트 주소
(`https://bosswise.github.io/figure-DB/`)는 그대로 유지하고, 저장소 내용과
히스토리만 새것으로 교체한다(고아 브랜치 + force-push 방식, 승인 완료).

현재 상태(적용 전제):

- 시트 A열 고정 uid 1~2750, T열 제휴링크 새 주소 교체 **완료**.
- zip 내용: V&A 테마 디자인, 사진 출처 정책, 제조사 수집 어댑터
  (굿스마일/APEX/알터/Medicos/후류), 검수 대기열 후보 62건
  (`pending_review`, 자동 게시 없음), 최적화 WebP 7,909장 × 2(썸네일/상세),
  회원 시스템(Supabase 연동: 로그인/회원가입, 보유·위시, 마이페이지,
  개인정보처리방침·이용약관, `supabase/schema.sql`),
  커뮤니티 2차(평점·댓글·게시판·신고·차단, `supabase/schema2.sql` —
  대시보드에서 한 번 실행 필요), 광고 자리·SEO·신제품 페이지(`new.html`),
  도감 보강 확정 1,211건(`data/enrichment_approved.json`, 상세 페이지
  공식 제원·사진 갤러리 반영)과 보강 스테이징 데이터(누적 2,388건).
  발매일 교정 1,738건은 시트에 반영 완료.
- zip 파일 수 **15,924개**, 크기 약 491MB. 원본 JPG·`CNAME`·`dist`는 없다.
- 호스팅은 무료 GitHub Pages, canonical은 `bosswise.github.io/figure-DB`.
  `ads.txt`와 구글 검증 파일은 포함돼 있다.

> **시작 전 꼭 확인할 것**
>
> - 원본 백업인 Google Drive의 zip 파일이 실제로 열리는지 먼저 확인한다.
>   문제가 생기면 이 백업으로 되돌린다(맨 아래 "되돌리는 법" 참고).
> - 원본 사진(JPG)은 zip에 없다. 최적화 WebP만 들어 있고, 원본은 Drive
>   아카이브에 그대로 보관한다.
> - 전체 순서: 백업 확인 → 시크릿·Pages 설정 → clone → 고아 브랜치에
>   새 파일 커밋 → force-push → 배포 확인. push 용량이 약 500MB라
>   네트워크에 따라 수 분 이상 걸릴 수 있다.

---

## 0. 사전 준비

### 0-1. git 설치 확인

터미널(macOS: 터미널 앱 / Windows: PowerShell 또는 Git Bash)을 열고 실행한다.

```bash
git --version
```

버전이 출력되면 준비 완료다. 명령을 찾을 수 없다고 나오면
<https://git-scm.com/downloads> 에서 설치한 뒤 터미널을 새로 연다.
Windows는 설치 시 기본 옵션 그대로 진행하면 된다.

Windows에서는 한글·긴 파일명이 많아 아래 설정도 해 둔다(한 번만).

```powershell
git config --global core.longpaths true
```

### 0-2. 교체 zip 준비

`figure-museum-repo-replacement.zip` 파일을 PC에 내려받아 둔다.
아래 예시는 다운로드 폴더에 있다고 가정한다. 다른 곳에 뒀다면 경로만 바꾼다.
파일 크기가 약 491MB인지 확인한다(중간에 끊긴 파일이면 다시 받는다).

### 0-3. 작업 폴더 만들기

Windows는 경로가 짧은 곳에서 작업하는 편이 안전하다.

```powershell
mkdir C:\figure-work
cd C:\figure-work
```

macOS는 홈 폴더 아래 아무 곳이나 괜찮다.

```bash
mkdir -p ~/figure-work
cd ~/figure-work
```

---

## 1. 시트 게시 CSV 주소 얻기 + 시크릿 등록 (push 전에 먼저)

배포 워크플로는 시트를 읽어 빌드한다. 시트 게시 CSV 주소는 코드에 적지 않고
저장소 시크릿 `SHEET_CSV_URL`에 넣는다.

### 1-1. 게시 CSV 주소 얻기

1. 브라우저에서 운영 스프레드시트(FIGURE-DB)를 연다.
2. 메뉴 **파일 → 공유 → 웹에 게시** 를 클릭한다.
3. 게시 범위에서 **DB 탭**(전체 문서가 아님)을 고르고, 형식을
   **쉼표로 구분된 값(.csv)** 으로 고른 뒤 **게시**를 클릭한다.
   - 이미 게시돼 있으면 같은 화면에서 링크를 다시 복사할 수 있다.
     기존에 쓰던 게시 주소가 DB 탭 CSV가 맞으면 그걸 그대로 써도 된다.
4. 나온 주소를 복사한다. 대략
   `https://docs.google.com/spreadsheets/d/e/.../pub?gid=...&single=true&output=csv`
   모양이다.
5. 확인: 복사한 주소를 브라우저 새 탭에 붙여넣어 연다. CSV 텍스트가
   보이고 첫 줄이 `id,manufacturer,series,character,...` 로 시작하면 맞다.
   로그인 화면이나 시트 화면이 뜨면 잘못 복사한 것이다.

> 주의: "웹에 게시"한 탭은 주소를 아는 누구나 읽을 수 있다. 기존 사이트도
> 이 방식으로 운영해 왔지만, 주소 자체는 비밀처럼 취급한다. 코드·문서·
> 채팅에 적지 말고 아래 시크릿에만 넣는다.

### 1-2. 시크릿 등록

1. 브라우저에서 `https://github.com/bosswise/figure-DB` 로 이동한다.
2. 상단 **Settings** 탭 → 왼쪽 메뉴 **Secrets and variables → Actions**.
3. **New repository secret** 버튼을 클릭한다.
4. **Name** 칸에 정확히 `SHEET_CSV_URL` 을 입력한다.
5. **Secret** 칸에 1-1에서 복사한 게시 CSV 주소를 붙여넣는다.
6. **Add secret** 버튼을 클릭한다. 목록에 `SHEET_CSV_URL`이 보이면 완료다.
   (값은 다시 볼 수 없게 가려지는 게 정상이다.)

> 시크릿이 없어도 배포 자체는 된다. 그 경우 저장소에 들어 있는 스냅샷
> (`data/sheet_snapshot_raw.json`, 2026-12-15 기준)으로 빌드하므로 시트의
> 최신 수정이 반영되지 않는다. 그래서 push 전에 등록해 두는 것이 좋다.

---

## 2. GitHub Pages 소스를 Actions로 변경 (push 직전)

기존에는 저장소 파일을 그대로 게시하는 방식이었지만, 재구축본은
GitHub Actions가 빌드한 결과물(`dist/`)을 게시한다. 설정을 바꿔야 한다.

1. 저장소 페이지에서 **Settings** 탭 → 왼쪽 메뉴 **Pages**.
2. **Build and deployment** 항목의 **Source** 드롭다운을 클릭한다.
3. **GitHub Actions** 를 선택한다. (기존 값은 보통 "Deploy from a branch")
4. 별도 저장 버튼은 없다. 선택하면 바로 적용된다.
5. 커스텀 도메인 칸이 비어 있는지 확인한다. 도메인은 만료 상태이므로
   아무것도 입력하지 않는다. (저장소에 `CNAME` 파일도 넣지 않았다.)

> 이 설정을 바꾼 뒤 새 배포가 끝나기 전까지는 기존 사이트가 그대로 보인다.
> 다음 단계의 push가 끝나면 자동으로 새 사이트가 배포된다.
> 혹시 push를 먼저 했다면 배포 워크플로 첫 실행이 실패할 수 있는데,
> 이 설정을 마친 뒤 8단계처럼 워크플로를 다시 실행하면 된다.

---

## 3. 기존 저장소 clone

작업 폴더(0-3)에서 실행한다.

```bash
git clone https://github.com/bosswise/figure-DB.git
cd figure-DB
git status
```

- clone이 끝나면 `figure-DB` 폴더가 생긴다. 기존 저장소가 커서 시간이
  걸릴 수 있다.
- `git status`에서 "nothing to commit, working tree clean"이 나오면 정상이다.
- 로그인 창이 뜨면 GitHub 계정으로 로그인한다.
  (Windows는 Git Credential Manager 창이 뜰 수 있다.)

> clone한 폴더는 작업용이다. 원본 백업은 Drive zip이므로, 이 폴더를
> 잘못 건드려도 백업이 사라지지는 않는다. 그래도 clone 직후 폴더를
> 통째로 복사해 두면 되돌리기가 더 쉬워진다. (선택)

---

## 4. 고아 브랜치 생성과 기존 파일 제거

히스토리가 없는 새 브랜치를 만들어, 옛 커밋 기록(원본 JPG 포함)을
저장소에서 떼어내는 단계다. `figure-DB` 폴더 안에서 실행한다.

```bash
git checkout --orphan replacement
git rm -rf .
git status
```

- `git checkout --orphan replacement` : 부모 커밋이 없는 새 브랜치로 이동.
  이 시점에는 파일이 그대로 남아 있다.
- `git rm -rf .` : 기존 파일을 전부 제거한다. `.git` 폴더(저장소 정보)는
  지워지지 않으니 걱정하지 않아도 된다.
- `git status`에서 삭제된 파일 목록이 길게 나오면 정상이다.

> ⚠️ **주의**: `git rm -rf .` 는 반드시 clone한 `figure-DB` 폴더 안에서만
> 실행한다. 실행 전에 터미널 경로가 `figure-DB`로 끝나는지 확인한다
> (`pwd` 명령으로 현재 경로를 볼 수 있다).

---

## 5. 교체 zip 내용 복사

zip을 **다른 폴더에 먼저 풀고**, 그 내용물을 `figure-DB` 폴더로 복사한다.
zip 안에 최상위 폴더 없이 파일이 바로 들어 있으므로, 풀린 내용 전체가
저장소 루트가 된다. 숨김 폴더인 `.github`도 반드시 함께 복사해야 한다.

### macOS

```bash
mkdir -p ~/figure-work/replacement
unzip ~/Downloads/figure-museum-repo-replacement.zip -d ~/figure-work/replacement
cp -R ~/figure-work/replacement/. ~/figure-work/figure-DB/
```

`cp -R .../.` 처럼 `/.` 를 붙여야 `.github`, `.gitignore` 같은
점(.)으로 시작하는 항목까지 복사된다.

### Windows (PowerShell)

```powershell
mkdir C:\figure-work\replacement
tar -xf $HOME\Downloads\figure-museum-repo-replacement.zip -C C:\figure-work\replacement
Copy-Item -Recurse -Force C:\figure-work\replacement\* C:\figure-work\figure-DB\
```

`tar`는 Windows 10 이상에 기본 들어 있다. 안 되면
`Expand-Archive $HOME\Downloads\figure-museum-repo-replacement.zip -DestinationPath C:\figure-work\replacement`
로 풀어도 된다(조금 느리다). 탐색기로 복사해도 되지만 `.github` 폴더가
빠지지 않았는지 반드시 확인한다.

### 복사 후 확인

`figure-DB` 폴더 안에서 실행한다.

```bash
ls -a
```

아래 항목이 보여야 한다.

```text
.gitattributes  .github  .gitignore  README.md  assets  build.py  config
data  docs  optimized_images  scripts  static  supabase
```

그리고 아래는 **없어야** 한다.

- `CNAME` 파일
- `dist` 폴더 (빌드 산출물은 저장소에 넣지 않는다)
- 원본 JPG 파일 (`optimized_images` 안은 전부 `.webp`)

워크플로 파일 2개가 있는지도 확인한다.

```bash
ls .github/workflows
# collect-candidates.yml  deploy.yml
```

---

## 6. 커밋

```bash
git add -A
git ls-files | wc -l
git commit -m "Rebuild figure museum: fixed uid pages, optimized WebP, Actions deploy"
```

- `git add -A` : 새 파일 15,924개를 스테이징한다. 조금 걸릴 수 있다.
- `git ls-files | wc -l` 결과가 **15924**이면 zip 내용이 빠짐없이 들어간
  것이다. (Windows PowerShell: `(git ls-files | Measure-Object).Count`)
  숫자가 다르면 5단계 복사에서 빠진 게 없는지 확인한다.
- 커밋할 때 이름/이메일을 설정하라는 오류가 나면 아래를 먼저 실행한다.

```bash
git config user.name "bosswise"
git config user.email "GitHub 계정 이메일"
```

---

## 7. ⚠️ force-push (가장 위험한 단계)

> ⚠️ **경고: 이 단계는 되돌리기 어렵다.**
>
> 아래 명령은 GitHub의 `main` 브랜치를 새 히스토리로 **덮어쓴다**.
> 기존 커밋 기록은 GitHub에서 사라진다. 실행 전에 반드시 확인할 것:
>
> 1. Drive의 원본 zip 백업이 열리는가?
> 2. 지금 폴더가 clone한 `figure-DB`가 맞는가? (`pwd` 로 확인)
> 3. 커밋이 끝났는가? (`git log --oneline` 에 커밋 1개만 보여야 한다)
> 4. `CNAME`, `dist`가 커밋에 없는가?
>    (`git ls-files | grep -E "^(CNAME|dist/)"` 결과가 비어야 한다.
>    Windows PowerShell: `git ls-files | Select-String "^(CNAME|dist/)"`)
> 5. 시크릿 `SHEET_CSV_URL` 등록(1단계)과 Pages 소스 변경(2단계)을 했는가?

확인이 끝나면 브랜치 이름을 `main`으로 바꾸고 push한다.

```bash
git branch -M main
git push --force origin main
```

- `git branch -M main` : 방금 만든 고아 브랜치를 `main`으로 이름 변경.
- `git push --force origin main` : GitHub의 `main`을 새 내용으로 교체.
  약 500MB를 올리므로 네트워크에 따라 수 분에서 그 이상 걸릴 수 있다.
  진행 표시가 멈춘 것처럼 보여도 중간에 창을 닫지 말고 기다린다.
- push가 끝나면 GitHub 저장소 페이지에서 파일 목록이 새것으로 바뀌고,
  커밋이 1개만 보이는지 확인한다.

> push 도중 오류가 나면 같은 명령을 다시 실행하면 된다.
> 인증 오류가 나면 GitHub 로그인 상태를 확인한다.

---

## 8. 배포 확인

push가 끝나면 배포 워크플로가 자동으로 실행된다.

1. 저장소 페이지 상단 **Actions** 탭을 클릭한다.
2. **Build and deploy figure museum to GitHub Pages** 실행이 진행 중이거나
   완료됐는지 확인한다. (몇 분 걸릴 수 있다.)
3. 실패로 표시되면 실행 항목을 클릭해 어느 단계에서 실패했는지 본다.
   - Pages 소스를 아직 바꾸지 않았다면 2단계를 마친 뒤, Actions 탭에서
     워크플로를 선택하고 **Run workflow** 버튼으로 다시 실행한다.
   - 검증 게이트에서 실패하면 시트 데이터 문제(uid 중복 등)이므로,
     로그 메시지를 보고 시트를 고친 뒤 다시 실행한다.
   - 로그에 "SHEET_CSV_URL 시크릿이 없어 스냅샷으로 빌드합니다"가 보이면
     1단계 시크릿 등록을 다시 확인하고 워크플로를 재실행한다.
4. 성공하면 브라우저에서 아래 주소들을 연다.

```text
https://bosswise.github.io/figure-DB/
https://bosswise.github.io/figure-DB/figures/1401.html
https://bosswise.github.io/figure-DB/figures/2750.html
https://bosswise.github.io/figure-DB/sitemap.xml
https://bosswise.github.io/figure-DB/items/0.html
https://bosswise.github.io/figure-DB/ads.txt
https://bosswise.github.io/figure-DB/mypage.html
https://bosswise.github.io/figure-DB/board.html
https://bosswise.github.io/figure-DB/new.html
```

확인할 것:

- 목록 페이지가 뜨고 피규어 카드와 썸네일이 보이는가 (전시실 안내·검색·필터)
- 상세 1401(시로), 2750(럭스)이 열리고 사진과 "사진 출처" 표기가 보이는가
- sitemap에 `bosswise.github.io/figure-DB/figures/...` 주소가 2,753개(홈+신제품+게시판+상세 2,750) 있는가
- 옛 주소 `items/0.html`이 새 상세 주소로 이동하는가
- `ads.txt`가 열리는가
- 헤더에 로그인/회원가입 버튼이 보이고, 상세 페이지에 보유·위시 버튼이
  보이는가 (회원 데이터는 Supabase에 저장되며, 회원 테이블 3개와 인증 주소
  설정은 2026-12-15 완료. 커뮤니티 테이블 7개는 `supabase/schema2.sql`을
  대시보드 SQL Editor에서 한 번 실행해야 댓글·게시판이 동작한다)
- 게시판(`board.html`)과 신제품(`new.html`) 페이지가 열리고, 보강 확정
  1,211건의 상세 페이지에 공식 제원·사진 갤러리가 보이는가

> 배포 직후에는 캐시 때문에 옛 페이지가 보일 수 있다.
> 강력 새로고침(macOS: `Cmd+Shift+R`, Windows: `Ctrl+Shift+R`)으로 확인한다.

### 수집 워크플로 확인

- **Collect figure candidates for review** 워크플로가 매시간 23분에
  제조사 공식 페이지(굿스마일/APEX/알터/Medicos/후류)를 감시해 후보를
  검수 대기열(`data/candidates.jsonl`)에만 쌓는다. 자동 게시는 하지 않는다.
- 바로 확인하고 싶으면 Actions 탭에서 이 워크플로를 골라 **Run workflow**로
  수동 실행한다. 성공하면 새 후보가 있을 때만 커밋이 1개 추가된다.
- 옛 굿스마일 전용 매일 수집 워크플로는 이 워크플로로 대체돼 zip에 넣지
  않았다(중복 수집·push 충돌 방지). 수동 스크립트는 그대로 남아 있다.

---

## 9. 적용 후 운영 방법 (요약)

- **새 피규어 추가**: 시트 맨 아래에 한 행 추가(id는 기존 최대 uid + 1,
  삭제한 번호 재사용 금지, 중간 삽입·정렬 금지) + 사진 변환본 커밋.
  자세한 흐름은 저장소 `README.md` 참고.
- **자동 배포**: 매일 새벽 3시(KST)에 시트를 읽어 자동 빌드·배포된다.
  관련 파일을 push해도 배포된다. 급하면 Actions 탭에서 수동 실행한다.
- **후보 수집·검수**: 매시간 수집된 후보는 `pending_review`로 쌓인다.
  승인한 후보만 사람이 시트에 반영한다. 규칙은 `docs/review_rules.md`,
  현재 대기열은 62건이다.
- **사진 출처**: 새 사진은 출처 URL 없이 게시하지 않는다.
  정책은 `docs/photo_policy.md` 참고.
- **도메인을 다시 사면**: `config/site_config.json`의 `canonical_base`를
  새 도메인으로 바꾸고, Pages 커스텀 도메인 설정과 검색 콘솔 등록을
  함께 진행한다. 그 전까지는 `CNAME`을 넣지 않는다.

---

## 10. 문제 시 되돌리는 법

새 사이트에 큰 문제가 생기면 원본 백업(Drive zip)으로 되돌릴 수 있다.
저장소 주소는 그대로 두고 내용만 원본으로 교체하는 방식이다.

1. Drive에서 원본 zip을 내려받아 **새 폴더**에 푼다.
   (zip 안에 `figure-DB-main` 같은 최상위 폴더가 있으면 그 안의 내용물이
   저장소 루트다.)
2. 저장소를 새로 clone한다. (기존 작업 폴더와 섞지 않는다.)

   ```bash
   git clone https://github.com/bosswise/figure-DB.git figure-DB-rollback
   cd figure-DB-rollback
   ```

3. 고아 브랜치를 만들고 기존 파일을 지운 뒤, 원본 내용물을 복사한다.

   ```bash
   git checkout --orphan rollback
   git rm -rf .
   # macOS 예시: 원본을 푼 폴더 경로로 바꿔서 실행
   cp -R ~/figure-work/original/. .
   git add -A
   git commit -m "Rollback to original site"
   ```

   Windows는 5단계의 PowerShell 복사 명령을 경로만 바꿔 쓴다.

4. Pages 소스를 원래대로 되돌린다.
   **Settings → Pages → Source** 를 **Deploy from a branch** 로 바꾸고,
   브랜치는 `main`, 폴더는 `/ (root)` 로 선택한다.
   (원본에 `CNAME`이 들어 있으면 커스텀 도메인 설정이 자동으로 잡힐 수
   있다. 도메인이 만료 상태라면 `CNAME` 파일을 지우고 커밋하는 편이 낫다.)
5. ⚠️ force-push로 되돌린다. (7단계와 같은 경고가 적용된다.)

   ```bash
   git branch -M main
   git push --force origin main
   ```

6. 몇 분 뒤 `https://bosswise.github.io/figure-DB/` 에서
   옛 사이트가 보이는지 확인한다.

> 되돌린 뒤에도 시트와 Drive 원본 사진은 그대로 남아 있으므로,
> 원인을 고친 뒤 이 안내서를 처음부터 다시 따라 적용하면 된다.
> 시크릿 `SHEET_CSV_URL`은 되돌릴 때 지울 필요가 없다.
> 단, 시트 A열 고정값과 T열 제휴링크는 이미 바뀐 상태라 옛 사이트의
> `?id=` 링크와는 맞지 않을 수 있다. 되돌림은 임시 조치로만 쓴다.

---

## 부록: Windows / macOS 차이 요약

| 항목 | macOS | Windows |
|---|---|---|
| 터미널 | 터미널 앱 | PowerShell 또는 Git Bash |
| zip 풀기 | `unzip 파일.zip -d 폴더` | `tar -xf 파일.zip -C 폴더` (또는 `Expand-Archive`) |
| 숨김 폴더 복사 | `cp -R 원본/. 대상/` ( `/.` 필수) | `Copy-Item -Recurse -Force 원본\* 대상\` |
| 파일 수 세기 | `git ls-files \| wc -l` | `(git ls-files \| Measure-Object).Count` |
| 작업 경로 | 홈 아래 아무 곳 | 짧은 경로 권장 (예: `C:\figure-work`) + `core.longpaths true` |
| 강력 새로고침 | `Cmd+Shift+R` | `Ctrl+Shift+R` |

Git Bash를 쓰면 macOS와 거의 같은 명령(`unzip` 제외)을 쓸 수 있다.
