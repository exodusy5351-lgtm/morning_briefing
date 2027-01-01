/* ===================== 자료실 탭 (예전 '배경자료', 2027-01-01 승현님이 이름 바꿈) =====================
 * 아침열기 소재의 '배경자료'(신약·급여처럼 풀어서 봐야 하는 내용)를 날짜별로 쌓아 보여 준다.
 * 목록: data/background/index.json (items 맨 위가 최신). 자세한 페이지: background/*.html (같은 사이트 안).
 * 회사 망에선 바깥 링크가 안 열리므로, 핵심 요약·쉬운 풀이는 이 칸 안에서 바로 읽히게 한다.
 * 누구나 보는 공개 자료(공개 기사 요약)만 넣는다.
 * app.js가 아래쪽 탭('자료실')을 누르면 window.AchimBackground.open(자리) 를 부른다.
 * 오늘 기사 화면 맨 위에는 최근 3일 안 자료가 있으면 '오늘의 자료' 띠를 띄운다.
 * 맨 위 '승현님만' 칸: 승현님 코드로 연 폰에만 담보 공부 카드(준법 확인 전)를 보여 준다. 그림은 비공개 보관함 owner/library/ 에서 받는다.
 */
(function () {
  'use strict';
  var LIST = 'data/background/index.json';
  var WEEK = ['일', '월', '화', '수', '목', '금', '토'];
  var st = { items: null, loading: null, root: null };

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
  function today() { return new Date(Date.now() + 9 * 3600 * 1000).toISOString().slice(0, 10); }   // 한국 날짜
  function daysAgo(d) {
    var a = Date.parse(today() + 'T00:00:00Z'), b = Date.parse(d + 'T00:00:00Z');
    return isNaN(b) ? 999 : Math.round((a - b) / 86400000);
  }
  function dayLabel(d) {
    var p = d.split('-'), dt = new Date(+p[0], +p[1] - 1, +p[2]);
    return (+p[1]) + '월 ' + (+p[2]) + '일 (' + WEEK[dt.getDay()] + ')';
  }
  // 같은 사이트 안 페이지만 연다(바깥 주소·이상한 경로는 무시)
  function safePage(p) { return typeof p === 'string' && /^background\/[\w\-.가-힣]+\.html$/.test(p) ? p : ''; }
  function safeLink(u) { return typeof u === 'string' && /^https:\/\/[^\s"'<>]+$/.test(u) ? u : ''; }

  function load() {
    if (st.loading) return st.loading;
    st.loading = fetch(LIST, { cache: 'no-cache' }).then(function (r) { if (!r.ok) throw r.status; return r.json(); })
      .then(function (j) {
        st.items = ((j && j.items) || []).filter(function (x) { return x && x.date && x.title; })
          .sort(function (a, b) { return a.date < b.date ? 1 : a.date > b.date ? -1 : 0; });
        return st.items;
      })
      .catch(function () { st.loading = null; throw new Error('load'); });
    return st.loading;
  }

  // ---------- 자세히 보기(앱 안에서 페이지 열기) ----------
  var viewer = null;
  function openPage(item) {
    var page = safePage(item.page);
    if (!page) return;
    closePage();
    var frame = h('iframe', { src: page, title: item.title, loading: 'eager' });
    viewer = h('div', { class: 'bg-viewer', role: 'dialog', 'aria-label': item.title }, [
      h('div', { class: 'bg-viewer-bar' }, [
        h('button', { type: 'button', class: 'bg-back', text: '‹ 자료실', onclick: function () { history.back(); } }),
        h('span', { class: 'bg-viewer-t', text: item.title })
      ]),
      frame
    ]);
    document.body.appendChild(viewer);
    document.body.classList.add('bg-viewer-on');
    try { history.pushState({ bgViewer: 1 }, ''); } catch (e) {}
  }
  function closePage() {
    if (!viewer) return;
    viewer.remove(); viewer = null;
    document.body.classList.remove('bg-viewer-on');
  }
  window.addEventListener('popstate', closePage);

  // ---------- 한 건 그리기 ----------
  function itemCard(it, open) {
    var body = [];
    if (it.points && it.points.length) {
      body.push(h('div', { class: 'bg-sub', text: '핵심 요약' }));
      body.push(h('ul', { class: 'bg-points' }, it.points.map(function (p) { return h('li', { text: p }); })));
    }
    if (it.talk) body.push(h('div', { class: 'bg-talk' }, [h('b', { text: '💬 한 줄 화법' }), h('p', { text: it.talk })]));
    if (it.terms && it.terms.length) {
      body.push(h('div', { class: 'bg-sub', text: '쉬운 풀이' }));
      body.push(h('dl', { class: 'bg-terms' }, [].concat.apply([], it.terms.map(function (t) {
        return [h('dt', { text: t[0] }), h('dd', { text: t[1] })];
      }))));
    }
    var acts = [];
    if (safePage(it.page)) acts.push(h('button', { type: 'button', class: 'bg-btn', text: '자료 전체 보기 ›', onclick: function () { openPage(it); } }));
    var link = safeLink(it.link);
    if (link) acts.push(h('a', { class: 'bg-out', href: link, target: '_blank', rel: 'noopener noreferrer', text: '바깥 웹페이지로 열기' }));
    if (acts.length) body.push(h('div', { class: 'bg-acts' }, acts));
    if (link && safePage(it.page)) body.push(h('p', { class: 'bg-note', text: '회사 망에선 바깥 웹페이지가 안 열릴 수 있어요. 위 요약과 ‘자료 전체 보기’는 이 앱 안에서 열립니다.' }));
    if (it.source) body.push(h('p', { class: 'bg-note', text: '출처: ' + it.source }));

    var tags = (it.tags || []).map(function (t) { return h('span', { class: 'bg-tag', text: t }); });
    var head = h('summary', {}, [
      h('span', { class: 'bg-date', text: dayLabel(it.date) + (it.date === today() ? ' · 오늘' : '') }),
      h('span', { class: 'bg-title', text: it.title }),
      it.line ? h('span', { class: 'bg-peek', text: it.line }) : null,
      tags.length ? h('span', { class: 'bg-tags' }, tags) : null,
      h('span', { class: 'bg-more', 'aria-hidden': 'true' })
    ]);
    var d = h('details', { class: 'bg-item' }, [head, h('div', { class: 'bg-body' }, body)]);
    if (open) d.setAttribute('open', '');
    return d;
  }

  // ---------- 승현님만 칸(담보 공부 카드, 준법 확인 전) ----------
  // 2027-01-01 화면 개선: 날짜 칩 → 담보 칩(전체·비통치·간폐신·근골격계) → 담보별 2칸 격자(기준·사례 표시) → 누르면 크게 보기(좌우 넘기기).
  // 그림은 화면에 보일 때만 받는다(휴대폰 데이터 아끼기). 잠금·공개 범위는 그대로(승현님 코드로만).
  var API = 'https://achim-cards.exodusy5351.workers.dev', apiReady = null, ownBox = null;
  var own = { days: [], date: '', group: '전체', dayCache: {}, imgCache: {} };
  function ls(k) { try { return localStorage.getItem(k) || ''; } catch (e) { return ''; } }
  function isOwner() { return ls('achim_role') === 'owner' && !!ls('achim_card_code'); }
  function whenApi() {
    if (!apiReady) apiReady = fetch('card_api.json', { cache: 'no-store' })
      .then(function (r) { return r.ok ? r.json() : null; })
      .then(function (j) { if (j && /^https:\/\/achim-cards\.[a-z0-9-]+\.workers\.dev$/.test(j.url || '')) API = j.url; })
      .catch(function () {});
    return apiReady;
  }
  function ownGet(path) {
    return whenApi().then(function () { return fetch(API + '/api/owner/library' + path, { headers: { 'X-Card-Code': ls('achim_card_code') } }); })
      .then(function (r) { if (!r.ok) throw r.status; return r; });
  }
  function safeDate(d) { return /^\d{4}-\d{2}-\d{2}$/.test(d || '') ? d : ''; }
  function safeFile(f) { return /^[0-9A-Za-z_-]{1,40}\.png$/.test(f || '') ? f : ''; }
  function shortDay(d) { var p = d.split('-'), dt = new Date(+p[0], +p[1] - 1, +p[2]); return (+p[1]) + '/' + (+p[2]) + ' (' + WEEK[dt.getDay()] + ')'; }

  // 카드 꼬리표 → 담보 이름 / 종류(기준·사례)
  function groupOf(tag) {
    var g = String(tag || '').replace(/\s*·.*$/, '').replace(/\s*사례\s*$/, '').trim();
    return g && g !== '북부영업단' ? g : '담보 공부';
  }
  function kindOf(tag, title) { return /사례/.test(String(tag || '') + ' ' + String(title || '')) ? '사례' : '기준'; }
  function caption(title, g) {
    var t = String(title || '').trim();
    if (t.indexOf(g) === 0) t = t.slice(g.length).replace(/^[\s·]+/, '');
    return t || '기준';
  }
  // 그날 카드 목록(표지 + 나머지). 예전 묶음은 표지에 꼬리표가 없어 다음 장의 담보를 따라간다.
  function dayCards(d) {
    var raw = [d.cover || {}].concat(d.cards || []), out = [];
    raw.forEach(function (c, i) {
      var f = safeFile(c.file);
      if (!f) return;
      var tag = c.tag || '', title = c.card_title || (i === 0 ? '' : c.title);
      if (i === 0 && !tag) { var nx = raw[1] || {}; tag = groupOf(nx.tag); title = tag + ' · 기준'; }
      var g = groupOf(tag);
      out.push({ file: f, date: d.date, group: g, kind: kindOf(tag, title), cap: caption(title, g), title: title || g });
    });
    var seenN = {};
    out.forEach(function (c) { c.no = seenN[c.group] = (seenN[c.group] || 0) + 1; });
    return out;
  }
  var blobCache = {};
  function blobOf(date, file) {
    var k = date + '/' + file;
    if (!blobCache[k]) blobCache[k] = ownGet('/img/' + k).then(function (r) { return r.blob(); })
      .catch(function (e) { delete blobCache[k]; throw e; });
    return blobCache[k];
  }
  function imgUrl(date, file) {
    var k = date + '/' + file;
    if (!own.imgCache[k]) own.imgCache[k] = blobOf(date, file).then(function (b) { return URL.createObjectURL(b); })
      .catch(function (e) { delete own.imgCache[k]; throw e; });
    return own.imgCache[k];
  }

  // ---------- 저장·공유(카드뉴스 탭과 같은 방식) ----------
  function toast(msg) {
    var t = document.getElementById('toast');
    if (!t) return;
    t.textContent = msg; t.classList.add('show');
    clearTimeout(t._bg); t._bg = setTimeout(function () { t.classList.remove('show'); }, 2200);
  }
  function fname(date, c) {
    var n = ('0' + (c.no || 1)).slice(-2);
    return '담보공부_' + date + '_' + String(c.group).replace(/[^\w가-힣]/g, '') + '_' + n + '.png';
  }
  function saveOne(date, c) {
    date = c.date || date;
    blobOf(date, c.file).then(function (b) {
      var a = h('a', { href: URL.createObjectURL(b), download: fname(date, c) });
      document.body.appendChild(a); a.click(); a.remove();
      toast('사진을 저장했어요');
    }).catch(function () { toast('저장하지 못했어요'); });
  }
  function shareCards(date, items) {
    Promise.all(items.map(function (c) {
      return blobOf(c.date || date, c.file).then(function (b) { return new File([b], fname(c.date || date, c), { type: b.type || 'image/png' }); });
    })).then(function (files) {
      var data = { files: files, title: '담보 공부 ' + dayLabel(date) };
      if (navigator.canShare && navigator.canShare(data)) return navigator.share(data).catch(function () {});
      if (files.length === 1) return saveOne(date, items[0]);
      toast('이 휴대폰은 한 번에 여러 장 공유가 안 돼요. 한 장씩 공유해 주세요.');
    }).catch(function () { toast('그림을 준비하지 못했어요'); });
  }
  var seen = ('IntersectionObserver' in window) ? new IntersectionObserver(function (es) {
    es.forEach(function (e) { if (e.isIntersecting) { seen.unobserve(e.target); fill(e.target); } });
  }, { rootMargin: '400px 0px' }) : null;
  function fill(img) {
    var date = img.getAttribute('data-date'), file = img.getAttribute('data-file');
    imgUrl(date, file).then(function (u) { img.src = u; img.parentNode.classList.add('ok'); })
      .catch(function () { img.parentNode.classList.add('bad'); });
  }
  function lazyImg(date, file, alt) {
    var img = h('img', { alt: alt, 'data-date': date, 'data-file': file });
    if (seen) seen.observe(img); else fill(img);
    return img;
  }

  // ---------- 크게 보기(좌우로 넘기기) ----------
  var lb = null;
  function lightbox(date, list, i) {
    closeLb();
    var img = h('img', { alt: '' }), cnt = h('span', { class: 'dl-cnt' }), ttl = h('span', { class: 'dl-t' });
    var prev = h('button', { type: 'button', class: 'dl-nav', text: '‹ 이전', onclick: function () { go(-1); } });
    var next = h('button', { type: 'button', class: 'dl-nav', text: '다음 ›', onclick: function () { go(1); } });
    var stage = h('div', { class: 'dl-stage' }, [img]);
    lb = h('div', { class: 'dl-box', role: 'dialog', 'aria-label': '담보 공부 카드 크게 보기' }, [
      h('div', { class: 'dl-bar' }, [
        h('button', { type: 'button', class: 'dl-x', text: '✕ 닫기', onclick: function () { history.back(); } }), ttl, cnt
      ]),
      stage,
      h('div', { class: 'dl-foot' }, [prev,
        h('button', { type: 'button', class: 'dl-nav dl-act', text: '저장', onclick: function () { saveOne(date, list[i]); } }),
        h('button', { type: 'button', class: 'dl-nav dl-act', text: '공유', onclick: function () { shareCards(date, [list[i]]); } }),
        next])
    ]);
    function show() {
      var c = list[i];
      ttl.textContent = (c.date && c.date !== date ? shortDay(c.date) + ' · ' : '') + c.group + ' · ' + c.cap;
      cnt.textContent = (i + 1) + ' / ' + list.length;
      prev.disabled = i === 0; next.disabled = i === list.length - 1;
      img.removeAttribute('src'); stage.classList.remove('ok'); stage.scrollTop = 0;
      imgUrl(c.date || date, c.file).then(function (u) { if (list[i] === c) { img.src = u; stage.classList.add('ok'); } }).catch(function () {});
      if (list[i + 1]) imgUrl(list[i + 1].date || date, list[i + 1].file).catch(function () {});   // 다음 장 미리 받기
    }
    function go(n) { var j = i + n; if (j < 0 || j >= list.length) return; i = j; show(); }
    var x0 = null, y0 = 0;
    stage.addEventListener('touchstart', function (e) { if (e.touches.length === 1) { x0 = e.touches[0].clientX; y0 = e.touches[0].clientY; } else x0 = null; }, { passive: true });
    stage.addEventListener('touchend', function (e) {
      if (x0 === null) return;
      var dx = e.changedTouches[0].clientX - x0, dy = e.changedTouches[0].clientY - y0; x0 = null;
      if (Math.abs(dx) > 60 && Math.abs(dx) > Math.abs(dy) * 1.5) go(dx < 0 ? 1 : -1);
    });
    lb.addEventListener('keydown', function (e) { if (e.key === 'ArrowRight') go(1); else if (e.key === 'ArrowLeft') go(-1); });
    lb.tabIndex = -1;
    document.body.appendChild(lb);
    document.body.classList.add('bg-viewer-on');
    try { history.pushState({ bgLb: 1 }, ''); } catch (e) {}
    show(); lb.focus();
  }
  function closeLb() {
    if (!lb) return;
    lb.remove(); lb = null;
    if (!viewer) document.body.classList.remove('bg-viewer-on');
  }
  window.addEventListener('popstate', closeLb);

  // 카드뉴스 탭과 같은 넘겨 보기(한 장씩 크게, 좌우로 밀기). 누르면 전체 화면으로 크게 본다.
  function cardDeck(date, list) {
    var pos = 0, track = h('div', { class: 'cv-track' });
    var imgs = list.map(function (c, i) {
      var img = h('img', { alt: c.group + ' · ' + c.cap });
      track.appendChild(h('div', { class: 'cv-slide dk-slide', onclick: function () { lightbox(date, list, i); } }, [
        img, h('span', { class: 'dg-kind k-' + (c.kind === '사례' ? 's' : 'b'), text: c.kind }),
        h('span', { class: 'cv-tap', text: '누르면 크게 보기' })
      ]));
      return img;
    });
    function want(i) {
      var img = imgs[i];
      if (!img || img.getAttribute('data-want')) return;
      img.setAttribute('data-want', '1');
      imgUrl(date, list[i].file).then(function (u) { img.src = u; }).catch(function () { img.removeAttribute('data-want'); img.alt = '그림을 못 불러왔어요'; });
    }
    var dots = h('div', { class: 'cv-dots' }, list.length <= 20 ? list.map(function (_, i) { return h('i', { class: i === 0 ? 'on' : '' }); }) : []);
    var cap = h('div', { class: 'cv-cap' });
    function step() { return track.clientWidth + 10; }
    function sync() {
      var i = Math.max(0, Math.min(list.length - 1, Math.round(track.scrollLeft / (step() || 1))));
      pos = i;
      Array.prototype.forEach.call(dots.children, function (el, k) { el.className = k === i ? 'on' : ''; });
      var c = list[i];
      cap.textContent = (i + 1) + ' / ' + list.length + ' · ' + c.group + ' · ' + c.cap;
      want(i); want(i + 1); want(i - 1);
    }
    var t;
    track.addEventListener('scroll', function () { clearTimeout(t); t = setTimeout(sync, 60); }, { passive: true });
    function go(k, scrollTo) {
      if (k < 0 || k >= list.length) return;
      want(k);
      track.scrollTo({ left: k * step(), behavior: scrollTo ? 'auto' : 'smooth' });
      if (scrollTo) { el.scrollIntoView({ behavior: 'smooth', block: 'start' }); setTimeout(sync, 80); }
    }
    var el = h('div', { class: 'dk' }, [
      h('div', { class: 'cv-viewer' }, [
        track,
        h('button', { class: 'cv-nav prev', type: 'button', 'aria-label': '이전', text: '‹', onclick: function () { go(pos - 1); } }),
        h('button', { class: 'cv-nav next', type: 'button', 'aria-label': '다음', text: '›', onclick: function () { go(pos + 1); } })
      ]),
      dots, cap,
      h('div', { class: 'cv-acts' }, [
        h('button', { class: 'cv-btn', type: 'button', text: '크게 보기', onclick: function () { lightbox(date, list, pos); } }),
        h('button', { class: 'cv-btn ghost', type: 'button', text: '이 장 저장', onclick: function () { saveOne(date, list[pos]); } }),
        h('button', { class: 'cv-btn ghost', type: 'button', text: '이 장 공유', onclick: function () { shareCards(date, [list[pos]]); } }),
        h('button', { class: 'cv-btn orange', type: 'button', text: '전체 ' + list.length + '장 공유', onclick: function () { shareCards(date, list); } })
      ])
    ]);
    want(0); want(1);
    setTimeout(sync, 0);
    return { el: el, go: go };
  }

  // ---------- 승현님만 칸 그리기 (1/1 재개선: 접기·날짜 고르기·카드 찾기) ----------
  function lsSet(k, v) { try { localStorage.setItem(k, v); } catch (e) {} }
  function norm(t) { return String(t || '').toLowerCase().replace(/[\s#·,]+/g, ''); }
  // 줄임말·다른 이름으로 쳐도 찾히게(해시태그를 따로 안 쳐도 됨)
  var ALIAS = {
    '비통치': '비급여 통합 항암치료비 비통 비급여통합항암치료비',
    '간폐신': '간폐신장 간·폐·신장 통합치료비 간폐신장통합치료비',
    '근골격계': '근골격 근골격계치료비',
    '기준': '설명', '사례': '예시'
  };
  function cardText(c) { return norm([c.title, c.group, c.kind, c.cap, ALIAS[c.group] || '', ALIAS[c.kind] || ''].join(' ')); }
  function matchCard(c, q) { return cardText(c).indexOf(q) >= 0; }
  // 해시태그 칩: 담보 이름 + 카드 제목 속 병명(예: 유방암, 투석, 간이식)
  function tagWords() {
    var words = [], seenW = {};
    function add(w) { if (w && !seenW[w]) { seenW[w] = 1; words.push(w); } }
    own.days.forEach(function (x) {
      var d = own.dayCache[x.date];
      if (!d) return;
      dayCards(d).forEach(function (c) { add(c.group); });
    });
    add('사례');
    own.days.forEach(function (x) {
      var d = own.dayCache[x.date];
      if (!d) return;
      dayCards(d).forEach(function (c) {
        var m = String(c.cap).split('·').pop().trim().split(/\s+/)[0] || '';
        if (/^[가-힣]{2,8}$/.test(m) && !/^(기준|실제로는|사례)$/.test(m)) add(m);
      });
    });
    return words.slice(0, 14);
  }
  function drawTags(ui) {
    ui.tags.innerHTML = '';
    var q = norm(own.q);
    tagWords().forEach(function (w) {
      ui.tags.appendChild(h('button', { type: 'button', class: 'dc-tag' + (q && q === norm(w) ? ' on' : ''), text: '#' + w,
        onclick: function () { own.q = q === norm(w) ? '' : w; ui.q.value = own.q; ownSearch(ui); } }));
    });
  }
  function cardGrid(list, onTap) {
    var grid = h('div', { class: 'dg-grid' });
    list.forEach(function (c, i) {
      grid.appendChild(h('button', { type: 'button', class: 'dg-card', onclick: function () { onTap(c, i); } }, [
        h('span', { class: 'dg-thumb' }, [lazyImg(c.date, c.file, c.title), h('span', { class: 'dg-kind k-' + (c.kind === '사례' ? 's' : 'b'), text: c.kind })]),
        h('span', { class: 'dg-cap', text: c.cap })
      ]));
    });
    return grid;
  }
  function ownDraw(ui) {
    var area = ui.area, chips = ui.chips;
    area.innerHTML = ''; chips.innerHTML = '';
    drawTags(ui);
    var date = own.date, d = own.dayCache[date];
    if (!d) return;
    var all = dayCards(d);
    if (!all.length) { area.appendChild(h('p', { class: 'bg-empty', text: '이 날 카드가 없어요.' })); return; }
    var groups = [];
    all.forEach(function (c) { if (groups.indexOf(c.group) < 0) groups.push(c.group); });
    if (own.group !== '전체' && groups.indexOf(own.group) < 0) own.group = '전체';
    if (groups.length > 1) ['전체'].concat(groups).forEach(function (g) {
      var n = g === '전체' ? all.length : all.filter(function (c) { return c.group === g; }).length;
      chips.appendChild(h('button', { type: 'button', class: 'dc-chip' + (own.group === g ? ' on' : ''), 'aria-pressed': own.group === g ? 'true' : 'false',
        onclick: function () { own.group = g; ownDraw(ui); } }, [g + ' ', h('b', { text: String(n) })]));
    });
    var show = own.group === '전체' ? all : all.filter(function (c) { return c.group === own.group; });
    var deck = cardDeck(date, show);
    area.appendChild(deck.el);
    // 이날 카드 목록은 접어 둔다(넘겨 보기로 충분, 펼치면 담보별 격자)
    var body = h('div', { class: 'dg-fold-b' });
    var fold = h('details', { class: 'dg-fold' }, [
      h('summary', {}, [h('b', { text: '이날 카드 ' + show.length + '장 한눈에 보기' }), h('span', { text: '누르면 위에서 그 장으로' })]), body
    ]);
    fold.addEventListener('toggle', function () {
      if (!fold.open || body.firstChild) return;
      groups.forEach(function (g, gi) {
        var list = show.filter(function (c) { return c.group === g; });
        if (!list.length) return;
        var nk = list.filter(function (c) { return c.kind === '기준'; }).length, ns = list.length - nk;
        body.appendChild(h('section', { class: 'dg-group c' + (gi % 4) }, [
          h('div', { class: 'dg-h' }, [h('b', { text: g }), h('span', { text: (nk ? '기준 ' + nk : '') + (nk && ns ? ' · ' : '') + (ns ? '사례 ' + ns : '') })]),
          cardGrid(list, function (c) { deck.go(show.indexOf(c), true); })
        ]));
      });
    });
    area.appendChild(fold);
  }
  function dateButtons(ui) {
    var row = ui.dates; row.innerHTML = '';
    var RECENT = 6, days = own.days;
    days.slice(0, RECENT).forEach(function (x) {
      row.appendChild(h('button', { type: 'button', class: 'dc-date' + (x.date === own.date ? ' on' : ''), 'aria-pressed': x.date === own.date ? 'true' : 'false',
        onclick: function () { ownPick(x.date, ui); } },
        [h('b', { text: x.date === today() ? '오늘' : shortDay(x.date) }), h('span', { text: x.title ? String(x.title).replace(/^담보 공부( 샘플)?\s*·?\s*/, '') || '담보 공부' : '담보 공부' })]));
    });
    if (days.length > RECENT) {
      // 예전 날짜는 달별로 묶은 목록에서 고른다
      var sel = h('select', { class: 'dc-more', 'aria-label': '지난 날짜 고르기' });
      sel.appendChild(h('option', { value: '', text: '지난 날짜 ' + (days.length - RECENT) + '일 ▾' }));
      var groupsByMonth = {};
      days.slice(RECENT).forEach(function (x) {
        var m = x.date.slice(0, 7);
        if (!groupsByMonth[m]) { groupsByMonth[m] = h('optgroup', { label: (+m.slice(0, 4)) + '년 ' + (+m.slice(5, 7)) + '월' }); sel.appendChild(groupsByMonth[m]); }
        groupsByMonth[m].appendChild(h('option', { value: x.date, text: shortDay(x.date) + ' · ' + (x.title || '담보 공부') }));
      });
      if (days.slice(RECENT).some(function (x) { return x.date === own.date; })) sel.value = own.date;
      sel.addEventListener('change', function () { if (sel.value) ownPick(sel.value, ui); });
      row.appendChild(sel);
    }
  }
  function ownPick(date, ui) {
    own.date = date;
    dateButtons(ui);
    if (own.dayCache[date]) return ownDraw(ui);
    ui.chips.innerHTML = ''; ui.area.innerHTML = '';
    ui.area.appendChild(h('p', { class: 'bg-empty', text: '카드를 불러오는 중…' }));
    ownGet('/day/' + date).then(function (r) { return r.json(); }).then(function (d) {
      own.dayCache[date] = d;
      if (own.date === date && !own.q) ownDraw(ui);
    }).catch(function () { ui.area.innerHTML = ''; ui.area.appendChild(h('p', { class: 'bg-note', text: '카드를 못 불러왔어요. 잠시 뒤 다시 열어 주세요.' })); });
  }
  // 카드 찾기: 올라온 모든 날(최근 90일)의 카드 제목·담보에서 찾는다
  function loadAllDays() {
    if (own.allP) return own.allP;
    var list = own.days.slice(0, 90).map(function (x) { return x.date; }), i = 0;
    function next() {
      var batch = list.slice(i, i + 6); i += 6;
      if (!batch.length) return Promise.resolve();
      return Promise.all(batch.map(function (dt) {
        if (own.dayCache[dt]) return null;
        return ownGet('/day/' + dt).then(function (r) { return r.json(); }).then(function (d) { own.dayCache[dt] = d; }).catch(function () {});
      })).then(next);
    }
    own.allP = next();
    return own.allP;
  }
  function ownSearch(ui) {
    var q = norm(own.q);
    ui.box.classList.toggle('searching', !!q);
    if (!q) { ownDraw(ui); return; }
    ui.chips.innerHTML = ''; ui.area.innerHTML = '';
    ui.area.appendChild(h('p', { class: 'bg-empty', text: '찾는 중…' }));
    loadAllDays().then(function () {
      if (norm(own.q) !== q) return;
      ui.area.innerHTML = '';
      drawTags(ui);
      var hits = [];
      own.days.forEach(function (x) { var d = own.dayCache[x.date]; if (d) dayCards(d).forEach(function (c) { if (matchCard(c, q)) hits.push(c); }); });
      ui.area.appendChild(h('div', { class: 'dg-hit-h' }, [h('b', { text: '‘' + own.q.trim().replace(/^#/, '') + '’ 카드 ' + hits.length + '장' }),
        h('button', { type: 'button', class: 'dg-clear', text: '지우기', onclick: function () { own.q = ''; ui.q.value = ''; ownSearch(ui); drawTags(ui); } })]));
      if (!hits.length) { ui.area.appendChild(h('p', { class: 'bg-empty', text: '맞는 카드가 없어요. 담보 이름이나 병명으로 찾아 보세요.' })); return; }
      var byDate = [];
      hits.forEach(function (c) { var last = byDate[byDate.length - 1]; if (!last || last.date !== c.date) byDate.push(last = { date: c.date, list: [] }); last.list.push(c); });
      byDate.forEach(function (b) {
        ui.area.appendChild(h('div', { class: 'dg-h dg-day' }, [h('b', { text: dayLabel(b.date) }), h('span', { text: b.list.length + '장' })]));
        ui.area.appendChild(cardGrid(b.list, function (c) { lightbox(c.date, hits, hits.indexOf(c)); }));
      });
    });
  }
  function ownerSection() {
    if (!isOwner()) return null;
    if (ownBox) return ownBox;
    var ui = {
      dates: h('div', { class: 'dc-row dc-dates' }), chips: h('div', { class: 'dc-row' }), area: h('div', { class: 'dg-area' }),
      q: h('input', { type: 'search', class: 'dc-q', placeholder: '카드 찾기 (예: 비통치, 갑상선, 투석)', enterkeyhint: 'search', 'aria-label': '담보 공부 카드 찾기' }),
      tags: h('div', { class: 'dc-row dc-tags' })
    };
    var t;
    ui.q.addEventListener('input', function () { clearTimeout(t); t = setTimeout(function () { own.q = ui.q.value; ownSearch(ui); }, 250); });
    var cnt = h('span', { class: 'bg-own-n' });
    var body = h('div', { class: 'bg-own-b' }, [ui.q, ui.tags, ui.dates, ui.chips, ui.area,
      h('p', { class: 'bg-note', text: '카드를 누르면 크게 보고 좌우로 넘길 수 있어요. 준법 확인 전 판매자 교육용 초안이에요. 저장·공유할 때 받는 사람을 꼭 확인해 주세요.' })]);
    ownBox = h('details', { class: 'bg-own' }, [
      h('summary', { class: 'bg-own-h' }, [
        h('div', {}, [h('b', { text: '🔒 승현님만 · 담보 공부' }), cnt]),
        h('span', { class: 'bg-own-badge', text: '준법 확인 전' })
      ]),
      body
    ]);
    ui.box = ownBox;
    if (ls('bg_own_fold') !== '1') ownBox.setAttribute('open', '');
    ownBox.addEventListener('toggle', function () { lsSet('bg_own_fold', ownBox.open ? '0' : '1'); });
    ui.area.appendChild(h('p', { class: 'bg-empty', text: '불러오는 중…' }));
    ownGet('/index').then(function (r) { return r.json(); }).then(function (j) {
      ui.area.innerHTML = '';
      own.days = ((j && j.days) || []).filter(function (x) { return safeDate(x.date); })
        .sort(function (a, b) { return a.date < b.date ? 1 : -1; });
      if (!own.days.length) { ui.area.appendChild(h('p', { class: 'bg-empty', text: '아직 올라온 담보 공부 카드가 없어요.' })); return; }
      cnt.textContent = '올라온 날 ' + own.days.length + '일 · 최근 ' + shortDay(own.days[0].date);
      ownPick(own.days[0].date, ui);
    }).catch(function () { ownBox = null; ui.area.innerHTML = ''; ui.area.appendChild(h('p', { class: 'bg-note', text: '승현님만 칸을 못 불러왔어요. 잠시 뒤 다시 열어 주세요.' })); });
    return ownBox;
  }

  // ---------- 풀이 자료: 찾기 + 이번 달은 펼치고 지난 달은 달별로 접기 ----------
  function matchItem(it, q) {
    return norm([it.title, it.line, (it.tags || []).join(' '), (it.points || []).join(' '), it.talk].join(' ')).indexOf(q) >= 0;
  }
  function itemList(wrap, q) {
    wrap.innerHTML = '';
    var items = q ? st.items.filter(function (it) { return matchItem(it, q); }) : st.items;
    if (!items.length) { wrap.appendChild(h('p', { class: 'bg-empty', text: q ? '맞는 자료가 없어요.' : '아직 올라온 자료가 없어요.' })); return; }
    if (q) { items.forEach(function (it) { wrap.appendChild(itemCard(it, false)); }); return; }
    var months = [];
    items.forEach(function (it) { var m = it.date.slice(0, 7), last = months[months.length - 1]; if (!last || last.m !== m) months.push(last = { m: m, list: [] }); last.list.push(it); });
    months.forEach(function (mo, mi) {
      var label = (+mo.m.slice(0, 4)) + '년 ' + (+mo.m.slice(5, 7)) + '월';
      var inner = h('div', { class: 'bg-mo-b' });
      mo.list.forEach(function (it) { inner.appendChild(itemCard(it, false)); });
      var d = h('details', { class: 'bg-mo' }, [h('summary', {}, [h('b', { text: label }), h('span', { text: mo.list.length + '건' })]), inner]);
      if (mi === 0) d.setAttribute('open', '');
      wrap.appendChild(d);
    });
  }
  function render() {
    var root = st.root;
    root.innerHTML = '';
    var mine = ownerSection();
    var listWrap = h('div', { id: 'bg-list' });
    var jump = h('div', { class: 'bg-jump' }, [
      mine ? h('button', { type: 'button', text: '🔒 담보 공부', onclick: function () { mine.setAttribute('open', ''); mine.scrollIntoView({ behavior: 'smooth', block: 'start' }); } }) : null,
      h('button', { type: 'button', text: '🗂 풀이 자료 ' + st.items.length, onclick: function () { sec.scrollIntoView({ behavior: 'smooth', block: 'start' }); } })
    ]);
    root.appendChild(h('div', { class: 'bg-head' }, [
      h('h2', { text: '📚 자료실' }),
      h('p', { text: '아침열기 내용을 쉽게 풀어 둔 자료를 모아 둬요.' })
    ]));
    root.appendChild(jump);
    if (mine) root.appendChild(mine);
    var sec = h('div', { class: 'bg-sec' }, [h('b', { text: '🗂 풀이 자료' }), h('span', { text: st.items.length + '건 · 최신순' })]);
    root.appendChild(sec);
    if (st.items.length > 3) {
      var iq = h('input', { type: 'search', class: 'dc-q', placeholder: '풀이 자료 찾기 (예: 신약, 급여, 실손)', 'aria-label': '풀이 자료 찾기' }), it2;
      iq.addEventListener('input', function () { clearTimeout(it2); it2 = setTimeout(function () { itemList(listWrap, norm(iq.value)); }, 200); });
      root.appendChild(iq);
    }
    root.appendChild(listWrap);
    itemList(listWrap, '');
  }

  function open(root) {
    st.root = root;
    if (st.items) return render();
    root.innerHTML = '';
    root.appendChild(h('p', { class: 'bg-empty', text: '불러오는 중…' }));
    load().then(render).catch(function () {
      root.innerHTML = '';
      root.appendChild(h('p', { class: 'bg-empty', text: '자료를 못 불러왔어요. 잠시 뒤 다시 열어 주세요.' }));
    });
  }

  // ---------- 오늘 기사 화면 위 띠 ----------
  function banner() {
    var spot = document.querySelector('.container > .top3') || document.querySelector('.container > .tabs-container');
    if (!spot || document.querySelector('.bg-banner')) return;
    load().then(function (items) {
      var it = items[0];
      if (!it || daysAgo(it.date) > 2 || document.querySelector('.bg-banner')) return;
      var label = it.date === today() ? '오늘의 자료' : '최근 자료 · ' + dayLabel(it.date);
      var b = h('button', { type: 'button', class: 'bg-banner', onclick: function () {
        if (window.AchimApp && window.AchimApp.setView) window.AchimApp.setView('bg'); else location.hash = '#bg';
      } }, [
        h('span', { class: 'bg-banner-ico', text: '📚', 'aria-hidden': 'true' }),
        h('span', { class: 'bg-banner-body' }, [
          h('span', { class: 'bg-banner-k', text: label }),
          h('span', { class: 'bg-banner-t', text: it.title }),
          it.line ? h('span', { class: 'bg-banner-l', text: it.line }) : null
        ]),
        h('span', { class: 'bg-banner-go', text: '›', 'aria-hidden': 'true' })
      ]);
      spot.insertAdjacentElement('beforebegin', b);
    }).catch(function () {});
  }

  window.AchimBackground = { open: open, load: load };
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', banner); else banner();
})();
