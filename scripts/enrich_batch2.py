#!/usr/bin/env python3
"""도감화 2차 배치: 아카이브 구간 번호 보유분 전수 스테이징.

- data/goodsmile_archive_index.json 인덱스에 (라인,번호)가 있는 DB 항목 전수를
  공식 제품 페이지와 매칭해 제원·사진 URL·출처를
  data/enrichment_batch2.jsonl 스테이징에만 쌓는다. 시트·사이트 반영 없음.
- 1차 배치(data/enrichment_batch1.jsonl)에서 처리한 uid는 건너뛴다.
  캐시(.cache/collectors) 재개 가능. robots·요청 간격 3초 준수.
- 완료 후 1+2차 합본으로:
  - data/enrichment_release_corrections.jsonl : 공식 초판월 채택 규칙의
    발매일 일괄 교정 후보 (빈칸 채움/플레이스홀더·충돌 교정)
  - data/enrichment_review_list.jsonl : 발매일 외 플래그(제조사·크기·재판·
    복수 후보·번호 불일치·사진 부족) 건별 검수 목록
  - data/enrichment_batch2_summary.json : 통계

사용법:
  python3 scripts/enrich_batch2.py [--interval 3] [--limit N]
"""
import argparse, collections, json, re, sys, time, urllib.parse
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "scripts" / "collectors"))
from collectors.base import BlockedError, HttpClient, now_iso  # noqa: E402
import enrich_batch1 as b1  # noqa: E402

BATCH1_PATH = ROOT / "data" / "enrichment_batch1.jsonl"
STAGING_PATH = ROOT / "data" / "enrichment_batch2.jsonl"
SUMMARY_PATH = ROOT / "data" / "enrichment_batch2_summary.json"
CORRECTIONS_PATH = ROOT / "data" / "enrichment_release_corrections.jsonl"
REVIEW_PATH = ROOT / "data" / "enrichment_review_list.jsonl"
REVIEW_FLAGS = {"manufacturer_conflict", "height_conflict", "has_rerelease",
                "multiple_index_candidates", "page_number_mismatch", "photos_lt_3"}


def load_jsonl(path):
    if not path.exists():
        return []
    return [json.loads(l) for l in path.read_text(encoding="utf-8").splitlines() if l.strip()]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--interval", type=float, default=3.0)
    ap.add_argument("--limit", type=int, default=None, help="시험용 처리 상한")
    args = ap.parse_args()
    started = time.time()

    config = json.loads((ROOT / "config" / "collectors.json").read_text(encoding="utf-8"))
    client = HttpClient(config["user_agent"], min_interval=args.interval)

    index = json.loads(b1.INDEX_PATH.read_text(encoding="utf-8"))
    by_line_number = collections.defaultdict(list)
    for e in index["entries"]:
        if e["number"]:
            by_line_number[(e["line"], e["number"].upper())].append(e)

    items = json.loads((ROOT / "data" / "items.json").read_text(encoding="utf-8"))
    numbered, in_archive, not_in_archive = [], [], []
    for it in items:
        n = b1.db_number(it)
        if not n:
            continue
        numbered.append((n, it))
        (in_archive if by_line_number.get(n) else not_in_archive).append((n, it))
    in_archive.sort(key=lambda x: (x[0][0], int(re.sub(r"\D", "", x[0][1]) or 0), x[1]["uid"]))
    print(f"[batch2] DB 번호 보유 {len(numbered)}건, 아카이브 구간 {len(in_archive)}건, "
          f"구간 밖 {len(not_in_archive)}건", flush=True)

    batch1_uids = {r["uid"] for r in load_jsonl(BATCH1_PATH)}
    done_uids = {r["uid"] for r in load_jsonl(STAGING_PATH)}
    print(f"[batch2] 1차 처리 {len(batch1_uids)}건, 2차 기처리 {len(done_uids)}건", flush=True)

    targets = [(n, it) for n, it in in_archive
               if it["uid"] not in batch1_uids and it["uid"] not in done_uids]
    if args.limit:
        targets = targets[:args.limit]
    print(f"[batch2] 이번 처리 대상 {len(targets)}건 (간격 {args.interval}초)", flush=True)

    results, failures = [], []
    blocked = False
    for idx, ((line, number), item) in enumerate(targets, 1):
        uid = item["uid"]
        candidates = by_line_number[(line, number)]
        if len(candidates) > 1:
            def score(e):
                a = set(re.findall(r"[a-z0-9]+", (item.get("english_name") or "").lower()))
                b = set(re.findall(r"[a-z0-9]+", e["title"].lower()))
                return len(a & b)
            candidates = sorted(candidates, key=score, reverse=True)
        entry = candidates[0]
        try:
            fetch_url = urllib.parse.quote(entry["url"], safe=":/?&=%+")
            body, final_url = client.get(fetch_url, cache_ttl_sec=30 * 24 * 3600)
            parsed = b1.parse_product_page(final_url, body)
        except BlockedError as e:
            failures.append({"uid": uid, "line": line, "number": number,
                             "reason": "blocked", "detail": str(e)})
            print(f"[batch2] BLOCKED uid={uid}: {e}", file=sys.stderr, flush=True)
            blocked = True
            break
        except Exception as e:
            failures.append({"uid": uid, "line": line, "number": number,
                             "english_name": item.get("english_name"),
                             "reason": "fetch_fail", "detail": f"{type(e).__name__} {e}"})
            continue
        if not parsed["title"]:
            failures.append({"uid": uid, "line": line, "number": number,
                             "english_name": item.get("english_name"),
                             "reason": "parse_fail_no_title", "url": final_url})
            continue
        page_number = (parsed["number"] or "").upper()
        number_match = page_number == number
        diff, flags = b1.make_diff(item, parsed)
        if len(candidates) > 1:
            flags.append("multiple_index_candidates")
        if not number_match:
            flags.append("page_number_mismatch")
        if len(parsed["image_urls"]) < 3:
            flags.append("photos_lt_3")
        attribution = b1.ATTRIBUTION
        if parsed.get("copyright"):
            attribution = f"{attribution} / {parsed['copyright']}"
        record = {
            "status": "pending_review",
            "batch": "enrich_batch2_2026-12-15",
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
        results.append({"uid": uid, "flags": flags, "photos": len(record["images"])})
        if idx % 25 == 0 or idx == len(targets):
            print(f"[batch2] {idx}/{len(targets)} 처리, 성공 {len(results)}, 실패 {len(failures)}, "
                  f"요청 {client.requests}, 캐시 {client.cache_hits}, "
                  f"경과 {round(time.time()-started)}초", flush=True)

    # ---- 1+2차 합본 분석: 발매일 일괄 교정 후보 + 건별 검수 목록 ----
    combined = load_jsonl(BATCH1_PATH) + load_jsonl(STAGING_PATH)
    by_uid = {r["uid"]: r for r in combined}
    corrections, review = [], []
    release_stats = collections.Counter()
    for uid in sorted(by_uid):
        r = by_uid[uid]
        ex = r["extracted"]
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
            if kind != "already_match":
                corrections.append({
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
                })
        else:
            release_stats["no_official_month"] += 1
        review_flags = [f for f in r["flags"] if f in REVIEW_FLAGS]
        if review_flags or r["match"]["confidence"] != "high":
            review.append({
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
            })
    with open(CORRECTIONS_PATH, "w", encoding="utf-8") as f:
        for c in corrections:
            f.write(json.dumps(c, ensure_ascii=False) + "\n")
    with open(REVIEW_PATH, "w", encoding="utf-8") as f:
        for c in review:
            f.write(json.dumps(c, ensure_ascii=False) + "\n")

    flag_counts = collections.Counter(fl for r in by_uid.values() for fl in r["flags"])
    summary = {
        "batch": "enrich_batch2_2026-12-15",
        "ran_at": now_iso(),
        "elapsed_sec": round(time.time() - started, 1),
        "db_numbered_items": len(numbered),
        "archive_range_items": len(in_archive),
        "outside_archive_items": len(not_in_archive),
        "batch1_staged": len(batch1_uids),
        "batch2_targets_this_run": len(targets),
        "batch2_staged_new": len(results),
        "batch2_staged_total": len(load_jsonl(STAGING_PATH)),
        "combined_staged": len(by_uid),
        "combined_coverage_of_archive": f"{len(by_uid)}/{len(in_archive)}",
        "failures": failures,
        "failure_reasons": dict(collections.Counter(f["reason"] for f in failures)),
        "blocked": blocked,
        "flag_counts_combined": dict(flag_counts),
        "photos_ge_3_combined": sum(1 for r in by_uid.values() if len(r["images"]) >= 3),
        "photos_lt_3_combined": sum(1 for r in by_uid.values() if len(r["images"]) < 3),
        "confidence_combined": dict(collections.Counter(
            r["match"]["confidence"] for r in by_uid.values())),
        "release_correction_stats": dict(release_stats),
        "release_corrections_file_count": len(corrections),
        "review_list_count": len(review),
        "review_flag_counts": dict(collections.Counter(
            fl for r in review for fl in r["review_flags"])),
        "requests": client.requests, "cache_hits": client.cache_hits,
        "published": 0,
    }
    SUMMARY_PATH.write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({k: v for k, v in summary.items() if k != "failures"},
                     ensure_ascii=False, indent=1))
    print(f"failures: {len(failures)}건 {summary['failure_reasons']}")


if __name__ == "__main__":
    main()
