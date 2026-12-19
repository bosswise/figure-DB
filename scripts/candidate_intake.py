#!/usr/bin/env python3
"""자동 등록 후보 인테이크 프로토타입 (Phase 1: 스크래핑 구현 없음).

제품 링크/수동 입력 -> 후보 레코드 -> 중복 검사 -> uid/파일명 자동 부여
-> 검수 대기열(candidates.jsonl)에 pending_review 로 적재.

소스 어댑터는 SourceAdapter 프로토콜을 구현해 도메인별로 붙인다.
공식 페이지 어댑터가 붙기 전까지 링크만 넣으면 추출 경고가 남고,
필드는 검수 단계에서 채운다. 이미지는 내려받지 않고 URL/출처만 기록한다.

예:
  python3 scripts/candidate_intake.py --url https://example.com/product/1 \
      --manufacturer GOODSMILE컴퍼니 --series 보컬로이드 --character "넨도로이드 하츠네 미쿠" \
      --image-url https://example.com/a.jpg --dry-run
"""
import argparse, difflib, hashlib, json, re, sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Protocol

ROOT = Path(__file__).resolve().parent.parent

class SourceAdapter(Protocol):
    name: str
    def matches(self, url: str) -> bool: ...
    def fetch(self, url: str) -> dict:
        """{'fields': {...}, 'images': [...], 'warnings': [...]} 반환.
        Phase 2에서 제조사 공식 페이지 어댑터부터 구현한다."""
        ...

class ManualAdapter:
    """링크 추출 없이 입력된 필드만으로 후보를 만드는 폴백 어댑터."""
    name = "manual"
    def matches(self, url): return True
    def fetch(self, url):
        return {"fields": {}, "images": [],
                "warnings": ["자동 추출 어댑터가 아직 없어 필드를 검수 단계에서 채워야 합니다."] if url else []}

ADAPTERS: list = [ManualAdapter()]  # Phase 2: 공식 제조사 어댑터를 앞에 추가

sys.path.insert(0, str(ROOT))
from build import adult_reason  # 성인 분류 규칙 공유 (docs/adult_policy.md)

def norm_key(s):
    return re.sub(r"[\s\-_·./()]+", "", str(s or "")).casefold()

def slugify(s):
    s = re.sub(r"[^\w가-힣]+", "_", str(s or "").strip().lower(), flags=re.UNICODE)
    return re.sub(r"_+", "_", s).strip("_")

def proposed_filenames(fields, count, existing):
    base = slugify("_".join(x for x in [fields.get("manufacturer"), fields.get("series"),
                                        fields.get("character")] if x)) or "figure"
    names = []
    for i in range(count):
        name = base if i == 0 else f"{base}_{i+1}"
        if name + ".jpg" in existing:
            name = f"{name}_new"
        names.append(name)
    return names

def dedupe(fields, items):
    key = tuple(norm_key(fields.get(f)) for f in ["manufacturer", "series", "character", "scale"])
    matched, similar = [], []
    name = str(fields.get("character") or "")
    for it in items:
        it_key = tuple(norm_key(it.get(f)) for f in ["manufacturer", "series", "character", "scale"])
        if all(key) and key == it_key:
            matched.append(it["uid"])
        elif name:
            ratio = difflib.SequenceMatcher(None, norm_key(name), norm_key(it["character"])).ratio()
            if ratio >= 0.85:
                similar.append({"uid": it["uid"], "character": it["character"],
                                "similarity": round(ratio, 3)})
    similar.sort(key=lambda x: -x["similarity"])
    verdict = "duplicate" if matched else ("possible_duplicate" if similar else "new")
    return {"verdict": verdict, "matched_uids": matched, "similar": similar[:5]}

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default="")
    ap.add_argument("--manufacturer"); ap.add_argument("--series")
    ap.add_argument("--character"); ap.add_argument("--scale")
    ap.add_argument("--original-price", type=int); ap.add_argument("--position")
    ap.add_argument("--category"); ap.add_argument("--release-date")
    ap.add_argument("--english-name"); ap.add_argument("--search-keyword")
    ap.add_argument("--image-url", action="append", default=[])
    ap.add_argument("--image-source-type", default="unknown",
                    choices=["press", "official_page", "shop", "user_submitted", "unknown"])
    ap.add_argument("--warning", action="append", default=[],
                    help="검수자가 확인할 항목 (한국어 변환, 가격 통화 등)")
    ap.add_argument("--staging", default=str(ROOT / "data" / "candidates.jsonl"))
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    items = json.loads((ROOT / "data" / "items.json").read_text(encoding="utf-8"))
    adapter = next(a for a in ADAPTERS if a.matches(args.url))
    extracted = adapter.fetch(args.url)
    fields = {
        "manufacturer": args.manufacturer, "series": args.series,
        "character": args.character, "scale": args.scale,
        "original_price": args.original_price, "limited": None,
        "position": args.position, "category": args.category,
        "real_name": None, "release_date": args.release_date,
        "search_keyword": args.search_keyword, "english_name": args.english_name,
        "memo": None,
    }
    for k, v in extracted["fields"].items():
        if fields.get(k) is None: fields[k] = v
    image_urls = args.image_url or [im["source_url"] for im in extracted["images"]]
    existing = {img for it in items for img in it["images"]}
    filenames = proposed_filenames(fields, len(image_urls), existing)
    now = datetime.now(timezone.utc).isoformat()
    candidate = {
        "candidate_id": hashlib.sha256((args.url + json.dumps(fields, ensure_ascii=False, sort_keys=True)).encode()).hexdigest()[:16],
        "status": "pending_review",
        "source": {"type": "product_link" if args.url else "manual",
                   "adapter": adapter.name, "url": args.url, "fetched_at": now},
        "fields": fields,
        "images": [{"source_url": u, "source_type": args.image_source_type,
                    "rights_status": "unknown", "proposed_filename": fn}
                   for u, fn in zip(image_urls, filenames)],
        "dedupe": dedupe(fields, items),
        # 대기열에 이미 있는 후보 수만큼 밀어 예상 uid 충돌을 피한다.
        # 실제 uid는 승인 시점에 순차 부여한다.
        # 삭제된 uid는 재사용하지 않으므로 삭제 등록부까지 포함해 최대값을 잡는다.
        "proposed_uid": max([it["uid"] for it in items] + [int(it["uid"]) for it in
            json.loads((ROOT / "data" / "deleted_uids.json").read_text(encoding="utf-8")).get("items", [])
            ] if (ROOT / "data" / "deleted_uids.json").exists() else [it["uid"] for it in items]) + 1 + (
            sum(1 for _ in open(args.staging, encoding="utf-8"))
            if Path(args.staging).exists() and not args.dry_run else 0),
         "extraction_warnings": extracted["warnings"] + args.warning + (
            [f"성인 항목으로 자동 분류됨: {adult_reason(fields)} "
             "(docs/adult_policy.md 이중 보호 적용, 검수 시 확인)"]
            if adult_reason(fields) else []),
        "review": {"reviewed_at": None, "decision": None, "note": None},
        "created_at": now,
    }
    print(json.dumps(candidate, ensure_ascii=False, indent=1))
    if not args.dry_run:
        with open(args.staging, "a", encoding="utf-8") as f:
            f.write(json.dumps(candidate, ensure_ascii=False) + "\n")
        print(f"검수 대기열에 적재: {args.staging}", file=sys.stderr)

if __name__ == "__main__":
    main()
