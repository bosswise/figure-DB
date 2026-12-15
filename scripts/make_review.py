#!/usr/bin/env python3
"""검수 확정용 후보 선택 UI(review.html) 생성.

- enrichment_review_list.jsonl 전수 + 스테이징 레코드(사진/제원) + 미스테이징 후보 정보를 임베드
- 승인/반려/보류는 localStorage 저장, JSON 내보내기/가져오기 지원
- 발매일 교정 후보는 유형별 일괄 승인 규칙 제안 + 충돌 교정 건별 목록
"""
import glob
import json
import os
from collections import Counter

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def load_jsonl(path):
    if not os.path.exists(path):
        return []
    return [json.loads(l) for l in open(path, encoding="utf-8") if l.strip()]


def main():
    items = {i["uid"]: i for i in json.load(open(f"{ROOT}/data/items.json", encoding="utf-8"))}
    staged = {}
    for fn in sorted(glob.glob(f"{ROOT}/data/enrichment_batch*.jsonl")):
        for r in load_jsonl(fn):
            staged[r["uid"]] = r
    review = load_jsonl(f"{ROOT}/data/enrichment_review_list.jsonl")
    corrections = load_jsonl(f"{ROOT}/data/enrichment_release_corrections.jsonl")

    # 미스테이징 검수 항목의 후보 정보 (batch4/5 matching)
    cand_by_uid = {}
    for fn in [f"{ROOT}/data/enrichment_batch4_matching.json",
               f"{ROOT}/data/enrichment_batch5_gs_matching.json",
               f"{ROOT}/data/enrichment_batch5_other_matching.json"]:
        if os.path.exists(fn):
            try:
                m = json.load(open(fn, encoding="utf-8"))
                for d in m.get("decisions", []):
                    if d.get("candidates"):
                        cand_by_uid[d["uid"]] = d["candidates"][:3]
            except Exception:
                pass

    rows = []
    for r in review:
        uid = r["uid"]
        it = items.get(uid, {})
        st = staged.get(uid)
        ex = (st or {}).get("extracted", {}) or {}
        photos = [im.get("source_url") for im in (st or {}).get("images", [])][:3]
        rows.append({
            "uid": uid,
            "character": r.get("character") or it.get("character"),
            "english_name": r.get("english_name") or it.get("english_name"),
            "series": it.get("series"),
            "manufacturer_db": it.get("manufacturer"),
            "position": it.get("position"),
            "confidence": r.get("confidence"),
            "flags": r.get("review_flags", []),
            "all_flags": r.get("all_flags", []),
            "diff": r.get("diff", {}),
            "staged": bool(st),
            "source_url": r.get("source_url") or (st or {}).get("source_url"),
            "official_title": ex.get("title"),
            "official_manufacturer": ex.get("manufacturer_official"),
            "official_series": ex.get("series_official"),
            "price": ex.get("price"), "price_currency": ex.get("price_currency"),
            "release_month": ex.get("release_month"),
            "original_release_month": ex.get("original_release_month"),
            "rerelease_months": ex.get("rerelease_months"),
            "height_mm": ex.get("height_mm"), "scale_ratio": ex.get("scale_ratio"),
            "sculptor": ex.get("sculptor"), "jan": ex.get("jan"),
            "photos": photos,
            "candidates": [{"title": c.get("title"), "url": c.get("url"),
                            "score": c.get("score")} for c in cand_by_uid.get(uid, [])]
            if not st else [],
        })

    corr_counter = Counter((c["kind"], c.get("adoption_basis")) for c in corrections)
    corr_summary = [{"kind": k, "basis": b, "count": n}
                    for (k, b), n in sorted(corr_counter.items())]
    conflicts = [c for c in corrections if c["kind"] == "conflict_correction"]

    data = {"rows": rows, "corr_summary": corr_summary, "conflicts": conflicts,
            "total_review": len(rows), "total_corrections": len(corrections)}
    html = TEMPLATE.replace("__DATA__", json.dumps(data, ensure_ascii=False))
    out = f"{ROOT}/review.html"
    open(out, "w", encoding="utf-8").write(html)
    print(f"review.html rows={len(rows)} corrections={len(corrections)} "
          f"conflicts={len(conflicts)} size={os.path.getsize(out)}")


TEMPLATE = r"""<!DOCTYPE html>
<html lang="ko"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>피규어 박물관 — 도감 보강 검수</title>
<link rel="stylesheet" href="https://cdn.jsdelivr.net/gh/orioncactus/pretendard@v1.3.9/dist/web/variable/pretendardvariable-dynamic-subset.min.css">
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Noto+Serif+KR:wght@600;700;900&family=IBM+Plex+Mono:wght@400;500;600&display=swap">
<style>
:root{--paper:#F3EFE6;--surface:#FBF9F3;--matte:#E9E2D0;--ink:#1B1710;--ink-2:#4A4438;--muted:#7A7261;--line:#D9D1BE;--accent:#B93A1F;--ok:#2E6B34;--no:#8A2A1B;
--font-sans:"Pretendard Variable",Pretendard,"Noto Sans KR",system-ui,sans-serif;--font-serif:"Noto Serif KR",serif;--font-mono:"IBM Plex Mono",monospace}
*{box-sizing:border-box}body{margin:0;background:var(--paper);color:var(--ink);font-family:var(--font-sans);font-size:15px;line-height:1.55}
.wrap{max-width:1320px;margin:0 auto;padding:0 24px}
.topbar{background:var(--ink);color:var(--paper);font-family:var(--font-mono);font-size:11px;letter-spacing:.14em;text-transform:uppercase}
.topbar .wrap{display:flex;justify-content:space-between;padding-top:7px;padding-bottom:7px;flex-wrap:wrap;gap:8px}
header{border-bottom:2px solid var(--ink);padding:22px 0 16px}
.logo{font-family:var(--font-serif);font-weight:900;font-size:36px}
h1{font-family:var(--font-serif);font-size:26px;margin:18px 0 6px}
h2{font-family:var(--font-serif);font-size:20px;margin:34px 0 10px;border-bottom:2px solid var(--ink);padding-bottom:6px}
.mono{font-family:var(--font-mono);font-size:12px}
.controls{position:sticky;top:0;background:var(--paper);border-bottom:1px solid var(--line);padding:12px 0;z-index:5;display:flex;gap:8px;flex-wrap:wrap;align-items:center}
input[type=search]{padding:8px 12px;border:1px solid var(--ink);background:var(--surface);min-width:220px;font:inherit}
button{font:inherit;cursor:pointer;border:1px solid var(--ink);background:var(--surface);padding:7px 14px}
button:hover{background:var(--matte)}button.on{background:var(--ink);color:var(--paper)}
button.approve.on{background:var(--ok);border-color:var(--ok);color:#fff}
button.reject.on{background:var(--no);border-color:var(--no);color:#fff}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(400px,1fr));gap:16px;margin:18px 0}
.card{background:var(--surface);border:1px solid var(--line);padding:14px}
.card.decided-approve{outline:2px solid var(--ok)} .card.decided-reject{outline:2px solid var(--no);opacity:.75}
.card h3{margin:0 0 2px;font-size:16px}.sub{color:var(--muted);font-size:13px}
.photos{display:flex;gap:6px;margin:10px 0}.photos img{width:31%;aspect-ratio:1;object-fit:cover;background:var(--matte);border:1px solid var(--line)}
table{width:100%;border-collapse:collapse;font-size:13px}td{border-top:1px solid var(--line);padding:4px 6px;vertical-align:top}
td.k{color:var(--muted);width:96px;font-family:var(--font-mono);font-size:11px;text-transform:uppercase}
.flag{display:inline-block;border:1px solid var(--accent);color:var(--accent);padding:0 7px;font-size:11px;margin:2px 2px 0 0;font-family:var(--font-mono)}
.badge{display:inline-block;background:var(--matte);padding:0 7px;font-size:11px;font-family:var(--font-mono)}
.actions{display:flex;gap:6px;margin-top:10px}.actions button{flex:1}
a{color:var(--accent)} .note{color:var(--ink-2);max-width:860px}
.progress{height:10px;background:var(--matte);border:1px solid var(--line);margin:10px 0}
.progress div{height:100%;background:var(--accent);width:0}
footer{border-top:2px solid var(--ink);margin-top:40px;padding:18px 0 40px;color:var(--muted);font-size:13px}
</style></head><body>
<div class="topbar"><div class="wrap"><span>Figure Museum · Enrichment Review</span><span>로컬 검수 도구 — 결정은 이 브라우저에 저장됩니다</span></div></div>
<header><div class="wrap"><div class="logo">피규어 박물관</div>
<h1>도감 보강 검수 확정</h1>
<p class="note">검수 항목마다 DB 기존값과 공식 수집값을 나란히 보여줍니다. 승인/반려/보류를 누르면 이 브라우저(localStorage)에 저장되고, 아래 <b>결정 JSON 내보내기</b>로 파일로 받을 수 있습니다. 사진은 공식 페이지 URL에서 직접 불러오며 출처 링크를 함께 표시합니다.</p>
<div class="progress"><div id="bar"></div></div><div class="mono" id="progressText"></div>
</div></header>
<div class="wrap">
<div class="controls">
<input type="search" id="q" placeholder="이름·시리즈·uid 검색">
<span id="filters"></span>
<button id="exportBtn">결정 JSON 내보내기</button>
<label class="mono">가져오기 <input type="file" id="importFile" accept=".json" style="width:150px"></label>
</div>
<div class="grid" id="grid"></div>
<button id="moreBtn">더 보기</button>

<h2>발매일 교정 — 일괄 승인 규칙 제안</h2>
<p class="note">플레이스홀더(YYYY-06-30 / YYYY-12-31) 교정과 빈칸 채움은 기존 값이 정보가 아니므로 <b>공식 발매월(초판월 우선) 일괄 채택</b>을 제안합니다. 기존 실제 날짜와 충돌하는 교정은 건별 확인이 필요합니다. 아래에서 규칙별 승인 여부를 정하면 결정 JSON에 함께 담깁니다.</p>
<div id="corr"></div>
<h2>충돌 교정 건별 목록</h2>
<div id="conflicts"></div>
</div>
<footer><div class="wrap">사진 출처: 각 카드의 공식 페이지 링크 참조 · 권리 상태 unknown, 게시 전 출처 표기·삭제 요청 창구 필요</div></footer>
<script>
const DATA=__DATA__;
const KEY='figure-museum-review-v1';
let decisions=JSON.parse(localStorage.getItem(KEY)||'{}');
decisions.items=decisions.items||{}; decisions.corrections=decisions.corrections||{};
const FLAG_LABEL={manufacturer_conflict:'제조사 불일치',photos_lt_3:'사진 3장 미만',has_rerelease:'재판 보유',
ambiguous_candidates:'후보 복수',name_match_medium:'이름 매칭 medium',height_conflict:'크기 불일치',
page_number_mismatch:'번호 불일치',multiple_index_candidates:'인덱스 후보 복수',
multiple_candidates_height_resolved:'후보 복수·높이로 확정'};
let filter='all', shown=60;
const flags=[...new Set(DATA.rows.flatMap(r=>r.flags))];
const filtersEl=document.getElementById('filters');
function mkBtn(label,val){const b=document.createElement('button');b.textContent=label;b.dataset.v=val;
 b.onclick=()=>{filter=val;shown=60;render()};filtersEl.appendChild(b);return b}
mkBtn('전체','all');mkBtn('미결정','undecided');mkBtn('미스테이징','unstaged');
flags.forEach(f=>mkBtn(FLAG_LABEL[f]||f,f));
function esc(s){return String(s??'').replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]))}
function save(){localStorage.setItem(KEY,JSON.stringify(decisions));progress()}
function progress(){const n=Object.keys(decisions.items).length;
 document.getElementById('bar').style.width=(DATA.total_review?n/DATA.total_review*100:0)+'%';
 const c={approve:0,reject:0,hold:0};Object.values(decisions.items).forEach(d=>c[d.decision]=(c[d.decision]||0)+1);
 document.getElementById('progressText').textContent=
 `검수 ${DATA.total_review}건 중 결정 ${n}건 (승인 ${c.approve} · 반려 ${c.reject} · 보류 ${c.hold}) · 발매일 교정 후보 ${DATA.total_corrections}건`;}
function filtered(){const q=document.getElementById('q').value.trim().toLowerCase();
 return DATA.rows.filter(r=>{
  if(filter==='undecided'&&decisions.items[r.uid])return false;
  if(filter==='unstaged'&&r.staged)return false;
  if(!['all','undecided','unstaged'].includes(filter)&&!r.flags.includes(filter))return false;
  if(q&&!JSON.stringify([r.uid,r.character,r.english_name,r.series,r.official_title]).toLowerCase().includes(q))return false;
  return true});}
function specRows(r){const rows=[
 ['DB 제조사',r.manufacturer_db],['공식 제조사',r.official_manufacturer],
 ['공식 제목',r.official_title],['공식 시리즈',r.official_series],
 ['가격',r.price?r.price+' '+(r.price_currency||''):null],
 ['발매월',r.release_month],['초판월',r.original_release_month],
 ['재판월',(r.rerelease_months||[]).join(', ')||null],
 ['높이',r.height_mm?r.height_mm+'mm':null],['스케일',r.scale_ratio],
 ['원형',r.sculptor],['JAN',r.jan]];
 return rows.filter(x=>x[1]!=null&&x[1]!=='').map(x=>`<tr><td class="k">${x[0]}</td><td>${esc(x[1])}</td></tr>`).join('')}
function render(){document.querySelectorAll('#filters button').forEach(b=>b.classList.toggle('on',b.dataset.v===filter));
 const list=filtered(),grid=document.getElementById('grid');
 grid.innerHTML=list.slice(0,shown).map(r=>{const d=decisions.items[r.uid];
  return `<div class="card ${d?'decided-'+d.decision:''}">
  <h3>${esc(r.character||r.english_name||'')} <span class="badge">uid ${r.uid}</span>
  <span class="badge">${r.staged?'스테이징됨':'미스테이징'}</span><span class="badge">${esc(r.confidence||'')}</span></h3>
  <div class="sub">${esc(r.english_name||'')} · ${esc(r.series||'')} · ${esc(r.position||'')}</div>
  <div>${r.flags.map(f=>`<span class="flag">${FLAG_LABEL[f]||f}</span>`).join('')}</div>
  ${r.photos.length?`<div class="photos">${r.photos.map(p=>`<img loading="lazy" src="${esc(p)}" alt="">`).join('')}</div>`:''}
  <table>${specRows(r)}</table>
  ${r.candidates&&r.candidates.length?`<p class="sub">후보:<br>${r.candidates.map(c=>`· <a href="${esc(c.url)}" target="_blank" rel="noopener">${esc(c.title)}</a> <span class="mono">${c.score!=null?Number(c.score).toFixed(2):''}</span>`).join('<br>')}</p>`:''}
  ${r.source_url?`<p class="sub">출처: <a href="${esc(r.source_url)}" target="_blank" rel="noopener">공식 페이지</a></p>`:''}
  <div class="actions">
   <button class="approve ${d&&d.decision==='approve'?'on':''}" onclick="decide(${r.uid},'approve')">승인</button>
   <button class="reject ${d&&d.decision==='reject'?'on':''}" onclick="decide(${r.uid},'reject')">반려</button>
   <button class="${d&&d.decision==='hold'?'on':''}" onclick="decide(${r.uid},'hold')">보류</button>
  </div></div>`}).join('');
 document.getElementById('moreBtn').style.display=list.length>shown?'':'none';
 document.getElementById('moreBtn').textContent=`더 보기 (${shown}/${list.length})`;progress()}
window.decide=(uid,decision)=>{const r=DATA.rows.find(x=>x.uid===uid);
 decisions.items[uid]={decision,uid,source_url:r.source_url||null,flags:r.flags,at:new Date().toISOString()};
 save();render()};
document.getElementById('q').oninput=()=>{shown=60;render()};
document.getElementById('moreBtn').onclick=()=>{shown+=60;render()};
const KIND_LABEL={placeholder_correction:'플레이스홀더 교정',fill_blank:'빈칸 채움',conflict_correction:'충돌 교정(건별)'};
const BASIS_LABEL={official_original_month:'공식 초판월',official_release_month:'공식 발매월'};
document.getElementById('corr').innerHTML='<table>'+DATA.corr_summary.map(s=>{
 const key=s.kind+'|'+s.basis,d=decisions.corrections[key];
 return `<tr><td>${KIND_LABEL[s.kind]||s.kind}</td><td>${BASIS_LABEL[s.basis]||s.basis}</td>
 <td class="mono">${s.count}건</td><td>${s.kind==='conflict_correction'?'건별 확인 권장':'일괄 승인 제안'}</td>
 <td><button class="approve ${d==='approve'?'on':''}" onclick="corrDecide('${key}','approve')">규칙 승인</button>
 <button class="reject ${d==='reject'?'on':''}" onclick="corrDecide('${key}','reject')">규칙 반려</button></td></tr>`}).join('')+'</table>';
window.corrDecide=(key,v)=>{decisions.corrections[key]=v;save();location.reload()};
document.getElementById('conflicts').innerHTML='<table><tr><td class="k">uid</td><td class="k">캐릭터</td><td class="k">DB</td><td class="k">공식 채택월</td><td class="k">출처</td></tr>'+
 DATA.conflicts.map(c=>`<tr><td class="mono">${c.uid}</td><td>${esc(c.character||'')}</td><td class="mono">${esc(c.db_release_date||'')}</td>
 <td class="mono">${esc(c.adopted_release_month||'')}</td><td><a href="${esc(c.source_url||'#')}" target="_blank" rel="noopener">공식</a></td></tr>`).join('')+'</table>';
document.getElementById('exportBtn').onclick=()=>{
 const blob=new Blob([JSON.stringify({exported_at:new Date().toISOString(),...decisions},null,2)],{type:'application/json'});
 const a=document.createElement('a');a.href=URL.createObjectURL(blob);
 a.download='review-decisions.json';a.click();URL.revokeObjectURL(a.href)};
document.getElementById('importFile').onchange=e=>{const f=e.target.files[0];if(!f)return;
 f.text().then(t=>{const d=JSON.parse(t);decisions={items:d.items||{},corrections:d.corrections||{}};save();render()})};
render();
</script></body></html>
"""

if __name__ == "__main__":
    main()
