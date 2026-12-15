#!/usr/bin/env python3
"""제조사 공식 페이지 감시 -> 검수 대기열 후보 수집 (자동 게시 없음).

예:
  python3 scripts/collect_candidates.py --adapter all --dry-run
  python3 scripts/collect_candidates.py --adapter goodsmile --limit 5
  python3 scripts/collect_candidates.py --adapter apex,alter

흐름: config/collectors.json의 watch_urls 감시 -> 새 제품 URL만 제품 페이지
수집(robots/간격/캐시 준수) -> 정규화 -> 기존 2,750점 중복 검사 ->
data/candidates.jsonl 에 pending_review 적재 + data/collector_state.json 에
본 URL 기록(같은 제품을 매시간 다시 받지 않기 위함).
"""
import argparse, json, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
from collectors.base import BlockedError, HttpClient, build_candidate, now_iso  # noqa: E402
from collectors.manufacturers import ADAPTERS  # noqa: E402


def load_json(path, default):
    return json.loads(Path(path).read_text(encoding="utf-8")) if Path(path).exists() else default


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--adapter", default="all", help="all 또는 쉼표 구분 (goodsmile,apex,alter,medicos,furyu)")
    ap.add_argument("--limit", type=int, default=None, help="어댑터별 이번 실행 최대 신규 후보 수")
    ap.add_argument("--staging", default=str(ROOT / "data" / "candidates.jsonl"))
    ap.add_argument("--state", default=str(ROOT / "data" / "collector_state.json"))
    ap.add_argument("--dry-run", action="store_true", help="대기열/상태에 쓰지 않고 후보만 출력")
    ap.add_argument("--force", action="store_true", help="이미 본 URL도 다시 수집(대기열 중복은 candidate_id로 방지)")
    ap.add_argument("--no-cache", action="store_true")
    args = ap.parse_args()

    config = load_json(ROOT / "config" / "collectors.json", {})
    items = load_json(ROOT / "data" / "items.json", [])
    state = load_json(args.state, {})
    staging = Path(args.staging)
    existing_ids = set()
    if staging.exists():
        for line in staging.read_text(encoding="utf-8").splitlines():
            if line.strip():
                existing_ids.add(json.loads(line).get("candidate_id"))

    names = list(ADAPTERS) if args.adapter == "all" else [n.strip() for n in args.adapter.split(",")]
    summary = {}
    for name in names:
        cfg = config.get("adapters", {}).get(name, {})
        if name not in ADAPTERS:
            summary[name] = {"error": f"어댑터 없음 (상태: {cfg.get('status', 'unknown')})"}
            continue
        if not cfg.get("enabled", False):
            summary[name] = {"skipped": f"disabled: {cfg.get('status')}"}
            continue
        adapter = ADAPTERS[name]
        client = HttpClient(config["user_agent"],
                            min_interval=cfg.get("min_interval_sec",
                                                 config.get("default_min_interval_sec", 3)),
                            use_cache=not args.no_cache)
        limit = args.limit or cfg.get("max_items_per_run", 6)
        seen = state.setdefault(name, {})
        added = skipped_seen = skipped_existing = failed = 0
        verdicts = {}
        try:
            discovered = adapter.discover(client, cfg)
        except BlockedError as e:
            summary[name] = {"blocked": str(e), "requests": client.requests}
            continue
        except Exception as e:
            summary[name] = {"error": f"discover {type(e).__name__}: {e}", "requests": client.requests}
            continue
        for url in discovered:
            if added >= limit:
                break
            if url in seen and not args.force:
                skipped_seen += 1
                continue
            try:
                page, final_url = client.get(url, cache_ttl_sec=7 * 24 * 3600)
                parsed = adapter.parse(final_url, page)
            except BlockedError as e:
                print(f"BLOCKED {name} {url}: {e}", file=sys.stderr)
                failed += 1
                break
            except Exception as e:
                print(f"FETCH_FAIL {name} {url}: {type(e).__name__} {e}", file=sys.stderr)
                failed += 1
                continue
            candidate = build_candidate(adapter, final_url, parsed, items,
                                        max_images=config.get("max_images_per_candidate", 6))
            if candidate["candidate_id"] in existing_ids:
                skipped_existing += 1
                seen[url] = {"candidate_id": candidate["candidate_id"],
                             "first_seen_at": seen.get(url, {}).get("first_seen_at", now_iso()),
                             "verdict": candidate["dedupe"]["verdict"]}
                continue
            print(json.dumps(candidate, ensure_ascii=False))
            verdicts[candidate["dedupe"]["verdict"]] = verdicts.get(candidate["dedupe"]["verdict"], 0) + 1
            if not args.dry_run:
                with open(staging, "a", encoding="utf-8") as f:
                    f.write(json.dumps(candidate, ensure_ascii=False) + "\n")
                existing_ids.add(candidate["candidate_id"])
                seen[url] = {"candidate_id": candidate["candidate_id"],
                             "first_seen_at": now_iso(),
                             "verdict": candidate["dedupe"]["verdict"]}
            added += 1
        summary[name] = {"discovered": len(discovered), "added": added,
                         "skipped_seen": skipped_seen, "skipped_existing": skipped_existing,
                         "fetch_failed": failed, "verdicts": verdicts,
                         "requests": client.requests, "cache_hits": client.cache_hits,
                         "published": 0}
    if not args.dry_run:
        Path(args.state).write_text(json.dumps(state, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({"summary": summary}, ensure_ascii=False), file=sys.stderr)


if __name__ == "__main__":
    main()
