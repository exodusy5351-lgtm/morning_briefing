"""사이트(index.html) 만들기: 기사 카드 HTML을 만들어 templates/site.html 틀에 끼운다.

화면 모양은 site.css, 동작(테마·탭·카드 누르기)은 site.js, 설치형 앱은 app.css·app.js에 있다.
"""
import os
from datetime import datetime, timedelta, timezone
from html import escape as _html_escape

import briefing_focus as bf
from briefing_config import APP_TITLE, CATEGORIES


def build_trend_html(trend_top):
    if not trend_top:
        return ""
    # 첫 화면에서는 빼고(hidden), 지난 기사 탭(history.js)이 '자주 나온 말' 칩으로 꺼내 쓴다
    chips = "".join(f"<li><b>{i}</b>{_html_escape(str(label))}<em>{cnt}</em></li>" for i, (label, cnt) in enumerate(trend_top, 1))
    return f'<div class="trend-radar" id="trend-radar" hidden><span class="trend-title">최근 30일 많이 나온 말</span><ol class="trend-list">{chips}</ol></div>'


# 설치형 앱(PWA) 연결: 앱 파일(manifest·sw.js·app.js·app.css·icons/)은 리포 루트에 따로 있고 매일 바뀌지 않는다.
# 앱 파일을 고치면 APP_ASSET_VERSION과 sw.js의 VERSION을 같이 올린다.
APP_ASSET_VERSION = "20"


SITE_TEMPLATE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "templates", "site.html")


PWA_HEAD = f"""    <meta name="theme-color" content="#1e3a8a">
    <meta name="mobile-web-app-capable" content="yes">
    <meta name="apple-mobile-web-app-capable" content="yes">
    <meta name="apple-mobile-web-app-title" content="아침열기">
    <link rel="manifest" href="manifest.webmanifest">
    <link rel="icon" type="image/png" sizes="32x32" href="icons/favicon-32.png">
    <link rel="icon" type="image/png" sizes="192x192" href="icons/icon-192.png">
    <link rel="apple-touch-icon" href="icons/apple-touch-icon.png">
    <link rel="stylesheet" href="app.css?v={APP_ASSET_VERSION}">
    <script src="history.js?v={APP_ASSET_VERSION}" defer></script>
    <script src="columns.js?v={APP_ASSET_VERSION}" defer></script>
    <script src="archive.js?v={APP_ASSET_VERSION}" defer></script>
    <script src="yakgwan.js?v={APP_ASSET_VERSION}" defer></script>
    <script src="background.js?v={APP_ASSET_VERSION}" defer></script>
    <script src="app.js?v={APP_ASSET_VERSION}" defer></script>"""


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


KST = timezone(timedelta(hours=9))


def _time_attrs(item):
    """기사 시각: 화면에는 한국 시각으로, 폰에서는 site.js가 '3시간 전'처럼 바꿔 보여 준다.
    (구글 뉴스 시각은 영국 시각이라 그대로 쓰면 9시간 늦게 보였다)"""
    dt = item.get("datetime")
    if isinstance(dt, datetime) and dt.tzinfo is not None:
        k = dt.astimezone(KST)
        return f' data-ts="{k.isoformat()}"', f"{k.month}월 {k.day}일 {k:%H:%M}"
    return "", str(item.get("pub_date_str") or "")


def _hook_details(label, text, extra_cls=""):
    """화법·요약은 접어 두고 눌러서 펼친다 (<details>라 스크립트 없이도 동작)"""
    if not text:
        return ""
    esc = lambda x: _html_escape(str(x or ""), quote=True)
    return (f'<details class="row-hook{extra_cls}"><summary>{esc(label)}</summary>'
            f'<p class="hook-text">{esc(text)}</p></details>')


def _news_card_html(cat_id, item, in_top3=False):
    """기사·유튜브 한 줄 (모양은 site.css, 줄 누르면 원문·읽음 표시는 site.js)"""
    esc = lambda x: _html_escape(str(x or ""), quote=True)
    is_yt = cat_id == "youtube" or bool(item.get("is_video"))
    link, title, source = esc(item["link"]), esc(item["title"]), esc(item["source"])
    badges = f'<span class="badge" style="{_badge_style(item)}">{esc(item["category_label"])}</span>'
    if item.get("boost_field"):
        badges += f'<span class="badge badge-boost">💪 {esc(item["boost_field"])}</span>'
    if item.get("focus_hits"):
        badges += '<span class="badge badge-focus">🎯 영업방향</span>'
    elif item.get("core_hits"):
        badges += '<span class="badge badge-core">⭐ 주력 담보</span>'
    if item.get("is_promo"):
        badges += '<span class="badge badge-promo">타사 상품</span>'
    ts_attr, when = _time_attrs(item)
    if is_yt:
        ans = item.get("analysis") or {}
        views = esc(item.get("view_count_str", ""))
        meta = f'<span class="source-tag">{source}</span>' + (f'<span class="yt-views">{views}</span>' if views else "")
        body = _hook_details("영상 요약 보기", (ans.get("summary") or "").strip())
    else:
        meta = f'<span class="source-tag">{source}</span>'
        promo = item.get("is_promo")
        body = _hook_details("경쟁사 참고 메모 보기" if promo else "현장 화법 보기", _hook_text(item.get("insight")),
                             " promo" if promo else "")
    cls = "card news-row" + (" youtube-card" if is_yt else "") + (" in-top3" if in_top3 else "")
    return (f'<div class="{cls}" data-category="{cat_id}" data-href="{link}">'
            f'<div class="card-header row-meta">{badges}{meta}'
            f'<time class="card-date"{ts_attr}>{esc(when)}</time></div>'
            f'<h3 class="card-title"><a href="{link}" target="_blank" rel="noopener noreferrer">{title}</a></h3>'
            f'{body}</div>')


def _petition_card_html(item):
    """국회청원 한 줄 (청원 글은 누구나 쓰므로 모두 이스케이프)"""
    esc = lambda x: _html_escape(str(x or ""), quote=True)
    link = esc(item["link"])
    return (f'<div class="card news-row petition-item" data-category="assembly_petition" data-href="{link}">'
            f'<div class="card-header row-meta"><span class="badge disease-tag" style="{_badge_style(item)}">{esc(item.get("disease_tag", "국회청원"))}</span>'
            f'<span class="source-tag petition-period">{esc(item["pub_date_str"])}</span></div>'
            f'<h3 class="card-title"><a href="{link}" target="_blank" rel="noopener noreferrer">[국회청원] {esc(item["title"].replace("[청원] ", ""))}</a></h3>'
            f'{_hook_details("청원 배경 보기", (item.get("situation") or "").strip())}</div>')


LEAD_LABEL = (bf.load_lead() or {}).get("label", "")


def pick_top3(data):
    """맨 위 '오늘 꼭 볼 3건': 1번 영업방향(core_coverages.json lead, 제목 > 본문) > 최근 아침열기 영업방향 > 고정 주력 담보
    > 영업 점수 > 최신 순, 한 분야에서 2건까지. 감점 기사(quality_rules.json)는 우선 자리 없이 점수로만.
    청원·유튜브는 빼고 기사만 고른다."""
    cands = []
    for cat_id in CATEGORIES:
        if cat_id in ("assembly_petition", "youtube", "motivation"):   # 3건은 고객 상담용 기사만
            continue
        for item in data.get(cat_id, []):
            dt = item.get("datetime")
            stamp = dt.timestamp() if isinstance(dt, datetime) else 0
            weak = bool(item.get("weak"))   # 감점 기사(학회·행사·연예 등)는 우선 자리 없음
            lead = int(item.get("lead_hit", 0) or 0)
            tier = 0 if weak else (3 + lead if lead else 2 if item.get("focus_hits") else 1 if item.get("core_hits") else 0)
            cands.append(((tier,
                           int(item.get("sales_score", 0) or 0), stamp), cat_id, item))
    cands.sort(key=lambda c: c[0], reverse=True)
    picked, per_label = [], {}
    for _, cat_id, item in cands:
        lab = item.get("category_label", "")
        if per_label.get(lab, 0) >= 2:
            continue
        picked.append((cat_id, item))
        per_label[lab] = per_label.get(lab, 0) + 1
        if len(picked) == 3:
            break
    return picked


def build_top3_html(picks):
    if not picks:
        return ""
    esc = lambda x: _html_escape(str(x or ""), quote=True)
    cards = []
    for n, (cat_id, item) in enumerate(picks, 1):
        if item.get("lead_hit") and not item.get("weak"):
            tag, tag_cls = "🎯 " + (LEAD_LABEL or "1번 영업방향"), "focus"
        elif item.get("focus_hits") and not item.get("weak"):
            tag, tag_cls = "🎯 영업방향 · " + item["focus_hits"][0], "focus"
        elif item.get("core_hits") and not item.get("weak"):
            tag, tag_cls = "⭐ 주력 담보", "core"
        else:
            tag, tag_cls = item.get("category_label", ""), "cat"
        ts_attr, when = _time_attrs(item)
        hook = _hook_text(item.get("insight"))   # 화면에서 3줄까지만 보임(site.css)
        cards.append(
            f'<a class="top3-card" href="{esc(item["link"])}" target="_blank" rel="noopener noreferrer" data-href="{esc(item["link"])}">'
            f'<span class="top3-meta"><b class="top3-tag top3-{tag_cls}">{esc(tag)}</b>'
            f'<span>{esc(item["source"])} · <time{ts_attr}>{esc(when)}</time></span></span>'
            f'<span class="top3-title">{esc(item["title"])}</span>'
            + (f'<span class="top3-hook">💡 {esc(hook)}</span>' if hook else "")
            + f'<span class="top3-no">{n} / {len(picks)}</span></a>')
    return ('<section class="top3" aria-label="오늘 꼭 볼 기사">'
            f'<div class="top3-h"><h2>오늘 꼭 볼 {len(picks)}건</h2><span>옆으로 넘기기</span></div>'
            f'<div class="top3-row">{"".join(cards)}</div></section>')


def build_boost_html(items):
    """'오늘의 힘이 되는 이야기': 동기부여 기사·영상(briefing_motivation.py가 고름)을 3건 아래에 짧게 보여 준다."""
    items = [it for it in (items or []) if it.get("boost_field")][:3]
    if not items:
        return ""
    esc = lambda x: _html_escape(str(x or ""), quote=True)
    rows = []
    for it in items:
        icon = "▶" if it.get("is_video") else "📰"
        rows.append(f'<a class="boost-item" href="{esc(it["link"])}" target="_blank" rel="noopener noreferrer" data-href="{esc(it["link"])}">'
                    f'<span class="boost-ico" aria-hidden="true">{icon}</span>'
                    f'<span class="boost-body"><span class="boost-title">{esc(it["title"])}</span>'
                    f'<span class="boost-meta">{esc(it["boost_field"])} · {esc(it.get("source", ""))}</span></span></a>')
    return ('<section class="boost" aria-label="오늘의 힘이 되는 이야기">'
            '<div class="boost-h"><h2>💪 오늘의 힘이 되는 이야기</h2></div>'
            f'<div class="boost-list">{"".join(rows)}</div></section>')


def build_html_card_news(data, today_str, trend_top=None, today_pick_html=""):
    """오늘 기사로 index.html 한 장을 만든다. today_pick_html은 '오늘의 한 건'(꺼져 있으면 빈칸).
    맨 위는 '오늘 꼭 볼 3건', 그 아래는 한 줄 요약형 목록(3건은 '전체'에서는 목록에서 숨김)."""
    trend_html = build_trend_html(trend_top)
    picks = pick_top3(data)
    top_links = {it["link"] for _, it in picks}
    boost_items = [it for it in data.get("motivation", []) if it.get("boost_field")]
    top_links |= {it["link"] for it in boost_items[:3]}   # 위 칸에 이미 보인 것은 '전체' 목록에서 숨김(동기부여 탭에서는 보임)
    card_elements = []

    focus_first, core_first = [], []
    for cat_id in CATEGORIES:
        for item in data.get(cat_id, []):
            if cat_id == "assembly_petition":
                card_elements.append(_petition_card_html(item))
                continue
            row = _news_card_html(cat_id, item, in_top3=item["link"] in top_links)
            if item.get("focus_hits") and cat_id != "youtube":
                focus_first.append(row)  # 최근 아침열기 영업방향 기사가 맨 위
            elif item.get("core_first") and cat_id != "youtube":
                core_first.append(row)   # 그다음 고정 주력 담보 (data/core_coverages.json show_first)
            else:
                card_elements.append(row)
    card_elements = focus_first + core_first + card_elements

    # 기사가 0건인 탭은 숨기고, 탭마다 기사 수 표시
    tab_cards = [(cid, bf.card_badge_label(cid, it)) for cid in CATEGORIES for it in data.get(cid, [])]
    cards_grid_html = "\n".join(card_elements) if card_elements else "<div class='no-data'>오늘의 브리핑 데이터가 비어 있습니다.</div>"
    html_template = open(SITE_TEMPLATE, encoding="utf-8").read()
    fill = {
        "$PWA_HEAD": PWA_HEAD, "$ASSET_VERSION": APP_ASSET_VERSION, "$BRIEFING_TITLE": APP_TITLE,
        "$TODAY_STR": today_str, "$ARTICLE_COUNT": str(len(tab_cards)),
        "$TODAY_PICK": today_pick_html, "$TREND_RADAR": trend_html,
        "$TAB_BUTTONS": bf.build_tab_buttons(tab_cards), "$TOP3": build_top3_html(picks) + build_boost_html(boost_items), "$CARDS_GRID": cards_grid_html,
    }
    for key, val in fill.items():   # 순서대로 채운다 (기사 카드는 맨 끝이라 카드 글자가 틀을 건드리지 않음)
        html_template = html_template.replace(key, val)
    return html_template
