"""화면 개선 ①②: 오늘 꼭 볼 3건 고르기, 한 줄 목록, 한국 시각 표시"""
from datetime import datetime, timezone

import briefing_site as bs


def _it(title, label, score=0, hour=0, **kw):
    d = {"title": title, "link": "https://n.example/" + title, "source": "S", "pub_date_str": "x",
         "datetime": datetime(2026, 12, 18, hour, 0, tzinfo=timezone.utc), "insight": "💡 현장 화법 포인트: 점검해 드리세요.",
         "category_label": label, "badge_color": "#000", "badge_bg": "#fff", "sales_score": score}
    d.update(kw)
    return d


DATA = {
    "hospital_cost": [_it("a", "질병·치료비", 20, 1), _it("b", "질병·치료비", 19, 2), _it("c", "질병·치료비", 18, 3)],
    "caregiving": [_it("d", "간병·돌봄", 1, 4, core_hits=["간병"], core_first=True)],
    "silson": [_it("e", "제도·정책", 5, 5, focus_hits=["실손"])],
    "youtube": [_it("y", "유튜브 핫이슈", 99, 6)],
}


def test_pick_order_and_limits():
    picks = [it["title"] for _, it in bs.pick_top3(DATA)]
    # 주력 담보 > 영업방향 > 점수, 유튜브 제외
    assert picks == ["d", "e", "a"], picks
    # 한 분야에서 2건까지
    only = {"hospital_cost": DATA["hospital_cost"]}
    assert len(bs.pick_top3(only)) == 2


def test_page_has_top3_and_rows():
    html = bs.build_html_card_news(DATA, "2026년 12월 19일", [("암", 3)])
    assert '<section class="top3"' in html and "오늘 꼭 볼 3건" in html
    assert html.count('class="card news-row in-top3"') == 3
    assert '<details class="row-hook">' in html and "현장 화법 보기" in html
    assert 'id="trend-radar" hidden' in html            # 키워드 순위는 첫 화면에서 숨김
    assert "기사 6건" in html                             # 머리글 기사 수
    # 구글 뉴스 시각(UTC 01:00) -> 한국 10:00
    assert 'data-ts="2026-12-18T10:00:00+09:00"' in html and "12월 18일 10:00" in html
    assert "card-icon" not in html


def test_escapes_titles():
    bad = {"silson": [_it('<b>x</b>"', "제도·정책", 3, 1)]}
    html = bs.build_html_card_news(bad, "d")
    assert "<b>x</b>" not in html


if __name__ == "__main__":
    test_pick_order_and_limits(); test_page_has_top3_and_rows(); test_escapes_titles()
    print("화면 개선 테스트 통과")
