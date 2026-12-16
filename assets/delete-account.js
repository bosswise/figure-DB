/* 샐러맨더 — 피규어 아카이브 계정 삭제 요청
   Google Play 데이터 보안용 공개 웹 링크(delete-account.html)에서 사용한다.
   앱을 지웠거나 로그인할 수 없어도 요청할 수 있도록 로그인 없이 제출 가능하며,
   로그인 상태면 feedback.user_id가 함께 연결된다. 실제 삭제는 본인 확인 뒤
   운영자가 처리한다. 스키마: supabase/schema3.sql + schema5.sql */
(function () {
  'use strict';
  var root = document.getElementById('deleteAccountRoot');
  if (!root) return;
  var cfg = window.FM_SUPABASE || {};
  var startedAt = Date.now();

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

  var s = session();
  var loginEmail = (s && s.user && s.user.email) || '';

  root.innerHTML =
    '<form id="deleteAccountForm" novalidate>' +
    '<label class="fb-field"><span>계정 이메일</span>' +
    '<input name="email" type="email" maxlength="200" required autocomplete="email" ' +
    'placeholder="가입할 때 사용한 이메일" value="' +
    loginEmail.replace(/&/g, '&amp;').replace(/"/g, '&quot;').replace(/</g, '&lt;') + '">' +
    '<small class="fb-help">본인 확인을 위해 가입 이메일과 같은 주소를 입력해 주세요. ' +
    (loginEmail ? '현재 로그인한 계정 이메일을 미리 채웠습니다.' : '로그인하지 않아도 요청할 수 있습니다.') +
    '</small></label>' +
    '<label class="fb-field"><span>요청 내용 (선택)</span>' +
    '<textarea name="reason" rows="4" maxlength="1000" ' +
    'placeholder="삭제 요청과 관련해 알려 주실 내용이 있으면 적어 주세요. 비밀번호는 절대 적지 마세요."></textarea></label>' +
    '<label class="fb-check"><input name="confirm" type="checkbox" required>' +
    '<span>계정과 연결된 데이터 삭제를 요청하며, 삭제 후에는 계정과 기록을 복구할 수 없음을 확인했습니다.</span></label>' +
    '<label class="fb-hp" aria-hidden="true">웹사이트<input name="website" type="text" tabindex="-1" autocomplete="off"></label>' +
    '<div class="fb-actions"><button class="btn primary" type="submit" id="deleteAccountSubmit">계정 삭제 요청하기</button>' +
    '<span class="fb-status" id="deleteAccountStatus" role="status"></span></div>' +
    '<p class="fb-note">요청 내용은 운영자만 확인합니다. 타인의 계정을 삭제하지 않도록 가입 이메일로 본인 확인을 요청할 수 있습니다.</p>' +
    '</form>';

  var form = document.getElementById('deleteAccountForm');
  var status = document.getElementById('deleteAccountStatus');

  form.addEventListener('submit', function (ev) {
    ev.preventDefault();
    var btn = document.getElementById('deleteAccountSubmit');
    function fail(msg) {
      status.textContent = msg;
      status.className = 'fb-status err';
      btn.disabled = false;
    }
    if (form.elements.website.value) return; // 허니팟
    if (Date.now() - startedAt < 3000) return fail('잠시 후 다시 눌러 주세요.');
    var email = form.elements.email.value.trim();
    if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email)) {
      return fail('가입 이메일을 정확히 입력해 주세요.');
    }
    if (!form.elements.confirm.checked) {
      return fail('삭제 요청 확인란에 체크해 주세요.');
    }
    if (!cfg.url || !cfg.key) return fail('삭제 요청 창구가 아직 연결되지 않았습니다.');
    try {
      var last = parseInt(localStorage.getItem('deleteAccountLastAt') || '0', 10);
      if (Date.now() - last < 60000) return fail('삭제 요청은 1분에 한 번만 보낼 수 있습니다.');
    } catch (e) {}

    var current = session();
    var reason = form.elements.reason.value.trim();
    var row = {
      type: 'account_delete',
      figure_uid: null,
      figure_name: null,
      content: '[계정 삭제 요청] 샐러맨더 계정과 연결된 데이터 삭제를 요청합니다.' +
        (reason ? '\n요청 내용: ' + reason : ''),
      contact: email,
      user_id: (current && current.user && current.user.id) || null
    };

    btn.disabled = true;
    status.textContent = '요청을 보내는 중…';
    status.className = 'fb-status';
    fetch(cfg.url + '/rest/v1/feedback', {
      method: 'POST',
      headers: {
        'apikey': cfg.key,
        'Authorization': 'Bearer ' + ((current && current.access_token) || cfg.key),
        'Content-Type': 'application/json',
        'Prefer': 'return=minimal'
      },
      body: JSON.stringify(row)
    }).then(function (res) {
      if (res.ok) {
        try { localStorage.setItem('deleteAccountLastAt', String(Date.now())); } catch (e) {}
        root.innerHTML =
          '<div class="fb-target"><strong>계정 삭제 요청이 접수됐습니다.</strong><br>' +
          '본인 확인이 끝나면 계정과 연결된 데이터를 삭제하고, 입력하신 이메일로 처리 결과를 안내합니다.</div>' +
          '<p><a class="btn" href="index.html">소장품 목록으로</a> ' +
          '<a class="btn" href="privacy.html">개인정보처리방침</a></p>';
      } else {
        fail('전송에 실패했습니다. 잠시 후 다시 시도해 주세요. (' + res.status + ')');
      }
    }).catch(function () {
      fail('네트워크 오류로 전송하지 못했습니다.');
    });
  });
})();
