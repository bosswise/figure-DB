#!/usr/bin/env python3
"""도감화 3차 배치: goodsmile.com 신 사이트 인덱스 + 넨도로이드 2373번 이후 매칭.

- 공식 스토어 검색 목록(/en/search/list, 사이트 자체가 쓰는 공개 목록)을
  카테고리 넨도로이드(15)/figma(2), 페이지당 60건(사이트 기본값)으로 읽어
  제품번호 -> 공식 URL 인덱스를 data/goodsmile_new_index.json 에 저장.
  robots.txt는 404(제한 파일 없음), 요청 간격 3초 준수.
- DB 넨도로이드 2373번 이후 미스테이징 항목(421건)을 번호로 매칭해
  제원·사진 URL(최대 6장)·출처를 data/enrichment_batch3.jsonl 스테이징에만 쌓는다.
  시트·사이트 반영 없음, 사진 파일 복사 없음(URL+출처만), 교체 zip 재포장 없음.
- 발매월은 제품 페이지 내 releaseDate 변수([Available: MM/YYYY]
  [Standard Preorder:MM/YYYY] 등)에서 추출한다. 가장 이른 월을 초판 후보,
  이후 월을 재판/재판매로 기록하되 diff로만 남기고 덮어쓰지 않는다.
- 완료 후 발매일 교정 후보/건별 검수 목록에 3차분을 추가한다(기존 형식 유지).

사용법:
  python3 scripts/enrich_batch3.py [--index-only] [--skip-index]
      [--limit N] [--interval 3] [--include-remaining]
"""
import argparse, collections, html, json, re, sys, time, urllib.parse
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
from collectors.base import BlockedError, HttpClient, now_iso  # noqa: E402
from collectors.manufacturers import GoodSmileAdapter  # noqa: E402
import enrich_batch1 as b1  # noqa: E402

INDEX_PATH = ROOT / "data" / "goodsmile_new_index.json"
STAGING_PATH = ROOT / "data" / "enrichment_batch3.jsonl"
SUMMARY_PATH = ROOT / "data" / "enrichment_batch3_summary.json"
CORRECTIONS_PATH = ROOT / "data" / "enrichment_release_corrections.jsonl"
REVIEW_PATH = ROOT / "data" / "enrichment_review_list.jsonl"
ATTRIBUTION = "출처: Good Smile Company 공식 제품 페이지 (goodsmile.com)"
CATEGORIES = {"nendoroid": 15, "figma": 2}
PAGE_LIMIT = 60  # 사이트 기본값. 더 큰 limit은 404라 쓰지 않는다.
REVIEW_FLAGS = {"manufacturer_conflict", "height_conflict", "has_rerelease",
                "multiple_index_candidates", "page_number_mismatch", "photos_lt_3"}
EXCLUDE_TITLE = ("Face Plate", "Nendoroid Doll", "Nendoroid More", "Nendoroid Surprise",
                 "Nendoroid Plus", "Plushie", "Pouch", "Stand", "Decals", "option parts")


def load_jsonl(path):
    if not path.exists():
        return []
    return [json.loads(l) for l in path.read_text(encoding="utf-8").splitlines() if l.strip()]


def norm_number(raw):
    if not raw:
        return None
    n = re.sub(r"[^A-Za-z0-9]", "", str(raw)).upper()
    return n or None


def list_url(category_id, offset, release_from="", release_to=""):
    filt = {"search_keyword": "", "search_over18": True,
            "search_category": [category_id], "search_maker": [],
            "search_title": [], "search_status": "0",
            "release_date_from": release_from, "release_date_to": release_to,
            "search_bonus": False, "search_exclusive": False,
            "search_sale": False, "search_sales_origin": False, "tag": []}
    q = urllib.parse.urlencode({"filter": json.dumps(filt), "orderBy": 1,
                                "limit": PAGE_LIMIT, "offset": offset,
                                "couponId": "null", "searchIndex": -1})
    return "https://www.goodsmile.com/en/search/list?" + q


def parse_list_page(body, line):
    entries = []
    for block in re.split(r'<div class="p-product-list__item">', body)[1:]:
        href = re.search(r'href="(/en/product/(\d+)(?:/[^"]*)?)"', block)
        title = re.search(r'<h2[^>]*>(.*?)</h2>', block, re.S)
        if not href or not title:
            continue
        caption = re.search(r'b-product-item__image__caption">([^<]*)</figcaption>', block)
        price = re.search(r'c-price__main">([^<]*)</span>', block)
        thumb = re.search(r'<img src="([^"]+/product/image/[^"]+)"', block)
        labels = [html.unescape(re.sub(r"<[^>]+>", " ", x)).strip()
                  for x in re.findall(r'c-label[^"]*">(.*?)</li>', block, re.S)]
        entries.append({
            "line": line,
            "official_product_id": href.group(2),
            "title": html.unescape(re.sub(r"<[^>]+>", "", title.group(1))).strip(),
            "number": norm_number(caption.group(1)) if caption else None,
            "number_raw": caption.group(1).strip() if caption else None,
            "url": urllib.parse.urljoin("https://www.goodsmile.com", href.group(1)),
            "thumb_url": urllib.parse.urljoin("https://www.goodsmile.com", thumb.group(1)) if thumb else None,
            "price_raw": price.group(1).strip() if price else None,
            "labels": [l for l in labels if l],
        })
    total = re.search(r'search_result_total_count[^>]*>(\d+)', body)
    return entries, int(total.group(1)) if total else None


def build_index(client):
    all_entries, totals = [], {}
    for line, cat_id in CATEGORIES.items():
        offset, total, got = 0, None, []
        while total is None or offset < total:
            body, _ = client.get(list_url(cat_id, offset), cache_ttl_sec=7 * 24 * 3600)
            entries, total = parse_list_page(body, line)
            if not entries:
                break
            got += entries
            offset += PAGE_LIMIT
            print(f"[index] {line} offset {offset}/{total}: 누적 {len(got)}건 "
                  f"(요청 {client.requests}, 캐시 {client.cache_hits})", flush=True)
        totals[line] = total
        all_entries += got
    by_id = {}
    for e in all_entries:
        by_id.setdefault(e["official_product_id"], e)
    # 발매월 구간별 목록으로 제품별 발매월을 붙인다. 제품 페이지에는
    # 판매 종료 후 발매월이 비는 경우가 많아 목록 필터가 더 완전하다.
    # 같은 제품이 여러 달에 나오면 재판/재판매로 기록한다.
    release_months = collections.defaultdict(set)
    for line, cat_id in CATEGORIES.items():
        for year in range(2023, 2028):
            for month in range(1, 13):
                ym = f"{year}-{month:02d}"
                offset, total = 0, None
                while total is None or offset < total:
                    body, _ = client.get(list_url(cat_id, offset, ym, ym),
                                         cache_ttl_sec=7 * 24 * 3600)
                    entries_m, total = parse_list_page(body, line)
                    if not entries_m:
                        break
                    for e in entries_m:
                        release_months[e["official_product_id"]].add(ym)
                    offset += PAGE_LIMIT
            print(f"[index] {line} 발매월 {year}년 구간 완료 "
                  f"(요청 {client.requests}, 캐시 {client.cache_hits})", flush=True)
    for pid, e in by_id.items():
        e["release_months"] = sorted(release_months.get(pid, []))
    entries = sorted(by_id.values(), key=lambda e: int(e["official_product_id"]))
    index = {
        "source": "https://www.goodsmile.com/en/search/list (category 15=Nendoroid, 2=figma)",
        "built_at": now_iso(),
        "category_ids": CATEGORIES,
        "totals": totals,
        "total_entries": len(entries),
        "with_number": sum(1 for e in entries if e["number"]),
        "entries": entries,
    }
    INDEX_PATH.write_text(json.dumps(index, ensure_ascii=False, indent=1), encoding="utf-8")
    return index


def parse_release_months(page):
    """releaseDate 변수에서 발매월 후보 추출. (원문, [YYYY-MM,...] 오름차순)"""
    m = re.search(r'const releaseDate = "([^"]*)"', page)
    raw = m.group(1).strip() if m else None
    months = []
    if raw:
        for mo, y in re.findall(r"(\d{1,2})/(\d{4})", raw):
            months.append(f"{y}-{int(mo):02d}")
        for y, mo in re.findall(r"(\d{4})年(\d{1,2})月", raw):
            months.append(f"{y}-{int(mo):02d}")
    return raw or None, sorted(set(months))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--index-only", action="store_true")
    ap.add_argument("--skip-index", action="store_true")
    ap.add_argument("--limit", type=int, default=None)
    ap.add_argument("--interval", type=float, default=3.0)
    ap.add_argument("--include-remaining", action="store_true",
                    help="2373번 이후 외 미스테이징 번호 보유분도 인덱스에 있으면 시도")
    args = ap.parse_args()
    started = time.time()

    config = json.loads((ROOT / "config" / "collectors.json").read_text(encoding="utf-8"))
    client = HttpClient(config["user_agent"], min_interval=args.interval)

    if args.skip_index and INDEX_PATH.exists():
        index = json.loads(INDEX_PATH.read_text(encoding="utf-8"))
        print(f"[index] 기존 인덱스 재사용: {index['total_entries']}건", flush=True)
    else:
        index = build_index(client)
    by_line_number = collections.defaultdict(list)
    for e in index["entries"]:
        if e["number"]:
            by_line_number[(e["line"], e["number"])].append(e)
    print(f"[index] 총 {index['total_entries']}건, 번호 보유 {index['with_number']}건, "
          f"고유 (라인,번호) {len(by_line_number)}개, totals={index.get('totals')}", flush=True)
    if args.index_only:
        return

    items = json.loads((ROOT / "data" / "items.json").read_text(encoding="utf-8"))
    staged_uids = set()
    for name in ("enrichment_batch1.jsonl", "enrichment_batch2.jsonl"):
        staged_uids |= {r["uid"] for r in load_jsonl(ROOT / "data" / name)}
    done_uids = {r["uid"] for r in load_jsonl(STAGING_PATH)}

    targets, remaining = [], []
    for it in items:
        n = b1.db_number(it)
        if not n or it["uid"] in staged_uids:
            continue
        line, number = n
        if line == "nendoroid" and number.isdigit() and int(number) >= 2373:
            targets.append((n, it))
        else:
            remaining.append((n, it))
    if args.include_remaining:
        targets += [(n, it) for n, it in remaining if by_line_number.get(n)]
    targets.sort(key=lambda x: (x[0][0], int(re.sub(r"\D", "", x[0][1]) or 0), x[1]["uid"]))
    todo = [(n, it) for n, it in targets if it["uid"] not in done_uids]
    if args.limit:
        todo = todo[:args.limit]
    print(f"[batch3] 대상 {len(targets)}건(기처리 {len(done_uids)}), 이번 처리 {len(todo)}건, "
          f"구간 밖 잔여 {len(remaining)}건", flush=True)

    adapter = GoodSmileAdapter()
    results, failures = [], []
    blocked = False
    for idx, ((line, number), item) in enumerate(todo, 1):
        uid = item["uid"]
        candidates = [e for e in by_line_number.get((line, number), [])
                      if not any(k in e["title"] for k in EXCLUDE_TITLE)]
        if not candidates:
            failures.append({"uid": uid, "line": line, "number": number,
                             "english_name": item.get("english_name"),
                             "reason": "index_not_found"})
            continue
        if len(candidates) > 1:
            def score(e):
                a = set(re.findall(r"[a-z0-9]+", (item.get("english_name") or "").lower()))
                b = set(re.findall(r"[a-z0-9]+", e["title"].lower()))
                return len(a & b)
            candidates = sorted(candidates, key=score, reverse=True)
        entry = candidates[0]
        try:
            body, final_url = client.get(entry["url"], cache_ttl_sec=30 * 24 * 3600)
            parsed_adapter = adapter.parse(final_url, body)
        except BlockedError as e:
            failures.append({"uid": uid, "line": line, "number": number,
                             "reason": "blocked", "detail": str(e)})
            print(f"[batch3] BLOCKED uid={uid}: {e}", file=sys.stderr, flush=True)
            blocked = True
            break
        except Exception as e:
            failures.append({"uid": uid, "line": line, "number": number,
                             "english_name": item.get("english_name"),
                             "reason": "fetch_fail", "detail": f"{type(e).__name__} {e}"})
            continue
        ex = parsed_adapter["extracted"]
        fields = parsed_adapter["fields"]
        release_raw, page_months = parse_release_months(body)
        months = sorted(set(page_months) | set(entry.get("release_months") or []))
        if not release_raw and months:
            release_raw = "목록 발매월 필터: " + ", ".join(months)
        parsed = {
            "title": fields.get("character"),
            "number": norm_number(ex.get("product_number")) or number,
            "series_official": ex.get("series_official"),
            "manufacturer_official": ex.get("manufacturer_official"),
            "category_official": line,
            "price": ex.get("price"),
            "price_currency": ex.get("price_currency"),
            "price_raw": f"¥{ex['price']:,}" if ex.get("price") else None,
            "release_month": months[-1] if months else None,
            "original_release_month": months[0] if len(months) > 1 else None,
            "rerelease_months": months[1:] if len(months) > 1 else [],
            "release_raw": release_raw,
            "release_info": release_raw,
            "released_by": ex.get("manufacturer_official"),
            "distributed_by": "Good Smile Company",
            "specifications": ex.get("specifications"),
            "sculptor": ex.get("sculptor"),
            "cooperation": None,
            "height_mm": ex.get("height_mm"),
            "scale_ratio": ex.get("scale_ratio"),
            "material": ex.get("material"),
            "copyright": ex.get("copyright"),
            "jan": ex.get("jan"),
            "official_product_id": ex.get("official_product_id"),
            "preorder_start": ex.get("preorder_start"),
            "preorder_end": ex.get("preorder_end"),
            "image_urls": parsed_adapter["image_urls"],
        }
        if not parsed["title"]:
            failures.append({"uid": uid, "line": line, "number": number,
                             "english_name": item.get("english_name"),
                             "reason": "parse_fail_no_title", "url": final_url})
            continue
        page_number = norm_number(ex.get("product_number"))
        number_match = page_number == number
        diff, flags = b1.make_diff(item, parsed)
        if len(candidates) > 1:
            flags.append("multiple_index_candidates")
        if not number_match:
            flags.append("page_number_mismatch")
        if len(parsed["image_urls"]) < 3:
            flags.append("photos_lt_3")
        if not months:
            flags.append("no_official_release_month")
        attribution = ATTRIBUTION
        if parsed.get("copyright"):
            attribution = f"{attribution} / {parsed['copyright']}"
        record = {
            "status": "pending_review",
            "batch": "enrich_batch3_2026-12-15",
            "uid": uid,
            "line": line, "number": number,
            "match": {"method": "product_number", "index_candidates": len(candidates),
                      "page_number": page_number, "number_match": number_match,
                      "confidence": "high" if number_match and len(candidates) == 1 else "medium"},
            "source_url": final_url,
            "fetched_at": now_iso(),
            "db_snapshot": {k: item.get(k) for k in
                            ("manufacturer", "series", "character", "english_name",
                             "scale", "original_price", "release_date", "category",
                             "position")},
            "extracted": {k: v for k, v in parsed.items() if k != "image_urls"},
            "images": [{"source_url": u, "source_type": "official_page",
                        "rights_status": "unknown", "page_url": final_url,
                        "attribution": attribution}
                       for u in parsed["image_urls"][:6]],
            "diff": diff, "flags": flags,
        }
        with open(STAGING_PATH, "a", encoding="utf-8") as f:
            f.write(json.dumps(record, ensure_ascii=False) + "\n")
        results.append({"uid": uid, "flags": flags, "photos": len(record["images"])})
        if idx % 25 == 0 or idx == len(todo):
            print(f"[batch3] {idx}/{len(todo)} 처리, 성공 {len(results)}, 실패 {len(failures)}, "
                  f"요청 {client.requests}, 캐시 {client.cache_hits}, "
                  f"경과 {round(time.time()-started)}초", flush=True)

    # ---- 발매일 교정 후보 + 검수 목록에 3차분 추가 (기존 형식, uid 중복 방지) ----
    staged3 = load_jsonl(STAGING_PATH)
    corrections = {c["uid"]: c for c in load_jsonl(CORRECTIONS_PATH)}
    review = {c["uid"]: c for c in load_jsonl(REVIEW_PATH)}
    release_stats = collections.Counter()
    for r in staged3:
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
                    "adoption_basis": "official_original_month" if ex.get("original_release_month")
                                      else "official_release_month",
                    "latest_release_month": ex.get("release_month"),
                    "rerelease_months": ex.get("rerelease_months") or [],
                    "kind": kind, "source_url": r["source_url"],
                    "status": "pending_bulk_approval",
                }
        else:
            release_stats["no_official_month"] += 1
        review_flags = [f for f in r["flags"] if f in REVIEW_FLAGS]
        if (review_flags or r["match"]["confidence"] != "high") and uid not in review:
            review[uid] = {
                "uid": uid, "line": r["line"], "number": r["number"],
                "character": r["db_snapshot"].get("character"),
                "english_name": r["db_snapshot"].get("english_name"),
                "confidence": r["match"]["confidence"],
                "review_flags": review_flags,
                "all_flags": r["flags"],
                "diff": {k: v for k, v in r["diff"].items()
                         if k in ("manufacturer", "height_mm", "rerelease_months")},
                "photos": len(r["images"]),
                "source_url": r["source_url"],
                "status": "pending_review",
            }
    with open(CORRECTIONS_PATH, "w", encoding="utf-8") as f:
        for uid in sorted(corrections):
            f.write(json.dumps(corrections[uid], ensure_ascii=False) + "\n")
    with open(REVIEW_PATH, "w", encoding="utf-8") as f:
        for uid in sorted(review):
            f.write(json.dumps(review[uid], ensure_ascii=False) + "\n")

    flag_counts = collections.Counter(fl for r in staged3 for fl in r["flags"])
    summary = {
        "batch": "enrich_batch3_2026-12-15",
        "ran_at": now_iso(),
        "elapsed_sec": round(time.time() - started, 1),
        "index": {"total_entries": index["total_entries"],
                  "with_number": index["with_number"],
                  "unique_line_number": len(by_line_number),
                  "totals": index.get("totals")},
        "targets": len(targets),
        "remaining_outside": len(remaining),
        "targets_this_run": len(todo),
        "staged_new": len(results),
        "staged_total": len(staged3),
        "success_rate_targets": f"{len(staged3)}/{len(targets)}",
        "failures": failures,
        "failure_reasons": dict(collections.Counter(f["reason"] for f in failures)),
        "blocked": blocked,
        "flag_counts": dict(flag_counts),
        "photos_ge_3": sum(1 for r in staged3 if len(r["images"]) >= 3),
        "photos_lt_3": sum(1 for r in staged3 if len(r["images"]) < 3),
        "confidence": dict(collections.Counter(r["match"]["confidence"] for r in staged3)),
        "release_correction_stats_batch3": dict(release_stats),
        "release_corrections_file_count": len(corrections),
        "review_list_count": len(review),
        "requests": client.requests, "cache_hits": client.cache_hits,
        "published": 0,
    }
    SUMMARY_PATH.write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({k: v for k, v in summary.items() if k != "failures"},
                     ensure_ascii=False, indent=1))
    print(f"failures: {len(failures)}건 {summary['failure_reasons']}")


if __name__ == "__main__":
    main()
