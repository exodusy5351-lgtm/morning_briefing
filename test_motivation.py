"""동기부여 칸(briefing_motivation.py) 시험 — 인터넷 없이 가짜 RSS로."""
import json
from datetime import date, datetime, timezone

import briefing_motivation as bm
import briefing_site

CFG = json.load(open("data/motivation_sources.json", encoding="utf-8"))
TODAY = date(2026, 12, 21)


def _rss(titles):
    items = "".join(f"<item><title>{t} - 한국일보</title><link>https://news.google.com/x{i}</link>"
                    f"<pubDate>Sun, 20 Dec 2026 01:00:00 GMT</pubDate></item>" for i, t in enumerate(titles))
    return f"<rss><channel>{items}</channel></rss>".encode()


def _feed(entries):
    body = "".join(
        f'<entry><yt:videoId>{vid}</yt:videoId><title>{t}</title><author><name>세바시 강연</name></author>'
        f'<published>{pub}</published><media:group><media:description>d</media:description>'
        f'<media:community><media:statistics views="12345"/></media:community></media:group></entry>'
        for vid, t, pub in entries)
    return (f'<feed xmlns="http://www.w3.org/2005/Atom" xmlns:yt="http://www.youtube.com/xml/schemas/2015" '
            f'xmlns:media="http://search.yahoo.com/mrss/">{body}</feed>').encode()


def test_judge_title():
    assert bm.judge_title("현대차 판매왕 10년 연속 달성…비결은 고객 기록", CFG) >= 2
    assert bm.judge_title("보험설계사 수십억 횡령 혐의 구속", CFG) is None      # 나쁜 소식
    assert bm.judge_title("설계사 모집 수수료 개편", CFG) is None              # 리크루팅·제도
    assert bm.judge_title("오늘 날씨 맑음 전국 영하권", CFG) is None            # 좋은 단어 없음
    a = bm.judge_title("한화생명 설계사, MDRT 20년 달성 비결", CFG)
    b = bm.judge_title("삼성화재 RC, MDRT 20년 달성 비결", CFG)
    assert a < b   # 다른 보험사 이름이 앞선 기사는 뒤로


def test_collect_picks_two_fields_and_one_video():
    def fetch(url):
        if "youtube.com/feeds" in url:
            return _feed([("v1", "포기하지 않으면 길이 보인다 | 세바시 1900회", "2026-12-10T00:00:00+00:00"),
                          ("v2", "#shorts 웃긴 장면", "2026-12-19T00:00:00+00:00")])
        return _rss(["현대차 판매왕 10년 연속 달성…비결은 고객 기록",
                     "부상 딛고 부활한 투수, 비결은 아침 루틴",
                     "설계사 사기 혐의 기소"])
    log = {}
    items = bm.collect(today=TODAY, fetch=fetch, cfg=CFG, log=log, write_log=False)
    arts = [i for i in items if not i.get("is_video")]
    vids = [i for i in items if i.get("is_video")]
    assert 1 <= len(arts) <= 2 and len(vids) == 1
    assert all("사기" not in a["title"] for a in arts)
    assert vids[0]["link"].endswith("v1") and vids[0]["view_count_str"] == "조회수 12,345회"
    assert all(i["category_id"] == "motivation" and i["boost_field"] for i in items)
    # 같은 날 다시 돌면 같은 것을 다시 고를 수 있고, 다음 날엔 어제 것을 빼고 고른다
    for i in items:
        log[i["link"]] = TODAY.isoformat()
    again = bm.collect(today=TODAY, fetch=fetch, cfg=CFG, log=log, write_log=False)
    assert {i["link"] for i in again} == {i["link"] for i in items}
    nxt = bm.collect(today=date(2026, 12, 22), fetch=fetch, cfg=CFG, log=log, write_log=False)
    assert not ({i["link"] for i in nxt} & {i["link"] for i in items})


def test_failures_do_not_break():
    def fetch(url):
        raise OSError("blocked")
    assert bm.collect(today=TODAY, fetch=fetch, cfg=CFG, log={}, write_log=False) == []


def test_old_video_and_need_good_word():
    cfg = dict(CFG, channels=[{"name": "유퀴즈", "feed": {"channel_id": "X"}, "on": True, "need_good_word": True}])
    raws = {"유퀴즈": [
        {"title": "연예인 근황 토크", "link": "https://www.youtube.com/watch?v=a", "datetime": datetime(2026, 12, 1, tzinfo=timezone.utc)},
        {"title": "무명 10년 버틴 비결", "link": "https://www.youtube.com/watch?v=b", "datetime": datetime(2025, 1, 1, tzinfo=timezone.utc)},
        {"title": "꿈을 포기하지 않은 간호사의 도전", "link": "https://www.youtube.com/watch?v=c", "datetime": datetime(2026, 11, 30, tzinfo=timezone.utc)},
    ]}
    got = bm.pick_videos(raws, cfg, TODAY, set())
    assert [r["link"][-1] for r, _ in got] == ["c"]   # 좋은 단어 없는 것·너무 오래된 것 빼고


def test_site_box_and_top3_skip():
    now = datetime(2026, 12, 20, 1, tzinfo=timezone.utc)
    art = {"title": "판매왕 비결", "link": "https://a.kr/1", "source": "한국일보", "datetime": now, "pub_date_str": "",
           "category_id": "motivation", "category_label": "성공·동기부여", "boost_field": "다른 업종 영업 1등",
           "badge_color": "#C026D3", "badge_bg": "x", "sales_score": 99, "insight": ""}
    vid = dict(art, title="세바시 <강연>", link="https://www.youtube.com/watch?v=v1", boost_field="영상", is_video=True)
    data = {"motivation": [art, vid]}
    assert briefing_site.pick_top3(data) == []          # 3건은 고객 상담용 기사만
    html = briefing_site.build_boost_html(data["motivation"])
    assert "오늘의 힘이 되는 이야기" in html and "▶" in html and "&lt;강연&gt;" in html
    page = briefing_site.build_html_card_news(data, "2026년 12월 21일")
    assert 'class="boost"' in page and page.count("in-top3") >= 2 and "badge-boost" in page


def test_feed_url():
    assert bm.feed_url({"user": "cbs15min"}).endswith("?user=cbs15min")
    assert bm.feed_url({"playlist_id": "PL1"}).endswith("?playlist_id=PL1")
    assert bm.feed_url({}) is None
