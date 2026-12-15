#!/usr/bin/env python3
"""기존 등록 피규어 도감화 보강 후보 수집 (자동 반영 없음).

공식 제품 페이지 URL을 받아 제원·사진 URL(최대 6장)·출처를 추출하고,
uid가 주어지면 기존 DB 값과의 diff를 붙여 스테이징 파일에만 쌓는다.
사진 파일은 내려받지 않는다. 승인 전까지 시트·사이트에 반영하지 않는다.

예:
  python3 scripts/enrich_official.py --adapter goodsmile \
      --url https://www.goodsmile.com/en/product/<id>/<slug>
  python3 scripts/enrich_official.py --adapter goodsmile --input pairs.jsonl
  # pairs.jsonl: {"uid": 1401, "url": "https://..."} 한 줄에 하나

굿스마일 갤러리 검증(2026-12-15): 신 사이트 goodsmile.com 제품 페이지
HTML 원본에서 자기 제품 id의 갤러리 사진이 5/9/5장(제품 3건) 안정 추출됨.
관련 제품 이미지는 제품 id 필터로 제외한다. JSON-LD에서 JAN(gtin)도 추출.
"""
import argparse, json, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
from collectors.base import BlockedError, HttpClient, now_iso  # noqa: E402
from collectors.manufacturers import ADAPTERS  # noqa: E402


def load_json(path, default):
    return json.loads(Path(path).read_text(encoding="utf-8")) if Path(path).exists() else default


def diff_against(fields, extracted, item):
    """기존 DB 값과 수집값이 다를 때만 diff로 남긴다. 덮어쓰지 않는다."""
    diff = {}
    pairs = [
        ("manufacturer", fields.get("manufacturer"), item.get("manufacturer")),
        ("series", fields.get("series"), item.get("series")),
        ("english_name", fields.get("english_name"), item.get("english_name")),
        ("scale_height_mm", fields.get("scale"), item.get("scale")),
        ("position", fields.get("position"), item.get("position")),
    ]
    for key, new, old in pairs:
        if new and str(new).strip() != str(old or "").strip():
            diff[key] = {"db": old, "collected": new}
    # DB에 없는 도감 필드는 신규 정보로 표시
    for key in ("jan", "scale_ratio", "material", "sculptor", "price",
                "price_currency", "release_month", "copyright"):
        if extracted.get(key):
            diff[key] = {"db": None, "collected": extracted[key]}
    return diff


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--adapter", required=True, choices=sorted(ADAPTERS))
    ap.add_argument("--url", action="append", default=[])
    ap.add_argument("--uid", type=int, default=None, help="--url 1건일 때 기존 DB uid")
    ap.add_argument("--input", default=None, help='{"uid":..,"url":..} JSONL')
    ap.add_argument("--out", default=str(ROOT / "data" / "enrichment_candidates.jsonl"))
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    pairs = [{"uid": args.uid, "url": u} for u in args.url]
    if args.input:
        pairs += [json.loads(l) for l in Path(args.input).read_text(encoding="utf-8").splitlines() if l.strip()]
    if not pairs:
        sys.exit("--url 또는 --input이 필요합니다")

    config = load_json(ROOT / "config" / "collectors.json", {})
    cfg = config.get("adapters", {}).get(args.adapter, {})
    items = {it["uid"]: it for it in load_json(ROOT / "data" / "items.json", [])}
    adapter = ADAPTERS[args.adapter]
    client = HttpClient(config["user_agent"],
                        min_interval=cfg.get("min_interval_sec", 3))
    max_images = config.get("max_images_per_candidate", 6)
    added = failed = 0
    for pair in pairs:
        url = pair["url"]
        try:
            page, final_url = client.get(url, cache_ttl_sec=7 * 24 * 3600)
            parsed = adapter.parse(final_url, page)
        except BlockedError as e:
            print(f"BLOCKED {url}: {e}", file=sys.stderr)
            failed += 1
            break
        except Exception as e:
            print(f"FETCH_FAIL {url}: {type(e).__name__} {e}", file=sys.stderr)
            failed += 1
            continue
        uid = pair.get("uid")
        item = items.get(uid) if uid else None
        attribution = adapter.attribution
        if (parsed.get("extracted") or {}).get("copyright"):
            attribution = f"{attribution} / {parsed['extracted']['copyright']}"
        record = {
            "status": "pending_review",
            "uid": uid,
            "adapter": args.adapter,
            "source_url": final_url,
            "fetched_at": now_iso(),
            "fields": parsed.get("fields", {}),
            "extracted": parsed.get("extracted", {}),
            "images": [{"source_url": u, "source_type": "official_page",
                        "rights_status": "unknown", "page_url": final_url,
                        "attribution": attribution}
                       for u in list(dict.fromkeys(parsed.get("image_urls", [])))[:max_images]],
            "diff": diff_against(parsed.get("fields", {}), parsed.get("extracted", {}), item) if item else {},
            "extraction_warnings": parsed.get("warnings", []),
        }
        if len(record["images"]) < 3:
            record["extraction_warnings"].append(
                f"공식 사진 URL {len(record['images'])}장만 추출됨(목표 3장)")
        print(json.dumps(record, ensure_ascii=False))
        if not args.dry_run:
            with open(args.out, "a", encoding="utf-8") as f:
                f.write(json.dumps(record, ensure_ascii=False) + "\n")
        added += 1
    print(json.dumps({"summary": {"adapter": args.adapter, "added": added,
                                   "failed": failed, "requests": client.requests,
                                   "cache_hits": client.cache_hits,
                                   "published": 0}}, ensure_ascii=False), file=sys.stderr)


if __name__ == "__main__":
    main()
