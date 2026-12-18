// 아침열기 기사 화면 동작: 화면 테마, 분야 탭, 카드 누르면 원문 열기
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
            card.style.display = 'flex';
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

// 카드 아무 데나 누르면 원문 열기 (카드 안 링크·버튼은 각자 동작)
document.addEventListener('click', (e) => {
    const card = e.target.closest('.grid .card[data-href]');
    if (!card || e.target.closest('a, button')) return;
    window.open(card.dataset.href, '_blank', 'noopener,noreferrer');
});
