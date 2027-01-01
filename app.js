// 아침열기 앱: 설치 안내, 오프라인 저장, 기사 공유
(function () {
  'use strict';
  var standalone = window.matchMedia('(display-mode: standalone)').matches || window.navigator.standalone === true;
  if (standalone) document.documentElement.classList.add('standalone');

  if ('serviceWorker' in navigator) {
    window.addEventListener('load', function () {
      navigator.serviceWorker.register('./sw.js', { scope: './' }).catch(function () {});
    });
  }

  function toast(msg) {
    var t = document.getElementById('toast');
    if (!t) { alert(msg); return; }
    var old = t.textContent;
    t.textContent = msg;
    t.classList.add('show');
    setTimeout(function () { t.classList.remove('show'); t.textContent = old; }, 2200);
  }

  // ---- 기사 공유 (폰 공유창 → 카톡 등) ----
  var SHARE_ICON = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><circle cx="18" cy="5" r="3"/><circle cx="6" cy="12" r="3"/><circle cx="18" cy="19" r="3"/><line x1="8.6" y1="13.5" x2="15.4" y2="17.5"/><line x1="15.4" y1="6.5" x2="8.6" y2="10.5"/></svg>';

  function shareArticle(title, url) {
    var text = '[아침열기 News] ' + title;
    if (navigator.share) {
      navigator.share({ title: title, text: text, url: url }).catch(function () {});
      return;
    }
    var full = text + '\n' + url;
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(full).then(function () { toast('기사 링크를 복사했어요. 카톡에 붙여 넣으세요.'); },
        function () { prompt('아래 내용을 복사하세요', full); });
    } else {
      prompt('아래 내용을 복사하세요', full);
    }
  }

  function addShareButtons() {
    var cards = document.querySelectorAll('.grid .card');
    for (var i = 0; i < cards.length; i++) {
      var card = cards[i];
      if (card.querySelector('.share-btn')) continue;
      // 한 줄 요약형 목록(news-row, 12월~)에는 아래 칸(card-footer)이 없어 버튼을 윗줄(row-meta) 오른쪽 끝에 둔다
      var footer = card.querySelector('.card-footer') || card.querySelector('.card-header.row-meta');
      var linkEl = card.querySelector('a.card-link') || card.querySelector('.card-title a');
      var titleEl = card.querySelector('.card-title');
      if (!footer || !linkEl || !titleEl) continue;
      var btn = document.createElement('button');
      btn.type = 'button';
      btn.className = 'share-btn';
      btn.innerHTML = SHARE_ICON + '<span>공유</span>';
      btn.setAttribute('aria-label', '기사 공유');
      btn.dataset.url = linkEl.href;
      btn.dataset.title = (titleEl.textContent || '').trim();
      btn.addEventListener('click', function (ev) {
        ev.preventDefault(); ev.stopPropagation();
        shareArticle(this.dataset.title, this.dataset.url);
      });
      // 공유 버튼과 바로가기를 오른쪽에 한 묶음으로
      var group = document.createElement('span');
      group.className = 'card-actions';
      if (linkEl.parentNode === footer) {
        footer.insertBefore(group, linkEl);
        group.appendChild(btn);
        group.appendChild(linkEl);
      } else {
        footer.appendChild(group);
        group.appendChild(btn);
      }
    }
  }

  // ---- 설치 안내 ----
  var deferred = null;
  var DISMISS_KEY = 'achim_install_dismissed';
  function dismissedRecently() {
    var v = +localStorage.getItem(DISMISS_KEY) || 0;
    return Date.now() - v < 7 * 24 * 3600 * 1000;
  }
  function showInstallBar(kind) {
    if (standalone || dismissedRecently() || document.getElementById('install-bar')) return;
    var bar = document.createElement('div');
    bar.id = 'install-bar';
    bar.className = 'install-bar show';
    var msg = kind === 'ios'
      ? '<b>홈 화면에 앱으로 추가</b>Safari 아래 공유 버튼 → "홈 화면에 추가"를 누르세요.'
      : kind === 'kakao'
      ? '<b>앱으로 설치하려면</b>카톡 안에서는 설치가 안 돼요. 크롬으로 열어 주세요.'
      : '<b>아침열기 앱 설치</b>홈 화면에서 바로 열 수 있어요.';
    var goLabel = kind === 'kakao' ? '크롬으로 열기' : '설치';
    bar.innerHTML = '<img src="icons/icon-192.png" alt=""><div class="txt">' + msg + '</div>' +
      (kind === 'ios' ? '' : '<button class="go" type="button">' + goLabel + '</button>') +
      '<button class="close" type="button" aria-label="닫기">닫기</button>';
    document.body.appendChild(bar);
    var go = bar.querySelector('.go');
    if (go) go.addEventListener('click', function () {
      if (kind === 'kakao') {
        location.href = 'kakaotalk://web/openExternal?url=' + encodeURIComponent(location.href);
        return;
      }
      if (!deferred) return;
      deferred.prompt();
      deferred.userChoice.then(function () { deferred = null; bar.remove(); });
    });
    bar.querySelector('.close').addEventListener('click', function () {
      localStorage.setItem(DISMISS_KEY, String(Date.now()));
      bar.remove();
    });
  }
  window.addEventListener('beforeinstallprompt', function (e) {
    e.preventDefault();
    deferred = e;
    showInstallBar('android');
  });
  window.addEventListener('appinstalled', function () {
    var bar = document.getElementById('install-bar');
    if (bar) bar.remove();
  });

  document.addEventListener('DOMContentLoaded', function () {
    addShareButtons();
    var ua = navigator.userAgent;
    var isIOS = /iPhone|iPad|iPod/.test(ua) || (ua.indexOf('Mac') > -1 && 'ontouchend' in document);
    var inKakao = /KAKAOTALK/i.test(ua);
    var isSafari = /Safari/.test(ua) && !/CriOS|FxiOS|KAKAOTALK|NAVER/.test(ua);
    if (inKakao && !standalone) showInstallBar('kakao');
    else if (isIOS && isSafari && !standalone) showInstallBar('ios');
  });
})();

/* ===================== 카드뉴스 탭 (앱 첫 화면) =====================
 * 카드 이미지는 공개 사이트에 없다. 접속 코드를 넣은 사람만 비공개 보관함(Worker)에서 받아 본다.
 * - 카드(기사)를 누르면 원문 기사로, 표지를 누르면 그날 카드 목록으로 간다.
 * - 저장·공유(카톡 등)는 휴대폰 공유창으로 이미지 파일을 넘긴다.
 */
(function () {
  'use strict';
  var CARD_API = 'https://achim-cards.exodusy5351.workers.dev';
  // 실제 보관함 주소는 배포 작업이 card_api.json에 적어 둔다(Cloudflare 계정마다 주소가 다름)
  var apiReady = null;
  function whenApi() {
    if (!apiReady) apiReady = fetch('card_api.json', { cache: 'no-store' })
      .then(function (r) { return r.ok ? r.json() : null; })
      .then(function (j) { if (j && /^https:\/\/achim-cards\.[a-z0-9-]+\.workers\.dev$/.test(j.url || '')) CARD_API = j.url; })
      .catch(function () {});
    return apiReady;
  }
  var KEY_CODE = 'achim_card_code', KEY_VIEW = 'achim_view', KEY_ROLE = 'achim_role', KEY_SRC = 'achim_card_src';
  var MOCK = window.ACHIM_CARD_MOCK || null;   // 시험판 미리보기용
  // src: 'news' = 뉴스 카드(공통), 'owner' = 아침열기 카드(전속·GA, 승현님 코드로만 보임)
  var state = { code: '', role: '', src: 'news', index: [], day: null, pos: 0, tag: '전체', q: '' };
  var blobCache = {};
  var root, histRoot, colRoot, archRoot, libRoot, bgRoot;

  function $(sel, el) { return (el || document).querySelector(sel); }
  function h(tag, attrs, kids) {
    var el = document.createElement(tag);
    Object.keys(attrs || {}).forEach(function (k) {
      if (k === 'text') el.textContent = attrs[k];
      else if (k.slice(0, 2) === 'on') el.addEventListener(k.slice(2), attrs[k]);
      else el.setAttribute(k, attrs[k]);
    });
    (kids || []).forEach(function (c) { if (c) el.appendChild(c); });
    return el;
  }
  function toast(msg) {
    var t = document.getElementById('toast');
    if (!t) return;
    if (t._orig == null) t._orig = t.textContent;
    t.textContent = msg; t.classList.add('show');
    clearTimeout(t._achim); t._achim = setTimeout(function () { t.classList.remove('show'); t.textContent = t._orig; }, 2200);
  }
  function getCode() { try { return localStorage.getItem(KEY_CODE) || ''; } catch (e) { return ''; } }
  function setCode(c) { try { c ? localStorage.setItem(KEY_CODE, c) : localStorage.removeItem(KEY_CODE); } catch (e) {} if (!c) setRole(''); }
  function setRole(r) { state.role = r || ''; try { r ? localStorage.setItem(KEY_ROLE, r) : localStorage.removeItem(KEY_ROLE); } catch (e) {} colTab(); }
  function base() { return state.src === 'owner' ? '/api/owner' : '/api'; }

  // ---------- 데이터 ----------
  function api(path) {
    if (MOCK) {
      if (state.code !== MOCK.code) return Promise.reject({ status: 401 });
      if (path === '/api/check') return Promise.resolve({ role: 'owner' });
      var m = path.indexOf('/api/owner/') === 0 ? (MOCK.owner || { index: { days: [] }, days: {} }) : MOCK;
      if (/\/index$/.test(path)) return Promise.resolve(m.index);
      var d = path.replace(/^.*\/day\//, '');
      return m.days[d] ? Promise.resolve(m.days[d]) : Promise.reject({ status: 404 });
    }
    return whenApi().then(function () { return fetch(CARD_API + path, { headers: { 'X-Card-Code': state.code } }); }).then(function (r) {
      if (!r.ok) throw { status: r.status };
      return r.json();
    });
  }
  function imgBlob(date, file) {
    var k = date + '/' + file, pre = base();
    // 같은 날 카드를 다시 만들면 파일 이름은 같고 그림만 바뀐다 → 만든 판(src)을 붙여 폰에 남은 옛 그림을 안 쓰게(2027-01-01)
    var v = (state.day && state.day.date === date && state.day.src) ? '?v=' + encodeURIComponent(state.day.src) : '';
    var ck = pre + '/' + k + v;
    if (blobCache[ck]) return blobCache[ck];
    var p;
    if (MOCK) p = new Promise(function (ok) {
      var u = (pre === '/api/owner' && MOCK.owner ? MOCK.owner.images : MOCK.images)[k], bin = atob(u.split(',')[1]), arr = new Uint8Array(bin.length);
      for (var i = 0; i < bin.length; i++) arr[i] = bin.charCodeAt(i);
      ok(new Blob([arr], { type: 'image/png' }));
    });
    else p = whenApi().then(function () { return fetch(CARD_API + pre + '/img/' + k + v, { headers: { 'X-Card-Code': state.code } }); }).then(function (r) {
      if (!r.ok) throw { status: r.status };
      return r.blob();
    });
    blobCache[ck] = p.catch(function (e) { delete blobCache[ck]; throw e; });
    return blobCache[ck];
  }
  function fillImg(img, date, file) {
    imgBlob(date, file).then(function (b) { img.src = URL.createObjectURL(b); }).catch(function () { img.alt = '이미지를 못 불러왔어요'; });
    return img;
  }

  // ---------- 화면 전환 ----------
  function setView(v) {
    document.body.classList.toggle('view-cards', v === 'cards');
    document.body.classList.toggle('view-hist', v === 'hist');
    document.body.classList.toggle('view-col', v === 'col');
    document.body.classList.toggle('view-arch', v === 'arch');
    document.body.classList.toggle('view-lib', v === 'lib');
    document.body.classList.toggle('view-bg', v === 'bg');
    document.querySelectorAll('.app-tabs button').forEach(function (b) { b.classList.toggle('on', b.dataset.v === v); });
    try { localStorage.setItem(KEY_VIEW, v); } catch (e) {}
    if (v === 'cards' && !root.dataset.ready) start();
    if (v === 'hist' && window.AchimHistory) window.AchimHistory.open(histRoot);   // history.js
    if (v === 'col' && window.AchimColumns) window.AchimColumns.open(colRoot);      // columns.js (12/24부터 탭 숨김, 글은 보관)
    if (v === 'arch' && window.AchimArchive) window.AchimArchive.open(archRoot);    // archive.js 아침열기 보관함 (승현님 코드로만)
    if (v === 'lib' && window.AchimYakgwan) window.AchimYakgwan.open(libRoot);      // yakgwan.js (승현님 코드로만)
    if (v === 'bg' && window.AchimBackground) window.AchimBackground.open(bgRoot);  // background.js (누구나)
    window.scrollTo(0, 0);
  }
  function buildTabs() {
    var ico = {
      cards: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="4" width="13" height="16" rx="2"/><path d="M19 7v12a2 2 0 0 1-2 2H8"/></svg>',
      hist: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M3 12a9 9 0 1 0 3-6.7L3 8"/><path d="M3 3v5h5"/><path d="M12 7v5l3 2"/></svg>',
      col: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 20h9"/><path d="M16.5 3.5a2.1 2.1 0 0 1 3 3L7 19l-4 1 1-4z"/></svg>',
      arch: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="3" width="18" height="5" rx="1"/><path d="M5 8v11a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8"/><path d="M10 12h4"/></svg>',
      lib: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M4 19.5A2.5 2.5 0 0 1 6.5 17H20"/><path d="M6.5 2H20v20H6.5A2.5 2.5 0 0 1 4 19.5v-15A2.5 2.5 0 0 1 6.5 2z"/><path d="M9 7h7M9 11h5"/></svg>',
      bg: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M9 18h6"/><path d="M10 22h4"/><path d="M12 2a7 7 0 0 0-4 12.7c.6.5 1 1.3 1 2.1V17h6v-.2c0-.8.4-1.6 1-2.1A7 7 0 0 0 12 2z"/></svg>',
      news: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M4 4h12v16H6a2 2 0 0 1-2-2z"/><path d="M16 8h4v10a2 2 0 0 1-2 2"/><path d="M8 8h4M8 12h4M8 16h4"/></svg>'
    };
    var nav = h('nav', { class: 'app-tabs', 'aria-label': '화면 고르기' });
    [['cards', '카드뉴스'], ['news', '오늘 기사'], ['hist', '지난 기사'], ['bg', '자료실']].forEach(function (t) {
      var b = h('button', { type: 'button', 'data-v': t[0], onclick: function () { setView(t[0]); } });
      b.innerHTML = ico[t[0]] + '<span>' + t[1] + '</span>';
      nav.appendChild(b);
    });
    tabIco = ico;
    document.body.appendChild(nav);
    document.body.classList.add('has-app-tabs');
    colTab();
  }
  // 아침열기(예전 '보관함'·'아침열기 칼럼')·약관 찾기(예전 '자료실') 탭: 승현님 코드(owner)로 연 폰에만 보인다. RC 폰에는 탭 자체가 없다.
  // 2027-01-01 승현님: 배경자료 → '자료실', 보관함 → '아침열기 칼럼' → 같은 날 '아침열기'로. 이름이 겹치지 않게 약관 쪽은 '약관 찾기'.
  // 칼럼 탭은 2026-12-24 승현님 결정으로 숨김(칼럼 글은 보관함에 그대로 둠, columns.js도 남겨 둠).
  var tabIco = null;
  function colTab() {
    var nav = document.querySelector('.app-tabs');
    if (!nav || !tabIco) return;
    var owner = (function () { try { return localStorage.getItem(KEY_ROLE) === 'owner'; } catch (e) { return false; } })();
    // 아침열기 보관함·자료실(약관 찾기) 둘 다 승현님 코드 전용. 예전 칼럼 탭이 남아 있으면 치운다.
    var oldCol = nav.querySelector('[data-v="col"]');
    if (oldCol) { oldCol.remove(); if (document.body.classList.contains('view-col')) setView('cards'); }
    [['arch', '아침열기'], ['lib', '약관 찾기']].forEach(function (t) {
      var b = nav.querySelector('[data-v="' + t[0] + '"]');
      if (owner && !b) {
        b = h('button', { type: 'button', 'data-v': t[0], onclick: function () { setView(t[0]); } });
        b.innerHTML = tabIco[t[0]] + '<span>' + t[1] + '</span>';
        nav.appendChild(b);
      } else if (!owner && b) {
        b.remove();
        if (document.body.classList.contains('view-' + t[0])) setView('cards');
      }
    });
  }

  // ---------- 접속 코드 ----------
  function showLock(msg) {
    root.innerHTML = '';
    var err = h('div', { class: 'cv-err', text: msg || '' });
    var input = h('input', { type: 'password', autocomplete: 'off', placeholder: '접속 코드', 'aria-label': '접속 코드' });
    var form = h('form', { onsubmit: function (e) {
      e.preventDefault();
      var c = input.value.trim();
      if (!c) { err.textContent = '코드를 넣어 주세요.'; return; }
      state.code = c; err.textContent = '확인 중…';
      api('/api/check').then(function (r) {
        setCode(c); setRole(r && r.role);
        // 폰이 저장 공간을 정리할 때도 코드가 지워지지 않게 '오래 보관'을 요청
        try { if (navigator.storage && navigator.storage.persist) navigator.storage.persist(); } catch (e2) {}
        loadIndex();
      })
        .catch(function (e) { state.code = ''; err.textContent = e && e.status === 401 ? '코드가 맞지 않아요.' : '연결이 안 돼요. 잠시 뒤 다시 해 주세요.'; });
    } }, [input, h('button', { class: 'cv-btn', type: 'submit', text: '열기' })]);
    var hint = MOCK ? h('p', { text: '시험판: 0000 을 넣어 보세요.', style: 'margin-top:6px;color:#ea580c;font-weight:700' }) : null;
    root.appendChild(h('div', { class: 'cv-box cv-lock' }, [
      h('div', { class: 'ico', text: '🗂️' }),
      h('h2', { text: '카드뉴스 보관함' }),
      h('p', { text: '영업단 접속 코드를 한 번만 넣으면 이 폰에서는 계속 열려요. 매일 새벽 만든 카드뉴스를 보고 저장·공유할 수 있어요.' }),
      form, err, hint,
      h('button', { class: 'cv-link', type: 'button', text: '기사 먼저 보기 ›', onclick: function () { setView('news'); } })
    ]));
  }

  // ---------- 목록·보기 ----------
  function start() {
    root.dataset.ready = '1';
    state.code = getCode();
    if (!state.code) return showLock();
    root.innerHTML = '<div class="cv-box cv-empty">카드를 불러오는 중…</div>';
    try { state.role = localStorage.getItem(KEY_ROLE) || ''; } catch (e) {}
    if (state.role) return loadIndex();
    api('/api/check').then(function (r) { setRole(r && r.role); }).catch(function () {}).then(loadIndex);
  }
  // 승현님(owner)에게만: 뉴스 카드 | 아침열기 카드(전속·GA) 고르기
  function srcSwitch() {
    if (state.role !== 'owner') return null;
    var box = h('div', { class: 'cv-src', role: 'tablist' });
    [['news', '뉴스 카드'], ['owner', '신단장의 아침열기']].forEach(function (t) {
      box.appendChild(h('button', { type: 'button', class: state.src === t[0] ? 'on' : '', text: t[1], onclick: function () {
        if (state.src === t[0]) return;
        state.src = t[0]; state.tag = '전체'; state.q = '';
        try { localStorage.setItem(KEY_SRC, t[0]); } catch (e) {}
        root.innerHTML = '<div class="cv-box cv-empty">카드를 불러오는 중…</div>';
        loadIndex();
      } }));
    });
    return box;
  }
  function emptyMsg() {
    return state.src === 'owner'
      ? '아직 신단장의 아침열기 카드가 없어요. 평일 아침 아침열기 메일이 오면 9시~10시 사이에 만들어져요.'
      : '아직 올라온 카드가 없어요. 새벽 카드가 만들어지면 여기에 쌓여요.';
  }
  function loadIndex() {
    if (state.role === 'owner') { try { state.src = localStorage.getItem(KEY_SRC) || 'news'; } catch (e) {} } else state.src = 'news';
    api(base() + '/index').then(function (ix) {
      state.index = (ix && ix.days) || [];
      if (!state.index.length) {
        root.innerHTML = '';
        var sw = srcSwitch(); if (sw) root.appendChild(sw);
        root.appendChild(h('div', { class: 'cv-box cv-empty', text: emptyMsg() }));
        return;
      }
      openDay(state.index[0].date);
    }).catch(function (e) {
      if (e && e.status === 401) { setCode(''); state.code = ''; return showLock('코드가 바뀌었어요. 새 코드를 넣어 주세요.'); }
      root.innerHTML = '<div class="cv-box cv-empty">카드를 불러오지 못했어요. 인터넷 연결을 확인해 주세요.</div>';
    });
  }
  function openDay(date, keepScroll) {
    api(base() + '/day/' + date).then(function (day) {
      state.day = day; state.pos = 0;
      render();
      if (!keepScroll) window.scrollTo({ top: 0, behavior: 'smooth' });
    }).catch(function () { toast('그날 카드를 못 불러왔어요'); });
  }
  function slides() {
    var d = state.day;
    return [{ file: d.cover.file, cover: true, title: d.cover.title }].concat(d.cards);
  }

  function render() {
    var d = state.day, list = slides();
    root.innerHTML = '';
    var isLatest = state.index.length && state.index[0].date === d.date;

    // 넘겨 보기
    var track = h('div', { class: 'cv-track' });
    list.forEach(function (s, i) {
      var img = fillImg(h('img', { alt: s.cover ? '표지: ' + s.title : s.title, loading: i < 2 ? 'eager' : 'lazy' }), d.date, s.file);
      var tap = h('span', { class: 'cv-tap', text: s.cover ? '누르면 오늘 카드 목록' : (s.link ? '누르면 원문 기사' : '') });
      track.appendChild(h('div', { class: 'cv-slide', 'data-i': i, onclick: function () { tapSlide(i); } }, [img, s.cover || s.link ? tap : null]));
    });
    var dots = h('div', { class: 'cv-dots' }, list.map(function (_, i) { return h('i', { class: i === 0 ? 'on' : '' }); }));
    var cap = h('div', { class: 'cv-cap' });
    function syncPos() {
      var i = Math.round(track.scrollLeft / (track.clientWidth + 10));
      i = Math.max(0, Math.min(list.length - 1, i));
      state.pos = i;
      dots.querySelectorAll('i').forEach(function (el, k) { el.className = k === i ? 'on' : ''; });
      var s = list[i];
      cap.textContent = (i + 1) + ' / ' + list.length + ' · ' + (s.cover ? '표지' : (s.tag ? s.tag + ' · ' : '') + s.title);
      linkBtn.textContent = s.cover ? '카드 목록' : '원문 기사';
      linkBtn.disabled = !s.cover && !s.link;
    }
    var scrollT;
    track.addEventListener('scroll', function () { clearTimeout(scrollT); scrollT = setTimeout(syncPos, 60); }, { passive: true });
    function go(k) { track.scrollTo({ left: k * (track.clientWidth + 10), behavior: 'smooth' }); }
    var viewer = h('div', { class: 'cv-viewer' }, [
      track,
      h('button', { class: 'cv-nav prev', type: 'button', 'aria-label': '이전', text: '‹', onclick: function () { go(Math.max(0, state.pos - 1)); } }),
      h('button', { class: 'cv-nav next', type: 'button', 'aria-label': '다음', text: '›', onclick: function () { go(Math.min(list.length - 1, state.pos + 1)); } })
    ]);

    var linkBtn = h('button', { class: 'cv-btn', type: 'button', text: '카드 목록', onclick: function () { tapSlide(state.pos); } });
    var acts = h('div', { class: 'cv-acts' }, [
      linkBtn,
      h('button', { class: 'cv-btn ghost', type: 'button', text: '이 장 저장', onclick: function () { saveOne(list[state.pos]); } }),
      h('button', { class: 'cv-btn ghost', type: 'button', text: '이 장 공유', onclick: function () { shareFiles([list[state.pos]]); } }),
      h('button', { class: 'cv-btn orange', type: 'button', text: '전체 ' + list.length + '장 공유', onclick: function () { shareFiles(list); } })
    ]);

    // 그날 카드 목록 (표지를 누르면 여기로)
    var rows = h('div', { class: 'cv-list', id: 'cv-day-list' });
    d.cards.forEach(function (c, i) {
      rows.appendChild(h('button', { type: 'button', class: 'cv-row', onclick: function () { openLink(c); } }, [
        fillImg(h('img', { class: 'th', alt: '', loading: 'lazy' }), d.date, c.file),
        h('span', { class: 'tx' }, [h('span', { class: 'tg', text: c.tag || '뉴스' }), h('span', { class: 'tt', text: c.title })]),
        h('span', { class: 'go', text: c.link ? '원문 ›' : '' })
      ]));
    });

    var top = h('div', { class: 'cv-box' }, [
      h('div', { class: 'cv-h' }, [h('h2', { text: (state.src === 'owner' ? (isLatest ? '오늘의 신단장의 아침열기' : '지난 신단장의 아침열기') : (isLatest ? '오늘의 카드뉴스' : '지난 카드뉴스')) }), h('span', { text: d.label })]),
      viewer, dots, cap, acts,
      h('div', { class: 'cv-h', style: 'margin-top:18px' }, [h('h2', { text: '이날 카드 ' + d.cards.length + '장' }), h('span', { text: state.src === 'owner' ? '승현님 전용' : '누르면 원문 기사' })]),
      rows
    ]);
    var sw = srcSwitch();
    if (sw) root.appendChild(sw);
    root.appendChild(top);
    root.appendChild(renderArchive());
    syncPos();
  }

  function tapSlide(i) {
    var s = slides()[i];
    if (s.cover) {
      var l = document.getElementById('cv-day-list');
      if (l) { l.scrollIntoView({ behavior: 'smooth', block: 'start' }); l.querySelectorAll('.cv-row').forEach(function (r) { r.classList.add('hl'); setTimeout(function () { r.classList.remove('hl'); }, 1400); }); }
    } else openLink(s);
  }
  function openLink(c) {
    if (!c.link) return toast('이 카드는 원문 링크가 없어요');
    window.open(c.link, '_blank', 'noopener,noreferrer');
  }

  // ---------- 보관함 ----------
  function renderArchive() {
    var tags = ['전체'];
    state.index.forEach(function (x) { (x.tags || []).forEach(function (t) { if (tags.indexOf(t) < 0) tags.push(t); }); });
    var grid = h('div', { class: 'cv-days' });
    function fill() {
      grid.innerHTML = '';
      var q = state.q.trim();
      var hits = state.index.filter(function (x) {
        if (state.tag !== '전체' && (x.tags || []).indexOf(state.tag) < 0) return false;
        if (!q) return true;
        return [x.title, x.label].concat(x.titles || []).join(' ').indexOf(q) >= 0;
      });
      if (!hits.length) { grid.appendChild(h('div', { class: 'cv-empty', text: '맞는 카드가 없어요.' })); return; }
      hits.forEach(function (x) {
        grid.appendChild(h('button', { type: 'button', class: 'cv-day' + (state.day && state.day.date === x.date ? ' on' : ''), onclick: function () { openDay(x.date); } }, [
          fillImg(h('img', { class: 'th', alt: '', loading: 'lazy' }), x.date, x.cover),
          h('span', { class: 'mt' }, [h('span', { class: 'dt', text: x.label + ' · ' + x.count + '장' }), h('span', { class: 'ti', text: x.title })])
        ]));
      });
    }
    var chips = h('div', { class: 'cv-chips' }, tags.map(function (t) {
      return h('button', { type: 'button', class: 'cv-chip' + (t === state.tag ? ' on' : ''), text: t, onclick: function (e) {
        state.tag = t; chips.querySelectorAll('.cv-chip').forEach(function (c) { c.classList.toggle('on', c === e.currentTarget); }); fill();
      } });
    }));
    var search = h('input', { class: 'cv-search', type: 'search', placeholder: '지난 카드 찾기 (예: 간병, 실손)', value: state.q });
    search.addEventListener('input', function () { state.q = search.value; fill(); });
    fill();
    return h('div', { class: 'cv-box cv-arch' }, [
      h('div', { class: 'cv-h' }, [h('h2', { text: '카드 보관함' }), h('span', { text: state.index.length + '일치' })]),
      search, chips, grid,
      h('div', { class: 'cv-foot' }, [
        h('span', { text: '카드는 영업단 안에서만 써 주세요.' }),
        h('button', { class: 'cv-link', type: 'button', text: '코드 지우기', onclick: function () { setCode(''); state.code = ''; blobCache = {}; showLock(); } })
      ])
    ]);
  }

  // ---------- 저장·공유 ----------
  function fname(s) { return (state.src === 'owner' ? '신단장의아침열기_' : '아침열기_') + state.day.date + '_' + s.file; }
  function saveOne(s) {
    imgBlob(state.day.date, s.file).then(function (b) {
      var a = h('a', { href: URL.createObjectURL(b), download: fname(s) });
      document.body.appendChild(a); a.click(); a.remove();
      toast('사진을 저장했어요');
    }).catch(function () { toast('저장하지 못했어요'); });
  }
  function shareFiles(items) {
    Promise.all(items.map(function (s) {
      return imgBlob(state.day.date, s.file).then(function (b) { return new File([b], fname(s), { type: 'image/png' }); });
    })).then(function (files) {
      var data = { files: files, title: '아침열기 카드뉴스 ' + state.day.label };
      if (navigator.canShare && navigator.canShare(data)) return navigator.share(data).catch(function () {});
      if (files.length === 1) return saveOne(items[0]);
      toast('이 휴대폰은 한 번에 여러 장 공유가 안 돼요. 한 장씩 공유해 주세요.');
    }).catch(function () { toast('이미지를 준비하지 못했어요'); });
  }


  // ---------- 아침 알림(웹 푸시) ----------
  // 매일 아침 "오늘 기사 n건"을 알림으로. 알림을 켜면 이 폰의 알림 주소만 보관함 서버에 등록된다(이름·번호 없음).
  var KEY_PUSH_DISMISS = 'achim_push_dismissed';
  var isIOS = /iPhone|iPad|iPod/.test(navigator.userAgent) || (navigator.userAgent.indexOf('Mac') > -1 && 'ontouchend' in document);
  var standaloneNow = document.documentElement.classList.contains('standalone');
  function pushSupported() {
    return 'serviceWorker' in navigator && 'PushManager' in window && 'Notification' in window && !MOCK &&
      (!isIOS || standaloneNow);   // 아이폰은 홈 화면에 추가한 앱에서만 알림이 된다
  }
  function b64ToBytes(b64) {
    var s = b64.replace(/-/g, '+').replace(/_/g, '/'); s += '==='.slice((s.length + 3) % 4);
    var bin = atob(s), out = new Uint8Array(bin.length);
    for (var i = 0; i < bin.length; i++) out[i] = bin.charCodeAt(i);
    return out;
  }
  function postJson(path, obj) {
    // text/plain 으로 보내면 브라우저가 사전 확인 요청 없이 바로 보낸다(서버는 사이트 주소에서 온 요청만 받음)
    return whenApi().then(function () {
      return fetch(CARD_API + path, { method: 'POST', headers: { 'Content-Type': 'text/plain' }, body: JSON.stringify(obj) });
    });
  }
  function subscribePush(quiet) {
    return navigator.serviceWorker.ready.then(function (reg) {
      return reg.pushManager.getSubscription().then(function (old) {
        if (old) return old;
        return whenApi().then(function () { return fetch(CARD_API + '/api/push/key'); })
          .then(function (r) { if (!r.ok) throw new Error('key'); return r.json(); })
          .then(function (k) { return reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: b64ToBytes(k.publicKey) }); });
      });
    }).then(function (sub) {
      return postJson('/api/push/sub', sub.toJSON ? sub.toJSON() : sub);
    }).then(function (r) {
      if (!r.ok) throw new Error('sub');
      if (!quiet) toast('아침 알림을 켰어요. 매일 아침 오늘 기사 수를 알려 드려요.');
    }).catch(function () { if (!quiet) toast('알림을 켜지 못했어요. 잠시 뒤 다시 해 주세요.'); });
  }
  function showPushBar() {
    if (!pushSupported() || document.getElementById('push-bar')) return;
    if (Notification.permission === 'granted') { subscribePush(true); return; }   // 예전에 허락한 폰은 조용히 다시 등록
    if (Notification.permission === 'denied') return;
    var v = +localStorage.getItem(KEY_PUSH_DISMISS) || 0;
    if (Date.now() - v < 30 * 24 * 3600 * 1000) return;
    var bar = h('div', { id: 'push-bar', class: 'push-bar' }, [
      h('span', { class: 'ico', text: '🔔' }),
      h('span', { class: 'txt' }, [h('b', { text: '아침 알림 받기' }), h('span', { text: '평일 아침 7시쯤 "오늘 기사 n건"을 알려 드려요.' })]),
      h('button', { type: 'button', class: 'go', text: '켜기', onclick: function () {
        Notification.requestPermission().then(function (p) {
          bar.remove();
          if (p === 'granted') subscribePush(false); else toast('휴대폰 설정에서 알림을 허용하면 받을 수 있어요.');
        });
      } }),
      h('button', { type: 'button', class: 'close', text: '닫기', onclick: function () {
        try { localStorage.setItem(KEY_PUSH_DISMISS, String(Date.now())); } catch (e) {}
        bar.remove();
      } })
    ]);
    var header = $('.container > header');
    if (header) header.insertAdjacentElement('afterend', bar);
  }

  // ---------- 익명 조회 수 ----------
  // 기사를 누른 횟수와 하루 앱 연 기기 수만 센다. 누가 봤는지(이름·번호·기기 정보)는 보내지 않는다.
  // 승현님 폰(owner 코드)은 세지 않는다.
  function beacon(obj) {
    if (MOCK || state.role === 'owner' || (function () { try { return localStorage.getItem(KEY_ROLE) === 'owner'; } catch (e) { return false; } })()) return;
    whenApi().then(function () {
      var body = new Blob([JSON.stringify(obj)], { type: 'text/plain' });
      if (navigator.sendBeacon && navigator.sendBeacon(CARD_API + '/api/hit', body)) return;
      fetch(CARD_API + '/api/hit', { method: 'POST', headers: { 'Content-Type': 'text/plain' }, body: JSON.stringify(obj), keepalive: true }).catch(function () {});
    });
  }
  function countOpen() {
    var today = new Date(Date.now() + 9 * 3600 * 1000).toISOString().slice(0, 10);
    try { if (localStorage.getItem('achim_open_day') === today) return; localStorage.setItem('achim_open_day', today); } catch (e) { return; }
    beacon({ k: 'open' });
  }
  document.addEventListener('click', function (e) {
    var card = e.target.closest && e.target.closest('.grid .card');
    if (!card || e.target.closest('.share-btn')) return;
    var a = card.querySelector('a.card-link') || card.querySelector('.card-title a');
    var link = card.getAttribute('data-href') || (a && a.href);
    if (!link) return;
    var t = card.querySelector('.card-title');
    beacon({ k: 'click', link: link, title: ((t && t.textContent) || '').trim().slice(0, 120), cat: card.getAttribute('data-category') || '' });
  }, true);

  // ---------- 시작 ----------
  function init() {
    var header = $('.container > header');
    if (!header) return;
    root = h('section', { id: 'cards-view', 'aria-label': '카드뉴스' });
    header.insertAdjacentElement('afterend', root);
    histRoot = h('section', { id: 'hist-view', 'aria-label': '지난 기사' });
    root.insertAdjacentElement('afterend', histRoot);
    colRoot = h('section', { id: 'col-view', 'aria-label': '영업방향 칼럼' });
    histRoot.insertAdjacentElement('afterend', colRoot);
    libRoot = h('section', { id: 'lib-view', 'aria-label': '자료실 약관 찾기' });
    archRoot = h('section', { id: 'arch-view', 'aria-label': '아침열기 보관함' });
    colRoot.insertAdjacentElement('afterend', archRoot);
    archRoot.insertAdjacentElement('afterend', libRoot);
    bgRoot = h('section', { id: 'bg-view', 'aria-label': '자료실' });
    libRoot.insertAdjacentElement('afterend', bgRoot);
    window.AchimApp = { setView: setView };
    buildTabs();
    var first = { '#news': 'news', '#cards': 'cards', '#hist': 'hist', '#col': 'arch', '#arch': 'arch', '#lib': 'lib', '#bg': 'bg' }[location.hash] || null;
    if (!first) { try { first = localStorage.getItem(KEY_VIEW); } catch (e) {} }
    if (first === 'col') first = 'arch';   // 예전 칼럼 탭을 보던 폰
    if (first === 'arch' && !document.querySelector('.app-tabs [data-v="arch"]')) first = 'cards';
    if (first === 'lib' && !document.querySelector('.app-tabs [data-v="lib"]')) first = 'cards';
    // 코드를 넣은 사람·앱 아이콘으로 연 사람은 카드부터, 처음 온 RC는 기사부터(코드 화면에 막히지 않게)
    if (!first) first = (getCode() || document.documentElement.classList.contains('standalone')) ? 'cards' : 'news';
    setView(first);
    showPushBar();
    countOpen();
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init); else init();
})();
