#!/usr/bin/env python3
"""5차 배치 병합: batch5_gs + batch5_other → enrichment_batch5.jsonl,
발매일 교정 후보·검수 목록에 중복 없이 추가, 요약 생성."""
import collections
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"


def load_jsonl(name):
    p = DATA / name
    return [json.loads(l) for l in p.read_text(encoding="utf-8").splitlines() if l.strip()] if p.exists() else []


def append_jsonl(name, rows):
    with open(DATA / name, "a", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")


REVIEW_FLAGS = {"manufacturer_conflict", "photos_lt_3", "has_rerelease",
                "name_match_medium", "height_conflict", "page_number_mismatch",
                "multiple_candidates_height_resolved"}


def correction_row(r):
    diff = r.get("diff", {})
    cand = diff.get("release_correction_candidate")
    if cand and cand.get("kind") in ("placeholder_correction", "fill_blank", "conflict_correction"):
        return {"uid": r["uid"], "line": r.get("line"), "number": r.get("number"),
                "character": r["db_snapshot"].get("character"),
                "db_release_date": cand.get("db_release_date"),
                "adopted_release_month": cand.get("adopted_release_month"),
                "adoption_basis": cand.get("adoption_basis"),
                "latest_release_month": cand.get("latest_release_month"),
                "rerelease_months": cand.get("rerelease_months", []),
                "kind": cand["kind"], "source_url": r["source_url"],
                "status": "pending_bulk_approval"}
    rm = diff.get("release_month")
    if rm and rm.get("kind") in ("fill_blank", "placeholder_correction", "conflict_correction") and rm.get("collected"):
        ex = r.get("extracted", {})
        return {"uid": r["uid"], "line": r.get("line"), "number": r.get("number"),
                "character": r["db_snapshot"].get("character"),
                "db_release_date": rm.get("db"),
                "adopted_release_month": rm["collected"],
                "adoption_basis": "official_original_month" if ex.get("original_release_month") == rm["collected"]
                else "official_release_month",
                "latest_release_month": ex.get("release_month"),
                "rerelease_months": ex.get("rerelease_months", []),
                "kind": rm["kind"], "source_url": r["source_url"],
                "status": "pending_bulk_approval"}
    return None


def main():
    gs = load_jsonl("enrichment_batch5_gs.jsonl")
    other = load_jsonl("enrichment_batch5_other.jsonl")
    batch5 = sorted(gs + other, key=lambda r: r["uid"])
    assert len({r["uid"] for r in batch5}) == len(batch5), "batch5 uid 중복"
    prev = []
    for b in (1, 2, 3, 4):
        prev += load_jsonl(f"enrichment_batch{b}.jsonl")
    assert not ({r["uid"] for r in batch5} & {r["uid"] for r in prev}), "기존 배치와 uid 중복"
    with open(DATA / "enrichment_batch5.jsonl", "w", encoding="utf-8") as f:
        for r in batch5:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")

    items = json.loads((DATA / "items.json").read_text(encoding="utf-8"))
    staged_uids = {r["uid"] for r in prev + batch5}
    remaining = [i for i in items if i["uid"] not in staged_uids]

    # 발매일 교정 후보 추가 (uid 중복 제외)
    existing_corr = load_jsonl("enrichment_release_corrections.jsonl")
    corr_uids = {c["uid"] for c in existing_corr}
    new_corr = [c for r in batch5 if (c := correction_row(r)) and c["uid"] not in corr_uids]
    append_jsonl("enrichment_release_corrections.jsonl", new_corr)

    # 검수 목록 추가 (uid 중복 제외)
    existing_rev = load_jsonl("enrichment_review_list.jsonl")
    rev_uids = {r["uid"] for r in existing_rev}
    new_rev = []
    for r in batch5:
        flags = [f for f in r.get("flags", []) if f in REVIEW_FLAGS]
        if flags and r["uid"] not in rev_uids:
            new_rev.append({
                "uid": r["uid"], "line": r.get("line"), "number": r.get("number"),
                "character": r["db_snapshot"].get("character"),
                "english_name": r["db_snapshot"].get("english_name"),
                "confidence": r["match"].get("confidence"),
                "review_flags": flags, "all_flags": r.get("flags", []),
                "diff": {k: v for k, v in r.get("diff", {}).items()
                         if k in ("manufacturer", "height_mm", "release_month")},
                "photos": len(r.get("images", [])), "source_url": r["source_url"],
                "status": "pending_review"})
            rev_uids.add(r["uid"])
    unstaged_review = 0
    for name in ("enrichment_batch5_gs_matching.json", "enrichment_batch5_other_matching.json"):
        m = json.loads((DATA / name).read_text(encoding="utf-8"))
        for d in m.get("decisions", []):
            if d.get("verdict") == "review" and d["uid"] not in rev_uids and d["uid"] not in staged_uids:
                cands = d.get("candidates", [])[:3]
                new_rev.append({
                    "uid": d["uid"], "line": None, "number": d.get("extracted_number"),
                    "character": d.get("character"), "english_name": d.get("english_name"),
                    "confidence": "low", "review_flags": ["ambiguous_candidates"],
                    "all_flags": ["ambiguous_candidates"], "diff": {}, "photos": 0,
                    "source_url": cands[0].get("url") if cands else None,
                    "candidates": cands, "status": "pending_review"})
                rev_uids.add(d["uid"])
                unstaged_review += 1
    append_jsonl("enrichment_review_list.jsonl", new_rev)

    summary = {
        "batch": "enrich_batch5_2026-12-15",
        "staged_gs": len(gs), "staged_other": len(other), "staged_total": len(batch5),
        "photos_ge_3": sum(1 for r in batch5 if len(r.get("images", [])) >= 3),
        "photos_lt_3": sum(1 for r in batch5 if len(r.get("images", [])) < 3),
        "confidence": dict(collections.Counter(r["match"].get("confidence") for r in batch5)),
        "cumulative_staged": len(staged_uids), "total": len(items),
        "cumulative_pct": round(len(staged_uids) / len(items) * 100, 1),
        "remaining": len(remaining),
        "remaining_by_manufacturer": collections.Counter(i["manufacturer"] for i in remaining).most_common(),
        "new_release_corrections": len(new_corr),
        "new_correction_kinds": dict(collections.Counter(c["kind"] for c in new_corr)),
        "total_release_corrections": len(existing_corr) + len(new_corr),
        "new_review_entries": len(new_rev), "new_unstaged_review": unstaged_review,
        "total_review": len(existing_rev) + len(new_rev),
    }
    (DATA / "enrichment_batch5_summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
