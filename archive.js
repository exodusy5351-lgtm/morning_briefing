/* ===================== 아침열기 칼럼 탭 (승현님 코드로만, 2027-01-01 '보관함'에서 이름 바꿈) =====================
 * 2026-12-24 승현님: "칼럼 대신 내 아침열기 내용을 카드뉴스로 쌓아두는 형태로, 과거 썼던 것도 카드뉴스로 바꿔서".
 * 아침열기 '영업방향'을 날짜별 카드(표지 + ①②③… 한 장씩, 번호가 없으면 한 장)로 보여 준다.
 * 카드 글은 공개 사이트·리포에 없다. 비공개 보관함(Worker)의 owner/archive/all.json에서 승현님 코드로만 받아 온다.
 * 매일 아침열기 카드를 만들 때(morning_cards.py → achim_archive.py) 그날 글이 맨 앞에 더해진다.
 * 그림 파일 없이 글을 카드 모양으로 그린다(가볍고, 글자 검색이 된다).
 * app.js가 아래쪽 탭('아침열기 칼럼')을 누르면 window.AchimArchive.open(자리) 를 부른다.
 */
(function () {
  'use strict';
  var API = 'https://achim-cards.exodusy5351.workers.dev';
  var KEY_CODE = 'achim_card_code', KEY_ROLE = 'achim_role';
  // 주제 9개(예전 칼럼 탭과 같은 이름). 제목·소제목·★줄에 나오거나 본문에 두 번 이상 나오면 그 주제.
  var THEMES = [
    ['암', /암|비통치|비특치/g],
    ['뇌·심장', /뇌|심장|순환|순통치|중환자실/g],
    ['수술비', /수술비/g],
    ['간병·치매', /간병|치매|레켐비/g],
    ['실손 대체', /실손/g],
    ['절판·제도', /절판|가이드라인|보험료\s*인상|예정이율|U\/W|인수\s*기준/g],
    ['만성질환', /간폐신|간·폐·신장|투석|만성|고혈압|당뇨|근골격/g],
    ['리모델링', /리모델링|새로고침|종전환|대체계약/g],
    ['운전자·생활', /운전자|급배수|배상책임|가정생활/g]
  ];
  // 담보 이름 바로 찾기(누르면 그 말로 검색)
  var BENEFITS = [
    ['비통치', /비통치|비급여\s*암\s*통합|비급여\s*치료비/],
    ['종수술비', /종\s*수술비|1~5종|1-5종/],
    ['5대수술비', /5대\s*수술비|5대\s*기관|비관혈/],
    ['간폐신장', /간폐신|간·폐·신/],
    ['비특치', /비특치/],
    ['유사암', /유사암/],
    ['순통치', /순통치|순환계\s*통합/],
    ['운전자', /운전자|변호사\s*선임/],
    ['레켐비', /레켐비|표적\s*치매/],
    ['간병인지원', /간병인\s*지원/],
    ['온통보장', /온통보장|근골격/],
    ['회복지원금', /회복지원금/],
    ['마이핏', /마이핏/],
    ['어카운트', /어카운트/],
    ['중환자실', /중환자실/],
    ['새로고침', /새로고침|당당/],
    ['급배수', /급배수/],
    ['실손대체', /실손\s*대체/]
  ];
  var PAGE = 40;
  var st = { root: null, data: null, theme: '', q: '', cur: null, shown: PAGE, apiReady: null, scrollY: 0 };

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
  var MOCK = window.ACHIM_ARCH_MOCK || null;   // 미리보기용 자료
  function call(path) {
    if (MOCK) return Promise.resolve(MOCK);
    return whenApi().then(function () { return fetch(API + path, { headers: { 'X-Card-Code': ls(KEY_CODE) } }); }).then(function (r) {
      if (!r.ok) throw { status: r.status };
      return r.json();
    });
  }
  function norm(s) { return String(s || '').toLowerCase().replace(/\s+/g, ''); }
  function ymd(d) { var p = String(d || '').split('-'); return p.length === 3 ? p[0].slice(2) + '.' + (+p[1]) + '.' + (+p[2]) : ''; }
  function heads(e) { return [e.title, e.tag].concat((e.steps || []).map(function (s) { return s.head; })).join(' '); }
  function textOf(e) {
    if (e._t) return e._t;
    var parts = [heads(e)].concat(e.intro || [], e.closing || []);
    (e.steps || []).forEach(function (s) { parts = parts.concat(s.notes || [], s.points || []); });
    e._t = parts.join(' ');
    return e._t;
  }
  function themesOf(e) {
    if (e._th) return e._th;
    var hd = heads(e), all = textOf(e);
    e._th = THEMES.filter(function (t) {
      t[1].lastIndex = 0;
      if (new RegExp(t[1].source).test(hd)) return true;
      return (all.match(t[1]) || []).length >= 2;
    }).map(function (t) { return t[0]; });
    return e._th;
  }
  function benefitsOf(e) {
    if (!e._bn) e._bn = BENEFITS.filter(function (b) { return b[1].test(textOf(e)); }).map(function (b) { return b[0]; });
    return e._bn;
  }
  function matches(e) {
    if (st.theme && themesOf(e).indexOf(st.theme) < 0) return false;
    if (!st.q) return true;
    var b = BENEFITS.filter(function (x) { return x[0] === st.q; })[0];
    if (b) return b[1].test(textOf(e));
    return norm(textOf(e)).indexOf(norm(st.q)) >= 0;
  }

  // 글자 안전하게 + 숫자·금액 굵게 + 찾는 말 표시
  var NUM = /(약\s*)?\d[\d,.]*(?:\s*(?:억|천만|천|만))*(?:\s*(?:원|개월|일|%|년|명|개|세|회))?/g;
  function rich(text) {
    var frag = document.createDocumentFragment();
    var s = String(text || ''), q = st.q, qb = BENEFITS.filter(function (x) { return x[0] === q; })[0];
    var marks = [];
    if (q) {
      var re = qb ? new RegExp(qb[1].source, 'g') : new RegExp(q.replace(/[.*+?^${}()|[\]\\]/g, '\\$&').replace(/\s+/g, '\\s*'), 'gi');
      var m;
      while ((m = re.exec(s)) && m[0]) marks.push([m.index, m.index + m[0].length, 'mark']);
    }
    NUM.lastIndex = 0;
    var n;
    while ((n = NUM.exec(s))) {
      var g = n[0];
      if (!g || (g.replace(/\s/g, '').length < 2 && !/[원월일%년]/.test(g)) || s.charAt(n.index + g.length) === '/' || s.charAt(n.index - 1) === '/') continue;
      if (!marks.some(function (k) { return n.index < k[1] && n.index + g.length > k[0]; })) marks.push([n.index, n.index + g.length, 'b']);
    }
    marks.sort(function (a, b) { return a[0] - b[0]; });
    var i = 0;
    marks.forEach(function (k) {
      if (k[0] < i) return;
      frag.appendChild(document.createTextNode(s.slice(i, k[0])));
      frag.appendChild(h(k[2], { text: s.slice(k[0], k[1]) }));
      i = k[1];
    });
    frag.appendChild(document.createTextNode(s.slice(i)));
    return frag;
  }
  function p(cls, text) { var el = h('div', { class: cls }); el.appendChild(rich(text)); return el; }

  // ---------- 화면 ----------
  function msg(text) {
    st.root.innerHTML = '';
    st.root.appendChild(h('div', { class: 'cv-box cv-empty' }, [h('p', { text: text })]));
  }
  function load() {
    if (!MOCK && (ls(KEY_ROLE) !== 'owner' || !ls(KEY_CODE))) return msg('아침열기 칼럼은 승현님 코드로만 열려요. 카드뉴스 탭에서 코드를 넣어 주세요.');
    msg('아침열기 칼럼을 불러오는 중…');
    call('/api/owner/archive').then(function (d) {
      st.data = d || { days: [] };
      if (!(st.data.days || []).length) return msg('아침열기 칼럼이 아직 비어 있어요. 지난 아침열기를 넣고 나면 여기에 날짜순으로 쌓여요.');
      st.cur ? detail(st.cur) : list();
    }).catch(function (e) {
      if (e && (e.status === 401 || e.status === 403)) return msg('코드가 바뀌었어요. 카드뉴스 탭에서 새 코드를 넣어 주세요.');
      msg('아침열기 칼럼을 불러오지 못했어요. 인터넷 연결을 확인해 주세요.');
    });
  }

  function list() {
    st.cur = null;
    var days = st.data.days || [];
    var shown = days.filter(matches);
    st.root.innerHTML = '';
    var box = h('div', { class: 'arc-box' });
    var first = days[days.length - 1], last = days[0];
    box.appendChild(h('div', { class: 'col-head' }, [h('h2', { text: '신단장의 아침열기 칼럼' }),
      h('span', { text: days.length + '일 · ' + ymd(first && first.date) + ' ~ ' + ymd(last && last.date) })]));
    var q = h('input', { class: 'col-q', type: 'search', placeholder: '담보·말로 찾기 (예: 비통치, 유사암, 레켐비)', 'aria-label': '아침열기 칼럼 찾기', value: st.q });
    var timer;
    q.addEventListener('input', function () { clearTimeout(timer); timer = setTimeout(function () { st.q = q.value.trim(); st.shown = PAGE; list(); var nq = st.root.querySelector('.col-q'); if (nq) { nq.focus(); nq.setSelectionRange(nq.value.length, nq.value.length); } }, 250); });
    box.appendChild(q);
    // 주제 9개
    var chips = h('div', { class: 'col-chips', role: 'group', 'aria-label': '주제' });
    [['', '전체']].concat(THEMES.map(function (t) { return [t[0], t[0]]; })).forEach(function (t) {
      var n = days.filter(function (e) { return !t[0] || themesOf(e).indexOf(t[0]) >= 0; }).length;
      chips.appendChild(h('button', { type: 'button', class: st.theme === t[0] ? 'on' : '', 'aria-pressed': st.theme === t[0] ? 'true' : 'false',
        onclick: function () { st.theme = st.theme === t[0] ? '' : t[0]; st.shown = PAGE; list(); } }, [t[1], h('small', { text: ' ' + n })]));
    });
    box.appendChild(chips);
    // 담보 바로 찾기(많이 나온 순)
    var counts = BENEFITS.map(function (b) { return [b[0], days.filter(function (e) { return benefitsOf(e).indexOf(b[0]) >= 0; }).length]; })
      .filter(function (x) { return x[1] > 0; }).sort(function (a, b) { return b[1] - a[1]; });
    if (counts.length) {
      var bc = h('div', { class: 'arc-bens' }, [h('span', { class: 'arc-lab', text: '담보로 찾기' })]);
      counts.slice(0, 14).forEach(function (x) {
        bc.appendChild(h('button', { type: 'button', class: st.q === x[0] ? 'on' : '',
          onclick: function () { st.q = st.q === x[0] ? '' : x[0]; st.shown = PAGE; list(); } }, [x[0], h('small', { text: ' ' + x[1] })]));
      });
      box.appendChild(bc);
    }
    box.appendChild(h('p', { class: 'arc-count', text: (st.theme || st.q) ? ('찾은 날 ' + shown.length + '일') : '최근 날짜부터' }));
    if (!shown.length) box.appendChild(h('p', { class: 'col-none', text: '맞는 날이 없어요. 다른 말로 찾아 보세요.' }));
    var month = '';
    shown.slice(0, st.shown).forEach(function (e) {
      var mk = e.date.slice(0, 7);
      if (mk !== month) {
        month = mk;
        box.appendChild(h('div', { class: 'arc-month', text: mk.slice(0, 4) + '년 ' + (+mk.slice(5, 7)) + '월' }));
      }
      var n = (e.steps || []).length;
      var it = h('button', { type: 'button', class: 'col-item arc-item', onclick: function () { st.scrollY = window.scrollY; detail(e); } }, [
        h('span', { class: 'col-date', text: e.label + (e.channel && e.channel !== '전속' ? ' · ' + e.channel : '') + ' · 카드 ' + (n > 1 ? (n + 1) + '장' : '1장') }),
        p('arc-it-t', e.title),
        e.tag ? p('arc-it-s', '★ ' + e.tag) : null,
        themesOf(e).length ? h('span', { text: themesOf(e).map(function (t) { return '#' + t; }).join(' ') }) : null
      ]);
      box.appendChild(it);
    });
    if (shown.length > st.shown) {
      box.appendChild(h('button', { type: 'button', class: 'cv-btn arc-more', text: '더 보기 (' + (shown.length - st.shown) + '일 남음)',
        onclick: function () { var y = window.scrollY; st.shown += PAGE; list(); window.scrollTo(0, y); } }));
    }
    st.root.appendChild(box);
  }

  function card(kids, cls) { return h('article', { class: 'arc-card' + (cls ? ' ' + cls : '') }, kids); }
  function cardTop(meta, pill, title) {
    var t = h('div', { class: 'arc-top' }, [h('div', { class: 'arc-meta' }, [h('span', { text: meta }), h('i', { text: pill })])]);
    t.appendChild(p('arc-title', title));
    return t;
  }
  function easyBox(terms) {
    if (!terms || !terms.length) return null;
    return h('div', { class: 'arc-easy' }, [h('div', { class: 'arc-el', text: '💡 쉬운 풀이' })].concat(terms.map(function (t) {
      return h('div', { class: 'arc-er' }, [h('b', { text: t[0] }), ' ' + t[1]]);
    })));
  }

  function detail(e) {
    st.cur = e;
    var days = (st.data.days || []).filter(matches), idx = days.indexOf(e);
    st.root.innerHTML = '';
    var box = h('div', { class: 'arc-art' });
    box.appendChild(h('button', { type: 'button', class: 'cv-link arc-back', text: '‹ 아침열기 칼럼 목록', onclick: function () { list(); window.scrollTo(0, st.scrollY || 0); } }));
    var steps = e.steps || [], many = steps.length > 1;
    var tags = themesOf(e);
    // 표지
    var cov = [cardTop(e.label + ' · 아침열기' + (e.channel && e.channel !== '전속' ? ' · ' + e.channel : ''), '신단장의 아침열기', e.title)];
    var body = h('div', { class: 'arc-body' });
    if (e.tag) { var s = h('div', { class: 'arc-star' }, [h('b', { text: '★' })]); s.appendChild(rich(e.tag)); body.appendChild(s); }
    (e.intro || []).forEach(function (t) { body.appendChild(p('arc-note', t)); });
    if (many) {
      body.appendChild(h('div', { class: 'arc-sec', text: '오늘 카드 ' + steps.length + '장' }));
      steps.forEach(function (x) { var r = h('div', { class: 'arc-crow' }, [h('span', { class: 'arc-no', text: x.no })]); r.appendChild(rich(x.head)); body.appendChild(r); });
    }
    if (tags.length) body.appendChild(h('div', { class: 'col-themes arc-tags' }, tags.map(function (t) {
      return h('button', { type: 'button', text: '# ' + t, onclick: function () { st.theme = t; st.q = ''; st.shown = PAGE; list(); window.scrollTo(0, 0); } });
    })));
    if (many) { cov.push(body); box.appendChild(card(cov, 'arc-cover')); }
    // 번호별 카드(번호가 없으면 표지 아래 한 장)
    steps.forEach(function (x, i) {
      var b = many ? h('div', { class: 'arc-body' }) : body;
      (x.notes || []).forEach(function (t) { b.appendChild(p('arc-note', t)); });
      (x.points || []).forEach(function (t) { b.appendChild(p('arc-pt', t)); });
      if (!many && (e.quotes || []).length) {
        b.appendChild(h('div', { class: 'arc-sec', text: '고객께는 이렇게' }));
        e.quotes.forEach(function (q) { b.appendChild(p('arc-q', '“' + q + '”')); });
      }
      var ez = easyBox(x.terms);
      if (ez) b.appendChild(ez);
      if (i === steps.length - 1 && (e.closing || []).length) b.appendChild(p('arc-close', e.closing.join(' ')));
      if (many) box.appendChild(card([cardTop('아침열기 ' + (i + 1) + ' / ' + steps.length, x.no + ' 신단장의 아침열기', x.head), b]));
      else { cov.push(b); box.appendChild(card(cov, 'arc-cover')); }
    });
    // 앞뒤 날
    var nav = h('div', { class: 'arc-nav' });
    var newer = idx > 0 ? days[idx - 1] : null, older = idx >= 0 && idx < days.length - 1 ? days[idx + 1] : null;
    nav.appendChild(older ? h('button', { type: 'button', class: 'cv-btn', text: '‹ ' + older.label, onclick: function () { detail(older); window.scrollTo(0, 0); } }) : h('span'));
    nav.appendChild(newer ? h('button', { type: 'button', class: 'cv-btn', text: newer.label + ' ›', onclick: function () { detail(newer); window.scrollTo(0, 0); } }) : h('span'));
    box.appendChild(nav);
    box.appendChild(h('p', { class: 'arc-foot', text: '아침열기 원문에서 영업방향 문장만 그대로 옮겼어요(마감·시상·주간 가이드 문장은 뺐어요). 영업단 내부 교육용이에요.' }));
    st.root.appendChild(box);
  }

  window.AchimArchive = {
    open: function (root) {
      st.root = root;
      if (st.data && (st.data.days || []).length) { st.cur ? detail(st.cur) : list(); return; }
      load();
    },
    _test: { themesOf: themesOf, benefitsOf: benefitsOf }
  };
})();
