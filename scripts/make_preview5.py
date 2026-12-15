#!/usr/bin/env python3
"""preview5.html 생성: 3차 배치 대표 항목 + 누적 보강 현황 + 남은 구간.

V&A 테마(종이 바탕/세리프/주홍) 유지, 검색 동작. 사진은 공식 URL 직접 표시.
"""
import json, re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def load_jsonl(name):
    p = ROOT / "data" / name
    return [json.loads(l) for l in p.read_text(encoding="utf-8").splitlines() if l.strip()] if p.exists() else []


def main():
    batch3 = load_jsonl("enrichment_batch3.jsonl")
    summary = json.loads((ROOT / "data" / "enrichment_batch3_summary.json").read_text(encoding="utf-8")) \
        if (ROOT / "data" / "enrichment_batch3_summary.json").exists() else {}
    staged_prev = len(load_jsonl("enrichment_batch1.jsonl")) + len(load_jsonl("enrichment_batch2.jsonl"))
    items = json.loads((ROOT / "data" / "items.json").read_text(encoding="utf-8"))
    corrections = load_jsonl("enrichment_release_corrections.jsonl")
    review = load_jsonl("enrichment_review_list.jsonl")

    # 대표 24건: 신작 구간(2373+)에서 사진 3장 이상, 번호 구간 고르게
    pool = sorted((r for r in batch3 if r["line"] == "nendoroid"
                   and r["number"].isdigit() and int(r["number"]) >= 2373
                   and len(r["images"]) >= 3),
                  key=lambda r: int(r["number"]))
    step = max(1, len(pool) // 24) if pool else 1
    reps = pool[::step][:24]
    cards = []
    for r in reps:
        ex, db = r["extracted"], r["db_snapshot"]
        cards.append({
            "uid": r["uid"], "line": r["line"], "number": r["number"],
            "name": db.get("character"), "english": db.get("english_name"),
            "series": ex.get("series_official") or db.get("series"),
            "manufacturer": ex.get("manufacturer_official") or db.get("manufacturer"),
            "price": ex.get("price"), "release": ex.get("original_release_month") or ex.get("release_month"),
            "db_release": db.get("release_date"), "height": ex.get("height_mm"),
            "material": ex.get("material"), "sculptor": ex.get("sculptor"),
            "spec": ex.get("specifications"), "jan": ex.get("jan"),
            "images": [i["source_url"] for i in r["images"][:6]],
            "credit": r["images"][0]["attribution"] if r["images"] else "",
            "source": r["source_url"], "flags": r["flags"],
        })
    stats = {
        "total": len(items), "prev": staged_prev, "batch3": len(batch3),
        "cumulative": staged_prev + len(batch3),
        "targets": summary.get("targets"), "failures": len(summary.get("failures", [])),
        "corrections": len(corrections), "review": len(review),
        "remaining_outside": summary.get("remaining_outside"),
        "index_total": (summary.get("index") or {}).get("total_entries"),
        "index_with_number": (summary.get("index") or {}).get("with_number"),
    }
    data = json.dumps({"cards": cards, "stats": stats}, ensure_ascii=False)
    html = TEMPLATE.replace("__DATA__", data)
    out = ROOT / "preview5.html"
    out.write_text(html, encoding="utf-8")
    print(json.dumps({"preview": str(out), "bytes": out.stat().st_size,
                      "cards": len(cards), "stats": stats}, ensure_ascii=False, indent=1))


TEMPLATE = r"""<!DOCTYPE html>
<html lang="ko">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>피규어 박물관 — 도감 보강 3차 배치 미리보기</title>
<meta name="description" content="넨도로이드 2373번 이후 신작 구간 도감 보강 대표 항목과 누적 현황">
<link rel="stylesheet" href="https://cdn.jsdelivr.net/gh/orioncactus/pretendard@v1.3.9/dist/web/variable/pretendardvariable-dynamic-subset.min.css">
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Noto+Serif+KR:wght@600;700;900&family=IBM+Plex+Mono:wght@400;500;600&display=swap">
<style>
:root{--paper:#F3EFE6;--surface:#FBF9F3;--matte:#E9E2D0;--ink:#1B1710;--ink-2:#4A4438;--muted:#7A7261;--line:#D9D1BE;--accent:#B93A1F;--accent-ink:#FFF7EE;
--font-sans:"Pretendard Variable",Pretendard,"Noto Sans KR",system-ui,sans-serif;--font-serif:"Noto Serif KR","Nanum Myeongjo",serif;--font-mono:"IBM Plex Mono",ui-monospace,monospace;--wrap:1320px}
*{box-sizing:border-box}body{margin:0;background:var(--paper);color:var(--ink);font-family:var(--font-sans);font-size:15px;line-height:1.55}
a{color:inherit}button,input{font:inherit;color:inherit}
.wrap{max-width:var(--wrap);margin:0 auto;padding:0 24px}
.mono{font-family:var(--font-mono);font-size:12px;letter-spacing:.04em}
.eyebrow{font-family:var(--font-mono);font-size:11px;letter-spacing:.18em;text-transform:uppercase;color:var(--accent);font-weight:600}
.topbar{background:var(--ink);color:var(--paper)}
.topbar .wrap{display:flex;justify-content:space-between;gap:16px;padding-top:7px;padding-bottom:7px;font-family:var(--font-mono);font-size:11px;letter-spacing:.14em;text-transform:uppercase;flex-wrap:wrap}
.topbar .dot{color:#E0653F}
header{border-bottom:2px solid var(--ink)}
.masthead{display:flex;align-items:flex-end;gap:28px;padding:26px 0 18px;flex-wrap:wrap}
.logo{font-family:var(--font-serif);font-weight:900;font-size:44px;line-height:1}
.logo small{display:block;font-family:var(--font-mono);font-weight:500;font-size:11px;letter-spacing:.32em;color:var(--muted);margin-top:8px;text-transform:uppercase}
.hero{padding:36px 0 8px}
.hero h1{font-family:var(--font-serif);font-weight:900;font-size:clamp(28px,4.4vw,46px);line-height:1.18;margin:10px 0 12px}
.hero p{color:var(--ink-2);max-width:800px;margin:0}
.stats{display:grid;grid-template-columns:repeat(4,1fr);border-top:2px solid var(--ink);border-bottom:1px solid var(--line);margin:28px 0 0}
.stat{padding:16px 18px 14px;border-left:1px solid var(--line)}
.stat:first-child{border-left:none;padding-left:0}
.stat .num{font-family:var(--font-serif);font-weight:900;font-size:32px;line-height:1}
.stat .num em{font-style:normal;color:var(--accent)}
.stat .lab{font-family:var(--font-mono);font-size:11px;letter-spacing:.14em;text-transform:uppercase;color:var(--muted);margin-top:6px}
.progress{margin:22px 0 0}
.progress .bar{height:10px;background:var(--matte);border:1px solid var(--line)}
.progress .fill{height:100%;background:var(--accent)}
.progress .cap{display:flex;justify-content:space-between;font-family:var(--font-mono);font-size:11.5px;color:var(--muted);margin-top:6px;flex-wrap:wrap;gap:8px}
.searchbar{display:flex;gap:12px;align-items:center;margin:26px 0 4px;flex-wrap:wrap}
.searchbar input{flex:1;min-width:240px;background:var(--surface);border:1px solid var(--ink);border-radius:2px;padding:12px 14px;font-size:15px}
.searchbar input:focus{outline:2px solid var(--accent);outline-offset:1px}
section{padding:44px 0 8px}
.sec-head{display:flex;align-items:baseline;gap:18px;border-bottom:2px solid var(--ink);padding-bottom:12px;flex-wrap:wrap}
.sec-head h2{font-family:var(--font-serif);font-weight:900;font-size:30px;margin:0}
.sec-head .count{font-family:var(--font-mono);color:var(--accent);font-weight:600}
.sec-head p{margin:0;color:var(--muted);font-size:13.5px}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(240px,1fr));gap:28px 22px;margin-top:24px}
.card{display:flex;flex-direction:column}
.matte{background:var(--matte);padding:14px;position:relative}
.matte img.main{width:100%;aspect-ratio:1/1;object-fit:contain;display:block;background:#fff}
.badge{position:absolute;top:22px;left:22px;background:var(--accent);color:var(--accent-ink);font-family:var(--font-mono);font-size:10.5px;letter-spacing:.12em;padding:3px 8px;text-transform:uppercase}
.thumbs{display:flex;gap:6px;margin-top:8px}
.thumbs button{flex:1;padding:0;border:1px solid var(--line);background:#fff;cursor:pointer}
.thumbs button.on{border-color:var(--accent);box-shadow:inset 0 0 0 1px var(--accent)}
.thumbs img{width:100%;aspect-ratio:1/1;object-fit:cover;display:block}
.caption{padding-top:12px}
.caption .no{font-family:var(--font-mono);font-size:11px;letter-spacing:.1em;color:var(--accent);font-weight:600}
.caption h3{font-family:var(--font-serif);font-weight:700;font-size:17px;line-height:1.35;margin:4px 0 2px;word-break:keep-all}
.caption .orig{color:var(--muted);font-size:12.5px;word-break:break-word}
.meta{margin-top:10px;border-top:1px solid var(--line);font-size:13px}
.meta div{display:flex;justify-content:space-between;gap:12px;padding:5px 0;border-bottom:1px solid var(--line)}
.meta dt{color:var(--muted);font-family:var(--font-mono);font-size:11px;letter-spacing:.08em;text-transform:uppercase;padding-top:2px;white-space:nowrap}
.meta dd{margin:0;text-align:right;font-weight:600;word-break:keep-all}
.meta dd .before{color:var(--muted);text-decoration:line-through;font-weight:400;margin-right:6px}
.credit{margin-top:10px;color:var(--muted);font-size:11.5px;line-height:1.5}
.credit a{color:var(--accent);text-decoration:underline;text-underline-offset:2px}
.remain{display:grid;grid-template-columns:repeat(auto-fit,minmax(240px,1fr));gap:22px;margin-top:24px}
.remain article{border-top:2px solid var(--ink);padding-top:14px}
.remain h3{font-family:var(--font-serif);font-size:19px;margin:0 0 6px}
.remain p{margin:0;color:var(--ink-2);font-size:13.5px}
.remain .n{font-family:var(--font-mono);color:var(--accent);font-weight:600}
.empty{display:none;padding:36px 0;color:var(--muted);font-family:var(--font-serif);font-size:18px}
footer{margin-top:64px;border-top:2px solid var(--ink);padding:24px 0 44px;color:var(--muted);font-size:13px}
@media(max-width:760px){.stats{grid-template-columns:repeat(2,1fr)}.logo{font-size:36px}}
</style>
</head>
<body>
<div class="topbar"><div class="wrap"><span>Figure Museum <span class="dot">●</span> Collection Archive</span><span>Enrichment Batch 3 · 2026-12-15</span></div></div>
<header><div class="wrap masthead"><div class="logo">피규어 박물관<small>Figure Museum — Encyclopedia Enrichment</small></div></div></header>
<main class="wrap">
<div class="hero">
<div class="eyebrow">도감 보강 3차 배치 · 넨도로이드 2373번 이후 신작 구간</div>
<h1>공식 제원과 사진으로<br>소장품 기록을 채우는 중입니다</h1>
<p>goodsmile.com 공식 스토어 인덱스를 새로 구축해 신작 구간을 번호로 매칭했습니다. 아래 대표 항목은 사진 갤러리·제원·발매월 교정·출처 표기까지 실제로 수집된 데이터입니다. 전부 검수 대기 상태이며 자동 게시되지 않았습니다.</p>
<div class="stats" id="stats"></div>
<div class="progress"><div class="bar"><div class="fill" id="fill"></div></div><div class="cap" id="progressCap"></div></div>
<div class="searchbar"><input id="q" type="search" placeholder="이름·시리즈·번호로 검색 (예: 미쿠, 2400, figma)"><span class="mono" id="resultCount"></span></div>
</div>

<section>
<div class="sec-head"><h2>3차 배치 대표 항목</h2><span class="count" id="cardCount"></span><p>번호 구간에 고르게 선별 · 사진 썸네일을 눌러 갤러리 전환</p></div>
<div class="grid" id="grid"></div>
<div class="empty" id="empty">검색 결과가 없습니다.</div>
</section>

<section>
<div class="sec-head"><h2>남은 구간</h2><p>다음 배치에서 이어서 처리합니다</p></div>
<div class="remain" id="remain"></div>
</section>
</main>
<footer><div class="wrap"><span class="mono">Figure Museum</span> · 사진 출처는 각 카드에 표기했습니다. 권리자 요청 시 삭제합니다. 수집 데이터는 검수 후 반영됩니다.</div></footer>
<script>
const DATA = __DATA__;
const S = DATA.stats;
const fmt = n => (n==null?'—':Number(n).toLocaleString('ko-KR'));
document.getElementById('stats').innerHTML = [
 [fmt(S.total),'전체 소장품'],[fmt(S.prev),'1·2차 보강 완료'],
 [fmt(S.batch3),'3차 배치 보강'],['<em>'+fmt(S.cumulative)+'</em>','누적 보강']
].map(([n,l])=>`<div class="stat"><div class="num">${n}</div><div class="lab">${l}</div></div>`).join('');
const pct = S.total? (S.cumulative/S.total*100):0;
document.getElementById('fill').style.width = pct.toFixed(1)+'%';
document.getElementById('progressCap').innerHTML =
 `<span>누적 보강 ${fmt(S.cumulative)} / ${fmt(S.total)}점 (${pct.toFixed(1)}%)</span>`+
 `<span>공식 인덱스 ${fmt(S.index_total)}건 (번호 보유 ${fmt(S.index_with_number)})</span>`+
 `<span>발매일 교정 후보 ${fmt(S.corrections)}건 · 건별 검수 ${fmt(S.review)}건</span>`;
const PLACEHOLDER = 'data:image/svg+xml;utf8,'+encodeURIComponent('<svg xmlns="http://www.w3.org/2000/svg" width="600" height="600"><rect width="600" height="600" fill="#E9E2D0"/><text x="300" y="300" font-family="serif" font-size="28" fill="#7A7261" text-anchor="middle">이미지 준비 중</text></svg>');
function esc(s){return String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]))}
function row(k,v){return v?`<div><dt>${k}</dt><dd>${v}</dd></div>`:''}
function card(c){
 const imgs = c.images.length?c.images:[PLACEHOLDER];
 const release = c.release ? ((c.db_release&&!c.db_release.startsWith(c.release))?`<span class="before">${esc(c.db_release)}</span>`:'')+esc(c.release) : '';
 return `<article class="card" data-search="${esc((c.name+' '+c.english+' '+c.series+' '+c.line+' '+c.number+' '+c.uid).toLowerCase())}">
 <div class="matte"><span class="badge">검수 대기</span><img class="main" src="${esc(imgs[0])}" alt="${esc(c.name||c.english)}" loading="lazy" onerror="this.onerror=null;this.src='${PLACEHOLDER}'">
 <div class="thumbs">${imgs.map((u,i)=>`<button type="button" class="${i?'':'on'}" aria-label="사진 ${i+1}"><img src="${esc(u)}" alt="" loading="lazy" onerror="this.onerror=null;this.src='${PLACEHOLDER}'"></button>`).join('')}</div></div>
 <div class="caption"><div class="no">${esc(c.line)} ${esc(c.number)} · uid ${c.uid}</div>
 <h3>${esc(c.name||c.english)}</h3><div class="orig">${esc(c.english||'')}</div>
 <dl class="meta">
 ${row('시리즈',esc(c.series))}${row('제조사',esc(c.manufacturer))}
 ${row('공식가',c.price?'¥'+fmt(c.price):'')}${row('발매월',release)}
 ${row('크기',c.height?c.height+'mm':'')}${row('소재',esc(c.material))}
 ${row('원형',esc(c.sculptor))}${row('JAN',esc(c.jan))}
 </dl>
 <p class="credit">${esc(c.credit)} · <a href="${esc(c.source)}" target="_blank" rel="noopener">공식 페이지</a></p>
 </div></article>`;
}
const grid=document.getElementById('grid');
grid.innerHTML=DATA.cards.map(card).join('');
document.getElementById('cardCount').textContent=DATA.cards.length+'점 표시';
grid.addEventListener('click',e=>{
 const btn=e.target.closest('.thumbs button'); if(!btn)return;
 const cardEl=btn.closest('.card'); const img=btn.querySelector('img');
 cardEl.querySelector('img.main').src=img.src;
 cardEl.querySelectorAll('.thumbs button').forEach(b=>b.classList.toggle('on',b===btn));
});
const remain=[
 ['구작 누락 · figma SP/EX', S.remaining_outside, '아카이브와 신 사이트 인덱스 양쪽에서 번호 매칭이 안 된 항목입니다. 이름 매칭과 수동 검수로 처리합니다.'],
 ['번호 없는 항목','1,365','넨도로이드 972점과 스케일 315점 등입니다. 스케일·기타 카테고리 인덱스를 추가한 뒤 이름+시리즈로 매칭합니다.'],
 ['발매일 일괄 교정', S.corrections, '플레이스홀더 발매일을 공식 초판월로 바꾸는 후보입니다. 일괄 승인 후 반영합니다.'],
 ['건별 검수', S.review, '재판 이력·제조사·크기 불일치 등 판단이 필요한 항목만 분리했습니다.']
];
document.getElementById('remain').innerHTML=remain.map(([t,n,p])=>
 `<article><h3>${esc(t)} <span class="n">${fmt(n)}건</span></h3><p>${esc(p)}</p></article>`).join('');
const q=document.getElementById('q'), empty=document.getElementById('empty'), rc=document.getElementById('resultCount');
function applySearch(){
 const term=q.value.trim().toLowerCase(); let shown=0;
 grid.querySelectorAll('.card').forEach(el=>{
  const ok=!term||el.dataset.search.includes(term);
  el.style.display=ok?'':'none'; if(ok)shown++;
 });
 empty.style.display=shown?'none':'block';
 rc.textContent=term?shown+'건 검색됨':'';
}
q.addEventListener('input',applySearch);
</script>
</body>
</html>
"""

if __name__ == "__main__":
    main()
