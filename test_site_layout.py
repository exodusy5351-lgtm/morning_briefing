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
    # 최근 아침열기 영업방향 > 고정 주력 담보 > 점수, 유튜브 제외
    assert picks == ["e", "d", "a"], picks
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


def test_recent_focus_and_dated_core():
    import json, os, tempfile
    from datetime import date
    import briefing_focus as bf
    spec = {"date": "2026-12-22", "topics": ["비급여 암 통합치료비"],
            "recent": [{"date": "2026-12-19", "topics": ["간병인지원일당·간병", "비급여 암 통합치료비"]},
                       {"date": "2026-12-01", "topics": ["운전자보험"]}]}
    m = bf.merge_recent_focus(spec, today=date(2026, 12, 23))
    assert m["topics"] == ["비급여 암 통합치료비", "간병인지원일당·간병"], m   # 두 번 나온 주제가 먼저, 오래된 날은 뺌
    assert bf.merge_recent_focus({"date": "2026-12-01", "topics": ["x"]}, today=date(2026, 12, 23)) is None
    # '비통치'만 써도 새 주제로 잡힘
    f = bf.parse_sales_focus("다음 주는 비통치 집중! 비급여 암치료비 꼭 챙기세요", today=date(2026, 12, 21))
    assert f["topics"][0]["name"] == "비급여 암 통합치료비", [t["name"] for t in f["topics"]]
    # 고정 주력 담보는 from 날짜부터
    before = [t["name"] for t in bf.load_core_coverages(today=date(2026, 12, 20))["topics"]]
    after = [t["name"] for t in bf.load_core_coverages(today=date(2026, 12, 21))["topics"]]
    assert "비급여 암 통합치료비" not in before and after[0] == "비급여 암 통합치료비", (before, after)


def test_write_focus_keeps_recent():
    import json, os, tempfile
    from datetime import datetime
    import morning_cards as mc
    path = os.path.join(tempfile.mkdtemp(), "sales_focus.json")
    mc.write_focus(datetime(2026, 12, 18), "간병인지원일당 집중", "", path=path)
    mc.write_focus(datetime(2026, 12, 21), "비통치 집중", "비급여 암 통합치료비", path=path)
    d = json.load(open(path, encoding="utf-8"))
    assert d["date"] == "2026-12-21" and d["topics"][0] == "비급여 암 통합치료비"
    assert d["recent"][0]["date"] == "2026-12-18" and "간병인지원일당·간병" in d["recent"][0]["topics"]


if __name__ == "__main__":
    test_pick_order_and_limits(); test_page_has_top3_and_rows(); test_escapes_titles()
    test_recent_focus_and_dated_core(); test_write_focus_keeps_recent()
    print("화면 개선 테스트 통과")

# 오늘의 한마디: 날마다 바뀌고 말한 이가 붙는다
from datetime import date as _d
_a, _b = bs.build_quote_html(_d(2026, 12, 28)), bs.build_quote_html(_d(2026, 12, 29))
assert _a != _b and "오늘의 한마디" in _a and "<cite>" in _a
