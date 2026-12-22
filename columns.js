/* ===================== 칼럼 탭 (승현님 코드로만) =====================
 * 아침열기 '영업방향'을 주제별 칼럼으로 다시 쓴 글과 근거 기사를 보여 준다.
 * 칼럼 글은 공개 사이트·리포에 없다. 비공개 보관함(Worker)의 owner/columns/에서 승현님 코드로만 받아 온다.
 * 매일 아침열기 영업방향을 모아 두었다가, 매주 토요일 아침(weekly_columns.yml → column_auto.py) 같은 주제 칼럼 뒤에 '주간 업데이트'로 붙인다.
 * 이미 쓴 칼럼 본문은 그대로 두고 덧붙이기만 한다.
 * app.js가 아래쪽 탭('칼럼')을 누르면 window.AchimColumns.open(자리) 를 부른다.
 */
(function () {
  'use strict';
  var API = 'https://achim-cards.exodusy5351.workers.dev';
  var KEY_CODE = 'achim_card_code', KEY_ROLE = 'achim_role';
  // 테마 필터(승현님 12/22): 칼럼 하나가 테마 여러 개에 들어갈 수 있다. 새 칼럼은 제목·태그 낱말로 테마를 고른다.
  var THEMES = [
    ['암', ['bitongchi', 'recovery', 'yusaam'], /암|비통치|비특치/],
    ['뇌·심장', ['suntong', 'icu'], /뇌|심장|순환|순통치|중환자실/],
    ['수술비', ['5dae', 'jongsurg'], /수술비/],
    ['간병·치매', ['gangbyeong', 'lecanemab'], /간병|치매|레켐비/],
    ['실손 대체', ['silson', 'account', 'bitongchi', 'jongsurg', '5dae', 'yusaam', 'lecanemab'], /실손/],
    ['절판·제도', ['guideline', 'premium', 'uw'], /절판|가이드라인|보험료 인상|예정이율|U\/W/],
    ['만성질환', ['ganpye', 'ontong'], /간폐신|간·폐·신장|투석|만성|고혈압|당뇨|근골격/],
    ['리모델링', ['dangdang', 'myfit', 'ontong', 'gangbyeong'], /리모델링|새로고침|종전환|대체계약/],
    ['운전자·생활', ['driver', 'geupbaesu'], /운전자|급배수|배상책임|가정생활/]
  ];
  function themesOf(c) {
    var txt = [c.title || ''].concat(c.tags || []).join(' ');
    return THEMES.filter(function (t) { return t[1].indexOf(c.id) >= 0 || (THEMES.every(function (u) { return u[1].indexOf(c.id) < 0; }) && t[2].test(txt)); })
      .map(function (t) { return t[0]; });
  }
  var NEW_DAYS = 9;   // 토요일 주간 업데이트가 다음 주 내내 '새 내용'으로 보이게
  var st = { root: null, data: null, theme: '', q: '', cur: null, apiReady: null, scrollY: 0 };

  function h(tag, attrs, kids) {
    var el = document.createElement(tag);
    Object.keys(attrs || {}).forEach(function (k) {
      if (k === 'text') el.textContent = attrs[k];
      else if (k.slice(0, 2) === 'on') el.addEventListener(k.slice(2), attrs[k]);
      else el.setAttribute(k, attrs[k]);
    });
    (kids || []).forEach(function (c) { if (c) el.appendChild(typeof c === 'string' ? document.createTextNode(c) : c); });
    return el;
  }
  function ls(k) { try { return localStorage.getItem(k) || ''; } catch (e) { return ''; } }
  function whenApi() {
    if (!st.apiReady) st.apiReady = fetch('card_api.json', { cache: 'no-store' })
      .then(function (r) { return r.ok ? r.json() : null; })
      .then(function (j) { if (j && /^https:\/\/achim-cards\.[a-z0-9-]+\.workers\.dev$/.test(j.url || '')) API = j.url; })
      .catch(function () {});
    return st.apiReady;
  }
  var MOCK = window.ACHIM_COL_MOCK || null;   // 미리보기용 가짜 자료
  function call(path, init) {
    if (MOCK) return Promise.resolve(MOCK);
    init = init || {};
    init.headers = Object.assign({ 'X-Card-Code': ls(KEY_CODE) }, init.headers || {});
    return whenApi().then(function () { return fetch(API + path, init); }).then(function (r) {
      if (!r.ok) throw { status: r.status };
      return r.json();
    });
  }
  function md(d) { var p = String(d || '').split('-'); return p.length === 3 ? p[0].slice(2) + '.' + (+p[1]) + '.' + (+p[2]) : ''; }
  function kstToday() { return new Date(Date.now() + 9 * 3600 * 1000).toISOString().slice(0, 10); }
  function daysAgo(n) { return new Date(Date.now() + 9 * 3600 * 1000 - n * 86400000).toISOString().slice(0, 10); }
  function lastDate(c) { return (c.dates || []).slice().sort().pop() || ''; }
  function firstDate(c) { return (c.dates || []).slice().sort()[0] || ''; }
  function newest(c) {
    var lim = daysAgo(NEW_DAYS);
    return (c.sections || []).filter(function (s) { return s.added && (s.from_dates || []).some(function (d) { return d >= lim; }); });
  }
  function secDate(s) { return (s.from_dates || []).slice().sort().pop() || ''; }
  // 최신 내용이 위로: 섹션을 쓴 날짜(가장 최근) 기준 내림차순, 같은 날은 원래 순서
  function sortedSections(c) {
    return (c.sections || []).map(function (s, i) { return { s: s, i: i }; }).sort(function (a, b) {
      if (!!a.s.past !== !!b.s.past) return a.s.past ? 1 : -1;   // '지난 흐름'은 늘 맨 아래
      var da = secDate(a.s), db = secDate(b.s);
      return da === db ? a.i - b.i : (da < db ? 1 : -1);
    }).map(function (x) { return x.s; });
  }
  // '제목 — 부제' → [제목, 부제]
  function splitTitle(t) {
    var m = String(t || '').split(/\s+[—–-]{1,2}\s+/);
    return m.length > 1 ? [m[0], m.slice(1).join(' — ')] : [String(t || ''), ''];
  }
  // 읽기 좋게: ①② 같은 항목은 줄을 나누고, 긴 문단은 두 문장씩 끊는다(글자는 그대로)
  function paragraphs(body) {
    var out = [];
    String(body || '').split(/\n\s*\n/).forEach(function (p) {
      p = p.trim();
      if (!p) return;
      p = p.replace(/\s*([①②③④⑤⑥⑦⑧⑨])/g, function (m, n, off) { return off ? '\n' + n : n; });
      if (p.length <= 160 || p.indexOf('\n') >= 0) { out.push(p); return; }
      var ss = p.replace(/([다요죠까니][.?!])\s+/g, '$1\u0001').split('\u0001');
      for (var i = 0; i < ss.length; i += 2) out.push(ss.slice(i, i + 2).join(' '));
    });
    return out;
  }
  function safeUrl(u) { return /^https:\/\//.test(u || '') ? u : null; }
  function norm(s) { return (s || '').toLowerCase().replace(/\s+/g, ''); }
  function textOf(c) {
    return [c.title, c.lead].concat((c.sections || []).map(function (s) { return s.heading + ' ' + s.body; }), c.tags || []).join(' ');
  }

  // ---------- 화면 ----------
  function msg(text, kids) {
    st.root.innerHTML = '';
    st.root.appendChild(h('div', { class: 'cv-box cv-empty' }, [h('p', { text: text })].concat(kids || [])));
  }
  function load() {
    if (!MOCK && (ls(KEY_ROLE) !== 'owner' || !ls(KEY_CODE))) return msg('칼럼은 승현님 코드로만 열려요. 카드뉴스 탭에서 코드를 넣어 주세요.');
    msg('칼럼을 불러오는 중…');
    call('/api/owner/columns').then(function (d) {
      st.data = d || { columns: [] };
      if (!(st.data.columns || []).length) return importBox();
      st.cur ? detail(st.cur) : list();
    }).catch(function (e) {
      if (e && (e.status === 401 || e.status === 403)) return msg('코드가 바뀌었어요. 카드뉴스 탭에서 새 코드를 넣어 주세요.');
      msg('칼럼을 불러오지 못했어요. 인터넷 연결을 확인해 주세요.');
    });
  }
  function importBox(note) {
    var err = h('p', { class: 'col-err', text: note || '' });
    var input = h('input', { type: 'file', accept: '.json,application/json', 'aria-label': '칼럼 묶음 파일' });
    input.addEventListener('change', function () {
      var f = input.files && input.files[0];
      if (!f) return;
      err.textContent = '넣는 중…';
      new Promise(function (ok, no) { var r = new FileReader(); r.onload = function () { ok(r.result); }; r.onerror = no; r.readAsText(f, 'utf-8'); }).then(function (t) {
        var j = JSON.parse(t);
        var cols = Array.isArray(j) ? j : j.columns;
        if (!Array.isArray(cols) || !cols.length) throw new Error('empty');
        return call('/api/owner/columns/import', { method: 'POST', headers: { 'Content-Type': 'text/plain' }, body: JSON.stringify({ columns: cols }) });
      }).then(function (r) { err.textContent = '칼럼 ' + r.imported + '편을 넣었어요.'; st.cur = null; load(); })
        .catch(function () { err.textContent = '파일을 넣지 못했어요. 칼럼 묶음 파일(.json)이 맞는지 확인해 주세요.'; });
    });
    st.root.innerHTML = '';
    st.root.appendChild(h('div', { class: 'cv-box col-import' }, [
      h('h2', { text: '칼럼 묶음 넣기' }),
      h('p', { text: '받아 두신 칼럼 묶음 파일(칼럼_묶음.json)을 고르면 칼럼이 보관함에 들어가요. 처음 한 번만 하면 되고, 그다음부터는 매주 토요일 아침에 그 주 아침열기가 주제별 “주간 업데이트”로 붙어요.' }),
      h('label', { class: 'cv-btn col-file' }, ['파일 고르기', input]), err,
      (st.data && (st.data.columns || []).length) ? h('button', { type: 'button', class: 'cv-link', text: '‹ 칼럼 목록으로', onclick: list }) : null
    ]));
  }
  function list() {
    st.cur = null;
    var cols = (st.data.columns || []).slice().sort(function (a, b) { return lastDate(b) < lastDate(a) ? -1 : lastDate(b) > lastDate(a) ? 1 : 0; });
    var q = norm(st.q);
    var shown = cols.filter(function (c) { return (!st.theme || themesOf(c).indexOf(st.theme) >= 0) && (!q || norm(textOf(c)).indexOf(q) >= 0); });
    st.root.innerHTML = '';
    var head = h('div', { class: 'col-head' }, [h('h2', { text: '영업방향 칼럼' }), h('span', { text: cols.length + '편 · 승현님 전용' })]);
    var chips = h('div', { class: 'col-chips', role: 'group', 'aria-label': '테마로 거르기' });
    [['', '전체', cols.length]].concat(THEMES.map(function (t) {
      return [t[0], t[0], cols.filter(function (c) { return themesOf(c).indexOf(t[0]) >= 0; }).length];
    })).forEach(function (t) {
      if (t[0] && !t[2]) return;
      chips.appendChild(h('button', { type: 'button', class: st.theme === t[0] ? 'on' : '', 'aria-pressed': st.theme === t[0] ? 'true' : 'false',
        onclick: function () { st.theme = st.theme === t[0] ? '' : t[0]; list(); } }, [t[1], h('small', { text: ' ' + t[2] })]));
    });
    var search = h('input', { type: 'search', class: 'col-q', placeholder: '담보·주제로 찾기', 'aria-label': '칼럼 찾기', value: st.q });
    var timer;
    search.addEventListener('input', function () { clearTimeout(timer); timer = setTimeout(function () { st.q = search.value; list(); var s = st.root.querySelector('.col-q'); if (s) { s.focus(); s.setSelectionRange(s.value.length, s.value.length); } }, 250); });
    var ul = h('div', { class: 'col-list' });
    shown.forEach(function (c) {
      var nw = newest(c).length;
      var tt = splitTitle(c.title);
      ul.appendChild(h('button', { type: 'button', class: 'col-item' + (nw ? ' new' : ''), onclick: function () { st.scrollY = window.scrollY; detail(c.id); } }, [
        h('em', { class: 'col-date', text: (nw ? '새 내용 · ' : '') + md(lastDate(c)) + ' 업데이트' }),
        h('b', { text: tt[0] }),
        tt[1] ? h('i', { text: tt[1] }) : null,
        h('span', { text: '쓰신 날 ' + (c.dates || []).length + '번 · 근거 ' + (c.refs || []).length + '건 · ' + md(firstDate(c)) + '부터' })
      ]));
    });
    if (!shown.length) ul.appendChild(h('p', { class: 'col-none', text: '찾는 칼럼이 없어요.' }));
    st.root.appendChild(h('div', { class: 'cv-box col-box' }, [head, chips, search, ul, inboxBox(),
      h('button', { type: 'button', class: 'cv-link', text: '칼럼 묶음 파일 다시 넣기', onclick: function () { importBox(); } })]));
  }
  function inboxBox() {
    var ib = (st.data.inbox || []).slice().reverse();
    if (!ib.length) return null;
    var d = h('details', { class: 'col-inbox' }, [h('summary', { text: '주제를 못 정한 아침열기 ' + ib.length + '건' })]);
    ib.slice(0, 20).forEach(function (x) {
      d.appendChild(h('div', { class: 'col-ib' }, [h('b', { text: md(x.date) + ' ' + (x.head || '') }), h('p', { text: String(x.text || '').slice(0, 400) })]));
    });
    return d;
  }
  function copyText(c) {
    var t = [c.title, '', c.lead, ''].concat((c.sections || []).map(function (s) { return '■ ' + s.heading + '\n' + s.body + '\n'; }));
    if (c.script && c.script.text) t.push('고객 화법: ' + c.script.text);
    return t.join('\n');
  }
  function detail(id) {
    var c = (st.data.columns || []).find(function (x) { return x.id === id; });
    if (!c) return list();
    st.cur = id;
    st.root.innerHTML = '';
    var art = h('article', { class: 'cv-box col-art' });
    art.appendChild(h('button', { type: 'button', class: 'cv-link col-back', text: '‹ 칼럼 목록', onclick: function () { list(); window.scrollTo(0, st.scrollY || 0); } }));
    var th = h('div', { class: 'col-themes' });
    themesOf(c).forEach(function (t) {
      th.appendChild(h('button', { type: 'button', text: '# ' + t, onclick: function () { st.theme = t; list(); window.scrollTo(0, 0); } }));
    });
    art.appendChild(th);
    var chips = h('div', { class: 'col-tags' }, [h('span', { text: c.channel || '전속' })]);
    (c.tags || []).forEach(function (t) { chips.appendChild(h('span', { text: t })); });
    if (c.period) chips.appendChild(h('span', { class: 'g', text: c.period }));
    art.appendChild(chips);
    var tt = splitTitle(c.title);
    art.appendChild(h('p', { class: 'col-upd', text: '최근 업데이트 ' + md(lastDate(c)) + ' · ' + md(firstDate(c)) + '부터 ' + (c.dates || []).length + '번 쓰심' }));
    art.appendChild(h('h2', { text: tt[0] }));
    if (tt[1]) art.appendChild(h('p', { class: 'col-sub', text: tt[1] }));
    if (c.lead) art.appendChild(h('p', { class: 'col-lead', text: c.lead }));
    // 최신 내용이 위, 과거에 쓴 내용은 아래로
    sortedSections(c).forEach(function (s) {
      var ds = (s.from_dates || []).slice().sort();
      if (s.past) {   // 지난 흐름: 접어 두고, 한 줄씩 보여 줌
        var det = h('details', { class: 'col-past' }, [h('summary', { text: (s.heading || '지난 흐름') + (ds.length ? ' · ' + md(ds[0]) + '~' + md(ds[ds.length - 1]) : '') })]);
        String(s.body || '').split(/\n+/).forEach(function (l) { if (l.trim()) det.appendChild(h('p', { text: l.trim() })); });
        art.appendChild(det);
        return;
      }
      var when = ds.length ? md(ds[ds.length - 1]) + (ds.length > 1 ? ' 외 ' + (ds.length - 1) + '일' : '') : '';
      var sec = h('section', { class: 'col-sec' + (s.added ? ' added' : '') }, [
        h('div', { class: 'col-when' }, [h('span', { text: when }), s.added ? h('b', { text: '덧붙임' }) : null]),
        h('h3', { text: s.heading || '' })
      ]);
      paragraphs(s.body).forEach(function (p) { sec.appendChild(h('p', { text: p })); });
      art.appendChild(sec);
    });
    if (c.script && c.script.text) art.appendChild(h('div', { class: 'col-quote' }, [h('b', { text: '고객 화법 (' + md(c.script.from_date) + ')' }), c.script.text]));
    var refs = h('div', { class: 'col-refs' }, [h('h4', { text: '근거 기사·보도자료' })]);
    (c.refs || []).forEach(function (r) {
      var u = safeUrl(r.url);
      refs.appendChild(h(u ? 'a' : 'div', u ? { class: 'col-ref', href: u, target: '_blank', rel: 'noopener' } : { class: 'col-ref' }, [
        h('small', { text: (r.source || '') + ' · ' + (r.date || '') }), h('strong', { text: r.title || '' }), h('span', { text: r.supports || '' })
      ]));
    });
    if (!(c.refs || []).length) refs.appendChild(h('p', { class: 'col-none', text: '붙인 근거가 아직 없어요.' }));
    art.appendChild(refs);
    var cand = (c.ref_candidates || []).filter(function (r) { return safeUrl(r.url); });
    if (cand.length) {
      var cd = h('div', { class: 'col-refs cand' }, [h('h4', { text: '자동으로 찾은 근거 후보 (내용 확인 전)' })]);
      cand.slice(-6).reverse().forEach(function (r) {
        cd.appendChild(h('a', { class: 'col-ref', href: r.url, target: '_blank', rel: 'noopener' }, [h('small', { text: (r.source || '') + ' · ' + (r.date || '') }), h('strong', { text: r.title || '' })]));
      });
      art.appendChild(cd);
    }
    if ((c.checks || []).length) {
      var ck = h('details', { class: 'col-more' }, [h('summary', { text: '확인할 점 ' + c.checks.length + '개' })]);
      var ul = h('ul');
      c.checks.forEach(function (k) { ul.appendChild(h('li', {}, [h('b', { text: (k.type || '') + ' · ' }), k.text || ''])); });
      ck.appendChild(ul); art.appendChild(ck);
    }
    if ((c.private_bits || []).length) {
      var pv = h('details', { class: 'col-more' }, [h('summary', { text: 'RC에게 열 때 가릴 부분' })]);
      var ul2 = h('ul');
      c.private_bits.forEach(function (k) { ul2.appendChild(h('li', { text: k })); });
      pv.appendChild(ul2); art.appendChild(pv);
    }
    art.appendChild(h('p', { class: 'col-dates', text: '이 주제를 쓰신 날: ' + (c.dates || []).slice().sort().map(md).join(' · ') }));
    art.appendChild(h('button', { type: 'button', class: 'cv-btn col-copy', text: '칼럼 글 복사', onclick: function () {
      var b = this;
      navigator.clipboard.writeText(copyText(c)).then(function () { b.textContent = '복사했어요'; }, function () { b.textContent = '복사가 안 돼요'; });
    } }));
    st.root.appendChild(art);
    window.scrollTo(0, 0);
  }

  window.AchimColumns = {
    open: function (root) {
      st.root = root;
      if (!root.dataset.ready || !st.data) { root.dataset.ready = '1'; load(); }
    },
    _test: { newest: newest, lastDate: lastDate, textOf: textOf, kstToday: kstToday }
  };
})();
