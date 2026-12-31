/* ===================== 약관 찾기 (승현님 코드로만, 2027-01-01 '자료실'에서 이름 바꿈) =====================
 * 약관 하나(지금은 삼성화재 건강보험 THE FIT 파트너 2610.1)를 표로 정리한 것을 찾아본다. AI 없이 표로만 찾는다.
 * - 수술로 찾기: 1~8종(코드·수술명)·1~5종 수술분류표 → 몇 종인지 + 그 종의 수술비 담보 지급표
 * - 담보로 찾기: 특약마다 지급사유·지급금액·한도·감액·보장개시·지급제한 원문과 약관 쪽
 * 약관 표는 공개 사이트·리포에 없다. 비공개 보관함(Worker) owner/yakgwan/ 에서 승현님 코드로만 받아 온다.
 * 처음 한 번 '약관 표 파일'(약관자료_*.json)을 넣으면 그다음부터 바로 열린다.
 * app.js가 아래쪽 탭('약관 찾기')을 누르면 window.AchimYakgwan.open(자리) 를 부른다.
 */
(function () {
  'use strict';
  var API = 'https://achim-cards.exodusy5351.workers.dev';
  var KEY_CODE = 'achim_card_code', KEY_ROLE = 'achim_role';
  var CATS = ['전체', '진단', '수술', '간병', '입원·통원', '치료비', '사망·장해', '배상·법률', '제도성', '기타'];
  var SURG = ['전체', '1~8종', '1~5종'];
  var PAGE = 30;
  var st = { root: null, data: null, mode: 'surg', chip: '전체', q: '', shown: PAGE, apiReady: null };

  function ls(k) { try { return localStorage.getItem(k) || ''; } catch (e) { return ''; } }
  function esc(s) { return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) { return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]; }); }
  function norm(s) { return String(s || '').toLowerCase().replace(/\s+/g, ''); }
  function whenApi() {
    if (!st.apiReady) st.apiReady = fetch('card_api.json', { cache: 'no-store' })
      .then(function (r) { return r.ok ? r.json() : null; })
      .then(function (j) { if (j && /^https:\/\/achim-cards\.[a-z0-9-]+\.workers\.dev$/.test(j.url || '')) API = j.url; })
      .catch(function () {});
    return st.apiReady;
  }
  var MOCK = window.ACHIM_YAK_MOCK || null;   // 미리보기용 자료
  function call(path, init) {
    if (MOCK) return Promise.resolve(MOCK);
    init = init || {};
    init.headers = Object.assign({ 'X-Card-Code': ls(KEY_CODE) }, init.headers || {});
    return whenApi().then(function () { return fetch(API + path, init); }).then(function (r) {
      if (!r.ok) throw { status: r.status };
      return r.json();
    });
  }
  function msg(t) { st.root.innerHTML = '<div class="cv-box"><p class="cv-empty">' + esc(t) + '</p></div>'; }

  function load() {
    if (!MOCK && (ls(KEY_ROLE) !== 'owner' || !ls(KEY_CODE))) return msg('약관 찾기는 승현님 코드로만 열려요. 카드뉴스 탭에서 코드를 넣어 주세요.');
    msg('약관 표를 불러오는 중…');
    call('/api/owner/yakgwan').then(function (d) {
      st.data = d || { riders: [] };
      if (!(st.data.riders || []).length) return importBox();
      shell();
    }).catch(function (e) {
      if (e && (e.status === 401 || e.status === 403)) return msg('코드가 바뀌었어요. 카드뉴스 탭에서 새 코드를 넣어 주세요.');
      msg('약관 표를 불러오지 못했어요. 인터넷 연결을 확인해 주세요.');
    });
  }

  function importBox(note) {
    st.root.innerHTML = '<div class="cv-box col-import"><h2>약관 표 넣기</h2>'
      + '<p>받아 두신 약관 표 파일(약관자료_THEFIT2610.json)을 고르면 자료실에 들어가요. 처음 한 번만 하면 되고, 새 파일을 넣으면 통째로 바뀌어요.</p>'
      + '<label class="cv-btn col-file">파일 고르기<input type="file" accept=".json,application/json" aria-label="약관 표 파일"></label>'
      + '<p class="col-err">' + esc(note || '') + '</p></div>';
    var input = st.root.querySelector('input'), err = st.root.querySelector('.col-err');
    input.addEventListener('change', function () {
      var f = input.files && input.files[0];
      if (!f) return;
      err.textContent = '넣는 중…';
      new Promise(function (ok, no) { var r = new FileReader(); r.onload = function () { ok(r.result); }; r.onerror = no; r.readAsText(f, 'utf-8'); }).then(function (t) {
        var j = JSON.parse(t);
        if (!j || !Array.isArray(j.riders) || !j.riders.length) throw new Error('empty');
        return call('/api/owner/yakgwan/import', { method: 'POST', headers: { 'Content-Type': 'text/plain' }, body: JSON.stringify(j) });
      }).then(function (r) { err.textContent = '특약 ' + r.riders + '개를 넣었어요.'; load(); })
        .catch(function () { err.textContent = '파일을 넣지 못했어요. 약관 표 파일(.json)이 맞는지 확인해 주세요.'; });
    });
  }

  function shell() {
    var d = st.data;
    st.root.innerHTML = '<div class="cv-box">'
      + '<div class="cv-h"><h2>자료실 · 약관 찾기</h2><span>AI 없이 표로</span></div>'
      + '<p class="yk-src">' + esc(d.product || '') + ' 약관 · 특약 ' + (d.riders || []).length + '개 · 수술분류표 ' + ((d.s8 || []).length + (d.s5 || []).length) + '행</p>'
      + '<div class="cv-src" role="group" aria-label="찾기 방식"><button type="button" class="cv-chip" data-m="surg">수술로 찾기</button><button type="button" class="cv-chip" data-m="rider">담보로 찾기</button></div>'
      + '<input class="cv-search" type="search" autocomplete="off" aria-label="찾을 말">'
      + '<div class="cv-chips yk-chips" style="display:flex;gap:6px;flex-wrap:wrap;margin-top:10px"></div>'
      + '</div><p class="yk-src yk-count"></p><div class="yk-list"></div>'
      + '<button type="button" class="cv-btn ghost yk-more" hidden>더 보기</button>'
      + '<p class="yk-src">쪽은 약관 PDF 쪽 번호예요(인쇄된 쪽 번호보다 1 큼). 따옴표 안과 표의 금액은 약관 글자 그대로이고, \'요약\'은 자동으로 만든 문장이라 사람이 검수하지 않았어요. 고객 안내에는 원문을 쓰세요. 설계사 참고용이며 실제 지급은 보험사 심사로 정해집니다.</p>';
    var r = st.root;
    r.querySelectorAll('[data-m]').forEach(function (b) { b.addEventListener('click', function () { st.mode = b.dataset.m; st.chip = '전체'; st.shown = PAGE; sync(); }); });
    r.querySelector('.cv-search').addEventListener('input', function (e) { st.q = e.target.value; st.shown = PAGE; render(); });
    r.querySelector('.yk-chips').addEventListener('click', function (e) { var b = e.target.closest('button'); if (!b) return; st.chip = b.dataset.c; st.shown = PAGE; sync(); });
    r.querySelector('.yk-more').addEventListener('click', function () { st.shown += PAGE; render(); });
    sync();
  }
  function sync() {
    var r = st.root;
    r.querySelectorAll('[data-m]').forEach(function (b) { b.classList.toggle('on', b.dataset.m === st.mode); b.setAttribute('aria-pressed', b.dataset.m === st.mode); });
    var s = r.querySelector('.cv-search');
    s.placeholder = st.mode === 'surg' ? '예: 백내장, 추간판, 관상동맥, C080' : '예: 간병, 뇌졸중, 통합치료비';
    r.querySelector('.yk-chips').innerHTML = (st.mode === 'surg' ? SURG : CATS).map(function (c) {
      return '<button type="button" class="cv-chip' + (c === st.chip ? ' on' : '') + '" aria-pressed="' + (c === st.chip) + '" data-c="' + esc(c) + '">' + esc(c) + '</button>';
    }).join('');
    render();
  }

  function riderRows(kind, j) {
    return (st.data.riders || []).filter(function (r) { return r.name.indexOf(kind + ' 수술비') >= 0; }).map(function (r) {
      var rows = (r.tbl || []).filter(function (x) { return (' ' + String(x.s).split('/').pop()).indexOf(' ' + j + '종 수술비') >= 0; });
      var body = rows.length
        ? '<table class="yk-t">' + rows.map(function (x) { return '<tr><td>' + esc(String(x.s).split('/').pop()) + '</td><td>' + esc(x.a) + '</td></tr>'; }).join('') + '</table>'
        : '<div class="yk-q">' + esc(String(r.amt || '').slice(0, 220)) + (String(r.amt || '').length > 220 ? '…' : '') + '</div>';
      return '<div class="yk-lbl">' + esc(r.name) + ' · ' + r.p[0] + '쪽</div>' + body;
    }).join('');
  }
  function surgCard(x, type) {
    var kind = type === '8' ? '1~8종' : '1~5종';
    var head = type === '8'
      ? '<div class="yk-meta">1~8종 수술분류표 · 코드 ' + esc(x.k) + ' · ' + x.p + '쪽</div><h3>' + esc(x.n) + '</h3>'
      : '<div class="yk-meta">1~5종 수술분류표 · ' + esc(x.h) + '항 · ' + x.p + '쪽</div><h3>' + esc(x.n) + '</h3>';
    var j = x.j;
    return '<div class="yk-card">' + head
      + '<div class="yk-big">' + (j == null || j === '' ? '종 칸 없음' : esc(j) + '종') + '</div>'
      + (x.g ? '<div class="yk-meta">' + esc(x.g) + '</div>' : '')
      + (j ? '<details><summary>이 종이면 나오는 ' + kind + ' 수술비 담보</summary>' + riderRows(kind, j) + '</details>'
           : '<div class="yk-warn">약관에서도 이 행의 종 칸이 비어 있고 아래 항에 종이 있어요.</div>')
      + '</div>';
  }
  function riderCard(r) {
    function sec(l, v) { return v ? '<div class="yk-lbl">' + l + '</div><div class="yk-q">' + esc(v) + '</div>' : ''; }
    var tbl = (r.tbl || []).length ? '<div class="yk-lbl">지급표 · 약관 원문</div><table class="yk-t">' + r.tbl.map(function (x) { return '<tr><td>' + esc(x.s) + '</td><td>' + esc(x.a) + '</td></tr>'; }).join('') + '</table>' : '';
    return '<div class="yk-card"><div class="yk-meta">' + esc(r.no) + ' · ' + esc(r.c) + ' · 약관 ' + r.p[0] + '~' + r.p[1] + '쪽</div><h3>' + esc(r.name) + '</h3>'
      + (r.easy ? '<p class="yk-easy"><small>요약(자동)</small> ' + esc(r.easy) + '</p>' : '')
      + tbl
      + '<details><summary>약관 원문 보기</summary>' + sec('언제 주나', r.why) + (r.amt !== r.why ? sec('얼마 주나', r.amt) : '')
      + (r.lim !== r.why && r.lim !== r.amt ? sec('한도', r.lim) : '') + sec('첫해 감액', r.cut) + sec('보장 시작 · 면책', r.start) + sec('지급하지 않는 경우', r.ex) + '</details>'
      + (r.chk ? '<div class="yk-warn">확인 필요 · ' + esc(r.chk) + '</div>' : '') + '</div>';
  }
  function render() {
    var d = st.data, q = norm(st.q), items = [];
    if (st.mode === 'surg') {
      if (st.chip !== '1~5종') (d.s8 || []).forEach(function (x) { if (!q || norm(x.n + x.k + (x.g || '')).indexOf(q) >= 0) items.push(surgCard(x, '8')); });
      if (st.chip !== '1~8종') (d.s5 || []).forEach(function (x) { if (!q || norm(x.n + (x.g || '')).indexOf(q) >= 0) items.push(surgCard(x, '5')); });
    } else {
      (d.riders || []).forEach(function (r) { if ((st.chip === '전체' || r.c === st.chip) && (!q || norm(r.name + r.no + (r.easy || '')).indexOf(q) >= 0)) items.push(riderCard(r)); });
    }
    var root = st.root;
    root.querySelector('.yk-count').textContent = (st.mode === 'surg' ? '수술 ' : '담보 ') + items.length + '건' + (st.q ? ' · "' + st.q + '"' : '');
    root.querySelector('.yk-list').innerHTML = items.slice(0, st.shown).join('') || '<div class="yk-card">찾는 말이 들어간 항목이 없어요. 다른 말로 찾아보세요.</div>';
    root.querySelector('.yk-more').hidden = items.length <= st.shown;
  }

  window.AchimYakgwan = {
    open: function (root) {
      st.root = root;
      if (!root.dataset.ready || !st.data) { root.dataset.ready = '1'; load(); }
    },
    _test: { norm: norm, esc: esc }
  };
})();
