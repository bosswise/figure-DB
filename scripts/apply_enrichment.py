#!/usr/bin/env python3
"""도감 보강 반영 파이프라인 (드라이런 전용).

검수 결정 JSON(review.html 내보내기)을 입력받아 스테이징 2,388건을
확정/반려/보류/미결정으로 나누고, 발매일 교정 일괄 승인 규칙
(플레이스홀더 교정·빈칸 채움)의 시트 셀 변경 목록을 파일로 출력한다.

실제 시트 쓰기는 이 스크립트에 구현돼 있지 않다. 반영은 별도 승인 후
별도 단계에서 수행한다.

사용법:
  python3 scripts/apply_enrichment.py                      # 결정 파일 없이 드라이런
  python3 scripts/apply_enrichment.py --decisions review-decisions.json
  python3 scripts/apply_enrichment.py --simulate-auto      # 검수 목록 밖 스테이징을
                                                           # 자동 확정으로 가정한 시뮬레이션
출력 (data/):
  enrichment_approved.json          검수 확정분 (빌드가 읽는 파일; 결정이 있을 때만 갱신)
  enrichment_approved.simulated.json  시뮬레이션 확정분 (게시 대상 아님)
  enrichment_rejected.jsonl         반려분
  release_corrections_dryrun.jsonl  발매일 셀 변경 목록 (행·열·기존값·새값)
  release_corrections_dryrun.csv    같은 목록 CSV
  enrichment_apply_dryrun_summary.json  집계
"""
import argparse, csv, json, re, sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"

# 시트 구조: 1행 헤더, uid N은 (N+1)행. 발매일은 N열(헤더 'year', FIELDS[13]).
RELEASE_COL = "N"
BULK_KINDS = ("placeholder_correction", "fill_blank")  # 일괄 승인 규칙 대상
CONFLICT_KIND = "conflict_correction"                   # 건별 확인 대상, 일괄 제외


def load_jsonl(path):
    return [json.loads(l) for l in Path(path).read_text(encoding="utf-8").splitlines() if l.strip()]


def load_staging():
    """배치 1~5 스테이징. uid 중복 시 뒤 배치가 우선한다."""
    staged = {}
    for b in (1, 2, 3, 4, 5):
        for r in load_jsonl(DATA / f"enrichment_batch{b}.jsonl"):
            staged[r["uid"]] = r
    return staged


def approved_record(r, basis):
    """빌드(detail_page)가 소비하는 확정 레코드 형태."""
    ex = r.get("extracted") or {}
    imgs = [i for i in (r.get("images") or []) if i.get("source_url")]
    return {
        "uid": r["uid"],
        "approval_basis": basis,  # review_approved | auto_not_in_review(simulated)
        "line": r.get("line"), "number": r.get("number"),
        "source_url": r.get("source_url"),
        "official": {k: ex.get(k) for k in (
            "title", "series_official", "manufacturer_official", "category_official",
            "price", "price_currency", "price_raw", "release_month",
            "original_release_month", "rerelease_months", "specifications",
            "sculptor", "cooperation", "height_mm", "scale_ratio", "material",
            "copyright", "jan")},
        "images": [{"source_url": i["source_url"], "page_url": i.get("page_url"),
                    "attribution": i.get("attribution"),
                    "rights_status": i.get("rights_status", "unknown")} for i in imgs],
    }


def norm_date(s):
    s = str(s or "").strip()
    m = re.fullmatch(r"(\d{4})-(\d{1,2})(?:-(\d{1,2}))?", s)
    if not m:
        return s
    y, mo, d = m.groups()
    return f"{y}-{int(mo):02d}" + (f"-{int(d):02d}" if d else "")


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--decisions", help="review.html에서 내보낸 결정 JSON 경로")
    ap.add_argument("--simulate-auto", action="store_true",
                    help="검수 목록에 없는 스테이징을 자동 확정으로 가정해 시뮬레이션 파일 생성")
    ap.add_argument("--apply-sheet", action="store_true", help="(미구현) 실제 시트 반영")
    args = ap.parse_args()
    if args.apply_sheet:
        sys.exit("실제 시트 반영은 아직 구현/승인되지 않았습니다. 드라이런 결과로 먼저 승인받으세요.")

    staged = load_staging()
    review = {r["uid"]: r for r in load_jsonl(DATA / "enrichment_review_list.jsonl")}
    corrections = load_jsonl(DATA / "enrichment_release_corrections.jsonl")
    items = {it["uid"]: it for it in json.loads((DATA / "items.json").read_text(encoding="utf-8"))}

    decisions, corr_decisions = {}, {}
    if args.decisions:
        d = json.loads(Path(args.decisions).read_text(encoding="utf-8"))
        decisions = {int(k): v.get("decision") for k, v in (d.get("items") or {}).items()}
        corr_decisions = d.get("corrections") or {}

    # --- 1. 스테이징 확정/반려/보류/미결정 분류 ---
    buckets = Counter()
    approved, rejected, problems = {}, [], []
    for uid, r in sorted(staged.items()):
        dec = decisions.get(uid)
        if dec == "approve":
            approved[uid] = approved_record(r, "review_approved"); buckets["approved"] += 1
        elif dec == "reject":
            rejected.append({"uid": uid, "source_url": r.get("source_url")}); buckets["rejected"] += 1
        elif dec == "hold":
            buckets["hold"] += 1
        elif uid in review:
            buckets["undecided_in_review"] += 1
        else:
            buckets["auto_candidate_not_in_review"] += 1
    # 스테이징이 없는 검수 항목(후보 모호 등)은 승인해도 반영할 데이터가 없다.
    for uid, dec in decisions.items():
        if dec == "approve" and uid not in staged:
            problems.append({"uid": uid, "problem": "approved_but_not_staged"})
    unstaged_review = [u for u in review if u not in staged]

    simulated = {}
    if args.simulate_auto:
        for uid, r in sorted(staged.items()):
            if decisions.get(uid) == "reject" or uid in review:
                continue
            simulated[uid] = approved_record(r, "auto_not_in_review")
        (DATA / "enrichment_approved.simulated.json").write_text(
            json.dumps(simulated, ensure_ascii=False), encoding="utf-8")

    if args.decisions:
        (DATA / "enrichment_approved.json").write_text(
            json.dumps(approved, ensure_ascii=False), encoding="utf-8")
        with open(DATA / "enrichment_rejected.jsonl", "w", encoding="utf-8") as f:
            for r in rejected:
                f.write(json.dumps(r, ensure_ascii=False) + "\n")

    # --- 2. 발매일 교정 일괄 규칙 드라이런 ---
    # 규칙: placeholder_correction + fill_blank만 일괄 채택. conflict는 건별 제외.
    # 결정 JSON에 규칙 반려가 있으면 그 규칙은 제외한다.
    changes, skipped = [], []
    for c in corrections:
        kind, basis = c["kind"], c.get("adoption_basis")
        if kind not in BULK_KINDS:
            skipped.append({"uid": c["uid"], "kind": kind, "reason": "conflict_requires_individual_review"})
            continue
        if corr_decisions.get(f"{kind}|{basis}") == "reject":
            skipped.append({"uid": c["uid"], "kind": kind, "reason": "rule_rejected_in_decisions"})
            continue
        uid = c["uid"]
        current = (items.get(uid) or {}).get("release_date", "")
        # 스테이징 시점 DB값과 현재 스냅샷이 다르면 안전하게 건너뛴다.
        if norm_date(current) != norm_date(c.get("db_release_date")):
            skipped.append({"uid": uid, "kind": kind, "reason": "current_value_changed_since_staging",
                            "staged_db_value": c.get("db_release_date"), "current_value": current})
            continue
        new = c["adopted_release_month"]
        if norm_date(current) == norm_date(new):
            skipped.append({"uid": uid, "kind": kind, "reason": "already_equal"})
            continue
        changes.append({
            "uid": uid, "character": c.get("character"),
            "sheet_row": uid + 1, "sheet_col": RELEASE_COL,
            "cell": f"{RELEASE_COL}{uid + 1}",
            "old_value": current, "new_value": new,
            "kind": kind, "adoption_basis": basis,
            "rerelease_months": c.get("rerelease_months") or [],
            "source_url": c.get("source_url"),
        })
    changes.sort(key=lambda x: x["uid"])
    with open(DATA / "release_corrections_dryrun.jsonl", "w", encoding="utf-8") as f:
        for ch in changes:
            f.write(json.dumps(ch, ensure_ascii=False) + "\n")
    with open(DATA / "release_corrections_dryrun.csv", "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["uid", "character", "cell", "old_value", "new_value",
                                          "kind", "adoption_basis", "source_url"])
        w.writeheader()
        for ch in changes:
            w.writerow({k: ch[k] for k in w.fieldnames})

    summary = {
        "mode": "dry_run_only_no_sheet_write",
        "decisions_file": args.decisions,
        "staging_total": len(staged),
        "review_total": len(review),
        "review_not_staged": len(unstaged_review),
        "classification": dict(buckets),
        "approved_written": len(approved) if args.decisions else 0,
        "simulated_auto_approved": len(simulated),
        "problems": problems,
        "release_corrections": {
            "candidates_total": len(corrections),
            "by_kind": dict(Counter(c["kind"] for c in corrections)),
            "bulk_rule_changes": len(changes),
            "bulk_by_kind": dict(Counter(ch["kind"] for ch in changes)),
            "bulk_by_basis": dict(Counter(ch["adoption_basis"] for ch in changes)),
            "skipped": len(skipped),
            "skipped_by_reason": dict(Counter(s["reason"] for s in skipped)),
            "sheet_column": RELEASE_COL,
            "new_value_format": "YYYY-MM (공식 발매월, 초판월 우선)",
        },
    }
    (DATA / "enrichment_apply_dryrun_summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
