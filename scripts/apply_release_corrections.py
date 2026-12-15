#!/usr/bin/env python3
"""승인된 발매일 교정 1,738건을 시트 N열에 실제 반영한다.

사용법:
  python3 scripts/apply_release_corrections.py snapshot   # 백업 + 대조만
  python3 scripts/apply_release_corrections.py apply      # 대조 후 쓰기 + 검증
충돌 교정 108건은 드라이런 목록에 없으므로 건드리지 않는다.
"""
import json, re, subprocess, sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
CLI = "/opt/hatch/bin/hatch_gws_cli"
SHEET_ID = "19RQcE8gNlUU16PWmfJhOyCDIfFHFoGyCbVx7fPYaDNs"
TAB = "DB"
N_IDX = 13  # N열 (year)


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
              params={"spreadsheetId": SHEET_ID, "range": f"{TAB}!A1:V2751"})
    return res.get("values", [])


def norm(s):
    s = str(s or "").strip()
    m = re.fullmatch(r"(\d{4})-(\d{1,2})(?:-(\d{1,2}))?", s)
    if not m:
        return s
    y, mo, d = m.groups()
    return f"{y}-{int(mo):02d}" + (f"-{int(d):02d}" if d else "")


def cell(row, idx):
    return row[idx] if idx < len(row) else ""


def main():
    mode = sys.argv[1] if len(sys.argv) > 1 else "snapshot"
    values = read_all()
    header, rows = values[0], values[1:]
    assert header[N_IDX] == "year", f"N열 헤더가 year가 아님: {header[N_IDX]}"
    assert len(rows) == 2750, f"행 수 이상: {len(rows)}"
    ids = [cell(r, 0) for r in rows]
    assert ids == [str(i) for i in range(1, 2751)], "A열 uid 순서 불일치"

    if mode in ("snapshot", "apply"):
        snap = {
            "spreadsheet_id": SHEET_ID, "tab": TAB,
            "taken_at": datetime.now(timezone.utc).isoformat(),
            "purpose": "발매일 교정 1,738건 반영 전 백업",
            "header": header, "rows": rows,
        }
        (DATA / "sheet_before_release_correction.json").write_text(
            json.dumps(snap, ensure_ascii=False), encoding="utf-8")
        print(f"백업 저장: {len(rows)}행")

    changes = [json.loads(l) for l in
               (DATA / "release_corrections_dryrun.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
    assert len(changes) == 1738, len(changes)
    assert all(c["kind"] in ("placeholder_correction", "fill_blank") for c in changes)

    todo, skipped = [], []
    for c in changes:
        cur = cell(rows[c["uid"] - 1], N_IDX)
        if norm(cur) == norm(c["new_value"]):
            skipped.append({**c, "current": cur, "reason": "already_new_value"})
        elif norm(cur) != norm(c["old_value"]):
            skipped.append({**c, "current": cur, "reason": "current_differs_from_dryrun_old"})
        else:
            todo.append(c)
    print(f"대조: 쓰기 대상 {len(todo)}건, 건너뜀 {len(skipped)}건 "
          f"{dict(Counter(s['reason'] for s in skipped))}")
    for s in skipped[:10]:
        print("  skip", s["cell"], "uid", s["uid"], "기존(드라이런)", repr(s["old_value"]),
              "현재", repr(s["current"]), "새값", s["new_value"], s["reason"])
    (DATA / "release_corrections_skipped.json").write_text(
        json.dumps(skipped, ensure_ascii=False, indent=2), encoding="utf-8")

    if mode != "apply":
        return

    # --- 쓰기: values batchUpdate, RAW, 300건씩 ---
    updated_cells = 0
    for i in range(0, len(todo), 300):
        chunk = todo[i:i + 300]
        body = {
            "valueInputOption": "RAW",
            "data": [{"range": f"{TAB}!{c['cell']}", "majorDimension": "ROWS",
                      "values": [[c["new_value"]]]} for c in chunk],
        }
        res = cli("sheets", "spreadsheets", "values", "batchUpdate",
                  params={"spreadsheetId": SHEET_ID}, body=body)
        n = res.get("totalUpdatedCells")
        updated_cells += n or 0
        print(f"  batch {i // 300 + 1}: {len(chunk)}건 요청, totalUpdatedCells={n}")
    print(f"쓰기 완료 보고 셀 수: {updated_cells}")

    # --- 검증: 전체 재읽기 ---
    after = read_all()
    arows = after[1:]
    ok = bad = 0
    bad_list = []
    for c in todo:
        cur = cell(arows[c["uid"] - 1], N_IDX)
        if norm(cur) == norm(c["new_value"]):
            ok += 1
        else:
            bad += 1
            bad_list.append({"cell": c["cell"], "expected": c["new_value"], "actual": cur})
    # 다른 열 무변경 + 건너뛴 셀 무변경 확인
    other_diff = 0
    todo_uids = {c["uid"] for c in todo}
    for i, (b, a) in enumerate(zip(rows, arows)):
        for j in range(22):
            if j == N_IDX and (i + 1) in todo_uids:
                continue
            if cell(b, j) != cell(a, j):
                other_diff += 1
                if other_diff <= 5:
                    print("  의도 외 변경:", i + 2, "행", j, "열", repr(cell(b, j)), "->", repr(cell(a, j)))
    result = {
        "applied_at": datetime.now(timezone.utc).isoformat(),
        "requested": len(todo), "verified_ok": ok, "verified_bad": bad,
        "bad_list": bad_list[:20], "skipped": len(skipped),
        "skipped_by_reason": dict(Counter(s["reason"] for s in skipped)),
        "other_cells_changed": other_diff,
        "by_kind": dict(Counter(c["kind"] for c in todo)),
    }
    (DATA / "release_corrections_applied.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=2))
    # 샘플 5건
    for c in todo[:5]:
        print("  샘플", c["cell"], c["character"], repr(c["old_value"]), "->",
              repr(cell(arows[c["uid"] - 1], N_IDX)))


if __name__ == "__main__":
    main()
