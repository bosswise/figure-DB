#!/usr/bin/env python3
"""도감화 4차 배치: 번호 없는 항목 이름+시리즈 매칭 스테이징.

- 굿스마일 공식 인덱스 확장: goodsmile.info scale/otherfigures 카테고리 +
  goodsmile.com 스케일/POP UP PARADE/Orange Rouge/Max Factory/돌/기타 카테고리
  -> data/goodsmile_scale_index.json
- 기존 아카이브+신 인덱스와 합쳐 번호 없는 항목(1,365건)을 이름 토큰
  포함도/유사도 + 라인(포지션) 호환 + 후보 유일성으로 판정한다.
  확신 높은 건만 제품 페이지를 읽어 data/enrichment_batch4.jsonl 에 스테이징,
  낮은 건은 검수 목록으로 보낸다. 시트·저장소 반영 없음, 사진 URL+출처만.
- APEX/Alter/FuRyu/Medicos는 기존 수집 어댑터 파싱을 재사용해 공식 목록에서
  이름 매칭을 시도한다.

사용법:
  python3 scripts/enrich_batch4.py --phase index|match|fetch|other|all
      [--limit N] [--interval 3]
"""
import argparse, collections, json, re, sys, threading, time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
from collectors.base import BlockedError, HttpClient, now_iso, MANUFACTURER_MAP  # noqa: E402
from collectors.manufacturers import (  # noqa: E402
    GoodSmileAdapter, ApexAdapter, AlterAdapter, MedicosAdapter, FuryuAdapter)
import enrich_batch1 as b1  # noqa: E402
import enrich_batch3 as b3  # noqa: E402

SCALE_INDEX_PATH = ROOT / "data" / "goodsmile_scale_index.json"
MATCH_PATH = ROOT / "data" / "enrichment_batch4_matching.json"
STAGING_PATH = ROOT / "data" / "enrichment_batch4.jsonl"
SUMMARY_PATH = ROOT / "data" / "enrichment_batch4_summary.json"
CORRECTIONS_PATH = ROOT / "data" / "enrichment_release_corrections.jsonl"
REVIEW_PATH = ROOT / "data" / "enrichment_review_list.jsonl"

ARCHIVE_CATS = ["scale", "otherfigures"]
NEW_CATS = {"scale_figure": 1, "pop_up_parade": 12, "orange_rouge": 89,
            "max_factory": 88, "nendoroid_doll": 59, "nendoroid_more": 32,
            "hello_good_smile": 13, "other_figures": 4, "act_mode": 87,
            "moderoid": 82, "plamax": 81, "plamatea": 138,
            "harmonia": 98, "figma_style": 94}
GS_CORE = {"GOODSMILE", "Orange Rouge", "Max Factory", "FREEing", "Phat!",
           "GOODSMILE아츠상하이", "Medicos", "TOMYTEC", "Fine Clover",
           "Wonderful Works", "spiritale", "DMM Factory", "Hobby Stock"}
STOP = {"nendoroid", "figma", "the", "ver", "version", "figure", "good",
        "smile", "company", "scale", "pop", "up", "parade", "hello",
        "moderoid", "plamax", "plamatea", "dx", "edition", "set"}
REVIEW_FLAGS = {"manufacturer_conflict", "height_conflict", "has_rerelease",
                "multiple_index_candidates", "page_number_mismatch",
                "photos_lt_3", "name_match_medium", "ambiguous_candidates"}


def load_jsonl(path):
    if not path.exists():
        return []
    return [json.loads(l) for l in path.read_text(encoding="utf-8").splitlines() if l.strip()]


def toks(s):
    return [t for t in re.findall(r"[a-z0-9]+", (s or "").lower()) if t not in STOP]


def norm_title(s):
    return " ".join(toks(s))


# ---------------------------------------------------------------- index
def build_scale_index(client):
    entries = []
    for cat in ARCHIVE_CATS:
        first = f"https://www.goodsmile.info/en/products/category/{cat}"
        body, _ = client.get(first, cache_ttl_sec=30 * 24 * 3600)
        m = re.search(r"Page 1 of (\d+)", body)
        pages = int(m.group(1)) if m else 1
        got = b1.parse_list_page(body, cat)
        for e in got:
            e.update(source="archive", category=cat)
        entries += got
        print(f"[index] archive {cat} 1/{pages}: {len(got)}건", flush=True)
        for p in range(2, pages + 1):
            try:
                body, _ = client.get(f"{first}/page/{p}", cache_ttl_sec=30 * 24 * 3600)
            except BlockedError:
                raise
            except Exception as e:
                print(f"[index] FAIL {cat} p{p}: {e}", file=sys.stderr, flush=True)
                continue
            got = b1.parse_list_page(body, cat)
            for e in got:
                e.update(source="archive", category=cat)
            entries += got
            if p % 10 == 0 or p == pages:
                print(f"[index] archive {cat} {p}/{pages}: 누적 {len(entries)} "
                      f"(요청 {client.requests}, 캐시 {client.cache_hits})", flush=True)
    for name, cat_id in NEW_CATS.items():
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
        entries += got_all
        print(f"[index] new {name}({cat_id}): {len(got_all)}/{total}건 "
              f"(요청 {client.requests}, 캐시 {client.cache_hits})", flush=True)
    by_key = {}
    for e in entries:
        by_key.setdefault((e["source"], e["official_product_id"]), e)
    entries = sorted(by_key.values(),
                     key=lambda e: (e["source"], int(e["official_product_id"])))
    index = {"source": "goodsmile.info scale/otherfigures + goodsmile.com "
                       "scale/popup/orange_rouge/max_factory/etc categories",
             "built_at": now_iso(), "archive_categories": ARCHIVE_CATS,
             "new_categories": NEW_CATS, "total_entries": len(entries),
             "entries": entries}
    SCALE_INDEX_PATH.write_text(json.dumps(index, ensure_ascii=False, indent=1),
                                encoding="utf-8")
    print(f"[index] 확장 인덱스 총 {len(entries)}건 -> {SCALE_INDEX_PATH.name}")
    return index


def load_pool():
    pool = []
    for fname, src in [("goodsmile_archive_index.json", "archive"),
                       ("goodsmile_new_index.json", "new"),
                       ("goodsmile_scale_index.json", None)]:
        p = ROOT / "data" / fname
        if not p.exists():
            continue
        for e in json.loads(p.read_text(encoding="utf-8"))["entries"]:
            e = dict(e)
            e.setdefault("source", src)
            pool.append(e)
    # 같은 (source, product_id) 중복 제거
    seen, out = set(), []
    for e in pool:
        k = (e["source"], e["official_product_id"])
        if k in seen:
            continue
        seen.add(k)
        out.append(e)
    return out


# ---------------------------------------------------------------- matching
def line_of_title(title):
    t = title or ""
    if t.startswith("Nendoroid Doll"):
        return "nendoroid_doll"
    if t.startswith("Nendoroid More"):
        return "nendoroid_more"
    if t.startswith("Nendoroid"):
        return "nendoroid"
    if t.startswith("figma"):
        return "figma"
    if t.startswith("POP UP PARADE"):
        return "pop_up_parade"
    if t.startswith("HELLO! GOOD SMILE"):
        return "hello"
    if t.startswith(("MODEROID", "PLAMAX", "PLAMATEA", "THE GATTAI",
                     "HAGANE WORKS", "BRICKROID")):
        return "plastic_model"
    if t.startswith("Harmonia"):
        return "doll"
    return "scale_other"


def allowed_lines(item):
    en = (item.get("english_name") or "").lower()
    pos = item.get("position") or ""
    if "nendoroid doll" in en:
        return {"nendoroid_doll"}
    if "nendoroid more" in en:
        return {"nendoroid_more"}
    if "hello" in en and "good smile" in en:
        return {"hello"}
    if pos == "Nendoroid":
        return {"nendoroid"}
    if pos == "figma":
        return {"figma"}
    if pos == "Scale":
        return {"scale_other", "pop_up_parade"}
    if pos == "Mini":
        return {"hello", "nendoroid", "scale_other", "pop_up_parade"}
    if pos == "plastic model":
        return {"plastic_model", "scale_other"}
    if pos in ("Action", "Action figure"):
        return {"scale_other", "figma"}
    if pos == "Hyper Body":
        return set()  # GS 인덱스에 해당 라인이 없어 오매칭 방지
    return set()


def gs_eligible(item):
    if item.get("manufacturer") in GS_CORE:
        return True
    if item.get("position") in ("Nendoroid", "figma"):
        return True
    en = (item.get("english_name") or "").upper()
    return any(k in en for k in ("POP UP PARADE", "HELLO! GOOD SMILE",
                                 "MODEROID", "PLAMAX", "NENDOROID", "FIGMA"))


def match_all(items, pool):
    inv = collections.defaultdict(list)
    for j, e in enumerate(pool):
        e["_line"] = line_of_title(e["title"])
        e["_toks"] = set(toks(e["title"]))
        for t in e["_toks"]:
            inv[t].append(j)
    staged_uids = set()
    for b in (1, 2, 3):
        staged_uids |= {r["uid"] for r in load_jsonl(ROOT / "data" / f"enrichment_batch{b}.jsonl")}
    unn = [i for i in items if i["uid"] not in staged_uids and not b1.db_number(i)]
    decisions = []
    for item in unn:
        a = set(toks(item.get("english_name")))
        # DX 등 접미 번호: "Nendoroid 1158DX ..." -> 번호 1158 후보 가산
        num_m = re.search(r"(?i)\b(?:nendoroid|figma)\s+(SP|EX)?(\d{1,4})(DX|a|b)?\b",
                          item.get("english_name") or "")
        db_num = None
        if num_m:
            db_num = f"{(num_m.group(1) or '').upper()}{num_m.group(2)}"
            a.discard(num_m.group(2))
        cand_idx = set()
        for t in a:
            cand_idx.update(inv.get(t, []))
        lines = allowed_lines(item)
        scored = []
        db_en = (item.get("english_name") or "").lower()
        for j in cand_idx:
            e = pool[j]
            if e["_line"] not in lines:
                continue
            # 서브라인 가드: Swacchao/Surprise/Plus/Petite/Doll/More는
            # DB명과 공식 제목 양쪽에 같이 있을 때만 후보로 인정
            title_low = e["title"].lower()
            subline_mismatch = False
            for sub in ("plamatea", "moderoid", "plamax", "pop up parade",
                        "hello! good smile", "tenitol", "bicute"):
                # DB명에 라인명이 명시된 경우 공식 제목에도 있어야 한다 (단방향)
                if sub in db_en and sub not in title_low:
                    subline_mismatch = True
                    break
            if not subline_mismatch:
                for sub in ("swacchao", "surprise", "plus", "petite", "doll",
                            "more", "outfit set", "basic"):
                    if (sub in db_en) != (sub in title_low):
                        # 'more'는 일반 단어와 겹칠 수 있어 넨도로이드 라인에서만 적용
                        if sub == "more" and not title_low.startswith("nendoroid more") \
                                and "nendoroid more" not in db_en:
                            continue
                        subline_mismatch = True
                        break
            if subline_mismatch:
                continue
            b = e["_toks"]
            if not b:
                continue
            inter = len(a & b)
            if inter == 0:
                continue
            jac = inter / len(a | b)
            cont_official = inter / len(b)   # 공식 제목이 DB명에 얼마나 포함되나
            cont_db = inter / len(a) if a else 0
            score = 0.45 * jac + 0.4 * cont_official + 0.15 * cont_db
            num_match = bool(db_num and e.get("number") and
                             re.sub(r"[^A-Z0-9]", "", str(e["number"]).upper()) == db_num)
            if num_match:
                score += 0.5
            scored.append({"score": round(score, 4), "jaccard": round(jac, 4),
                           "official_tokens": sorted(b),
                           "cont_official": round(cont_official, 4),
                           "cont_db": round(cont_db, 4), "num_match": num_match,
                           "title": e["title"], "url": e["url"],
                           "source": e["source"], "line": e["_line"],
                           "number": e.get("number"),
                           "official_product_id": e["official_product_id"]})
        scored.sort(key=lambda x: x["score"], reverse=True)
        # 같은 제목의 archive/new 중복은 하나의 후보로 본다
        uniq, seen_titles = [], set()
        for s in scored:
            k = norm_title(s["title"])
            if k in seen_titles:
                continue
            seen_titles.add(k)
            uniq.append(s)
        top = uniq[0] if uniq else None
        second = uniq[1]["score"] if len(uniq) > 1 else 0.0
        eligible = gs_eligible(item)
        if not eligible:
            verdict, conf = "not_gs", None
        elif not top:
            verdict, conf = "no_candidate", None
        elif top["num_match"] and top["cont_official"] >= 0.5:
            verdict, conf = "accept", "high"
        elif top["jaccard"] >= 0.85 and top["score"] - second >= 0.08:
            verdict, conf = "accept", "high"
        elif (top["cont_official"] >= 0.99 and top["jaccard"] >= 0.4
              and top["score"] - second >= 0.12):
            verdict, conf = "accept", "high"
        elif (top["score"] >= 0.62 and top["cont_official"] >= 0.8
              and top["score"] - second >= 0.1):
            verdict, conf = "accept", "medium"
        elif (top["cont_official"] >= 0.99 and top["jaccard"] >= 0.15
              and top["score"] - second >= 0.15
              and (len(top["official_tokens"]) >= 2
                   or (top["official_tokens"]
                       and len(top["official_tokens"][0]) >= 5))):
            # 긴 시리즈명이 DB명에 붙어 유사도가 낮아진 경우.
            # 공식 제목이 DB명에 완전히 포함되고 후보가 유일하면 medium으로 스테이징.
            verdict, conf = "accept", "medium"
        elif top["score"] >= 0.45:
            verdict, conf = "review", "low"
        else:
            verdict, conf = "no_candidate", None
        decisions.append({
            "uid": item["uid"], "manufacturer": item.get("manufacturer"),
            "position": item.get("position"), "series": item.get("series"),
            "english_name": item.get("english_name"),
            "verdict": verdict, "confidence": conf,
            "margin": round(top["score"] - second, 4) if top else None,
            "top": top, "candidates": uniq[:3]})
    return unn, decisions


def phase_match():
    items = json.loads((ROOT / "data" / "items.json").read_text(encoding="utf-8"))
    pool = load_pool()
    unn, decisions = match_all(items, pool)
    stats = collections.Counter(d["verdict"] for d in decisions)
    conf = collections.Counter(d["confidence"] for d in decisions if d["verdict"] == "accept")
    by_mfr = collections.Counter((d["manufacturer"], d["verdict"]) for d in decisions)
    by_pos = collections.Counter((d["position"], d["verdict"]) for d in decisions)
    out = {"ran_at": now_iso(), "pool_entries": len(pool),
           "unnumbered": len(unn), "verdicts": dict(stats),
           "accept_confidence": dict(conf),
           "by_manufacturer": {f"{k[0]}|{k[1]}": v for k, v in sorted(by_mfr.items())},
           "by_position": {f"{k[0]}|{k[1]}": v for k, v in sorted(by_pos.items())},
           "decisions": decisions}
    MATCH_PATH.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"pool {len(pool)} / 번호없음 {len(unn)} / 판정 {dict(stats)} / accept 신뢰도 {dict(conf)}")
    print("포지션별:", dict(by_pos))
    for verdict in ("accept", "review"):
        print(f"\n-- {verdict} 표본 --")
        shown = 0
        for d in decisions:
            if d["verdict"] == verdict and shown < 15:
                print(d["uid"], d["manufacturer"], d["position"], "|", d["english_name"],
                      "=>", d["top"]["title"], d["top"]["score"], "margin", d["margin"],
                      d["confidence"])
                shown += 1
    return out


# ---------------------------------------------------------------- fetch/stage
def stage_record(item, entry, parsed, source_url, attribution, match_info, flags_extra):
    diff, flags = b1.make_diff(item, parsed)
    flags += flags_extra
    if len(parsed.get("image_urls") or []) < 3:
        flags.append("photos_lt_3")
    if not (parsed.get("original_release_month") or parsed.get("release_month")):
        flags.append("no_official_release_month")
    attr = attribution
    if parsed.get("copyright"):
        attr = f"{attr} / {parsed['copyright']}"
    record = {
        "status": "pending_review", "batch": "enrich_batch4_2026-12-15",
        "uid": item["uid"], "line": entry.get("line") or item.get("position"),
        "number": parsed.get("number") or entry.get("number"),
        "match": match_info, "source_url": source_url, "fetched_at": now_iso(),
        "db_snapshot": {k: item.get(k) for k in
                        ("manufacturer", "series", "character", "english_name",
                         "scale", "original_price", "release_date", "category",
                         "position")},
        "extracted": {k: v for k, v in parsed.items() if k != "image_urls"},
        "images": [{"source_url": u, "source_type": "official_page",
                    "rights_status": "unknown", "page_url": source_url,
                    "attribution": attr}
                   for u in (parsed.get("image_urls") or [])[:6]],
        "diff": diff, "flags": sorted(set(flags)),
    }
    with _STAGE_LOCK:
        with open(STAGING_PATH, "a", encoding="utf-8") as f:
            f.write(json.dumps(record, ensure_ascii=False) + "\n")
    return record


_STAGE_LOCK = threading.Lock()


def fetch_gs(client, item, decision):
    """accept 판정 1건: 공식 페이지 fetch+파싱. (record|None, failure|None)"""
    top = decision["top"]
    # 같은 제목이면 archive(발매 이력 풍부) 우선, 없으면 top 그대로
    url = top["url"]
    body, final_url = client.get(url, cache_ttl_sec=30 * 24 * 3600)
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
    if not parsed.get("title"):
        return None, {"uid": item["uid"], "reason": "parse_fail_no_title", "url": final_url}
    # 제조사 정합성: DB 제조사가 GS 코어 밖인데 공식 제조사가 코어 안이면 오매칭 의심
    official_mfr = parsed.get("manufacturer_official")
    norm_mfr = None
    if official_mfr:
        lowered = {k.casefold(): v for k, v in MANUFACTURER_MAP.items()}
        norm_mfr = lowered.get(official_mfr.casefold(), official_mfr)
    flags_extra = []
    if decision["confidence"] == "medium":
        flags_extra.append("name_match_medium")
    if (item.get("manufacturer") not in GS_CORE and norm_mfr in GS_CORE
            and item.get("position") not in ("Nendoroid", "figma")):
        return None, {"uid": item["uid"], "reason": "manufacturer_mismatch_suspect",
                      "db_manufacturer": item.get("manufacturer"),
                      "official_manufacturer": official_mfr, "url": final_url,
                      "english_name": item.get("english_name"),
                      "official_title": parsed.get("title")}
    match_info = {"method": "name_series", "confidence": decision["confidence"],
                  "score": top["score"], "jaccard": top["jaccard"],
                  "cont_official": top["cont_official"], "margin": decision["margin"],
                  "index_title": top["title"], "index_source": top["source"],
                  "candidates": decision["candidates"]}
    record = stage_record(item, top, parsed, final_url, attribution,
                          match_info, flags_extra)
    return record, None


def phase_fetch(client, limit=None):
    items = {i["uid"]: i for i in
             json.loads((ROOT / "data" / "items.json").read_text(encoding="utf-8"))}
    match = json.loads(MATCH_PATH.read_text(encoding="utf-8"))
    done = {r["uid"] for r in load_jsonl(STAGING_PATH)}
    accepts = [d for d in match["decisions"]
               if d["verdict"] == "accept" and d["uid"] not in done]
    accepts.sort(key=lambda d: -d["top"]["score"])
    if limit:
        accepts = accepts[:limit]
    print(f"[fetch] accept 잔여 {len(accepts)}건 처리 시작 (기스테이징 {len(done)})", flush=True)
    # 호스트(archive/new)별 스레드 1개씩: 호스트당 요청 간격 3초는 각 클라이언트가 지킨다
    config = json.loads((ROOT / "config" / "collectors.json").read_text(encoding="utf-8"))
    groups = collections.defaultdict(list)
    for d in accepts:
        groups[d["top"]["source"]].append(d)
    results = {"staged": 0, "failures": [], "blocked": False, "done": 0}
    lock = threading.Lock()

    def worker(source, group):
        wclient = HttpClient(config["user_agent"], min_interval=3.0)
        for d in group:
            item = items[d["uid"]]
            try:
                record, failure = fetch_gs(wclient, item, d)
            except BlockedError as e:
                with lock:
                    results["failures"].append(
                        {"uid": d["uid"], "reason": "blocked", "detail": str(e)})
                    results["blocked"] = True
                print(f"[fetch:{source}] BLOCKED uid={d['uid']}: {e}",
                      file=sys.stderr, flush=True)
                break
            except Exception as e:
                record, failure = None, {"uid": d["uid"], "reason": "fetch_fail",
                                         "detail": f"{type(e).__name__} {e}"}
            with lock:
                results["done"] += 1
                if record:
                    results["staged"] += 1
                elif failure:
                    results["failures"].append(failure)
                if results["done"] % 25 == 0 or results["done"] == len(accepts):
                    print(f"[fetch] {results['done']}/{len(accepts)} "
                          f"성공 {results['staged']} 실패 {len(results['failures'])}",
                          flush=True)
        with lock:
            client.requests += wclient.requests
            client.cache_hits += wclient.cache_hits

    threads = [threading.Thread(target=worker, args=(src, grp))
               for src, grp in groups.items()]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    return {"staged_new": results["staged"], "failures": results["failures"],
            "blocked": results["blocked"]}


def repair_new_site_records(client):
    """goodsmile.com 레코드 보정: 갤러리 사진 + legacySpecs 발매 이력.

    구작 이관 제품은 이미지 경로의 제품 id가 구 아카이브 id라 어댑터의
    자기 id 필터에 걸려 사진이 0장이 됐고, releaseDate 변수도 비어 있다.
    페이지 원본에서 첫 갤러리 그룹 사진과 legacySpecs의 Release Info를
    다시 추출해 스테이징 레코드를 갱신한다. 대부분 캐시 히트다.
    """
    import html as html_mod
    import urllib.parse
    rows = load_jsonl(STAGING_PATH)
    items = {i["uid"]: i for i in
             json.loads((ROOT / "data" / "items.json").read_text(encoding="utf-8"))}
    month_names = {m: i + 1 for i, m in enumerate(
        ["January", "February", "March", "April", "May", "June", "July",
         "August", "September", "October", "November", "December"])}
    repaired_photos = repaired_release = 0
    for r in rows:
        if "goodsmile.com" not in r["source_url"]:
            continue
        if len(r["images"]) >= 3 and (r["extracted"].get("original_release_month")
                                      or r["extracted"].get("release_month")):
            continue
        # 슬러그 없는 URL로 요청해야 fetch 단계 캐시와 일치한다
        fetch_url = re.sub(r"(https://www\.goodsmile\.com/en/product/\d+)/.*",
                           r"\1", r["source_url"])
        try:
            body, final_url = client.get(fetch_url,
                                         cache_ttl_sec=30 * 24 * 3600)
        except Exception as e:
            print(f"[repair] uid={r['uid']} FAIL {e}", file=sys.stderr, flush=True)
            continue
        # 갤러리: /product/image/product/<날짜>/<그룹id>/... 첫 그룹이 본체 갤러리
        groups = collections.OrderedDict()
        for src in re.findall(
                r'(?:src|data-zoom-src)="([^"]+/product/image/product/\d+/(\d+)/[^"]+\.(?:jpg|png|webp))"',
                body):
            url, gid = src
            absolute = urllib.parse.urljoin(final_url, html_mod.unescape(url))
            groups.setdefault(gid, [])
            if absolute not in groups[gid]:
                groups[gid].append(absolute)
        if groups and len(r["images"]) < 3:
            first = next(iter(groups.values()))
            attribution = (r["images"][0]["attribution"] if r["images"]
                           else b3.ATTRIBUTION)
            if len(first) > len(r["images"]):
                r["images"] = [{"source_url": u, "source_type": "official_page",
                                "rights_status": "unknown", "page_url": final_url,
                                "attribution": attribution} for u in first[:6]]
                repaired_photos += 1
        # legacySpecs Release Info -> 초판/재판월
        m = re.search(r'const legacySpecs = (\{.*?\});', body, re.S)
        if m and not (r["extracted"].get("original_release_month")
                      or r["extracted"].get("release_month")):
            try:
                legacy = json.loads(m.group(1))
            except Exception:
                legacy = {}
            info = legacy.get("Release Info") or ""
            months = sorted({f"{y}-{month_names[mn]:02d}" for mn, y in re.findall(
                r"(January|February|March|April|May|June|July|August|September|"
                r"October|November|December)\s+(\d{4})", info)})
            if months:
                r["extracted"]["original_release_month"] = months[0]
                r["extracted"]["release_month"] = months[-1]
                r["extracted"]["rerelease_months"] = months[1:]
                r["extracted"]["release_raw"] = info.strip()
                r["extracted"]["release_info"] = info.strip()
                repaired_release += 1
        # diff/flags 재계산 (이름 매칭 플래그는 유지)
        item = items[r["uid"]]
        parsed = dict(r["extracted"])
        parsed["image_urls"] = [i["source_url"] for i in r["images"]]
        diff, flags = b1.make_diff(item, parsed)
        keep = [f for f in r["flags"] if f in ("name_match_medium",)]
        if len(r["images"]) < 3:
            flags.append("photos_lt_3")
        if not (parsed.get("original_release_month") or parsed.get("release_month")):
            flags.append("no_official_release_month")
        r["diff"] = diff
        r["flags"] = sorted(set(flags + keep))
    with open(STAGING_PATH, "w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    print(f"[repair] 사진 보정 {repaired_photos}건, 발매월 보정 {repaired_release}건 "
          f"(요청 {client.requests}, 캐시 {client.cache_hits})", flush=True)
    return {"repaired_photos": repaired_photos, "repaired_release": repaired_release}


# ---------------------------------------------------------------- other makers
OTHER_TARGETS = {
    "apex": {"manufacturers": {"APEX", "AEPX"}, "adapter": ApexAdapter,
             "list_urls": ["https://apex-toys.com/products?brand=apex-toys"],
             "href_re": r'href="(/product/apex-toys/[^"?]+)(?:\?[^"]*)?"'},
    "alter": {"manufacturers": {"Alter"}, "adapter": AlterAdapter,
              "list_urls": ["https://alter-web.jp/figure/", "https://alter-web.jp/collabo/", "https://alter-web.jp/altair/", "https://alter-web.jp/products/"],
              "href_re": r'href="(/products/\d+/)"'},
    "medicos": {"manufacturers": {"Medicos"}, "adapter": MedicosAdapter,
                "list_urls": [], "href_re": r'href="(https://www\.medicos-e\.net/gallery/[^"]+)"'},
    "furyu": {"manufacturers": {"FuRyu"}, "adapter": FuryuAdapter,
              "list_urls": [], "href_re": r'href="((?:/products/[^"?#]+)|(?:https://furyuprize\.com/item/\d+))"'},
}


def phase_other(client, limit=None):
    """APEX/Alter 등 타 제조사: 공식 목록에서 제품 URL+제목을 모아 이름 매칭."""
    import urllib.parse
    config = json.loads((ROOT / "config" / "collectors.json").read_text(encoding="utf-8"))
    items = json.loads((ROOT / "data" / "items.json").read_text(encoding="utf-8"))
    staged_uids = set()
    for b in (1, 2, 3):
        staged_uids |= {r["uid"] for r in load_jsonl(ROOT / "data" / f"enrichment_batch{b}.jsonl")}
    staged_uids |= {r["uid"] for r in load_jsonl(STAGING_PATH)}
    results = {}
    for name, spec in OTHER_TARGETS.items():
        targets = [i for i in items if i["uid"] not in staged_uids
                   and i.get("manufacturer") in spec["manufacturers"]
                   and not b1.db_number(i)]
        cfg = config["adapters"].get(name, {})
        watch = spec["list_urls"] or cfg.get("watch_urls", [])
        product_urls = []
        product_titles = {}
        for w in watch:
            for page_no in range(1, 31):
                if page_no == 1:
                    url = w
                elif name == "medicos":
                    url = w.rstrip("/") + f"/page/{page_no}/"
                elif "furyuprize.com" in w:
                    break
                else:
                    url = w + ("&" if "?" in w else "?") + f"page={page_no}"
                try:
                    body, final = client.get(url, cache_ttl_sec=7 * 24 * 3600)
                except BlockedError as e:
                    print(f"[other:{name}] BLOCKED {url}: {e}", file=sys.stderr, flush=True)
                    body = None
                    break
                except Exception as e:
                    print(f"[other:{name}] FAIL {url}: {e}", file=sys.stderr, flush=True)
                    break
                # 앵커 텍스트(제품명)도 함께 수집해 이름 매칭에 쓴다
                for href, inner in re.findall(
                        spec["href_re"][:-1] + r'[^>]*>(.*?)</a>', body, re.S):
                    text = " ".join(re.sub(r"<[^>]+>", " ", inner).split())
                    if len(text) > 3:
                        product_titles.setdefault(
                            __import__("urllib.parse", fromlist=["x"]).urljoin(final, href), text)
                found = []
                for href in re.findall(spec["href_re"], body):
                    if "/page/" in href or href.rstrip("/").endswith(("/gallery", "/feed")):
                        continue
                    absolute = urllib.parse.urljoin(final, href)
                    if absolute not in product_urls and absolute not in found:
                        found.append(absolute)
                if not found:
                    break
                product_urls += found
        print(f"[other:{name}] 대상 {len(targets)}건, 공식 제품 URL {len(product_urls)}개",
              flush=True)
        # URL 슬러그 토큰으로 1차 매칭 (APEX는 영문 슬러그, Alter/FuRyu는 약함)
        staged, failures, attempted = 0, [], 0
        adapter = spec["adapter"]()
        for item in targets:
            a = set(toks(item.get("english_name"))) - {
                "apex", "toys", "alter", "furyu", "medicos", "nikke",
                "genshin", "impact", "league", "legends", "hatsune", "miku"}
            best, best_score = None, 0.0
            for u in product_urls:
                slug = urllib.parse.unquote(u.rstrip("/").rsplit("/", 1)[-1])
                b = set(toks(slug.replace("-", " ").replace("_", " "))) | \
                    set(toks(product_titles.get(u, "")))
                if not a or not b:
                    continue
                score = len(a & b) / len(a)
                if score > best_score:
                    best, best_score = u, score
            if not best or best_score < 0.6:
                failures.append({"uid": item["uid"], "reason": "no_list_match",
                                 "english_name": item.get("english_name"),
                                 "best_score": round(best_score, 3)})
                continue
            attempted += 1
            try:
                body, final = client.get(best, cache_ttl_sec=30 * 24 * 3600)
                pa = adapter.parse(final, body)
            except BlockedError as e:
                failures.append({"uid": item["uid"], "reason": "blocked", "detail": str(e)})
                break
            except Exception as e:
                failures.append({"uid": item["uid"], "reason": "fetch_fail",
                                 "detail": f"{type(e).__name__} {e}"})
                continue
            ex = pa["extracted"]
            parsed = {
                "title": pa["fields"].get("character"),
                "number": None, "series_official": ex.get("series_official"),
                "manufacturer_official": pa["fields"].get("manufacturer"),
                "category_official": item.get("position"),
                "price": ex.get("price"), "price_currency": ex.get("price_currency"),
                "price_raw": None, "release_month": ex.get("release_month"),
                "original_release_month": None, "rerelease_months": [],
                "release_raw": None, "release_info": None,
                "released_by": pa["fields"].get("manufacturer"),
                "distributed_by": None, "specifications": ex.get("specifications"),
                "sculptor": ex.get("sculptor"), "cooperation": None,
                "height_mm": ex.get("height_mm"), "scale_ratio": ex.get("scale_ratio"),
                "material": ex.get("material"), "copyright": ex.get("copyright"),
                "jan": ex.get("jan"), "image_urls": pa["image_urls"],
            }
            if not parsed["title"]:
                failures.append({"uid": item["uid"], "reason": "parse_fail_no_title",
                                 "url": final})
                continue
            # 공식 제목+URL 슬러그 토큰으로 최종 검증 (일본어 제목 소스 대응)
            slug = urllib.parse.unquote(final.rstrip("/").rsplit("/", 1)[-1])
            t = set(toks(parsed["title"])) | set(toks(slug.replace("-", " ")))
            verify = len(a & t) / len(a) if a else 0
            # 캐릭터명 등 긴 토큰이 공식 제목에 없으면 오매칭으로 본다
            # (예: Evelynn K/DA -> K/DA Ahri)
            long_tokens = {x for x in a if len(x) >= 4}
            anchor_tokens = set(toks(product_titles.get(best, "")))
            if long_tokens and not long_tokens <= (t | anchor_tokens):
                verify = 0
            if verify < 0.5:
                failures.append({"uid": item["uid"], "reason": "title_verify_fail",
                                 "english_name": item.get("english_name"),
                                 "official_title": parsed["title"], "url": final,
                                 "verify": round(verify, 3)})
                continue
            match_info = {"method": "name_series_other_maker", "confidence": "medium",
                          "score": round(best_score, 4), "verify": round(verify, 4),
                          "index_title": parsed["title"], "index_source": name}
            stage_record(item, {"line": (item.get("position") or "").lower()},
                         parsed, final, adapter.attribution, match_info,
                         ["name_match_medium"])
            staged += 1
        results[name] = {"targets": len(targets), "product_urls": len(product_urls),
                         "attempted": attempted, "staged": staged,
                         "failures": failures}
        print(f"[other:{name}] 시도 {attempted} 스테이징 {staged} 실패 {len(failures)}",
              flush=True)
    return results


# ---------------------------------------------------------------- finalize
def finalize(match, fetch_result, other_result, started, client):
    staged4 = load_jsonl(STAGING_PATH)
    # 가드 강화로 최종 판정에서 accept가 아니게 된 GS 이름 매칭분은 스테이징에서 제거
    accept_uids = {d["uid"] for d in match["decisions"] if d["verdict"] == "accept"}
    purged = [r for r in staged4
              if r["match"].get("method") == "name_series"
              and r["uid"] not in accept_uids]
    if purged:
        staged4 = [r for r in staged4 if r not in purged]
        with open(STAGING_PATH, "w", encoding="utf-8") as f:
            for r in staged4:
                f.write(json.dumps(r, ensure_ascii=False) + "\n")
        print(f"[finalize] 가드 위반 스테이징 제거 {len(purged)}건: "
              f"{[r['uid'] for r in purged]}", flush=True)
    corrections = {c["uid"]: c for c in load_jsonl(CORRECTIONS_PATH)}
    review = {c["uid"]: c for c in load_jsonl(REVIEW_PATH)}
    release_stats = collections.Counter()
    for r in staged4:
        uid, ex = r["uid"], r["extracted"]
        official_month = ex.get("original_release_month") or ex.get("release_month")
        db_date = r["db_snapshot"].get("release_date")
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
            release_stats[kind] += 1
            if kind != "already_match" and uid not in corrections:
                corrections[uid] = {
                    "uid": uid, "line": r["line"], "number": r["number"],
                    "character": r["db_snapshot"].get("character"),
                    "db_release_date": db_date,
                    "adopted_release_month": official_month,
                    "adoption_basis": "official_original_month"
                    if ex.get("original_release_month") else "official_release_month",
                    "latest_release_month": ex.get("release_month"),
                    "rerelease_months": ex.get("rerelease_months") or [],
                    "kind": kind, "source_url": r["source_url"],
                    "status": "pending_bulk_approval"}
        else:
            release_stats["no_official_month"] += 1
        review_flags = [f for f in r["flags"] if f in REVIEW_FLAGS]
        if (review_flags or r["match"].get("confidence") != "high") and uid not in review:
            review[uid] = {
                "uid": uid, "line": r["line"], "number": r["number"],
                "character": r["db_snapshot"].get("character"),
                "english_name": r["db_snapshot"].get("english_name"),
                "confidence": r["match"].get("confidence"),
                "review_flags": review_flags, "all_flags": r["flags"],
                "diff": {k: v for k, v in r["diff"].items()
                         if k in ("manufacturer", "height_mm", "rerelease_months")},
                "photos": len(r["images"]), "source_url": r["source_url"],
                "status": "pending_review"}
    # 매칭 review 판정(미스테이징)도 검수 목록에 후보 정보와 함께 추가
    review_added = 0
    for d in match["decisions"]:
        if d["verdict"] == "review" and d["uid"] not in review:
            review[d["uid"]] = {
                "uid": d["uid"], "line": (d["position"] or "").lower(),
                "number": None, "character": None,
                "english_name": d["english_name"], "confidence": "low",
                "review_flags": ["ambiguous_candidates"], "all_flags": ["ambiguous_candidates"],
                "diff": {}, "photos": 0,
                "source_url": d["top"]["url"] if d["top"] else None,
                "candidates": d["candidates"], "status": "pending_review"}
            review_added += 1
    with open(CORRECTIONS_PATH, "w", encoding="utf-8") as f:
        for uid in sorted(corrections):
            f.write(json.dumps(corrections[uid], ensure_ascii=False) + "\n")
    with open(REVIEW_PATH, "w", encoding="utf-8") as f:
        for uid in sorted(review):
            f.write(json.dumps(review[uid], ensure_ascii=False) + "\n")
    cumulative = 1369 + len(staged4)
    summary = {
        "batch": "enrich_batch4_2026-12-15", "ran_at": now_iso(),
        "elapsed_sec": round(time.time() - started, 1),
        "pool_entries": match["pool_entries"], "unnumbered": match["unnumbered"],
        "verdicts": match["verdicts"], "accept_confidence": match["accept_confidence"],
        "by_position": match["by_position"], "by_manufacturer": match["by_manufacturer"],
        "fetch": {k: v for k, v in fetch_result.items() if k != "failures"},
        "fetch_failures": fetch_result["failures"],
        "fetch_failure_reasons": dict(collections.Counter(
            f["reason"] for f in fetch_result["failures"])),
        "other_makers": {k: {kk: vv for kk, vv in v.items() if kk != "failures"}
                         for k, v in other_result.items()},
        "other_failures": {k: v["failures"] for k, v in other_result.items()},
        "staged_total_batch4": len(staged4),
        "purged_guard_violations": [{"uid": r["uid"],
                                     "english_name": r["db_snapshot"].get("english_name"),
                                     "official_title": r["extracted"].get("title")}
                                    for r in purged],
        "cumulative_staged": cumulative,
        "photos_ge_3": sum(1 for r in staged4 if len(r["images"]) >= 3),
        "photos_lt_3": sum(1 for r in staged4 if len(r["images"]) < 3),
        "confidence": dict(collections.Counter(
            r["match"].get("confidence") for r in staged4)),
        "flag_counts": dict(collections.Counter(
            fl for r in staged4 for fl in r["flags"])),
        "release_correction_stats_batch4": dict(release_stats),
        "release_corrections_file_count": len(corrections),
        "review_list_count": len(review), "review_added_unstaged": review_added,
        "requests": client.requests, "cache_hits": client.cache_hits,
        "published": 0,
    }
    SUMMARY_PATH.write_text(json.dumps(summary, ensure_ascii=False, indent=1),
                            encoding="utf-8")
    print(json.dumps({k: v for k, v in summary.items()
                      if k not in ("fetch_failures", "other_failures",
                                   "by_manufacturer")},
                     ensure_ascii=False, indent=1))
    return summary


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--phase", default="all",
                    choices=["index", "match", "fetch", "repair", "other", "all"])
    ap.add_argument("--limit", type=int, default=None)
    ap.add_argument("--interval", type=float, default=3.0)
    args = ap.parse_args()
    started = time.time()
    config = json.loads((ROOT / "config" / "collectors.json").read_text(encoding="utf-8"))
    client = HttpClient(config["user_agent"], min_interval=args.interval)
    if args.phase in ("index", "all"):
        build_scale_index(client)
    if args.phase == "index":
        return
    if args.phase in ("match", "all"):
        match = phase_match()
    else:
        match = json.loads(MATCH_PATH.read_text(encoding="utf-8"))
    fetch_result = {"staged_new": 0, "failures": [], "blocked": False}
    other_result = {}
    if args.phase in ("fetch", "all"):
        fetch_result = phase_fetch(client, args.limit)
    if args.phase in ("repair", "all"):
        repair_new_site_records(client)
    if args.phase in ("other", "all"):
        other_result = phase_other(client)
    if args.phase in ("fetch", "repair", "other", "all"):
        finalize(match, fetch_result, other_result, started, client)


if __name__ == "__main__":
    main()
