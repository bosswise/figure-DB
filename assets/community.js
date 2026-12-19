/* 샐러맨더 — 피규어 아카이브 커뮤니티 2차 (평점·댓글·게시판·신고·차단)
   설계: docs/community_ads_plan.md · 스키마: supabase/schema2.sql
   member.js(window.FM)가 먼저 로드돼 있어야 한다. 보안은 DB RLS가 담당한다.
   마운트 지점:
     상세 페이지  <div data-figure-community="uid"></div>
     게시판 목록  <div id="boardRoot" data-prefix=""></div>
     게시글 보기  <div id="postRoot" data-prefix=""></div>  (?id=123) */
(function () {
  'use strict';
  if (!window.FM) return;
  var FM = window.FM;
  var CATS = { free: '자유', question: '질문', photo: '인증샷' };
  var blocked = new Set();
  var tablesReady2 = null; // null=미확인

  function esc(s) {
    return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c];
    });
  }

  /* 본문 렌더: 이미지 URL·유튜브 링크를 임베드로, 그 외 URL은 링크로.
     모든 텍스트는 esc()로 이스케이프하고 URL은 https만 허용한다. */
  function youtubeId(url) {
    var m = url.match(/(?:youtube\.com\/(?:watch\?[^#]*v=|shorts\/|embed\/|live\/)|youtu\.be\/)([A-Za-z0-9_-]{6,20})/);
    return m ? m[1] : null;
  }
  function richBody(body) {
    var text = String(body == null ? '' : body);
    var parts = text.split(/(https?:\/\/[^\s<>"']+)/g);
    var out = '';
    parts.forEach(function (part) {
      if (!/^https?:\/\//.test(part)) { out += esc(part).replace(/\n/g, '<br>'); return; }
      var url = part.replace(/[)\].,!?]+$/, '');
      var tail = part.slice(url.length);
      var yt = youtubeId(url);
      if (yt) {
        out += '<span class="cm-embed"><iframe src="https://www.youtube-nocookie.com/embed/' + yt +
          '" title="YouTube 동영상" loading="lazy" allowfullscreen ' +
          'allow="accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture" ' +
          'referrerpolicy="strict-origin-when-cross-origin"></iframe></span>' +
          '<a class="cm-embed-link" href="' + esc(url) + '" target="_blank" rel="noopener noreferrer">유튜브에서 보기</a>';
      } else if (/\.(jpe?g|png|webp|gif|avif)(\?[^\s]*)?$/i.test(url)) {
        out += '<span class="cm-embed cm-embed-img"><img src="' + esc(url) +
          '" alt="첨부 이미지" loading="lazy" referrerpolicy="no-referrer"></span>';
      } else {
        out += '<a href="' + esc(url) + '" target="_blank" rel="noopener noreferrer">' + esc(url) + '</a>';
      }
      out += esc(tail);
    });
    return out;
  }

  function nick(row) {
    return (row.profiles && row.profiles.nickname) || '이름 없는 회원';
  }
  function fmtDate(iso) {
    var d = new Date(iso);
    if (isNaN(d)) return '';
    var p = function (n) { return (n < 10 ? '0' : '') + n; };
    return d.getFullYear() + '.' + p(d.getMonth() + 1) + '.' + p(d.getDate()) +
      ' ' + p(d.getHours()) + ':' + p(d.getMinutes());
  }
  function stars(score) {
    var s = '';
    for (var i = 1; i <= 5; i++) s += i <= Math.round(score) ? '★' : '☆';
    return s;
  }
  function isAdmin() { return FM.profile && FM.profile.role === 'admin'; }
  function errText(err) {
    if (FM.isMissingTable && FM.isMissingTable(err)) {
      tablesReady2 = false;
      return '커뮤니티 테이블이 아직 준비되지 않았습니다. 운영자가 supabase/schema2.sql을 실행한 뒤 이용할 수 있습니다.';
    }
    return FM.friendlyError ? FM.friendlyError(err) : String(err && err.message || err);
  }
  var NOTICE = '<div class="cm-notice">커뮤니티가 아직 준비 중입니다. ' +
    '운영자가 <code>supabase/schema2.sql</code>을 실행하면 평점·댓글·게시판이 열립니다.</div>';

  async function loadBlocked() {
    blocked = new Set();
    if (!FM.user) return;
    var res = await FM.client.from('blocks').select('blocked_id').eq('user_id', FM.user.id);
    (res.data || []).forEach(function (r) { blocked.add(r.blocked_id); });
  }

  /* ---------- 신고·차단·좋아요 공통 동작 ---------- */
  async function report(targetType, targetId, targetUser) {
    if (!FM.user) { FM.openAuth('login', '신고는 로그인 후 이용할 수 있습니다.'); return; }
    var reason = window.prompt('신고 사유를 적어 주세요. (예: 욕설, 도배, 개인정보 노출)');
    if (!reason || !reason.trim()) return;
    var res = await FM.client.from('reports').insert({
      reporter_id: FM.user.id, target_type: targetType,
      target_id: targetId || null, target_user: targetUser || null,
      reason: reason.trim().slice(0, 500)
    });
    if (res.error) FM.toast(errText(res.error), 6000);
    else FM.toast('신고가 접수됐습니다. 운영자가 확인하겠습니다.');
  }
  async function blockUser(userId, name) {
    if (!FM.user) { FM.openAuth('login', '차단은 로그인 후 이용할 수 있습니다.'); return; }
    if (!window.confirm(name + '님을 차단할까요? 이 회원의 글과 댓글이 가려집니다.')) return;
    var res = await FM.client.from('blocks').insert({ user_id: FM.user.id, blocked_id: userId });
    if (res.error) { FM.toast(errText(res.error), 6000); return; }
    blocked.add(userId);
    FM.toast('차단했습니다.');
    renderAll();
  }
  async function toggleLike(targetType, targetId) {
    if (!FM.user) { FM.openAuth('login', '좋아요는 로그인 후 이용할 수 있습니다.'); return; }
    var del = await FM.client.from('likes').delete()
      .eq('user_id', FM.user.id).eq('target_type', targetType).eq('target_id', targetId)
      .select('target_id');
    if (del.error) { FM.toast(errText(del.error), 6000); return; }
    if (!del.data || !del.data.length) {
      var ins = await FM.client.from('likes')
        .insert({ user_id: FM.user.id, target_type: targetType, target_id: targetId });
      if (ins.error) { FM.toast(errText(ins.error), 6000); return; }
    }
    renderAll();
  }
  function actionBtns(row, targetType, likeCount, likedByMe) {
    var mine = FM.user && FM.user.id === row.user_id;
    var h = '<span class="cm-actions">' +
      '<button type="button" class="cm-act' + (likedByMe ? ' on' : '') +
        '" data-cm-like="' + targetType + ':' + row.id + '">♥ ' + likeCount + '</button>';
    if (mine || isAdmin()) {
      h += '<button type="button" class="cm-act" data-cm-del="' + targetType + ':' + row.id + '">삭제</button>';
    }
    if (isAdmin()) {
      h += '<button type="button" class="cm-act" data-cm-hide="' + targetType + ':' + row.id + ':' +
        (row.is_hidden ? '0' : '1') + '">' + (row.is_hidden ? '숨김 해제' : '숨김') + '</button>';
    }
    if (!mine) {
      h += '<button type="button" class="cm-act" data-cm-report="' + targetType + ':' + row.id + ':' + row.user_id + '">신고</button>' +
        '<button type="button" class="cm-act" data-cm-block="' + row.user_id + '" data-cm-block-name="' + esc(nick(row)) + '">차단</button>';
    }
    return h + '</span>';
  }
  var TABLE_OF = { comment: 'comments', post: 'posts', post_comment: 'post_comments' };

  document.addEventListener('click', async function (e) {
    var like = e.target.closest('[data-cm-like]');
    if (like) { var a = like.dataset.cmLike.split(':'); toggleLike(a[0], parseInt(a[1], 10)); return; }
    var rep = e.target.closest('[data-cm-report]');
    if (rep) { var b = rep.dataset.cmReport.split(':'); report(b[0], parseInt(b[1], 10), b[2]); return; }
    var blk = e.target.closest('[data-cm-block]');
    if (blk) { blockUser(blk.dataset.cmBlock, blk.dataset.cmBlockName); return; }
    var del = e.target.closest('[data-cm-del]');
    if (del) {
      var c = del.dataset.cmDel.split(':');
      if (!window.confirm('정말 삭제할까요? 되돌릴 수 없습니다.')) return;
      var res = await FM.client.from(TABLE_OF[c[0]]).delete().eq('id', parseInt(c[1], 10));
      if (res.error) FM.toast(errText(res.error), 6000);
      else { FM.toast('삭제했습니다.'); if (c[0] === 'post') location.href = 'board.html'; else renderAll(); }
      return;
    }
    var hide = e.target.closest('[data-cm-hide]');
    if (hide) {
      var d = hide.dataset.cmHide.split(':');
      var r2 = await FM.client.from(TABLE_OF[d[0]])
        .update({ is_hidden: d[2] === '1' }).eq('id', parseInt(d[1], 10));
      if (r2.error) FM.toast(errText(r2.error), 6000);
      else { FM.toast(d[2] === '1' ? '숨김 처리했습니다.' : '숨김을 해제했습니다.'); renderAll(); }
    }
  });

  async function likeMap(targetType, ids) {
    var counts = {}, mine = {};
    if (!ids.length) return { counts: counts, mine: mine };
    var res = await FM.client.from('likes').select('target_id,user_id')
      .eq('target_type', targetType).in('target_id', ids);
    (res.data || []).forEach(function (r) {
      counts[r.target_id] = (counts[r.target_id] || 0) + 1;
      if (FM.user && r.user_id === FM.user.id) mine[r.target_id] = true;
    });
    return { counts: counts, mine: mine };
  }

  /* ---------- 댓글 목록 HTML (피규어 댓글·게시글 댓글 공용) ---------- */
  function commentHtml(c, targetType, likes, replies) {
    if (blocked.has(c.user_id) && !(FM.user && FM.user.id === c.user_id)) {
      return '<div class="cm-comment cm-blocked">차단한 회원의 댓글입니다.</div>';
    }
    var h = '<div class="cm-comment' + (c.parent_id ? ' cm-reply' : '') + '">' +
      '<div class="cm-meta"><b>' + esc(nick(c)) + '</b>' +
      '<span>' + fmtDate(c.created_at) + '</span>' +
      (c.is_hidden ? '<span class="cm-hidden-badge">숨김 처리됨</span>' : '') + '</div>' +
      '<p class="cm-body">' + richBody(c.body) + '</p>' +
      actionBtns(c, targetType, likes.counts[c.id] || 0, !!likes.mine[c.id]);
    if (!c.parent_id) {
      h += ' <button type="button" class="cm-act" data-cm-reply="' + c.id + '">답글</button>' +
        '<form class="cm-reply-form" data-cm-reply-form="' + c.id + '" hidden>' +
        '<textarea name="body" rows="2" maxlength="2000" placeholder="답글을 적어 주세요"></textarea>' +
        '<button type="submit" class="btn">답글 등록</button></form>';
    }
    h += '</div>';
    (replies || []).forEach(function (r) { h += commentHtml(r, targetType, likes, []); });
    return h;
  }
  function commentListHtml(rows, targetType, likes) {
    var tops = rows.filter(function (r) { return !r.parent_id; });
    var byParent = {};
    rows.filter(function (r) { return r.parent_id; }).forEach(function (r) {
      (byParent[r.parent_id] = byParent[r.parent_id] || []).push(r);
    });
    if (!tops.length) return '<p class="cm-empty">아직 댓글이 없습니다. 첫 댓글을 남겨 보세요.</p>';
    return tops.map(function (c) { return commentHtml(c, targetType, likes, byParent[c.id] || []); }).join('');
  }
  function bindReplyForms(root, onSubmit) {
    root.querySelectorAll('[data-cm-reply]').forEach(function (btn) {
      btn.addEventListener('click', function () {
        if (!FM.user) { FM.openAuth('login', '답글은 로그인 후 이용할 수 있습니다.'); return; }
        var f = root.querySelector('[data-cm-reply-form="' + btn.dataset.cmReply + '"]');
        if (f) { f.hidden = !f.hidden; if (!f.hidden) f.body.focus(); }
      });
    });
    root.querySelectorAll('[data-cm-reply-form]').forEach(function (f) {
      f.addEventListener('submit', function (e) {
        e.preventDefault();
        onSubmit(f.body.value.trim(), parseInt(f.dataset.cmReplyForm, 10));
      });
    });
  }
  function commentFormHtml(placeholder) {
    if (!FM.user) {
      return '<div class="cm-login-hint">댓글은 로그인 후 쓸 수 있습니다. ' +
        '<button type="button" class="btn" data-auth-open="login">로그인</button> ' +
        '<button type="button" class="btn primary" data-auth-open="signup">회원가입</button></div>';
    }
    return '<form class="cm-form" data-cm-comment-form>' +
      '<textarea name="body" rows="3" maxlength="2000" placeholder="' + esc(placeholder) + '"></textarea>' +
      '<div class="cm-form-row"><span class="cm-hint">욕설·도배·개인정보 노출은 숨김 처리될 수 있습니다.</span>' +
      '<button type="submit" class="btn primary">댓글 등록</button></div></form>';
  }

  /* ---------- 상세 페이지: 평점 + 댓글 ---------- */
  async function renderFigureCommunity(box) {
    var uid = parseInt(box.dataset.figureCommunity, 10);
    if (!uid) return;
    box.innerHTML = '<p class="cm-loading">댓글을 불러오는 중…</p>';
    await FM.ready.catch(function () {});
    await loadBlocked();
    var results = await Promise.all([
      FM.client.from('ratings').select('user_id,score').eq('figure_uid', uid),
      FM.client.from('comments')
        .select('id,user_id,parent_id,body,is_hidden,created_at,profiles(nickname)')
        .eq('figure_uid', uid).order('created_at', { ascending: true }).limit(200)
    ]);
    if (results[0].error || results[1].error) {
      box.innerHTML = '<h3>평점과 댓글</h3>' + NOTICE;
      errText(results[0].error || results[1].error);
      return;
    }
    tablesReady2 = true;
    var ratings = results[0].data || [], comments = results[1].data || [];
    var avg = ratings.length
      ? ratings.reduce(function (s, r) { return s + r.score; }, 0) / ratings.length : 0;
    var my = FM.user ? (ratings.filter(function (r) { return r.user_id === FM.user.id; })[0] || {}).score : 0;
    var likes = await likeMap('comment', comments.map(function (c) { return c.id; }));
    var starBtns = [1, 2, 3, 4, 5].map(function (n) {
      return '<button type="button" class="cm-star' + (n <= (my || 0) ? ' on' : '') +
        '" data-cm-rate="' + n + '" aria-label="' + n + '점">★</button>';
    }).join('');
    box.innerHTML =
      '<h3>평점과 댓글 <span class="cm-count">댓글 ' + comments.length + '개</span></h3>' +
      '<div class="cm-rating"><span class="cm-avg">' + (ratings.length ? avg.toFixed(1) : '–') + '</span>' +
      '<span class="cm-stars-view">' + stars(avg) + '</span>' +
      '<span class="cm-rating-count">' + ratings.length + '명 평가</span>' +
      '<span class="cm-my-rating">' + (FM.user ? '내 평점 ' + starBtns : '평점은 로그인 후 남길 수 있습니다.') + '</span></div>' +
      '<div class="cm-comments">' + commentListHtml(comments, 'comment', likes) + '</div>' +
      commentFormHtml('이 피규어에 대한 감상이나 정보를 남겨 보세요.');
    box.querySelectorAll('[data-cm-rate]').forEach(function (btn) {
      btn.addEventListener('click', async function () {
        var score = parseInt(btn.dataset.cmRate, 10);
        var res = await FM.client.from('ratings')
          .upsert({ user_id: FM.user.id, figure_uid: uid, score: score },
            { onConflict: 'user_id,figure_uid' });
        if (res.error) FM.toast(errText(res.error), 6000);
        else { FM.toast(score + '점을 남겼습니다.'); renderFigureCommunity(box); }
      });
    });
    async function submit(body, parentId) {
      if (!body) { FM.toast('댓글 내용을 적어 주세요.'); return; }
      var res = await FM.client.from('comments').insert({
        figure_uid: uid, user_id: FM.user.id, parent_id: parentId || null, body: body
      });
      if (res.error) FM.toast(errText(res.error), 6000);
      else renderFigureCommunity(box);
    }
    var form = box.querySelector('[data-cm-comment-form]');
    if (form) form.addEventListener('submit', function (e) {
      e.preventDefault(); submit(form.body.value.trim(), null);
    });
    bindReplyForms(box, submit);
  }

  /* ---------- 게시판 목록 ---------- */
  var boardCat = 'all';
  async function renderBoard(root) {
    var prefix = root.dataset.prefix || '';
    root.innerHTML = '<p class="cm-loading">게시판을 불러오는 중…</p>';
    await FM.ready.catch(function () {});
    await loadBlocked();
    var q = FM.client.from('posts')
      .select('id,category,user_id,title,view_count,is_hidden,is_pinned,created_at,profiles(nickname),post_comments(count)')
      .order('is_pinned', { ascending: false })
      .order('created_at', { ascending: false }).limit(50);
    if (boardCat !== 'all') q = q.eq('category', boardCat);
    var res = await q;
    if (res.error) {
      root.innerHTML = '<div class="cm-board-head"><h1>커뮤니티</h1></div>' + NOTICE;
      errText(res.error);
      return;
    }
    tablesReady2 = true;
    var posts = res.data || [];
    var likes = await likeMap('post', posts.map(function (p) { return p.id; }));
    var tabs = ['all', 'free', 'question', 'photo'].map(function (c) {
      return '<button type="button" class="cm-tab' + (boardCat === c ? ' on' : '') +
        '" data-cm-cat="' + c + '">' + (c === 'all' ? '전체' : CATS[c]) + '</button>';
    }).join('');
    var rows = posts.map(function (p) {
      var cnt = p.post_comments && p.post_comments[0] ? p.post_comments[0].count : 0;
      if (blocked.has(p.user_id) && !(FM.user && FM.user.id === p.user_id)) {
        return '<div class="cm-post-row cm-blocked"><span class="cm-post-title">차단한 회원의 글입니다.</span></div>';
      }
      return '<a class="cm-post-row" href="' + esc(prefix) + 'post.html?id=' + p.id + '">' +
        '<span class="cm-cat">' + (p.is_pinned ? '공지' : CATS[p.category]) + '</span>' +
        '<span class="cm-post-title">' + esc(p.title) +
        (cnt ? ' <span class="cm-cnt">[' + cnt + ']</span>' : '') +
        (p.is_hidden ? ' <span class="cm-hidden-badge">숨김</span>' : '') + '</span>' +
        '<span class="cm-post-meta">' + esc(nick(p)) + ' · ' + fmtDate(p.created_at) +
        ' · 조회 ' + p.view_count + ' · ♥ ' + (likes.counts[p.id] || 0) + '</span></a>';
    }).join('');
    root.innerHTML =
      '<div class="cm-board-head"><div><span class="eyebrow">Community</span><h1>커뮤니티</h1>' +
      '<p>자유롭게 이야기하고, 궁금한 것을 묻고, 소장품을 자랑하는 공간입니다. 거래 글은 운영 정책상 받지 않습니다.</p></div>' +
      (FM.user
        ? '<button type="button" class="btn primary" data-cm-write-toggle>글쓰기</button>'
        : '<button type="button" class="btn primary" data-auth-open="login">로그인하고 글쓰기</button>') +
      '</div>' +
      '<form class="cm-write" data-cm-write-form hidden>' +
      '<div class="cm-write-row"><select name="category">' +
      Object.keys(CATS).map(function (c) {
        return '<option value="' + c + '"' + (boardCat === c ? ' selected' : '') + '>' + CATS[c] + '</option>';
      }).join('') + '</select>' +
      '<input name="title" type="text" maxlength="120" placeholder="제목을 적어 주세요"></div>' +
      '<textarea name="body" rows="8" maxlength="10000" placeholder="내용을 적어 주세요. 이미지 주소나 유튜브 링크를 붙여넣으면 글 안에 바로 표시됩니다."></textarea>' +
      '<div class="cm-form-row"><span class="cm-hint">욕설·도배·불법 복제 거래·개인정보 노출은 숨김 처리될 수 있습니다.</span>' +
      '<button type="submit" class="btn primary">등록</button></div></form>' +
      '<div class="cm-tabs">' + tabs + '</div>' +
      '<div class="cm-post-list">' + (rows || '<p class="cm-empty">아직 글이 없습니다. 첫 글을 남겨 보세요.</p>') + '</div>';
    root.querySelectorAll('[data-cm-cat]').forEach(function (btn) {
      btn.addEventListener('click', function () { boardCat = btn.dataset.cmCat; renderBoard(root); });
    });
    var toggle = root.querySelector('[data-cm-write-toggle]');
    var form = root.querySelector('[data-cm-write-form]');
    if (toggle && form) toggle.addEventListener('click', function () {
      form.hidden = !form.hidden;
      if (!form.hidden) form.title.focus();
    });
    if (form) form.addEventListener('submit', async function (e) {
      e.preventDefault();
      var title = form.title.value.trim(), body = form.body.value.trim();
      if (!title || !body) { FM.toast('제목과 내용을 모두 적어 주세요.'); return; }
      var ins = await FM.client.from('posts').insert({
        category: form.category.value, user_id: FM.user.id, title: title, body: body
      }).select('id').single();
      if (ins.error) FM.toast(errText(ins.error), 6000);
      else location.href = prefix + 'post.html?id=' + ins.data.id;
    });
  }

  /* ---------- 게시글 보기 ---------- */
  async function renderPost(root) {
    var prefix = root.dataset.prefix || '';
    var id = parseInt(new URLSearchParams(location.search).get('id'), 10);
    if (!id) { root.innerHTML = '<p class="cm-empty">글 번호가 없습니다. <a href="' + esc(prefix) + 'board.html">게시판으로</a></p>'; return; }
    root.innerHTML = '<p class="cm-loading">글을 불러오는 중…</p>';
    await FM.ready.catch(function () {});
    await loadBlocked();
    FM.client.rpc('increment_post_view', { p_post_id: id }).then(function () {}, function () {});
    var results = await Promise.all([
      FM.client.from('posts')
        .select('id,category,user_id,title,body,view_count,is_hidden,is_pinned,created_at,profiles(nickname)')
        .eq('id', id).maybeSingle(),
      FM.client.from('post_comments')
        .select('id,user_id,parent_id,body,is_hidden,created_at,profiles(nickname)')
        .eq('post_id', id).order('created_at', { ascending: true }).limit(200)
    ]);
    if (results[0].error || results[1].error) {
      root.innerHTML = NOTICE; errText(results[0].error || results[1].error); return;
    }
    tablesReady2 = true;
    var post = results[0].data, comments = results[1].data || [];
    if (!post) {
      root.innerHTML = '<p class="cm-empty">글을 찾을 수 없습니다. 삭제됐거나 숨김 처리된 글일 수 있습니다. ' +
        '<a href="' + esc(prefix) + 'board.html">게시판으로 돌아가기</a></p>';
      return;
    }
    var postLikes = await likeMap('post', [post.id]);
    var likes = await likeMap('post_comment', comments.map(function (c) { return c.id; }));
    root.innerHTML =
      '<p class="crumb"><a href="' + esc(prefix) + 'board.html">커뮤니티</a> / <b>' + CATS[post.category] + '</b></p>' +
      '<article class="cm-post">' +
      '<h1>' + esc(post.title) + (post.is_hidden ? ' <span class="cm-hidden-badge">숨김 처리됨</span>' : '') + '</h1>' +
      '<div class="cm-meta"><b>' + esc(nick(post)) + '</b><span>' + fmtDate(post.created_at) +
      '</span><span>조회 ' + post.view_count + '</span></div>' +
      '<div class="cm-post-body">' + richBody(post.body) + '</div>' +
      actionBtns(post, 'post', postLikes.counts[post.id] || 0, !!postLikes.mine[post.id]) +
      '</article>' +
      '<section class="cm-post-comments"><h3>댓글 <span class="cm-count">' + comments.length + '개</span></h3>' +
      '<div class="cm-comments">' + commentListHtml(comments, 'post_comment', likes) + '</div>' +
      commentFormHtml('댓글을 남겨 보세요.') + '</section>' +
      '<p><a class="btn" href="' + esc(prefix) + 'board.html">← 게시판 목록</a></p>';
    async function submit(body, parentId) {
      if (!body) { FM.toast('댓글 내용을 적어 주세요.'); return; }
      var res = await FM.client.from('post_comments').insert({
        post_id: id, user_id: FM.user.id, parent_id: parentId || null, body: body
      });
      if (res.error) FM.toast(errText(res.error), 6000);
      else renderPost(root);
    }
    var form = root.querySelector('[data-cm-comment-form]');
    if (form) form.addEventListener('submit', function (e) {
      e.preventDefault(); submit(form.body.value.trim(), null);
    });
    bindReplyForms(root, submit);
  }

  function renderAll() {
    document.querySelectorAll('[data-figure-community]').forEach(renderFigureCommunity);
    var b = document.getElementById('boardRoot'); if (b) renderBoard(b);
    var p = document.getElementById('postRoot'); if (p) renderPost(p);
  }
  FM.renderCommunity = renderAll;
  FM.onAuth(function () { renderAll(); });
  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', renderAll);
  } else {
    renderAll();
  }
})();
