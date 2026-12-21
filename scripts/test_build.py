#!/usr/bin/env python3
"""Phase 2 검증 테스트. 실패하면 종료 코드 1."""
import hashlib, http.server, json, re, subprocess, sys, threading, urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DIST = ROOT / "dist"
fails = []
def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f" — {detail}" if detail else ""))
    if not cond: fails.append(name)

items = json.loads((ROOT / "data" / "items.json").read_text(encoding="utf-8"))
report = json.loads((ROOT / "data" / "validation_report.json").read_text(encoding="utf-8"))
legacy = json.loads((ROOT / "data" / "legacy_id_map.json").read_text(encoding="utf-8"))
by_uid = {it["uid"]: it for it in items}
N = len(items)  # 카탈로그는 매일 자라므로 개수는 동적으로 검증한다

check("uid 유일성", len(by_uid) == len(items) == N, f"{len(items)}개")
_deleted = {it["uid"] for it in json.loads((ROOT / "data" / "deleted_uids.json").read_text(encoding="utf-8")).get("items", [])} if (ROOT / "data" / "deleted_uids.json").exists() else set()
check("삭제 uid는 카탈로그에 없고 재사용되지 않음", not (_deleted & set(by_uid))
      and all(not (DIST / "figures" / f"{u}.html").exists() for u in _deleted),
      f"삭제 {len(_deleted)}건")
check("uid 누락은 삭제분뿐", sorted(set(range(1, max(by_uid) + 1)) - set(by_uid)) == sorted(_deleted))
details = list((DIST / "figures").glob("*.html"))
check("/figures/ 상세 페이지 전 항목", len(details) == N, f"{len(details)}개")
redirects = list((DIST / "items").glob("*.html"))
check("옛 items/ 리다이렉트 전 항목", len(redirects) == len(legacy["old_items"]), f"{len(redirects)}개")

shiro = (DIST / "figures" / "1401.html").read_text(encoding="utf-8")
check("uid 1401이 시로를 염", "시로" in by_uid[1401]["character"] and "시로" in shiro,
      by_uid[1401]["character"])
legacy1400 = (DIST / "items" / "1400.html").read_text(encoding="utf-8")
check("옛 items/1400 -> /figures/1401", legacy["old_items"]["1400"] == 1401 and "../figures/1401.html" in legacy1400)
check("옛 ?id=1400 변환표 존재", legacy["old_query_id"].get("1400") is not None,
      f"?id=1400 -> uid {legacy['old_query_id'].get('1400')} ({by_uid[legacy['old_query_id']['1400']]['character']})")

last = (DIST / "figures" / "2750.html").read_text(encoding="utf-8")
check("마지막 uid 2750 열림", "럭스" in by_uid[2750]["character"] and "럭스" in last,
      by_uid[2750]["character"])

no_img = report["items_without_image"]
check("이미지 없는 항목 페이지 존재 (보강 사진 폴백으로 감소 중)",
      len(no_img) <= 39 and all((DIST / "figures" / f"{u}.html").exists() for u in no_img)
      and all("이미지 준비 중" in (DIST / "figures" / f"{u}.html").read_text(encoding="utf-8") for u in no_img),
      f"{len(no_img)}개")
check("보강 확정 사진 폴백 작은 썸네일 (uid 1312)",
      bool(by_uid[1312].get("external_images"))
      and "../images/thumb_external/uid-1312.webp" in (DIST / "figures" / "1312.html").read_text(encoding="utf-8")
      and by_uid[1312]["external_images"][0] not in (DIST / "figures" / "1312.html").read_text(encoding="utf-8"))

sitemap = (DIST / "sitemap.xml").read_text(encoding="utf-8")
browse_pages = [p for p in (DIST / "browse").rglob("*.html")
                if 'http-equiv="refresh"' not in p.read_text(encoding="utf-8")]
adult_items = [it for it in items if it.get("adult")]
check("sitemap URL = 홈+신제품+행사+게시판+제보+계정삭제+프리미엄+앱설치+가이드2+갈래+상세(성인 제외)",
      sitemap.count("<url>") == 10 + len(browse_pages) + N - len(adult_items),
      f"{sitemap.count('<url>')}개, 갈래 {len(browse_pages)}개")
check("갈래 페이지 150개 이상 (제조사/시리즈/카테고리/연도/종류)", len(browse_pages) >= 150, f"{len(browse_pages)}개")
check("갈래 안내 페이지 존재", (DIST / "browse" / "index.html").exists()
      and "카테고리" in (DIST / "browse" / "index.html").read_text(encoding="utf-8"))
check("sitemap에 갈래·제보 포함", "/browse/index.html" in sitemap and "/report.html" in sitemap)


# 1단계 연결: 시리즈 정규화·옛 주소·같은 캐릭터·공식 링크
_series_norm = json.loads((ROOT / "data" / "series_normalization.json").read_text(encoding="utf-8"))
_alias_to_canonical = {}
for _section in ("canonical_series", "title_corrections"):
    for _canonical, _rec in (_series_norm.get(_section) or {}).items():
        for _alias in _rec.get("aliases") or []:
            _alias_to_canonical[_alias] = _canonical
check("시리즈 표기 변형이 canonical로 합쳐짐",
      not [it for it in items if it["series"] in _alias_to_canonical]
      and sum(1 for it in items if it["series"] == "하츠네 미쿠") >= 300
      and all("하츠네미쿠" in (it.get("series_aliases") or [])
              for it in items if it["series"] == "하츠네 미쿠"),
      f"하츠네 미쿠 {sum(1 for it in items if it['series'] == '하츠네 미쿠')}점, 시리즈 {len({it['series'] for it in items})}종")
def _series_slug(name):
    return "series-" + hashlib.md5(f"series:{name}".encode("utf-8")).hexdigest()[:8]
_old_miku = DIST / "browse" / "series" / f"{_series_slug('하츠네미쿠')}.html"
_old_reborn = DIST / "browse" / "series" / f"{_series_slug('가정교사 히트맨 리본!')}.html"
check("옛 시리즈 페이지 리다이렉트·sitemap 제외",
      _old_miku.exists() and 'http-equiv="refresh"' in _old_miku.read_text(encoding="utf-8")
      and _series_slug("하츠네 미쿠") in _old_miku.read_text(encoding="utf-8")
      and _old_reborn.exists() and _series_slug("가정교사 히트맨 REBORN!") in _old_reborn.read_text(encoding="utf-8")
      and f"/browse/series/{_series_slug('하츠네미쿠')}.html" not in sitemap
      and f"/browse/series/{_series_slug('하츠네 미쿠')}.html" in sitemap)
_app_js = (DIST / "assets" / "app.js").read_text(encoding="utf-8")
check("옛 시리즈 필터·검색 별칭 코드", "series_aliases" in _app_js and "original_series" in _app_js)
_character_pages = [p for p in details if "같은 캐릭터의 다른 버전" in p.read_text(encoding="utf-8")]
_alice_detail = (DIST / "figures" / "1.html").read_text(encoding="utf-8")
check("같은 캐릭터의 다른 버전 연결",
      len(_character_pages) >= 500 and "같은 캐릭터의 다른 버전" in _alice_detail
      and 'href="59.html"' in _alice_detail,
      f"{len(_character_pages)}개 상세")
_official_links_path = ROOT / "data" / "official_links.json"
_official_links = {}
if _official_links_path.exists():
    _official_links = json.loads(_official_links_path.read_text(encoding="utf-8")).get("links", {})
check("공식 링크 전후 개수·상세 반영",
      sum(1 for it in items if it.get("official_url")) >= 1432
      and all(by_uid[int(uid)].get("official_url") == rec.get("url")
              for uid, rec in _official_links.items() if int(uid) in by_uid),
      f"공식 링크 {sum(1 for it in items if it.get('official_url'))}건, 링크 전용 {len(_official_links)}건")

_review_data = json.loads((ROOT / "data" / "review_summaries.json").read_text(encoding="utf-8"))
_review_entries = _review_data.get("entries", [])
_review_pages = [p for p in details if "구매자·커뮤니티 반응 요약" in p.read_text(encoding="utf-8")]
_rosanna = (DIST / "figures" / "22.html").read_text(encoding="utf-8")
_alice59 = (DIST / "figures" / "59.html").read_text(encoding="utf-8")
_no_rating_uid = next(e["uid"] for e in _review_entries if e.get("rating_5") is None)
_no_rating_page = (DIST / "figures" / f"{_no_rating_uid}.html").read_text(encoding="utf-8")
check("반응 요약 섹션은 데이터 있는 상세에만",
      len(_review_entries) >= 18 and len(_review_pages) == len(_review_entries)
      and "구매자·커뮤니티 반응 요약" not in shiro,
      f"데이터 {len(_review_entries)}건, 섹션 {len(_review_pages)}개")
check("반응 요약 별점 소수점 둘째 자리·외부 평가 표기",
      "5.00 / 5.00" in _rosanna and "외부 평가 5건" in _rosanna
      and "4.55 / 5.00" in _alice59 and "외부 평가 58건" in _alice59
      and "별점 없음" in _no_rating_page
      and "회원 평점·댓글과는 별개" in _rosanna
      and "aggregateRating" not in _rosanna and "aggregateRating" not in _alice59)

_events_data = json.loads((ROOT / "data" / "events.json").read_text(encoding="utf-8"))["events"]
_events_html = (DIST / "events.html").read_text(encoding="utf-8")
check("행사 캘린더 페이지 (목록+달력+필터+공식 링크+재고 문구)",
      "피규어 행사 캘린더" in _events_html and "재고는 보장하지 않습니다" in _events_html
      and 'id="calGrid"' in _events_html and 'id="eventList"' in _events_html
      and "data-ev-filter" in _events_html and "/events.html" in sitemap
      and (DIST / "assets" / "events.js").exists()
      and all(e.get("source_url") and e["source_url"] in _events_html for e in _events_data),
      f"{len(_events_data)}건")
_member_js = (DIST / "assets" / "member.js").read_text(encoding="utf-8")
check("마이페이지 개인정보 수정+비밀번호 변경",
      "data-profile-form" in _member_js and "data-password-form" in _member_js
      and "updateProfile" in _member_js and "changePassword" in _member_js
      and "auth.updateUser" in _member_js and "resetPasswordForEmail" in _member_js
      and "현재 비밀번호가 맞지 않습니다" in _member_js
      and (DIST / "mypage.html").exists())
_schema6 = (ROOT / "supabase" / "schema6.sql").read_text(encoding="utf-8")
check("가입 성별·생년월일 선택 입력+비공개 저장",
      'name="gender"' in _member_js and 'name="birth_date"' in _member_js
      and "data-field=\"demographics\"" in _member_js
      and "get_my_profile" in _member_js and "cleanBirthDate" in _member_js
      and "입력하지 않아도 가입" in _member_js
      and "add column if not exists gender" in _schema6
      and "add column if not exists birth_date" in _schema6
      and "revoke select on table public.profiles from anon, authenticated" in _schema6
      and "grant select (id, nickname, avatar_url, bio, role, plan" in _schema6)
check("개인정보처리방침 성별·생년월일 선택 수집 목적",
      "회원가입 시(선택): 성별, 생년월일" in (DIST / "privacy.html").read_text(encoding="utf-8")
      and "개인을 식별하지 않는 통계" in (DIST / "privacy.html").read_text(encoding="utf-8")
      and "마이페이지에서 언제든 수정하거나 비워 삭제" in (DIST / "privacy.html").read_text(encoding="utf-8")
      and "공개 프로필에 표시하지 않습니다" in (DIST / "privacy.html").read_text(encoding="utf-8"))
check("헤더 행사 캘린더 링크", 'href="events.html"' in (DIST / "index.html").read_text(encoding="utf-8"))
report = (DIST / "report.html").read_text(encoding="utf-8")
check("자체 제보 페이지 (구글 설문지 없음)", "feedbackRoot" in report and "assets/feedback.js" in report
      and "docs.google.com/forms" not in report and "docs.google.com/forms" not in shiro)
check("상세에서 제보 자동 연결", "../report.html?uid=1401" in shiro)
check("제보 페이지 저작권 침해 신고 안내 (contact@·영업일 3일·mailto)",
      "저작권 침해 신고 안내" in report
      and 'href="mailto:contact@salamanderfigure.co.kr"' in report
      and "contact@salamanderfigure.co.kr" in report
      and "영업일 기준 3일 이내" in report
      and "삭제하거나 게시를 중단" in report
      and "권리자의 별도 동의 없이 다시 게시하지 않습니다" in report
      and 'id="copyright"' in report)
check("feedback.js 게시본 포함", (DIST / "assets" / "feedback.js").exists())
delete_account = (DIST / "delete-account.html").read_text(encoding="utf-8")
delete_account_js = (DIST / "assets" / "delete-account.js").read_text(encoding="utf-8")
check("계정 삭제 요청 페이지 (플레이스토어 데이터 보안용)",
      "샐러맨더 계정 삭제 요청" in delete_account
      and "로그인할 수 없어도 가입 이메일" in delete_account
      and "삭제되는 데이터" in delete_account
      and "deleteAccountRoot" in delete_account
      and "assets/delete-account.js" in delete_account
      and "/delete-account.html" in sitemap)
check("계정 삭제 요청 feedback 연결",
      "account_delete" in delete_account_js
      and "/rest/v1/feedback" in delete_account_js
      and "account_delete" in (ROOT / "supabase" / "schema5.sql").read_text(encoding="utf-8"))
check("개인정보처리방침·푸터 계정 삭제 링크",
      'href="delete-account.html"' in (DIST / "privacy.html").read_text(encoding="utf-8")
      and 'href="delete-account.html"' in (DIST / "index.html").read_text(encoding="utf-8"))
_legal_cfg = json.loads((ROOT / "config" / "site_config.json").read_text(encoding="utf-8"))
_privacy = (DIST / "privacy.html").read_text(encoding="utf-8")
_terms = (DIST / "terms.html").read_text(encoding="utf-8")
check("약관 운영자·문의 이메일 빈칸 없음",
      _legal_cfg.get("contact_email") == "salamanderfigure@gmail.com"
      and all("샐러맨더 운영자" in page
              and 'href="mailto:salamanderfigure@gmail.com"' in page
              and "salamanderfigure@gmail.com" in page
              and "운영자 이름/상호 입력" not in page
              and "문의 이메일 입력" not in page
              for page in (_privacy, _terms)))
price_hist = [json.loads(l) for l in
              (ROOT / "data" / "price_history.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
check("가격 이력 포인트 전 항목", len({r["uid"] for r in price_hist}) == N
      and all(r["price"] > 0 and r["source"] for r in price_hist),
      f"{len(price_hist)}개 포인트")
check("상세 가격 그래프 섹션", "가격 변동" in shiro and "data-price-chart" in shiro
      and "assets/price-chart.js" in shiro)
check("price-chart.js 게시본 포함", (DIST / "assets" / "price-chart.js").exists())
premium = (DIST / "premium.html").read_text(encoding="utf-8")
check("프리미엄 베타 페이지", "프리미엄 베타" in premium and "결제 없이" in premium
      and "/premium.html" in sitemap)
check("프리미엄 베타 전체 이력 개방", "&quot;beta&quot;: true" in shiro)
check("가이드 페이지 2개", (DIST / "guide" / "genuine.html").exists()
      and (DIST / "guide" / "nendoroid.html").exists()
      and "/guide/genuine.html" in sitemap)
check("발매월 갈래 페이지", (DIST / "browse" / "release").exists()
      and len(list((DIST / "browse" / "release").glob("*.html"))) >= 10)
check("상세 내부 링크 갈래 연결", "../browse/series/" in shiro and "BreadcrumbList" in shiro)
_series_html = "".join(p.read_text(encoding="utf-8")
                       for p in (DIST / "browse" / "series").glob("*.html"))
check("마이너 시리즈 검색 제목 5종",
      all(t in _series_html for t in [
          "프로젝트 세카이 넨도로이드 목록·발매일·가격",
          "약사의 혼잣말 마오마오·진시 넨도로이드 발매일·가격",
          "가히리 넨도로이드 목록",
          "젠레스 존 제로 넨도로이드 목록·발매일·가격",
          "명일방주 넨도로이드 목록·피규어 발매일·가격",
          "아사히나 마후유", "남궁우 넨도로이드 발매 예정월"]))
check("공식 스토어 자리+정품 안내", "공식 스토어" in shiro and "정품 확인 가이드" in shiro)
cfg = json.loads((ROOT / "config" / "site_config.json").read_text(encoding="utf-8"))
check("분석 코드 비어 있으면 스크립트 없음",
      bool(cfg.get("goatcounter_code")) == ("goatcounter" in shiro))
_ads_client = cfg.get("adsense_client", "")
_ads_snippet = ("https://pagead2.googlesyndication.com/pagead/js/"
                f"adsbygoogle.js?client={_ads_client}")
_home_html = (DIST / "index.html").read_text(encoding="utf-8")
check("AdSense 코드 head 삽입 (홈·상세)",
      bool(_ads_client) and _ads_snippet in _home_html.split("</head>")[0]
      and _ads_snippet in shiro.split("</head>")[0])
check("ads.txt pub ID 일치",
      f"google.com, {_ads_client.removeprefix('ca-')}, DIRECT, f08c47fec0942fa0"
      in (DIST / "ads.txt").read_text(encoding="utf-8"))
check("canonical 도메인 통일", "https://salamanderfigure.co.kr/figures/1401.html" in shiro
      and "figure-museum.co.kr" not in shiro)
# Search Console 제품 스니펫: Product에는 offers/review/aggregateRating 중 하나가 필수다.
ld_blocks = [json.loads(m) for m in re.findall(
    r'<script type="application/ld\+json">(.*?)</script>', shiro, re.S)]
shiro_product = next((b for b in ld_blocks if b.get("@type") == "Product"), {})
check("상세 Product 구조화 데이터 offers 발매가",
      shiro_product.get("offers", {}).get("price") == by_uid[1401]["original_price"]
      and shiro_product.get("offers", {}).get("priceCurrency") == "KRW"
      and "availability" not in shiro_product.get("offers", {}),
      str(shiro_product.get("offers")))
bad_product_pages = []
for detail_path in details:
    for block in re.findall(r'<script type="application/ld\+json">(.*?)</script>',
                            detail_path.read_text(encoding="utf-8"), re.S):
        data = json.loads(block)
        if data.get("@type") == "Product" and not any(
                data.get(k) for k in ("offers", "review", "aggregateRating")):
            bad_product_pages.append(detail_path.name)
check("전 상세 Product 스니펫 필수 필드", not bad_product_pages,
      f"누락 {len(bad_product_pages)}개")
check("상세 사진 출처 표기", "사진 출처" in shiro and "사진: GOODSMILE 공식 제품 사진" in shiro
      and "삭제·수정 요청" in shiro)
_removed = [it for it in items if (it.get("photo_credit") or {}).get("rights_status") == "removed"]
_taito = [it for it in items if it["manufacturer"].strip().upper() == "TAITO"]
check("타이토 사진 미게시 (정보 유지·placeholder·파일 제외)",
      len(_taito) >= 32 and all(it in _removed for it in _taito)
      and all(not it.get("available_images") and not it.get("external_images") for it in _removed)
      and all("사진 미게시" in (DIST / "figures" / f"{it['uid']}.html").read_text(encoding="utf-8")
              and "taito_" not in (DIST / "figures" / f"{it['uid']}.html").read_text(encoding="utf-8")
              for it in _taito)
      and not list((DIST / "images" / "thumb").glob("taito_*.webp"))
      and not list((DIST / "images" / "full").glob("taito_*.webp")),
      f"타이토 {len(_taito)}건, removed {len(_removed)}건")
check("디자인 테마 반영", "피규어 정보" in shiro and "nanumsquareround" in shiro)
index = (DIST / "index.html").read_text(encoding="utf-8")
check("목록 히어로/종류 인덱스+정적 카드", "오늘의 피규어" in index and "종류별 보기" in index and index.count('class="card') >= 24 and "소장품" not in index and "기록가" not in index
      and f"{N:,}점" in index and 'id="fCategory"' in index and 'id="pager"' in index)
css = (DIST / "assets" / "style.css").read_text(encoding="utf-8")
check("테마 토큰/그라데이션 없음", "--paper:#F3EFE6" in css and "gradient" not in css)
check("ads.txt 존재", (DIST / "ads.txt").exists() and "google.com" in (DIST / "ads.txt").read_text(encoding="utf-8"))
check("구글 검증 파일 존재", (DIST / "google6642eb860c2098e8.html").exists())
check("CNAME 커스텀 도메인", (DIST / "CNAME").exists() and (DIST / "CNAME").read_text().strip() == "salamanderfigure.co.kr")

dist_bytes = sum(p.stat().st_size for p in DIST.rglob("*") if p.is_file())
check("게시본 1GB 이하 (GitHub Pages 제한)", dist_bytes < 1_000_000_000,
      f"{dist_bytes/1e6:.1f} MB, 여유 {(1_000_000_000-dist_bytes)/1e6:.1f} MB")
thumbs = list((DIST / "images" / "thumb").glob("*.webp")) if (DIST / "images" / "thumb").exists() else []
fulls = list((DIST / "images" / "full").glob("*.webp")) if (DIST / "images" / "full").exists() else []
ext_thumbs = list((DIST / "images" / "thumb_external").glob("*.webp")) if (DIST / "images" / "thumb_external").exists() else []
check("공식 사진은 작은 썸네일 1장만 게시 (큰 사진 없음)",
      2000 < len(thumbs) <= N and len(ext_thumbs) > 200 and not fulls,
      f"thumb {len(thumbs)}개, thumb_external {len(ext_thumbs)}개, full {len(fulls)}개")
_all_html = "\n".join(p.read_text(encoding="utf-8", errors="ignore") for p in DIST.rglob("*.html"))
check("게시 HTML에 큰 사진·공식 갤러리 없음",
      "images/full/" not in _all_html and "official-gallery" not in _all_html
      and "data-full=" not in _all_html)
_public_items = json.loads((DIST / "data" / "items.json").read_text(encoding="utf-8"))
check("게시 items.json은 썸네일 경로만 노출",
      all(not it.get("external_images") and len(it.get("available_images") or []) <= 1
          and "source_url" not in (it.get("photo_credit") or {}) for it in _public_items)
      and sum(bool(it.get("thumbnail")) for it in _public_items) > 2700)
check("상세 작은 썸네일·확대 없음·공식 링크",
      "식별용 작은 썸네일" in shiro and "../images/thumb/" in shiro
      and "#mainImg" not in (DIST / "assets" / "lightbox.js").read_text(encoding="utf-8")
      and ".cm-embed-img img" in (DIST / "assets" / "lightbox.js").read_text(encoding="utf-8"))
check("홈 행사·발매 임박·신제품 정보 강화",
      "지금 확인해야 할 피규어 정보" in index and "이번 주 행사" in index
      and "발매 임박" in index and "검수 대기 신제품 발표" in index
      and "재고는 보장하지 않으니" in index and "공식 안내 보기" in index
      and "/figures/2773.html" not in index.split("home-now")[1].split("종류별 보기")[0] if "home-now" in index else False)
_home_now = index.split('id="homeNowTitle"')[1].split('id="index"')[0] if 'id="homeNowTitle"' in index else ""
check("홈 행사 행마다 이미지 채움 (공식 이미지/도감 썸네일/타일)",
      _home_now.count('class="home-event-row"') > 0
      and _home_now.count("home-event-thumb") >= _home_now.count('class="home-event-row"'),
      f"행사 {_home_now.count(chr(34)+'home-event-row'+chr(34))}행, 썸네일 {_home_now.count('home-event-thumb')}개")

def tree_hash():
    h = hashlib.sha256()
    for p in sorted(DIST.rglob("*")):
        if p.is_file():
            h.update(str(p.relative_to(DIST)).encode()); h.update(p.read_bytes())
    return h.hexdigest()

h1 = tree_hash()
subprocess.run([sys.executable, "build.py"], cwd=ROOT, check=True, capture_output=True)
check("빌드 재실행 결과 동일", tree_hash() == h1)

# 로컬 HTTP 서버로 실제 응답 확인 (상위 폴더 서빙: 원본 이미지 경로 포함)
handler = lambda *a, **kw: http.server.SimpleHTTPRequestHandler(
    *a, directory=str(ROOT.parent), **kw)
server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
port = server.server_address[1]
threading.Thread(target=server.serve_forever, daemon=True).start()
try:
    for path, needle in [
        (f"/{ROOT.name}/dist/index.html", "샐러맨더"),
        (f"/{ROOT.name}/dist/figures/1401.html", "시로"),
        (f"/{ROOT.name}/dist/figures/2750.html", "럭스"),
        (f"/{ROOT.name}/dist/items/1400.html", "../figures/1401.html"),
        (f"/{ROOT.name}/dist/sitemap.xml", "salamanderfigure.co.kr/figures/2750.html"),
        (f"/{ROOT.name}/dist/ads.txt", "google.com"),
        (f"/{ROOT.name}/dist/data/items.json", '"uid": 1401'),
    ]:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}{path}", timeout=10) as r:
            body = r.read().decode("utf-8", "ignore")
            check(f"HTTP {path}", r.status == 200 and needle in body)
    img = by_uid[1]["available_images"][0].rsplit(".", 1)[0] + ".webp"
    url = f"http://127.0.0.1:{port}/{ROOT.name}/dist/images/thumb/{urllib.request.quote(img)}"
    with urllib.request.urlopen(url, timeout=10) as r:
        check("최적화 썸네일 응답", r.status == 200 and len(r.read(1024)) > 0, img)
finally:
    server.shutdown()



# 성인 피규어 이중 보호 (docs/adult_policy.md)
check("성인 항목은 확실한 것만 (명시 키워드 사유 필수)", all(it.get("adult_reason") for it in adult_items), f"{len(adult_items)}건")
check("성인 상세 sitemap 제외",
      all(f"/figures/{it['uid']}.html" not in sitemap for it in adult_items))
check("성인 게이트 코드 존재", "adultGate" in (ROOT / "build.py").read_text(encoding="utf-8"))
browse_html = "".join(p.read_text(encoding="utf-8") for p in browse_pages)
check("갈래 카드 성인 블러 CSS 준비", "card.adult" in (DIST / "assets" / "style.css").read_text(encoding="utf-8"))
check("목록 JS 성인 블러+배지",
      "adultBadge" in (DIST / "assets" / "app.js").read_text(encoding="utf-8"))
check("성인 CSS 블러", "blur(18px)" in (DIST / "assets" / "style.css").read_text(encoding="utf-8"))
sys.path.insert(0, str(ROOT))
from build import adult_reason as _adult_reason
check("성인식 오탐 제외", not _adult_reason({"character": "넨도로이드모어 드레스업 성인식 후리소데"})
      and not _adult_reason({"character": "넨도로이드모어 드레스업 성인식 하카마"}))

# 이름 풀네임/별칭 (docs/name_policy.md)
check("전 항목 display_name·aliases 존재",
      all(it.get("display_name") and it.get("aliases") for it in items))
check("트리나 풀 이름 표시", "승리의 여신: 니케 트리나" in by_uid[21]["display_name"]
      and "트리나" in by_uid[21]["aliases"], by_uid[21]["display_name"])
trina_page = (DIST / "figures" / "21.html").read_text(encoding="utf-8")
check("트리나 상세 제목 풀 이름", "하나비 1/6 승리의 여신: 니케 트리나 (일반판)" in trina_page)
check("짧은 이름 앨리스 풀 이름화", by_uid[1]["display_name"].startswith("승리의 여신: 니케 앨리스")
      and "앨리스" in by_uid[1]["aliases"], by_uid[1]["display_name"])
check("시리즈 빠진 이름 보강 (길로틴)", by_uid[105]["display_name"] == "승리의 여신: 니케 길로틴 후류",
      by_uid[105]["display_name"])
check("숫자 붙은 이상 표기 제거", all(not any(ch.isdigit() for ch in by_uid[u]["display_name"].split()[-1])
      or by_uid[u]["display_name"].split()[-1] in ("ver.",) for u in (47, 50))
      and "4193" not in by_uid[47]["display_name"] and "7450" not in by_uid[50]["display_name"])
check("검색 별칭 코드 존재", "aliases" in (DIST / "assets" / "app.js").read_text(encoding="utf-8"))

# PWA (manifest·서비스워커·아이콘·설치 안내)
manifest = json.loads((DIST / "manifest.webmanifest").read_text(encoding="utf-8"))
check("PWA manifest", manifest["name"].startswith("샐러맨더")
      and manifest["display"] == "standalone" and manifest["start_url"] == "."
      and manifest["scope"] == ".")
check("PWA 아이콘 192/512/maskable 파일 존재",
      all((DIST / ic["src"]).exists() for ic in manifest["icons"])
      and {ic["sizes"] for ic in manifest["icons"]} == {"192x192", "512x512"}
      and any(ic["purpose"] == "maskable" for ic in manifest["icons"]))
sw = (DIST / "sw.js").read_text(encoding="utf-8")
check("서비스워커 오프라인 폴백", "offline.html" in sw and "addEventListener(\"fetch\"" in sw
      and (DIST / "offline.html").exists())
check("홈·상세·일반 페이지 manifest 연결",
      'rel="manifest" href="manifest.webmanifest"' in index
      and 'rel="manifest" href="../manifest.webmanifest"' in shiro
      and 'rel="manifest" href="manifest.webmanifest"' in premium)
check("pwa.js 게시본+설치 배너 코드", (DIST / "assets" / "pwa.js").exists()
      and "beforeinstallprompt" in (DIST / "assets" / "pwa.js").read_text(encoding="utf-8")
      and "assets/pwa.js" in index and "../assets/pwa.js" in shiro)
app_html = (DIST / "app.html").read_text(encoding="utf-8")
check("앱 설치 안내 페이지", "홈 화면에 추가" in app_html and "/app.html" in sitemap)
check("테마 색상 메타", 'name="theme-color" content="#1B1710"' in index)

# 공식 발매월 교정 (2026-12-21): 국내 입고월만으로 바꾸지 않은 보류 항목 포함
check("미하라 공식 연기 발매월 2027-02", by_uid[9]["release_date"] == "2027-02"
      and by_uid[9]["year"] == 2027, by_uid[9]["release_date"])
check("블랑 공식 발매월 2026-02", by_uid[64]["release_date"] == "2026-02",
      by_uid[64]["release_date"])
check("슈바르츠 공식 발매월 현행 유지", by_uid[2768]["release_date"] == "2026-12")
check("보류 항목 발매월 미변경(국내 입고월 미반영)",
      by_uid[36]["release_date"] == "2026-11" and by_uid[109]["release_date"] == "2026-11")

print("\n결과:", "전부 통과" if not fails else f"실패 {len(fails)}개: {fails}")
sys.exit(1 if fails else 0)
