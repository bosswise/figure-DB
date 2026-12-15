#!/usr/bin/env python3
"""preview7.html 생성: 실제 Supabase 연결 회원가입·로그인·컬렉션 테스트 페이지.
assets/member.js를 그대로 인라인해 실제 사이트와 같은 코드로 테스트한다.
사용법: python3 scripts/make_preview7.py
"""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
cfg = json.loads((ROOT / "config" / "supabase.json").read_text(encoding="utf-8"))
member_js = (ROOT / "assets" / "member.js").read_text(encoding="utf-8")
items = {it["uid"]: it for it in json.loads((ROOT / "data" / "items.json").read_text(encoding="utf-8"))}

SAMPLE_UIDS = [1, 2, 3, 1401, 2750]
cards = []
for uid in SAMPLE_UIDS:
    it = items[uid]
    img = (it.get("available_images") or [None])[0]
    stem = Path(img).stem if img else ""
    matte = (f'<span class="matte"><img loading="lazy" src="optimized_images/thumb/{stem}.webp" alt="{it["character"]}"></span>'
             if stem else '<span class="matte"><span class="noimg">이미지 준비 중</span></span>')
    cards.append(f"""<div class="card">{matte}<span class="body">
<span class="meta-row"><span class="no">No.{uid}</span><span>{it['series']}</span></span>
<h4>{it['character']}</h4><span class="maker">{it['manufacturer']}</span>
<span class="my-card-actions" data-figure-actions="{uid}"></span></span></div>""")

html = f"""<!DOCTYPE html>
<html lang="ko"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>회원 시스템 테스트 - 피규어 박물관</title>
<link rel="stylesheet" href="https://cdn.jsdelivr.net/gh/orioncactus/pretendard@v1.3.9/dist/web/variable/pretendardvariable-dynamic-subset.min.css">
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Noto+Serif+KR:wght@600;700;900&family=IBM+Plex+Mono:wght@400;500;600&display=swap">
<link rel="stylesheet" href="assets/style.css">
<script>document.documentElement.dataset.theme=localStorage.getItem('theme')||(matchMedia('(prefers-color-scheme: dark)').matches?'dark':'light')</script>
<style>
.preview-note{{background:var(--matte);border-left:3px solid var(--accent);padding:14px 16px;margin:24px 0;color:var(--ink-2);line-height:1.7}}
.status-box{{border:1px solid var(--line-strong);background:var(--surface);padding:18px 20px;margin:24px 0}}
.status-box h2{{font-family:var(--font-serif);margin:0 0 10px;font-size:20px}}
.status-line{{font-family:var(--font-mono);font-size:13px;margin:4px 0}}
.status-line b.ok{{color:var(--olive)}} .status-line b.bad{{color:var(--accent)}}
.steps{{line-height:1.85;color:var(--ink-2)}}
.steps code{{background:var(--matte);padding:1px 6px;font-family:var(--font-mono);font-size:13px}}
.big-actions{{display:flex;gap:12px;flex-wrap:wrap;margin:20px 0}}
.big-actions .btn{{padding:14px 26px;font-size:16px}}
</style>
</head><body>
<div class="topbar"><div class="wrap"><span>Figure Museum <span class="dot">●</span> Membership Test</span><span>실제 Supabase 연결</span></div></div>
<header><div class="wrap masthead">
<a class="logo" href="#">피규어 박물관<small>Membership Preview</small></a>
<nav class="main"><a href="#test">가입 테스트</a><a href="#figures">컬렉션 테스트</a></nav>
<span class="auth-slot" data-auth-slot data-prefix=""></span>
<button class="theme-btn" type="button" onclick="var t=document.documentElement.dataset.theme==='dark'?'light':'dark';localStorage.setItem('theme',t);document.documentElement.dataset.theme=t">다크 모드</button>
</div></header>
<main class="wrap">
<section style="padding-top:36px">
<span class="eyebrow">Membership · Phase 1</span>
<h1 style="font-family:var(--font-serif);font-weight:900;font-size:clamp(28px,3.4vw,42px);margin:10px 0 12px">회원가입·컬렉션 실연결 테스트</h1>
<p style="color:var(--ink-2);max-width:44em">이 페이지는 데모가 아니라 실제 Supabase 프로젝트에 연결돼 있습니다. 여기서 가입하면 실제 회원 데이터가 만들어집니다. 사이트 본체와 같은 코드(assets/member.js)를 그대로 사용합니다.</p>

<div class="status-box" id="statusBox">
<h2>연결 상태</h2>
<p class="status-line">Supabase 연결: <b id="stConn">확인 중…</b></p>
<p class="status-line">회원 테이블(profiles/collections/wishlist): <b id="stTables">확인 중…</b></p>
<p class="status-line">로그인 상태: <b id="stAuth">확인 중…</b></p>
<p class="status-line">내 컬렉션: <b id="stMine">-</b></p>
</div>

<div class="preview-note" id="sqlGuide" hidden>
<b>먼저 테이블을 만들어야 합니다.</b> 지금은 회원 테이블이 없어 가입·로그인이 동작하지 않습니다.
<ol class="steps">
<li>Supabase 대시보드에서 프로젝트를 엽니다.</li>
<li>왼쪽 메뉴 <b>SQL Editor</b> → <b>New query</b>를 누릅니다.</li>
<li><code>supabase/schema.sql</code> 파일 전체를 복사해 붙여넣고 <b>Run</b>을 누릅니다. (한 번만 실행하면 되고, 다시 실행해도 안전합니다.)</li>
<li>왼쪽 메뉴 <b>Table Editor</b>에 profiles / collections / wishlist 3개 테이블이 보이면 성공입니다.</li>
<li>이 페이지를 새로고침하면 아래 가입 테스트를 진행할 수 있습니다.</li>
</ol>
</div>

<h2 id="test" style="font-family:var(--font-serif);font-size:24px;margin-top:36px">1. 가입·로그인 테스트</h2>
<p style="color:var(--ink-2);line-height:1.75">아래 버튼으로 회원가입을 해 보세요. 이메일 인증이 켜져 있으면(기본값) 가입 후 인증 메일이 발송되고, 메일 속 링크를 눌러야 로그인이 됩니다. 메일이 안 보이면 스팸함을 확인하세요. 인증 메일 발송 한도가 낮아 여러 번 연속 가입하면 잠시 막힐 수 있습니다.</p>
<div class="big-actions">
<button type="button" class="btn primary" data-auth-open="signup">회원가입 하기</button>
<button type="button" class="btn" data-auth-open="login">로그인 하기</button>
</div>

<h2 id="figures" style="font-family:var(--font-serif);font-size:24px;margin-top:40px">2. 보유·위시 표시 테스트</h2>
<p style="color:var(--ink-2)">로그인한 뒤 아래 피규어에서 보유 표시와 위시리스트 버튼을 눌러 보세요. 다시 누르면 해제됩니다. 실제 사이트에서는 모든 상세 페이지에 이 버튼이 붙고, 마이페이지에서 내 목록을 볼 수 있습니다.</p>
<div class="grid my-grid">{''.join(cards)}</div>
</section>
</main>
<footer><div class="wrap">
<span class="flogo">피규어 박물관</span>
<span>회원 시스템 1차 미리보기 · 실제 Supabase 연결<br>약관·개인정보처리방침은 빌드 산출물의 terms.html / privacy.html 참고</span>
</div></footer>
<script>window.FM_SUPABASE={json.dumps({"url": cfg["supabase_url"].rstrip("/"), "key": cfg["supabase_publishable_key"]})};</script>
<script>
{member_js}
</script>
<script>
function setStatus() {{
  var conn = document.getElementById('stConn');
  var tables = document.getElementById('stTables');
  var auth = document.getElementById('stAuth');
  var mine = document.getElementById('stMine');
  if (!window.FM || !FM.client) {{ conn.textContent = '연결 실패 (인터넷 확인)'; conn.className = 'bad'; return; }}
  conn.textContent = '연결됨'; conn.className = 'ok';
  if (FM.tablesReady === true) {{ tables.textContent = '준비됨'; tables.className = 'ok'; document.getElementById('sqlGuide').hidden = true; }}
  else if (FM.tablesReady === false) {{ tables.textContent = '아직 없음 — schema.sql 실행 필요'; tables.className = 'bad'; document.getElementById('sqlGuide').hidden = false; }}
  else {{ tables.textContent = '확인 불가'; }}
  if (FM.user) {{
    auth.textContent = FM.displayName() + '님 로그인 중 (' + (FM.user.email || '') + ')'; auth.className = 'ok';
    mine.textContent = '보유 ' + FM.owned.size + '점 · 위시리스트 ' + FM.wish.size + '점';
  }} else {{
    auth.textContent = '로그인 안 됨'; auth.className = '';
    mine.textContent = '로그인 후 표시됩니다';
  }}
}}
if (window.FM) {{
  FM.ready.then(setStatus).catch(setStatus);
  FM.onAuth(setStatus);
  document.addEventListener('fm:collection-changed', setStatus);
}}
</script>
</body></html>
"""

out = ROOT / "preview7.html"
out.write_text(html, encoding="utf-8")
print(out, len(html.encode("utf-8")), "bytes")
