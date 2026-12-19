/* 샐러맨더 — 피규어 아카이브 회원 시스템 1차 (Supabase Auth + 컬렉션/위시리스트)
   설계: docs/community_ads_plan.md · 스키마: supabase/schema.sql
   설정은 window.FM_SUPABASE = {url, key} 로 주입된다 (빌드 시 member-config.js 생성).
   publishable(anon) key는 공개용이며 보안은 DB의 RLS 정책이 담당한다. */
(function () {
  'use strict';

  var CDN = 'https://cdn.jsdelivr.net/npm/@supabase/supabase-js@2/dist/umd/supabase.min.js';
  var cfg = window.FM_SUPABASE || {};
  var prefix = (document.currentScript && document.currentScript.dataset.prefix) || '';

  var FM = {
    client: null,
    user: null,
    profile: null,
    owned: new Set(),
    wish: new Set(),
    tablesReady: null, // null=미확인, true/false
    _listeners: [],
    onAuth: function (fn) { FM._listeners.push(fn); },
    _emit: function () { FM._listeners.forEach(function (f) { try { f(FM.user, FM.profile); } catch (e) {} }); }
  };
  window.FM = FM;

  function esc(s) {
    return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c];
    });
  }

  /* ---------- 안내 토스트 ---------- */
  var toastEl = null, toastTimer = null;
  function toast(msg, ms) {
    if (!toastEl) {
      toastEl = document.createElement('div');
      toastEl.className = 'fm-toast';
      toastEl.setAttribute('role', 'status');
      document.body.appendChild(toastEl);
    }
    toastEl.textContent = msg;
    toastEl.classList.add('show');
    clearTimeout(toastTimer);
    toastTimer = setTimeout(function () { toastEl.classList.remove('show'); }, ms || 3600);
  }
  FM.toast = toast;

  /* ---------- 오류 문구 변환 ---------- */
  function isMissingTable(err) {
    if (!err) return false;
    var m = String(err.message || err.code || '');
    return err.code === '42P01' || err.code === 'PGRST205' ||
      /could not find the table|relation .* does not exist|schema cache/i.test(m);
  }
  FM.isMissingTable = isMissingTable;

  function friendlyError(err) {
    if (!err) return '알 수 없는 오류가 발생했습니다.';
    if (isMissingTable(err)) {
      return '회원 데이터베이스 테이블이 아직 준비되지 않았습니다. 운영자가 supabase/schema.sql을 실행한 뒤 이용할 수 있습니다.';
    }
    var m = String(err.message || err);
    if (/invalid login credentials/i.test(m)) return '이메일 또는 비밀번호가 맞지 않습니다.';
    if (/email not confirmed/i.test(m)) return '이메일 인증이 아직 완료되지 않았습니다. 가입할 때 받은 인증 메일의 링크를 눌러 주세요.';
    if (/user already registered|already been registered/i.test(m)) return '이미 가입된 이메일입니다. 로그인해 주세요.';
    if (/password should be at least/i.test(m)) return '비밀번호는 6자 이상으로 정해 주세요.';
    if (/same password|different from the old/i.test(m)) return '지금 비밀번호와 다른 비밀번호를 정해 주세요.';
    if (/weak password|password is too weak/i.test(m)) return '비밀번호가 너무 단순합니다. 더 길게 정해 주세요.';
    if (/reauthentication|recent login|session.*expired|jwt expired/i.test(m)) return '보안을 위해 다시 로그인한 뒤 시도해 주세요.';
    if (/rate limit|too many/i.test(m)) return '요청이 잠시 몰렸습니다. 조금 뒤에 다시 시도해 주세요.';
    if (/failed to fetch|network/i.test(m)) return '서버에 연결하지 못했습니다. 인터넷 연결을 확인해 주세요.';
    return m;
  }
  FM.friendlyError = friendlyError;

  var GENDERS = ['female', 'male', 'other', 'prefer_not_to_say'];
  function cleanGender(v) { return GENDERS.indexOf(v) >= 0 ? v : null; }
  function cleanBirthDate(v) {
    v = String(v || '').trim();
    if (!v) return null;
    if (!/^\d{4}-\d{2}-\d{2}$/.test(v)) throw new Error('생년월일을 YYYY-MM-DD 형식으로 입력해 주세요.');
    var d = new Date(v + 'T00:00:00Z');
    if (isNaN(d.getTime()) || d.toISOString().slice(0, 10) !== v) {
      throw new Error('생년월일이 올바른 날짜가 아닙니다.');
    }
    var today = new Date(); today.setHours(23, 59, 59, 999);
    if (d.getTime() > today.getTime()) throw new Error('생년월일은 오늘 이후 날짜로 입력할 수 없습니다.');
    if (v < '1900-01-01') throw new Error('생년월일은 1900년 이후로 입력해 주세요.');
    return v;
  }
  function genderOptions(selected) {
    var opts = [['', '선택 안 함'], ['female', '여성'], ['male', '남성'],
      ['other', '기타'], ['prefer_not_to_say', '밝히지 않음']];
    return opts.map(function (o) {
      return '<option value="' + o[0] + '"' + (selected === o[0] ? ' selected' : '') + '>' + o[1] + '</option>';
    }).join('');
  }

  /* ---------- 클라이언트 초기화 ---------- */
  function loadCdn() {
    return new Promise(function (resolve, reject) {
      if (window.supabase && window.supabase.createClient) return resolve();
      var s = document.createElement('script');
      s.src = CDN;
      s.onload = resolve;
      s.onerror = function () { reject(new Error('Supabase 라이브러리를 불러오지 못했습니다.')); };
      document.head.appendChild(s);
    });
  }

  FM.ready = (async function () {
    if (!cfg.url || !cfg.key) throw new Error('회원 시스템 설정이 없습니다.');
    await loadCdn();
    FM.client = window.supabase.createClient(cfg.url, cfg.key);
    var res = await FM.client.auth.getSession();
    FM.user = (res.data && res.data.session && res.data.session.user) || null;
    FM.client.auth.onAuthStateChange(function (_event, session) {
      if (_event === 'PASSWORD_RECOVERY') {
        try { sessionStorage.setItem('fm-recovery', '1'); } catch (e) {}
        if (!/mypage\.html$/.test(location.pathname)) {
          location.href = new URL(prefix + 'mypage.html', location.href).href;
          return;
        }
      }
      var prevId = FM.user && FM.user.id;
      FM.user = (session && session.user) || null;
      if ((FM.user && FM.user.id) !== prevId) {
        refreshMemberData().then(function () { renderAll(); FM._emit(); });
      } else {
        renderAll();
      }
    });
    await refreshMemberData();
    renderAll();
    FM._emit();
    return FM;
  })();
  FM.ready.catch(function (e) { console.warn('[member]', e); });

  async function refreshMemberData() {
    FM.profile = null;
    FM.owned = new Set();
    FM.wish = new Set();
    if (!FM.client) return;
    if (!FM.user) {
      // 비로그인 상태에서도 테이블 존재 여부만 가볍게 확인(안내 문구용)
      var probe = await FM.client.from('profiles').select('id').limit(1);
      FM.tablesReady = !probe.error;
      if (probe.error && !isMissingTable(probe.error)) FM.tablesReady = null;
      return;
    }
    var results = await Promise.all([
      FM.client.rpc('get_my_profile'),
      FM.client.from('collections').select('figure_uid').eq('user_id', FM.user.id),
      FM.client.from('wishlist').select('figure_uid').eq('user_id', FM.user.id)
    ]);
    // schema6 적용 전이거나 RPC가 없으면 공개 컬럼만으로 폴백한다.
    if (results[0].error) {
      var pub = await FM.client.from('profiles')
        .select('id,nickname,avatar_url,bio,role,plan').eq('id', FM.user.id).maybeSingle();
      results[0] = { data: pub.data ? [pub.data] : [], error: pub.error };
    }
    var firstErr = results.map(function (r) { return r.error; }).filter(Boolean)[0];
    FM.tablesReady = !firstErr;
    if (results[0].data && results[0].data[0]) FM.profile = results[0].data[0];
    if (FM.profile && !FM.profile.plan) FM.profile.plan = 'free';
    (results[1].data || []).forEach(function (r) { FM.owned.add(r.figure_uid); });
    (results[2].data || []).forEach(function (r) { FM.wish.add(r.figure_uid); });
  }
  FM.refresh = refreshMemberData;

  /* ---------- 인증 동작 ---------- */
  FM.signUp = async function (email, password, nickname, marketingOptIn, demographics) {
    await FM.ready;
    var res = await FM.client.auth.signUp({
      email: email,
      password: password,
      options: {
        data: {
          nickname: nickname || null,
          marketing_opt_in: !!marketingOptIn,
          gender: cleanGender(demographics && demographics.gender),
          birth_date: cleanBirthDate(demographics && demographics.birth_date)
        },
        emailRedirectTo: location.origin + location.pathname
      }
    });
    if (res.error) throw res.error;
    // 이메일 인증이 켜져 있으면 session이 null이고 인증 메일이 발송된다.
    return { needsEmailConfirm: !res.data.session, user: res.data.user };
  };

  FM.signIn = async function (email, password) {
    await FM.ready;
    var res = await FM.client.auth.signInWithPassword({ email: email, password: password });
    if (res.error) throw res.error;
    return res.data.user;
  };

  FM.resetPassword = async function (email) {
    await FM.ready;
    var res = await FM.client.auth.resetPasswordForEmail(email, {
      redirectTo: new URL(prefix + 'mypage.html', location.href).href
    });
    if (res.error) throw res.error;
    return true;
  };

  FM.signOut = async function () {
    await FM.ready;
    var res = await FM.client.auth.signOut();
    if (res.error) throw res.error;
  };

  FM.updateNickname = async function (nickname) {
    await FM.ready;
    if (!FM.user) throw new Error('로그인이 필요합니다.');
    var res = await FM.client.from('profiles')
      .upsert({ id: FM.user.id, nickname: nickname || null }, { onConflict: 'id' })
      .select('id,nickname,avatar_url,bio,role,plan').single();
    if (res.error) {
      if (res.error.code === '23505') throw new Error('이미 사용 중인 닉네임입니다. 다른 닉네임을 정해 주세요.');
      throw res.error;
    }
    FM.profile = Object.assign({}, FM.profile || {}, res.data);
    renderAll();
    return res.data;
  };

  FM.updateProfile = async function (fields) {
    await FM.ready;
    if (!FM.user) throw new Error('로그인이 필요합니다.');
    var patch = { id: FM.user.id };
    if ('nickname' in fields) patch.nickname = fields.nickname || null;
    if ('bio' in fields) patch.bio = fields.bio || null;
    if ('marketing_opt_in' in fields) patch.marketing_opt_in = !!fields.marketing_opt_in;
    if ('gender' in fields) patch.gender = cleanGender(fields.gender);
    if ('birth_date' in fields) patch.birth_date = cleanBirthDate(fields.birth_date);
    var res = await FM.client.from('profiles')
      .upsert(patch, { onConflict: 'id' })
      .select('id,nickname,avatar_url,bio,role,plan').single();
    if (res.error) {
      if (res.error.code === '23505') throw new Error('이미 사용 중인 닉네임입니다. 다른 닉네임을 정해 주세요.');
      throw res.error;
    }
FM.profile = Object.assign({}, FM.profile || {}, patch, res.data);
    renderAll();
    return res.data;
  };

  FM.changePassword = async function (currentPassword, newPassword, recovery) {
    await FM.ready;
    if (!FM.user || !FM.user.email) throw new Error('로그인이 필요합니다.');
    if (!recovery) {
      // 현재 비밀번호 재확인 후 변경 (세션만으로 바꾸지 않음)
      var check = await FM.client.auth.signInWithPassword({
        email: FM.user.email, password: currentPassword
      });
      if (check.error) throw new Error('현재 비밀번호가 맞지 않습니다.');
    }
    var res = await FM.client.auth.updateUser({ password: newPassword });
    if (res.error) throw res.error;
    try { sessionStorage.removeItem('fm-recovery'); } catch (e) {}
    return true;
  };

  /* ---------- 컬렉션/위시리스트 토글 ---------- */
  FM.toggle = async function (kind, figureUid) {
    await FM.ready;
    if (!FM.user) { FM.openAuth('login', '보유·위시 표시는 로그인 후 이용할 수 있습니다.'); return null; }
    var table = kind === 'owned' ? 'collections' : 'wishlist';
    var set = kind === 'owned' ? FM.owned : FM.wish;
    var has = set.has(figureUid);
    var res;
    if (has) {
      res = await FM.client.from(table).delete()
        .eq('user_id', FM.user.id).eq('figure_uid', figureUid);
    } else {
      res = await FM.client.from(table)
        .insert({ user_id: FM.user.id, figure_uid: figureUid });
    }
    if (res.error) throw res.error;
    if (has) set.delete(figureUid); else set.add(figureUid);
    renderFigureActions();
    return !has;
  };

  /* ---------- 헤더 로그인 상태 표시 ---------- */
  function displayName() {
    if (FM.profile && FM.profile.nickname) return FM.profile.nickname;
    if (FM.user && FM.user.email) return FM.user.email.split('@')[0];
    return '회원';
  }
  FM.displayName = displayName;

  function renderAuthSlots() {
    document.querySelectorAll('[data-auth-slot]').forEach(function (slot) {
      var p = slot.dataset.prefix != null ? slot.dataset.prefix : prefix;
      if (FM.user) {
        slot.innerHTML =
          '<a class="auth-name" href="' + esc(p) + 'mypage.html">' + esc(displayName()) + '님</a>' +
          '<a href="' + esc(p) + 'mypage.html">마이페이지</a>' +
          '<button type="button" class="auth-btn" data-auth-logout>로그아웃</button>';
      } else {
        slot.innerHTML =
          '<button type="button" class="auth-btn" data-auth-open="login">로그인</button>' +
          '<button type="button" class="auth-btn primary" data-auth-open="signup">회원가입</button>';
      }
    });
  }

  /* ---------- 상세 페이지 보유/위시 버튼 ---------- */
  function renderFigureActions() {
    document.querySelectorAll('[data-figure-actions]').forEach(function (box) {
      var uid = parseInt(box.dataset.figureActions, 10);
      if (!uid) return;
      var owned = FM.owned.has(uid), wish = FM.wish.has(uid);
      box.innerHTML =
        '<button type="button" class="btn member-toggle' + (owned ? ' on' : '') + '" data-toggle="owned" data-uid="' + uid + '" aria-pressed="' + owned + '">' +
          (owned ? '✓ 보유 중' : '보유 표시') + '</button>' +
        '<button type="button" class="btn member-toggle' + (wish ? ' on' : '') + '" data-toggle="wish" data-uid="' + uid + '" aria-pressed="' + wish + '">' +
          (wish ? '♥ 위시리스트에 있음' : '♡ 위시리스트') + '</button>' +
        '<span class="member-hint">' + (FM.user ? '내 컬렉션은 마이페이지에서 볼 수 있습니다.' : '로그인하면 내 컬렉션에 기록됩니다.') + '</span>';
    });
  }

  function renderAll() { renderAuthSlots(); renderFigureActions(); }

  /* ---------- 로그인/회원가입 모달 ---------- */
  var modal = null;
  function buildModal() {
    if (modal) return modal;
    modal = document.createElement('div');
    modal.className = 'fm-modal-backdrop';
    modal.hidden = true;
    modal.innerHTML =
      '<div class="fm-modal" role="dialog" aria-modal="true" aria-labelledby="fmAuthTitle">' +
        '<button type="button" class="fm-modal-close" data-auth-close aria-label="닫기">×</button>' +
        '<span class="eyebrow">Salamander Membership</span>' +
        '<h2 id="fmAuthTitle">로그인</h2>' +
        '<p class="fm-modal-note" data-auth-note hidden></p>' +
        '<div class="fm-tabs" role="tablist">' +
          '<button type="button" data-auth-tab="login">로그인</button>' +
          '<button type="button" data-auth-tab="signup">회원가입</button>' +
        '</div>' +
        '<form data-auth-form novalidate>' +
          '<label data-field="nickname" hidden>닉네임' +
            '<input name="nickname" type="text" maxlength="24" autocomplete="nickname" placeholder="컬렉션에 표시될 이름"></label>' +
          '<label>이메일<input name="email" type="email" required autocomplete="email" placeholder="you@example.com"></label>' +
          '<label>비밀번호<input name="password" type="password" required minlength="6" autocomplete="current-password" placeholder="6자 이상"></label>' +
          '<div data-field="demographics" hidden>' +
            '<label>성별 (선택)<select name="gender">' + genderOptions('') + '</select></label>' +
            '<label>생년월일 (선택)<input name="birth_date" type="date" min="1900-01-01" autocomplete="bday"></label>' +
            '<p class="fm-field-note">성별·생년월일은 입력하지 않아도 가입할 수 있습니다. 입력한 정보는 공개되지 않으며, 연령대·성별 분포 같은 비식별 통계와 서비스·콘텐츠 개선에만 이용합니다. 마이페이지에서 언제든 수정·삭제할 수 있습니다.</p>' +
          '</div>' +
          '<div data-field="consent" hidden>' +
            '<label class="fm-check"><input name="agree" type="checkbox"> ' +
              '<a href="' + esc(prefix) + 'terms.html" target="_blank" rel="noopener">이용약관</a>과 ' +
              '<a href="' + esc(prefix) + 'privacy.html" target="_blank" rel="noopener">개인정보처리방침</a>에 동의합니다. (필수)</label>' +
            '<label class="fm-check"><input name="marketing" type="checkbox"> 신제품·발매 알림 메일 수신에 동의합니다. (선택)</label>' +
          '</div>' +
          '<p class="fm-form-error" data-auth-error hidden></p>' +
          '<p class="fm-form-ok" data-auth-ok hidden></p>' +
          '<button type="submit" class="btn primary fm-submit" data-auth-submit>로그인</button>' +
          '<button type="button" class="fm-reset-link" data-auth-reset>비밀번호를 잊으셨나요? 재설정 메일 받기</button>' +
        '</form>' +
        '<p class="fm-modal-foot">필수 수집 항목은 이메일과 닉네임입니다. 비밀번호는 암호화되어 보관되며 운영자도 볼 수 없습니다.</p>' +
      '</div>';
    document.body.appendChild(modal);
    modal.querySelector('input[name="birth_date"]').max = new Date().toISOString().slice(0, 10);
    modal.addEventListener('click', function (e) {
      if (e.target === modal || e.target.closest('[data-auth-close]')) closeAuth();
      var tab = e.target.closest('[data-auth-tab]');
      if (tab) setMode(tab.dataset.authTab);
    });
    modal.querySelector('[data-auth-form]').addEventListener('submit', onAuthSubmit);
    modal.querySelector('[data-auth-reset]').addEventListener('click', async function () {
      var form = modal.querySelector('[data-auth-form]');
      var errEl = form.querySelector('[data-auth-error]');
      var okEl = form.querySelector('[data-auth-ok]');
      errEl.hidden = true; okEl.hidden = true;
      var email = form.email.value.trim();
      if (!email) {
        errEl.textContent = '재설정 메일을 받을 이메일을 먼저 입력해 주세요.';
        errEl.hidden = false; form.email.focus(); return;
      }
      try {
        await FM.resetPassword(email);
        okEl.textContent = email + ' 으로 비밀번호 재설정 메일을 보냈습니다. 메일의 링크를 누르면 새 비밀번호를 정할 수 있습니다.';
        okEl.hidden = false;
      } catch (err) {
        errEl.textContent = friendlyError(err); errEl.hidden = false;
      }
    });
    document.addEventListener('keydown', function (e) {
      if (e.key === 'Escape' && modal && !modal.hidden) closeAuth();
    });
    return modal;
  }

  var authMode = 'login';
  function setMode(mode) {
    authMode = mode === 'signup' ? 'signup' : 'login';
    var m = buildModal();
    m.querySelector('#fmAuthTitle').textContent = authMode === 'signup' ? '회원가입' : '로그인';
    m.querySelector('[data-auth-submit]').textContent = authMode === 'signup' ? '가입하기' : '로그인';
    m.querySelector('[data-field="nickname"]').hidden = authMode !== 'signup';
    m.querySelector('[data-field="consent"]').hidden = authMode !== 'signup';
    m.querySelector('[data-field="demographics"]').hidden = authMode !== 'signup';
    m.querySelector('input[name="password"]').autocomplete =
      authMode === 'signup' ? 'new-password' : 'current-password';
    m.querySelectorAll('[data-auth-tab]').forEach(function (b) {
      b.classList.toggle('on', b.dataset.authTab === authMode);
    });
    m.querySelector('[data-auth-reset]').hidden = authMode !== 'login';
    m.querySelector('[data-auth-error]').hidden = true;
    m.querySelector('[data-auth-ok]').hidden = true;
  }

  function openAuth(mode, note) {
    var m = buildModal();
    setMode(mode || 'login');
    var noteEl = m.querySelector('[data-auth-note]');
    if (note) { noteEl.textContent = note; noteEl.hidden = false; } else { noteEl.hidden = true; }
    if (FM.tablesReady === false) {
      noteEl.textContent = '회원 데이터베이스 테이블이 아직 준비되지 않았습니다. 운영자가 supabase/schema.sql을 실행한 뒤 가입·로그인이 열립니다.';
      noteEl.hidden = false;
    }
    m.hidden = false;
    var first = m.querySelector(authMode === 'signup' ? 'input[name="nickname"]' : 'input[name="email"]');
    if (first) first.focus();
  }
  FM.openAuth = openAuth;

  function closeAuth() { if (modal) modal.hidden = true; }
  FM.closeAuth = closeAuth;

  async function onAuthSubmit(e) {
    e.preventDefault();
    var form = e.target;
    var errEl = form.querySelector('[data-auth-error]');
    var okEl = form.querySelector('[data-auth-ok]');
    var submit = form.querySelector('[data-auth-submit]');
    errEl.hidden = true; okEl.hidden = true;
    var email = form.email.value.trim();
    var password = form.password.value;
    if (!email || !password) {
      errEl.textContent = '이메일과 비밀번호를 입력해 주세요.';
      errEl.hidden = false;
      return;
    }
    submit.disabled = true;
    try {
      if (authMode === 'signup') {
        if (!form.agree.checked) throw new Error('이용약관과 개인정보처리방침 동의가 필요합니다.');
        var nickname = form.nickname.value.trim();
        var result = await FM.signUp(email, password, nickname, form.marketing.checked, {
          gender: form.gender.value,
          birth_date: form.birth_date.value
        });
        if (result.needsEmailConfirm) {
          okEl.textContent = '가입 신청이 접수됐습니다. ' + email + ' 으로 보낸 인증 메일의 링크를 누르면 가입이 완료되고 로그인할 수 있습니다. 메일이 안 보이면 스팸함을 확인해 주세요.';
          okEl.hidden = false;
          toast('인증 메일을 보냈습니다. 메일함에서 링크를 눌러 주세요.', 6000);
        } else {
          closeAuth();
          toast('가입이 완료됐습니다. 환영합니다, ' + (nickname || email.split('@')[0]) + '님.');
        }
      } else {
        await FM.signIn(email, password);
        closeAuth();
        toast('로그인됐습니다.');
      }
    } catch (err) {
      errEl.textContent = friendlyError(err);
      errEl.hidden = false;
    } finally {
      submit.disabled = false;
    }
  }

  /* ---------- 전역 클릭 위임 ---------- */
  document.addEventListener('click', async function (e) {
    var open = e.target.closest('[data-auth-open]');
    if (open) { openAuth(open.dataset.authOpen); return; }
    if (e.target.closest('[data-auth-logout]')) {
      try { await FM.signOut(); toast('로그아웃됐습니다.'); }
      catch (err) { toast(friendlyError(err)); }
      return;
    }
    var toggle = e.target.closest('[data-toggle]');
    if (toggle) {
      toggle.disabled = true;
      try {
        var now = await FM.toggle(toggle.dataset.toggle, parseInt(toggle.dataset.uid, 10));
        if (now !== null) {
          toast(toggle.dataset.toggle === 'owned'
            ? (now ? '보유로 표시했습니다.' : '보유 표시를 지웠습니다.')
            : (now ? '위시리스트에 담았습니다.' : '위시리스트에서 지웠습니다.'));
          document.dispatchEvent(new CustomEvent('fm:collection-changed'));
        }
      } catch (err) {
        toast(friendlyError(err), 6000);
      } finally {
        toggle.disabled = false;
      }
    }
  });

  /* ---------- 마이페이지 렌더링 (#myPage 요소가 있을 때) ---------- */
  function figureCard(it, p) {
    var img = (it.available_images && it.available_images[0]) || (it.images && it.images[0]);
    var stem = img ? img.replace(/\.[^.]+$/, '') : '';
    var matte = stem
      ? '<span class="matte"><img loading="lazy" src="' + esc(p) + 'images/thumb/' + esc(stem) + '.webp" alt="' + esc(it.character) + '"></span>'
      : '<span class="matte"><span class="noimg">이미지 준비 중</span></span>';
    return '<div class="card my-card">' + matte +
      '<span class="body"><span class="meta-row"><span class="no">No.' + it.uid + '</span><span>' + esc(it.series) + '</span></span>' +
      '<h4><a href="' + esc(p) + 'figures/' + it.uid + '.html">' + esc(it.character) + '</a></h4>' +
      '<span class="maker">' + esc(it.manufacturer) + '</span>' +
      '<span class="my-card-actions" data-figure-actions="' + it.uid + '"></span></span></div>';
  }

  async function renderMyPage() {
    var root = document.getElementById('myPage');
    if (!root) return;
    var p = root.dataset.prefix != null ? root.dataset.prefix : prefix;
    await FM.ready.catch(function () {});
    if (!FM.user) {
      root.innerHTML =
        '<div class="my-empty"><h2>로그인이 필요합니다</h2>' +
        '<p>내 컬렉션과 위시리스트는 로그인 후 볼 수 있습니다.</p>' +
        '<p><button type="button" class="btn primary" data-auth-open="login">로그인</button> ' +
        '<button type="button" class="btn" data-auth-open="signup">회원가입</button></p></div>';
      return;
    }
    if (FM.tablesReady === false) {
      root.innerHTML = '<div class="my-empty"><h2>준비 중입니다</h2>' +
        '<p>회원 데이터베이스 테이블이 아직 준비되지 않았습니다. 운영자가 supabase/schema.sql을 실행한 뒤 이용할 수 있습니다.</p></div>';
      return;
    }
    root.innerHTML = '<p class="my-loading">내 컬렉션을 불러오는 중…</p>';
    var items = [];
    try {
      var res = await fetch(p + 'data/items.json');
      items = await res.json();
    } catch (e) { /* 목록 없이 개수만 표시 */ }
    var byUid = {};
    items.forEach(function (it) { byUid[it.uid] = it; });
    function section(title, set, emptyMsg) {
      var cards = Array.from(set).sort(function (a, b) { return a - b; })
        .map(function (uid) { return byUid[uid] ? figureCard(byUid[uid], p) : ''; }).join('');
      return '<section class="my-section"><h2>' + title + ' <span class="my-count">' + set.size + '점</span></h2>' +
        (cards ? '<div class="grid my-grid">' + cards + '</div>' : '<p class="my-empty-msg">' + emptyMsg + '</p>') +
        '</section>';
    }
    var prof = FM.profile || {};
    var recovery = false;
    try { recovery = sessionStorage.getItem('fm-recovery') === '1'; } catch (e) {}
    root.innerHTML =
      '<div class="my-head"><div><span class="eyebrow">My Collection</span>' +
      '<h1>' + esc(displayName()) + '님의 컬렉션</h1>' +
      '<p>' + esc(FM.user.email || '') + ' · 보유 ' + FM.owned.size + '점 · 위시리스트 ' + FM.wish.size + '점</p></div></div>' +
      '<section class="my-settings" aria-label="계정 설정"><h2>계정 설정</h2>' +
      '<div class="my-settings-grid">' +
      '<form class="my-form" data-profile-form><h3>개인정보 수정</h3>' +
      '<label>이메일<input type="email" value="' + esc(FM.user.email || '') + '" disabled></label>' +
      '<label>닉네임<input name="nickname" type="text" maxlength="24" autocomplete="nickname" value="' + esc(prof.nickname || '') + '" placeholder="닉네임을 정해 주세요"></label>' +
      '<label>소개<input name="bio" type="text" maxlength="120" value="' + esc(prof.bio || '') + '" placeholder="한 줄 소개 (선택)"></label>' +
      '<label>성별 (선택)<select name="gender">' + genderOptions(prof.gender || '') + '</select></label>' +
      '<label>생년월일 (선택)<input name="birth_date" type="date" min="1900-01-01" max="' + new Date().toISOString().slice(0, 10) + '" autocomplete="bday" value="' + esc(prof.birth_date || '') + '"></label>' +
      '<p class="my-form-note">성별·생년월일은 공개되지 않으며 비식별 통계와 서비스 개선에만 이용합니다. 비워 두고 저장하면 삭제됩니다.</p>' +
      '<label class="fm-check"><input name="marketing" type="checkbox"' + (prof.marketing_opt_in ? ' checked' : '') + '> 신제품·발매 알림 메일 수신에 동의합니다. (선택)</label>' +
      '<p class="my-form-msg" data-profile-msg hidden></p>' +
      '<button type="submit" class="btn primary">저장</button></form>' +
      '<form class="my-form" data-password-form><h3>' + (recovery ? '새 비밀번호 정하기' : '비밀번호 변경') + '</h3>' +
      (recovery ? '<p class="my-form-note">재설정 메일 링크로 들어오셨습니다. 새 비밀번호를 정해 주세요.</p>'
        : '<label>현재 비밀번호<input name="current" type="password" required autocomplete="current-password"></label>') +
      '<label>새 비밀번호<input name="next" type="password" required minlength="6" autocomplete="new-password" placeholder="6자 이상"></label>' +
      '<label>새 비밀번호 확인<input name="confirm" type="password" required minlength="6" autocomplete="new-password"></label>' +
      '<p class="my-form-msg" data-password-msg hidden></p>' +
      '<button type="submit" class="btn primary">비밀번호 변경</button>' +
      (recovery ? '' : '<p class="my-form-note">비밀번호를 잊었다면 로그아웃 후 로그인 화면에서 재설정 메일을 받을 수 있습니다.</p>') + '</form>' +
      '</div></section>' +
      section('보유 중', FM.owned, '아직 보유 표시한 피규어가 없습니다. 상세 페이지에서 “보유 표시”를 눌러 보세요.') +
      section('위시리스트', FM.wish, '위시리스트가 비어 있습니다. 갖고 싶은 피규어의 상세 페이지에서 담아 보세요.');
    renderFigureActions();
    var pform = root.querySelector('[data-profile-form]');
    if (pform) pform.addEventListener('submit', async function (e) {
      e.preventDefault();
      var msg = pform.querySelector('[data-profile-msg]');
      var btn = pform.querySelector('button[type="submit"]');
      msg.hidden = true; btn.disabled = true;
      try {
        await FM.updateProfile({
          nickname: pform.nickname.value.trim(),
          bio: pform.bio.value.trim(),
          gender: pform.gender.value,
          birth_date: pform.birth_date.value,
          marketing_opt_in: pform.marketing.checked
        });
        toast('개인정보를 저장했습니다.');
        renderMyPage();
      } catch (err) {
        msg.textContent = friendlyError(err); msg.hidden = false;
        btn.disabled = false;
      }
    });
    var wform = root.querySelector('[data-password-form]');
    if (wform) wform.addEventListener('submit', async function (e) {
      e.preventDefault();
      var msg = wform.querySelector('[data-password-msg]');
      var btn = wform.querySelector('button[type="submit"]');
      msg.hidden = true;
      if (wform.next.value.length < 6) {
        msg.textContent = '새 비밀번호는 6자 이상으로 정해 주세요.'; msg.hidden = false; return;
      }
      if (wform.next.value !== wform.confirm.value) {
        msg.textContent = '새 비밀번호 확인이 일치하지 않습니다.'; msg.hidden = false; return;
      }
      if (!recovery && wform.next.value === wform.current.value) {
        msg.textContent = '지금 비밀번호와 다른 비밀번호를 정해 주세요.'; msg.hidden = false; return;
      }
      btn.disabled = true;
      try {
        await FM.changePassword(recovery ? '' : wform.current.value, wform.next.value, recovery);
        recovery = false;
        wform.reset();
        msg.textContent = '비밀번호를 변경했습니다. 다음 로그인부터 새 비밀번호를 사용해 주세요.';
        msg.classList.add('ok'); msg.hidden = false;
        toast('비밀번호를 변경했습니다.');
      } catch (err) {
        msg.classList.remove('ok');
        msg.textContent = friendlyError(err); msg.hidden = false;
      } finally { btn.disabled = false; }
    });
  }
  FM.renderMyPage = renderMyPage;

  document.addEventListener('fm:collection-changed', function () {
    if (document.getElementById('myPage')) renderMyPage();
  });
  FM.onAuth(function () { renderMyPage(); });

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', function () { renderAll(); renderMyPage(); });
  } else {
    renderAll(); renderMyPage();
  }
})();
