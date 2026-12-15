#!/usr/bin/env python3
"""도감화 5차 배치(GOODSMILE 잔여 299건 전용): 재분석 + 추가 스테이징.

- 기존 스테이징(batch1~4)에 없는 manufacturer=GOODSMILE 299건만 대상.
- batch4 매칭 실패 원인을 분류하고, 기준을 다듬어 재매칭한다:
  발음기호 제거(Shūichi->shuichi), 장음 정규화(ou/uu/oo), 동의어·표기
  정규화(Vacance->Vacation, Thai->Thailand, Clear Color->Translucent Color,
  Shooting Star->Meteor, Shrine Maiden->Priestess, Cat Ear->Catgirl 등
  근거 있는 것만), 버전 토큰(DX/Basic/연도/색상/사이즈) 가중·불일치 가드,
  시리즈 접두 토큰 감점 완화(공식 제목이 DB명 접미부에 포함되면 우대),
  번호 역추출(Nendoroid Basic 2774, 1492DX 등), 2순위 마진 재계산.
- goodsmile.com 공식 인덱스 보강: batch4가 수집하지 않은 카테고리
  (Nendoroid Surprise/Plus/Petite/Co-de/Swacchao/Jumbo/Playsets,
  Harmonia humming, POP UP PARADE 하위, Action Figure/Hyper Body,
  G.S. Collection, Non-Scale/Other Figure)를 robots·호스트당 3초 간격·
  캐시로 수집한다. 기존 인덱스 파일은 수정하지 않고, 보강분은
  매칭 파일 안에 함께 기록한다.
- 오매칭 방지: 확신 낮은 건 스테이징하지 않고 후보 정보와 함께 검수
  후보로 남긴다. 이미 다른 uid에 스테이징된 공식 제품 URL/제목과
  충돌하거나, 이번 배치 안에서 같은 제품을 가리키는 건은 검수로 분리.
- 산출물(전용 파일만): data/enrichment_batch5_gs.jsonl,
  data/enrichment_batch5_gs_matching.json,
  data/enrichment_batch5_gs_summary.json. 시트·저장소·공유 파일 수정 없음,
  사진은 URL+출처만 기록(파일 복사 없음). 발매일 교정 후보와 검수
  플래그는 레코드 diff/flags에 담는다.

사용법:
  python3 scripts/enrich_batch5_gs.py --phase index|match|fetch|all [--interval 3]
"""
import argparse, collections, html, json, math, re, sys, threading, time
import unicodedata, urllib.parse
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
from collectors.base import BlockedError, HttpClient, now_iso  # noqa: E402
from collectors.manufacturers import GoodSmileAdapter  # noqa: E402
import enrich_batch1 as b1  # noqa: E402
import enrich_batch3 as b3  # noqa: E402
import enrich_batch4 as b4  # noqa: E402

STAGING_PATH = ROOT / "data" / "enrichment_batch5_gs.jsonl"
MATCH_PATH = ROOT / "data" / "enrichment_batch5_gs_matching.json"
SUMMARY_PATH = ROOT / "data" / "enrichment_batch5_gs_summary.json"
BATCH_NAME = "enrich_batch5_gs_2026-12-15"

# batch4가 수집하지 않은 goodsmile.com 카테고리 (검색 페이지 categoryList 기준)
SUPPLEMENT_CATS = {
    "nendoroid_surprise": 63, "nendoroid_ez": 93, "nendoroid_jumbo": 57,
    "nendoroid_co_de": 51, "nendoroid_swacchao": 61, "nendoroid_playsets": 41,
    "nendoroid_petite": 21, "nendoroid_plus": 36, "nendoroid_petite_friends": 35,
    "harmonia_humming": 62, "pop_up_parade_l": 134, "pop_up_parade_xl": 135,
    "pop_up_parade_sp": 136, "pop_up_parade_swacchao": 137,
    "pop_up_parade_beach_queens": 140, "action_figure": 20,
    "action_figure_parent": 131, "gs_collection": 145,
    "gs_collection_signature": 146, "non_scale_figure": 9, "other_figure": 42,
}

STOP = {"nendoroid", "figma", "the", "ver", "version", "figure", "good",
        "smile", "company", "scale", "pop", "up", "parade", "hello",
        "moderoid", "plamax", "plamatea", "and", "of", "a", "an", "x",
        "feat", "no"}
# 공식 제목에만 있어도 버전 차이로 보지 않는 서술 토큰 (감점만 약하게)
GENERIC_EXTRA = {"hatsune", "devil", "angel", "wolf", "type", "outfit",
                 "clothes", "dress", "refreshing", "lab", "coat", "cyber",
                 "rerelease", "coming", "age", "ceremony", "casual",
                 "blue", "ballad", "school", "uniform", "rubber", "mascot",
                 "collection", "edition", "stage", "shielder", "neutrophil",
                 "japanese", "kun", "female", "male", "set", "gakuen",
                 "high", "academy", "anniversary", "community", "chest",
                 "movement", "commemoration", "little", "riding", "hood",
                 "beyond", "journey", "end", "escape", "queen", "value", "th"}
# 버전 판별 토큰: 불일치/추가 시 강하게 감점
DISTINGUISHING = {"dx", "basic", "box", "pieces", "piece", "set", "l", "xl",
                  "sp", "another", "color", "limited", "exclusive",
                  "special", "edition", "light", "dark", "black", "white",
                  "red", "blue", "green", "pink", "orange", "yellow",
                  "purple", "brown", "gray", "grey", "gold", "silver",
                  "cream", "peach", "cinnamon", "almond", "milk", "natural",
                  "stripes", "polka", "dots", "mint", "chocolate"}
COLORS = {"black", "white", "red", "blue", "green", "pink", "orange",
          "yellow", "purple", "brown", "gray", "gold", "silver", "cream",
          "peach", "mint"}
# 구(句) 단위 동의어/별칭 정규화 (근거 있는 것만, 양쪽에 동일 적용)
PHRASE_MAP = [
    ("shooting star", "meteor"),
    ("shrine maiden", "priestess"),
    ("cat ear", "catgirl"),
    ("clear color", "translucent color"),
    ("devil may cry 5", "dmc5"),
    ("devil may cry", "dmc"),
    ("amamiya ren", "p5r protagonist"),      # 페르소나5 주인공 공식 표기
    ("naruhodo ryuichi", "phoenix wright"),  # 역전재판 현지화명
    ("mitsurugi reiji", "miles edgeworth"),  # 역전재판 현지화명
    ("custom head", "customizable head"),
    ("cat ears", "catgirl"),
    ("kai ni", "kai ii"),
    ("peacoat", "p coat"),
    ("anglerfish team", "ankou team"),
    ("rival schools", "other high schools"),
    ("yue ru", "yueru"),
    ("mao xing", "maoxing"),
    ("sayo samonji", "sayosamonji"),
    ("lovelive", "love live"),
]
TOKEN_MAP = {"vacance": "vacation", "thai": "thailand", "grey": "gray",
             "vyrn": "vee", "boy": "male", "girl": "female",
             "girls": "female", "cheerleaders": "cheerleader",
             "gatchan": "gacchan", "petit": "petite"}
# 영어 일반어는 장음 정규화를 적용하지 않는다 (outfit->otfit 방지)
NO_FOLD = {"outfit", "pouch", "house", "outdoor", "would", "you", "your",
           "cautious", "blood", "school", "good", "moon", "soon", "room",
           "cool", "tool", "food", "book", "look", "took", "foot", "door",
           "floor", "poor", "tour", "source", "course", "group", "young",
           "country", "double", "trouble", "enough", "through", "though",
           "thought", "brought", "bought", "sought", "fought", "journey",
           "woody", "cookie", "boogie", "youtuber", "cooking", "hood",
           "wood", "stood", "understood", "neighborhood", "childhood"}


def load_jsonl(path):
    if not path.exists():
        return []
    return [json.loads(l) for l in path.read_text(encoding="utf-8").splitlines() if l.strip()]


def ascii_fold(s):
    s = unicodedata.normalize("NFKD", s or "")
    s = "".join(c for c in s if not unicodedata.combining(c))
    return s.lower()


def roman_fold(t):
    # 장음 표기 흔들림: Tooru/Toru, Souji/Soji, Giyuu/Giyu, Kanou/Kano
    t = t.replace("ou", "o").replace("uu", "u").replace("oo", "o")
    return t


def token_list(s):
    """정규화 토큰 리스트(순서 유지). 동의어 적용 여부를 함께 반환하지 않음."""
    text = ascii_fold(s)
    # 괄호 안 YoRHa 설명은 버전 정보가 아니라 제거 (2B/9S)
    text = re.sub(r"\(yorha[^)]*\)", " ", text)
    for src, dst in PHRASE_MAP:
        text = text.replace(src, dst)
    toks = []
    for raw in re.findall(r"[a-z0-9]+", text):
        # 1492dx -> 1492, dx / 9s -> 9, s / ump9 -> ump, 9
        parts = re.findall(r"[a-z]+|[0-9]+", raw)
        for p in parts:
            p = TOKEN_MAP.get(p, p)
            if len(p) > 4 and p.endswith("s") and not p.endswith("ss"):
                p = p[:-1]  # yukatas->yukata, pieces->piece
                p = TOKEN_MAP.get(p, p)
            if p in STOP:
                continue
            p = roman_fold(p) if p.isalpha() and p not in NO_FOLD and raw not in NO_FOLD else p
            if p not in STOP:
                toks.append(p)
    return toks


def token_set(s):
    return set(token_list(s))


def synonym_notes(db_name, official_title):
    notes = []
    low_db, low_off = ascii_fold(db_name), ascii_fold(official_title)
    pairs = [("vacance", "vacation"), ("thai", "thailand"),
             ("clear color", "translucent color"), ("meteor", "shooting star"),
             ("shrine maiden", "priestess"), ("cat ear", "catgirl"),
             ("amamiya ren", "p5r protagonist"),
             ("naruhodo ryuichi", "phoenix wright"),
             ("mitsurugi reiji", "miles edgeworth"), ("vyrn", "vee")]
    for a, b in pairs:
        if a in low_db and b in low_off:
            notes.append(f"{a}->{b}")
    if any(ord(c) > 127 for c in (official_title or "")):
        notes.append("diacritic_fold")
    return notes


# ---------------------------------------------------------------- index
def fetch_supplement(client):
    entries, totals = [], {}
    for name, cat_id in SUPPLEMENT_CATS.items():
        offset, total, got_all = 0, None, []
        while total is None or offset < total:
            body, _ = client.get(b3.list_url(cat_id, offset),
                                 cache_ttl_sec=7 * 24 * 3600)
            got, total = b3.parse_list_page(body, name)
            if not got:
                break
            for e in got:
                e.update(source="new", category=name)
            got_all += got
            offset += b3.PAGE_LIMIT
        totals[name] = total
        entries += got_all
        print(f"[index] {name}({cat_id}): {len(got_all)}/{total}건 "
              f"(요청 {client.requests}, 캐시 {client.cache_hits})", flush=True)
    by_key = {}
    for e in entries:
        by_key.setdefault((e["source"], e["official_product_id"]), e)
    entries = sorted(by_key.values(),
                     key=lambda e: int(e["official_product_id"]))
    print(f"[index] 보강 인덱스 고유 {len(entries)}건")
    return entries, totals


# ---------------------------------------------------------------- lines
def line_of_entry(e):
    t = e["title"] or ""
    # [SMILE VALUE 2025] / (Box) 같은 접두사를 떼고 라인 판정
    t = re.sub(r"^\s*(\[[^\]]*\]|\([^)]*\))\s*", "", t)
    low = t.lower()
    cat = e.get("category") or ""
    if low.startswith("hyper body"):
        return "hyper_body"
    if low.startswith("harmonia humming"):
        return "harmonia_humming"
    if low.startswith("harmonia bloom"):
        return "harmonia_bloom"
    if low.startswith("harmonia"):
        return "harmonia"
    if low.startswith(("plamatea", "moderoid", "plamax")):
        return "plastic_model"
    if low.startswith("pop up parade"):
        return "pop_up_parade"
    if low.startswith("hello! good smile") or low.startswith("huggy good smile"):
        return "hello"
    for prefix, line in [("nendoroid doll", "nendoroid_doll"),
                         ("nendoroid more", "nendoroid_more"),
                         ("nendoroid surprise", "nendoroid_surprise"),
                         ("nendoroid plus", "nendoroid_plus"),
                         ("nendoroid petite", "nendoroid_petite"),
                         ("nendoroid co-de", "nendoroid_co_de"),
                         ("nendoroid swacchao", "nendoroid_swacchao"),
                         ("nendoroid jumbo", "nendoroid_jumbo"),
                         ("nendoroid playset", "nendoroid_playset")]:
        if low.startswith(prefix):
            return line
    if cat in ("nendoroid_surprise", "nendoroid_plus", "nendoroid_petite",
               "nendoroid_co_de", "nendoroid_swacchao", "nendoroid_jumbo",
               "nendoroid_playsets", "harmonia_humming"):
        return cat.rstrip("s") if cat.endswith("playsets") else cat
    if cat.startswith("pop_up_parade"):
        return "pop_up_parade"
    if cat in ("nendoroid_doll", "nendoroid_more", "hello_good_smile"):
        return "hello" if cat == "hello_good_smile" else cat
    if low.startswith("nendoroid"):
        return "nendoroid"
    if low.startswith("figma"):
        return "figma"
    return "scale_other"


def allowed_lines(item):
    en = (item.get("english_name") or "").lower()
    pos = item.get("position") or ""
    checks = [("hyper body", {"hyper_body"}),
              ("harmonia humming", {"harmonia_humming"}),
              ("harmonia", {"harmonia", "harmonia_bloom", "harmonia_humming"}),
              ("plamatea", {"plastic_model"}), ("moderoid", {"plastic_model"}),
              ("plamax", {"plastic_model"}),
              ("pop up parade", {"pop_up_parade"}),
              ("hello! good smile", {"hello"}),
              ("nendoroid doll", {"nendoroid_doll"}),
              ("nendoroid more", {"nendoroid_more"}),
              ("nendoroid surprise", {"nendoroid_surprise"}),
              ("nendoroid plus", {"nendoroid_plus"}),
              ("nendoroid petite", {"nendoroid_petite"}),
              ("nendoroid petit", {"nendoroid_petite"}),
              ("nendoroid co-de", {"nendoroid_co_de"}),
              ("nendoroid swacchao", {"nendoroid_swacchao"}),
              ("nendoroid jumbo", {"nendoroid_jumbo"}),
              ("nendoroid playset", {"nendoroid_playset"})]
    for kw, lines in checks:
        if kw in en:
            return lines
    if pos == "Nendoroid":
        return {"nendoroid"}
    if pos == "figma":
        return {"figma"}
    if pos == "Scale":
        return {"scale_other", "pop_up_parade"}
    if pos == "Mini":
        return {"hello", "nendoroid", "scale_other", "pop_up_parade"}
    if pos == "Hyper Body":
        return {"hyper_body"}
    return set()


def extract_number(item):
    """번호 역추출: Nendoroid Basic 2774 / 1492DX / figma SP-161 등."""
    en = item.get("english_name") or ""
    m = re.search(r"(?i)\b(nendoroid|figma)\s+(?:basic\s+)?(SP|EX)?[-\s]?(\d{1,4})(DX)?\b", en)
    if not m:
        m = re.search(r"(?i)\b(nendoroid|figma)\s+(?:basic\s+)?(SP|EX)?(\d{1,4})(DX)\b", en)
    if not m:
        return None
    line = m.group(1).lower()
    num = f"{(m.group(2) or '').upper()}{m.group(3)}"
    return line, num, bool(m.group(4))


def norm_official_number(raw):
    if not raw:
        return None
    return re.sub(r"[^A-Z0-9]", "", str(raw).upper()) or None


# ---------------------------------------------------------------- matching
def build_pool(supplement):
    pool = b4.load_pool()
    seen = {(e["source"], e["official_product_id"]): e for e in pool}
    added = []
    for e in supplement:
        k = (e["source"], e["official_product_id"])
        if k not in seen:
            seen[k] = dict(e)
            pool.append(seen[k])
            added.append(e)
        else:
            # 이미 있는 제품이면 카테고리 정보만 병합 (POP L 사이즈 등)
            cats = seen[k].setdefault("_categories", [])
            if e.get("category") and e["category"] not in cats:
                cats.append(e["category"])
    return pool, added


def staged_conflicts():
    urls, titles = {}, {}
    for b in (1, 2, 3, 4):
        for r in load_jsonl(ROOT / "data" / f"enrichment_batch{b}.jsonl"):
            urls.setdefault(r["source_url"], []).append(r["uid"])
            title = (r.get("extracted") or {}).get("title")
            if title:
                key = " ".join(sorted(token_set(title)))
                titles.setdefault(key, []).append(r["uid"])
    return urls, titles


def match_all(items_gs, pool, batch4_decisions):
    for e in pool:
        e["_line"] = line_of_entry(e)
        e["_toks"] = token_set(e["title"])
        # 카테고리로만 구분되는 사이즈 표기 (POP UP PARADE L/XL/SP)
        cats = [e.get("category") or ""] + e.get("_categories", [])
        if "pop_up_parade_l" in cats:
            e["_toks"].add("l")
        if "pop_up_parade_xl" in cats:
            e["_toks"].add("xl")
        if "pop_up_parade_sp" in cats:
            e["_toks"].add("sp")
    df = collections.Counter()
    for e in pool:
        for t in e["_toks"]:
            df[t] += 1
    n = len(pool)

    def weight(t):
        if len(t) == 1:
            return 1.5
        w = math.log((n + 1) / (df.get(t, 0) + 1)) + 0.5
        if t.isdigit() or (t in DISTINGUISHING and t not in ("box", "piece", "pieces")):
            w *= 1.6
        if re.fullmatch(r"(19|20)\d{2}", t):
            w *= 0.6
        return min(w, 9.0)

    inv = collections.defaultdict(list)
    for j, e in enumerate(pool):
        for t in e["_toks"]:
            inv[t].append(j)
    by_number = collections.defaultdict(list)
    for j, e in enumerate(pool):
        num = norm_official_number(e.get("number"))
        if num and e["_line"] in ("nendoroid", "figma"):
            by_number[(e["_line"], num)].append(j)

    decisions = []
    for item in items_gs:
        db_seq = token_list(item.get("english_name"))
        # 캐릭터 필드의 박스 표기는 Surprise 박스 상품 판별에 사용
        char_ko = item.get("character") or ""
        box_hint = "박스" in char_ko
        for ko, hint in [("러버마스코트", ["rubber", "mascot"]),
                         ("러버스트랩", ["rubber", "strap"]),
                         ("빨간망토", ["little", "red", "riding", "hood"]),
                         ("이스케이프 퀸", ["escape", "queen"]),
                         ("원더랜드 바니", ["wonderland", "bunny"]),
                         ("스마일밸류", ["value", "2025", "outfit"])]:
            if ko in char_ko:
                db_seq = db_seq + [t for t in hint if t not in db_seq]
        if "신극장판" in char_ko and "surprise" in (item.get("english_name") or "").lower():
            db_seq = db_seq + [t for t in ["new", "theatrical", "edition"]
                               if t not in db_seq]
        a = set(db_seq)
        num_info = extract_number(item)
        cand_idx = set()
        for t in a:
            cand_idx.update(inv.get(t, []))
        if num_info:
            cand_idx.update(by_number.get((num_info[0], num_info[1]), []))
            # DX 번호는 공식 번호가 1492-DX 형태일 수 있다
            cand_idx.update(by_number.get((num_info[0], num_info[1] + "DX"), []))
        lines = allowed_lines(item)
        scored, excluded = [], collections.Counter()
        db_years = {t for t in a if re.fullmatch(r"(19|20)\d{2}", t)}
        db_digits = {t for t in a if t.isdigit()}
        db_colors = a & COLORS
        for j in cand_idx:
            e = pool[j]
            if e["_line"] not in lines:
                excluded["line_guard"] += 1
                continue
            b = e["_toks"]
            if not b:
                continue
            inter = a & b
            if not inter and not (num_info and norm_official_number(e.get("number"))):
                continue
            off_years = {t for t in b if re.fullmatch(r"(19|20)\d{2}", t)}
            if db_years and off_years and not (db_years & off_years):
                excluded["year_mismatch"] += 1
                continue
            off_colors = b & COLORS
            if db_colors and off_colors and not (db_colors & off_colors):
                excluded["color_mismatch"] += 1
                continue
            if ("female" in a and "male" in b and "female" not in b) or \
                    ("male" in a and "female" in b and "male" not in b):
                excluded["gender_mismatch"] += 1
                continue
            # Basic 에디션 불일치는 다른 제품으로 본다
            if ("basic" in a) != ("basic" in b):
                excluded["basic_mismatch"] += 1
                continue
            # 숫자 토큰이 양쪽에 있는데 겹치지 않으면 버전 불일치
            # (연도 제외: Playset 08 vs 09, Mark 85 vs 50 등)
            off_digits = {t for t in b if t.isdigit()} - off_years
            db_digits_ny = db_digits - db_years
            if db_digits_ny and off_digits and not (db_digits_ny & off_digits):
                # 번호 역추출 숫자는 공식 제목에 없을 수 있어 제외 대상에서 뺀다
                num_digits = {num_info[1].lstrip("SPEX")} if num_info else set()
                if not (db_digits_ny - num_digits) or \
                        not ((db_digits_ny - num_digits) & off_digits) and \
                        (db_digits_ny - num_digits):
                    excluded["digit_mismatch"] += 1
                    continue
            extra_db = a - b
            extra_off = b - a
            # 시리즈 접두 토큰: 첫 공통 토큰보다 앞에 있는 DB 전용 토큰
            last_inter_pos = max([db_seq.index(t) for t in inter if t in db_seq],
                                 default=-1)
            prefix_extra = {t for t in extra_db
                            if t in db_seq and db_seq.index(t) < last_inter_pos}
            suffix_extra = extra_db - prefix_extra
            w_inter = sum(weight(t) for t in inter)
            w_b = sum(weight(t) for t in b) or 1.0
            w_a = sum(weight(t) for t in a) or 1.0
            cont_off = w_inter / w_b
            # DB 포함도는 시리즈 접두 토큰을 1/4로만 감점
            penalty = 1.6 * sum(weight(t) * (2.0 if t.isdigit() else 1.0)
                                for t in suffix_extra) + \
                sum(weight(t) * (1.0 if df.get(t, 0) <= 25 else 0.25)
                    for t in prefix_extra)
            cont_db_adj = max(0.0, 1.0 - penalty / w_a)
            cont_db = w_inter / w_a
            jac_w = w_inter / (w_a + w_b - w_inter) if (w_a + w_b - w_inter) else 0
            score = 0.55 * cont_off + 0.30 * cont_db_adj + 0.15 * jac_w
            if a == b:
                score += 0.05
            if db_seq and db_seq[-1] in inter:
                score += 0.03
            if db_years and off_years:
                score += 0.06 if db_years & off_years else 0.0
            elif db_years and not off_years:
                score -= 0.04
            if box_hint and "box" in b:
                score += 0.08
            if inter and db_seq:
                pos_bonus = sum(db_seq.index(t) / max(len(db_seq) - 1, 1)
                                for t in inter if t in db_seq) / len(inter)
                score += 0.05 * pos_bonus
            if "outfit set" in e["title"].lower() and \
                    "outfit" not in (item.get("english_name") or "").lower():
                score -= 0.08
            off_num = norm_official_number(e.get("number"))
            num_match = bool(num_info and off_num and
                             off_num in (num_info[1], num_info[1] + "DX"))
            if num_match:
                score += 0.35
            generic_extra = extra_off & GENERIC_EXTRA
            distinguishing_extra = {t for t in extra_off - GENERIC_EXTRA
                                    if t in DISTINGUISHING or t.isdigit()}
            scored.append({
                "score": round(score, 4), "jaccard_w": round(jac_w, 4),
                "cont_official": round(cont_off, 4),
                "cont_db": round(cont_db, 4),
                "cont_db_adj": round(cont_db_adj, 4),
                "num_match": num_match, "title": e["title"], "url": e["url"],
                "source": e["source"], "category": e.get("category"),
                "line": e["_line"], "number": e.get("number"),
                "official_product_id": e["official_product_id"],
                "official_tokens": sorted(b), "extra_db": sorted(extra_db),
                "prefix_extra_db": sorted(prefix_extra),
                "suffix_extra_db": sorted(suffix_extra),
                "extra_official": sorted(extra_off),
                "generic_extra_official": sorted(generic_extra),
                "distinguishing_extra_official": sorted(distinguishing_extra),
                "synonym_notes": synonym_notes(item.get("english_name"), e["title"]),
            })
        scored.sort(key=lambda x: (-x["score"], x["source"] != "archive"))
        # 같은 정규화 제목(archive/new 중복)은 하나의 후보로 묶는다
        uniq, seen_keys = [], {}
        for s in scored:
            k = (s["line"], " ".join(sorted(token_set(s["title"]))))
            if k in seen_keys:
                seen_keys[k]["alt_urls"].append(s["url"])
                continue
            s = dict(s, alt_urls=[])
            seen_keys[k] = s
            uniq.append(s)
        top = uniq[0] if uniq else None
        second = uniq[1]["score"] if len(uniq) > 1 else 0.0
        margin = round(top["score"] - second, 4) if top else None
        verdict, conf, rule = "no_candidate", None, None
        rare_db = {t for t in a if df.get(t, 0) <= 25 and not t.isdigit()
                   and t not in DISTINGUISHING}
        second_toks = set(uniq[1]["official_tokens"]) if len(uniq) > 1 else set()
        en_name = item.get("english_name") or ""
        amp_pos = en_name.find("&")
        amp_guard = amp_pos >= 0 and top and "&" not in top["title"] and \
            "&" not in (item.get("series") or "") and \
            top["line"] != "nendoroid_surprise" and \
            amp_pos > len(en_name) * 0.45 and \
            "battlefront & beyond" not in en_name.lower()
        if top and not amp_guard:
            exact = set(top["official_tokens"]) == a
            if top["num_match"] and top["cont_official"] >= 0.45:
                verdict, conf, rule = "accept", "high", "number_match"
            elif exact and margin >= 0.02:
                verdict, conf, rule = "accept", "high", "exact_tokens"
            elif (top["cont_official"] >= 0.99 and not top["suffix_extra_db"]
                  and (len(top["official_tokens"]) >= 2
                       or (top["official_tokens"]
                           and df[top["official_tokens"][0]] <= 30))
                  and margin >= 0.05):
                verdict, conf, rule = "accept", "high", "official_subset_series_prefix"
            elif (top["cont_db"] >= 0.99
                  and not (set(top["extra_official"]) - GENERIC_EXTRA)
                  and margin >= 0.05):
                verdict, conf, rule = "accept", "medium", "db_subset_descriptor_extra"
            elif (top["cont_official"] >= 0.70 and not top["suffix_extra_db"]
                  and not (set(top["extra_official"]) - GENERIC_EXTRA)
                  and margin >= 0.06):
                verdict, conf, rule = "accept", "medium", "series_prefix_descriptor_extra"
            elif (top["score"] >= 0.78 and top["cont_official"] >= 0.8
                  and top["cont_db_adj"] >= 0.7 and margin >= 0.08
                  and len(top["distinguishing_extra_official"]) == 0):
                verdict, conf, rule = "accept", "medium", "weighted_similarity"
            elif (top["cont_db"] >= 0.99 and len(top["extra_official"]) <= 3
                  and not top["distinguishing_extra_official"]
                  and margin >= 0.08 and top["score"] >= 0.6):
                verdict, conf, rule = "accept", "medium", "unique_character_descriptor"
            elif (rare_db and rare_db <= set(top["official_tokens"])
                  and not rare_db <= second_toks and margin >= 0.01
                  and not (set(top["extra_official"]) & {"snow", "sakura", "racing"})
                  and top["cont_db_adj"] >= 0.72
                  and not [t for t in top["distinguishing_extra_official"]
                           if not (t.isdigit() and "anniversary" in top["extra_official"])]
                  and top["score"] >= 0.55):
                verdict, conf, rule = "accept", "medium", "rare_token_unique"
            elif (len(uniq) == 1 and rare_db & set(top["official_tokens"])
                  and top["score"] >= 0.5
                  and not top["distinguishing_extra_official"]):
                verdict, conf, rule = "accept", "medium", "sole_candidate_rare_token"
            elif (len(rare_db & set(top["official_tokens"])) >= 2
                  and not (rare_db & set(top["official_tokens"])) <= second_toks
                  and not top["suffix_extra_db"] and margin >= 0.01
                  and top["score"] >= 0.65
                  and not top["distinguishing_extra_official"]):
                verdict, conf, rule = "accept", "medium", "inter_rare_token_unique"
            elif (top["score"] >= 0.54 and margin >= 0.09
                  and not top["suffix_extra_db"]
                  and len(top["extra_official"]) <= 3
                  and not (set(top["extra_official"]) & {"snow", "sakura", "racing"})
                  and not top["distinguishing_extra_official"]):
                verdict, conf, rule = "accept", "medium", "descriptor_extra_margin"
            elif (db_years and db_years <= set(top["official_tokens"])
                  and not db_years <= second_toks and top["cont_db"] >= 0.99
                  and len(top["extra_official"]) <= 1):
                verdict, conf, rule = "accept", "medium", "year_match_unique"
            elif (box_hint and "box" in set(top["official_tokens"])
                  and top["cont_db"] >= 0.99
                  and set(top["extra_official"]) <= {"6", "piece", "rerelease", "8"}):
                verdict, conf, rule = "accept", "medium", "box_product_exact"
            elif top["score"] >= 0.45 or (top["cont_official"] >= 0.5
                                          and top["score"] >= 0.4):
                verdict, conf, rule = "review", "low", "below_accept_threshold"
        elif top:
            verdict, conf, rule = "review", "low", "ampersand_set_guard"
        if verdict == "review" and top:
            inter_toks = set(top["official_tokens"]) & a
            if inter_toks and inter_toks <= {"dx", "edition", "extension",
                                             "set", "parts", "case", "face",
                                             "more", "doll", "plus", "surprise",
                                             "petite", "outfit", "dress", "up"}:
                verdict, conf, rule = "no_candidate", None, "generic_token_only_match"
        b4d = batch4_decisions.get(item["uid"])
        decisions.append({
            "uid": item["uid"], "manufacturer": item.get("manufacturer"),
            "position": item.get("position"), "series": item.get("series"),
            "character": item.get("character"),
            "english_name": item.get("english_name"),
            "release_date": item.get("release_date"), "scale": item.get("scale"),
            "batch4_verdict": b4d["verdict"] if b4d else None,
            "batch4_margin": b4d.get("margin") if b4d else None,
            "db_tokens": sorted(a), "extracted_number": num_info[1] if num_info else None,
            "allowed_lines": sorted(lines),
            "verdict": verdict, "confidence": conf, "rule": rule,
            "margin": margin, "top": top, "candidates": uniq[:5],
            "excluded": dict(excluded),
        })
    return decisions


def classify_cause(item, decision, dup_names):
    """batch4 실패 원인 1차 분류 (299건 전수, 상호배타)."""
    en = (item.get("english_name") or "").lower()
    b4v = decision["batch4_verdict"]
    top = decision.get("top")
    if b4v is None:
        return "numbered_index_missing_licensed"
    if item.get("position") == "Hyper Body":
        return "line_guard_excluded_hyper_body"
    subline = None
    for kw, name in [("nendoroid surprise", "surprise"), ("nendoroid plus", "plus"),
                     ("nendoroid petite", "petite"), ("nendoroid co-de", "co_de"),
                     ("nendoroid swacchao", "swacchao"), ("nendoroid jumbo", "jumbo"),
                     ("nendoroid playset", "playset"),
                     ("harmonia humming", "harmonia_humming"),
                     ("plamatea", "plamatea")]:
        if kw in en:
            subline = name
            break
    if subline:
        return f"subline_category_gap_{subline}"
    if item.get("english_name") in dup_names:
        return "db_name_insufficient_duplicate_or_variant"
    if top and top.get("synonym_notes"):
        return "synonym_romanization_mismatch"
    if b4v == "no_candidate":
        # 정규화 후에도 후보가 없으면 인덱스 미등재(라이선스/신제품 등)
        if decision["verdict"] == "no_candidate":
            return "index_not_listed"
        return "token_normalization_gap"
    # review
    if decision["batch4_margin"] is not None and decision["batch4_margin"] < 0.05:
        if top and top.get("prefix_extra_db"):
            return "series_prefix_candidate_tie"
        return "multiple_candidates_ambiguous"
    return "similarity_boundary"


def apply_conflicts(decisions):
    staged_urls, staged_titles = staged_conflicts()
    # 이번 배치 안에서 같은 제품을 가리키는 accept 그룹
    groups = collections.defaultdict(list)
    for d in decisions:
        if d["verdict"] == "accept" and d["top"]:
            key = (d["top"]["line"],
                   " ".join(sorted(token_set(d["top"]["title"]))))
            groups[key].append(d["uid"])
    for d in decisions:
        d["conflict"] = None
        if d["verdict"] != "accept" or not d["top"]:
            continue
        urls = [d["top"]["url"]] + d["top"].get("alt_urls", [])
        hit_urls = {u: staged_urls[u] for u in urls if u in staged_urls}
        title_key = " ".join(sorted(token_set(d["top"]["title"])))
        hit_titles = staged_titles.get(title_key, [])
        key = (d["top"]["line"], title_key)
        dup_in_batch = [u for u in groups[key] if u != d["uid"]]
        if hit_urls or hit_titles:
            d["conflict"] = {"type": "staged_url_or_title_conflict",
                             "staged_uids": sorted({u for v in hit_urls.values()
                                                    for u in v} | set(hit_titles)),
                             "urls": list(hit_urls)}
        elif dup_in_batch:
            d["conflict"] = {"type": "duplicate_candidate_in_batch",
                             "other_uids": dup_in_batch}
        if d["conflict"]:
            d["verdict"] = "review"
            d["confidence"] = "low"
            d["rule"] = (d["rule"] or "") + "+conflict_to_review"
    return decisions


# ---------------------------------------------------------------- fetch
def fetch_record(client, item, decision):
    top = decision["top"]
    body = final_url = None
    last_exc = None
    for cand_url in [top["url"]] + list(top.get("alt_urls") or []):
        try:
            body, final_url = client.get(
                urllib.parse.quote(cand_url, safe=":/?&=+%#"),
                cache_ttl_sec=30 * 24 * 3600)
            break
        except Exception as exc:  # 404/인코딩 등은 대체 URL 시도
            last_exc = exc
    if body is None:
        raise RuntimeError(str(last_exc) if last_exc else "fetch failed")
    if "goodsmile.info" in final_url:
        parsed = b1.parse_product_page(final_url, body)
        parsed.update(jan=None, official_product_id=top["official_product_id"],
                      preorder_start=None, preorder_end=None)
        attribution = b1.ATTRIBUTION
    else:
        adapter = GoodSmileAdapter()
        pa = adapter.parse(final_url, body)
        ex, fields = pa["extracted"], pa["fields"]
        release_raw, months = b3.parse_release_months(body)
        parsed = {
            "title": fields.get("character"),
            "number": ex.get("product_number") or top.get("number"),
            "series_official": ex.get("series_official"),
            "manufacturer_official": ex.get("manufacturer_official"),
            "category_official": top["line"], "price": ex.get("price"),
            "price_currency": ex.get("price_currency"),
            "price_raw": f"¥{ex['price']:,}" if ex.get("price") else None,
            "release_month": months[-1] if months else None,
            "original_release_month": months[0] if len(months) > 1 else None,
            "rerelease_months": months[1:] if len(months) > 1 else [],
            "release_raw": release_raw, "release_info": release_raw,
            "released_by": ex.get("manufacturer_official"),
            "distributed_by": "Good Smile Company",
            "specifications": ex.get("specifications"),
            "sculptor": ex.get("sculptor"), "cooperation": None,
            "height_mm": ex.get("height_mm"), "scale_ratio": ex.get("scale_ratio"),
            "material": ex.get("material"), "copyright": ex.get("copyright"),
            "jan": ex.get("jan"), "official_product_id": ex.get("official_product_id"),
            "preorder_start": ex.get("preorder_start"),
            "preorder_end": ex.get("preorder_end"),
            "image_urls": pa["image_urls"],
        }
        attribution = b3.ATTRIBUTION
        # 구작 이관 제품 보정: 첫 갤러리 그룹 사진 + legacySpecs 발매 이력
        if len(parsed["image_urls"]) < 3 or not parsed["release_month"]:
            groups = collections.OrderedDict()
            for url_, gid in re.findall(
                    r'(?:src|data-zoom-src)="([^"]+/product/image/product/\d+/(\d+)/[^"]+\.(?:jpg|png|webp))"',
                    body):
                absolute = urllib.parse.urljoin(final_url, html.unescape(url_))
                groups.setdefault(gid, [])
                if absolute not in groups[gid]:
                    groups[gid].append(absolute)
            if groups and len(parsed["image_urls"]) < 3:
                first = next(iter(groups.values()))
                if len(first) > len(parsed["image_urls"]):
                    parsed["image_urls"] = first
            m = re.search(r"const legacySpecs = (\{.*?\});", body, re.S)
            if m and not parsed["release_month"]:
                try:
                    legacy = json.loads(m.group(1))
                except Exception:
                    legacy = {}
                info = legacy.get("Release Info") or ""
                month_names = {mm: i + 1 for i, mm in enumerate(
                    ["January", "February", "March", "April", "May", "June",
                     "July", "August", "September", "October", "November",
                     "December"])}
                months2 = sorted({f"{y}-{month_names[mn]:02d}" for mn, y in
                                  re.findall(r"(January|February|March|April|May|June|July|August|September|October|November|December)\s+(\d{4})", info)})
                if months2:
                    parsed["original_release_month"] = months2[0]
                    parsed["release_month"] = months2[-1]
                    parsed["rerelease_months"] = months2[1:]
                    parsed["release_raw"] = info.strip()
                    parsed["release_info"] = info.strip()
    if not parsed.get("title"):
        return None, {"uid": item["uid"], "reason": "parse_fail_no_title",
                      "url": final_url}
    # 페이지 제목 검증: 후보 제목 토큰과 충분히 겹쳐야 한다
    cand_toks = token_set(top["title"])
    page_toks = token_set(parsed["title"])
    overlap = len(cand_toks & page_toks) / len(cand_toks) if cand_toks else 0
    if overlap < 0.5 and not top["num_match"]:
        return None, {"uid": item["uid"], "reason": "page_title_mismatch",
                      "url": final_url, "candidate_title": top["title"],
                      "page_title": parsed["title"], "overlap": round(overlap, 3)}
    diff, flags = b1.make_diff(item, parsed)
    if decision["confidence"] == "medium":
        flags.append("name_match_medium")
    if len(parsed.get("image_urls") or []) < 3:
        flags.append("photos_lt_3")
    official_month = parsed.get("original_release_month") or parsed.get("release_month")
    if not official_month:
        flags.append("no_official_release_month")
    # 발매일 교정 후보를 diff에 명시 (공유 corrections 파일은 수정하지 않음)
    db_date = item.get("release_date")
    db_month = (db_date or "")[:7] or None
    if official_month:
        if not db_month:
            kind = "fill_blank"
        elif db_month == official_month:
            kind = "already_match"
        elif re.search(r"-(06-30|12-31)$", db_date or ""):
            kind = "placeholder_correction"
        else:
            kind = "conflict_correction"
        diff["release_correction_candidate"] = {
            "kind": kind, "db_release_date": db_date,
            "adopted_release_month": official_month,
            "adoption_basis": "official_original_month"
            if parsed.get("original_release_month") else "official_release_month",
            "latest_release_month": parsed.get("release_month"),
            "rerelease_months": parsed.get("rerelease_months") or [],
            "source_url": final_url, "status": "pending_bulk_approval"}
    else:
        diff["release_correction_candidate"] = None
    attr = attribution
    if parsed.get("copyright"):
        attr = f"{attr} / {parsed['copyright']}"
    record = {
        "status": "pending_review", "batch": BATCH_NAME,
        "uid": item["uid"], "line": top["line"],
        "number": parsed.get("number") or top.get("number"),
        "match": {"method": "name_series_v2", "confidence": decision["confidence"],
                  "rule": decision["rule"], "score": top["score"],
                  "jaccard_w": top["jaccard_w"],
                  "cont_official": top["cont_official"],
                  "cont_db_adj": top["cont_db_adj"], "margin": decision["margin"],
                  "index_title": top["title"], "index_source": top["source"],
                  "index_category": top.get("category"),
                  "synonym_notes": top.get("synonym_notes", []),
                  "candidates": decision["candidates"]},
        "source_url": final_url, "fetched_at": now_iso(),
        "db_snapshot": {k: item.get(k) for k in
                        ("manufacturer", "series", "character", "english_name",
                         "scale", "original_price", "release_date", "category",
                         "position")},
        "extracted": {k: v for k, v in parsed.items() if k != "image_urls"},
        "images": [{"source_url": u, "source_type": "official_page",
                    "rights_status": "unknown", "page_url": final_url,
                    "attribution": attr}
                   for u in (parsed.get("image_urls") or [])[:6]],
        "diff": diff, "flags": sorted(set(flags)),
    }
    return record, None


def phase_fetch(decisions, items_by_uid, interval):
    accepts = [d for d in decisions if d["verdict"] == "accept"]
    config = json.loads((ROOT / "config" / "collectors.json").read_text(encoding="utf-8"))
    groups = collections.defaultdict(list)
    for d in accepts:
        host = urllib.parse.urlsplit(d["top"]["url"]).netloc
        groups[host].append(d)
    records, failures = [], []
    lock = threading.Lock()
    stats = {"requests": 0, "cache_hits": 0, "blocked": False}

    def worker(host, group):
        client = HttpClient(config["user_agent"], min_interval=interval)
        for d in group:
            item = items_by_uid[d["uid"]]
            try:
                record, failure = fetch_record(client, item, d)
            except BlockedError as e:
                record, failure = None, {"uid": d["uid"], "reason": "blocked",
                                         "detail": str(e)}
                with lock:
                    failures.append(failure)
                    stats["blocked"] = True
                print(f"[fetch:{host}] BLOCKED uid={d['uid']}: {e}",
                      file=sys.stderr, flush=True)
                break
            except Exception as e:
                record, failure = None, {"uid": d["uid"], "reason": "fetch_fail",
                                         "detail": f"{type(e).__name__} {e}"}
            with lock:
                if record:
                    records.append(record)
                    d["fetch_outcome"] = "staged"
                elif failure:
                    failures.append(failure)
                    d["fetch_outcome"] = failure["reason"]
                    if d["verdict"] == "accept":
                        d["verdict"] = "review"
                        d["confidence"] = "low"
                        d["rule"] = (d["rule"] or "") + "+fetch_fail_to_review"
                done = len(records) + len(failures)
                if done % 25 == 0 or done == len(accepts):
                    print(f"[fetch] {done}/{len(accepts)} 성공 {len(records)} "
                          f"실패 {len(failures)}", flush=True)
        with lock:
            stats["requests"] += client.requests
            stats["cache_hits"] += client.cache_hits

    threads = [threading.Thread(target=worker, args=(h, g))
               for h, g in groups.items()]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    records.sort(key=lambda r: r["uid"])
    with open(STAGING_PATH, "w", encoding="utf-8") as f:
        for r in records:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    return records, failures, stats


# ---------------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--phase", default="all",
                    choices=["index", "match", "fetch", "all"])
    ap.add_argument("--interval", type=float, default=3.0)
    args = ap.parse_args()
    started = time.time()
    config = json.loads((ROOT / "config" / "collectors.json").read_text(encoding="utf-8"))
    client = HttpClient(config["user_agent"], min_interval=args.interval)

    items = json.loads((ROOT / "data" / "items.json").read_text(encoding="utf-8"))
    items_by_uid = {i["uid"]: i for i in items}
    staged_uids = set()
    for b in (1, 2, 3, 4):
        staged_uids |= {r["uid"] for r in load_jsonl(
            ROOT / "data" / f"enrichment_batch{b}.jsonl")}
    gs = [i for i in items if i["manufacturer"] == "GOODSMILE"
          and i["uid"] not in staged_uids]
    gs.sort(key=lambda i: i["uid"])
    print(f"[target] GOODSMILE 잔여 {len(gs)}건 "
          f"{dict(collections.Counter(i['position'] for i in gs))}")
    batch4 = json.loads((ROOT / "data" / "enrichment_batch4_matching.json")
                        .read_text(encoding="utf-8"))
    batch4_decisions = {d["uid"]: d for d in batch4["decisions"]}

    supplement, totals = [], {}
    if args.phase in ("index", "match", "fetch", "all"):
        supplement, totals = fetch_supplement(client)
    if args.phase == "index":
        print(json.dumps({"supplement_entries": len(supplement),
                          "totals": totals}, ensure_ascii=False, indent=1))
        return

    pool, added = build_pool(supplement)
    print(f"[pool] 기존+보강 {len(pool)}건 (신규 추가 {len(added)}건)")
    decisions = match_all(gs, pool, batch4_decisions)
    dup_names = {name for name, c in
                 collections.Counter(i["english_name"] for i in gs).items() if c > 1}
    for d in decisions:
        d["cause_batch4"] = classify_cause(items_by_uid[d["uid"]], d, dup_names)
    pre_conflict = collections.Counter(d["verdict"] for d in decisions)
    decisions = apply_conflicts(decisions)
    verdicts = collections.Counter(d["verdict"] for d in decisions)
    causes = collections.Counter(d["cause_batch4"] for d in decisions)
    print(f"[match] 충돌 분리 전 {dict(pre_conflict)} -> 후 {dict(verdicts)}")
    print(f"[cause] {dict(causes)}")
    for d in decisions:
        if d["verdict"] == "accept":
            print(" ACCEPT", d["uid"], d["position"], "|", d["english_name"],
                  "=>", d["top"]["title"], d["top"]["score"],
                  "margin", d["margin"], d["confidence"], d["rule"])

    records, failures, fetch_stats = [], [], {"requests": 0, "cache_hits": 0,
                                              "blocked": False}
    if args.phase in ("fetch", "all"):
        records, failures, fetch_stats = phase_fetch(decisions, items_by_uid,
                                                     args.interval)
    final_verdicts = collections.Counter(d["verdict"] for d in decisions)
    # 미스테이징 사유
    unstaged_reasons = collections.Counter()
    for d in decisions:
        if d["verdict"] == "accept":
            continue
        if d.get("conflict"):
            unstaged_reasons[d["conflict"]["type"]] += 1
        elif d["verdict"] == "review":
            unstaged_reasons["review_below_threshold_or_ambiguous"] += 1
        else:
            unstaged_reasons["no_candidate_index_not_listed"] += 1

    match_out = {
        "batch": BATCH_NAME, "ran_at": now_iso(),
        "target": {"manufacturer": "GOODSMILE", "count": len(gs),
                   "by_position": dict(collections.Counter(
                       i["position"] for i in gs)),
                   "batch4_verdicts": dict(collections.Counter(
                       batch4_decisions[i["uid"]]["verdict"]
                       if i["uid"] in batch4_decisions else "none" for i in gs))},
        "pool_entries": len(pool),
        "index_supplement": {
            "source": "goodsmile.com search/list categories not collected in batch4",
            "category_ids": SUPPLEMENT_CATS, "totals": totals,
            "entries_fetched": len(supplement),
            "entries_new_to_pool": len(added),
            "entries": [{k: v for k, v in e.items() if not k.startswith("_")}
                        for e in supplement]},
        "cause_batch4_counts": dict(causes),
        "verdicts_pre_conflict": dict(pre_conflict),
        "verdicts_final": dict(final_verdicts),
        "decisions": decisions,
    }
    MATCH_PATH.write_text(json.dumps(match_out, ensure_ascii=False, indent=1),
                          encoding="utf-8")

    release_stats = collections.Counter(
        (r["diff"].get("release_correction_candidate") or {}).get("kind")
        or "no_official_month" for r in records)
    summary = {
        "batch": BATCH_NAME, "ran_at": now_iso(),
        "elapsed_sec": round(time.time() - started, 1),
        "target_count": len(gs),
        "target_by_position": dict(collections.Counter(i["position"] for i in gs)),
        "batch4_verdicts": match_out["target"]["batch4_verdicts"],
        "cause_batch4_counts": dict(causes),
        "pool_entries": len(pool),
        "index_supplement": {"categories": SUPPLEMENT_CATS, "totals": totals,
                             "entries_fetched": len(supplement),
                             "entries_new_to_pool": len(added)},
        "verdicts_pre_conflict": dict(pre_conflict),
        "verdicts_final": dict(final_verdicts),
        "accept_confidence": dict(collections.Counter(
            d["confidence"] for d in decisions if d["verdict"] == "accept")),
        "accept_rules": dict(collections.Counter(
            d["rule"] for d in decisions if d["verdict"] == "accept")),
        "staged_new": len(records),
        "staged_uids": [r["uid"] for r in records],
        "photos_ge_3": sum(1 for r in records if len(r["images"]) >= 3),
        "photos_lt_3": sum(1 for r in records if len(r["images"]) < 3),
        "flag_counts": dict(collections.Counter(
            fl for r in records for fl in r["flags"])),
        "release_correction_stats": dict(release_stats),
        "review_candidates": final_verdicts.get("review", 0),
        "no_candidate": final_verdicts.get("no_candidate", 0),
        "unstaged_reasons": dict(unstaged_reasons),
        "conflict_uids": [d["uid"] for d in decisions if d.get("conflict")],
        "fetch_failures": failures,
        "requests": client.requests + fetch_stats["requests"],
        "cache_hits": client.cache_hits + fetch_stats["cache_hits"],
        "blocked": fetch_stats["blocked"],
        "cumulative_staged": len(staged_uids) + len(records),
        "cumulative_total": len(items),
        "remaining_goodsmile": len(gs) - len(records),
        "published": 0,
    }
    SUMMARY_PATH.write_text(json.dumps(summary, ensure_ascii=False, indent=1),
                            encoding="utf-8")
    print(json.dumps({k: v for k, v in summary.items()
                      if k not in ("staged_uids", "conflict_uids",
                                   "index_supplement")},
                     ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
