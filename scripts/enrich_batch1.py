#!/usr/bin/env python3
"""도감화 1차 배치: 굿스마일 아카이브 인덱스 + 번호 보유분 매칭 스테이징.

- goodsmile.info 카테고리 목록(넨도로이드/figma)을 robots·간격 준수해 읽어
  제품번호 -> 공식 URL 인덱스를 data/goodsmile_archive_index.json 에 저장.
- 기존 DB에서 제품번호를 보유한 항목을 번호 구간에 고르게 뽑아(기본 160건)
  공식 제품 페이지를 읽어 제원·사진 URL(최대 6장)·출처를
  data/enrichment_batch1.jsonl 스테이징에만 쌓는다. 시트·사이트 반영 없음.
- 기존값과 다른 발매월·가격·제조사·크기는 diff로 기록하고 덮어쓰지 않는다.
- 사진 파일은 내려받지 않는다(URL+출처만).
- 캐시(.cache/collectors)를 쓰므로 중단 후 재실행하면 이어서 진행된다.

사용법:
  python3 scripts/enrich_batch1.py                 # 인덱스 + 배치 160건
  python3 scripts/enrich_batch1.py --index-only
  python3 scripts/enrich_batch1.py --batch 160 --interval 3
"""
import argparse, collections, html, json, re, sys, time, urllib.parse
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
from collectors.base import BlockedError, HttpClient, after_label, now_iso, text_lines  # noqa: E402
from collectors.base import MANUFACTURER_MAP  # noqa: E402

CATEGORIES = ["nendoroid_series", "figma"]
INDEX_PATH = ROOT / "data" / "goodsmile_archive_index.json"
STAGING_PATH = ROOT / "data" / "enrichment_batch1.jsonl"
SUMMARY_PATH = ROOT / "data" / "enrichment_batch1_summary.json"
ATTRIBUTION = "출처: Good Smile Company 공식 제품 페이지 (goodsmile.info 아카이브)"


def parse_list_page(page, category):
    """목록 페이지에서 제품 항목 추출: href, 제목, hitNum(제품번호), 썸네일."""
    entries = []
    pattern = re.compile(
        r'href="(/en/product/(\d+)/[^"]+)"[^>]*>\s*'
        r'<img data-original="([^"]+)"[^>]*>\s*'
        r'<span class="hitTtl">\s*<span>(.*?)</span>\s*</span>'
        r'(?:\s*<span class="hitNum[^"]*">([^<]*)</span>)?',
        re.S)
    for href, pid, thumb, title, num in pattern.findall(page):
        entries.append({
            "category": category,
            "official_product_id": pid,
            "title": html.unescape(re.sub(r"<[^>]+>", "", title)).strip(),
            "number": (num or "").strip() or None,
            "url": urllib.parse.urljoin("https://www.goodsmile.info", href),
            "thumb_url": urllib.parse.urljoin("https://www.goodsmile.info", thumb),
        })
    return entries


def build_index(client, categories, max_pages=None):
    all_entries, page_counts = [], {}
    for cat in categories:
        first_url = f"https://www.goodsmile.info/en/products/category/{cat}"
        body, _ = client.get(first_url, cache_ttl_sec=30 * 24 * 3600)
        m = re.search(r"Page 1 of (\d+)", body)
        total_pages = int(m.group(1)) if m else 1
        if max_pages:
            total_pages = min(total_pages, max_pages)
        page_counts[cat] = total_pages
        entries = parse_list_page(body, cat)
        print(f"[index] {cat} page 1/{total_pages}: {len(entries)}건", flush=True)
        all_entries += entries
        for p in range(2, total_pages + 1):
            url = f"{first_url}/page/{p}"
            try:
                body, _ = client.get(url, cache_ttl_sec=30 * 24 * 3600)
            except BlockedError as e:
                print(f"[index] BLOCKED {url}: {e}", file=sys.stderr)
                raise
            except Exception as e:
                print(f"[index] FAIL {url}: {type(e).__name__} {e}", file=sys.stderr)
                continue
            entries = parse_list_page(body, cat)
            all_entries += entries
            if p % 10 == 0 or p == total_pages:
                print(f"[index] {cat} page {p}/{total_pages}: 누적 {len(all_entries)}건 "
                      f"(요청 {client.requests}, 캐시 {client.cache_hits})", flush=True)
    # product_id 기준 중복 제거 (카테고리 간 중복 가능)
    by_id = {}
    for e in all_entries:
        by_id.setdefault(e["official_product_id"], e)
    entries = sorted(by_id.values(), key=lambda e: int(e["official_product_id"]))
    # 라인 판정: 제목 접두사 기준
    for e in entries:
        t = e["title"]
        e["line"] = ("nendoroid" if t.startswith("Nendoroid")
                     else "figma" if t.startswith("figma") else "other")
    index = {
        "source": "https://www.goodsmile.info/en/products/category/{nendoroid_series,figma}",
        "built_at": now_iso(),
        "categories": categories,
        "page_counts": page_counts,
        "total_entries": len(entries),
        "with_number": sum(1 for e in entries if e["number"]),
        "entries": entries,
    }
    INDEX_PATH.write_text(json.dumps(index, ensure_ascii=False, indent=1), encoding="utf-8")
    return index


def db_number(item):
    en = item.get("english_name") or ""
    m = re.search(r"(?i)\b(nendoroid|figma)\s+(SP|EX)?\s*(\d{1,4})\b", en)
    if not m:
        return None
    line = m.group(1).lower()
    prefix = (m.group(2) or "").upper()
    return line, f"{prefix}{m.group(3)}"


def parse_product_page(url, page):
    lines = text_lines(page)
    # Product Details 표: 라벨 다음 줄이 값
    def field(label):
        return after_label(lines, {label})
    title = field("Product Name")
    series = field("Series")
    manufacturer = field("Manufacturer")
    category = field("Category")
    price_raw = field("Price")
    release_raw = field("Release Date")
    spec = field("Specifications")
    sculptor = field("Sculptor")
    cooperation = field("Cooperation")
    released_by = field("Released by")
    distributed_by = field("Distributed by")
    # "Release Info"는 상단 메뉴에도 있어, 다음 줄이 Originally로 시작하는 것만 본다
    release_info = next((lines[i + 1] for i, l in enumerate(lines)
                         if l == "Release Info" and i + 1 < len(lines)
                         and lines[i + 1].startswith("Originally")), None)
    # 제품번호: 헤더의 "Release Date:" -> 발매월 -> 번호 순서. 구작은 제목에
    # 일본어 병기가 붙어 제목 대조가 안 되므로 이 경로를 우선한다.
    number = None
    for i, l in enumerate(lines):
        if l == "Release Date:" and i + 2 < len(lines) and \
                re.fullmatch(r"(SP|EX)?\d{1,4}", lines[i + 2] or ""):
            number = lines[i + 2]
            break
    if not number:
        for i, l in enumerate(lines):
            if l == title and i > 0 and re.fullmatch(r"(SP|EX)?\d{1,4}", lines[i - 1] or ""):
                number = lines[i - 1]
                break
    price = None
    if price_raw:
        pm = re.search(r"[\d,]+", price_raw)
        if pm:
            price = int(pm.group(0).replace(",", ""))
    release_month = None
    rereleases = []
    if release_raw:
        months = re.findall(r"(\d{4})/(\d{1,2})", release_raw)
        if months:
            release_month = f"{months[0][0]}-{int(months[0][1]):02d}"
            rereleases = [f"{y}-{int(mo):02d}" for y, mo in months[1:]]
    # 주의: 표의 Release Date는 "가장 최근 재판월"인 경우가 많다.
    # 초판/재판 이력은 Release Info 문장("Originally released in July 2016
    # with a rerelease in May 2017 and April 2022.")에서 분리 추출한다.
    original_release_month = None
    if release_info:
        month_names = {m: i + 1 for i, m in enumerate(
            ["January", "February", "March", "April", "May", "June", "July",
             "August", "September", "October", "November", "December"])}
        found = [f"{y}-{month_names[mn]:02d}" for mn, y in
                 re.findall(r"(January|February|March|April|May|June|July|August|"
                            r"September|October|November|December)\s+(\d{4})", release_info)]
        if found:
            original_release_month = found[0]
            rereleases = sorted(set(rereleases + found[1:]))
    height = re.search(r"[Aa]pproximately\s+(\d+)\s*mm", spec or "")
    ratio = re.search(r"\b(1/\d+)\s*scale", spec or "", re.I)
    material = re.search(r"(Painted plastic|Painted PVC|PVC|ABS|plastic)", spec or "", re.I)
    copyright_line = next((l for l in lines if l.startswith("©")), None)
    # 갤러리: thumb 목록 순서 = 본체 사진. large로 변환. thumb에 없는 large는
    # 특전/관련 제품일 수 있어 제외한다.
    pid_match = re.search(r"/product/(\d+)/", url)
    pid = pid_match.group(1) if pid_match else None
    images = []
    for src in re.findall(r'(?:src|data-original)="([^"]+/cgm/images/product/[^"]+/thumb/[^"]+\.jpg)"', page):
        absolute = urllib.parse.urljoin(url, html.unescape(src))
        if pid and f"/{pid}/" not in absolute:
            continue
        large = absolute.replace("/thumb/", "/large/")
        if large not in images:
            images.append(large)
    return {
        "title": title, "number": number, "series_official": series,
        "manufacturer_official": manufacturer, "category_official": category,
        "price": price, "price_currency": "JPY" if price else None,
        "price_raw": price_raw, "release_month": release_month,
        "original_release_month": original_release_month,
        "rerelease_months": rereleases, "release_raw": release_raw,
        "release_info": release_info,
        "released_by": released_by, "distributed_by": distributed_by,
        "specifications": spec, "sculptor": sculptor, "cooperation": cooperation,
        "height_mm": int(height.group(1)) if height else None,
        "scale_ratio": ratio.group(1) if ratio else None,
        "material": material.group(1) if material else None,
        "copyright": copyright_line, "image_urls": images,
    }


def make_diff(item, parsed):
    diff, flags = {}, []
    # 발매월: DB release_date의 YYYY-MM과 비교. 공식 표의 Release Date는
    # 최근 재판월일 수 있어, 초판월(original_release_month)이 있으면 그걸 기준.
    db_month = (item.get("release_date") or "")[:7] or None
    official_month = parsed.get("original_release_month") or parsed["release_month"]
    if official_month:
        if not db_month:
            diff["release_month"] = {"db": None, "collected": official_month,
                                     "kind": "fill_blank"}
        elif db_month != official_month:
            diff["release_month"] = {"db": item.get("release_date"),
                                     "collected": official_month,
                                     "latest_release_month": parsed["release_month"],
                                     "kind": "conflict"}
            flags.append("release_month_conflict")
    if parsed.get("original_release_month") and \
            parsed["original_release_month"] != parsed["release_month"]:
        flags.append("page_release_is_rerelease")
    if parsed["rerelease_months"]:
        diff["rerelease_months"] = {"db": None, "collected": parsed["rerelease_months"],
                                    "kind": "new_info"}
        flags.append("has_rerelease")
    # 가격: DB는 원화 기록가, 공식은 JPY 정가라 직접 비교 불가 -> 신규 정보로 기록
    if parsed["price"]:
        diff["official_price_jpy"] = {"db_original_price_krw": item.get("original_price"),
                                      "collected": parsed["price"], "kind": "new_info"}
    # 제조사: 공식 표기를 DB 표기로 정규화해 비교
    if parsed["manufacturer_official"]:
        lowered = {k.casefold(): v for k, v in MANUFACTURER_MAP.items()}
        norm = lowered.get(parsed["manufacturer_official"].casefold(),
                           parsed["manufacturer_official"])
        if norm != (item.get("manufacturer") or ""):
            diff["manufacturer"] = {"db": item.get("manufacturer"), "collected": norm,
                                    "official_raw": parsed["manufacturer_official"],
                                    "kind": "conflict"}
            flags.append("manufacturer_conflict")
    # 크기: DB scale은 높이 mm
    if parsed["height_mm"] and str(parsed["height_mm"]) != str(item.get("scale") or ""):
        diff["height_mm"] = {"db": item.get("scale"), "collected": parsed["height_mm"],
                             "kind": "conflict"}
        flags.append("height_conflict")
    for key in ("series_official", "sculptor", "material", "scale_ratio", "copyright"):
        if parsed.get(key):
            diff[key] = {"db": None, "collected": parsed[key], "kind": "new_info"}
    return diff, flags


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--index-only", action="store_true")
    ap.add_argument("--skip-index", action="store_true", help="기존 인덱스 파일 재사용")
    ap.add_argument("--batch", type=int, default=160)
    ap.add_argument("--force", action="store_true", help="스테이징을 비우고 다시 쌓는다")
    ap.add_argument("--interval", type=float, default=3.0)
    args = ap.parse_args()
    started = time.time()

    config = json.loads((ROOT / "config" / "collectors.json").read_text(encoding="utf-8"))
    client = HttpClient(config["user_agent"], min_interval=args.interval)

    if args.skip_index and INDEX_PATH.exists():
        index = json.loads(INDEX_PATH.read_text(encoding="utf-8"))
        print(f"[index] 기존 인덱스 재사용: {index['total_entries']}건")
    else:
        index = build_index(client, CATEGORIES)
    entries = index["entries"]
    by_line_number = collections.defaultdict(list)
    for e in entries:
        if e["number"]:
            by_line_number[(e["line"], e["number"].upper())].append(e)
    print(f"[index] 총 {index['total_entries']}건, 번호 보유 {index['with_number']}건, "
          f"고유 (라인,번호) {len(by_line_number)}개, 요청 {client.requests}, 캐시 {client.cache_hits}")
    if args.index_only:
        return

    items = json.loads((ROOT / "data" / "items.json").read_text(encoding="utf-8"))
    numbered = []
    for it in items:
        n = db_number(it)
        if n:
            numbered.append((n, it))
    # 번호 오름차순으로 고르게 표본 추출 (구간 대표성 확보)
    numbered.sort(key=lambda x: (x[0][0], int(re.sub(r"\D", "", x[0][1]) or 0), x[1]["uid"]))
    step = max(1, len(numbered) // args.batch)
    selected = numbered[::step][:args.batch]
    print(f"[batch] DB 번호 보유 {len(numbered)}건 중 {len(selected)}건 선택 (step {step})")

    # 기존 스테이징 uid는 건너뛰어 재실행 시 중복 방지
    done_uids = set()
    if args.force and STAGING_PATH.exists():
        STAGING_PATH.unlink()
    if STAGING_PATH.exists():
        for line in STAGING_PATH.read_text(encoding="utf-8").splitlines():
            if line.strip():
                done_uids.add(json.loads(line)["uid"])

    results, failures = [], []
    for (line, number), item in selected:
        uid = item["uid"]
        if uid in done_uids:
            results.append({"uid": uid, "status": "already_staged"})
            continue
        candidates = by_line_number.get((line, number), [])
        if not candidates:
            failures.append({"uid": uid, "line": line, "number": number,
                             "english_name": item.get("english_name"),
                             "reason": "index_not_found"})
            continue
        if len(candidates) > 1:
            # 같은 번호 복수 제품(DX/재판 등): 제목 유사도로 1차 선별, 플래그 유지
            def score(e):
                a = set(re.findall(r"[a-z0-9]+", (item.get("english_name") or "").lower()))
                b = set(re.findall(r"[a-z0-9]+", e["title"].lower()))
                return len(a & b)
            candidates = sorted(candidates, key=score, reverse=True)
        entry = candidates[0]
        try:
            # 슬러그에 ū 같은 비ASCII가 있으면 인코딩해야 한다 (uid 1594 사례)
            fetch_url = urllib.parse.quote(entry["url"], safe=":/?&=%+")
            body, final_url = client.get(fetch_url, cache_ttl_sec=30 * 24 * 3600)
            parsed = parse_product_page(final_url, body)
        except BlockedError as e:
            failures.append({"uid": uid, "line": line, "number": number,
                             "reason": "blocked", "detail": str(e)})
            print(f"[batch] BLOCKED uid={uid}: {e}", file=sys.stderr)
            break
        except Exception as e:
            failures.append({"uid": uid, "line": line, "number": number,
                             "reason": "fetch_fail", "detail": f"{type(e).__name__} {e}"})
            continue
        if not parsed["title"]:
            failures.append({"uid": uid, "line": line, "number": number,
                             "reason": "parse_fail_no_title", "url": final_url})
            continue
        # 페이지 번호와 DB 번호 대조 (SP/EX 접두 포함)
        page_number = (parsed["number"] or "").upper()
        number_match = page_number == number
        diff, flags = make_diff(item, parsed)
        if len(candidates) > 1:
            flags.append("multiple_index_candidates")
        if not number_match:
            flags.append("page_number_mismatch")
        if len(parsed["image_urls"]) < 3:
            flags.append("photos_lt_3")
        attribution = ATTRIBUTION
        if parsed.get("copyright"):
            attribution = f"{attribution} / {parsed['copyright']}"
        record = {
            "status": "pending_review",
            "batch": "enrich_batch1_2026-12-15",
            "uid": uid,
            "line": line, "number": number,
            "match": {"method": "product_number", "index_candidates": len(candidates),
                      "page_number": parsed["number"], "number_match": number_match,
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
        results.append({"uid": uid, "status": "staged", "flags": flags,
                        "photos": len(record["images"])})
        if len(results) % 20 == 0:
            print(f"[batch] {len(results)}/{len(selected)} 처리, 실패 {len(failures)}, "
                  f"요청 {client.requests}, 캐시 {client.cache_hits}", flush=True)

    staged = [r for r in results if r["status"] == "staged"]
    summary = {
        "batch": "enrich_batch1_2026-12-15",
        "ran_at": now_iso(),
        "elapsed_sec": round(time.time() - started, 1),
        "index": {"total_entries": index["total_entries"],
                  "with_number": index["with_number"],
                  "unique_line_number": len(by_line_number),
                  "page_counts": index["page_counts"]},
        "db_numbered_items": len(numbered),
        "selected": len(selected),
        "staged_new": len(staged),
        "already_staged": sum(1 for r in results if r["status"] == "already_staged"),
        "failures": failures,
        "failure_reasons": dict(collections.Counter(f["reason"] for f in failures)),
        "flag_counts": dict(collections.Counter(fl for r in staged for fl in r["flags"])),
        "photos_ge_3": sum(1 for r in staged if r["photos"] >= 3),
        "requests": client.requests, "cache_hits": client.cache_hits,
        "published": 0,
    }
    SUMMARY_PATH.write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
