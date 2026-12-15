#!/usr/bin/env python3
"""preview15.html 생성: 승인·반영 완료된 보강 상세 대표 12건 + 변경 요약.

사용자 승인(2026-12-16)으로 확정된 data/enrichment_approved.json 1,211건을
실제 detail_page()로 렌더링한다. 발매일 교정 1,738건은 시트에 반영 완료.
"""
import html, json, os, sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
os.environ["ENRICHMENT_APPROVED_PATH"] = str(ROOT / "data" / "enrichment_approved.json")
sys.path.insert(0, str(ROOT))
import build  # noqa: E402

DATA = ROOT / "data"
items = {it["uid"]: it for it in json.loads((DATA / "items.json").read_text(encoding="utf-8"))}
cfg = json.loads((ROOT / "config" / "site_config.json").read_text(encoding="utf-8"))
summary = json.loads((DATA / "enrichment_apply_dryrun_summary.json").read_text(encoding="utf-8"))
applied = json.loads((DATA / "release_corrections_applied.json").read_text(encoding="utf-8"))
sim = build.ENRICHMENT

# 대표 12건: 라인 다양성 우선, 사진·제원 풍부한 순
by_line = defaultdict(list)
for rec in sim.values():
    score = (len(rec["images"]), sum(1 for v in rec["official"].values() if v))
    by_line[rec["line"]].append((score, rec["uid"]))
picked, seen_lines = [], set()
for line in sorted(by_line, key=lambda l: -len(by_line[l])):
    best = sorted(by_line[line], reverse=True)[0][1]
    picked.append(best); seen_lines.add(line)
    if len(picked) >= 8:
        break
rest = sorted((uid for uid in sim if uid not in picked),
              key=lambda u: -(len(sim[u]["images"])))[:12 - len(picked)]
picked += rest

by_series = defaultdict(list)
for it in items.values():
    by_series[it["series"]].append(it)

def render(uid):
    it = items[uid]
    return build.detail_page(it, by_series, cfg, uid - 1 or None,
                             uid + 1 if uid < max(items) else None, total=len(items))

# 용량 측정: 같은 12건을 보강 없이/있이 렌더링해 HTML 증가량 실측
with_enrich = {uid: render(uid) for uid in picked}
saved = build.ENRICHMENT
build.ENRICHMENT = {}
without = {uid: render(uid) for uid in picked}
build.ENRICHMENT = saved
delta_each = [len(with_enrich[u].encode()) - len(without[u].encode()) for u in picked]
avg_delta = sum(delta_each) / len(delta_each)

dist_bytes = sum(p.stat().st_size for p in (ROOT / "dist").rglob("*") if p.is_file())
webp = [p for p in (ROOT / "dist").rglob("*.webp")]
pair_avg = sum(p.stat().st_size for p in webp) / (len(webp) / 2)  # 썸네일+상세 쌍 평균
sim_imgs_capped3 = sum(min(3, len(r["images"])) for r in sim.values())
all_staged_imgs = 0
for b in (1, 2, 3, 4, 5):
    for l in open(DATA / f"enrichment_batch{b}.jsonl", encoding="utf-8"):
        all_staged_imgs += min(3, len(json.loads(l).get("images") or []))

def mb(n): return f"{n / 1e6:.1f}MB"

rc = summary["release_corrections"]
cls = summary["classification"]
frames = ""
for uid in picked:
    page = with_enrich[uid]
    page = (page.replace("../assets/", "assets/").replace("../images/", "dist/images/")
            .replace("../index.html", "#").replace('src="assets/member', 'src="assets/member'))
    # 미리보기에서는 회원 스크립트 제외 (CDN 로드 방지)
    import re
    page = re.sub(r'<script src="assets/member[^<]*</script>', "", page)
    it, rec = items[uid], sim[uid]
    frames += f"""<section class="case">
<h2>No.{uid} {html.escape(it['character'] or '')}
<span class="badge">{html.escape(rec['line'] or '')}</span>
<span class="badge">공식 사진 {len(rec['images'])}장</span>
<span class="badge">HTML +{len(with_enrich[uid].encode()) - len(without[uid].encode()):,}B</span></h2>
<iframe title="No.{uid} 상세 미리보기" srcdoc="{html.escape(page, quote=True)}"></iframe>
</section>"""

out = f"""<!DOCTYPE html>
<html lang="ko"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>도감 보강 반영 완료 — 피규어 박물관</title>
<link rel="stylesheet" href="https://cdn.jsdelivr.net/gh/orioncactus/pretendard@v1.3.9/dist/web/variable/pretendardvariable-dynamic-subset.min.css">
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Noto+Serif+KR:wght@600;700;900&family=IBM+Plex+Mono:wght@400;500;600&display=swap">
<link rel="stylesheet" href="assets/style.css">
<style>
body{{background:var(--paper);color:var(--ink)}}
.wrap13{{max-width:1180px;margin:auto;padding:36px 20px 70px}}
h1{{font-family:var(--font-serif);font-weight:900;font-size:clamp(28px,4vw,44px);margin:8px 0}}
.eyebrow13{{font-family:var(--font-mono);letter-spacing:.14em;color:var(--accent);font-size:12px;font-weight:600}}
table{{border-collapse:collapse;width:100%;margin:14px 0 26px;background:var(--surface)}}
td,th{{border:1px solid var(--line);padding:10px 12px;text-align:left;vertical-align:top}}
th{{font-family:var(--font-mono);font-size:12px;letter-spacing:.08em}}
.case{{margin:34px 0}}
.case h2{{font-family:var(--font-serif);font-size:22px}}
.badge{{font-family:var(--font-mono);font-size:11px;border:1px solid var(--line-strong);padding:2px 8px;border-radius:var(--radius);vertical-align:middle}}
iframe{{width:100%;height:980px;border:1px solid var(--line-strong);background:var(--paper)}}
.note{{color:var(--muted);line-height:1.7}}
</style></head><body><main class="wrap13">
<p class="eyebrow13">FIGURE MUSEUM · ENRICHMENT APPLIED</p>
<h1>도감 보강 반영 완료</h1>
<p class="note">사용자 승인으로 자동 확정 {len(sim):,}건의 공식 제원·사진 갤러리가 상세 페이지에
반영됐고, 발매일 교정 {applied['verified_ok']:,}건이 시트에 실제로 쓰였습니다(검증 통과, 다른 셀 변경 0).
검수 목록 내 1,177건은 미결정으로 남아 있습니다. 공식 사진은 출처 표기와 함께 공식 URL에서 직접 불러옵니다.</p>
<p><input id="q" type="search" placeholder="대표 항목 검색 (캐릭터·라인)" style="width:100%;max-width:420px;padding:10px 12px;border:1px solid var(--line-strong);background:var(--surface);color:var(--ink)"></p>

<h2>반영 요약</h2>
<table>
<tr><th>항목</th><th>결과</th></tr>
<tr><td>스테이징 총량</td><td>{summary['staging_total']:,}건 (자동 확정·반영 {len(sim):,}건 · 검수 목록 내 미결정 {cls['undecided_in_review']:,}건 · 미스테이징 검수 {summary['review_not_staged']}건)</td></tr>
<tr><td>발매일 일괄 교정 (반영 완료)</td><td>셀 변경 <b>{applied['verified_ok']:,}건 검증 통과</b> — 플레이스홀더 교정 {rc['bulk_by_kind']['placeholder_correction']:,}건 + 빈칸 채움 {rc['bulk_by_kind']['fill_blank']:,}건, 시트 {rc['sheet_column']}열에 {rc['new_value_format']} 형식. 충돌 교정 {rc['by_kind']['conflict_correction']}건은 건별 확인 대상으로 제외. 현재값이 스테이징 시점과 달라진 건 0건.</td></tr>
<tr><td>백업·기록</td><td>data/sheet_before_release_correction.json · Drive 복사본 "FIGURE-DB 백업 2026-12-16 발매일교정 전" · data/release_corrections_applied.json</td></tr>
<tr><td>상세 HTML 증가</td><td>대표 12건 실측 평균 +{avg_delta:,.0f}B/페이지 → 자동 확정 후보 {len(sim):,}건 반영 시 약 {mb(avg_delta * len(sim))}, 스테이징 전체 {summary['staging_total']:,}건이면 약 {mb(avg_delta * summary['staging_total'])}</td></tr>
<tr><td>게시본 용량</td><td>현재 dist {mb(dist_bytes)} (GitHub Pages 제한 1GB). 공식 사진 핫링크 방식이면 사진 용량 증가 0. 로컬 WebP로 항목당 최대 3장 복사하면 쌍 평균 {pair_avg/1024:.1f}KB 기준 자동 확정 후보분 +{mb(sim_imgs_capped3 * pair_avg)} (총 {mb(dist_bytes + sim_imgs_capped3 * pair_avg)}), 스테이징 전체 +{mb(all_staged_imgs * pair_avg)} (총 {mb(dist_bytes + all_staged_imgs * pair_avg)}) — 기존 사진과 병행 추가 기준이라 교체 방식이면 더 줄어듭니다.</td></tr>
</table>
<p class="note">남은 것: 검수 목록 내 미결정 1,177건과 충돌 교정 108건은 review.html에서
결정하면 같은 파이프라인으로 반영할 수 있습니다. 공개 사이트 반영은 교체 zip push 후입니다.</p>

{frames}
<script>
document.getElementById('q').addEventListener('input',function(e){{
  var q=e.target.value.trim().toLowerCase();
  document.querySelectorAll('.case').forEach(function(el){{
    el.style.display=el.querySelector('h2').textContent.toLowerCase().includes(q)?'':'none';
  }});
}});
</script>
</main></body></html>"""

(ROOT / "preview15.html").write_text(out, encoding="utf-8")
print(f"preview15.html cases={len(picked)} uids={picked}")
print(f"avg_html_delta={avg_delta:.0f}B dist={mb(dist_bytes)} pair_avg={pair_avg/1024:.1f}KB")
print(f"sim_imgs_capped3={sim_imgs_capped3} all_staged_imgs_capped3={all_staged_imgs}")
