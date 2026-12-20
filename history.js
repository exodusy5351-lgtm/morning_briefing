/* ===================== 지난 기사 탭 =====================
 * 매일 사이트에 올랐던 기사·청원·유튜브를 data/history/YYYY-MM.json 에서 읽어 날짜별로 보여 준다.
 * 날짜(달)·분야·검색어로 찾고, 누르면 원문을 연다. 누구나 보는 공개 자료(사이트에 이미 나온 것)만 있다.
 * app.js가 아래쪽 탭('지난 기사')을 누르면 window.AchimHistory.open(자리) 를 부른다.
 */
(function () {
  'use strict';
  var BASE = 'data/history/';
  var PAGE_DAYS = 14;            // 한 번에 보여 줄 날 수 ('더 보기'로 이어서)
  var GROUP_SHORT = {            // 분야 칩 이름(짧게)
    reality: '질병·치료비', policy: '제도·정책', caregiving: '간병·돌봄', market: '상품·시장',
    fss_official: '금감원', motivation: '동기부여', assembly_petition: '국회청원', youtube: '유튜브', etc: '기타'
  };
  var WEEK = ['일', '월', '화', '수', '목', '금', '토'];
  var st = { root: null, ready: false, months: [], groups: [], days: {}, loaded: 0, failed: false,
             g: '전체', m: '', q: '', shown: PAGE_DAYS };
  var listEl, countEl, chipsEl, chipKeys = '', qTimer;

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
  function getJson(path) {
    return fetch(BASE + path, { cache: 'no-cache' }).then(function (r) { if (!r.ok) throw r.status; return r.json(); });
  }
  function dayLabel(d) {
    var p = d.split('-'), dt = new Date(+p[0], +p[1] - 1, +p[2]);
    return (+p[1]) + '월 ' + (+p[2]) + '일 (' + WEEK[dt.getDay()] + ')';
  }
  function norm(s) { return (s || '').toLowerCase().replace(/\s+/g, ''); }

  // 검색어가 들어간 부분만 <mark>로 (글자는 모두 textContent로 넣어 안전하게)
  function marked(text, q) {
    var frag = document.createDocumentFragment();
    if (!q) { frag.appendChild(document.createTextNode(text)); return frag; }
    var low = text.toLowerCase(), ql = q.toLowerCase(), i = 0, j;
    while ((j = low.indexOf(ql, i)) >= 0) {
      if (j > i) frag.appendChild(document.createTextNode(text.slice(i, j)));
      frag.appendChild(h('mark', { text: text.slice(j, j + q.length) }));
      i = j + q.length;
    }
    if (i < text.length) frag.appendChild(document.createTextNode(text.slice(i)));
    return frag;
  }

  // ---------- 데이터 ----------
  function load() {
    getJson('index.json').then(function (ix) {
      st.months = (ix && ix.months) || [];
      st.groups = (ix && ix.groups) || [];
      if (!st.months.length) { st.loaded = -1; return render(); }
      // 최신 달부터 차례로 받아 오며 화면을 늘린다
      var chain = Promise.resolve();
      st.months.forEach(function (mo) {
        chain = chain.then(function () {
          return getJson(mo.m + '.json').then(function (doc) {
            Object.keys(doc || {}).forEach(function (d) { st.days[d] = doc[d]; });
          }).catch(function () { st.failed = true; }).then(function () { st.loaded++; render(); });
        });
      });
    }).catch(function () {
      st.root.innerHTML = '';
      st.root.appendChild(h('div', { class: 'cv-box cv-empty', text: '지난 기사를 불러오지 못했어요. 인터넷 연결을 확인해 주세요.' }));
      st.ready = false;
    });
  }

  function rowHit(r) {
    if (st.g !== '전체' && r.g !== st.g) return false;
    if (!st.q) return true;
    var q = norm(st.q);
    return norm(r.t).indexOf(q) >= 0 || norm(r.x).indexOf(q) >= 0 || norm(r.s).indexOf(q) >= 0 || norm(r.l).indexOf(q) >= 0;
  }

  // 조건에 맞는 날별 목록. 같은 기사(링크)가 여러 날 올랐으면(청원 등) 가장 최근 날에만 보인다.
  function matches() {
    var seen = {}, out = [], total = 0;
    Object.keys(st.days).sort().reverse().forEach(function (d) {
      if (st.m && d.slice(0, 7) !== st.m) return;
      var rows = [];
      (st.days[d] || []).forEach(function (r) {
        if (!r || !r.u || seen[r.u]) return;
        seen[r.u] = 1;
        if (rowHit(r)) rows.push(r);
      });
      if (rows.length) { out.push({ d: d, rows: rows }); total += rows.length; }
    });
    return { days: out, total: total };
  }

  // ---------- 화면 ----------
  function build() {
    st.root.innerHTML = '';
    var search = h('input', { class: 'cv-search', type: 'search', placeholder: '제목·내용으로 찾기 (예: 간병, 실손, 레켐비)', 'aria-label': '지난 기사 찾기', value: st.q });
    search.addEventListener('input', function () {
      clearTimeout(qTimer);
      qTimer = setTimeout(function () { st.q = search.value.trim(); st.shown = PAGE_DAYS; drawList(); }, 180);
    });
    var monthSel = h('select', { class: 'hs-month', 'aria-label': '달 고르기' });
    monthSel.appendChild(h('option', { value: '', text: '전체 기간' }));
    st.months.forEach(function (mo) {
      var p = mo.m.split('-');
      monthSel.appendChild(h('option', { value: mo.m, text: p[0] + '년 ' + (+p[1]) + '월 (' + mo.count + '건)' }));
    });
    monthSel.value = st.m;
    monthSel.addEventListener('change', function () { st.m = monthSel.value; st.shown = PAGE_DAYS; drawList(); });

    chipsEl = h('div', { class: 'cv-chips', role: 'tablist' });
    countEl = h('span', { class: 'hs-count' });
    listEl = h('div', { class: 'hs-list' });
    st.root.appendChild(h('div', { class: 'cv-box hs-box' }, [
      h('div', { class: 'cv-h' }, [h('h2', { text: '지난 기사' }), countEl]),
      trendChips(search),
      h('div', { class: 'hs-tools' }, [search, monthSel]),
      chipsEl,
      listEl
    ]));
  }

  // 최근 30일 많이 나온 말 (오늘 기사 화면에 숨겨 둔 #trend-radar에서 읽음). 누르면 그 말로 찾기
  function trendChips(search) {
    var src = document.getElementById('trend-radar');
    if (!src) return null;
    var words = [];
    src.querySelectorAll('li').forEach(function (li) {
      var w = '';
      li.childNodes.forEach(function (n) { if (n.nodeType === 3) w += n.textContent; });
      var em = li.querySelector('em');
      if (w.trim()) words.push({ w: w.trim(), n: em ? em.textContent : '' });
    });
    if (!words.length) return null;
    var row = h('div', { class: 'hs-trend' }, [h('span', { class: 'hs-trend-t', text: '최근 30일 많이 나온 말' })]);
    words.forEach(function (x) {
      row.appendChild(h('button', { type: 'button', class: 'cv-chip', text: x.w + (x.n ? ' ' + x.n : ''),
        onclick: function () { search.value = x.w; st.q = x.w; st.shown = PAGE_DAYS; drawList(); } }));
    });
    return row;
  }

  // 분야 칩: 불러온 기사에 있는 분야만 (달을 더 받아 오면 늘어날 수 있어 매번 확인)
  function drawChips() {
    var present = {};
    Object.keys(st.days).forEach(function (d) { (st.days[d] || []).forEach(function (r) { present[r.g] = 1; }); });
    var keys = st.groups.map(function (g) { return g[0]; }).concat(['etc']).filter(function (k) { return present[k]; });
    if (keys.join() === chipKeys) return;
    chipKeys = keys.join();
    chipsEl.innerHTML = '';
    ['전체'].concat(keys).forEach(function (k) {
      chipsEl.appendChild(h('button', { type: 'button', class: 'cv-chip' + (k === st.g ? ' on' : ''), text: k === '전체' ? '전체' : (GROUP_SHORT[k] || k),
        onclick: function (e) {
          st.g = k; st.shown = PAGE_DAYS;
          chipsEl.querySelectorAll('.cv-chip').forEach(function (c) { c.classList.toggle('on', c === e.currentTarget); });
          drawList();
        } }));
    });
  }

  function rowEl(r) {
    var meta = [r.s, r.p].filter(Boolean).join(' · ');
    var kids = [
      h('span', { class: 'hs-tags' }, [
        h('span', { class: 'hs-tag hs-' + r.g, text: GROUP_SHORT[r.g] || r.l || '기사' }),
        r.k ? h('span', { class: 'hs-tag hs-core', text: '⭐ 주력 담보' }) : null
      ]),
      h('span', { class: 'hs-title' }, [marked(r.t, st.q)]),
      r.x ? h('span', { class: 'hs-sum' }, [marked(r.x, st.q)]) : null,
      h('span', { class: 'hs-meta', text: meta })
    ];
    return h('a', { class: 'hs-row', href: r.u, target: '_blank', rel: 'noopener noreferrer' }, kids);
  }

  function drawList() {
    if (!listEl) return;
    var res = matches();
    var allIn = st.loaded >= st.months.length;
    countEl.textContent = (st.q || st.g !== '전체' || st.m ? '찾은 기사 ' : '') + res.total.toLocaleString() + '건' + (allIn ? '' : ' · 불러오는 중…');
    listEl.innerHTML = '';
    if (!res.days.length) {
      listEl.appendChild(h('div', { class: 'cv-empty', text: allIn ? (st.q ? '"' + st.q + '"(이)가 들어간 지난 기사가 없어요.' : '맞는 기사가 없어요.') : '불러오는 중…' }));
      return;
    }
    res.days.slice(0, st.shown).forEach(function (day) {
      listEl.appendChild(h('div', { class: 'hs-day' }, [
        h('div', { class: 'hs-dh' }, [h('b', { text: dayLabel(day.d) }), h('span', { text: day.rows.length + '건' })])
      ].concat(day.rows.map(rowEl))));
    });
    if (res.days.length > st.shown) {
      listEl.appendChild(h('button', { type: 'button', class: 'cv-btn ghost hs-more', text: '이전 날짜 더 보기 (' + (res.days.length - st.shown) + '일 남음)',
        onclick: function () { st.shown += PAGE_DAYS; drawList(); } }));
    }
    if (allIn && st.failed) listEl.appendChild(h('div', { class: 'cv-empty', text: '일부 달은 불러오지 못했어요. 잠시 뒤 다시 열어 주세요.' }));
  }

  var built = false;
  function render() {
    if (st.loaded === -1) {
      st.root.innerHTML = '';
      st.root.appendChild(h('div', { class: 'cv-box cv-empty', text: '아직 쌓인 지난 기사가 없어요. 내일 아침부터 하루씩 쌓여요.' }));
      return;
    }
    if (!built) { build(); built = true; chipKeys = ''; }
    drawChips();
    drawList();
  }

  window.AchimHistory = {
    open: function (root) {
      st.root = root;
      if (st.ready) return;
      st.ready = true; built = false; st.loaded = 0; st.failed = false; st.days = {};
      root.innerHTML = '<div class="cv-box cv-empty">지난 기사를 불러오는 중…</div>';
      load();
    }
  };
})();
