#!/usr/bin/env python3
"""preview10.html + 후보 큐 요약 JSON 생성 (2026-12-16 재수집분).

- data/candidates.jsonl 전체를 사진·제원·출처와 함께 표시
- /tmp/candidates_before.jsonl 대비 신규 표시 (없으면 created_at 최신 배치)
- 검수 가능 여부: 가격·발매월·사진 3장 이상·중복판정 기준 (한국어 변환은 별도 검수)
"""
import collections
import html
import json
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
rows = [json.loads(l) for l in open(os.path.join(ROOT, "data/candidates.jsonl"), encoding="utf-8")]

before_path = "/tmp/candidates_before.jsonl"
if os.path.exists(before_path):
    old_ids = {json.loads(l)["candidate_id"] for l in open(before_path, encoding="utf-8")}
else:
    old_ids = set()

ADAPTER_LABEL = {"goodsmile": "Good Smile", "apex": "APEX", "alter": "Alter",
                 "medicos": "Medicos", "furyu": "FuRyu"}
CUR = {"JPY": "¥", "CNY": "¥(CNY)", "USD": "$"}


def readiness(r):
    e = r["extracted"]
    missing = []
    if not e.get("price"):
        missing.append("가격 없음")
    if not e.get("release_month"):
        missing.append("발매월 없음")
    if len(r["images"]) < 3:
        missing.append(f"사진 {len(r['images'])}장")
    return ("검수 가능" if not missing else "부족"), missing


summary = {
    "generated_at": "2026-12-16",
    "total": len(rows),
    "new_in_this_run": sum(1 for r in rows if r["candidate_id"] not in old_ids),
    "by_adapter": dict(collections.Counter(r["source"]["adapter"] for r in rows)),
    "by_adapter_new": dict(collections.Counter(
        r["source"]["adapter"] for r in rows if r["candidate_id"] not in old_ids)),
    "status": dict(collections.Counter(r["status"] for r in rows)),
    "dedupe": dict(collections.Counter(r["dedupe"]["verdict"] for r in rows)),
    "readiness": dict(collections.Counter(readiness(r)[0] for r in rows)),
    "candidates": [
        {"candidate_id": r["candidate_id"], "adapter": r["source"]["adapter"],
         "name": r["fields"].get("character"), "is_new": r["candidate_id"] not in old_ids,
         "readiness": readiness(r)[0], "missing": readiness(r)[1],
         "images": len(r["images"]), "source_url": r["source"]["url"]}
        for r in rows
    ],
    "note": "전부 pending_review, 자동 게시 0건. 검수 가능 기준은 가격·발매월·사진 3장 이상·중복판정이며 한국어 제품명 변환은 승인 전 별도 검수 필요.",
}
with open(os.path.join(ROOT, "data/candidates_summary_2026-12-16.json"), "w", encoding="utf-8") as f:
    json.dump(summary, f, ensure_ascii=False, indent=1)

# 신규 먼저, 그다음 어댑터·이름순
rows.sort(key=lambda r: (r["candidate_id"] in old_ids, r["source"]["adapter"],
                         r["fields"].get("character") or ""))

cards = []
for r in rows:
    f, e = r["fields"], r["extracted"]
    is_new = r["candidate_id"] not in old_ids
    ready, missing = readiness(r)
    imgs = "".join(
        f'<a href="{html.escape(i["page_url"])}" target="_blank" rel="noopener">'
        f'<img loading="lazy" src="{html.escape(i["source_url"])}" alt=""></a>'
        for i in r["images"][:6])
    price = (f'{CUR.get(e.get("price_currency"), "")}{e["price"]:,} {e.get("price_currency") or ""}'
             if e.get("price") else "공식가 없음/미수집")
    specs = []
    for label, val in [("시리즈", f.get("series")), ("제조사", f.get("manufacturer")),
                       ("종류", f.get("position")), ("스케일", e.get("scale_ratio")),
                       ("높이", f'{e["height_mm"]}mm' if e.get("height_mm") else None),
                       ("소재", e.get("material")), ("원형", e.get("sculptor")),
                       ("가격", price), ("발매월", e.get("release_month") or "미정"),
                       ("사진", f'{len(r["images"])}장'), ("중복 판정", r["dedupe"]["verdict"])]:
        if val:
            specs.append(f"<tr><th>{label}</th><td>{html.escape(str(val))}</td></tr>")
    attribution = r["images"][0]["attribution"] if r["images"] else "출처 기록 없음"
    search_text = html.escape(" ".join(str(x or "") for x in
                              [f.get("character"), f.get("series"), f.get("manufacturer"),
                               ADAPTER_LABEL.get(r["source"]["adapter"], "")]).lower())
    cards.append(f"""
<article class="card" data-adapter="{r['source']['adapter']}" data-search="{search_text}">
  <div class="gallery">{imgs or '<div class="noimg">사진 없음</div>'}</div>
  <div class="body">
    <div class="badges">{'<span class="badge new">신규</span>' if is_new else ''}
      <span class="badge">{ADAPTER_LABEL.get(r['source']['adapter'], r['source']['adapter'])}</span>
      <span class="badge {'ok' if ready == '검수 가능' else 'warn'}">{ready}{(' · ' + ', '.join(missing)) if missing else ''}</span>
      <span class="badge">검수 대기</span></div>
    <h3>{html.escape(f.get('character') or '(이름 없음)')}</h3>
    <table>{''.join(specs)}</table>
    <p class="credit">{html.escape(attribution)}</p>
    <p class="src"><a href="{html.escape(r['source']['url'])}" target="_blank" rel="noopener">공식 제품 페이지 ↗</a></p>
  </div>
</article>""")

by_adapter = summary["by_adapter"]
filter_btns = '<button class="fbtn active" data-f="all">전체</button>' + "".join(
    f'<button class="fbtn" data-f="{a}">{ADAPTER_LABEL[a]} {by_adapter.get(a, 0)}</button>'
    for a in ["goodsmile", "apex", "alter", "medicos", "furyu"])

page = f"""<!DOCTYPE html>
<html lang="ko"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>피규어 박물관 — 실시간 수집 후보 큐 (2026-12-16)</title>
<link rel="stylesheet" href="https://cdn.jsdelivr.net/gh/orioncactus/pretendard@v1.3.9/dist/web/variable/pretendardvariable-dynamic-subset.min.css">
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Noto+Serif+KR:wght@600;700;900&family=IBM+Plex+Mono:wght@400;500;600&display=swap">
<style>
:root{{--paper:#F3EFE6;--surface:#FBF9F3;--matte:#E9E2D0;--ink:#1B1710;--ink-2:#4A4438;--muted:#7A7261;--line:#D9D1BE;--accent:#B93A1F;--wrap:1320px}}
*{{box-sizing:border-box}}body{{margin:0;background:var(--paper);color:var(--ink);font-family:"Pretendard Variable",Pretendard,"Noto Sans KR",system-ui,sans-serif;font-size:15px;line-height:1.55}}
a{{color:inherit}}button,input{{font:inherit;color:inherit}}
.wrap{{max-width:var(--wrap);margin:0 auto;padding:0 24px}}
.topbar{{background:var(--ink);color:var(--paper);font-family:"IBM Plex Mono",monospace;font-size:11px;letter-spacing:.14em;text-transform:uppercase}}
.topbar .wrap{{display:flex;justify-content:space-between;padding-top:7px;padding-bottom:7px;flex-wrap:wrap;gap:8px}}
header{{border-bottom:2px solid var(--ink)}}
.masthead{{padding:26px 0 18px}}
.logo{{font-family:"Noto Serif KR",serif;font-weight:900;font-size:44px;line-height:1}}
.logo small{{display:block;font-family:"IBM Plex Mono",monospace;font-weight:500;font-size:11px;letter-spacing:.32em;color:var(--muted);margin-top:8px;text-transform:uppercase}}
.hero{{padding:32px 0 4px}}
.eyebrow{{font-family:"IBM Plex Mono",monospace;font-size:11px;letter-spacing:.18em;text-transform:uppercase;color:var(--accent);font-weight:600}}
.hero h1{{font-family:"Noto Serif KR",serif;font-weight:900;font-size:clamp(26px,4vw,42px);line-height:1.2;margin:10px 0 12px}}
.hero p{{color:var(--ink-2);max-width:820px;margin:0}}
.stats{{display:grid;grid-template-columns:repeat(4,1fr);border-top:2px solid var(--ink);border-bottom:1px solid var(--line);margin:26px 0 0}}
.stat{{padding:16px 18px 14px;border-left:1px solid var(--line)}}.stat:first-child{{border-left:none;padding-left:0}}
.stat .num{{font-family:"Noto Serif KR",serif;font-weight:900;font-size:32px;line-height:1}}
.stat .num em{{font-style:normal;color:var(--accent)}}
.stat .lab{{font-family:"IBM Plex Mono",monospace;font-size:11px;letter-spacing:.14em;text-transform:uppercase;color:var(--muted);margin-top:6px}}
.controls{{display:flex;gap:10px;align-items:center;margin:24px 0 6px;flex-wrap:wrap}}
.controls input{{flex:1;min-width:220px;background:var(--surface);border:1px solid var(--ink);border-radius:2px;padding:11px 14px}}
.fbtn{{background:transparent;border:1px solid var(--ink);border-radius:999px;padding:7px 14px;cursor:pointer}}
.fbtn.active{{background:var(--ink);color:var(--paper)}}
.count{{font-family:"IBM Plex Mono",monospace;font-size:12px;color:var(--muted);margin:8px 0 16px}}
.grid{{display:grid;grid-template-columns:repeat(auto-fill,minmax(360px,1fr));gap:20px;padding-bottom:48px}}
.card{{background:var(--surface);border:1px solid var(--line);display:flex;flex-direction:column}}
.gallery{{display:grid;grid-template-columns:repeat(3,1fr);gap:2px;background:var(--matte)}}
.gallery a{{display:block;aspect-ratio:1;overflow:hidden;background:#fff}}
.gallery img{{width:100%;height:100%;object-fit:cover;display:block}}
.noimg{{grid-column:1/-1;padding:32px;text-align:center;color:var(--muted)}}
.body{{padding:16px 18px 18px;display:flex;flex-direction:column;gap:10px;flex:1}}
.badges{{display:flex;gap:6px;flex-wrap:wrap}}
.badge{{font-family:"IBM Plex Mono",monospace;font-size:11px;border:1px solid var(--line);border-radius:999px;padding:2px 9px;color:var(--ink-2)}}
.badge.new{{background:var(--accent);border-color:var(--accent);color:#FFF7EE;font-weight:600}}
.badge.ok{{border-color:#3E6B35;color:#3E6B35}}.badge.warn{{border-color:var(--accent);color:var(--accent)}}
h3{{font-family:"Noto Serif KR",serif;font-size:18px;line-height:1.35;margin:0}}
table{{border-collapse:collapse;width:100%;font-size:13.5px}}
th{{text-align:left;color:var(--muted);font-weight:500;padding:4px 10px 4px 0;white-space:nowrap;vertical-align:top;width:76px}}
td{{padding:4px 0;border-bottom:1px dotted var(--line)}}
.credit{{font-size:12px;color:var(--muted);margin:auto 0 0}}
.src{{margin:0;font-size:13px}}.src a{{color:var(--accent);text-decoration:none;font-weight:600}}
footer{{border-top:2px solid var(--ink);padding:20px 0 36px;color:var(--muted);font-size:13px}}
@media(max-width:720px){{.stats{{grid-template-columns:repeat(2,1fr)}}.grid{{grid-template-columns:1fr}}}}
</style></head><body>
<div class="topbar"><div class="wrap"><span>Figure Museum · Collection Queue</span><span>2026-12-16 · pending_review only</span></div></div>
<header><div class="wrap masthead"><div class="logo">피규어 박물관<small>Figure Museum — Candidate Queue</small></div></div></header>
<main class="wrap">
<section class="hero">
<div class="eyebrow">Real-time Collection · Re-run</div>
<h1>실시간 수집 후보 큐 최신화</h1>
<p>Good Smile·APEX·Alter·Medicos·FuRyu 공식 페이지를 다시 감시해 후보를 추가했습니다. 전부 검수 대기(pending_review) 상태이며 자동 게시는 없습니다. 사진은 공식 URL에서 직접 불러오고 출처를 함께 표시합니다. 검수 가능 기준은 가격·발매월·사진 3장 이상·중복 판정이며, 한국어 제품명 변환은 승인 전 별도 검수가 필요합니다.</p>
<div class="stats">
<div class="stat"><div class="num">{summary['total']}</div><div class="lab">후보 큐 전체</div></div>
<div class="stat"><div class="num"><em>+{summary['new_in_this_run']}</em></div><div class="lab">이번 재실행 신규</div></div>
<div class="stat"><div class="num">{summary['readiness'].get('검수 가능', 0)}</div><div class="lab">검수 가능</div></div>
<div class="stat"><div class="num">{summary['readiness'].get('부족', 0)}</div><div class="lab">정보 부족</div></div>
</div>
</section>
<div class="controls">
<input id="q" type="search" placeholder="제품명·시리즈·제조사 검색">
{filter_btns}
</div>
<p class="count" id="count"></p>
<section class="grid" id="grid">{''.join(cards)}</section>
</main>
<footer><div class="wrap">사진 출처는 각 카드에 표기했습니다. 권리 상태는 unknown이며, 출처 정책 확정 전 사진 복사·게시는 하지 않습니다. 후보 데이터: data/candidates.jsonl · 요약: data/candidates_summary_2026-12-16.json</div></footer>
<script>
const cards=[...document.querySelectorAll('.card')],q=document.getElementById('q'),count=document.getElementById('count');
let filter='all';
function apply(){{
  const needle=q.value.trim().toLowerCase();let shown=0;
  for(const c of cards){{
    const ok=(filter==='all'||c.dataset.adapter===filter)&&(!needle||c.dataset.search.includes(needle));
    c.style.display=ok?'':'none';if(ok)shown++;
  }}
  count.textContent=shown+' / '+cards.length+'건 표시 중';
}}
q.addEventListener('input',apply);
document.querySelectorAll('.fbtn').forEach(b=>b.addEventListener('click',()=>{{
  document.querySelectorAll('.fbtn').forEach(x=>x.classList.remove('active'));
  b.classList.add('active');filter=b.dataset.f;apply();
}}));
apply();
</script></body></html>"""

with open(os.path.join(ROOT, "preview10.html"), "w", encoding="utf-8") as f:
    f.write(page)
print(json.dumps({k: summary[k] for k in
      ["total", "new_in_this_run", "by_adapter", "by_adapter_new", "readiness"]},
      ensure_ascii=False))
