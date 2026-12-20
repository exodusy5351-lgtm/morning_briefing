"""지난 기사 보관함(briefing_archive)·처음 채우기(tools/history_backfill)·앱 '지난 기사' 탭 연결 점검."""
import json
import os
import tempfile

import briefing_archive as ba
import briefing_site
from tools import history_backfill as hb

SAMPLE = {
    "hospital_cost": [{"title": "암 치료비 본인부담 5%로", "link": "https://n.example/1", "source": "YTN",
                       "pub_date_str": "2026-12-18 03:23", "category_label": "질병·치료비 리얼리티",
                       "insight": "💡 현장 화법 포인트: 산정특례 뒤에도 비급여는 남아요.", "core_hits": ["간병"],
                       "badge_bg": "#fff", "badge_color": "#000"}],
    "assembly_petition": [{"title": "[청원] 레켐비 급여 청원", "link": "https://petitions.example/2", "source": "국민동의청원",
                           "pub_date_str": "동의 486명", "disease_tag": "국회청원 (급여화)", "situation": "알츠하이머 환자 가족의 부담",
                           "badge_bg": "#fff", "badge_color": "#000"}],
    "youtube": [{"title": "수술비보험 비교", "link": "https://www.youtube.com/watch?v=x", "source": "보험왕",
                 "pub_date_str": "1일 전", "category_label": "유튜브 핫이슈", "view_count_str": "조회수 5,000회",
                 "analysis": {"summary": "수술비 특약 비교 영상", "hashtags": ["#수술비"]},
                 "badge_bg": "#fff", "badge_color": "#000"}],
    "silson": [{"title": "", "link": "https://n.example/empty"}],   # 제목 없는 것은 빠짐
}


def test_rows_from_data():
    rows = {r["c"]: r for r in ba.rows_from_data(SAMPLE)}
    assert set(rows) == {"hospital_cost", "assembly_petition", "youtube"}
    n = rows["hospital_cost"]
    assert n["g"] == "reality" and n["x"] == "산정특례 뒤에도 비급여는 남아요." and n["k"] == 1
    assert rows["assembly_petition"]["g"] == "assembly_petition" and rows["assembly_petition"]["x"].startswith("알츠하이머")
    assert rows["youtube"]["g"] == "youtube" and rows["youtube"]["v"] == "조회수 5,000회"
    assert ba.group_of("seasonal_issue", "시즌·이슈") == "etc"
    assert ba.group_of("new_medtech", "질병·치료비 리얼리티") == "reality"
    # 공개 카드에 없는 값(배지 색 등)은 담지 않는다
    assert set(n) <= {"t", "u", "s", "c", "g", "l", "p", "x", "v", "k"}


def test_add_day_merges_same_day_and_writes_index():
    with tempfile.TemporaryDirectory() as root:
        rows = ba.rows_from_data(SAMPLE)
        assert ba.add_day("2026-12-18", rows[:2], root) == 2
        assert ba.add_day("2026-12-18", rows[1:], root) == 3        # 같은 날 재실행: 새 것만 더함
        ba.add_day("2026-11-30", rows[:1], root)
        doc = json.load(open(os.path.join(root, "2026-12.json"), encoding="utf-8"))
        assert [r["u"] for r in doc["2026-12-18"]] == [r["u"] for r in rows]
        ix = json.load(open(os.path.join(root, "index.json"), encoding="utf-8"))
        assert [m["m"] for m in ix["months"]] == ["2026-12", "2026-11"] and ix["months"][0]["count"] == 3
        assert ["youtube", "유튜브 핫이슈"] in ix["groups"]


def test_backfill_reads_todays_site_html():
    # 지금 화면 코드로 만든 index.html을 다시 읽으면 같은 기사가 나와야 한다
    data = {k: v for k, v in SAMPLE.items() if k != "silson"}
    for items in data.values():
        for it in items:
            it.setdefault("category_label", it.get("disease_tag", ""))
    html = briefing_site.build_html_card_news(data, "2026년 12월 18일")
    rows = {r["u"]: r for r in hb.parse_cards(html)}
    assert set(rows) == {"https://n.example/1", "https://petitions.example/2", "https://www.youtube.com/watch?v=x"}
    assert rows["https://n.example/1"]["t"] == "암 치료비 본인부담 5%로" and rows["https://n.example/1"]["s"] == "YTN"
    assert rows["https://n.example/1"]["x"].startswith("산정특례")
    assert rows["https://petitions.example/2"]["t"] == "[청원] 레켐비 급여 청원".replace("[청원] ", "")
    assert rows["https://www.youtube.com/watch?v=x"]["g"] == "youtube"


def test_backfill_reads_old_site_html():
    old = ('<div class="card " data-category="silson" style="cursor: pointer;" onclick="window.open(\'https://n.example/old\', \'_blank\')">'
           '<div class="card-header"><span class="badge" style="x">제도·정책 이슈</span><span class=\'source-tag\'>뉴스1</span></div>'
           '<div style="display:flex"><h3 class="card-title">실손 개편 &amp; 비급여</h3><svg class="card-icon"><path d="M1"></path></svg></div>'
           '<div class="sales-hook-card"><span class="hook-badge">💡 현장 화법 포인트</span><p class="hook-text">점검해 드리세요.<br>꼭요</p></div>'
           '<div class="card-footer"><span class="card-date">2026-08-01 10:00</span><a href="https://n.example/old" class="card-link">바로가기</a></div></div>'
           '<div class="card-title">카드 밖 제목은 무시</div>')
    rows = hb.parse_cards(old)
    assert len(rows) == 1
    r = rows[0]
    assert r == {"t": "실손 개편 & 비급여", "u": "https://n.example/old", "s": "뉴스1", "c": "silson", "g": "policy",
                 "l": "제도·정책 이슈", "p": "2026-08-01 10:00", "x": "점검해 드리세요.꼭요"}


def test_app_has_history_tab():
    js = open("app.js", encoding="utf-8").read()
    assert "'hist', '지난 기사'" in js and "AchimHistory.open(histRoot)" in js
    hj = open("history.js", encoding="utf-8").read()
    assert "data/history/" in hj and "index.json" in hj and "textContent" in hj and "innerHTML = r" not in hj
    assert "history.js?v=" in briefing_site.PWA_HEAD
    sw = open("sw.js", encoding="utf-8").read()
    assert "'./history.js'" in sw and "/data/history/" in sw
    wf = open(".github/workflows/update_threads.yml", encoding="utf-8").read()
    assert "git add data/history" in wf


def test_saved_history_has_no_private_fields():
    # 보관함 파일에는 공개 카드 값만 (아침열기·카드 내용이 섞이지 않게)
    root = ba.HISTORY_DIR
    if not os.path.isdir(root):
        return
    for name in os.listdir(root):
        if name == "index.json":
            continue
        for rows in json.load(open(os.path.join(root, name), encoding="utf-8")).values():
            for r in rows:
                assert set(r) <= {"t", "u", "s", "c", "g", "l", "p", "x", "v", "k"}
                assert r["u"].startswith("https://")


if __name__ == "__main__":
    for k, v in list(globals().items()):
        if k.startswith("test_"):
            v()
    print("지난 기사 보관함 테스트 통과")
