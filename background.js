/* ===================== 배경자료 탭 =====================
 * 아침열기 소재의 '배경자료'(신약·급여처럼 풀어서 봐야 하는 내용)를 날짜별로 쌓아 보여 준다.
 * 목록: data/background/index.json (items 맨 위가 최신). 자세한 페이지: background/*.html (같은 사이트 안).
 * 회사 망에선 바깥 링크가 안 열리므로, 핵심 요약·쉬운 풀이는 이 칸 안에서 바로 읽히게 한다.
 * 누구나 보는 공개 자료(공개 기사 요약)만 넣는다.
 * app.js가 아래쪽 탭('배경자료')을 누르면 window.AchimBackground.open(자리) 를 부른다.
 * 오늘 기사 화면 맨 위에는 최근 3일 안 자료가 있으면 '오늘의 배경자료' 띠를 띄운다.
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
        h('button', { type: 'button', class: 'bg-back', text: '‹ 배경자료', onclick: function () { history.back(); } }),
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
    if (it.line) body.push(h('p', { class: 'bg-line', text: it.line }));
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
      tags.length ? h('span', { class: 'bg-tags' }, tags) : null
    ]);
    var d = h('details', { class: 'bg-item' }, [head, h('div', { class: 'bg-body' }, body)]);
    if (open) d.setAttribute('open', '');
    return d;
  }

  function render() {
    var root = st.root;
    root.innerHTML = '';
    root.appendChild(h('div', { class: 'bg-head' }, [
      h('h2', { text: '📚 오늘의 배경자료' }),
      h('p', { text: '아침열기에 나온 내용을 풀어 본 자료예요. 날짜별로 쌓입니다.' })
    ]));
    if (!st.items.length) { root.appendChild(h('p', { class: 'bg-empty', text: '아직 올라온 배경자료가 없어요.' })); return; }
    st.items.forEach(function (it, i) { root.appendChild(itemCard(it, i === 0)); });
  }

  function open(root) {
    st.root = root;
    if (st.items) return render();
    root.innerHTML = '';
    root.appendChild(h('p', { class: 'bg-empty', text: '불러오는 중…' }));
    load().then(render).catch(function () {
      root.innerHTML = '';
      root.appendChild(h('p', { class: 'bg-empty', text: '배경자료를 못 불러왔어요. 잠시 뒤 다시 열어 주세요.' }));
    });
  }

  // ---------- 오늘 기사 화면 위 띠 ----------
  function banner() {
    var spot = document.querySelector('.container > .top3') || document.querySelector('.container > .tabs-container');
    if (!spot || document.querySelector('.bg-banner')) return;
    load().then(function (items) {
      var it = items[0];
      if (!it || daysAgo(it.date) > 2 || document.querySelector('.bg-banner')) return;
      var label = it.date === today() ? '오늘의 배경자료' : '최근 배경자료 · ' + dayLabel(it.date);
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
