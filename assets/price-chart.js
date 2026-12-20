/* 샐러맨더 — 가격 변동 그래프 (라이브러리 없는 SVG)
   데이터: 상세 페이지에 심긴 JSON(무료 공개 구간 = 최근 30일).
   프리미엄/관리자 회원은 Supabase price_history 테이블에서 전체 이력을
   추가로 불러온다(테이블·RLS는 supabase/schema4.sql). 결제 연동 없음:
   profiles.plan 이 'premium' 인 회원만 전체 그래프를 본다.
   포인트가 1개뿐이면 "수집 시작" 상태로 정직하게 표시한다. */
(function () {
  'use strict';
  var FREE_DAYS = 30;

  function fmt(n) { return Number(n).toLocaleString('ko-KR') + '원'; }
  function esc(s) {
    return String(s == null ? '' : s).replace(/[&<>"]/g, function (c) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c];
    });
  }

  function renderChart(el, points, opts) {
    opts = opts || {};
    var pts = points.slice().sort(function (a, b) { return a.date < b.date ? -1 : 1; });
    if (!pts.length) {
      el.innerHTML = '<p class="pc-empty">아직 수집된 가격 이력이 없습니다.</p>';
      return;
    }
    var first = pts[0], last = pts[pts.length - 1];
    var prices = pts.map(function (p) { return p.price; });
    var min = Math.min.apply(null, prices), max = Math.max.apply(null, prices);
    var change = last.price - first.price;
    var pct = first.price ? (change / first.price * 100) : 0;
    var head = '<div class="pc-head"><span class="pc-now">' + fmt(last.price) + '</span>' +
      '<span class="pc-change ' + (change > 0 ? 'up' : change < 0 ? 'down' : '') + '">' +
      (pts.length > 1
        ? (change > 0 ? '▲ ' : change < 0 ? '▼ ' : '— ') + fmt(Math.abs(change)) +
          ' (' + (pct > 0 ? '+' : '') + pct.toFixed(1) + '%) · ' + esc(first.date) + ' 대비'
        : '수집 시작 · ' + esc(last.date)) + '</span></div>';

    if (pts.length === 1) {
      el.innerHTML = head +
        '<div class="pc-collecting"><span class="pc-dot"></span>' +
        '<p><b>가격 이력 수집이 시작됐습니다.</b><br>' +
        '오늘 발매가를 첫 포인트로 남겼고, 매일 스냅샷이 쌓이면 주식 차트처럼 변동 그래프가 그려집니다. ' +
        '없는 과거 가격은 만들지 않습니다.</p></div>' + (opts.foot || '');
      return;
    }

    var W = 720, H = 220, PAD = { l: 8, r: 8, t: 14, b: 26 };
    var t0 = Date.parse(first.date), t1 = Date.parse(last.date);
    if (t1 === t0) t1 = t0 + 86400000;
    var span = (max - min) || Math.max(1, max * 0.05);
    var lo = min - span * 0.15, hi = max + span * 0.15;
    function x(d) { return PAD.l + (Date.parse(d) - t0) / (t1 - t0) * (W - PAD.l - PAD.r); }
    function y(p) { return PAD.t + (hi - p) / (hi - lo) * (H - PAD.t - PAD.b); }
    // 마지막 값을 오늘까지 이어 그린다(계단형: 관측 사이에는 값이 유지된 것으로 표시)
    var line = pts.map(function (p, i) {
      return (i ? 'L' + x(p.date).toFixed(1) + ' ' + y(pts[i - 1].price).toFixed(1) + ' L' : 'M') +
        x(p.date).toFixed(1) + ' ' + y(p.price).toFixed(1);
    }).join(' ');
    var area = line + ' L' + x(last.date).toFixed(1) + ' ' + (H - PAD.b) +
      ' L' + x(first.date).toFixed(1) + ' ' + (H - PAD.b) + ' Z';
    var grid = [min, max].map(function (p) {
      return '<line x1="' + PAD.l + '" x2="' + (W - PAD.r) + '" y1="' + y(p).toFixed(1) +
        '" y2="' + y(p).toFixed(1) + '" class="pc-grid"/>' +
        '<text x="' + (W - PAD.r) + '" y="' + (y(p) - 4).toFixed(1) +
        '" class="pc-axis" text-anchor="end">' + fmt(p) + '</text>';
    }).join('');
    var dots = pts.map(function (p) {
      return '<circle cx="' + x(p.date).toFixed(1) + '" cy="' + y(p.price).toFixed(1) +
        '" r="3.5" class="pc-point"><title>' + esc(p.date) + ' · ' + fmt(p.price) +
        (p.source ? ' · ' + esc(p.source) : '') + '</title></circle>';
    }).join('');
    el.innerHTML = head +
      '<svg class="pc-svg" viewBox="0 0 ' + W + ' ' + H + '" role="img" ' +
      'aria-label="가격 변동 그래프 ' + esc(first.date) + '부터 ' + esc(last.date) + '까지">' +
      '<path d="' + area + '" class="pc-area"/><path d="' + line + '" class="pc-line"/>' +
      grid + dots +
      '<text x="' + PAD.l + '" y="' + (H - 6) + '" class="pc-axis">' + esc(first.date) + '</text>' +
      '<text x="' + (W - PAD.r) + '" y="' + (H - 6) + '" class="pc-axis" text-anchor="end">' +
      esc(last.date) + '</text></svg>' + (opts.foot || '');
  }

  function premiumFoot(total, from) {
    return '<div class="pc-premium"><span class="eyebrow">Premium</span>' +
      '<p>무료 회원은 최근 ' + FREE_DAYS + '일 그래프만 볼 수 있습니다. ' +
      (total > 1 ? '전체 이력 ' + total + '개 포인트(' + esc(from) + '부터)는 ' : '전체 이력은 ') +
      '프리미엄 회원에게 열립니다. 프리미엄은 준비 중입니다.</p></div>';
  }

  async function upgradeIfPremium(el, uid, freePoints) {
    if (!window.FM || !FM.ready) return;
    try {
      await FM.ready;
      var plan = FM.profile && FM.profile.plan;
      var isPremium = plan === 'premium' || (FM.profile && FM.profile.role === 'admin');
      if (!isPremium || !FM.client) return;
      var res = await FM.client.from('price_history')
        .select('observed_on,price,kind,source').eq('figure_uid', uid)
        .order('observed_on', { ascending: true });
      if (res.error || !res.data || res.data.length <= freePoints.length) return;
      renderChart(el, res.data.map(function (r) {
        return { date: r.observed_on, price: r.price, source: r.source };
      }), { foot: '<p class="pc-note">프리미엄 전체 이력입니다. 발매가는 발매 당시 가격(일부 환산 참고가)이며 실시간 시세가 아닙니다.</p>' });
    } catch (e) { /* 테이블 미준비 등: 무료 구간 그래프 유지 */ }
  }

  document.querySelectorAll('[data-price-chart]').forEach(function (el) {
    var data;
    try { data = JSON.parse(el.getAttribute('data-price-chart')); } catch (e) { return; }
    var foot = data.beta
      ? '<div class="pc-premium"><span class="eyebrow">Premium Beta</span>' +
        '<p>프리미엄 베타 기간이라 전체 가격 이력을 무료로 엽니다. ' +
        '<a href="../premium.html">프리미엄 베타 안내</a></p></div>'
      : (data.total > data.points.length
        ? premiumFoot(data.total, data.from)
        : '<p class="pc-note">발매가 기준 이력입니다. 실시간 시세가 아니며, 시세 수집이 붙으면 시장가도 함께 표시됩니다.</p>');
    renderChart(el, data.points, { foot: foot });
    upgradeIfPremium(el, data.uid, data.points);
  });

  window.SalamanderPriceChart = { render: renderChart, FREE_DAYS: FREE_DAYS };
})();
