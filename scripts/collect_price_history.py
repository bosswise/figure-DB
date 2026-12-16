#!/usr/bin/env python3
"""가격 이력 스냅샷 수집.

매일 자동 작업이 실행해 data/price_history.jsonl 에 가격 포인트를 쌓는다.
없는 과거를 지어내지 않는다: 실제로 관측한 날짜·가격만 기록한다.

기록 규칙:
- kind=record : 시트 기록가(original_price) 관측값. 출처 source에 명시.
- kind=market : 쇼핑몰/중고 시세 관측값. --market-input JSONL로만 들어온다.
  각 줄 {uid, date, price, source} 필수, source 없는 값은 버린다.
- 같은 uid·kind에서 가격이 이전 포인트와 같으면 새 줄을 만들지 않는다
  (그래프는 마지막 값을 이어 그린다). 파일이 매일 2,772줄씩 불지 않게 하기 위함.
- 같은 uid·date·kind·source 중복은 한 번만 기록한다.

사용법:
  python3 scripts/collect_price_history.py                 # items.json 기준 오늘 스냅샷
  python3 scripts/collect_price_history.py --date 2026-12-16 --source sheet_snapshot
  python3 scripts/collect_price_history.py --market-input data/market_prices_input.jsonl
"""
import argparse, json, sys
from datetime import datetime, timezone, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HISTORY = ROOT / "data" / "price_history.jsonl"


def load_history(path):
    rows = []
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line:
                rows.append(json.loads(line))
    return rows


def append_points(history_path, points):
    """points 중 실제로 새 정보인 것만 append하고 (추가, 건너뜀) 반환."""
    existing = load_history(history_path)
    seen = {(r["uid"], r["date"], r["kind"], r.get("source", "")) for r in existing}
    last_price = {}
    for r in sorted(existing, key=lambda x: (x["date"], x["uid"])):
        last_price[(r["uid"], r["kind"])] = r["price"]
    added, skipped = [], 0
    for p in sorted(points, key=lambda x: (x["date"], x["uid"])):
        key = (p["uid"], p["date"], p["kind"], p.get("source", ""))
        if key in seen or last_price.get((p["uid"], p["kind"])) == p["price"]:
            skipped += 1
            continue
        seen.add(key)
        last_price[(p["uid"], p["kind"])] = p["price"]
        added.append(p)
    if added:
        with history_path.open("a", encoding="utf-8") as f:
            for p in added:
                f.write(json.dumps(p, ensure_ascii=False, sort_keys=True) + "\n")
    return added, skipped


def record_points(items_path, date_str, source):
    items = json.loads(Path(items_path).read_text(encoding="utf-8"))
    return [{"uid": it["uid"], "date": date_str, "price": it["original_price"],
             "kind": "record", "source": source}
            for it in items if it.get("original_price")]


def market_points(path):
    points, rejected = [], 0
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        r = json.loads(line)
        if not (r.get("uid") and r.get("date") and r.get("price") and r.get("source")):
            rejected += 1
            continue
        points.append({"uid": int(r["uid"]), "date": str(r["date"])[:10],
                       "price": int(r["price"]), "kind": "market",
                       "source": str(r["source"])})
    return points, rejected


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--items", default=str(ROOT / "data" / "items.json"))
    ap.add_argument("--history", default=str(HISTORY))
    ap.add_argument("--date", default="")
    ap.add_argument("--source", default="sheet_snapshot")
    ap.add_argument("--market-input", default="")
    ap.add_argument("--skip-record", action="store_true")
    args = ap.parse_args()
    today = args.date or datetime.now(timezone(timedelta(hours=9))).date().isoformat()
    points = []
    if not args.skip_record:
        points += record_points(args.items, today, args.source)
    rejected = 0
    if args.market_input:
        mp, rejected = market_points(args.market_input)
        points += mp
    added, skipped = append_points(Path(args.history), points)
    print(json.dumps({"date": today, "added": len(added), "skipped_unchanged_or_dup": skipped,
                      "rejected_no_source": rejected,
                      "total_points": len(load_history(Path(args.history)))},
                     ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
