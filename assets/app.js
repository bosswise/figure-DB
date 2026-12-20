"use strict";
/* 샐러맨더 — 피규어 아카이브 목록: 검색/필터/정렬/페이지네이션 (preview2.html 디자인 이식)
   데이터·URL 구조는 기존과 동일: data/items.json, figures/<uid>.html, 옛 ?id= 변환 유지 */
const $ = s => document.querySelector(s);
const POS_LABEL = {"Nendoroid":"넨도로이드","Scale":"스케일","figma":"피그마","Mini":"미니","plastic model":"프라모델","Goods":"굿즈","Noodle Stopper":"누들 스토퍼","Action":"액션","Hyper Body":"하이퍼 바디","Look-up":"룩업","Action figure":"액션 피규어"};
const CAT_LABEL = {"Anime":"애니메이션","ANIME":"애니메이션","Game":"게임","VOCALOID":"보컬로이드","Vocaloid":"보컬로이드","Original":"오리지널","ETC":"기타","VTuber":"버튜버"};
const state = {items:[], q:"", maker:"", series:"", category:"", position:"", year:"",
               sort:"uid", page:1, per:24, view:localStorage.getItem("view") || "grid"};
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const fmtPrice = n => n == null ? "미기록" : Number(n).toLocaleString("ko-KR") + "원";
const posLabel = v => POS_LABEL[v] || v || "";
const catLabel = v => CAT_LABEL[v] || v || "";

/* 테마 (상세 페이지와 같은 localStorage 키) */
function applyTheme(t){
  document.documentElement.dataset.theme = t;
  const b = $("#darkBtn"); if (b) b.textContent = t === "dark" ? "라이트 모드" : "다크 모드";
}
applyTheme(localStorage.getItem("theme") || (matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light"));
$("#darkBtn").addEventListener("click", () => {
  const t = document.documentElement.dataset.theme === "dark" ? "light" : "dark";
  localStorage.setItem("theme", t); applyTheme(t);
});

async function init(){
  const params = new URLSearchParams(location.search);
  const [items, legacy] = await Promise.all([
    fetch("data/items.json").then(r => r.json()),
    fetch("data/legacy_id_map.json").then(r => r.json()).catch(() => ({old_query_id:{}}))
  ]);
  state.items = items;
  // 새 주소: ?uid=N / 옛 공유 주소: ?id=N (이미지 빈 행 제외 후 번호) -> uid 변환
  if (params.get("uid")){ location.replace("figures/" + encodeURIComponent(params.get("uid")) + ".html"); return; }
  if (params.get("id") !== null){
    const uid = legacy.old_query_id[params.get("id")];
    if (uid){ location.replace("figures/" + uid + ".html"); return; }
  }
  fillSelect("#fMaker", uniq(items.map(i => i.manufacturer)));
  fillSelect("#fSeries", uniq(items.map(i => i.series)));
  fillSelect("#fYear", uniq(items.map(i => i.year).filter(Boolean)).sort((a,b) => b - a), v => v + "년");
  buildFacet("#fCategory", "category", catLabel);
  buildFacet("#fPosition", "position", posLabel);
  // 상세 페이지 브레드크럼/스펙에서 넘어온 필터 (?series=, ?maker= 등)
  for (const [param, key, sel] of [["q","q","#q"],["maker","maker","#fMaker"],["series","series","#fSeries"],
                                   ["year","year","#fYear"],["category","category",null],
                                   ["position","position",null],["sort","sort","#sort"]]){
    const v = params.get(param);
    if (v){ state[key] = key === "q" ? v.trim().toLowerCase() : v; if (sel) $(sel).value = v; }
  }
  bind();
  rotateHero();
  render();
}
function uniq(a){ return [...new Set(a.filter(Boolean))].sort((x,y) => String(x).localeCompare(String(y), "ko")); }
function fillSelect(sel, vals, labelFn){
  const el = $(sel);
  for (const v of vals){
    const o = document.createElement("option");
    o.value = v; o.textContent = labelFn ? labelFn(v) : v; el.appendChild(o);
  }
}
function buildFacet(sel, key, labelFn){
  const counts = {};
  for (const i of state.items) if (i[key]) counts[i[key]] = (counts[i[key]] || 0) + 1;
  const el = $(sel);
  el.innerHTML = Object.entries(counts).sort((a,b) => b[1] - a[1]).map(([v,n]) =>
    `<button type="button" data-value="${esc(v)}"><span>${esc(labelFn(v))}</span><span class="n">${n.toLocaleString()}</span></button>`).join("");
  el.addEventListener("click", e => {
    const btn = e.target.closest("button"); if (!btn) return;
    state[key] = state[key] === btn.dataset.value ? "" : btn.dataset.value;
    state.page = 1; render();
  });
}

/* 오늘의 피규어: 날짜(로컬) 기준 결정적 순환. 정적 HTML의 대표 피규어가 폴백 */
function rotateHero(){
  const nowMonth = new Date().toISOString().slice(0, 7);
  const pool = state.items.filter(i => (i.available_images || []).length &&
    (!i.release_date || i.release_date <= nowMonth));
  if (!pool.length || !$("#heroFigure")) return;
  const d = new Date();
  const seed = d.getFullYear() * 372 + (d.getMonth() + 1) * 31 + d.getDate();
  const it = pool[seed % pool.length];
  const img = (it.available_images[0] || "").replace(/\.jpe?g$/i, ".webp");
  $("#heroImg").src = "images/full/" + encodeURI(img);
  $("#heroImg").alt = it.character;
  $("#heroName").textContent = it.character;
  $("#heroNo").textContent = "No." + it.uid;
  $("#heroSeries").textContent = it.series;
  $("#heroMaker").textContent = it.manufacturer || "미기록";
  $("#heroPos").textContent = posLabel(it.position);
  $("#heroPrice").textContent = fmtPrice(it.original_price);
  $("#heroDate").textContent = it.release_date || "미기록";
  $("#heroCredit").textContent = "사진: " + (it.manufacturer || "제조사") + " 공식 제품 사진";
  $("#heroMore").href = "figures/" + it.uid + ".html";
}

function bind(){
  $("#q").addEventListener("input", e => { state.q = e.target.value.trim().toLowerCase(); state.page = 1; render(); });
  document.querySelectorAll("[data-q]").forEach(b => b.addEventListener("click", () => {
    $("#q").value = b.dataset.q; state.q = b.dataset.q.toLowerCase(); state.page = 1; render();
    document.getElementById("collection").scrollIntoView({behavior:"smooth"});
  }));
  for (const [sel, key] of [["#fMaker","maker"],["#fSeries","series"],["#fYear","year"],["#sort","sort"]])
    $(sel).addEventListener("change", e => { state[key] = e.target.value; state.page = 1; render(); });
  $("#indexGrid").addEventListener("click", e => {
    const btn = e.target.closest(".index-row"); if (!btn) return;
    state.position = state.position === btn.dataset.pos ? "" : btn.dataset.pos;
    state.page = 1; render();
    document.getElementById("collection").scrollIntoView({behavior:"smooth"});
  });
  $("#viewGrid").addEventListener("click", () => { state.view = "grid"; localStorage.setItem("view", "grid"); render(); });
  $("#viewList").addEventListener("click", () => { state.view = "list"; localStorage.setItem("view", "list"); render(); });
  $("#resetBtn").addEventListener("click", () => {
    Object.assign(state, {q:"", maker:"", series:"", year:"", category:"", position:"", page:1});
    $("#q").value = ""; $("#fMaker").value = ""; $("#fSeries").value = ""; $("#fYear").value = "";
    render();
  });
  $("#activeFilters").addEventListener("click", e => {
    const btn = e.target.closest("[data-clear]"); if (!btn) return;
    const k = btn.dataset.clear; state[k] = ""; state.page = 1;
    if (k === "q") $("#q").value = "";
    if (k === "maker") $("#fMaker").value = "";
    if (k === "series") $("#fSeries").value = "";
    if (k === "year") $("#fYear").value = "";
    render();
  });
  $("#randomBtn").addEventListener("click", () => {
    const it = state.items[Math.floor(Math.random() * state.items.length)];
    if (it) location.href = "figures/" + it.uid + ".html";
  });
}

function filtered(){
  const a = state.items.filter(i => {
    if (state.maker && i.manufacturer !== state.maker) return false;
    if (state.series && i.series !== state.series) return false;
    if (state.category && i.category !== state.category) return false;
    if (state.position && i.position !== state.position) return false;
    if (state.year && String(i.year) !== state.year) return false;
    if (state.q){
      const hay = [i.character, i.display_name, i.full_name, ...(i.aliases || []),
                   i.real_name, i.series, i.manufacturer, i.english_name,
                   i.search_keyword, posLabel(i.position), catLabel(i.category),
                   "no." + i.uid, String(i.uid)].join(" ").toLowerCase();
      if (!hay.includes(state.q) && !hay.replace(/\s+/g, "").includes(state.q.replace(/\s+/g, ""))) return false;
    }
    return true;
  });
  const by = {
    "uid": (x,y) => x.uid - y.uid, "uid-desc": (x,y) => y.uid - x.uid,
    "price-asc": (x,y) => (x.original_price ?? 1e18) - (y.original_price ?? 1e18),
    "price-desc": (x,y) => (y.original_price ?? -1) - (x.original_price ?? -1),
    "date-desc": (x,y) => String(y.release_date || "").localeCompare(String(x.release_date || "")),
    "date-asc": (x,y) => String(x.release_date || "9999").localeCompare(String(y.release_date || "9999")),
    "name": (x,y) => String(x.display_name || x.character).localeCompare(String(y.display_name || y.character), "ko")
  };
  return a.sort(by[state.sort] || by.uid);
}

const HOUSE_BANNERS = [
  {eyebrow:"신제품 발표 정보", title:"오늘 발표된 피규어를 한곳에서 확인하세요",
   body:"매시간 수집되는 제조사 발표 정보를 검수 전 단계로 먼저 공개합니다.",
   href:"new.html", cta:"신제품 보러 가기"},
  {eyebrow:"커뮤니티 안내", title:"내 컬렉션을 기록하고 자랑하세요",
   body:"회원가입 후 보유·위시리스트를 기록하고, 게시판에서 수집 이야기를 나눌 수 있습니다.",
   href:"board.html", cta:"커뮤니티 가기"},
  {eyebrow:"프리미엄 베타", title:"가격 변동 그래프 전체 기간, 지금 무료 베타",
   body:"발매가 이력과 발매·가격 알림을 베타 기간 동안 결제 없이 열어 둡니다.",
   href:"premium.html", cta:"프리미엄 베타 보기"},
];
function adCardHTML(page){
  const b = HOUSE_BANNERS[(page - 1) % HOUSE_BANNERS.length];
  return `<aside class="ad-slot house in-grid" data-ad-slot="list" aria-label="광고">
    <span class="ad-label">광고 · 자체 안내</span>
    <span class="eyebrow">${esc(b.eyebrow)}</span>
    <strong>${esc(b.title)}</strong><p>${esc(b.body)}</p>
    <a class="btn" href="${esc(b.href)}">${esc(b.cta)} →</a></aside>`;
}
function cardHTML(i){
  const imgs = i.available_images || i.images || [];
  const ext = i.external_images || [];
  const thumb = imgs.length
    ? `<img loading="lazy" src="${window.IMAGE_BASE}${encodeURI(imgs[0].replace(/\.jpe?g$/i, ".webp"))}" alt="${esc(i.display_name || i.character)}">`
    : (ext.length
      ? `<img loading="lazy" src="${esc(ext[0])}" alt="${esc(i.character)}" referrerpolicy="no-referrer">`
      : `<span class="noimg">${(i.photo_credit && i.photo_credit.rights_status === "removed") ? "사진 미게시" : "이미지 준비 중"}</span>`);
  const newBadge = i.is_new ? `<span class="new-badge">NEW</span>` : "";
  const adultBadge = i.adult ? `<span class="adult-badge">성인</span>` : "";
  return `<a class="card${i.adult ? " adult" : ""}" href="figures/${i.uid}.html">
    <span class="matte"><span class="pos">${esc(posLabel(i.position))}</span>${newBadge}${adultBadge}${thumb}</span>
    <span class="body">
      <span class="meta-row"><span class="no">No.${i.uid}</span><span>${esc(i.series)}</span></span>
      <h4>${esc(i.display_name || i.character)}</h4>
      <span class="maker">${esc(i.manufacturer)} · ${esc(catLabel(i.category))}</span>
      <span class="price-row"><span class="price">${fmtPrice(i.original_price)}<small>발매가</small></span>
      <span class="year">${i.year ? i.year : "연도 미기록"}</span></span>
    </span></a>`;
}

function renderChips(){
  const chips = [];
  if (state.q) chips.push(["q", "검색: " + state.q]);
  if (state.maker) chips.push(["maker", state.maker]);
  if (state.series) chips.push(["series", state.series]);
  if (state.year) chips.push(["year", state.year + "년"]);
  if (state.category) chips.push(["category", catLabel(state.category)]);
  if (state.position) chips.push(["position", posLabel(state.position)]);
  $("#activeFilters").innerHTML = chips.map(([k, label]) =>
    `<span class="chip">${esc(label)}<button type="button" data-clear="${k}" aria-label="${esc(label)} 필터 해제">×</button></span>`).join("");
}

function render(){
  const a = filtered();
  const pages = Math.max(1, Math.ceil(a.length / state.per));
  state.page = Math.min(state.page, pages);
  const slice = a.slice((state.page - 1) * state.per, state.page * state.per);
  $("#resultCount").textContent = a.length.toLocaleString();
  $("#resultSub").textContent = `전체 ${state.items.length.toLocaleString()}점 중 · ${state.page}/${pages} 페이지`;
  $("#stats").textContent = `총 ${state.items.length.toLocaleString()}점 중 ${a.length.toLocaleString()}점 표시 · ${state.page}/${pages} 페이지`;
  $("#grid").className = "grid" + (state.view === "list" ? " list" : "");
  // 광고 자리: 카드 24개마다 1칸 (docs/community_ads_plan.md 5절).
  // 지금은 자체 배너, AdSense 승인 후에는 빌드 쪽 ad_slot과 같은 자리로 교체.
  const cells = [];
  slice.forEach((item, idx) => {
    cells.push(cardHTML(item));
    if ((idx + 1) % 24 === 0) cells.push(adCardHTML(state.page));
  });
  $("#grid").innerHTML = cells.join("");
  $("#empty").hidden = a.length > 0;
  $("#viewGrid").classList.toggle("on", state.view === "grid");
  $("#viewList").classList.toggle("on", state.view === "list");
  document.querySelectorAll("#fCategory button").forEach(b => b.classList.toggle("on", b.dataset.value === state.category));
  document.querySelectorAll("#fPosition button").forEach(b => b.classList.toggle("on", b.dataset.value === state.position));
  document.querySelectorAll(".index-row").forEach(b => b.classList.toggle("active", b.dataset.pos === state.position));
  renderChips();
  const p = $("#pager"); p.innerHTML = "";
  const mk = (label, page, cur) => {
    const b = document.createElement("button");
    b.textContent = label;
    if (cur) b.setAttribute("aria-current", "page");
    b.disabled = page < 1 || page > pages;
    b.onclick = () => { state.page = page; render();
      document.getElementById("collection").scrollIntoView({behavior:"smooth"}); };
    p.appendChild(b);
  };
  mk("처음", 1); mk("이전", state.page - 1);
  for (let n = Math.max(1, state.page - 2); n <= Math.min(pages, state.page + 2); n++) mk(String(n), n, n === state.page);
  mk("다음", state.page + 1); mk("마지막", pages);
}
init().catch(e => { $("#stats").textContent = "데이터를 불러오지 못했습니다: " + e.message; });
