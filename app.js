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
      var footer = card.querySelector('.card-footer');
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
