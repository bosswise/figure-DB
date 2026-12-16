/* 샐러맨더 — 피규어 아카이브 자체 제보하기 (Supabase feedback 테이블)
   스키마: supabase/schema3.sql · 구글 설문지 없이 사이트 안에서 제보를 받는다.
   로그인하지 않아도 제출 가능하고, 로그인 상태면 user_id가 연결된다.
   상세 페이지에서 오면 ?uid=123&name=... 로 해당 피규어가 자동 연결된다. */
(function () {
  'use strict';
  var root = document.getElementById('feedbackRoot');
  if (!root) return;
  var cfg = window.FM_SUPABASE || {};
  var params = new URLSearchParams(location.search);
  var uid = parseInt(params.get('uid') || '', 10);
  var figName = (params.get('name') || '').slice(0, 200);
  var startedAt = Date.now();
  var TYPES = [
    ['info_error', '정보 오류 (가격·발매일·이름 등)'],
    ['photo_error', '사진 오류 (잘못된 사진·삭제 요청)'],
    ['new_figure', '신규 피규어 제보'],
    ['other', '기타']
  ];

  function esc(s) {
    return String(s == null ? '' : s).replace(/[&<>\"']/g, function (c) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c];
    });
  }

  root.innerHTML =
    '<section class="feedback">' +
    '<span class="eyebrow">Report · Feedback</span>' +
    '<h1>제보하기</h1>' +
    '<p class="fb-lead">잘못된 정보, 사진 문제, 아직 없는 피규어를 알려 주세요. ' +
    '제보는 운영자만 확인하며, 확인된 오류는 아카이브에 반영됩니다. 로그인하지 않아도 보낼 수 있습니다.</p>' +
    (uid > 0
      ? '<p class="fb-target">대상 피규어: <a href="figures/' + uid + '.html">No.' + uid +
        (figName ? ' · ' + esc(figName) : '') + '</a></p>'
      : '') +
    '<form id="fbForm" novalidate>' +
    '<label class="fb-field"><span>제보 유형</span><select name="type" required>' +
    TYPES.map(function (t) { return '<option value="' + t[0] + '">' + t[1] + '</option>'; }).join('') +
    '</select></label>' +
    (uid > 0 ? '' :
      '<label class="fb-field"><span>피규어 등록 번호 (선택)</span>' +
      '<input name="figure_uid" type="number" min="1" inputmode="numeric" placeholder="예: 1401"></label>') +
    '<label class="fb-field"><span>내용</span>' +
    '<textarea name="content" rows="7" minlength="10" maxlength="2000" required ' +
    'placeholder="어떤 정보가 어떻게 잘못됐는지, 또는 어떤 피규어인지 적어 주세요. 공식 페이지 주소가 있으면 함께 적어 주시면 확인이 빠릅니다."></textarea>' +
    '<small class="fb-count"><span id="fbCount">0</span> / 2,000자 (최소 10자)</small></label>' +
    '<label class="fb-field"><span>연락처 (선택)</span>' +
    '<input name="contact" type="text" maxlength="200" placeholder="답변이 필요하시면 이메일 등을 남겨 주세요"></label>' +
    '<label class="fb-hp" aria-hidden="true">웹사이트<input name="website" type="text" tabindex="-1" autocomplete="off"></label>' +
    '<div class="fb-actions"><button class="btn primary" type="submit" id="fbSubmit">제보 보내기</button>' +
    '<span class="fb-status" id="fbStatus" role="status"></span></div>' +
    '<p class="fb-note">연락처는 제보 확인 목적 외에는 사용하지 않으며, 제보 내용은 공개되지 않습니다. ' +
    '사진·정보의 권리는 각 제조사와 원작 권리자에게 있습니다.</p>' +
    '</form></section>';

  var form = document.getElementById('fbForm');
  var status = document.getElementById('fbStatus');
  var content = form.elements.content;
  content.addEventListener('input', function () {
    document.getElementById('fbCount').textContent = content.value.length;
  });

  function session() {
    try {
      for (var i = 0; i < localStorage.length; i++) {
        var k = localStorage.key(i);
        if (/^sb-.*-auth-token$/.test(k)) {
          var v = JSON.parse(localStorage.getItem(k));
          if (v && v.access_token) return v;
        }
      }
    } catch (e) {}
    return null;
  }

  form.addEventListener('submit', function (ev) {
    ev.preventDefault();
    var btn = document.getElementById('fbSubmit');
    function fail(msg) { status.textContent = msg; status.className = 'fb-status err'; btn.disabled = false; }
    if (form.elements.website.value) return; // 허니팟: 봇 제출은 조용히 무시
    if (Date.now() - startedAt < 3000) return fail('잠시 후 다시 눌러 주세요.');
    var text = content.value.trim();
    if (text.length < 10) return fail('내용을 10자 이상 적어 주세요.');
    if (!cfg.url || !cfg.key) return fail('제보 창구가 아직 연결되지 않았습니다.');
    try {
      var last = parseInt(localStorage.getItem('fbLastAt') || '0', 10);
      if (Date.now() - last < 60000) return fail('제보는 1분에 한 번만 보낼 수 있습니다.');
    } catch (e) {}
    var s = session();
    var row = {
      type: form.elements.type.value,
      figure_uid: uid > 0 ? uid : (parseInt(form.elements.figure_uid.value, 10) || null),
      figure_name: figName || null,
      content: text,
      contact: form.elements.contact.value.trim() || null,
      user_id: (s && s.user && s.user.id) || null
    };
    btn.disabled = true;
    status.textContent = '보내는 중…';
    status.className = 'fb-status';
    fetch(cfg.url + '/rest/v1/feedback', {
      method: 'POST',
      headers: {
        'apikey': cfg.key,
        'Authorization': 'Bearer ' + ((s && s.access_token) || cfg.key),
        'Content-Type': 'application/json',
        'Prefer': 'return=minimal'
      },
      body: JSON.stringify(row)
    }).then(function (res) {
      if (res.ok) {
        try { localStorage.setItem('fbLastAt', String(Date.now())); } catch (e) {}
        root.innerHTML = '<section class="feedback"><span class="eyebrow">Report · Feedback</span>' +
          '<h1>제보가 접수됐습니다</h1><p class="fb-lead">알려 주셔서 감사합니다. 확인 후 아카이브에 반영하겠습니다.</p>' +
          '<p><a class="btn" href="index.html">소장품 목록으로</a> <a class="btn" href="report.html">다른 제보 보내기</a></p></section>';
      } else if (res.status === 404) {
        fail('제보 테이블이 아직 준비되지 않았습니다. 운영자가 곧 켤 예정입니다.');
      } else {
        fail('전송에 실패했습니다. 잠시 후 다시 시도해 주세요. (' + res.status + ')');
      }
    }).catch(function () { fail('네트워크 오류로 전송하지 못했습니다.'); });
  });
})();
