#!/usr/bin/env python3
"""preview6.html 생성: 4차 배치(이름 매칭) 대표 항목 + 누적 현황 + 남은 구간."""
import collections, json, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
from make_preview5 import TEMPLATE  # noqa: E402


def load_jsonl(name):
    p = ROOT / "data" / name
    return [json.loads(l) for l in p.read_text(encoding="utf-8").splitlines() if l.strip()] if p.exists() else []


def main():
    batch4 = load_jsonl("enrichment_batch4.jsonl")
    summary = json.loads((ROOT / "data" / "enrichment_batch4_summary.json").read_text(encoding="utf-8")) \
        if (ROOT / "data" / "enrichment_batch4_summary.json").exists() else {}
    prev = sum(len(load_jsonl(f"enrichment_batch{b}.jsonl")) for b in (1, 2, 3))
    items = json.loads((ROOT / "data" / "items.json").read_text(encoding="utf-8"))
    corrections = load_jsonl("enrichment_release_corrections.jsonl")
    review = load_jsonl("enrichment_review_list.jsonl")

    # 대표 24건: 라인/포지션별로 고르게, 사진 3장 이상 우선
    pool = [r for r in batch4 if len(r["images"]) >= 3] or batch4
    by_line = collections.defaultdict(list)
    for r in sorted(pool, key=lambda r: r["uid"]):
        by_line[r["db_snapshot"].get("position") or r["line"]].append(r)
    reps, idx = [], 0
    while len(reps) < 24 and any(idx < len(v) for v in by_line.values()):
        for line in sorted(by_line):
            if idx < len(by_line[line]) and len(reps) < 24:
                reps.append(by_line[line][idx])
        idx += 1
    cards = []
    for r in reps:
        ex, db = r["extracted"], r["db_snapshot"]
        cards.append({
            "uid": r["uid"], "line": db.get("position") or r["line"],
            "number": r.get("number") or "번호 없음",
            "name": db.get("character"), "english": db.get("english_name"),
            "series": ex.get("series_official") or db.get("series"),
            "manufacturer": ex.get("manufacturer_official") or db.get("manufacturer"),
            "price": ex.get("price"),
            "release": ex.get("original_release_month") or ex.get("release_month"),
            "db_release": db.get("release_date"), "height": ex.get("height_mm"),
            "material": ex.get("material"), "sculptor": ex.get("sculptor"),
            "spec": ex.get("specifications"), "jan": ex.get("jan"),
            "images": [i["source_url"] for i in r["images"][:6]],
            "credit": r["images"][0]["attribution"] if r["images"] else "",
            "source": r["source_url"], "flags": r["flags"],
        })
    verdicts = summary.get("verdicts") or {}
    stats = {
        "total": len(items), "prev": prev, "batch3": len(batch4),
        "cumulative": prev + len(batch4),
        "corrections": len(corrections), "review": len(review),
        "remaining_outside": verdicts.get("review", 0) + verdicts.get("no_candidate", 0),
        "index_total": summary.get("pool_entries"),
        "index_with_number": summary.get("unnumbered"),
    }
    data = json.dumps({"cards": cards, "stats": stats}, ensure_ascii=False)
    html = TEMPLATE.replace("__DATA__", data)
    replacements = [
        ("도감 보강 3차 배치 미리보기", "도감 보강 4차 배치 미리보기"),
        ("넨도로이드 2373번 이후 신작 구간 도감 보강 대표 항목과 누적 현황",
         "번호 없는 항목 이름 매칭 도감 보강 대표 항목과 누적 현황"),
        ("Enrichment Batch 3", "Enrichment Batch 4"),
        ("도감 보강 3차 배치 · 넨도로이드 2373번 이후 신작 구간",
         "도감 보강 4차 배치 · 번호 없는 항목 이름+시리즈 매칭"),
        ("goodsmile.com 공식 스토어 인덱스를 새로 구축해 신작 구간을 번호로 매칭했습니다.",
         "스케일·기타 카테고리까지 공식 인덱스를 확장해 번호 없는 항목을 이름과 시리즈로 매칭했습니다. 확신이 낮은 항목은 스테이징하지 않고 검수 목록으로 분리했습니다."),
        ("1·2차 보강 완료", "1~3차 보강 완료"),
        ("3차 배치 보강", "4차 배치 보강"),
        ("3차 배치 대표 항목", "4차 배치 대표 항목"),
        ("번호 구간에 고르게 선별", "포지션별로 고르게 선별"),
        ("이름·시리즈·번호로 검색 (예: 미쿠, 2400, figma)",
         "이름·시리즈로 검색 (예: 미쿠, 니케, Scale)"),
        ("`공식 인덱스 ${fmt(S.index_total)}건 (번호 보유 ${fmt(S.index_with_number)})`",
         "`공식 인덱스 풀 ${fmt(S.index_total)}건 · 번호 없는 항목 ${fmt(S.index_with_number)}건 판정`"),
        ("['구작 누락 · figma SP/EX', S.remaining_outside, '아카이브와 신 사이트 인덱스 양쪽에서 번호 매칭이 안 된 항목입니다. 이름 매칭과 수동 검수로 처리합니다.']",
         "['이름 매칭 검수·미매칭', S.remaining_outside, '후보가 여럿이거나 유사도가 낮아 자동 확정하지 않은 항목입니다. 후보 정보와 함께 검수 목록에 분리했습니다.']"),
        ("['번호 없는 항목','1,365','넨도로이드 972점과 스케일 315점 등입니다. 스케일·기타 카테고리 인덱스를 추가한 뒤 이름+시리즈로 매칭합니다.']",
         "['타 제조사·롱테일','—','TAITO·Hobby-sakura 등 공식 인덱스가 없는 제조사는 제조사별 목록 확보 후 이어서 처리합니다.']"),
    ]
    for old, new in replacements:
        html = html.replace(old, new)
    out = ROOT / "preview6.html"
    out.write_text(html, encoding="utf-8")
    print(json.dumps({"preview": str(out), "bytes": out.stat().st_size,
                      "cards": len(cards), "stats": stats}, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
