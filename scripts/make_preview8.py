#!/usr/bin/env python3
"""preview8.html 생성: 5차 배치 대표 항목 + 누적 현황 + 검수 UI 안내."""
import collections
import glob
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
from make_preview5 import TEMPLATE  # noqa: E402


def load_jsonl(path):
    p = Path(path)
    return [json.loads(l) for l in p.read_text(encoding="utf-8").splitlines() if l.strip()] if p.exists() else []


def main():
    batch5 = load_jsonl(ROOT / "data/enrichment_batch5.jsonl")
    prev_records = []
    for b in (1, 2, 3, 4):
        prev_records += load_jsonl(ROOT / f"data/enrichment_batch{b}.jsonl")
    items = json.loads((ROOT / "data/items.json").read_text(encoding="utf-8"))
    corrections = load_jsonl(ROOT / "data/enrichment_release_corrections.jsonl")
    review = load_jsonl(ROOT / "data/enrichment_review_list.jsonl")
    staged_uids = {r["uid"] for r in prev_records + batch5}
    remaining = [i for i in items if i["uid"] not in staged_uids]
    rem_mfr = collections.Counter(i["manufacturer"] for i in remaining)

    pool = [r for r in batch5 if len(r.get("images", [])) >= 3] or batch5
    by_mfr = collections.defaultdict(list)
    for r in sorted(pool, key=lambda r: r["uid"]):
        by_mfr[r["db_snapshot"].get("manufacturer") or "?"].append(r)
    reps, idx = [], 0
    while len(reps) < 24 and any(idx < len(v) for v in by_mfr.values()):
        for mfr in sorted(by_mfr, key=lambda m: -len(by_mfr[m])):
            if idx < len(by_mfr[mfr]) and len(reps) < 24:
                reps.append(by_mfr[mfr][idx])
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
            "credit": r["images"][0].get("attribution", "") if r["images"] else "",
            "source": r["source_url"], "flags": r["flags"],
        })
    stats = {
        "total": len(items), "prev": len(prev_records), "batch3": len(batch5),
        "cumulative": len(staged_uids),
        "corrections": len(corrections), "review": len(review),
        "remaining_outside": len(remaining),
        "index_total": len(batch5), "index_with_number": len(remaining),
    }
    data = json.dumps({"cards": cards, "stats": stats}, ensure_ascii=False)
    html = TEMPLATE.replace("__DATA__", data)
    rem_text = " · ".join(f"{m} {n}" for m, n in rem_mfr.most_common(6))
    replacements = [
        ("도감 보강 3차 배치 미리보기", "도감 보강 5차 배치 미리보기"),
        ("넨도로이드 2373번 이후 신작 구간 도감 보강 대표 항목과 누적 현황",
         "잔여 구간 재매칭·타 제조사 보강 대표 항목과 누적 현황, 검수 UI 안내"),
        ("Enrichment Batch 3", "Enrichment Batch 5"),
        ("도감 보강 3차 배치 · 넨도로이드 2373번 이후 신작 구간",
         "도감 보강 5차 배치 · 잔여 601건 재분석과 검수 확정 준비"),
        ("goodsmile.com 공식 스토어 인덱스를 새로 구축해 신작 구간을 번호로 매칭했습니다. 아래 대표 항목은 사진 갤러리·제원·발매월 교정·출처 표기까지 실제로 수집된 데이터입니다. 전부 검수 대기 상태이며 자동 게시되지 않았습니다.",
         "GOODSMILE 검수·미매칭 구간은 매칭 기준을 다듬어 재시도하고, FuRyu·TAITO 등 타 제조사는 일본어 제품명 사전으로 공식 페이지 매칭을 시도했습니다. 아래 대표 항목은 실제로 수집된 데이터이며 전부 검수 대기 상태입니다. 검수 확정은 같은 폴더의 review.html에서 승인/반려를 눌러 결정 JSON으로 내보낼 수 있습니다."),
        ("1·2차 보강 완료", "1~4차 보강 완료"),
        ("3차 배치 보강", "5차 배치 보강"),
        ("3차 배치 대표 항목", "5차 배치 대표 항목"),
        ("번호 구간에 고르게 선별", "제조사별로 고르게 선별"),
        ("이름·시리즈·번호로 검색 (예: 미쿠, 2400, figma)",
         "이름·시리즈로 검색 (예: 미쿠, 니케, FuRyu)"),
        ("`공식 인덱스 ${fmt(S.index_total)}건 (번호 보유 ${fmt(S.index_with_number)})`",
         "`5차 배치 추가 스테이징 ${fmt(S.index_total)}건 · 잔여 ${fmt(S.index_with_number)}건`"),
        ("['구작 누락 · figma SP/EX', S.remaining_outside, '아카이브와 신 사이트 인덱스 양쪽에서 번호 매칭이 안 된 항목입니다. 이름 매칭과 수동 검수로 처리합니다.']",
         f"['잔여 미보강', S.remaining_outside, '주요 잔여: {rem_text}. 공식 페이지가 없거나 차단된 제조사는 사유를 기록하고 수동 검수로 넘깁니다.']"),
        ("['번호 없는 항목','1,365','넨도로이드 972점과 스케일 315점 등입니다. 스케일·기타 카테고리 인덱스를 추가한 뒤 이름+시리즈로 매칭합니다.']",
         "['검수 확정 UI','review.html','검수 항목마다 후보 사진·제원을 나란히 보고 승인/반려/보류를 로컬에 저장한 뒤 결정 JSON으로 내보냅니다. 발매일 교정은 유형별 일괄 승인 규칙을 제안했습니다.']"),
        ("['발매일 일괄 교정', S.corrections, '플레이스홀더 발매일을 공식 초판월로 바꾸는 후보입니다. 일괄 승인 후 반영합니다.']",
         "['발매일 일괄 교정', S.corrections, '플레이스홀더 교정·빈칸 채움은 일괄 승인 제안, 충돌 교정은 건별 확인으로 review.html에 분리했습니다.']"),
    ]
    for old, new in replacements:
        html = html.replace(old, new)
    out = ROOT / "preview8.html"
    out.write_text(html, encoding="utf-8")
    print(json.dumps({"preview": str(out), "bytes": out.stat().st_size,
                      "cards": len(cards), "stats": stats,
                      "remaining_by_mfr": rem_mfr.most_common(12)},
                     ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
