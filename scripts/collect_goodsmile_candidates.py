#!/usr/bin/env python3
"""굿스마일 공식 제품 페이지 -> 검수 대기열 후보 수집 (자동 게시 없음).

config/goodsmile_watch.json 의 공식 제품 URL만 읽어 제원 후보를 추출하고,
기존 DB(data/items.json)와 이미 대기열에 있는 후보와 중복 검사한 뒤
data/candidates.jsonl 에 status=pending_review 로만 적재한다.
공식 사진은 내려받지 않고 URL과 출처만 기록한다.
"""
import argparse, hashlib, html, json, re, sys, urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))
from candidate_intake import dedupe  # noqa: E402

def fetch(url):
    req = urllib.request.Request(url, headers={"User-Agent": "figure-museum-candidate-collector/0.1"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read().decode("utf-8", "ignore")

def parse(url, page):
    og = dict(re.findall(r'<meta[^>]+property="(og:[^"]+)"[^>]+content="([^"]*)"', page))
    og = {k: html.unescape(v) for k, v in og.items()}
    text = re.sub(r"<script.*?</script>|<style.*?</style>", " ", page, flags=re.S)
    lines = [l.strip() for l in html.unescape(re.sub(r"<[^>]+>", "\n", text)).splitlines() if l.strip()]
    def after(label):
        for i, l in enumerate(lines):
            if l == label and i + 1 < len(lines):
                return lines[i + 1]
        return None
    title = (og.get("og:title") or "").split("｜")[0].strip()
    spec = after("Specifications") or ""
    height = re.search(r"Approximately\s+(\d+)\s*mm", spec)
    price = next((l for l in lines if re.fullmatch(r"[￥¥][\d,]+", l)), None)
    number = None
    for i, l in enumerate(lines):
        if l == title and i + 1 < len(lines) and re.fullmatch(r"\d{3,4}", lines[i + 1]):
            number = lines[i + 1]
            break
    return {
        "english_name": (f"Nendoroid {number} " + title.replace("Nendoroid ", "", 1)) if number and title.startswith("Nendoroid ") else title,
        "series_official": after("Series"),
        "specifications": spec or None,
        "scale_mm": height.group(1) if height else None,
        "price_jpy": int(price.replace("￥", "").replace("¥", "").replace(",", "")) if price else None,
        "og_image": og.get("og:image"),
        "description": og.get("og:description"),
    }

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--watch", default=str(ROOT / "config" / "goodsmile_watch.json"))
    ap.add_argument("--staging", default=str(ROOT / "data" / "candidates.jsonl"))
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    watch = json.loads(Path(args.watch).read_text(encoding="utf-8"))
    items = json.loads((ROOT / "data" / "items.json").read_text(encoding="utf-8"))
    staging = Path(args.staging)
    existing_ids = set()
    if staging.exists():
        for line in staging.read_text(encoding="utf-8").splitlines():
            if line.strip():
                existing_ids.add(json.loads(line).get("candidate_id"))
    added = skipped = failed = 0
    for url in watch.get("product_urls", []):
        try:
            info = parse(url, fetch(url))
        except Exception as e:  # 수집 실패는 후보를 만들지 않고 보고만 한다
            print(f"FETCH_FAIL {url}: {type(e).__name__} {e}", file=sys.stderr)
            failed += 1
            continue
        fields = {
            "manufacturer": "GOODSMILE", "series": None, "character": None,
            "scale": info["scale_mm"], "original_price": None, "limited": None,
            "position": "Nendoroid" if "Nendoroid" in (info["english_name"] or "") else None,
            "category": None, "real_name": None, "release_date": None,
            "search_keyword": info["english_name"], "english_name": info["english_name"],
            "memo": info["specifications"],
        }
        candidate_id = hashlib.sha256((url + (info["english_name"] or "")).encode()).hexdigest()[:16]
        if candidate_id in existing_ids:
            skipped += 1
            continue
        warnings = [
            f"한국어 제품명/시리즈 변환 검수 필요: 공식 Series={info['series_official']}",
            "이미지 출처 정책 확인 전에는 공식 사진을 게시하지 않음 (URL만 기록)",
        ]
        if info["price_jpy"]:
            warnings.append(f"가격 검수 필요: 공식가 {info['price_jpy']:,} JPY. DB 기록가는 원화 기준이라 환산/국내가 확인 전에는 비워 둠")
        warnings.append("발매일 검수 필요: 공식 페이지에서 확정 발매일을 확인해 채울 것")
        candidate = {
            "candidate_id": candidate_id, "status": "pending_review",
            "source": {"type": "official_product_page", "adapter": "goodsmile_official",
                       "url": url, "fetched_at": datetime.now(timezone.utc).isoformat()},
            "fields": fields,
            "images": ([{"source_url": info["og_image"], "source_type": "official_page",
                         "rights_status": "unknown", "proposed_filename": None}]
                       if info["og_image"] else []),
            "dedupe": dedupe({**fields, "character": info["english_name"]}, items),
            "proposed_uid": None,  # 승인 시점에 부여
            "extraction_warnings": warnings,
            "review": {"reviewed_at": None, "decision": None, "note": None},
            "created_at": datetime.now(timezone.utc).isoformat(),
        }
        print(json.dumps(candidate, ensure_ascii=False))
        if not args.dry_run:
            with open(staging, "a", encoding="utf-8") as f:
                f.write(json.dumps(candidate, ensure_ascii=False) + "\n")
            existing_ids.add(candidate_id)
        added += 1
    print(json.dumps({"added": added, "skipped_existing": skipped, "fetch_failed": failed,
                      "published": 0}, ensure_ascii=False), file=sys.stderr)

if __name__ == "__main__":
    main()
