#!/usr/bin/env python3
"""사용자 확인용 단일 미리보기 HTML 생성: 목록 + 상세(시로/이미지 없음) + 굿스마일 검수 카드."""
import html, json
from pathlib import Path
from urllib.parse import quote

ROOT = Path(__file__).resolve().parent.parent
items = json.loads((ROOT / "data" / "items.json").read_text(encoding="utf-8"))
by_uid = {it["uid"]: it for it in items}
candidates = [json.loads(l) for l in
              (ROOT / "data" / "candidates_sample_goodsmile.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
rin = candidates[0]

def esc(s): return html.escape(str(s if s is not None else ""), quote=True)
def img_src(it, kind="thumb"):
    avail = it.get("available_images", it["images"])
    if not avail:
        return None
    stem = Path(avail[0]).stem
    webp = ROOT / "optimized_images" / kind / (stem + ".webp")
    if webp.exists():
        return "optimized_images/" + kind + "/" + quote(stem + ".webp")
    return "../extracted/figure-DB-main/images/" + quote(avail[0])
def price(it):
    return f"{it['original_price']:,}원" if it.get("original_price") is not None else "미기록"
def card(it):
    src = img_src(it)
    thumb = f'<img src="{src}" alt="{esc(it["character"])}">' if src else "이미지 준비 중"
    return (f'<a class="card" href="dist/figures/{it["uid"]}.html"><div class="thumb">{thumb}</div>'
            f'<div class="body"><div class="name">{esc(it["character"])}</div>'
            f'<div class="meta">{esc(it["manufacturer"])} · {esc(it["series"])}</div>'
            f'<div class="price">{price(it)}</div><div class="meta">기록가 · No.{it["uid"]}</div></div></a>')

sample_uids = [1, 2, 3, 4, 5, 6, 7, 8, 1401, 2750, 654, 655]
grid = "".join(card(by_uid[u]) for u in sample_uids if u in by_uid)
shiro, noimg = by_uid[1401], by_uid[1312]
warnings = "".join(f"<li>{esc(w)}</li>" for w in rin["extraction_warnings"])
f = rin["fields"]

page = f"""<!DOCTYPE html>
<html lang="ko"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>피규어 박물관 재구축 미리보기</title>
<link rel="stylesheet" href="assets/style.css">
<style>.section{{margin:36px 0}}.badge{{display:inline-block;background:var(--chip);border-radius:999px;padding:3px 10px;font-size:.82rem}}
.review{{background:var(--card);border:1px solid var(--line);border-radius:14px;padding:18px}}</style>
</head><body>
<header><div class="wrap top"><span class="logo">피규어 박물관</span>
<span class="sub">재구축 미리보기 · 상세 주소 /figures/&lt;uid&gt;.html · 총 {len(items):,}점</span></div></header>
<main class="wrap">
<section class="section"><h2>목록 화면 샘플</h2>
<p class="notice">검색·제조사/시리즈/카테고리/연도 필터·정렬·페이지네이션은 실제 목록(dist/index.html)에 있습니다. 아래 카드를 누르면 상세로 갑니다.</p>
<div class="grid">{grid}</div></section>

<section class="section"><h2>상세 화면 샘플 — uid 1401 시로</h2>
<p class="notice">옛 주소 items/1400.html 은 이 페이지(/figures/1401.html)로 리다이렉트됩니다. 예전에는 하루노 사쿠라가 열렸습니다.</p>
<div class="detail"><section class="gallery"><img class="main" src="{img_src(shiro, 'full')}" alt="{esc(shiro['character'])}"></section>
<section><h1>{esc(shiro['character'])}</h1>
<table class="info">
<tr><th>제조사</th><td>{esc(shiro['manufacturer'])}</td></tr>
<tr><th>시리즈</th><td>{esc(shiro['series'])}</td></tr>
<tr><th>기록가</th><td>{price(shiro)} (실시간 시세 아님)</td></tr>
<tr><th>등록 번호</th><td>No.{shiro['uid']}</td></tr></table>
<p><a class="shop" href="dist/figures/1401.html">실제 상세 페이지 열기</a></p></section></div></section>

<section class="section"><h2>이미지 없는 항목 샘플 — uid 1312</h2>
<div class="detail"><section><div class="placeholder">이미지 준비 중입니다.<br>사진을 제보해 주시면 감사하겠습니다.</div></section>
<section><h1>{esc(noimg['character'])}</h1>
<table class="info"><tr><th>제조사</th><td>{esc(noimg['manufacturer'])}</td></tr>
<tr><th>시리즈</th><td>{esc(noimg['series'])}</td></tr>
<tr><th>기록가</th><td>{price(noimg)}</td></tr>
<tr><th>등록 번호</th><td>No.{noimg['uid']}</td></tr></table>
<p class="notice">이미지가 없어도 상세 페이지는 존재하고, 나중에 사진이 채워져도 번호와 주소는 바뀌지 않습니다.</p>
<p><a class="shop" href="dist/figures/1312.html">실제 상세 페이지 열기</a></p></section></div></section>

<section class="section"><h2>굿스마일 자동 등록 검수 카드 샘플</h2>
<div class="review"><span class="badge">검수 대기 · proposed uid {rin['proposed_uid']}</span>
<h3>{esc(f['character'])}</h3>
<table class="info">
<tr><th>제조사</th><td>{esc(f['manufacturer'])}</td></tr>
<tr><th>시리즈</th><td>{esc(f['series'])}</td></tr>
<tr><th>크기</th><td>{esc(f['scale'])}mm</td></tr>
<tr><th>영문명</th><td>{esc(f['english_name'])}</td></tr>
<tr><th>중복 검사</th><td>{esc(rin['dedupe']['verdict'])} (기존 {len(items):,}행과 겹침 없음)</td></tr>
<tr><th>출처</th><td>{esc(rin['source']['url'])}</td></tr></table>
<p><strong>검수에서 정할 것</strong></p><ul>{warnings}</ul>
<p class="notice">승인 전에는 게시되지 않습니다. 공식 사진은 복사하지 않고 출처만 기록한 상태입니다.</p>
</div></section>
</main>
<footer><div class="wrap">로컬 미리보기입니다. 운영 시트·GitHub·도메인은 아직 건드리지 않았습니다.</div></footer>
</body></html>
"""
(ROOT / "preview.html").write_text(page, encoding="utf-8")
print("preview.html written", len(page), "bytes")
