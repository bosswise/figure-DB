#!/usr/bin/env python3
"""이름 보강분을 시트 M열(real_name)에 반영한다. character(D열) 원본은 바꾸지 않는다.

사용법:
  python3 scripts/apply_name_enrichment.py snapshot  # 백업 + 대조만
  python3 scripts/apply_name_enrichment.py apply     # 백업 + 쓰기 + 검증 + 스냅샷 동기화
대상: data/items.json에서 name_basis가 character가 아닌 항목(풀 이름 도출분).
"""
import json, subprocess, sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
CLI = "/opt/hatch/bin/hatch_gws_cli"
SHEET_ID = "19RQcE8gNlUU16PWmfJhOyCDIfFHFoGyCbVx7fPYaDNs"
TAB = "DB"
M_IDX = 12  # M열 real_name

def cli(*args, params=None, body=None):
    cmd = [CLI, *args]
    if params is not None:
        cmd += ["--params", json.dumps(params)]
    if body is not None:
        cmd += ["--json", json.dumps(body, ensure_ascii=False)]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(f"CLI 실패 {' '.join(args)}: {r.stderr[:500]} {r.stdout[:500]}")
    return json.loads(r.stdout)

def read_all():
    res = cli("sheets", "spreadsheets", "values", "get",
              params={"spreadsheetId": SHEET_ID, "range": f"{TAB}!A1:V3000"})
    return res.get("values", [])

def cell(row, idx):
    return row[idx] if idx < len(row) else ""

def main():
    mode = sys.argv[1] if len(sys.argv) > 1 else "snapshot"
    values = read_all()
    header, rows = values[0], values[1:]
    assert header[M_IDX] == "real_name", f"M열 헤더가 real_name이 아님: {header[M_IDX]}"
    items = json.loads((DATA / "items.json").read_text(encoding="utf-8"))
    targets = [it for it in items if it.get("name_basis") != "character"]
    print(f"시트 {len(rows)}행, 이름 보강 대상 {len(targets)}건")
    snap = {"spreadsheet_id": SHEET_ID, "tab": TAB,
            "taken_at": datetime.now(timezone.utc).isoformat(),
            "purpose": "이름 풀네임 보강(M열) 반영 전 백업", "header": header, "rows": rows}
    (DATA / "sheet_before_name_enrichment.json").write_text(
        json.dumps(snap, ensure_ascii=False), encoding="utf-8")
    print("백업 저장: data/sheet_before_name_enrichment.json")
    todo = []
    for it in targets:
        row = rows[it["uid"] - 1]
        assert cell(row, 0) == str(it["uid"]), f"uid 불일치 {it['uid']}"
        if cell(row, M_IDX).strip() != it["full_name"]:
            todo.append((it["uid"], cell(row, M_IDX), it["full_name"]))
    print(f"M열 변경 필요 {len(todo)}건")
    for uid, old, new in todo[:10]:
        print(f"  uid {uid}: {old!r} -> {new!r}")
    if mode != "apply":
        return
    # values batchUpdate로 M열만 쓴다
    data = [{"range": f"{TAB}!M{uid + 1}", "values": [[new]]} for uid, _old, new in todo]
    for i in range(0, len(data), 100):
        cli("sheets", "spreadsheets", "values", "batchUpdate",
            params={"spreadsheetId": SHEET_ID},
            body={"valueInputOption": "RAW", "data": data[i:i + 100]})
        print(f"쓰기 {min(i + 100, len(data))}/{len(data)}")
    values2 = read_all()
    rows2 = values2[1:]
    bad = [(uid, cell(rows2[uid - 1], M_IDX), new) for uid, _o, new in todo
           if cell(rows2[uid - 1], M_IDX) != new]
    assert not bad, f"검증 실패 {bad[:5]}"
    # 다른 셀 변경 없음 확인
    diffs = 0
    for r, (a, b) in enumerate(zip(rows, rows2)):
        for c in range(max(len(a), len(b))):
            if c == M_IDX:
                continue
            if cell(a, c) != cell(b, c):
                diffs += 1
    assert diffs == 0, f"M열 외 변경 {diffs}건"
    print(f"검증 완료: M열 {len(todo)}건 반영, 다른 셀 변경 0건")
    # 로컬 스냅샷 동기화 (빌드 입력)
    snap_path = DATA / "sheet_snapshot_raw.json"
    snapshot = json.loads(snap_path.read_text(encoding="utf-8"))
    srows = snapshot["values"]
    for uid, _old, new in todo:
        row = srows[uid]
        while len(row) <= M_IDX:
            row.append("")
        row[M_IDX] = new
    snap_path.write_text(json.dumps(snapshot, ensure_ascii=False), encoding="utf-8")
    print("스냅샷 동기화 완료")

if __name__ == "__main__":
    main()
