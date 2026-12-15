import json, re, html, csv, pathlib
ROOT=pathlib.Path(__file__).resolve().parent.parent
RATES={'JPY':8.274,'USD':1341.9036,'CNY':200.4337}
RATE_ASOF='2026-12-15 (Finnhub JPY/KRW·exchangerates.org.uk USD/KRW·CNY/KRW 스냅샷)'
# candidate_id: (character_ko, series_ko, category, position, flags)
KO={
'2b55852e5e7b4ca2':('붕괴스타레일 모데이 Springy 치비 피규어','붕괴: 스타레일','Game','Mini',[]),
'007089bff4fa2668':('몬스터헌터 아이루 "키트 T." & 가루크 "퍼프 R." 미니 트레이딩 피규어','몬스터 헌터','Game','Mini',['미스터리 박스 단위 가격 — 단품/세트 구성 확인 필요','캐릭터 별칭 한국어 표기 확정 필요']),
'0530545d1e66b478':('아주르 프로밀리아 심포리아 1/7','아주르 프로밀리아','Game','Scale',['시리즈 국내 정식 표기 확인 필요']),
'209229385070b892':('붕괴스타레일 아낙사고라스 Springy 치비 피규어','붕괴: 스타레일','Game','Mini',[]),
'796f8cfc802f2f90':('벽람항로 차파예프 「백기병의 선율」Ver. 1/7','벽람항로 (아주르 레인)','Game','Scale',['부제 번역 제안 — 원문 Melody of the White Cavalier 병기']),
'06710237665a998e':('붕괴스타레일 파이논 1/7','붕괴: 스타레일','Game','Scale',[]),
'2cd7e39b47f70a80':('벽람항로 폴라 & 자라 1/7','벽람항로 (아주르 레인)','Game','Scale',['RN 접두 표기 생략 제안 — 확정 필요']),
'6f40bfa8cf2ca52a':('요스가노소라 카스가노소라 -Elegant China Style- 1/7','요스가노소라','Anime','Scale',['부제 원문 유지 제안']),
'13dd8da043444928':('우마무스메 오르페브르 1/7','우마무스메','Game','Scale',[]),
'58f78a279a7490e4':('우마무스메 젠틸돈나 1/7','우마무스메','Game','Scale',[]),
'fc57134e31fd50d3':('타코피의원죄 쿠제시즈카 & 키라라자카마리나 1/7','타코피의 원죄','Anime','Scale',['雲母坂 한국어 독음 확정 필요']),
'9179f26a30de24f6':('4.5짱 메구리네루카 바다의 마녀 ver.','메구리네 루카','VOCALOID','Scale',[]),
'2847ab2276f2fb57':('nazoQ 누들스토퍼 사쿠라미쿠 ','하츠네미쿠','VOCALOID','Noodle Stopper',['컴플리트BOX 단위 가격']),
'6a637e0debdad28d':('명일방주 미즈키 1/7','명일방주','Game','Scale',[]),
'3c35c1b46b1b711d':('붕괴스타레일 히아킨시아 Springy 치비 피규어','붕괴: 스타레일','Game','Mini',['Hyacinthia 한국어 표기 확정 필요']),
'da77be731849c409':('젠레스존제로 우키나미유즈하 1/7','젠레스 존 제로','Game','Scale',[]),
'663cfe92ac8c6c16':('명일방주: 엔드필드 페리카 Cuties 시리즈','명일방주: 엔드필드','Game','Mini',['신규 시리즈 표기 확정 필요']),
'4a66c99f66a001d6':('명일방주 슈바르츠 Gala Night Ver. 1/7','명일방주','Game','Scale',[]),
'a1c9d1034915fa05':('명일방주 W Gala Night Ver. 1/7','명일방주','Game','Scale',[]),
'6a8a86a01aa53f84':('nazoQ 누들스토퍼 사쿠라미쿠 ','하츠네미쿠','VOCALOID','Noodle Stopper',['단품(피스) 단위 가격 — 컴플리트BOX와 별도 행 유지 여부 확정 필요']),
'e8fa26056a07ac5c':('스즈미야하루히의우울 스즈미야하루히 1/7','스즈미야 하루히의 우울','Anime','Scale',[]),
'2da1f9c1b0258ca1':('마녀의여행 일레이나 블룸 ver. 1/7','마녀의 여행','Anime','Scale',[]),
}
summary=json.load(open(ROOT/'data/candidates_summary_2026-12-16.json'))
ready_ids=[c['candidate_id'] for c in summary['candidates'] if c['readiness']=='검수 가능']
cands={json.loads(l)['candidate_id']:json.loads(l) for l in open(ROOT/'data/candidates.jsonl')}
items=json.load(open(ROOT/'data/items.json')); max_uid=max(i['uid'] for i in items)
rows=[]; proposals=[]
for idx,cid in enumerate(ready_ids):
    d=cands[cid]; f,e=d['fields'],d['extracted']
    char,series,cat,pos,flags=KO[cid]
    rel=None
    for w in d.get('extraction_warnings',[]):
        m=re.search(r'(20\d\d-\d\d)',w)
        if m and ('발매월' in w or '발송 예정' in w): rel=m.group(1)
    price=e.get('price'); cur=e.get('price_currency')
    krw=round(price*RATES[cur]/100)*100 if price and cur in RATES else None
    uid=max_uid+1+idx
    imgs=d['images'][:3]
    attribution=imgs[0].get('attribution','') if imgs else ''
    memo=f"환산 참고가(공식가 {price:,} {cur}, 환율 기준일 {RATE_ASOF}, 100원 단위 반올림). 국내 정식가 아님. 발매 {rel} 예정(월 단위). {attribution}"
    row={'uid_제안':uid,'candidate_id':cid,'manufacturer':f['manufacturer'],'series':series,'character':char,
    'scale':f.get('scale'),'original_price':krw,'limited':'','position':pos,
    'image':imgs[0]['source_url'] if imgs else '','memo':memo,'category':cat,'image_page':len(imgs),
    'real_name':char,'year':rel,'search_name(매니아)':char,'search_name(매니아price)':'','live_price':'',
    'search_name(매니아engine)':'','제휴링크':f'https://bosswise.github.io/figure-DB/figures/{uid}.html',
    '기증자 명단':'','영어 피규어 이름':f.get('english_name') or f.get('character')}
    rows.append(row)
    proposals.append({'candidate_id':cid,'status':'pending_review','proposed_uid':uid,
    'proposed':{'character_ko':char,'series_ko':series,'manufacturer':f['manufacturer'],'category':cat,'position':pos},
    'price_proposal':{'basis':'converted_reference','official_price':price,'official_currency':cur,
    'krw_converted_reference':krw,'exchange_rate_krw_per_unit':RATES.get(cur),'rate_asof':RATE_ASOF,
    'rounding':'100원 단위 반올림','kr_official_price':'미확인 — 확인 시 교체'},
    'release_month':rel,'images_selected':[{'source_url':i['source_url'],'attribution':i.get('attribution'),'rights_status':i.get('rights_status')} for i in imgs],
    'source_url':d['source']['url'],'flags':flags,'sheet_row':row})
with open(ROOT/'data/review_proposals_2026-12-16.jsonl','w') as fh:
    for p in proposals: fh.write(json.dumps(p,ensure_ascii=False)+'\n')
with open(ROOT/'data/sheet_rows_pending_2026-12-16.csv','w',newline='') as fh:
    w=csv.DictWriter(fh,fieldnames=list(rows[0].keys())); w.writeheader(); w.writerows(rows)
cards=''
for p in proposals:
    r=p['sheet_row']; imgs=''.join(f'<img src="{html.escape(i["source_url"])}" loading="lazy" alt="">' for i in p['images_selected'])
    flags=''.join(f'<li>{html.escape(x)}</li>' for x in p['flags']) or '<li>없음</li>'
    cards+=f'''<article class="card" data-q="{html.escape((r['character']+r['series']+r['manufacturer']).lower())}">
    <div class="imgs">{imgs}</div><h2>{html.escape(r['character'])}</h2>
    <p class="meta">{html.escape(r['manufacturer'])} · {html.escape(r['series'])} · {html.escape(r['position'])}</p>
    <p>제안 uid <b>{r['uid_제안']}</b> · 발매 <b>{p['release_month']}</b> 예정 · 높이 {r['scale']}mm</p>
    <p>공식가 {p['price_proposal']['official_price']:,} {p['price_proposal']['official_currency']} → 환산 참고가 <b>{r['original_price']:,}원</b><br><span class="small">환율 {RATE_ASOF}, 100원 단위 반올림 · 국내 정식가 아님</span></p>
    <p class="small">{html.escape(p['images_selected'][0]['attribution'] or '')}</p>
    <details><summary>검수 플래그</summary><ul>{flags}</ul></details>
    <p><span class="badge">승인 대기</span> <a href="{html.escape(p['source_url'])}" target="_blank" rel="noopener">공식 페이지</a></p></article>'''
doc=f'''<!doctype html><html lang="ko"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>피규어 박물관 — 등록 승인 대기 22건</title><style>
body{{font-family:Georgia,'Noto Serif KR',serif;background:#f6f1e7;color:#1d1a16;margin:0;padding:32px 20px}}
header{{max-width:1180px;margin:auto}}h1{{font-size:34px}}input{{width:100%;max-width:520px;padding:12px;font-size:16px;border:1px solid #999;background:#fffdf7}}
.grid{{max-width:1180px;margin:24px auto;display:grid;grid-template-columns:repeat(auto-fill,minmax(330px,1fr));gap:18px}}
.card{{background:#fffdf7;border:1px solid #d8cdb8;padding:16px}}.imgs{{display:grid;grid-template-columns:repeat(3,1fr);gap:6px}}
.imgs img{{width:100%;height:150px;object-fit:cover;background:#eee}}h2{{font-size:19px;line-height:1.4}}
.meta{{color:#8a2f23;font-weight:bold}}.small{{font-size:13px;color:#666}}.badge{{background:#b3352b;color:#fff;padding:3px 8px;border-radius:3px;font-size:13px}}
a{{color:#8a2f23}}</style></head><body><header><p>FIGURE MUSEUM · REVIEW QUEUE</p>
<h1>등록 승인 대기 22건</h1><p>한국어 변환·환산 참고가·사진 3장 선정 완료. 아직 시트에 반영되지 않은 승인 대기 상태입니다. 제안 uid는 현재 최대 uid {max_uid} 다음 번호부터 임시 배정한 값으로, 승인 시점에 다시 확정합니다.</p>
<input id="q" placeholder="한국어명·시리즈·제조사 검색"></header><main class="grid">{cards}</main>
<script>document.getElementById('q').addEventListener('input',function(){{var v=this.value.toLowerCase();
document.querySelectorAll('.card').forEach(function(c){{c.style.display=c.dataset.q.includes(v)?'':'none'}})}});</script>
</body></html>'''
(ROOT/'preview12.html').write_text(doc)
print(len(proposals),'uid',max_uid+1,'-',max_uid+len(proposals))
for p in proposals: print(p['proposed_uid'],p['proposed']['character_ko'],p['price_proposal']['krw_converted_reference'],p['release_month'],p['flags'])
