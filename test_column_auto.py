"""영업방향 칼럼 주간 업데이트 시험(가짜 글·가짜 AI, 실제 아침열기 글 없음)."""
from datetime import date

import column_auto as ca

TOPICS = [{"id": "5dae", "name": "5대수술비", "pattern": "5대 ?수술|비관혈"},
          {"id": "ganpye", "name": "간폐신", "pattern": "간폐신|간·폐·신"},
          {"id": "silson", "name": "실손", "pattern": "실손"}]


def store():
    return {"columns": [{"id": "5dae", "title": "5대수술비", "sections": [{"heading": "a", "body": "기존 글"}], "dates": ["2026-12-01"], "refs": []},
                        {"id": "ganpye", "title": "간폐신", "sections": [], "dates": [], "refs": []}], "inbox": []}


def test_match_topics_order_and_limit():
    t = "5대수술비 이야기. 5대 수술비 또. 간폐신 하나. 실손 하나."
    assert ca.match_topics(t, TOPICS) == ["5dae", "ganpye"]
    assert ca.match_topics(t, TOPICS, {"ganpye"}) == ["ganpye"]


def test_capture_once_per_mail():
    s = store()
    assert ca.capture_mail(s, date(2026, 12, 15), "전속", "영업방향", "5대수술비 축소는 2월 혹은 4월")
    assert not ca.capture_mail(s, date(2026, 12, 15), "전속", "영업방향", "같은 메일")
    assert len(s["week_buffer"]) == 1


def week(s):
    ca.capture_mail(s, date(2026, 12, 15), "전속", "영업방향", "5대수술비 축소는 2월 혹은 4월로 밀렸습니다. " * 3)
    ca.capture_mail(s, date(2026, 12, 16), "전속", "영업방향", "5대수술비 다시. 간폐신 투석 월 1회. " * 3)
    ca.capture_mail(s, date(2026, 12, 17), "전속", "영업방향", "새로운 담보 이야기 " * 6)


def test_weekly_appends_without_touching_old_text():
    s = store()
    week(s)
    calls = []

    def llm(p):
        calls.append(p)
        return ('{"updates": [{"id": "5dae", "new": true, "heading": "축소가 2월로", "body": "5대수술비 축소는 2월 혹은 4월로 밀렸습니다. 지금 채워 두시길 바랍니다. 몇 달 더 팔 수 있습니다."},'
                ' {"id": "ganpye", "new": true, "heading": "새 숫자", "body": "간폐신은 30% 늘어납니다. 지금 채워 두시길 바랍니다. 몇 달 더 팔 수 있습니다."}]}')
    r = ca.weekly_apply(s, TOPICS, llm=llm)
    c5, cg = s["columns"]
    assert len(calls) == 1                                   # 주 1번만 AI
    assert c5["sections"][0] == {"heading": "a", "body": "기존 글"}   # 이미 쓴 본문 그대로
    assert c5["sections"][-1]["heading"].startswith("주간 업데이트 12/15~12/16 · ") and c5["sections"][-1]["added"]
    assert {"2026-12-15", "2026-12-16"} <= set(c5["dates"])
    assert cg["sections"] == [] and "2026-12-16" in cg["dates"]  # 메일에 없는 숫자(30%)는 버림
    assert r["new"] == 1 and r["inbox"] == 2                     # 간폐신 실패 1 + 주제 없음 1
    assert s["week_buffer"] == [] and s["last_week"] == {"from": "2026-12-15", "to": "2026-12-17"}


def test_weekly_without_ai_keeps_text_in_inbox():
    s = store()
    week(s)
    r = ca.weekly_apply(s, TOPICS, llm=None)
    assert r["new"] == 0 and r["inbox"] == 3 and len(s["columns"][0]["sections"]) == 1


def test_weekly_same_story_adds_only_dates():
    s = store()
    ca.capture_mail(s, date(2026, 12, 18), "전속", "영업방향", "5대수술비 다시 강조 " * 5)
    r = ca.weekly_apply(s, TOPICS, llm=lambda p: '{"updates": [{"id": "5dae", "new": false}]}')
    assert r["same"] == 1 and r["inbox"] == 0 and len(s["columns"][0]["sections"]) == 1 and "2026-12-18" in s["columns"][0]["dates"]


def test_candidates_only_original_https_links():
    col = {"id": "ganpye", "refs": [{"url": "https://a.example/1"}]}
    arts = [{"title": "간폐신 치료비 기사", "source": "A", "date": "2026-12-20", "url": "https://a.example/1"},
            {"title": "간폐신 투석 기사", "source": "B", "date": "2026-12-20", "url": "https://news.google.com/rss/articles/X"},
            {"title": "간·폐·신 새 기사", "source": "C", "date": "2026-12-20", "url": "http://plain.example/2"},
            {"title": "다른 기사", "source": "D", "date": "2026-12-20", "url": "https://d.example/3"}]
    n = ca.add_candidates(col, "간폐신|간·폐·신", arts, resolver=lambda u: "https://b.example/orig")
    assert n == 1 and col["ref_candidates"][0]["url"] == "https://b.example/orig"


if __name__ == "__main__":
    for k, f in list(globals().items()):
        if k.startswith("test_"):
            f()
    print("칼럼 주간 업데이트 시험 통과")
