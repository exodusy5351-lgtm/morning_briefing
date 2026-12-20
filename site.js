// 아침열기 기사 화면 동작: 화면 테마, 분야 탭, 기사 누르면 원문 열기·읽음 표시, '3시간 전' 시각
const savedTheme = localStorage.getItem('theme');
const systemPrefersDark = window.matchMedia('(prefers-color-scheme: dark)').matches;

if (savedTheme === 'dark' || (!savedTheme && systemPrefersDark)) {
    document.body.setAttribute('data-theme', 'dark');
    updateThemeIcon('dark');
} else {
    document.body.setAttribute('data-theme', 'light');
    updateThemeIcon('light');
}

function toggleTheme() {
    const currentTheme = document.body.getAttribute('data-theme');
    const newTheme = currentTheme === 'dark' ? 'light' : 'dark';
    document.body.setAttribute('data-theme', newTheme);
    localStorage.setItem('theme', newTheme);
    updateThemeIcon(newTheme);
}

function updateThemeIcon(theme) {
    const iconSvg = document.getElementById('theme-icon');
    if (theme === 'dark') {
        iconSvg.innerHTML = `
            <circle cx="12" cy="12" r="5"></circle>
            <line x1="12" y1="1" x2="12" y2="3"></line>
            <line x1="12" y1="21" x2="12" y2="23"></line>
            <line x1="4.22" y1="4.22" x2="5.64" y2="5.64"></line>
            <line x1="18.36" y1="18.36" x2="19.78" y2="19.78"></line>
            <line x1="1" y1="12" x2="3" y2="12"></line>
            <line x1="21" y1="12" x2="23" y2="12"></line>
            <line x1="4.22" y1="19.78" x2="5.64" y2="18.36"></line>
            <line x1="18.36" y1="5.64" x2="19.78" y2="4.22"></line>
        `;
    } else {
        iconSvg.innerHTML = `
            <path d="M21 12.79A9 9 0 1 1 11.21 3 7 7 0 0 0 21 12.79z"></path>
        `;
    }
}

function filterCategory(category, element) {
    const tabs = document.querySelectorAll('.tab-btn');
    tabs.forEach(tab => tab.classList.remove('active'));
    if (element) element.classList.add('active');

    const cards = document.querySelectorAll('.grid .card');

    cards.forEach(card => {
        const cardCat = card.getAttribute('data-category');
        const badge = card.querySelector('.badge');
        const cardLabel = badge ? badge.innerText.trim() : '';

        if (category === 'all') {
            // '오늘 꼭 볼 3건'에 이미 나온 기사는 전체 목록에서는 숨김 (분야 탭에서는 보임)
            card.style.display = card.classList.contains('in-top3') ? 'none' : 'flex';
        } else if (category === 'policy' && (cardLabel.includes('제도') || cardLabel.includes('정책') || cardCat === 'silson' || cardCat === 'fss_reform' || cardCat === 'reform_insurance')) {
            card.style.display = 'flex';
        } else if (category === 'reality' && (cardLabel.includes('질병') || cardLabel.includes('치료비') || cardCat === 'hospital_cost' || cardCat === 'medtech')) {
            card.style.display = 'flex';
        } else if (category === 'caregiving' && (cardLabel.includes('간병') || cardLabel.includes('돌봄') || cardCat === 'caregiving')) {
            card.style.display = 'flex';
        } else if (category === 'market' && (cardLabel.includes('상품') || cardLabel.includes('시장') || cardCat === 'product_trend')) {
            card.style.display = 'flex';
        } else if (category === 'motivation' && (cardLabel.includes('성공') || cardLabel.includes('동기부여') || cardCat === 'motivation')) {
            card.style.display = 'flex';
        } else if (cardCat === category) {
            card.style.display = 'flex';
        } else {
            card.style.display = 'none';
        }
    });
}

// 페이지 초기 로드 시 전체보기 1건 제한 필터링 자동 적용
document.addEventListener('DOMContentLoaded', () => {
    const activeTab = document.querySelector('.tab-btn.active');
    filterCategory('all', activeTab);
});

// ---- 읽은 기사 흐리게: 이 폰에서 누른 기사 주소를 기억 (최근 300건, 이 폰 안에만) ----
const READ_KEY = 'achim_read';
function readSet() {
    try { return JSON.parse(localStorage.getItem(READ_KEY) || '[]'); } catch (e) { return []; }
}
function markRead(href) {
    if (!href) return;
    const list = readSet().filter((u) => u !== href);
    list.push(href);
    try { localStorage.setItem(READ_KEY, JSON.stringify(list.slice(-300))); } catch (e) {}
    document.querySelectorAll('[data-href]').forEach((el) => { if (el.dataset.href === href) el.classList.add('is-read'); });
}
function paintRead() {
    const seen = new Set(readSet());
    document.querySelectorAll('[data-href]').forEach((el) => el.classList.toggle('is-read', seen.has(el.dataset.href)));
}

// ---- 기사 시각을 '3시간 전'처럼 (만든 시각이 아니라 지금 기준) ----
function relTime(iso) {
    const t = new Date(iso);
    if (isNaN(t)) return '';
    const min = Math.round((Date.now() - t.getTime()) / 60000);
    if (min < 1) return '방금';
    if (min < 60) return min + '분 전';
    if (min < 60 * 24) return Math.floor(min / 60) + '시간 전';
    const days = Math.floor(min / (60 * 24));
    return days === 1 ? '어제' : days + '일 전';
}
function paintTimes() {
    document.querySelectorAll('time[data-ts]').forEach((el) => {
        const r = relTime(el.dataset.ts);
        if (r) { if (!el.title) el.title = el.textContent; el.textContent = r; }
    });
}

// ---- '오늘 꼭 볼 3건' 넘김 표시 ----
function setupTop3() {
    const row = document.querySelector('.top3-row');
    if (!row) return;
    row.addEventListener('scroll', () => {
        const cards = row.querySelectorAll('.top3-card');
        const w = cards[0] ? cards[0].getBoundingClientRect().width : 1;
        const i = Math.min(cards.length - 1, Math.round(row.scrollLeft / (w + 10)));
        const hint = document.querySelector('.top3-h span');
        if (hint) hint.textContent = (i + 1) + ' / ' + cards.length;
    }, { passive: true });
}

document.addEventListener('DOMContentLoaded', () => { paintRead(); paintTimes(); setupTop3(); });
setInterval(paintTimes, 5 * 60 * 1000);

// 기사 줄 아무 데나 누르면 원문 열기 (화법 펼치기·링크·버튼은 각자 동작). 누른 기사는 '읽음'
document.addEventListener('click', (e) => {
    const link = e.target.closest('a[href]');
    const holder = e.target.closest('[data-href]');
    if (link && holder) { markRead(holder.dataset.href); return; }
    const card = e.target.closest('.grid .card[data-href]');
    if (!card || e.target.closest('a, button, details')) return;
    markRead(card.dataset.href);
    window.open(card.dataset.href, '_blank', 'noopener,noreferrer');
});
