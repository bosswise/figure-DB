#!/usr/bin/env python3
"""샐러맨더 — 피규어 아카이브 정적 빌드: 시트 스냅샷/CSV -> 검증 -> 정적 사이트.

사람이 숫자를 타이핑하지 않게, uid는 시트 A열 값을 고정 uid로 사용한다.
사용법:
  python3 build.py                      # data/sheet_snapshot_raw.json 사용
  python3 build.py --csv sheet.csv      # 게시 CSV 파일 사용
  SHEET_CSV_URL=... python3 build.py --csv-url   # 자동화용
"""
import argparse, csv, difflib, hashlib, html, io, json, os, re, shutil, sys, urllib.request
from datetime import date, datetime, timezone, timedelta
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent

def clean(s): return str(s if s is not None else "").strip()

def _asset_version():
    h = hashlib.sha256()
    for name in ["style.css","app.js","member.js","community.js","feedback.js","delete-account.js","price-chart.js","pwa.js","events.js","lightbox.js"]:
        f = ROOT / "assets" / name
        if f.exists(): h.update(f.read_bytes())
    return h.hexdigest()[:10]
ASSET_V = _asset_version()  # CSS/JS 변경 시 URL이 바뀌어 브라우저·서비스워커 캐시를 우회한다
ORIG_IMAGES = ROOT.parent / "extracted" / "figure-DB-main" / "images"

FIELDS = ["uid","manufacturer","series","character","scale","original_price","limited",
          "position","image","memo","category","image_page","real_name","release_date",
          "search_keyword","mania_price_raw","live_price_raw","mania_engine","_s",
          "affiliate_link","donor","english_name"]

SHOPS = [
    ("매니아하우스", "https://maniahouse.co.kr/product/search.html?keyword={q}"),
    ("코믹스아트", "https://comics-art.co.kr/product/search.html?keyword={q}"),
    ("피규어프레소", "https://figurepresso.com/product/search.html?keyword={q}"),
    ("알라딘", "https://www.aladin.co.kr/search/wsearchresult.aspx?SearchTarget=All&SearchWord={q}"),
    ("아미아미", "https://www.amiami.com/eng/search/list/?s_keywords={q_en}"),
    ("만다라케", "https://order.mandarake.co.jp/order/listPage/list.xhtml?keyword={q}"),
]

# 표시용 라벨 매핑 (데이터 원본값은 바꾸지 않는다. docs/design_theme.md)
POS_LABEL = {"Nendoroid": "넨도로이드", "Scale": "스케일", "figma": "피그마", "Mini": "미니",
             "plastic model": "프라모델", "Goods": "굿즈", "Noodle Stopper": "누들 스토퍼",
             "Action": "액션", "Hyper Body": "하이퍼 바디", "Look-up": "룩업",
             "Action figure": "액션 피규어", "Statue": "스태츄"}
CAT_LABEL = {"Anime": "애니메이션", "ANIME": "애니메이션", "Game": "게임",
             "VOCALOID": "보컬로이드", "Vocaloid": "보컬로이드", "Original": "오리지널",
             "ETC": "기타", "VTuber": "버튜버"}
# 카테고리 대소문자 변형 정규화 (빌드 단계 매핑, 시트 원본은 바꾸지 않는다).
# ANIME 49건 -> Anime, Vocaloid 86건 -> VOCALOID 로 합쳐 패싯이 갈라지지 않게 한다.
# 시리즈 표기 변형은 data/series_normalization.json의 확실한 매핑만
# canonical 시리즈로 합친다. 변형 표기는 검색 별칭과 옛 페이지 리다이렉트로
# 보존하고, 우산형/하위작처럼 애매한 그룹은 합치지 않는다.
CATEGORY_CANONICAL = {"anime": "Anime", "game": "Game", "vocaloid": "VOCALOID",
                      "original": "Original", "etc": "ETC", "vtuber": "VTuber"}

def canonical_category(value):
    v = clean(value)
    return CATEGORY_CANONICAL.get(v.casefold(), v)

def load_series_normalization():
    p = ROOT / "data" / "series_normalization.json"
    if not p.exists():
        return {"canonical_series": {}, "title_corrections": {},
                "item_series_overrides": {}, "ambiguous_not_merged": []}
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (ValueError, OSError):
        return {"canonical_series": {}, "title_corrections": {},
                "item_series_overrides": {}, "ambiguous_not_merged": []}

SERIES_NORMALIZATION = load_series_normalization()
SERIES_ALIAS_TO_CANONICAL = {}
SERIES_CANONICAL_ALIASES = {}
for _section in ("canonical_series", "title_corrections"):
    for _canonical, _rec in (SERIES_NORMALIZATION.get(_section) or {}).items():
        _aliases = [clean(a) for a in (_rec.get("aliases") or []) if clean(a)]
        SERIES_CANONICAL_ALIASES[_canonical] = _aliases
        for _alias in _aliases:
            SERIES_ALIAS_TO_CANONICAL[_alias] = _canonical
SERIES_ITEM_OVERRIDES = {
    int(k): clean(v.get("series"))
    for k, v in (SERIES_NORMALIZATION.get("item_series_overrides") or {}).items()
    if clean(v.get("series"))
}

def canonical_series(value, uid=None):
    raw = clean(value)
    if uid in SERIES_ITEM_OVERRIDES:
        return SERIES_ITEM_OVERRIDES[uid]
    return SERIES_ALIAS_TO_CANONICAL.get(raw, raw)

def series_aliases_for(canonical, raw=""):
    aliases = []
    for cand in [raw, canonical] + SERIES_CANONICAL_ALIASES.get(canonical, []):
        cand = clean(cand)
        if cand and cand not in aliases:
            aliases.append(cand)
    # 항목 단위 교정으로 들어온 옛 표기도 검색 별칭으로 남긴다.
    return aliases
FONT_LINKS = ('<link rel="stylesheet" href="https://cdn.jsdelivr.net/gh/moonspam/NanumSquareRound@master/nanumsquareround.min.css">\n'
              '<link rel="stylesheet" href="https://cdn.jsdelivr.net/gh/orioncactus/pretendard@v1.3.9/dist/web/variable/pretendardvariable-dynamic-subset.min.css">\n'
              '<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=IBM+Plex+Mono:wght@400;500;600&display=swap">')
THEME_SCRIPT = ("<script>document.documentElement.dataset.theme=localStorage.getItem('theme')"
                "||(matchMedia('(prefers-color-scheme: dark)').matches?'dark':'light')</script>")

# 회원 시스템(Supabase) 설정: config/supabase.json의 publishable key는 공개용이다.
# 보안은 DB RLS 정책(supabase/schema.sql)이 담당한다. secret key는 넣지 않는다.
def load_supabase_config():
    p = ROOT / "config" / "supabase.json"
    if not p.exists():
        return {}
    try:
        cfg = json.loads(p.read_text(encoding="utf-8"))
    except (ValueError, OSError):
        return {}
    if cfg.get("supabase_url") and cfg.get("supabase_publishable_key"):
        return {"url": cfg["supabase_url"].rstrip("/"), "key": cfg["supabase_publishable_key"]}
    return {}

SUPABASE = load_supabase_config()

# 도감 보강 확정분: scripts/apply_enrichment.py가 검수 결정 JSON을 받아
# data/enrichment_approved.json을 만들면 그 uid만 상세 페이지에 공식 제원·
# 사진 갤러리가 붙는다. 파일이 없으면 기존 빌드와 동일하다.
# ENRICHMENT_APPROVED_PATH로 경로를 바꿀 수 있다(미리보기·용량 측정용).
def load_enrichment_approved():
    p = Path(os.environ.get("ENRICHMENT_APPROVED_PATH",
                            ROOT / "data" / "enrichment_approved.json"))
    if not p.exists():
        return {}
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except (ValueError, OSError):
        return {}
    return {int(k): v for k, v in data.items()}

ENRICHMENT = load_enrichment_approved()

# 신규 등록 기록: 자동 등록 파이프라인이 승인·등록한 항목을 uid별로 남긴다.
# 등록일 기준 NEW_BADGE_DAYS일 동안 목록·상세에 NEW 딱지를 붙인다.
# 공식 사진은 로컬 복사 없이 핫링크(URL)로 표시하고 출처를 함께 표기한다.
NEW_BADGE_DAYS = 30
def load_registered_new():
    p = ROOT / "data" / "registered_new.json"
    if not p.exists():
        return {}
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except (ValueError, OSError):
        return {}
    return {int(k): v for k, v in data.items()}
REGISTERED_NEW = load_registered_new()

# 공식 사진 게시 정책(2026-12-21): 식별용 작은 썸네일 1장만 게시한다.
# 로컬 사진은 optimized_images/thumb(최대 400px), 외부 공식 사진은
# scripts/make_official_thumbnails.py가 만든 thumb_external(최대 400px)만 쓴다.
# 큰 사진 파일(images/full)과 외부 원본 URL은 게시본에 넣지 않는다.
OFFICIAL_THUMB_MAX_PX = 400
def external_thumb_rel(name):
    rel = f"images/thumb_external/{name}.webp"
    return rel if (ROOT / "optimized_images" / "thumb_external" / f"{name}.webp").exists() else ""
def item_thumbnail_rel(it):
    if (it.get("photo_credit") or {}).get("rights_status") == "removed":
        return ""
    avail = it.get("available_images", it.get("images") or [])
    if avail:
        return f"images/thumb/{Path(avail[0]).stem}.webp"
    if it.get("external_images"):
        return external_thumb_rel(f"uid-{it['uid']}")
    return ""
def load_official_links():
    """링크 전용 공식 상품 페이지(data/official_links.json).

    보강 제원·사진 승인과 분리한다. 정확히 일치하는 공식 제조사/공식 스토어
    상품 페이지만 넣고, 사진 게시 권한으로 해석하지 않는다.
    """
    p = ROOT / "data" / "official_links.json"
    if not p.exists():
        return {}
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except (ValueError, OSError):
        return {}
    links = data.get("links", data) if isinstance(data, dict) else {}
    return {int(k): v for k, v in links.items() if isinstance(v, dict)}

OFFICIAL_LINKS = load_official_links()

def load_review_summaries():
    """외부 구매자·커뮤니티 반응 요약(data/review_summaries.json).

    후기 원문·사진·작성자 닉네임은 수집하지 않는다. 후기 수·별점 같은
    사실 수치와 우리 말 경향 요약, 출처 링크·확인일만 기록한다.
    별점은 실제 평점이 있는 출처만 평가 건수 가중평균해 5점 만점
    소수점 둘째 자리로 표시하고, 구조화 데이터 aggregateRating에는 넣지 않는다.
    배치를 추가할 때는 이 파일 entries에 항목만 늘리면 된다.
    """
    p = ROOT / "data" / "review_summaries.json"
    if not p.exists():
        return {}
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except (ValueError, OSError):
        return {}
    return {int(e["uid"]): e for e in data.get("entries", []) if isinstance(e, dict) and e.get("uid")}

REVIEW_SUMMARIES = load_review_summaries()

def load_spec_overrides():
    """공식 제원으로 확인된 크기 등 교정(data/spec_overrides.json)."""
    p = ROOT / "data" / "spec_overrides.json"
    if not p.exists():
        return {}
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except (ValueError, OSError):
        return {}
    ov = data.get("overrides", {}) if isinstance(data, dict) else {}
    return {int(k): v for k, v in ov.items() if isinstance(v, dict)}

SPEC_OVERRIDES = load_spec_overrides()

def review_summary_section(it):
    rec = REVIEW_SUMMARIES.get(it["uid"])
    if not rec:
        return ""
    rating = rec.get("rating_5")
    rating_count = rec.get("rating_count") or 0
    if isinstance(rating, (int, float)) and rating_count:
        filled = max(0, min(5, round(rating)))
        stars = "★" * filled + "☆" * (5 - filled)
        rating_html = (f'<p class="rs-rating"><span class="rs-stars" aria-hidden="true">{stars}</span> '
                       f'<strong>{rating:.2f} / 5.00</strong> <span>외부 평가 {rating_count:,}건</span></p>')
    else:
        rating_html = '<p class="rs-rating rs-no-rating">별점 없음 · 텍스트 반응만 확인됨</p>'
    def bullets(title, values):
        values = [v for v in (values or []) if v]
        if not values:
            return ""
        lis = "".join(f"<li>{esc(v)}</li>" for v in values)
        return f'<div class="rs-block"><h4>{esc(title)}</h4><ul>{lis}</ul></div>'
    source_rows = []
    for s in rec.get("sources") or []:
        label = f'{esc(s.get("source", "출처"))} {int(s.get("count") or 0):,}건'
        url = safe_url(s.get("url"))
        if url:
            label = f'<a href="{esc(url)}" target="_blank" rel="noopener">{label}</a>'
        source_rows.append(f"<li>{label}</li>")
    sources_html = (f'<div class="rs-block"><h4>출처별 반응 수</h4><ul class="rs-sources">'
                    f'{"".join(source_rows)}</ul></div>') if source_rows else ""
    notes = f'<p class="rs-notes">{esc(rec["notes"])}</p>' if rec.get("notes") else ""
    checked = esc(rec.get("checked_at") or "")
    return (f'<section class="review-summary"><h3>구매자·커뮤니티 반응 요약</h3>'
            f'<p class="rs-lead">쇼핑몰 구매 후기와 커뮤니티 반응을 샐러맨더가 우리 말로 요약한 외부 반응입니다. '
            f'후기 원문·사진은 가져오지 않았고, 아래 샐러맨더 회원 평점·댓글과는 별개입니다.</p>'
            f'{rating_html}'
            f'<div class="rs-grid">'
            f'{bullets("좋다는 반응", rec.get("praise"))}'
            f'{bullets("아쉽다는 반응", rec.get("complaints"))}'
            f'{bullets("배송·판매자 이야기 (제품 평가와 분리)", rec.get("shipping_seller"))}'
            f'{sources_html}</div>{notes}'
            f'<p class="rs-checked">확인일 {checked} · 후기 수와 별점은 확인 시점 기준이며 이후 달라질 수 있습니다.</p></section>')

def official_page_url(it):
    rec = ENRICHMENT.get(it["uid"]) or {}
    credit = it.get("photo_credit") or {}
    link = OFFICIAL_LINKS.get(it["uid"]) or {}
    return (safe_url(rec.get("source_url")) or safe_url(credit.get("page_url"))
            or safe_url(it.get("photo_source_url")) or safe_url(link.get("url")))

def official_page_label(it):
    credit = it.get("photo_credit") or {}
    if credit.get("rights_status") == "removed" or not it.get("image"):
        return "공식 페이지에서 확인"
    return "공식 페이지에서 크게 보기"
def kst_today():
    return datetime.now(timezone(timedelta(hours=9))).date()

# 삭제 uid 등록부: 피규어가 아닌 항목 등을 지울 때 data/deleted_uids.json에 남긴다.
# 삭제된 uid는 재사용하지 않고, 시트/CSV에 행이 되살아나도 빌드에서 항상 제외한다.
def load_deleted_uids():
    p = ROOT / "data" / "deleted_uids.json"
    if not p.exists():
        return {}
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except (ValueError, OSError):
        return {}
    return {int(it["uid"]): it for it in data.get("items", [])}
DELETED_UIDS = load_deleted_uids()

# 사진 순서 교정: 메인 사진이 받침대/박스/부품/특전인 항목은
# data/photo_order_overrides.json에 본체 전신 사진이 1번이 되는 순서를 기록한다.
# 시트 원본 순서와 무관하게 빌드에서 적용되며, 규칙은 docs/photo_policy.md 참고.
def load_photo_order_overrides():
    p = ROOT / "data" / "photo_order_overrides.json"
    if not p.exists():
        return {}
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except (ValueError, OSError):
        return {}
    return {int(k): v.get("order") or [] for k, v in data.items()}

PHOTO_ORDER_OVERRIDES = load_photo_order_overrides()


# 성인 피규어 이중 보호 (docs/adult_policy.md):
# 자기 선언만으로는 청소년보호법상 본인확인 기준에 못 미치므로 완충 장치로
# (1) 목록·갈래 사진 블러 + "성인" 배지, (2) 상세 자기 선언 게이트,
# (3) 성인 상세 noindex + sitemap 제외를 함께 적용한다.
# 분류는 확실한 것만 한다(애매한 항목은 포함하지 않는다). 수동 판정은 data/adult_overrides.json에
# {"overrides": {"<uid>": {"adult": true/false, "reason": "..."}}} 로 남긴다.
ADULT_STRONG = ["캐스트오프", "캐스트 오프", "cast-off", "cast off", "castoff",
                "r-18", "r18", "18금", "18+", "성인용", "성인 전용", "누드",
                "란제리", "속옷", "lingerie", "nude", "adult only"]
ADULT_FALSE_POSITIVE = ["성인식", "바니타스", "캐슬바니아"]

def load_adult_overrides():
    p = ROOT / "data" / "adult_overrides.json"
    if not p.exists():
        return {}
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except (ValueError, OSError):
        return {}
    ov = data.get("overrides", data) if isinstance(data, dict) else {}
    return {int(k): v for k, v in ov.items()}

ADULT_OVERRIDES = load_adult_overrides()

def adult_reason(fields):
    """fields: character/series/memo/english_name/manufacturer/position 등.
    성인으로 분류하면 사유 문자열, 아니면 빈 문자열."""
    text = " ".join(clean(fields.get(k)) for k in
                    ("character", "series", "memo", "english_name")).casefold()
    for fp in ADULT_FALSE_POSITIVE:
        text = text.replace(fp, "")
    for kw in ADULT_STRONG:
        if kw in text:
            return f"성인 키워드 '{kw}'"
    return ""

def classify_adult(it):
    ov = ADULT_OVERRIDES.get(it.get("uid"))
    if ov is not None:
        it["adult"] = bool(ov.get("adult"))
        it["adult_reason"] = ov.get("reason", "수동 판정")
        return it
    reason = adult_reason(it)
    it["adult"] = bool(reason)
    it["adult_reason"] = reason
    return it

def adult_badge_html(it):
    return '<span class="adult-badge">성인</span>' if it.get("adult") else ""

def adult_gate_html(it):
    if not it.get("adult"):
        return ""
    return ('<div class="adult-gate" id="adultGate" role="alertdialog" aria-label="성인 콘텐츠 확인">'
            '<strong>성인 콘텐츠</strong>'
            '<p>이 기록은 성인 피규어입니다. 만 19세 이상만 사진을 볼 수 있습니다.</p>'
            '<button class="btn primary" type="button" id="adultConfirm">성인입니다</button>'
            '<a class="btn" href="../index.html#collection">목록으로 돌아가기</a></div>')

# --- 이름 풀네임/별칭 (docs/name_policy.md) ---
# character는 짧은 원본명(예: 트리나), real_name은 풀 이름(예: 승리의여신니케 트리나 하나비).
# 표시 제목은 display_name(풀 이름)을 쓰고, 짧은 원본명·영문명·검색 키워드는 aliases로
# 남겨 짧게 검색해도 찾을 수 있게 한다. 확실하지 않은 버전/특전 표기는 지어내지 않는다.
SERIES_KO = {"NIKKE": "승리의 여신: 니케", "하츠네 미쿠": "보컬로이드 하츠네 미쿠"}
MAKER_KO = {"GOODSMILE": "굿스마일", "Max Factory": "맥스팩토리", "FuRyu": "후류",
            "FREEing": "프링", "Hobby-sakura": "하비사쿠라", "Hanabee": "하나비",
            "Flare": "플레어", "Medicos": "메디코스", "AMAKUNI": "아마쿠니",
            "Union Creative": "유니온 크리에이티브", "Trieagles studio": "트라이이글스",
            "Design COCO": "디자인코코", "GNFTOYZ": "GNF토이즈", "TAITO": "타이토",
            "SEGA": "세가", "KAIYODO": "카이요도", "Alter": "알터", "APEX": "에이펙스"}

def load_name_overrides():
    p = ROOT / "data" / "name_overrides.json"
    if not p.exists():
        return {}
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except (ValueError, OSError):
        return {}
    ov = data.get("overrides", data) if isinstance(data, dict) else {}
    return {int(k): v for k, v in ov.items()}

NAME_OVERRIDES = load_name_overrides()

def normalize_display_name(name):
    n = re.sub(r"\s+", " ", clean(name))
    n = n.replace("승리의여신니케", "승리의 여신: 니케").replace("승리의 여신 니케", "승리의 여신: 니케")
    n = n.replace("누아루", "누아르").replace("하이퍼바디", "하이퍼 바디")
    n = re.sub(r"\s+ver\.?$", " ver.", n, flags=re.I)
    return n.strip()

def _compact(s):
    return re.sub(r"[\s\-_:·./()\[\]]+", "", str(s or "")).casefold()

def derive_full_name(it):
    ov = NAME_OVERRIDES.get(it.get("uid")) or {}
    if ov.get("full_name"):
        return normalize_display_name(ov["full_name"]), "override"
    char, real = clean(it.get("character")), clean(it.get("real_name"))
    base, basis = char, "character"
    if real and len(real) >= len(char):
        base, basis = real, "real_name"
    base = normalize_display_name(base)
    maker_ko = MAKER_KO.get(clean(it.get("manufacturer")), "")
    # real_name을 골라 판형/제조사 표기가 빠졌으면 캐릭터명에 있던 표기만 되붙인다.
    if basis == "real_name":
        for edition in ("디럭스판", "통상판", "일반판", "호화판"):
            if edition in char and edition not in base:
                base = f"{edition} {base}"
        for token in (maker_ko, "엔소토이즈", "루미너스박스", "GNF"):
            if token and token in char and token not in base:
                base = f"{base} {token}"
    series = clean(it.get("series"))
    series_ko = SERIES_KO.get(series, series)
    # 시리즈 맥락이 빠진 짧은 이름에는 시리즈를 앞에 붙인다 (예: 길로틴 -> 승리의 여신: 니케 길로틴 후류)
    if series_ko and _compact(series_ko) not in _compact(base) and "니케" not in base \
            and "미쿠" not in base and len(base) < 18 \
            and not base.startswith(("넨도로이드", "피그마", "figma")):
        if re.search(r"[가-힣]", series_ko) and "(" not in series_ko:
            base = f"{series_ko} {base}"
            basis += "+series"
            if maker_ko and maker_ko not in base:
                base = f"{base} {maker_ko}"
    return base, basis

def derive_names(items):
    for it in items:
        full, basis = derive_full_name(it)
        it["full_name"] = full
        it["name_basis"] = basis
    counts = Counter(it["full_name"] for it in items)
    for it in items:
        display = it["full_name"]
        if counts[display] > 1:
            maker = MAKER_KO.get(clean(it.get("manufacturer")), clean(it.get("manufacturer")))
            pos = POS_LABEL.get(it.get("position"), clean(it.get("position")))
            parts = [x for x in [maker, pos] if x and _compact(x) not in _compact(display)
                     and not (x == "굿스마일" and display.startswith(("넨도로이드", "피그마")))]
            if parts:
                display = f"{display} ({' · '.join(parts)})"
        it["display_name"] = display
    # 그래도 이름이 완전히 같은 항목은 중복 행 후보라 제목에 번호를 붙이지 않고
    # 카드/상세의 No. 표기로 구분하며, 검수 목록(data/name_audit_*.json)에 남긴다.
        ov = NAME_OVERRIDES.get(it.get("uid")) or {}
        aliases = []
        for cand in [it.get("character"), it.get("real_name"), it["full_name"],
                     it["display_name"], it.get("english_name"), it.get("search_keyword"),
                     it.get("series"), it.get("original_series"),
                     MAKER_KO.get(clean(it.get("manufacturer")), ""),
                     it.get("manufacturer")] + list(it.get("series_aliases") or []) + list(ov.get("aliases") or []):
            cand = clean(cand)
            if cand and cand not in aliases:
                aliases.append(cand)
            compact = cand.replace(" ", "")
            if compact and compact != cand and compact not in aliases:
                aliases.append(compact)
        if "니케" in it["full_name"]:
            for extra in ["승리의여신니케", "니케", "NIKKE"]:
                if extra not in aliases:
                    aliases.append(extra)
        it["aliases"] = aliases
    return items

# 가격 이력: scripts/collect_price_history.py가 매일 쌓는 관측 포인트.
# 상세 페이지에는 무료 공개 구간(최근 PRICE_FREE_DAYS일)만 심고,
# 전체 이력은 프리미엄 회원이 Supabase price_history에서 불러온다(schema4.sql).
PRICE_FREE_DAYS = 30
# 프리미엄 베타: 결제 없이 전체 가격 이력을 무료로 연다. config에서 끌 수 있다.
try:
    PREMIUM_BETA = bool(json.loads(
        (ROOT / "config" / "site_config.json").read_text(encoding="utf-8")
    ).get("premium_beta", True))
except Exception:
    PREMIUM_BETA = True
def load_price_history():
    p = ROOT / "data" / "price_history.jsonl"
    by_uid = defaultdict(list)
    if not p.exists():
        return by_uid
    for line in p.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        try:
            r = json.loads(line)
            by_uid[int(r["uid"])].append(
                {"date": str(r["date"])[:10], "price": int(r["price"]),
                 "kind": r.get("kind", "record"), "source": r.get("source", "")})
        except (ValueError, KeyError, TypeError):
            continue
    for pts in by_uid.values():
        pts.sort(key=lambda x: x["date"])
    return by_uid

PRICE_HISTORY = load_price_history()

def price_history_section(it):
    pts = PRICE_HISTORY.get(it["uid"], [])
    if not pts:
        return ""
    # 프리미엄 베타 기간에는 전체 이력을 무료로 연다(premium_beta).
    # 베타 종료 시 PRICE_FREE_DAYS 구간만 심는 원래 동작으로 돌아간다.
    last_date = date.fromisoformat(pts[-1]["date"])
    free = [p for p in pts
            if (last_date - date.fromisoformat(p["date"])).days <= PRICE_FREE_DAYS]
    shown = pts if PREMIUM_BETA else free
    payload = {"uid": it["uid"], "points": shown, "total": len(pts),
               "from": pts[0]["date"], "beta": PREMIUM_BETA}
    return f"""<section class="price-history">
<h3>가격 변동 · Price History</h3>
<p class="pc-lead">발매가 관측 이력입니다. 매일 스냅샷을 쌓아 주식 차트처럼 보여 줍니다.</p>
<div class="pc-box" data-price-chart="{esc(json.dumps(payload, ensure_ascii=False))}"></div>
</section>"""
def is_new_item(registered_at):
    try:
        reg = date.fromisoformat(str(registered_at)[:10])
    except ValueError:
        return False
    today_kst = datetime.now(timezone(timedelta(hours=9))).date()
    return 0 <= (today_kst - reg).days <= NEW_BADGE_DAYS
def new_badge_html(it):
    return '<span class="new-badge">NEW</span>' if it.get("is_new") else ""

def enrichment_section(it):
    """검수 확정된 보강 제원·공식 사진 갤러리. 미확정 uid는 빈 문자열."""
    rec = ENRICHMENT.get(it["uid"])
    if not rec:
        return ""
    off = rec.get("official") or {}
    price = off.get("price_raw") or (
        f"{off['price']:,} {off.get('price_currency') or ''}".strip()
        if isinstance(off.get("price"), (int, float)) else "")
    release = off.get("original_release_month") or off.get("release_month") or ""
    rerelease = ", ".join(off.get("rerelease_months") or [])
    rows = [("공식 제목", off.get("title")), ("공식 시리즈", off.get("series_official")),
            ("공식 제조사", off.get("manufacturer_official")),
            ("공식 가격", price), ("공식 발매월", release),
            ("재판월", rerelease),
            ("높이", f"{off['height_mm']}mm" if off.get("height_mm") else ""),
            ("스케일", off.get("scale_ratio")), ("소재", off.get("material")),
            ("원형", off.get("sculptor")), ("협력", off.get("cooperation")),
            ("사양", off.get("specifications")), ("JAN", off.get("jan")),
            ("저작권 표기", off.get("copyright"))]
    spec = "".join(f"<div><dt>{esc(k)}</dt><dd>{esc(v)}</dd></div>"
                   for k, v in rows if v not in (None, ""))
    imgs = [i for i in (rec.get("images") or []) if i.get("source_url")]
    attribution = next((i.get("attribution") for i in imgs if i.get("attribution")), "")
    source = safe_url(rec.get("source_url"))
    credit = esc(attribution) if attribution else "제조사 공식 제품 페이지"
    if source:
        credit += (f' · <a href="{esc(source)}" target="_blank" rel="noopener">'
                   f'공식 페이지에서 크게 보기</a>')
    return f"""<section class="enrichment">
<h3>공식 제원 · Official Specifications</h3>
<dl class="spec">{spec}</dl>
<div class="photo-credit"><span class="eyebrow">사진 출처 · Photo Credit</span>{credit}
<span class="takedown">이 사이트에는 식별용 작은 썸네일만 게시합니다. 사진·정보의 권리는 각 제조사와 원작 권리자에게 있습니다.</span></div>
</section>"""

def analytics_snippet(cfg):
    """개인정보 친화 분석(GoatCounter, 쿠키리스·무료).
    config/site_config.json의 goatcounter_code에 계정 코드를 넣으면 켜진다.
    비어 있으면 아무것도 넣지 않는다. 설정법: docs/monetization.md"""
    code = clean(cfg.get("goatcounter_code"))
    if not code or not re.match(r"^[a-z0-9-]+$", code):
        return ""
    return (f'<script data-goatcounter="https://{code}.goatcounter.com/count" '
            f'async src="//gc.zgo.at/count.js"></script>')

def adsense_head(cfg):
    """AdSense 소유권 확인·광고 로더. config의 adsense_client가 있으면
    전 페이지 <head>에 넣는다(2026-12-19 salamanderfigure.co.kr 신청).
    자동 광고는 AdSense 콘솔에서 꺼 둔 상태이고, 슬롯 광고는
    adsense_enabled+슬롯 ID가 생길 때 ad_slot이 같은 로더를 쓴다."""
    client = clean(cfg.get("adsense_client"))
    if not re.match(r"^ca-pub-\d+$", client):
        return ""
    return (f'<script async src="https://pagead2.googlesyndication.com/pagead/js/'
            f'adsbygoogle.js?client={esc(client)}" crossorigin="anonymous"></script>')

def member_scripts(prefix="", community=False):
    if not SUPABASE:
        return ""
    out = (f'<script src="{prefix}assets/member-config.js"></script>\n'
           f'<script src="{prefix}assets/member.js?v={ASSET_V}" data-prefix="{prefix}"></script>')
    if community:
        out += f'\n<script src="{prefix}assets/community.js?v={ASSET_V}"></script>'
    return out

def pwa_head(prefix=""):
    """PWA manifest·아이콘·테마 색상. manifest/sw.js/offline.html은 static/에서
    사이트 루트로 복사된다. prefix는 페이지 깊이만큼의 ../ 반복."""
    return (f'<link rel="manifest" href="{prefix}manifest.webmanifest">\n'
            f'<meta name="theme-color" content="#1B1710">\n'
            f'<meta name="mobile-web-app-capable" content="yes">\n'
            f'<meta name="apple-mobile-web-app-capable" content="yes">\n'
            f'<meta name="apple-mobile-web-app-title" content="샐러맨더">\n'
            f'<meta name="apple-mobile-web-app-status-bar-style" content="default">\n'
            f'<link rel="icon" href="{prefix}favicon.ico" sizes="any">\n'
            f'<link rel="icon" type="image/png" sizes="96x96" href="{prefix}favicon.png">\n'
            f'<link rel="icon" type="image/png" sizes="192x192" href="{prefix}assets/icons/favicon-192.png">\n'
            f'<link rel="apple-touch-icon" href="{prefix}assets/icons/apple-touch-icon.png">')

def pwa_script(prefix=""):
    return (f'<script src="{prefix}assets/pwa.js?v={ASSET_V}" defer></script>\n'
            f'<script src="{prefix}assets/lightbox.js?v={ASSET_V}" defer></script>')

def esc(s): return html.escape(str(s if s is not None else ""), quote=True)
def to_int(s):
    s = re.sub(r"[^0-9-]", "", str(s or ""))
    try: return int(s)
    except ValueError: return None

REQUIRED_CSV_HEADERS = {
    0: {"id", "uid"},
    1: {"manufacturer"},
    2: {"series"},
    3: {"character"},
    4: {"scale"},
    5: {"original_price"},
    8: {"image"},
    10: {"category"},
    13: {"year", "release_date"},
    19: {"제휴링크", "affiliate_link"},
}

def validate_sheet_rows(rows, source):
    """게시 CSV가 FIGURE-DB의 DB 탭인지 확인한다.

    다른 탭(예: 사용설명서)을 게시하면 헤더와 uid 행이 맞지 않으므로,
    잘못된 데이터로 빌드하지 않도록 여기서 명확히 거부한다.
    """
    if not rows or len(rows) < 2:
        raise ValueError(f"{source}: 데이터 행이 없습니다")
    header = [clean(value).lstrip("\ufeff").casefold() for value in rows[0]]
    if len(header) < len(FIELDS):
        raise ValueError(
            f"{source}: 헤더 열이 {len(header)}개뿐입니다"
            f"(DB 탭은 {len(FIELDS)}개 필요)")
    mismatches = []
    for index, accepted in REQUIRED_CSV_HEADERS.items():
        actual = header[index] if index < len(header) else ""
        if actual not in accepted:
            expected = "/".join(sorted(accepted))
            mismatches.append(f"{index + 1}열은 {expected!r}여야 하는데 {actual!r}입니다")
    if mismatches:
        raise ValueError(f"{source}: DB 탭 헤더가 아닙니다 — " + "; ".join(mismatches))

    body = [row for row in rows[1:] if any(clean(value) for value in row)]
    numeric_uid_rows = sum(
        1 for row in body
        if row and re.fullmatch(r"\d+", clean(row[0])))
    if numeric_uid_rows < 100 or numeric_uid_rows < len(body) * 0.9:
        raise ValueError(
            f"{source}: 숫자 uid 행이 {numeric_uid_rows}/{len(body)}개뿐입니다"
            " — DB 탭이 아닌 것으로 보입니다")

def load_snapshot_rows(snapshot_path):
    data = json.loads(Path(snapshot_path).read_text(encoding="utf-8"))
    rows = data["values"]
    validate_sheet_rows(rows, "저장소 스냅샷")
    return rows

def load_rows(args):
    if args.csv_url or args.csv:
        source = "SHEET_CSV_URL" if args.csv_url else f"CSV 파일({args.csv})"
        try:
            if args.csv_url:
                url = os.environ.get("SHEET_CSV_URL", "")
                if not url:
                    raise ValueError("SHEET_CSV_URL 환경변수가 없습니다")
                text = urllib.request.urlopen(url, timeout=60).read().decode("utf-8-sig")
                rows = list(csv.reader(io.StringIO(text)))
            else:
                with open(args.csv, encoding="utf-8-sig", newline="") as f:
                    rows = list(csv.reader(f))
            validate_sheet_rows(rows, source)
        except Exception as exc:
            print(
                f"::warning title=SHEET_CSV_URL 검증 실패::"
                f"{exc} 저장소 스냅샷({args.snapshot})으로 폴백해 빌드를 계속합니다. "
                "게시 CSV가 FIGURE-DB의 DB 탭을 가리키는지 확인하세요.",
                file=sys.stderr)
            rows = load_snapshot_rows(args.snapshot)
    else:
        rows = load_snapshot_rows(args.snapshot)
    header, body = rows[0], rows[1:]
    items = []
    for r in body:
        r = list(r) + [""] * (len(FIELDS) - len(r))
        d = dict(zip(FIELDS, r[:len(FIELDS)]))
        if not clean(d["uid"]) and not clean(d["character"]):
            continue
        if to_int(d["uid"]) in DELETED_UIDS:
            continue
        raw_images = [x.strip() for x in clean(d["image"]).split(",") if x.strip()]
        external_images = [x for x in raw_images if x.startswith(("http://", "https://"))]
        images = [x + ".jpg" for x in raw_images if not x.startswith(("http://", "https://"))]
        override = PHOTO_ORDER_OVERRIDES.get(to_int(d["uid"]))
        if override and set(override) == set(images):
            images = list(override)
        reg = REGISTERED_NEW.get(to_int(d["uid"]), {})
        for u in reg.get("images") or []:
            if u not in external_images:
                external_images.append(u)
        photo_source_url = reg.get("source_url", "")
        photo_attribution = reg.get("attribution", "")
        if not images and not external_images:
            # 사진이 비어 있는 기존 항목은 검수 확정된 도감 보강 공식 사진을
            # 목록 썸네일·상세 메인에도 쓴다(상세 보강 갤러리와 같은 사진·출처).
            enr = ENRICHMENT.get(to_int(d["uid"])) or {}
            enr_imgs = [i for i in (enr.get("images") or [])
                        if clean(i.get("source_url")).startswith(("http://", "https://"))]
            if enr_imgs:
                external_images = [clean(i["source_url"]) for i in enr_imgs[:3]]
                photo_source_url = clean(enr.get("source_url")) or clean(enr_imgs[0].get("page_url"))
                photo_attribution = clean(enr_imgs[0].get("attribution"))
        uid = to_int(d["uid"])
        # 공식 발매월로 확정된 교정(data/spec_overrides.json의 release_date)은
        # 시트 값 위에 덮어쓴다. 국내 입고/발송 예정월만으로는 바꾸지 않는다.
        release_date = clean((SPEC_OVERRIDES.get(uid) or {}).get("release_date")
                             or d["release_date"])
        year = release_date[:4]
        original_series = clean(d["series"])
        series = canonical_series(original_series, uid)
        items.append({
            "uid": uid,
            "manufacturer": clean(d["manufacturer"]), "series": series,
            "original_series": original_series,
            "series_aliases": series_aliases_for(series, original_series),
            "character": clean(d["character"]),
            "scale": clean((SPEC_OVERRIDES.get(uid) or {}).get("scale") or d["scale"]),
            "original_price": to_int(d["original_price"]),
            "limited": clean(d["limited"]).upper() == "TRUE",
            "position": clean(d["position"]), "images": images,
            "external_images": external_images,
            "registered_at": reg.get("registered_at", ""),
            "is_new": is_new_item(reg.get("registered_at", "")),
            "photo_source_url": photo_source_url,
            "photo_attribution": photo_attribution,
            "memo": clean(d["memo"]), "category": canonical_category(d["category"]),
            "image_page": to_int(d["image_page"]), "real_name": clean(d["real_name"]),
            "release_date": release_date,
            "year": int(year) if year.isdigit() else None,
            "search_keyword": clean(d["search_keyword"]),
            "donor": clean(d["donor"]), "english_name": clean(d["english_name"]),
            "_affiliate_link": clean(d["affiliate_link"]),
            "_mania_price_raw": clean(d["mania_price_raw"]),
        })
    derive_names(items)
    for it in items:
        classify_adult(it)
    return header, items

def norm_key(s):
    return re.sub(r"[\s\-_·./()]+", "", str(s)).casefold()

def normalization_suggestions(items):
    out = {}
    for field in ["series", "manufacturer", "category", "position"]:
        groups = defaultdict(Counter)
        for it in items:
            v = it[field]
            if v: groups[norm_key(v)][v] += 1
        sugg = []
        for key, counter in sorted(groups.items()):
            if len(counter) > 1:
                canonical = counter.most_common(1)[0][0]
                sugg.append({"suggested_canonical": canonical,
                             "variants": dict(counter.most_common()),
                             "note": "공백/대소문자만 다른 표기. 자동 합치기 전에 승인 필요"})
        out[field] = sugg
    # 제조사 오타 후보 (편집 유사도) — 제안만 하고 합치지 않는다
    makers = Counter(it["manufacturer"] for it in items if it["manufacturer"])
    cand = []
    names = sorted(makers)
    for i, a in enumerate(names):
        for b in names[i+1:]:
            if norm_key(a) == norm_key(b): continue
            ratio = difflib.SequenceMatcher(None, a.casefold(), b.casefold()).ratio()
            if ratio >= 0.72:
                cand.append({"pair": [a, b], "counts": [makers[a], makers[b]],
                             "similarity": round(ratio, 3),
                             "note": "오타 후보. 사람이 확인 후 매핑 파일에 추가할 것"})
    out["manufacturer_typo_candidates"] = sorted(cand, key=lambda x: -x["similarity"])
    return out

def validate(items, images_dir):
    uids = [it["uid"] for it in items]
    uid_counter = Counter(uids)
    files = set()
    if images_dir and Path(images_dir).is_dir():
        files = {p.name for p in Path(images_dir).iterdir()
                 if p.is_file() and p.suffix.lower() in (".jpg", ".jpeg", ".png", ".webp")}
    if not files:
        # GitHub Actions처럼 원본 JPG 폴더가 없는 환경: 최적화 WebP 존재 여부로
        # 없는 사진을 판정한다. 이게 없으면 없는 사진이 깨진 이미지로 게시된다.
        thumb_dir = ROOT / "optimized_images" / "thumb"
        if thumb_dir.is_dir():
            files = {p.stem + ".jpg" for p in thumb_dir.glob("*.webp")}
    referenced = [img for it in items for img in it["images"]]
    ref_set = set(referenced)
    dup_key = Counter((it["manufacturer"], it["series"], it["character"], it["scale"]) for it in items)
    report = {
        "total_items": len(items),
        "uid_min": min([u for u in uids if u is not None], default=None),
        "uid_max": max([u for u in uids if u is not None], default=None),
        "uid_missing_values": [it["character"] for it in items if it["uid"] is None],
        "uid_duplicates": sorted([u for u, c in uid_counter.items() if c > 1 and u is not None]),
        "uid_gaps": sorted(set(range(min(uids), max(uids) + 1)) - set(uids)) if uids and None not in uids else [],
        "items_without_image": [it["uid"] for it in items if not it["images"] and not it.get("external_images")],
        "referenced_images": len(referenced),
        "referenced_unique_images": len(ref_set),
        "missing_image_files": sorted(ref_set - files) if files else [],
        "orphan_image_files": sorted(files - ref_set) if files else [],
        "image_files_on_disk": len(files),
        "duplicate_rows": [{"key": list(k), "count": c} for k, c in sorted(dup_key.items()) if c > 1],
        "duplicate_row_groups": sum(1 for c in dup_key.values() if c > 1),
        "duplicate_row_excess": sum(c - 1 for c in dup_key.values() if c > 1),
        "empty_fields": {f: sum(1 for it in items if not it.get(f))
                         for f in ["manufacturer","series","character","category","release_date","real_name"]},
        "mania_price_nonempty": sum(1 for it in items if it["_mania_price_raw"]),
        "affiliate_link_mismatches": [
            {"uid": it["uid"], "link": it["_affiliate_link"]}
            for it in items
            if it["_affiliate_link"] and not it["_affiliate_link"].endswith(f"/figures/{it['uid']}.html")
        ],
    }
    report["affiliate_link_mismatch_count"] = len(report["affiliate_link_mismatches"])
    return report

def legacy_maps(items):
    # 옛 주소 매핑은 삭제·추가로 다시 번호를 매기면 안 된다(공유 링크가 다른
    # 피규어를 열게 됨). 기존 data/legacy_id_map.json을 동결본으로 쓰고,
    # 삭제된 uid로 가는 매핑만 빼고, 동결본에 없는 새 uid만 uid-1로 추가한다.
    live = {it["uid"] for it in items}
    frozen = {}
    p = ROOT / "data" / "legacy_id_map.json"
    if p.exists():
        try:
            frozen = json.loads(p.read_text(encoding="utf-8"))
        except (ValueError, OSError):
            frozen = {}
    old_items = {k: v for k, v in (frozen.get("old_items") or {}).items() if v in live}
    old_query = {k: v for k, v in (frozen.get("old_query_id") or {}).items() if v in live}
    if not old_items:
        old_items = {str(it["uid"] - 1): it["uid"] for it in items}
    else:
        known = set(old_items.values())
        for it in items:
            if it["uid"] not in known and str(it["uid"] - 1) not in old_items:
                old_items[str(it["uid"] - 1)] = it["uid"]
    return {"old_items": old_items, "old_query_id": old_query}

# --- 사진 출처 표기 (docs/photo_policy.md) ---
# 게시 데이터의 출처는 data/photo_credits.json 사이드카가 담당한다.
# 수집 후보(candidates.jsonl images[])·보강 스테이징(enrich_official.py images[])의
# source_url/page_url/attribution/rights_status/source_type 를 승인 시 이 파일로 옮긴다.
# 사이드카에 없는 기존 사진은 제조사 공식 제품 사진으로 표기한다.
PHOTO_CREDIT_FIELDS = ("manufacturer", "source_url", "page_url", "attribution",
                       "rights_status", "source_type")
PUBLISHABLE_RIGHTS = {"official", "press", "licensed", "user_submitted"}

def safe_url(u):
    u = clean(u)
    return u if re.match(r"^https?://", u) else ""

def load_photo_credits(path=None):
    p = Path(path) if path else ROOT / "data" / "photo_credits.json"
    if not p.exists():
        return {}
    data = json.loads(p.read_text(encoding="utf-8"))
    credits = data.get("credits", data) if isinstance(data, dict) else {}
    return {str(k): v for k, v in credits.items() if isinstance(v, dict)}

def resolve_photo_credit(it, entry):
    """항목 1건의 게시용 출처 dict. entry 없으면 기존 사진 기본값."""
    entry = entry or {}
    credit = {f: clean(entry.get(f)) for f in PHOTO_CREDIT_FIELDS}
    credit["manufacturer"] = credit["manufacturer"] or it["manufacturer"]
    credit["source_url"] = safe_url(credit["source_url"])
    credit["page_url"] = safe_url(credit["page_url"])
    if not entry:
        credit["rights_status"] = "legacy_official"
        credit["source_type"] = "official_page"
        if it.get("external_images"):
            credit["attribution"] = credit["attribution"] or clean(it.get("photo_attribution"))
            credit["page_url"] = credit["page_url"] or safe_url(it.get("photo_source_url"))
            credit["source_url"] = credit["source_url"] or safe_url(it["external_images"][0])
    per_image = {}
    for name, sub in (entry.get("images") or {}).items():
        if isinstance(sub, dict):
            per_image[name] = {f: clean(sub.get(f)) for f in PHOTO_CREDIT_FIELDS}
            per_image[name]["source_url"] = safe_url(per_image[name]["source_url"])
            per_image[name]["page_url"] = safe_url(per_image[name]["page_url"])
    if per_image:
        credit["images"] = per_image
    return credit

def apply_photo_credits(items, credits):
    """출처를 항목에 붙이고, 삭제(removed) 지정 사진을 게시 목록에서 뺀다.
    반환: (사이드카 적용 건수, 경고 목록)"""
    applied, warnings = 0, []
    for it in items:
        entry = credits.get(str(it["uid"]))
        credit = resolve_photo_credit(it, entry)
        it["photo_credit"] = credit
        if entry:
            applied += 1
            rights = credit["rights_status"]
            if rights and rights not in PUBLISHABLE_RIGHTS | {"removed"}:
                warnings.append(f"uid {it['uid']}: rights_status={rights!r} — 게시 조건 미충족, 검수 필요")
            if rights in PUBLISHABLE_RIGHTS and not (credit["source_url"] or credit["page_url"]):
                warnings.append(f"uid {it['uid']}: 출처 URL 없음 — 수집/보강 사진은 출처 URL 없이 게시 금지")
        removed = set()
        if credit["rights_status"] == "removed":
            # 원본 파일이 없어 available에서 빠진 사진도 게시본에서 제외한다.
            removed = set(it["images"])
        for name, sub in (credit.get("images") or {}).items():
            if sub.get("rights_status") == "removed":
                removed.add(name)
        if removed:
            it["removed_images"] = sorted(removed)
            it["available_images"] = [im for im in it["available_images"] if im not in removed]
        if credit["rights_status"] == "removed":
            # 외부 호스팅 사진도 게시하지 않는다 (placeholder로 대체).
            it["external_images"] = []
    unknown_uids = sorted(set(credits) - {str(it["uid"]) for it in items})
    if unknown_uids:
        warnings.append(f"photo_credits.json에 없는 uid: {unknown_uids}")
    return applied, warnings

def photo_credit_html(it, cfg):
    """상세 갤러리 아래 출처 표기 영역."""
    credit = it.get("photo_credit") or resolve_photo_credit(it, None)
    maker = credit["manufacturer"] or "제조사"
    takedown = (f'<span class="takedown">사진·정보의 권리는 각 제조사와 원작 권리자에게 있습니다. '
                f'삭제·수정 요청은 <a href="../report.html?uid={it["uid"]}">제보하기</a>로 '
                f'등록 번호(No.{it["uid"]})와 함께 보내 주세요. 확인 후 지체 없이 조치합니다.</span>')
    if credit["rights_status"] == "removed":
        body = "제조사 정책에 따라 사진을 게시하지 않습니다."
        page_url = official_page_url(it)
        if page_url:
            body += (f' · <a href="{esc(page_url)}" target="_blank" rel="noopener">'
                     f'{official_page_label(it)}</a>')
        return (f'<div class="photo-credit"><span class="eyebrow">사진 출처 · Photo Credit</span>'
                f'{body}{takedown}</div>')
    if credit["attribution"]:
        body = esc(credit["attribution"])
        if not body.startswith(("사진", "출처")):
            body = "사진: " + body
    else:
        kind = {"press": "보도자료 사진", "shop": "판매처 제공 사진",
                "user_submitted": "제보 사진"}.get(credit["source_type"], "공식 제품 사진")
        body = f"사진: {esc(maker)} {kind}"
    links = []
    page_url = official_page_url(it)
    if page_url:
        links.append(f'<a href="{esc(page_url)}" target="_blank" rel="noopener">{official_page_label(it)}</a>')
    if links:
        body += " · 출처: " + " / ".join(links)
    return (f'<div class="photo-credit"><span class="eyebrow">사진 출처 · Photo Credit</span>'
            f'{body}{takedown}</div>')

def site_header(cfg, total, prefix="", inline_theme=True):
    onclick = (" onclick=\"var t=document.documentElement.dataset.theme==='dark'?'light':'dark';"
               "localStorage.setItem('theme',t);document.documentElement.dataset.theme=t;"
               "this.textContent=t==='dark'?'라이트 모드':'다크 모드'\"") if inline_theme else ""
    theme_btn = f'<button class="theme-btn" id="darkBtn" type="button"{onclick}>다크 모드</button>'
    return f"""<div class="topbar"><div class="wrap">
<span>SALAMANDER <span class="dot">●</span> Figure Archive</span>
<span>등록 피규어 {total:,}점 · 발매가 기준</span>
</div></div>
<header><div class="wrap masthead">
<a class="logo" href="{prefix}index.html">샐러맨더<small>피규어 아카이브 · Nendoroid · Figma · Scale</small></a>
<nav class="main">
<a href="{prefix}index.html#collection">피규어 목록</a>
<a href="{prefix}new.html">신제품</a>
<a href="{prefix}events.html">행사</a>
<a href="{prefix}browse/index.html">카테고리</a>
<a href="{prefix}board.html">커뮤니티</a>
</nav>
<span class="auth-slot" data-auth-slot data-prefix="{prefix}"></span>
{theme_btn}
</div></header>"""

def site_footer(cfg, total, prefix=""):
    form_link = f'<a href="{prefix}report.html">제보하기</a>'
    return f"""<footer><div class="wrap">
<span class="flogo">샐러맨더 <small>피규어 아카이브</small></span>
<span>넨도로이드·피그마·스케일 피규어 {total:,}점 아카이브<br>발매가는 발매 당시 가격(일부 환산 참고가)이며 현재 중고 시세는 아닙니다.</span>
<span class="spacer"></span>
<span>사진은 각 제조사 공식 제품 사진이며 출처는 상세 페이지에 표기합니다.<br>
이미지와 정보의 권리는 각 제조사와 원작 권리자에게 있습니다.<br>
삭제·수정 요청은 {form_link}로 등록 번호와 함께 보내 주세요.<br>
<a href="{prefix}app.html">앱 설치</a> · <a href="{prefix}premium.html">프리미엄 베타</a> · <a href="{prefix}guide/genuine.html">정품 확인 가이드</a> · <a href="{prefix}terms.html">이용약관</a> · <a href="{prefix}privacy.html">개인정보처리방침</a> · <a href="{prefix}delete-account.html">계정 삭제 요청</a> · <a href="{prefix}mypage.html">마이페이지</a></span>
</div></footer>"""

# --- 광고 자리 (docs/community_ads_plan.md 5절, docs/seo_promo.md) ---
# 배치 원칙: 목록 24개마다 1칸(app.js), 상세 스펙 아래 1개, 히어로·댓글 사이 금지,
# 팝업 없음, "광고" 라벨 + 고정 높이 예약.
# 지금은 자체 배너(신제품·커뮤니티 안내)로 채운다. 커스텀 도메인 + AdSense 승인 후
# config/site_config.json에 "adsense_enabled": true와 "adsense_slots": {"detail": "슬롯ID",
# "list": "슬롯ID"}를 넣으면 같은 자리가 AdSense 단위로 교체된다.
HOUSE_BANNERS = [
    ("신제품 발표 정보", "오늘 발표된 피규어를 한곳에서 확인하세요",
     "매시간 수집되는 제조사 발표 정보를 검수 전 단계로 먼저 공개합니다.", "new.html", "신제품 보러 가기"),
    ("커뮤니티 안내", "내 컬렉션을 기록하고 자랑하세요",
     "회원가입 후 보유·위시리스트를 기록하고, 게시판에서 수집 이야기를 나눌 수 있습니다.", "board.html", "커뮤니티 가기"),
    ("행사 캘린더", "지금 열리는 팝업·페어 한눈에",
     "국내 피규어·굿즈 팝업스토어와 페어 일정을 공식 출처와 함께 모았습니다.", "events.html", "행사 보러 가기"),
    ("프리미엄 베타", "가격 변동 그래프 전체 기간, 지금 무료 베타",
     "발매가 이력과 발매·가격 알림을 베타 기간 동안 결제 없이 열어 둡니다.", "premium.html", "프리미엄 베타 보기"),
]

def ad_slot(cfg, slot="detail", prefix="", variant=0):
    """광고 자리 1칸. AdSense 활성화 전에는 자체 배너 placeholder."""
    client = cfg.get("adsense_client", "")
    slot_id = (cfg.get("adsense_slots") or {}).get(slot, "")
    if cfg.get("adsense_enabled") and client and slot_id:
        return (f'<aside class="ad-slot" data-ad-slot="{esc(slot)}" aria-label="광고">'
                f'<span class="ad-label">광고</span>'
                f'<ins class="adsbygoogle" style="display:block" data-ad-client="{esc(client)}" '
                f'data-ad-slot="{esc(slot_id)}" data-ad-format="auto" '
                f'data-full-width-responsive="true"></ins></aside>'
                f'<script>(adsbygoogle=window.adsbygoogle||[]).push({{}})</script>')
    eyebrow, title, body, href, cta = HOUSE_BANNERS[variant % len(HOUSE_BANNERS)]
    return (f'<aside class="ad-slot house" data-ad-slot="{esc(slot)}" aria-label="광고">'
            f'<span class="ad-label">광고 · 자체 안내</span>'
            f'<span class="eyebrow">{esc(eyebrow)}</span>'
            f'<strong>{esc(title)}</strong><p>{esc(body)}</p>'
            f'<a class="btn" href="{prefix}{esc(href)}">{esc(cta)} →</a></aside>')

def official_store_html(it, cfg):
    """정품 취급이 확실한 공식 스토어 링크 자리.
    가품 위험이 있는 마켓플레이스 제휴는 넣지 않는다. 공식 제품 페이지
    (보강 데이터)와 config의 official_stores(제조사별 공식 스토어 검색
    주소, 제휴 계약 시 여기에 등록)만 연결한다."""
    links = []
    official_url = official_page_url(it)
    if official_url:
        links.append(f'<a class="shop official" target="_blank" rel="noopener" '
                     f'href="{esc(official_url)}">{official_page_label(it)}</a>')
    store = (cfg.get("official_stores") or {}).get(it["manufacturer"]) or {}
    if store.get("url"):
        q = urllib.request.quote(it["english_name"] or it["character"])
        links.append(f'<a class="shop official" target="_blank" rel="sponsored noopener" '
                     f'href="{esc(store["url"].format(q=q))}">{esc(store.get("name") or "공식 스토어")}에서 보기</a>')
    if not links:
        return ('<p class="sample-note">공식 스토어 링크는 정품 취급이 확인된 곳만 연결합니다. '
                '아래 쇼핑 검색 결과는 판매자마다 정품 여부가 다를 수 있으니 '
                '<a href="../guide/genuine.html">정품 확인 가이드</a>를 참고하세요.</p>')
    return f'<div class="shops official-shops">{"".join(links)}</div>'

def seo_head(cfg, title, description, canonical, og_type="website", og_image="", og_image_alt="", noindex=False):
    """공통 메타·OG·트위터 카드. OG 이미지 규칙은 docs/seo_promo.md.
    네이버 서치어드바이저 소유확인 태그는 config/site_config.json의
    naver_site_verification 값으로 전 페이지 head에 넣는다."""
    naver = clean(cfg.get("naver_site_verification"))
    naver_tag = (f'<meta name="naver-site-verification" content="{esc(naver)}">\n'
                 if re.match(r"^[a-f0-9]+$", naver) else "")
    img = (f'<meta property="og:image" content="{esc(og_image)}">\n'
           f'<meta property="og:image:alt" content="{esc(og_image_alt or title)}">\n'
           f'<meta name="twitter:card" content="summary">\n'
           f'<meta name="twitter:image" content="{esc(og_image)}">\n') if og_image else \
          '<meta name="twitter:card" content="summary">\n'
    robots = '<meta name="robots" content="noindex,nofollow">\n' if noindex else ""
    return (f'{naver_tag}{robots}'
            f'<meta name="description" content="{esc(description)}">\n'
            f'<link rel="canonical" href="{esc(canonical)}">\n'
            f'<meta property="og:site_name" content="샐러맨더 — 피규어 아카이브">\n'
            f'<meta property="og:locale" content="ko_KR">\n'
            f'<meta property="og:title" content="{esc(title)}">\n'
            f'<meta property="og:description" content="{esc(description)}">\n'
            f'<meta property="og:type" content="{esc(og_type)}">\n'
            f'<meta property="og:url" content="{esc(canonical)}">\n'
            f'{img}'
            f'<meta name="twitter:title" content="{esc(title)}">\n'
            f'<meta name="twitter:description" content="{esc(description)}">')

def json_ld(data):
    return ('<script type="application/ld+json">'
            + json.dumps(data, ensure_ascii=False).replace("</", "<\\/")
            + "</script>")


# --- 같은 캐릭터의 다른 버전 연결 ---
# character 필드에는 제품 라인·번호·시리즈·버전 표기가 섞여 있어 그대로 묶으면
# 놓치는 버전이 많다. 확실한 경우만 잇는다: (1) 캐릭터명/영문명 완전일치,
# (2) 같은 canonical 시리즈 안에서 제품 표기를 뺀 캐릭터 핵심 토큰이 상대
# 제품명에 모두 들어감, (3) 핵심 첫 토큰(캐릭터명)이 같음. 애매하면 잇지 않는다.
CHARACTER_STOP_TOKENS = {
    "넨도로이드", "넨도로이드돌", "넨도로이드모어", "피그마", "figma", "팝업퍼레이드",
    "pop", "up", "parade", "스케일", "프라모델", "하이퍼", "바디", "hyper", "body",
    "ver", "버전", "에디션", "edition", "dx", "basic", "베이직", "일반판", "통상판",
    "디럭스판", "호화판", "한정판", "재판", "굿스마일", "맥스팩토리", "후류", "프링",
    "세가", "타이토", "메디코스", "알터", "에이펙스", "보컬로이드", "시리즈",
    "주인공", "the", "of", "and",
}

def _name_tokens(value):
    return [t.casefold() for t in re.findall(r"[0-9A-Za-z가-힣]+", str(value or ""))]

def character_core_tokens(it):
    series_tokens = set(_name_tokens(it.get("series"))) | set(_name_tokens(it.get("original_series")))
    # 시리즈를 붙여 쓴 제품명 토큰(예: 귀멸의칼날, 하츠네미쿠)도 제거한다.
    series_tokens |= {_compact(it.get("series")), _compact(it.get("original_series"))}
    maker_tokens = set(_name_tokens(it.get("manufacturer")))
    maker_tokens.add(_compact(MAKER_KO.get(clean(it.get("manufacturer")), "")))
    out = []
    for token in _name_tokens(it.get("character")):
        if token in CHARACTER_STOP_TOKENS or token in series_tokens or token in maker_tokens:
            continue
        if token.isdigit() or re.fullmatch(r"(sp|ex)?\d+[a-z]?", token):
            continue
        out.append(token)
    return out

def character_related_map(items):
    """uid -> 같은 캐릭터의 다른 버전 목록(최대 8, 확실한 연결만)."""
    by_character = defaultdict(list)
    by_english = defaultdict(list)
    by_series = defaultdict(list)
    cores = {}
    for it in items:
        cores[it["uid"]] = character_core_tokens(it)
        if _compact(it.get("character")):
            by_character[_compact(it.get("character"))].append(it)
        if _compact(it.get("english_name")):
            by_english[_compact(it.get("english_name"))].append(it)
        by_series[it["series"]].append(it)
    out = {}
    by_uid = {x["uid"]: x for x in items}
    for it in items:
        scored = {}
        def add(other, score):
            if other["uid"] == it["uid"]:
                return
            scored[other["uid"]] = max(score, scored.get(other["uid"], 0))
        for other in by_character.get(_compact(it.get("character")), []):
            add(other, 100)
        for other in by_english.get(_compact(it.get("english_name")), []):
            add(other, 95)
        core = cores[it["uid"]]
        if core and len(core) <= 3 and sum(len(t) for t in core) >= 2:
            for other in by_series.get(it["series"], []):
                if other["uid"] == it["uid"]:
                    continue
                other_tokens = set(_name_tokens(other.get("display_name"))) | set(_name_tokens(other.get("character")))
                other_core = cores[other["uid"]]
                if set(core) <= other_tokens:
                    add(other, 80)
                elif (len(core[0]) >= 2 and other_core and other_core[0] == core[0]
                      and core[0] not in CHARACTER_STOP_TOKENS):
                    add(other, 70)
        ranked = sorted(scored.items(),
                        key=lambda kv: (-kv[1], abs(kv[0] - it["uid"]), kv[0]))
        out[it["uid"]] = [by_uid[uid] for uid, _score in ranked[:8]]
    return out

def related_card_html(x):
    thumb = item_thumbnail_rel(x)
    if thumb:
        img = f'<img loading="lazy" src="{esc("../" + thumb)}" alt="{esc(x.get("display_name") or x["character"])}">'
    elif (x.get("photo_credit") or {}).get("rights_status") == "removed":
        img = '<span class="noimg">사진 미게시</span>'
    else:
        img = '<span class="noimg">이미지 준비 중</span>'
    price = f"{x['original_price']:,}원" if x["original_price"] is not None else "미기록"
    return (f'<a class="card{" adult" if x.get("adult") else ""}" href="{x["uid"]}.html">'
            f'<span class="matte"><span class="pos">{esc(POS_LABEL.get(x["position"], x["position"]))}</span>'
            f'{img}{new_badge_html(x)}{adult_badge_html(x)}</span>'
            f'<span class="body"><span class="meta-row"><span class="no">No.{x["uid"]}</span>'
            f'<span>{esc(x["series"])}</span></span>'
            f'<h4>{esc(x.get("display_name") or x["character"])}</h4>'
            f'<span class="maker">{esc(x["manufacturer"])} · {esc(CAT_LABEL.get(x["category"], x["category"]))}</span>'
            f'<span class="price-row"><span class="price">{price}<small>발매가</small></span>'
            f'<span class="year">{x["year"] or "연도 미기록"}</span></span></span></a>')

def detail_page(it, items_by_series, cfg, prev_uid, next_uid, total=0, browse_keys=frozenset(), related_character=()):
    base = cfg["canonical_base"].rstrip("/")
    canonical = f"{base}/figures/{it['uid']}.html"
    img_base = cfg["image_base_detail"]
    title = it.get("display_name") or it["character"]
    avail = it.get("available_images", it["images"])
    ext = it.get("external_images") or []
    thumb_rel = item_thumbnail_rel(it)
    og_img = f"{base}/{thumb_rel}" if thumb_rel else ""
    if it.get("adult"):
        og_img = ""  # 성인 사진은 공유 미리보기에도 노출하지 않는다
    thumb_base = "../"
    pos = POS_LABEL.get(it["position"], it["position"])
    if thumb_rel:
        gallery = (f'<div class="stage small-thumb"><img class="main" id="mainImg" '
                   f'src="{esc("../" + thumb_rel)}" alt="{esc(title)}" width="400" height="400">'
                   f'<figcaption><span>FIG. No.{it["uid"]} — {esc(pos)}</span>'
                   f'<span>식별용 작은 썸네일</span></figcaption></div>')
    elif (it.get("photo_credit") or {}).get("rights_status") == "removed":
        gallery = ('<div class="placeholder">사진 미게시<br>'
                   '제조사 정책에 따라 사진을 게시하지 않습니다.</div>')
    elif ext:
        gallery = ('<div class="placeholder">작은 썸네일 준비 중입니다.<br>'
                   '큰 사진은 아래 공식 페이지 링크에서 확인해 주세요.</div>')
    else:
        gallery = ('<div class="placeholder">이미지 준비 중입니다.<br>'
                   '사진을 제보해 주시면 감사하겠습니다.</div>')
    price = f"{it['original_price']:,}원" if it["original_price"] is not None else "미기록"
    q_maker = urllib.request.quote(it["manufacturer"])
    q_series = urllib.request.quote(it["series"])
    def browse_link(kind, value, label):
        if value and (kind, str(value)) in browse_keys:
            return f'<a href="../browse/{kind}/{browse_slug(kind, str(value))}.html">{esc(label)}</a>'
        return esc(label)
    rows = [("등록 번호", f"No.{it['uid']}"),
            ("제조사", browse_link("maker", it["manufacturer"], it["manufacturer"])),
            ("시리즈", browse_link("series", it["series"], it["series"])),
            ("카테고리", browse_link("category", it["category"], CAT_LABEL.get(it["category"], it["category"]))),
            ("종류", browse_link("position", it["position"], pos)),
            ("크기", esc(it["scale"])),
            ("발매가", f'{esc(price)} <span class="note">(발매 당시 가격(일부 환산 참고가)이며 실시간 시세가 아닙니다)</span>'),
            ("발매일", esc(it["release_date"] or "미기록")),
            ("영문명", esc(it["english_name"]))]
    if it.get("full_name") and it["full_name"] != title:
        rows.append(("풀 이름", esc(it["full_name"])))
    if it.get("character") and it["character"] != title:
        rows.append(("짧은 이름·별칭", esc(it["character"])))
    if it["limited"]:
        rows.append(("한정판", "예"))
    if it["donor"] and it["donor"] != "(익명)":
        rows.append(("기증자", esc(it["donor"])))
    info = "".join(f"<div><dt>{esc(k)}</dt><dd>{v}</dd></div>" for k, v in rows if v)
    q = urllib.request.quote(it["search_keyword"] or title)
    q_en = urllib.request.quote(it["english_name"] or title)
    shops = "".join(f'<a class="shop" target="_blank" rel="sponsored noopener" '
                    f'href="{esc(t.format(q=q, q_en=q_en))}">{esc(name)}에서 검색</a>'
                    for name, t in SHOPS)
    character_versions = list(related_character or [])
    character_uids = {x["uid"] for x in character_versions}
    same = [x for x in items_by_series.get(it["series"], [])
            if x["uid"] != it["uid"] and x["uid"] not in character_uids]
    same.sort(key=lambda x: abs(x["uid"] - it["uid"]))
    related_character_html = "".join(related_card_html(x) for x in character_versions[:8])
    related = "".join(related_card_html(x) for x in same[:8])
    series_all_link = (f' <a href="../browse/series/{browse_slug("series", it["series"])}.html">시리즈 전체 보기 →</a>'
                       if ("series", it["series"]) in browse_keys else
                       f' <a href="../index.html?series={q_series}#collection">시리즈 전체 보기 →</a>')
    nav = []
    if prev_uid:
        nav.append(f'<a class="btn" href="{prev_uid}.html">← 이전 No.{prev_uid}</a>')
    nav.append('<span class="spacer"></span><a class="btn" href="../index.html#collection">목록으로</a>')
    if next_uid:
        nav.append(f'<a class="btn" href="{next_uid}.html">다음 No.{next_uid} →</a>')
    form_link = (f'<a class="btn" href="../report.html?uid={it["uid"]}&amp;name='
                 f'{urllib.request.quote(title)}">정보 제보/수정 요청</a>')
    memo = (f'<div class="memo"><span class="eyebrow">큐레이터 메모</span>{esc(it["memo"])}</div>'
            if it["memo"] else "")
    desc_bits = [it["manufacturer"], it["series"], title, pos]
    if it["scale"]: desc_bits.append(it["scale"])
    description = " ".join(x for x in desc_bits if x) + " 정보"
    if it["release_date"]: description += f" · 발매 {it['release_date']}"
    if it["original_price"] is not None: description += f" · 발매가 {it['original_price']:,}원"
    description += " 가격 변동 그래프와 작은 썸네일 — 샐러맨더 피규어 아카이브 피규어 정보"
    # Google 제품 스니펫은 Product에 offers/review/aggregateRating 중 하나를 요구한다.
    # 발매가가 있는 항목은 페이지에 보이는 발매가를 offers.price로 명시한다.
    # 실제 판매 재고는 알 수 없으므로 availability는 임의로 넣지 않는다.
    # 발매가가 없으면 Product로 선언하지 않아 같은 오류가 재발하지 않게 한다.
    has_recorded_price = isinstance(it["original_price"], (int, float)) and it["original_price"] > 0
    product_ld = {"@context": "https://schema.org",
                  "@type": "Product" if has_recorded_price else "Thing",
                  "name": title, "description": description, "url": canonical}
    if has_recorded_price:
        product_ld["sku"] = f"figure-{it['uid']}"
        product_ld["category"] = pos or it["category"]
        product_ld["offers"] = {"@type": "Offer", "url": canonical,
                                "priceCurrency": "KRW", "price": it["original_price"]}
    if has_recorded_price and it["manufacturer"]:
        product_ld["brand"] = {"@type": "Brand", "name": it["manufacturer"]}
    if og_img and not it.get("adult"): product_ld["image"] = og_img
    alt_names = [a for a in it.get("aliases", []) if a != title]
    if alt_names: product_ld["alternateName"] = alt_names[:8]
    if has_recorded_price and re.match(r"^\d{4}-\d{2}-\d{2}$", it["release_date"] or ""):
        product_ld["releaseDate"] = it["release_date"]
    return f"""<!DOCTYPE html>
<html lang="ko"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc(title)} {esc(pos)} 가격·발매일 정보 - 샐러맨더</title>
{seo_head(cfg, title + " - 샐러맨더", description, canonical, "article", og_img, title, noindex=bool(it.get("adult")))}
{json_ld(product_ld)}
{json_ld({"@context": "https://schema.org", "@type": "BreadcrumbList", "itemListElement": [
    {"@type": "ListItem", "position": 1, "name": "홈", "item": base + "/"},
    {"@type": "ListItem", "position": 2, "name": it["series"] or "피규어",
     "item": base + "/browse/series/" + browse_slug("series", it["series"]) + ".html" if ("series", it["series"]) in browse_keys else base + "/browse/index.html"},
    {"@type": "ListItem", "position": 3, "name": title, "item": canonical}]})}
{FONT_LINKS}
<link rel="stylesheet" href="../assets/style.css?v={ASSET_V}">
{pwa_head("../")}
{THEME_SCRIPT}
{adsense_head(cfg)}
</head><body>
{site_header(cfg, total, prefix="../")}
<main class="wrap">
<section class="detail detail-page">
<p class="crumb"><a href="../index.html">홈</a> / 피규어 목록 / <a href="../index.html?series={q_series}">{esc(it['series'])}</a> / <b>No.{it['uid']}</b></p>
<div class="detail-head"><h1>{esc(title)}{new_badge_html(it)}{adult_badge_html(it)}</h1>
{f'<span class="en">{esc(it["english_name"])}</span>' if it["english_name"] else ''}</div>
<div class="detail-grid">
<figure class="gallery{" adult-gated" if it.get("adult") else ""}">{gallery}{adult_gate_html(it)}
{photo_credit_html(it, cfg)}
</figure>
<div class="record">
<h3>피규어 정보 · Object Record</h3>
<dl class="spec">{info}</dl>
{memo}
<div class="figure-actions" data-figure-actions="{it['uid']}"></div>
<div class="record-actions">
<button class="btn primary" type="button" onclick="navigator.share?navigator.share({{title:document.title,url:location.href}}):navigator.clipboard.writeText(location.href).then(()=>alert('주소가 복사됐습니다'))">이 기록 공유하기</button>
{form_link}
</div>
<h2 class="shops-title">공식 스토어 · 쇼핑 검색</h2>
{official_store_html(it, cfg)}
<div class="shops">{shops}<a class="shop" target="_blank" rel="noopener" href="https://www.youtube.com/results?search_query={q}+%ED%94%BC%EA%B7%9C%EC%96%B4">유튜브에서 관련 영상 검색</a></div>
<p class="sample-note affiliate-note">위 쇼핑 검색 링크는 제휴 링크로, 링크를 통해 구매하시면 운영자에게 수수료가 지급될 수 있습니다. 검색 결과와 가격은 각 쇼핑몰에서 확인해 주세요. 이 페이지의 발매가는 현재 중고 시세가 아닙니다.</p>
</div></div>
{enrichment_section(it)}
{price_history_section(it)}
{ad_slot(cfg, "detail", prefix="../", variant=it["uid"])}
{f'<div class="related"><h3>같은 캐릭터의 다른 버전</h3><p>같은 캐릭터로 확인된 다른 제품·버전 기록입니다.</p><div class="related-row">{related_character_html}</div></div>' if related_character_html else ''}
{f'<div class="related"><h3>같은 시리즈의 피규어</h3><p>{esc(it["series"])} 시리즈로 묶인 다른 기록입니다.{series_all_link}</p><div class="related-row">{related}</div></div>' if related else ''}
{review_summary_section(it)}
<div class="figure-community" data-figure-community="{it['uid']}"></div>
<div class="prevnext">{''.join(nav)}</div>
</section>
</main>
{site_footer(cfg, total, prefix='../')}
<script>
if(document.documentElement.dataset.theme==='dark')document.getElementById('darkBtn').textContent='라이트 모드';
var gate=document.getElementById('adultGate');
if(gate){{try{{if(sessionStorage.getItem('adultConfirmed')==='1'){{document.querySelector('.gallery').classList.add('adult-open');gate.remove()}}}}catch(e){{}}
var gb=document.getElementById('adultConfirm');
if(gb)gb.addEventListener('click',function(){{try{{sessionStorage.setItem('adultConfirmed','1')}}catch(e){{}}
document.querySelector('.gallery').classList.add('adult-open');gate.remove()}})}}
try{{var r=JSON.parse(localStorage.getItem('recentUids')||'[]').filter(function(u){{return u!=={it['uid']}}});
r.unshift({it['uid']});localStorage.setItem('recentUids',JSON.stringify(r.slice(0,20)))}}catch(e){{}}
</script>
{member_scripts('../', community=True)}
<script src="../assets/price-chart.js?v={ASSET_V}"></script>
{pwa_script("../")}
{analytics_snippet(cfg)}
</body></html>
"""


# 홈 행사 썸네일 폴백: 행사 공식 이미지 → 같은 시리즈 도감 썸네일 → 디자인 타일.
# 새 행사가 이미지 없이 들어와도 빈칸이 생기지 않게 빌드에서 자동으로 채운다.
HOME_EVENT_SERIES_ALIASES = {
    "spyfamily": "스파이패밀리", "chainsawman": "체인소맨",
    "jujutsukaisen": "주술회전",
    "jojosbizarreadventure": "죠죠의기묘한모험",
    "kaijuno8": "괴수8호", "haikyu": "하이큐",
}

def _series_key(value):
    return re.sub(r"[\s×!！☆・·\-_~:：/()（）\[\]「」『』]", "", clean(value)).casefold()

def _event_thumb_html(e, items, badge):
    badge_html = f'<span class="event-badge home-event-badge">{esc(badge)}</span>'
    img_url = safe_url(e.get("image"))
    # 같은 시리즈 도감 썸네일: 성인 항목과 사진 미게시 항목은 제외한다.
    # 공식 행사 이미지가 핫링크 차단 등으로 깨지면 이 썸네일로 자동 교체한다.
    wanted = []
    for s in e.get("series") or []:
        k = _series_key(s)
        wanted.append(HOME_EVENT_SERIES_ALIASES.get(k, k))
    title_key = _series_key(e.get("title"))
    best = None
    for it in items:
        if it.get("adult") or it["uid"] in DELETED_UIDS:
            continue
        thumb = item_thumbnail_rel(it)
        if not thumb:
            continue
        if thumb.startswith("images/thumb/") and not (
                ROOT / "optimized_images" / "thumb" / Path(thumb).name).exists():
            continue
        keys = {_series_key(it.get("series")), _series_key(it.get("original_series"))}
        keys.update(_series_key(a) for a in it.get("series_aliases") or [])
        keys.discard("")
        if wanted and keys.intersection(wanted):
            cand = (0, it["uid"], it, thumb)
        elif not wanted and any(len(k) >= 3 and k in title_key for k in keys):
            cand = (1, it["uid"], it, thumb)
        else:
            continue
        if best is None or cand[:2] < best[:2]:
            best = cand
    if img_url:
        credit = clean(e.get("image_credit")) or "행사 공식 이미지"
        fallback = ""
        if best:
            fallback = (f' data-fallback="{esc(best[3])}" '
                        f'onerror="this.onerror=null;this.src=this.dataset.fallback;'
                        f'this.alt=\'같은 시리즈 도감 피규어 썸네일\';'
                        f'var c=this.parentNode.querySelector(\'figcaption\');'
                        f'if(c)c.textContent=\'도감 썸네일\'"')
        return (f'<figure class="home-event-thumb"><img src="{esc(img_url)}" '
                f'alt="{esc(e.get("title") or "행사")} 공식 행사 이미지" loading="lazy" '
                f'referrerpolicy="no-referrer"{fallback}>{badge_html}'
                f'<figcaption>{esc(credit)}</figcaption></figure>')
    if best:
        _prio, _uid, it, thumb = best
        name = it.get("display_name") or it["character"]
        return (f'<a class="home-event-thumb" href="figures/{it["uid"]}.html" '
                f'title="같은 시리즈 도감 항목: {esc(name)}">'
                f'<img src="{esc(thumb)}" alt="{esc(it["series"])} 시리즈 도감 피규어 썸네일" '
                f'loading="lazy">{badge_html}'
                f'<span class="home-thumb-label">도감 썸네일</span></a>')
    label = clean((e.get("series") or [""])[0]) or clean(e.get("title")) or "행사"
    return (f'<div class="home-event-thumb home-event-tile" aria-hidden="true">'
            f'<span>{esc(label)}</span>{badge_html}</div>')

def home_now_section(items, events, candidates):
    """홈 정보 강화: 이번 주 행사 + 이번 달/다음 달 발매 + 신제품 검수 현황.
    기존 공식 출처 데이터만 쓰고, 행사 재고나 정확한 발매일을 지어내지 않는다."""
    today = kst_today()
    week_end = today + timedelta(days=6)
    parsed_events = []
    for e in events or []:
        if e.get("status") not in (None, "published"):
            continue
        try:
            start = date.fromisoformat(e.get("start") or "")
            end = date.fromisoformat(e.get("end") or "")
        except ValueError:
            continue
        if end >= today and start <= week_end:
            parsed_events.append((end, start, e))
    parsed_events.sort(key=lambda x: (x[0], x[1], x[2].get("title") or ""))
    ongoing = sum(1 for end, start, _e in parsed_events if start <= today <= end)
    event_rows = []
    for end, start, e in parsed_events[:4]:
        if start > today:
            badge = f"{start.month}.{start.day} 시작"
        elif end <= week_end:
            badge = f"{end.month}.{end.day} 종료 · D-{(end - today).days}"
        else:
            badge = "진행 중"
        checked = esc(e.get("checked_at") or "")
        source_name = esc(e.get("source_name") or "공식 안내")
        event_rows.append(
            f'<article class="home-event-row">{_event_thumb_html(e, items, badge)}'
            f'<div><h3>{esc(e.get("title") or "행사")}</h3>'
            f'<p>{esc(e.get("start") or "")} ~ {esc(e.get("end") or "")} · {esc(e.get("venue") or e.get("city") or "")}</p>'
            f'<p class="home-source">{source_name}{" · " + checked + " 확인" if checked else ""} · '
            f'<a href="{esc(e["source_url"])}" target="_blank" rel="noopener">공식 안내 보기</a></p></div></article>')
    # 발매 임박은 후보가 아니라 도감 등록 항목의 발매월만 사용한다.
    cur = today.year * 12 + today.month
    by_month = {}
    for it in items:
        if it.get("adult") or it["uid"] in DELETED_UIDS:
            continue
        if not item_thumbnail_rel(it):
            continue
        m = re.match(r"^(\d{4})-(\d{2})", it.get("release_date") or "")
        if not m:
            continue
        key = int(m.group(1)) * 12 + int(m.group(2))
        if key in (cur, cur + 1):
            by_month.setdefault(key, []).append(it)
    release_cards = []
    month_links = []
    for key in (cur, cur + 1):
        lst = sorted(by_month.get(key, []), key=lambda x: x["uid"])
        if not lst:
            continue
        y, mo = divmod(key - 1, 12)
        ym = f"{y}-{mo + 1:02d}"
        month_links.append(f'<a href="browse/release/{browse_slug("release", ym)}.html">{y}년 {mo + 1}월 {len(lst)}건</a>')
        for it in lst[:2]:
            release_cards.append(
                f'<div class="home-release-item"><span class="home-release-month">{y}.{mo + 1:02d} 발매 예정</span>'
                f'{card_html(it, "")}</div>')
    cand = list(candidates or [])
    latest = max(((c.get("source") or {}).get("fetched_at") or "" for c in cand), default="")[:10]
    cand_line = ""
    if cand:
        cand_line = (f'<p class="home-candidate-line"><strong>검수 대기 신제품 발표 {len(cand)}건</strong>'
                     f'{" · 최근 수집 " + esc(latest) if latest else ""} · 가격·발매월은 검수 전이라 바뀔 수 있습니다. '
                     f'<a href="new.html">신제품 정보 보기 →</a></p>')
    if not event_rows and not release_cards and not cand_line:
        return ""
    return f"""<section class="home-now" aria-labelledby="homeNowTitle">
<div class="home-now-head"><div><span class="eyebrow">Fast &amp; Deep · 빠른 정보</span>
<h2 id="homeNowTitle">지금 확인해야 할 피규어 정보</h2></div>
<p>{today.month}월 {today.day}일 기준 · 행사 진행 중 {ongoing}건 · 재고는 보장하지 않으니 방문 전 공식 안내를 확인하세요.</p></div>
<div class="home-now-grid">
<div class="home-now-panel"><div class="home-panel-head"><h3>이번 주 행사</h3><a href="events.html">행사 캘린더 전체 →</a></div>
{''.join(event_rows) if event_rows else '<p class="home-empty">이번 주에 확인된 행사가 없습니다.</p>'}
<p class="home-note">행사 이미지는 공식 안내 이미지이며, 없는 행사는 같은 시리즈 도감 썸네일로 표시합니다.</p></div>
<div class="home-now-panel"><div class="home-panel-head"><h3>발매 임박</h3><span>{' · '.join(month_links)}</span></div>
<div class="home-release-grid">{''.join(release_cards) if release_cards else '<p class="home-empty">이번 달·다음 달 발매 항목이 없습니다.</p>'}</div>
<p class="home-note">발매월 기준입니다. 정확한 날짜와 연기 여부는 제조사 공식 안내를 확인하세요.</p></div>
</div>{cand_line}</section>
"""

def index_page(cfg, items, events=(), candidates=()):
    total = len(items)
    pos_counts = Counter(it["position"] for it in items if it["position"])
    index_rows = "".join(
        f'<button type="button" class="index-row" data-pos="{esc(pos)}">'
        f'<span class="index-name">{esc(POS_LABEL.get(pos, pos))}</span>'
        f'<span class="index-en">{esc(pos)}</span>'
        f'<span class="index-count">{count:,}점</span></button>'
        for pos, count in pos_counts.most_common(6))
    hero = next((it for it in items if it["uid"] == 2 and item_thumbnail_rel(it)),
                next((it for it in items if item_thumbnail_rel(it) and not it.get("adult")), items[0] if items else None))
    hero_img = item_thumbnail_rel(hero) if hero else ""
    hero_price = (f"{hero['original_price']:,}원"
                  if hero and hero["original_price"] is not None else "미기록")
    nendo = pos_counts.get("Nendoroid", 0)
    composition = (f"현재 넨도로이드 {nendo:,}점({nendo / total:.0%})을 중심으로 "
                   f"스케일 {pos_counts.get('Scale', 0):,}점, 피그마 {pos_counts.get('figma', 0):,}점, "
                   f"스태츄 {pos_counts.get('Statue', 0):,}점 등을 기록하고 있습니다.")
    # 크롤러/JS 비활성 환경에서도 메인 목록이 비어 보이지 않게 첫 페이지를 정적 HTML로 넣는다.
    # JS가 로드되면 app.js가 같은 그리드를 검색·필터 결과로 교체한다.
    static_cards = "".join(card_html(it, "") for it in sorted(items, key=lambda x: x["uid"])[:24])
    return f"""<!DOCTYPE html>
<html lang="ko"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>샐러맨더 — 피규어 아카이브 | 넨도로이드·피그마·스케일 피규어 정보</title>
{seo_head(cfg, "샐러맨더 — 피규어 아카이브", f"넨도로이드, 피그마, 스케일 피규어 {total:,}점의 제조사·시리즈·발매일·발매가를 모아 둔 아카이브. 오늘 발표된 신제품 정보도 함께 봅니다.", cfg["canonical_base"].rstrip("/") + "/", "website", (cfg["canonical_base"].rstrip("/") + "/" + hero_img) if hero_img else "", (hero.get("display_name") or hero["character"]) if hero else "샐러맨더 — 피규어 아카이브")}
{json_ld({"@context": "https://schema.org", "@type": "WebSite", "name": "샐러맨더 — 피규어 아카이브", "url": cfg["canonical_base"].rstrip("/") + "/", "inLanguage": "ko-KR"})}
{FONT_LINKS}
<link rel="stylesheet" href="assets/style.css?v={ASSET_V}">
{pwa_head()}
{THEME_SCRIPT}
{adsense_head(cfg)}
</head><body>
{site_header(cfg, total, inline_theme=False)}
<main class="wrap">
<section class="hero">
<div class="hero-copy">
<span class="eyebrow">피규어 도감</span>
<h1>선반 위에 있던 피규어들을<br>기록으로 남기는 아카이브</h1>
<p>넨도로이드, 피그마, 스케일 피규어 {total:,}점의 제조사·시리즈·발매일·발매가를 한곳에 모았습니다. {composition} 이름이나 번호로 찾거나, 종류별로 둘러보세요.</p>
<div class="searchline">
<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5"/></svg>
<input id="q" type="search" placeholder="이름, 시리즈, 제조사, 등록 번호로 검색" aria-label="피규어 검색">
</div>
<p class="search-hint">자주 찾는 검색어 —
<button type="button" data-q="하츠네미쿠">하츠네미쿠</button> ·
<button type="button" data-q="NIKKE">NIKKE</button> ·
<button type="button" data-q="넨도로이드돌">넨도로이드돌</button> ·
<button type="button" data-q="프리바티">프리바티</button>
</p>
</div>
<div class="hero-figure" id="heroFigure">
<div class="frame"><img id="heroImg" src="{esc(hero_img)}" alt="{esc((hero.get('display_name') or hero['character']) if hero else '')}"></div>
<div class="caption">
<span class="eyebrow">오늘의 피규어</span>
<h2 id="heroName">{esc((hero.get('display_name') or hero['character']) if hero else '')}</h2>
<span class="no" id="heroNo">No.{hero['uid'] if hero else ''}</span> · <span id="heroSeries">{esc(hero['series'] if hero else '')}</span>
<dl>
<dt>제조사</dt><dd id="heroMaker">{esc(hero['manufacturer'] if hero else '')}</dd>
<dt>종류</dt><dd id="heroPos">{esc(POS_LABEL.get(hero['position'], hero['position']) if hero else '')}</dd>
<dt>발매가</dt><dd id="heroPrice">{esc(hero_price)}</dd>
<dt>발매</dt><dd id="heroDate">{esc(hero['release_date'] or '미기록' if hero else '')}</dd>
</dl>
<p class="credit" id="heroCredit">사진: {esc(hero['manufacturer'] if hero and hero['manufacturer'] else '제조사')} 공식 제품 사진 · 식별용 작은 썸네일</p>
<a class="more" id="heroMore" href="figures/{hero['uid'] if hero else ''}.html">피규어 정보 보기 →</a>
</div></div>
</section>
{home_now_section(items, events, candidates)}
<section class="index" id="index">
<div class="index-head"><h2>종류별 보기</h2><span>종류별 등록 수 — 누르면 아래 목록이 좁혀집니다</span></div>
<div class="index-grid" id="indexGrid">{index_rows}</div>
</section>

<section class="collection" id="collection">
<aside class="rail" aria-label="필터">
<div>
<h3>제조사</h3>
<select id="fMaker" aria-label="제조사 필터"><option value="">제조사 전체</option></select>
<h3>시리즈</h3>
<select id="fSeries" aria-label="시리즈 필터"><option value="">시리즈 전체</option></select>
<h3>발매 연도</h3>
<select id="fYear" aria-label="연도 필터"><option value="">연도 전체</option></select>
</div>
<div>
<h3>카테고리</h3>
<div class="facet" id="fCategory"></div>
<h3>종류</h3>
<div class="facet" id="fPosition"></div>
</div>
<button class="reset" id="resetBtn" type="button">필터 초기화</button>
<p class="rail-note">발매가는 발매 당시 가격(일부 환산 참고가)이며 현재 중고 시세는 아닙니다. 공식 사진은 식별용 작은 썸네일만 게시하고, 출처와 공식 페이지 링크는 상세 페이지에 표기합니다.</p>
</aside>
<div>
<div class="toolbar">
<span class="count"><b id="resultCount">{total:,}</b>점</span>
<span class="sub" id="resultSub"></span>
<span class="spacer"></span>
<button class="shop" id="randomBtn" type="button">랜덤 보기</button>
<label>정렬
<select id="sort" aria-label="정렬">
<option value="uid">등록순</option>
<option value="uid-desc">최신 등록순</option>
<option value="date-desc">발매일 최신순</option>
<option value="date-asc">발매일 오래된순</option>
<option value="price-desc">발매가 높은순</option>
<option value="price-asc">발매가 낮은순</option>
<option value="name">이름순</option>
</select></label>
<div class="viewtoggle" role="group" aria-label="보기 방식">
<button type="button" id="viewGrid" class="on">그리드</button>
<button type="button" id="viewList">목록</button>
</div>
</div>
<div class="active-filters" id="activeFilters"></div>
<p class="stats" id="stats" hidden>불러오는 중…</p>
<div class="grid" id="grid">{static_cards}</div>
<div class="empty" id="empty" hidden>
<strong>조건에 맞는 피규어가 없습니다</strong>
검색어를 줄이거나 필터를 초기화해 보세요.
</div>
<nav class="pager" id="pager" aria-label="페이지"></nav>
</div>
</section>
{ad_slot(cfg, "list", variant=1)}
</main>
{site_footer(cfg, total)}
<script>window.IMAGE_BASE={json.dumps(cfg['image_base_index'])}</script>
<script src="assets/app.js?v={ASSET_V}"></script>
{member_scripts()}
{pwa_script()}
{analytics_snippet(cfg)}
</body></html>
"""

def simple_page(cfg, total, title, body_html, noindex=False, community=False, path="", description="", prefix="", extra_scripts=""):
    base = cfg["canonical_base"].rstrip("/")
    return f"""<!DOCTYPE html>
<html lang="ko"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc(title)} - 샐러맨더</title>
{'<meta name="robots" content="noindex">' if noindex else ''}
{seo_head(cfg, title + " - 샐러맨더", description or (title + " — 샐러맨더 피규어 아카이브"), base + "/" + path)}
{FONT_LINKS}
<link rel="stylesheet" href="{prefix}assets/style.css?v={ASSET_V}">
{pwa_head(prefix)}
{THEME_SCRIPT}
{adsense_head(cfg)}
</head><body>
{site_header(cfg, total, prefix=prefix)}
<main class="wrap">
{body_html}
</main>
{site_footer(cfg, total, prefix=prefix)}
{member_scripts(prefix, community=community)}
{pwa_script(prefix)}
{extra_scripts}
{analytics_snippet(cfg)}
</body></html>
"""

def report_page(cfg, total):
    """자체 제보하기 페이지. 제출은 assets/feedback.js가 Supabase feedback
    테이블(supabase/schema3.sql)에 직접 넣는다. 구글 설문지 사용 안 함."""
    body = """<div id="feedbackRoot"><p class="cm-loading">제보 창구를 불러오는 중…</p></div>
<section class="copyright-notice" id="copyright" aria-labelledby="copyrightTitle">
<span class="eyebrow">Copyright · Takedown</span>
<h2 id="copyrightTitle">저작권 침해 신고 안내</h2>
<p>샐러맨더에 게시된 제품 사진의 권리는 각 제조사와 권리자에게 있습니다.
권리자이시거나 권리자를 대리하시는 분께서 삭제를 원하시면
<a href="mailto:contact@salamanderfigure.co.kr">contact@salamanderfigure.co.kr</a> 로 아래 내용을 보내주세요.</p>
<ul>
<li>삭제 대상 페이지 주소(URL)</li>
<li>권리자 본인 또는 대리인임을 확인할 수 있는 정보</li>
<li>연락받을 이메일 주소</li>
</ul>
<p><strong>접수 후 영업일 기준 3일 이내에 확인하고 해당 이미지를 삭제하거나 게시를 중단합니다.</strong>
삭제된 이미지는 권리자의 별도 동의 없이 다시 게시하지 않습니다.</p>
</section>"""
    return simple_page(cfg, total, "제보하기", body, path="report.html",
        description="피규어 정보 오류, 사진 문제, 신규 피규어를 샐러맨더 피규어 아카이브에 제보하는 페이지",
        extra_scripts=f'<script src="assets/feedback.js?v={ASSET_V}"></script>')

def delete_account_page(cfg, total):
    """Google Play 데이터 보안용 계정 삭제 요청 페이지.

    앱을 삭제했거나 로그인할 수 없는 사용자도 웹에서 요청할 수 있어야 하므로
    로그인 없이 가입 이메일로 접수한다. 요청은 feedback 테이블의
    account_delete 유형으로 저장되고, 실제 삭제는 본인 확인 뒤 운영자가 한다.
    """
    body = """<article class="delete-account">
<span class="eyebrow">Account Deletion</span>
<h1>샐러맨더 계정 삭제 요청</h1>
<p>샐러맨더 — 피규어 아카이브 앱과 웹사이트에서 만든 계정을 삭제하려면 아래 양식으로 요청해 주세요. 앱을 이미 삭제했거나 로그인할 수 없어도 가입 이메일만으로 요청할 수 있습니다.</p>
<h2>요청 방법</h2>
<ol>
<li>가입할 때 사용한 이메일을 입력합니다.</li>
<li>삭제 후 복구할 수 없다는 확인란에 체크합니다.</li>
<li><strong>계정 삭제 요청하기</strong>를 누릅니다.</li>
<li>운영자가 본인 확인을 마친 뒤 계정을 삭제하고, 입력한 이메일로 처리 결과를 안내합니다.</li>
</ol>
<h2>삭제되는 데이터</h2>
<ul>
<li>계정 이메일, 닉네임과 프로필 정보</li>
<li>보유·위시리스트 기록과 알림 신청 정보</li>
<li>평점, 댓글, 게시글 등 계정에 연결된 사용자 콘텐츠</li>
</ul>
<p>법령상 보존 의무가 있는 정보가 있는 경우 해당 기간 동안만 분리 보관한 뒤 파기합니다. 삭제가 완료되면 계정과 기록은 복구할 수 없습니다.</p>
<h2>삭제 요청 양식</h2>
<div id="deleteAccountRoot"><p class="cm-loading">삭제 요청 양식을 불러오는 중…</p></div>
<p class="fb-note">비밀번호는 입력하지 마세요. 본인 확인이 필요하면 가입 이메일로 확인 절차를 안내합니다.</p>
</article>"""
    return simple_page(cfg, total, "계정 삭제 요청", body, path="delete-account.html",
        description="샐러맨더 피규어 아카이브 앱과 웹사이트 계정 및 연결된 데이터의 삭제를 요청하는 페이지",
        extra_scripts=f'<script src="assets/delete-account.js?v={ASSET_V}"></script>')

# --- 갈래 페이지 (browse/) ---
# 제조사·시리즈·카테고리·연도·종류별 목록 페이지를 만들어 내부 링크와
# 검색 유입, 광고 자리를 늘린다. 작은 갈래는 만들지 않는다(얇은 페이지 방지).
# 주소는 이름 해시 기반이라 표기가 바뀌지 않는 한 고정된다.
BROWSE_GROUPS = [
    ("maker", "제조사별", "manufacturer", 3, None),
    ("series", "시리즈별", "series", 5, None),
    ("category", "카테고리별", "category", 1, CAT_LABEL),
    ("year", "발매 연도별", "year", 1, None),
    ("position", "종류별", "position", 5, POS_LABEL),
    ("release", "발매월별", "release_month", 3, None),
]
BROWSE_CARD_LIMIT = 120

# 한국어 검색 자리가 비어 있는 마이너 시리즈(2026-12-20 확인)는
# 긴 검색어(캐릭터명+넨도로이드/발매일/가격)에 맞춰 제목·설명을 다듬는다.
SERIES_SEO = {
    "프로젝트 세카이": {
        "title": "프로젝트 세카이 넨도로이드 목록·발매일·가격",
        "description": "프로젝트 세카이 넨도로이드 목록 — 아사히나 마후유, 오토리 에무 넨도로이드 발매일과 발매가, 호시노 이치카·텐마 츠카사 등 캐릭터별 피규어 정보",
        "lead": "프로젝트 세카이 넨도로이드를 캐릭터별로 모았습니다. 아사히나 마후유와 오토리 에무 넨도로이드 발매 예정월, 호시노 이치카·하나사토 미노리·텐마 츠카사·요이사키 카나데·아즈사와 코하네의 발매일과 발매가를 각 기록에서 확인할 수 있습니다.",
    },
    "약사의 혼잣말": {
        "title": "약사의 혼잣말 마오마오·진시 넨도로이드 발매일·가격",
        "description": "약사의 혼잣말 피규어 목록 — 마오마오 넨도로이드 가격과 발매일, 진시 넨도로이드, 서도연회 Ver.와 팝업퍼레이드·1/7 스케일 정보",
        "lead": "약사의 혼잣말 피규어를 모았습니다. 마오마오 넨도로이드 가격·발매일, 진시 넨도로이드와 서도연회 Ver. 발매 예정월, 팝업퍼레이드와 1/7 스케일 마오마오까지 각 기록에서 확인할 수 있습니다.",
    },
    "가정교사 히트맨 REBORN!": {
        "title": "가히리 넨도로이드 목록 — 가정교사 히트맨 REBORN! 발매일·가격",
        "description": "가정교사 히트맨 REBORN!(가히리·리본) 넨도로이드 목록 — 히바리 쿄야, 사와다 츠나요시, 고쿠데라 하야토, 야마모토 타케시, 디노, 로쿠도 무쿠로, 잔자스, 스쿠알로 넨도로이드 발매일과 발매가",
        "lead": "가정교사 히트맨 REBORN!(가히리·리본) 넨도로이드를 한곳에 모았습니다. 히바리 쿄야 2.0, 사와다 츠나요시 블랙슈트 Ver., 고쿠데라 하야토·야마모토 타케시·디노와 예전 발매분 로쿠도 무쿠로·잔자스·스쿠알로의 발매일과 발매가를 확인할 수 있습니다.",
    },
    "젠레스 존 제로": {
        "title": "젠레스 존 제로 넨도로이드 목록·발매일·가격",
        "description": "젠레스 존 제로 피규어 목록 — 남궁우 넨도로이드 발매일, 호시미 미야비·벨·와이즈·세스 로웰·본 리카온 넨도로이드와 1/7 스케일 정보",
        "lead": "젠레스 존 제로 피규어를 모았습니다. 남궁우 넨도로이드 발매 예정월, 호시미 미야비·아사바 하루마사·벨·와이즈·세스 로웰·본 리카온·아리아 넨도로이드와 우키나미 유즈하 1/7 스케일의 발매일·발매가를 확인할 수 있습니다.",
    },
    "명일방주": {
        "title": "명일방주 넨도로이드 목록·피규어 발매일·가격",
        "description": "명일방주(아크나이츠) 넨도로이드 목록과 피규어 발매일 — 아미야, 첸, 엑시아, 스카디, 로고스, 미즈키 1/7 스케일까지 캐릭터별 발매가와 작은 썸네일",
        "lead": "명일방주(아크나이츠) 피규어를 캐릭터별로 모았습니다. 아미야·첸·엑시아·스카디·텍사스·라플란드 등 넨도로이드 목록과 로고스 넨도로이드, 미즈키 1/7 스케일 발매 예정월, 각 기록의 발매일과 발매가를 확인할 수 있습니다.",
    },
}

def series_seo_section(prefix, lst):
    """검색 유입용 시리즈 페이지 보강: 발매 예정/최근 발매 + 캐릭터 색인."""
    def rkey(it):
        m = re.match(r"^(\d{4})-(\d{2})", it.get("release_date") or "")
        return (int(m.group(1)), int(m.group(2))) if m else (0, 0)
    dated = [it for it in lst if rkey(it) != (0, 0)]
    upcoming = sorted((it for it in dated if rkey(it) >= (2026, 12)),
                      key=lambda it: (rkey(it), it["uid"]))
    recent = sorted(dated, key=lambda it: (rkey(it), it["uid"]), reverse=True)[:5]
    picks = upcoming or recent
    heading = "발매 예정" if upcoming else "최근 발매"
    rows = "".join(
        f'<a href="{prefix}figures/{it["uid"]}.html">{esc(it.get("display_name") or it["character"])}'
        f'<small>{esc((it.get("release_date") or "")[:7])} 발매'
        f'{" · " + format(it["original_price"], ",") + "원" if it.get("original_price") else ""}</small></a>'
        for it in picks)
    chars = "".join(
        f'<a href="{prefix}figures/{it["uid"]}.html">{esc(it.get("display_name") or it["character"])}'
        f'<small>{esc(POS_LABEL.get(it["position"], it["position"]))}</small></a>'
        for it in lst[:BROWSE_CARD_LIMIT])
    return (f'<section class="browse-group"><h2>{heading}</h2>'
            f'<div class="browse-links">{rows}</div></section>'
            f'<section class="browse-group"><h2>캐릭터·제품으로 찾기</h2>'
            f'<div class="browse-links">{chars}</div></section>')

def browse_slug(kind, name):
    h = hashlib.md5(f"{kind}:{name}".encode("utf-8")).hexdigest()[:8]
    return f"{kind}-{h}"

def browse_groups(items):
    """[(kind, 그룹라벨, [(표시이름, 원본값, [items]), ...]), ...]"""
    out = []
    for kind, label, field, min_count, label_map in BROWSE_GROUPS:
        buckets = defaultdict(list)
        for it in items:
            if kind == "release":
                m = re.match(r"^(\d{4})-(\d{2})", it.get("release_date") or "")
                v = f"{m.group(1)}-{m.group(2)}" if m and int(m.group(1)) >= 2024 else None
            else:
                v = it.get(field)
            if v in (None, ""):
                continue
            buckets[str(v)].append(it)
        entries = []
        for value, lst in buckets.items():
            if len(lst) < min_count:
                continue
            display = (label_map or {}).get(value, value)
            if kind == "year":
                display = f"{value}년"
            if kind == "release":
                display = f"{value[:4]}년 {int(value[5:7])}월 발매"
            entries.append((display, value, sorted(lst, key=lambda x: x["uid"])))
        entries.sort(key=lambda e: (-len(e[2]), e[0]))
        if kind in ("year", "release"):
            entries.sort(key=lambda e: e[1], reverse=True)
        out.append((kind, label, entries))
    return out

def card_html(it, prefix):
    thumb_rel = item_thumbnail_rel(it)
    if thumb_rel:
        img = f'<img loading="lazy" src="{esc(prefix + thumb_rel)}" alt="{esc(it.get("display_name") or it["character"])}">'
    elif (it.get("photo_credit") or {}).get("rights_status") == "removed":
        img = '<span class="noimg">사진 미게시</span>'
    else:
        img = '<span class="noimg">이미지 준비 중</span>'
    price = f"{it['original_price']:,}원" if it["original_price"] is not None else "미기록"
    return (f'<a class="card{" adult" if it.get("adult") else ""}" href="{prefix}figures/{it["uid"]}.html"><span class="matte">'
            f'<span class="pos">{esc(POS_LABEL.get(it["position"], it["position"]))}</span>{img}'
            f'{new_badge_html(it)}{adult_badge_html(it)}</span><span class="body">'
            f'<span class="meta-row"><span class="no">No.{it["uid"]}</span><span>{esc(it["series"])}</span></span>'
            f'<h4>{esc(it.get("display_name") or it["character"])}</h4>'
            f'<span class="maker">{esc(it["manufacturer"])} · {esc(CAT_LABEL.get(it["category"], it["category"]))}</span>'
            f'<span class="price-row"><span class="price">{price}<small>발매가</small></span>'
            f'<span class="year">{it["year"] or "연도 미기록"}</span></span></span></a>')

def browse_index_page(cfg, total, groups):
    sections = []
    for kind, label, entries in groups:
        links = "".join(
            f'<a href="{kind}/{browse_slug(kind, value)}.html">{esc(display)}'
            f'<small>{len(lst):,}점</small></a>'
            for display, value, lst in entries)
        sections.append(f'<section class="browse-group"><h2>{esc(label)}</h2>'
                        f'<div class="browse-links">{links}</div></section>')
    body = f"""<section class="browse">
<span class="eyebrow">Browse the Archive</span>
<h1>카테고리</h1>
<p class="browse-lead">제조사, 시리즈, 카테고리, 발매 연도, 종류별로 등록 피규어 {total:,}점을 나눠 볼 수 있습니다. 카테고리를 눌러 해당 피규어 목록으로 들어가세요.</p>
{''.join(sections)}
{ad_slot(cfg, "list", prefix="../", variant=0)}
</section>"""
    return simple_page(cfg, total, "카테고리", body, path="browse/index.html", prefix="../",
        description="제조사별·시리즈별·카테고리별·연도별·종류별로 피규어 아카이브를 둘러보는 카테고리 안내")

def browse_page(cfg, total, kind, group_label, display, value, lst, groups):
    prefix = "../../"
    shown = lst[:BROWSE_CARD_LIMIT]
    cards = "".join(card_html(it, prefix) for it in shown)
    more = ""
    if len(lst) > len(shown):
        q = {"maker": "maker", "series": "series"}.get(kind)
        more = (f'<p class="browse-more">전체 {len(lst):,}점 중 {len(shown)}점을 먼저 보여 줍니다. '
                + (f'<a href="{prefix}index.html?{q}={urllib.request.quote(value)}#collection">목록에서 전체 보기 →</a>'
                   if q else f'<a href="{prefix}index.html#collection">피규어 목록에서 필터로 전체 보기 →</a>')
                + "</p>")
    siblings = ""
    for k2, label2, entries in groups:
        if k2 == kind:
            links = "".join(
                f'<a href="{browse_slug(k2, v2)}.html">{esc(d2)}<small>{len(l2):,}점</small></a>'
                for d2, v2, l2 in entries if v2 != value)
            siblings = (f'<section class="browse-group"><h2>다른 {esc(group_label)} 카테고리</h2>'
                        f'<div class="browse-links">{links}</div></section>')
    seo = SERIES_SEO.get(value) if kind == "series" else None
    title = seo["title"] if seo else f"{display} 피규어"
    lead = seo["lead"] if seo else (
        f"샐러맨더 피규어 아카이브에 기록된 {display} 피규어 {len(lst):,}점입니다. "
        "각 기록에서 제조사, 시리즈, 발매일, 발매가와 식별용 작은 썸네일을 확인할 수 있습니다.")
    body = f"""<section class="browse">
<p class="crumb"><a href="{prefix}index.html">홈</a> / <a href="../index.html">카테고리</a> / {esc(group_label)} / <b>{esc(display)}</b></p>
<span class="eyebrow">{esc(group_label)} · {len(lst):,}점</span>
<h1>{esc(title)}</h1>
<p class="browse-lead">{esc(lead)}</p>
{series_seo_section(prefix, lst) if seo else ''}
<div class="grid">{cards}</div>
{more}
{ad_slot(cfg, "list", prefix=prefix, variant=len(lst))}
{siblings}
</section>
{json_ld({"@context": "https://schema.org", "@type": "ItemList",
          "name": f"{display} 피규어", "numberOfItems": len(lst),
          "itemListElement": [{"@type": "ListItem", "position": n + 1,
                               "url": cfg["canonical_base"].rstrip("/") + f"/figures/{x['uid']}.html",
                               "name": x.get("display_name") or x["character"]} for n, x in enumerate(shown[:30])]})}"""
    return simple_page(cfg, total, title, body,
        path=f"browse/{kind}/{browse_slug(kind, value)}.html", prefix=prefix,
        description=seo["description"] if seo else
        f"{display} 피규어 {len(lst)}점 목록 — 넨도로이드·피그마·스케일 피규어의 발매일, 발매가, 사진 정보")


def premium_page(cfg, total):
    """프리미엄 안내. 베타 기간에는 결제 없이 전체 기능을 연다."""
    body = f"""<section class="browse premium">
<span class="eyebrow">Premium Beta</span>
<h1>프리미엄 베타 — 지금은 무료입니다</h1>
<p class="browse-lead">샐러맨더 프리미엄은 수집가를 위한 기록 도구입니다. 베타 기간 동안 결제 없이
모든 기능을 열어 둡니다. 회원가입만 하면 바로 쓸 수 있습니다.</p>
<div class="browse-group"><h2>베타에서 열리는 기능</h2>
<div class="browse-links">
<a href="browse/index.html">가격 변동 그래프 전체 기간<small>상세 페이지</small></a>
<a href="new.html">신제품 발표 모아보기<small>매시간 수집</small></a>
<a href="mypage.html">보유·위시리스트 기록<small>마이페이지</small></a>
<a href="report.html">발매·가격 알림 베타 신청<small>제보로 신청</small></a>
</div></div>
<p class="browse-lead">가격 그래프는 매일 쌓이는 발매가 이력을 주식 차트처럼 보여 줍니다.
없는 과거 가격은 만들지 않으며, 발매가는 실시간 시세가 아닙니다.
발매·가격 알림은 베타 신청자에게 먼저 열어 드립니다.</p>
{ad_slot(cfg, "list", variant=2)}
<p class="browse-more">정식 출시 시 가격과 결제 방식은 커뮤니티에 먼저 안내합니다.
베타 기간에 가입한 회원은 정식 출시 후에도 혜택을 우선 적용받습니다.</p>
</section>"""
    return simple_page(cfg, total, "프리미엄 베타", body, path="premium.html",
        description="샐러맨더 프리미엄 베타 — 가격 변동 그래프 전체 기간과 발매·가격 알림을 결제 없이 무료로 여는 베타 안내")

GUIDE_PAGES = [
    ("genuine", "피규어 정품 확인 가이드",
     "넨도로이드·피그마·스케일 피규어 정품과 가품을 구별하는 확인 포인트",
     """<p class="browse-lead">마켓플레이스에는 정품과 가품이 섞여 있습니다. 구매 전에 아래를 확인하세요.</p>
<div class="browse-group"><h2>확인 포인트</h2><div class="browse-links">
<a href="../browse/index.html">제조사 공식 사진과 대조하기<small>카테고리</small></a>
<a href="../report.html">가품 의심 제보하기<small>제보하기</small></a>
</div></div>
<p class="browse-lead">1. 박스 인쇄 품질과 홀로그램 스티커(제조사별 상이)를 확인합니다.
2. 샐러맨더 상세 페이지의 공식 사진과 도색·조형·부속품을 대조합니다.
3. 지나치게 싼 가격은 가품 신호입니다. 발매가와 비교해 보세요.
4. 판매자 정보와 반품 조건을 확인하고, 공식 스토어 구매를 우선합니다.</p>
<p class="browse-lead">샐러맨더는 가품 위험이 있는 마켓플레이스 제휴 링크를 넣지 않습니다.
공식 스토어 링크는 정품 취급이 확인된 곳만 연결합니다.</p>"""),
    ("nendoroid", "넨도로이드 번호 보는 법",
     "넨도로이드 번호와 재판·한정 표기를 읽는 법, 번호로 피규어 찾는 법",
     """<p class="browse-lead">넨도로이드는 발매 순서대로 번호가 붙습니다. 번호가 클수록 최근 제품입니다.
재판 제품은 같은 번호로 다시 나오며, 한정판은 번호 뒤에 표기가 붙기도 합니다.</p>
<div class="browse-group"><h2>번호로 찾기</h2><div class="browse-links">
<a href="../browse/index.html">종류별 카테고리에서 넨도로이드 보기<small>카테고리</small></a>
<a href="../new.html">최신 발표 넨도로이드<small>신제품</small></a>
</div></div>
<p class="browse-lead">샐러맨더 상세 페이지에서 제조사, 시리즈, 발매일, 발매가와
가격 변동 그래프를 함께 확인할 수 있습니다.</p>"""),
]

def guide_page(cfg, total, slug, title, description, body_html):
    body = f"""<section class="browse">
<p class="crumb"><a href="../index.html">홈</a> / 가이드 / <b>{esc(title)}</b></p>
<span class="eyebrow">Guide</span>
<h1>{esc(title)}</h1>
{body_html}
{ad_slot(cfg, "list", prefix="../", variant=1)}
</section>"""
    return simple_page(cfg, total, title, body, path=f"guide/{slug}.html",
                       prefix="../", description=description)

def app_page(cfg, total):
    body = """<section class="browse">
<p class="crumb"><a href="index.html">홈</a> / <b>앱 설치</b></p>
<span class="eyebrow">App</span>
<h1>샐러맨더 앱으로 설치하기</h1>
<p class="browse-lead">샐러맨더는 앱 스토어를 거치지 않고 홈 화면에 바로 설치할 수 있습니다.
설치하면 주소창 없이 전체 화면으로 열리고, 이전에 본 피규어는 오프라인에서도 볼 수 있습니다.</p>
<div class="browse-group"><h2>안드로이드 (크롬)</h2>
<p class="browse-lead">사이트 아래에 뜨는 <b>앱 설치</b> 버튼을 누르거나, 크롬 메뉴(⋮)에서
<b>앱 설치</b> 또는 <b>홈 화면에 추가</b>를 선택하세요.</p></div>
<div class="browse-group"><h2>아이폰·아이패드 (사파리)</h2>
<p class="browse-lead">하단 <b>공유</b> 버튼을 누르고 <b>홈 화면에 추가</b>를 선택하세요.
이름은 ‘샐러맨더’로 자동 입력됩니다.</p></div>
<div class="browse-group"><h2>PC (크롬·엣지)</h2>
<p class="browse-lead">주소창 오른쪽의 <b>설치</b> 아이콘을 누르면 바탕화면 앱으로 설치됩니다.</p></div>
<p class="browse-lead">설치해도 계정과 보유·위시리스트 기록은 그대로 이어집니다.
삭제는 다른 앱처럼 아이콘을 길게 눌러 제거하면 됩니다.</p>
</section>"""
    return simple_page(cfg, total, "앱 설치", body, path="app.html",
                       description="샐러맨더 피규어 아카이브를 안드로이드·아이폰·PC 홈 화면에 앱으로 설치하는 방법")

def board_page(cfg, total):
    return simple_page(cfg, total, "커뮤니티",
        '<div id="boardRoot" data-prefix=""><p class="cm-loading">게시판을 불러오는 중…</p></div>',
        community=True, path="board.html",
        description="피규어 수집 이야기, 질문, 인증샷을 나누는 샐러맨더 피규어 아카이브 커뮤니티 게시판")

def post_page(cfg, total):
    return simple_page(cfg, total, "게시글",
        '<div id="postRoot" data-prefix=""><p class="cm-loading">글을 불러오는 중…</p></div>',
        noindex=True, community=True, path="post.html")

def mypage_page(cfg, total):
    return simple_page(cfg, total, "마이페이지",
        '<div id="myPage" data-prefix=""><p class="my-loading">불러오는 중…</p></div>',
        noindex=True, path="mypage.html")

LEGAL_DATE = "2026년 12월 20일"
OPERATOR_NAME = "샐러맨더 운영자"

def legal_contact(cfg):
    email = html.escape(str(cfg.get("contact_email") or "").strip(), quote=True)
    return f'<a href="mailto:{email}">{email}</a>'

def privacy_page(cfg, total):
    operator = OPERATOR_NAME
    contact = legal_contact(cfg)
    body = f"""<article class="legal">
<span class="eyebrow">Privacy Policy</span>
<h1>개인정보처리방침</h1>
<p class="legal-date">시행일: {LEGAL_DATE} · 운영자: {operator}</p>
<p>샐러맨더 — 피규어 아카이브(이하 “사이트”)는 회원의 개인정보를 아래와 같이 처리합니다. 수집 항목을 최소로 유지하는 것을 원칙으로 합니다.</p>
<h2>1. 수집하는 개인정보 항목</h2>
<ul>
<li>회원가입 시(필수): 이메일 주소, 비밀번호(암호화되어 저장되며 운영자도 원본을 볼 수 없습니다), 닉네임</li>
<li>회원가입 시(선택): 성별, 생년월일 — 입력하지 않아도 가입과 서비스 이용에 불이익이 없습니다</li>
<li>선택: 신제품·발매 알림 메일 수신 동의 여부, 프로필 소개·아바타</li>
<li>서비스 이용 중 생성: 보유/위시리스트 표시 기록, 평점·댓글·게시글, 접속 로그(보안·장애 대응 목적)</li>
</ul>
<p>성별과 생년월일은 공개 프로필에 표시하지 않습니다. 실명, 전화번호, 주소, 결제 정보는 수집하지 않습니다.</p>
<h2>2. 수집·이용 목적</h2>
<ul>
<li>회원 식별과 로그인, 내 컬렉션·위시리스트 저장</li>
<li>동의한 회원에게 신제품·발매 알림 발송(선택 동의 시에만)</li>
<li>선택 입력한 성별·생년월일은 연령대·성별 분포 등 개인을 식별하지 않는 통계 산출과, 그에 기반한 콘텐츠·행사 기획 및 서비스 개선</li>
<li>부정 이용 방지와 서비스 안정성 확보</li>
</ul>
<h2>3. 보유·이용 기간과 파기</h2>
<p>성별·생년월일은 마이페이지에서 언제든 수정하거나 비워 삭제할 수 있습니다. 회원 탈퇴 시 성별·생년월일을 포함한 프로필, 컬렉션, 위시리스트 기록과 본인이 쓴 평점·댓글·게시글을 지체 없이 삭제합니다. 법령상 보존 의무가 있는 경우 해당 기간 동안만 분리 보관 후 파기합니다.</p>
<h2>4. 제3자 제공</h2>
<p>회원의 개인정보를 제3자에게 제공하거나 판매하지 않습니다. 법령에 근거한 요청이 있는 경우에만 예외로 합니다.</p>
<h2>5. 처리 위탁과 국외 이전</h2>
<p>회원 인증과 데이터 저장은 Supabase(Supabase Inc.)의 클라우드 서비스를 이용합니다. 이에 따라 이메일, 닉네임, 선택 입력한 성별·생년월일, 컬렉션 기록이 Supabase 서버가 위치한 국외(미국 등)로 이전·저장될 수 있습니다. 사이트 호스팅은 GitHub Pages를 이용합니다.</p>
<h2>6. 회원의 권리</h2>
<p>회원은 언제든지 자신의 개인정보를 조회·수정할 수 있고, 탈퇴를 통해 삭제를 요청할 수 있습니다. 계정 삭제는 앱을 삭제한 뒤에도 <a href="delete-account.html">계정 삭제 요청 페이지</a>에서 가입 이메일로 요청할 수 있습니다. 알림 수신 동의는 언제든지 철회할 수 있습니다. 그 밖의 요청은 {contact} 으로 보내 주세요.</p>
<h2>7. 쿠키와 로컬 저장소</h2>
<p>로그인 상태 유지와 화면 테마(다크 모드) 설정을 위해 브라우저 저장소를 사용합니다. 광고가 게재되는 경우 광고 사업자가 쿠키를 사용할 수 있으며, 이는 브라우저 설정에서 차단할 수 있습니다.</p>
<h2>8. 개인정보 보호책임자</h2>
<p>{operator} · 문의: {contact}</p>
<h2>9. 방침 변경</h2>
<p>이 방침이 바뀌면 시행일과 변경 내용을 사이트에 공지합니다.</p>
</article>"""
    return simple_page(cfg, total, "개인정보처리방침", body, path="privacy.html")

def terms_page(cfg, total):
    operator = OPERATOR_NAME
    contact = legal_contact(cfg)
    body = f"""<article class="legal">
<span class="eyebrow">Terms of Service</span>
<h1>이용약관</h1>
<p class="legal-date">시행일: {LEGAL_DATE} · 운영자: {operator}</p>
<h2>1. 목적</h2>
<p>이 약관은 샐러맨더 — 피규어 아카이브(이하 “사이트”)가 제공하는 피규어 정보 아카이브와 회원 서비스(내 컬렉션, 위시리스트 등)의 이용 조건을 정합니다.</p>
<h2>2. 서비스 내용</h2>
<ul>
<li>피규어 정보(제조사, 시리즈, 발매일, 발매가 등)와 사진의 열람</li>
<li>회원가입 후 보유·위시리스트 기록 저장</li>
<li>평점·댓글, 게시판(자유/질문/인증샷) 등 커뮤니티 기능. 거래 글은 받지 않습니다.</li>
</ul>
<h2>3. 정보의 정확성</h2>
<p>사이트의 발매가는 발매 당시 가격(일부 환산 참고가)이며 현재 중고 시세는 아닙니다. 정보와 사진의 권리는 각 제조사와 원작 권리자에게 있으며, 사진 출처는 상세 페이지에 표기합니다. 삭제·수정 요청은 제보 창구로 등록 번호와 함께 보내 주세요.</p>
<h2>4. 회원가입과 계정</h2>
<ul>
<li>회원가입은 이메일과 닉네임으로 하며, 성별·생년월일은 선택 입력입니다. 타인의 정보를 도용해서는 안 됩니다.</li>
<li>계정과 비밀번호 관리 책임은 회원 본인에게 있습니다.</li>
<li>회원은 언제든지 탈퇴할 수 있으며, 탈퇴 시 회원 데이터는 개인정보처리방침에 따라 삭제됩니다.</li>
</ul>
<h2>5. 금지 행위</h2>
<ul>
<li>타인의 개인정보 노출, 욕설·혐오 표현, 도배·스팸</li>
<li>불법 복제물 거래 등 법령에 위반되는 행위</li>
<li>사이트 운영을 방해하는 자동화 수집·공격 행위</li>
</ul>
<p>위반 시 게시물 숨김, 이용 제한, 회원 자격 정지가 있을 수 있습니다.</p>
<h2>6. 광고와 제휴 링크</h2>
<p>사이트에는 광고와 쇼핑몰 제휴 링크가 포함될 수 있습니다. 제휴 링크를 통한 구매 시 운영자에게 수수료가 지급될 수 있으며, 구매 계약은 회원과 해당 쇼핑몰 사이에 성립합니다.</p>
<h2>7. 책임의 한계</h2>
<p>사이트는 무료로 제공되며, 정보의 완전성·정확성을 보증하지 않습니다. 천재지변, 외부 서비스(Supabase, GitHub 등) 장애로 인한 중단에 대해 운영자는 고의·중과실이 없는 한 책임을 지지 않습니다.</p>
<h2>8. 약관 변경</h2>
<p>약관이 바뀌면 시행일과 변경 내용을 사이트에 공지합니다. 변경 후에도 서비스를 계속 이용하면 변경된 약관에 동의한 것으로 봅니다.</p>
<h2>9. 문의</h2>
<p>{operator} · {contact}</p>
</article>"""
    return simple_page(cfg, total, "이용약관", body, path="terms.html")


# --- 신제품 발표 페이지 (홍보 콘텐츠) ---
# 수집 후보 큐(data/candidates.jsonl)에서 자동 생성한다. 검수 전 후보이므로
# "발표 정보(검수 전)"로 표시하고 확정 정보와 구분한다(docs/community_ads_plan.md 6절).
def load_candidates(path=None):
    p = Path(path) if path else ROOT / "data" / "candidates.jsonl"
    if not p.exists():
        return []
    out = []
    for line in p.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            c = json.loads(line)
        except ValueError:
            continue
        if c.get("status") in ("pending_review", "approved"):
            out.append(c)
    out.sort(key=lambda c: (c.get("source") or {}).get("fetched_at", ""), reverse=True)
    return out

def new_page(cfg, total, candidates):
    base = cfg["canonical_base"].rstrip("/")
    cards = []
    for c in candidates:
        f, ex, src = c.get("fields") or {}, c.get("extracted") or {}, c.get("source") or {}
        imgs = [i for i in (c.get("images") or []) if safe_url(i.get("source_url"))]
        title = f.get("character") or ex.get("title") or "이름 미정"
        maker = ex.get("manufacturer_official") or f.get("manufacturer") or ""
        series = ex.get("series_official") or f.get("series") or ""
        price = ""
        if isinstance(ex.get("price"), (int, float)):
            price = f"{ex['price']:,.0f} {ex.get('price_currency') or ''}".strip()
        release = ex.get("release_month") or f.get("release_date") or "발매월 미정"
        fetched = (src.get("fetched_at") or "")[:10]
        cand_adult = bool(adult_reason({
            "character": title, "series": series, "memo": ex.get("memo") or "",
            "english_name": ex.get("title_en") or ex.get("name_en") or "",
            "manufacturer": maker, "position": f.get("position") or ex.get("position") or "Scale"}))
        cand_thumb = external_thumb_rel(f"candidate-{c.get('candidate_id')}") if c.get("candidate_id") else ""
        img_html = (f'<span class="matte"><span class="pos">발표 정보</span>'
                    f'<img loading="lazy" src="{esc(cand_thumb)}" alt="{esc(title)}">'
                    f'{"<span class=\"adult-badge\">성인</span>" if cand_adult else ""}</span>'
                    if cand_thumb else '<span class="matte"><span class="noimg">작은 썸네일 준비 중</span></span>')
        attribution = next((i.get("attribution") for i in imgs if i.get("attribution")), "")
        official = safe_url(src.get("url"))
        link = (f'<a class="shop" href="{esc(official)}" target="_blank" rel="noopener">공식 페이지에서 크게 보기</a>'
                if official else "")
        cards.append(
            f'<article class="card new-card{" adult" if cand_adult else ""}">{img_html}<span class="body">'
            f'<span class="meta-row"><span class="no">{esc(fetched)}</span><span>{esc(series)}</span></span>'
            f'<h4>{esc(title)}</h4>'
            f'<span class="maker">{esc(maker)} · {esc(POS_LABEL.get(f.get("position"), f.get("position") or ""))}</span>'
            f'<span class="price-row"><span class="price">{esc(price or "가격 미정")}<small>공식 발표가</small></span>'
            f'<span class="year">{esc(release)}</span></span>'
            f'<span class="new-credit">{esc(attribution)}</span>{link}</span></article>')
    body = f"""<section class="new-arrivals">
<span class="eyebrow">New Announcements</span>
<h1>오늘 발표된 피규어</h1>
<p class="new-lead">제조사 공식 페이지에서 매시간 수집한 신제품 발표 정보입니다. 검수 전 단계라 가격·발매월이 바뀔 수 있으며, 확정된 정보는 피규어 도감에 등록됩니다. 현재 {len(candidates)}건이 검수 대기 중입니다.</p>
<div class="grid new-grid">{''.join(cards) if cards else '<p>아직 수집된 발표 정보가 없습니다.</p>'}</div>
{ad_slot(cfg, "list", variant=1)}
</section>"""
    return simple_page(cfg, total, "오늘 발표된 피규어", body, path="new.html",
                       description=f"제조사 공식 발표 기준 신제품 피규어 {len(candidates)}건 — 넨도로이드·피그마·스케일 신작 발표 정보를 매시간 수집해 공개합니다.")


# --- 행사 캘린더 (1단계: 목록+달력+필터+공식 링크) ---
# 데이터는 data/events.json. 공식 출처 링크가 있는 행사만 싣고,
# 재고는 보장하지 않는다. 수집·검수 규칙은 docs/events.md 참고.
def load_events():
    p = ROOT / "data" / "events.json"
    if not p.exists():
        return []
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except (ValueError, OSError):
        return []
    events = [e for e in data.get("events", []) if safe_url(e.get("source_url"))]
    events.sort(key=lambda e: (e.get("end") or "", e.get("start") or ""))
    return events

# 행사 작품명 -> 도감 시리즈 표기 (표기가 갈리는 작품만 명시, 나머지는 같은 이름으로 찾는다)
EVENT_SERIES_ALIASES = {
    "체인소 맨": ["체인소 맨"],
    "마법소녀 마도카 마기카": ["마법소녀 마도카☆마기카"],
    "단간론파": ["단간론파", "슈퍼 단간론파 2×2"],
    "SPY×FAMILY": ["스파이 패밀리"],
    "죠죠의 기묘한 모험": ["죠죠의 기묘한 모험", "죠죠의 기묘한 모험 제7부 스틸 볼 런"],
}

def event_catalog_links(events, items):
    """행사 카드에 도감 시리즈 링크를 붙인다. 시리즈 갈래 페이지(5점 이상)가
    있으면 그쪽으로, 없으면 목록 검색으로 보낸다. 도감에 없는 작품은 링크 없음."""
    from collections import Counter
    counts = Counter(it["series"] for it in items)
    for e in events:
        links = []
        for label in e.get("series") or []:
            names = []
            for name in EVENT_SERIES_ALIASES.get(label, [label]):
                canonical = canonical_series(name)
                if canonical not in names:
                    names.append(canonical)
            n = sum(counts.get(x, 0) for x in names)
            if not n:
                continue
            main = max(names, key=lambda x: counts.get(x, 0))
            if counts.get(main, 0) >= 5:
                href = f"browse/series/{browse_slug('series', main)}.html"
            else:
                href = "index.html?q=" + urllib.request.quote(label) + "#collection"
            links.append({"label": label, "count": n, "href": href})
        e["catalog_links"] = links
    return events

def events_page(cfg, total, events, items=()):
    events = event_catalog_links(events, items)
    base = cfg["canonical_base"].rstrip("/")
    cities = []
    for e in events:
        for c in re.split(r"[·,]", e.get("city") or ""):
            c = c.strip()
            if c and c not in cities:
                cities.append(c)
    city_btns = "".join(
        f'<button type="button" data-ev-filter="city" data-value="{esc(c)}">{esc(c)}</button>'
        for c in cities)
    body = f"""<section class="events">
<span class="eyebrow">Event Calendar</span>
<h1>피규어 행사 캘린더</h1>
<p class="new-lead">국내 피규어·굿즈 팝업스토어, 페어, 콜라보 카페 일정을 공식 출처와 함께 모았습니다.
날짜를 누르면 그날 열리는 행사만 볼 수 있습니다.</p>
<p class="event-disclaimer">행사 일정과 판매 상품은 주최 측 사정으로 바뀔 수 있고, <b>재고는 보장하지 않습니다.</b>
방문 전에 각 행사의 공식 안내를 꼭 확인해 주세요. 특전은 소진 시 종료될 수 있습니다.</p>
<div class="event-layout">
<div class="event-cal">
<div class="cal-head"><button type="button" id="calPrev" aria-label="이전 달">←</button>
<strong id="calTitle"></strong>
<button type="button" id="calNext" aria-label="다음 달">→</button></div>
<div class="cal-grid" id="calGrid"></div>
<p class="cal-note">숫자는 그날 열리는 행사 수입니다. 날짜를 다시 누르면 전체를 봅니다.</p>
</div>
<div class="event-main">
<div class="event-filters">
<div class="event-filter-row" role="group" aria-label="유형">
<button type="button" class="on" data-ev-filter="type" data-value="all">전체</button>
<button type="button" data-ev-filter="type" data-value="popup">팝업스토어</button>
<button type="button" data-ev-filter="type" data-value="fair">페어</button>
</div>
<div class="event-filter-row" role="group" aria-label="지역">
<button type="button" class="on" data-ev-filter="city" data-value="all">전 지역</button>
{city_btns}
</div>
<input id="eventSearch" type="search" placeholder="작품·장소 검색 (예: 주술회전, 홍대)" aria-label="행사 검색">
<label class="event-ended"><input type="checkbox" id="eventEnded"> 종료된 행사도 보기</label>
<span class="event-count" id="eventCount"></span>
</div>
<div class="event-list" id="eventList"></div>
<p class="event-report">빠진 행사가 있나요? 공식 안내 링크와 함께
<a href="report.html">제보하기</a>로 알려 주세요. 확인 후 반영합니다.</p>
{ad_slot(cfg, "list", variant=3)}
</div>
</div>
<script type="application/json" id="eventsData">{json.dumps(events, ensure_ascii=False).replace("</", "<\\/")}</script>
</section>"""
    return simple_page(cfg, total, "피규어 행사 캘린더", body, path="events.html",
        description=f"국내 피규어·굿즈 팝업스토어와 페어 일정 {len(events)}건 — 기간, 장소, 공식 안내 링크를 한곳에서 확인하세요. 재고는 보장하지 않습니다.",
        extra_scripts=f'<script src="assets/events.js?v={ASSET_V}"></script>')


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--snapshot", default=str(ROOT / "data" / "sheet_snapshot_raw.json"))
    ap.add_argument("--csv", default="")
    ap.add_argument("--csv-url", action="store_true")
    ap.add_argument("--images-dir", default=str(ORIG_IMAGES))
    ap.add_argument("--out", default=str(ROOT / "dist"))
    ap.add_argument("--data-dir", default=str(ROOT / "data"))
    args = ap.parse_args()

    cfg = json.loads((ROOT / "config" / "site_config.json").read_text(encoding="utf-8"))
    header, items = load_rows(args)
    items.sort(key=lambda x: (x["uid"] is None, x["uid"]))
    report = validate(items, args.images_dir)
    sugg = normalization_suggestions(items)
    legacy = legacy_maps(items)

    missing_set = set(report["missing_image_files"])
    for it in items:
        it["missing_images"] = [im for im in it["images"] if im in missing_set]
        it["available_images"] = [im for im in it["images"] if im not in missing_set]
    photo_applied, photo_warnings = apply_photo_credits(items, load_photo_credits())
    for it in items:
        it["official_url"] = official_page_url(it)
    report["photo_credit_sidecar_entries"] = photo_applied
    report["photo_credit_warnings"] = photo_warnings
    data_dir, out = Path(args.data_dir), Path(args.out)
    data_dir.mkdir(parents=True, exist_ok=True)
    public = [{k: v for k, v in it.items() if not k.startswith("_")} for it in items]
    (data_dir / "items.json").write_text(json.dumps(public, ensure_ascii=False, indent=1, sort_keys=True), encoding="utf-8")
    (data_dir / "validation_report.json").write_text(json.dumps(report, ensure_ascii=False, indent=1, sort_keys=True), encoding="utf-8")
    (data_dir / "normalization_suggestions.json").write_text(json.dumps(sugg, ensure_ascii=False, indent=1, sort_keys=True), encoding="utf-8")
    (data_dir / "legacy_id_map.json").write_text(json.dumps(legacy, ensure_ascii=False, indent=1, sort_keys=True), encoding="utf-8")
    md = [
        "# 데이터 검증 보고서", "",
        f"- 전체 항목: {report['total_items']:,}개 (uid {report['uid_min']}~{report['uid_max']})",
        f"- uid 중복: {len(report['uid_duplicates'])}개 / uid 누락 구간: {len(report['uid_gaps'])}개",
        f"- 이미지 없는 항목: {len(report['items_without_image'])}개 {report['items_without_image']}",
        f"- 시트가 참조하는 이미지: {report['referenced_images']:,}개 (고유 {report['referenced_unique_images']:,}개)",
        f"- 시트에 있는데 파일 없는 이미지: {len(report['missing_image_files'])}개",
        f"- 파일은 있는데 시트에 없는 이미지: {len(report['orphan_image_files'])}개 (디스크 파일 {report['image_files_on_disk']:,}개)",
        f"- 중복 행 그룹: {report['duplicate_row_groups']}개 (초과 {report['duplicate_row_excess']}행)",
        f"- 빈 필드: {report['empty_fields']}",
        f"- 매니아 시세 수집값 있는 행: {report['mania_price_nonempty']}개",
        f"- 제휴링크가 새 상세 주소(/figures/<uid>.html)와 다른 행: {report['affiliate_link_mismatch_count']:,}개",
        "", "자세한 목록은 validation_report.json, 표기 정규화 제안은 normalization_suggestions.json 참고.",
        "정규화는 자동 적용하지 않는다. 승인한 매핑만 시트나 매핑 파일에 반영할 것.", ""]
    (data_dir / "validation_report.md").write_text("\n".join(md), encoding="utf-8")

    if out.exists(): shutil.rmtree(out)
    (out / "figures").mkdir(parents=True)
    (out / "items").mkdir(parents=True)
    (out / "data").mkdir(parents=True)
    (out / "assets").mkdir(parents=True)
    for name in ["style.css", "app.js", "member.js", "community.js", "feedback.js", "delete-account.js", "price-chart.js", "pwa.js", "events.js", "lightbox.js"]:
        shutil.copyfile(ROOT / "assets" / name, out / "assets" / name)
    if SUPABASE:
        (out / "assets" / "member-config.js").write_text(
            "window.FM_SUPABASE=" + json.dumps(SUPABASE) + ";\n", encoding="utf-8")
    icons_src = ROOT / "assets" / "icons"
    if icons_src.is_dir():
        (out / "assets" / "icons").mkdir(parents=True, exist_ok=True)
        for icon in sorted(icons_src.glob("*.png")):
            shutil.copyfile(icon, out / "assets" / "icons" / icon.name)
    # 게시본 items.json은 작은 썸네일 경로만 노출한다. 외부 원본 사진 URL과
    # 두 번째 이후 사진 파일명은 넣지 않는다(내부 data/items.json은 수집·썸네일 생성용).
    public_items = []
    for it in items:
        pub = {k: v for k, v in it.items() if not k.startswith("_")}
        pub["thumbnail"] = item_thumbnail_rel(it)
        pub["available_images"] = (it.get("available_images") or [])[:1]
        pub["images"] = (it.get("images") or [])[:1]
        pub["external_images"] = []
        credit = dict(pub.get("photo_credit") or {})
        credit.pop("source_url", None)
        credit.pop("images", None)
        pub["photo_credit"] = credit
        public_items.append(pub)
    (out / "data" / "items.json").write_text(
        json.dumps(public_items, ensure_ascii=False, indent=1, sort_keys=True), encoding="utf-8")
    shutil.copyfile(data_dir / "legacy_id_map.json", out / "data" / "legacy_id_map.json")
    candidates = load_candidates()
    events = load_events()
    (out / "index.html").write_text(index_page(cfg, items, events, candidates), encoding="utf-8")
    (out / "new.html").write_text(new_page(cfg, len(items), candidates), encoding="utf-8")
    (out / "events.html").write_text(events_page(cfg, len(items), events, items), encoding="utf-8")
    (out / "board.html").write_text(board_page(cfg, len(items)), encoding="utf-8")
    (out / "post.html").write_text(post_page(cfg, len(items)), encoding="utf-8")
    (out / "mypage.html").write_text(mypage_page(cfg, len(items)), encoding="utf-8")
    (out / "privacy.html").write_text(privacy_page(cfg, len(items)), encoding="utf-8")
    (out / "terms.html").write_text(terms_page(cfg, len(items)), encoding="utf-8")
    (out / "report.html").write_text(report_page(cfg, len(items)), encoding="utf-8")
    (out / "delete-account.html").write_text(delete_account_page(cfg, len(items)), encoding="utf-8")
    (out / "premium.html").write_text(premium_page(cfg, len(items)), encoding="utf-8")
    (out / "app.html").write_text(app_page(cfg, len(items)), encoding="utf-8")
    (out / "guide").mkdir(parents=True, exist_ok=True)
    for slug, gtitle, gdesc, gbody in GUIDE_PAGES:
        (out / "guide" / f"{slug}.html").write_text(
            guide_page(cfg, len(items), slug, gtitle, gdesc, gbody), encoding="utf-8")
    groups = browse_groups(items)
    (out / "browse").mkdir(parents=True, exist_ok=True)
    (out / "browse" / "index.html").write_text(
        browse_index_page(cfg, len(items), groups), encoding="utf-8")
    browse_paths = ["browse/index.html"]
    for kind, label, entries in groups:
        (out / "browse" / kind).mkdir(parents=True, exist_ok=True)
        for display, value, lst in entries:
            rel = f"browse/{kind}/{browse_slug(kind, value)}.html"
            (out / rel).write_text(
                browse_page(cfg, len(items), kind, label, display, value, lst, groups),
                encoding="utf-8")
            browse_paths.append(rel)

    # 옛 시리즈 표기 페이지 주소 보존: canonical 시리즈 페이지로 리다이렉트한다.
    # sitemap에는 canonical만 넣고, 리다이렉트 페이지는 canonical 링크로 신호를 넘긴다.
    series_counts = Counter(it["series"] for it in items)
    alias_targets = dict(SERIES_ALIAS_TO_CANONICAL)
    original_targets = defaultdict(set)
    for it in items:
        if it.get("original_series") and it["original_series"] != it["series"]:
            original_targets[it["original_series"]].add(it["series"])
    for original, targets in original_targets.items():
        if len(targets) == 1:
            alias_targets.setdefault(original, next(iter(targets)))
    series_redirects = 0
    for alias, canonical in sorted(alias_targets.items()):
        if alias == canonical:
            continue
        rel = f"browse/series/{browse_slug('series', alias)}.html"
        if (out / rel).exists():
            continue
        if series_counts.get(canonical, 0) >= 5:
            target_rel = f"browse/series/{browse_slug('series', canonical)}.html"
            target = f"{browse_slug('series', canonical)}.html"
        else:
            target_rel = f"index.html?series={urllib.request.quote(canonical)}#collection"
            target = f"../../{target_rel}"
        canonical_url = cfg["canonical_base"].rstrip("/") + "/" + target_rel.split("#")[0]
        (out / rel).write_text(
            f'<!DOCTYPE html><html lang="ko"><head><meta charset="utf-8">'
            f'<title>{esc(alias)} 피규어 목록 이동</title>'
            f'<link rel="canonical" href="{esc(canonical_url)}">'
            f'<meta name="robots" content="noindex,follow">'
            f'<meta http-equiv="refresh" content="0; url={esc(target)}"></head>'
            f'<body><p>{esc(alias)} 시리즈는 {esc(canonical)}로 합쳐졌습니다. '
            f'<a href="{esc(target)}">새 목록으로 이동</a></p>'
            f'<script>location.replace({json.dumps(target)})</script></body></html>',
            encoding="utf-8")
        series_redirects += 1

    browse_keys = frozenset((kind, value) for kind, _label, entries in groups
                            for _display, value, _lst in entries)
    by_series = defaultdict(list)
    for it in items: by_series[it["series"]].append(it)
    by_character = character_related_map(items)
    uids_sorted = [it["uid"] for it in items]
    for idx, it in enumerate(items):
        prev_uid = uids_sorted[idx-1] if idx > 0 else None
        next_uid = uids_sorted[idx+1] if idx + 1 < len(items) else None
        (out / "figures" / f"{it['uid']}.html").write_text(
            detail_page(it, by_series, cfg, prev_uid, next_uid, total=len(items),
                        browse_keys=browse_keys, related_character=by_character.get(it["uid"], ())), encoding="utf-8")

    # 옛 items/N.html (0~2749) -> uid N+1의 /figures/ 주소로 리다이렉트.
    # 도메인이 만료돼 살아 있는 유입은 없지만, 과거 공유 링크를 위해 유지한다.
    for old, uid in legacy["old_items"].items():
        target = f"../figures/{uid}.html"
        (out / "items" / f"{old}.html").write_text(
            f'<!DOCTYPE html><html lang="ko"><head><meta charset="utf-8">'
            f'<title>이동 중</title><link rel="canonical" href="{cfg["canonical_base"].rstrip("/")}/figures/{uid}.html">'
            f'<meta http-equiv="refresh" content="0; url={target}"></head>'
            f'<body><p><a href="{target}">새 주소로 이동</a></p>'
            f'<script>location.replace("{target}")</script></body></html>',
            encoding="utf-8")
    (out / "redirects.json").write_text(json.dumps({
        "old_items_to_uid": legacy["old_items"],
        "old_items_to_url": {k: f"/figures/{v}.html" for k, v in legacy["old_items"].items()},
        "old_query_id_to_uid": legacy["old_query_id"],
        "note": "old items/N.html redirects to /figures/<N+1>.html; old ?id=N is converted in index app.js via legacy_id_map.json.",
    }, ensure_ascii=False, indent=1, sort_keys=True), encoding="utf-8")

    # 공식 사진은 식별용 작은 썸네일 1장만 게시한다. optimized_images/full의
    # 큰 파일과 두 번째 이후 사진은 repo에 보존하되 게시본에는 넣지 않는다.
    opt = ROOT / "optimized_images"
    copied = {"thumb": 0, "thumb_external": 0, "full": 0}
    keep_stems = {Path(it["available_images"][0]).stem for it in items if it.get("available_images")}
    if opt.is_dir():
        src_dir = opt / "thumb"
        dst_dir = out / "images" / "thumb"
        dst_dir.mkdir(parents=True, exist_ok=True)
        if src_dir.is_dir():
            for src in src_dir.glob("*.webp"):
                if src.stem not in keep_stems and src.stem.rstrip(".") not in {x.rstrip(".") for x in keep_stems}:
                    continue
                dst = dst_dir / src.name
                try:
                    os.link(src, dst)
                except OSError:
                    shutil.copyfile(src, dst)
                copied["thumb"] += 1
        ext_src = opt / "thumb_external"
        ext_dst = out / "images" / "thumb_external"
        ext_dst.mkdir(parents=True, exist_ok=True)
        keep_ext = {f"uid-{it['uid']}.webp" for it in items if item_thumbnail_rel(it).startswith("images/thumb_external/")}
        keep_ext |= {f"candidate-{c['candidate_id']}.webp" for c in candidates
                     if c.get("candidate_id") and external_thumb_rel(f"candidate-{c['candidate_id']}")}
        if ext_src.is_dir():
            for src in ext_src.glob("*.webp"):
                if src.name not in keep_ext:
                    continue
                dst = ext_dst / src.name
                try:
                    os.link(src, dst)
                except OSError:
                    shutil.copyfile(src, dst)
                copied["thumb_external"] += 1
    mascot = Path(args.images_dir) / "mascot.png"
    if not mascot.exists():
        mascot = ROOT / "assets" / "mascot.png"  # 원본 폴더 없는 Actions용
    if mascot.exists():
        (out / "images").mkdir(parents=True, exist_ok=True)
        shutil.copyfile(mascot, out / "images" / "mascot.png")

    base = cfg["canonical_base"].rstrip("/")
    urls = ([f"{base}/", f"{base}/new.html", f"{base}/events.html", f"{base}/board.html", f"{base}/report.html",
             f"{base}/delete-account.html", f"{base}/premium.html", f"{base}/app.html"]
            + [f"{base}/guide/{slug}.html" for slug, _t, _d, _b in GUIDE_PAGES]
            + [f"{base}/{p}" for p in browse_paths]
            + [f"{base}/figures/{it['uid']}.html" for it in items if not it.get("adult")])
    sitemap = ['<?xml version="1.0" encoding="UTF-8"?>',
               '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">']
    sitemap += [f"<url><loc>{esc(u)}</loc></url>" for u in urls]
    sitemap.append("</urlset>")
    (out / "sitemap.xml").write_text("\n".join(sitemap) + "\n", encoding="utf-8")
    # 주의: github.io 하위 주소에서는 이 robots.txt가 도메인 루트가 아니라
    # 크롤러가 읽지 못할 수 있다. 커스텀 도메인 연결 시 루트에서 효력이 생긴다.
    (out / "robots.txt").write_text(
        f"User-agent: *\nAllow: /\nDisallow: /mypage.html\nDisallow: /post.html\n"
        f"Sitemap: {base}/sitemap.xml\n", encoding="utf-8")
    # ads.txt, 구글 검증 파일, CNAME(커스텀 도메인) 등 루트 정적 파일 보존
    static_dir = ROOT / "static"
    if static_dir.is_dir():
        for f in static_dir.iterdir():
            if f.is_file():
                shutil.copyfile(f, out / f.name)
            elif f.is_dir():
                shutil.copytree(f, out / f.name, dirs_exist_ok=True)

    print(json.dumps({
        "items": len(items), "detail_pages": len(list((out/'figures').glob('*.html'))),
        "legacy_pages": len(list((out/'items').glob('*.html'))),
        "sitemap_urls": len(urls), "browse_pages": len(browse_paths), "new_candidates": len(candidates), "events": len(events),
        "without_image": len(report["items_without_image"]),
        "missing_image_files": len(report["missing_image_files"]),
        "orphan_image_files": len(report["orphan_image_files"]),
        "uid_duplicates": report["uid_duplicates"], "uid_gaps": report["uid_gaps"],
        "optimized_images_in_dist": copied,
        "photo_credit_sidecar_entries": photo_applied,
        "photo_credit_warnings": photo_warnings,
        "adult_items": sum(1 for it in items if it.get("adult")), "series_kinds": len(series_counts), "series_redirects": series_redirects, "official_links": sum(1 for it in items if official_page_url(it)),
    }, ensure_ascii=False))

if __name__ == "__main__":
    main()
