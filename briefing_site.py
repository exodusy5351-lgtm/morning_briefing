"""사이트(index.html) 만들기: 기사 카드 HTML을 만들어 templates/site.html 틀에 끼운다.

화면 모양은 site.css, 동작(테마·탭·카드 누르기)은 site.js, 설치형 앱은 app.css·app.js에 있다.
"""
import os
from html import escape as _html_escape

import briefing_focus as bf
from briefing_config import BRIEFING_TITLE, CATEGORIES


def build_trend_html(trend_top):
    if not trend_top:
        return ""
    chips = "".join(f"<li><b>{i}</b>{label}<em>{cnt}</em></li>" for i, (label, cnt) in enumerate(trend_top, 1))
    return f'<div class="trend-radar"><span class="trend-title">📈 최근 30일 빈출 키워드</span><ol class="trend-list">{chips}</ol></div>'


# 설치형 앱(PWA) 연결: 앱 파일(manifest·sw.js·app.js·app.css·icons/)은 리포 루트에 따로 있고 매일 바뀌지 않는다.
# 앱 파일을 고치면 APP_ASSET_VERSION과 sw.js의 VERSION을 같이 올린다.
APP_ASSET_VERSION = "6"


SITE_TEMPLATE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "templates", "site.html")


PWA_HEAD = f"""    <meta name="theme-color" content="#1e3a8a">
    <meta name="mobile-web-app-capable" content="yes">
    <meta name="apple-mobile-web-app-capable" content="yes">
    <meta name="apple-mobile-web-app-title" content="아침열기">
    <link rel="manifest" href="manifest.webmanifest">
    <link rel="icon" type="image/png" href="icons/icon-192.png">
    <link rel="apple-touch-icon" href="icons/apple-touch-icon.png">
    <link rel="stylesheet" href="app.css?v={APP_ASSET_VERSION}">
    <script src="history.js?v={APP_ASSET_VERSION}" defer></script>
    <script src="app.js?v={APP_ASSET_VERSION}" defer></script>"""


CARD_ICON_PATHS = {   # 카드 오른쪽 위 작은 그림 (분야별)
    "motivation": '<svg class="card-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M6 9H4.5a2.5 2.5 0 0 1 0-5H6"></path></svg>',
    "product_trend": '<svg class="card-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M20.59 13.41l-7.17 7.17a2 2 0 0 1-2.83 0L2 12V2h10l8.59 8.59a2 2 0 0 1 0 2.82z"></path></svg>',
    "youtube": '<svg class="card-icon" viewBox="0 0 24 24" fill="currentColor"><path d="M23.498 6.163a3.003 3.003 0 0 0-2.11-2.11C19.518 3.545 12 3.545 12 3.545s-7.518 0-9.388.508a3.003 3.003 0 0 0-2.11 2.11C0 8.033 0 12 0 12s0 3.967.502 5.837a3.003 3.003 0 0 0 2.11 2.11c1.87.508 9.388.508 9.388.508s7.518 0 9.388-.508a3.003 3.003 0 0 0 2.11-2.11C24 15.967 24 12 24 12s0-3.967-.502-5.837zM9.545 15.568V8.432L15.818 12l-6.273 3.568z"/></svg>',
    "default": '<svg class="card-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"></path></svg>',
}


_HOOK_LABELS = ("💡 현장 화법 포인트:", "💡 경쟁사 상품 참고 메모:", "현장 화법 포인트:")


def _hook_text(insight):
    """화법 문장 앞에 붙어 온 꼬리표('💡 현장 화법 포인트:' 등)를 떼어 낸다."""
    t = (insight or "").strip()
    for lab in _HOOK_LABELS:
        if t.startswith(lab):
            t = t[len(lab):].strip()
    return t


def _badge_style(item):
    # 분야별 배지 색은 CATEGORIES에서 오므로 이 한 곳만 인라인으로 둔다
    return f"background-color: {item['badge_bg']}; color: {item['badge_color']};"


def _news_card_html(cat_id, item):
    """기사·유튜브 카드 한 장 (모양은 site.css, 카드 누르면 원문은 site.js)"""
    esc = lambda x: _html_escape(str(x or ""), quote=True)
    is_yt = cat_id == "youtube"
    link, title, source = esc(item["link"]), esc(item["title"]), esc(item["source"])
    badges = f'<span class="badge" style="{_badge_style(item)}">{esc(item["category_label"])}</span>'
    if item.get("is_promo"):
        badges += '<span class="badge badge-promo">타사 상품 동향 참고</span>'
    if item.get("core_hits"):
        badges += '<span class="badge badge-core">⭐ 주력 담보</span>'
    elif item.get("focus_hits"):
        badges += '<span class="badge badge-focus">🎯 영업방향</span>'
    body = ""
    if is_yt:
        ans = item.get("analysis") or {}
        summary = (ans.get("summary") or "").strip()
        if summary:
            tags = " ".join(f'<span class="hook-badge yt-tag">{esc(t)}</span>' for t in ans.get("hashtags", []))
            body = f'<div class="sales-hook-card yt-summary"><div class="yt-tags">{tags}</div><p class="hook-text">{esc(summary)}</p></div>'
        date_html = (f'<span class="card-date"><span class="yt-views">{esc(item.get("view_count_str", ""))}</span>'
                     f'({esc(item["pub_date_str"])})</span>')
    else:
        hook = _hook_text(item.get("insight"))
        if hook:
            promo = item.get("is_promo")
            label = "💡 경쟁사 상품 참고 메모" if promo else "💡 현장 화법 포인트"
            body = (f'<div class="sales-hook-card{" promo" if promo else ""}"><span class="hook-badge">{label}</span>'
                    f'<p class="hook-text">{esc(hook)}</p></div>')
        date_html = f'<span class="card-date">{esc(item["pub_date_str"])}</span>'
    icon = CARD_ICON_PATHS.get(cat_id, CARD_ICON_PATHS["default"])
    return (f'<div class="card{" youtube-card" if is_yt else ""}" data-category="{cat_id}" data-href="{link}">'
            f'<div class="card-header">{badges}<span class="source-tag">{source}</span></div>'
            f'<div class="card-title-row"><h3 class="card-title">{title}</h3>{icon}</div>'
            f'{body}'
            f'<div class="card-footer">{date_html}<a href="{link}" target="_blank" class="card-link" rel="noopener noreferrer">바로가기 -></a></div></div>')


def _petition_card_html(item):
    """국회청원 카드 한 장 (청원 글은 누구나 쓰므로 모두 이스케이프)"""
    esc = lambda x: _html_escape(str(x or ""), quote=True)
    link = esc(item["link"])
    summary = esc((item.get("situation") or "").strip())
    summary_html = (f'<div class="sales-hook-card"><span class="hook-badge">📋 청원 배경</span><p class="hook-text">{summary}</p></div>'
                    if summary else "")
    return (f'<article class="card petition-item" data-category="assembly_petition">'
            f'<div class="card-header petition-meta"><span class="badge disease-tag" style="{_badge_style(item)}">{esc(item.get("disease_tag", "국회청원"))}</span>'
            f'<span class="source-tag petition-period">{esc(item["pub_date_str"])}</span></div>'
            f'<h3 class="card-title petition-item-title"><a href="{link}" target="_blank" rel="noopener">[국회청원] {esc(item["title"].replace("[청원] ", ""))}</a></h3>'
            f'{summary_html}'
            f'<div class="card-footer petition-footer"><span class="card-date">{esc(item["source"].replace("국민동의청원", "국회청원"))}</span>'
            f'<a href="{link}" class="card-link btn-link" target="_blank" rel="noopener">청원내용 확인하기 -></a></div></article>')


def build_html_card_news(data, today_str, trend_top=None, today_pick_html=""):
    """오늘 기사로 index.html 한 장을 만든다. today_pick_html은 '오늘의 한 건'(꺼져 있으면 빈칸)."""
    trend_html = build_trend_html(trend_top)
    card_elements = []
    
    core_first = []
    for cat_id in CATEGORIES:
        for item in data.get(cat_id, []):
            if cat_id == "assembly_petition":
                card_elements.append(_petition_card_html(item))
            elif item.get("core_first") and cat_id != "youtube":
                core_first.append(_news_card_html(cat_id, item))   # 주력 담보 기사는 맨 위로 (data/core_coverages.json show_first)
            else:
                card_elements.append(_news_card_html(cat_id, item))
    card_elements = core_first + card_elements

    # 기사가 0건인 탭은 숨기고, 탭마다 기사 수 표시
    tab_cards = [(cid, bf.card_badge_label(cid, it)) for cid in CATEGORIES for it in data.get(cid, [])]
    cards_grid_html = "\n".join(card_elements) if card_elements else "<div class='no-data'>오늘의 브리핑 데이터가 비어 있습니다.</div>"
    html_template = open(SITE_TEMPLATE, encoding="utf-8").read()
    fill = {
        "$PWA_HEAD": PWA_HEAD, "$ASSET_VERSION": APP_ASSET_VERSION, "$BRIEFING_TITLE": BRIEFING_TITLE,
        "$TODAY_STR": today_str, "$TODAY_PICK": today_pick_html, "$TREND_RADAR": trend_html,
        "$TAB_BUTTONS": bf.build_tab_buttons(tab_cards), "$CARDS_GRID": cards_grid_html,
    }
    for key, val in fill.items():   # 순서대로 채운다 (기사 카드는 맨 끝이라 카드 글자가 틀을 건드리지 않음)
        html_template = html_template.replace(key, val)
    return html_template
