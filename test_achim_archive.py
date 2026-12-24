"""아침열기 보관함: 메일 → 날짜별 글 카드(원문 문장만), 지금 메일·옛 메일 형식, 합치기."""
from datetime import date

import achim_archive as aa

NOW = """안녕하십니까! 영업단장입니다.

1. 마감 가이드
- 전일 1.1%, 누계 33.3%로 본부 0위입니다.

2. 시상전략 : 팀 시상
- 시상금이 20만 → 50만원으로 달라집니다.

3. 영업방향 : 병은 고쳐집니다, 남는 건 치료비입니다
① 신약은 계속 나옵니다
- 몇 년 뒤 신약이 나오면서 95% 넘게 낫는 병이 됐습니다.
② 보험은 과거에 있습니다
- 보험료 인상, 한도 축소, 판매 중지. 이 세 가지는 1월부터 시작됩니다.
- "고객님, 이 보장은 치료받을 때마다 나옵니다."

오늘도 화이팅 해 보시죠.
단장 드림
"""

OLD = """안녕하십니까! 파트장입니다.

■ 마감진척 (실행목표기준)

(마감리뷰 및 가이드)

사업단 실행기준 55.5% 진척입니다.

(이슈활용 및 액션플랜)

① 유사암치료비

유사암치료비는 한도확대가 풀린지 얼마 안되,

추가가입 여력이 있는 고객이 많습니다.

② 절판모드 환경정리

절판은 늘 연출에서 시작됩니다.
"""


def test_now_mail_steps_without_closing_numbers():
    e = aa.entry_from_mail(date(2026, 12, 17), "[필독] 아침열기 (12/17, 목) ※ 반복보장 지금", NOW, glossary=[])
    assert e["date"] == "2026-12-17" and e["title"] == "병은 고쳐집니다, 남는 건 치료비입니다"
    assert [s["no"] for s in e["steps"]] == ["①", "②"]
    allt = " ".join(" ".join(s["notes"] + s["points"]) for s in e["steps"])
    assert "95%" in allt and "33.3%" not in allt and "50만원" not in allt   # 마감·시상은 빠짐
    assert e["tag"] == "반복보장 지금"


def test_old_mail_sections_and_joined_lines():
    e = aa.entry_from_mail(date(2025, 10, 20), "아침열기 ※ x", OLD, glossary=[])
    assert [s["head"] for s in e["steps"]] == ["유사암치료비", "절판모드 환경정리"]
    assert e["steps"][0]["notes"] == ["유사암치료비는 한도확대가 풀린지 얼마 안되, 추가가입 여력이 있는 고객이 많습니다."]
    assert "55.5" not in str(e)
    assert e["title"] == "유사암치료비 · 절판모드 환경정리"
    e = aa.entry_from_mail(date(2025, 10, 20), "아침열기 ※ 3주차 11%, 당일 1% 필달!", OLD, glossary=[])
    assert e["tag"] == ""   # 제목 ※ 줄이 마감 얘기면 뺌


def test_one_card_when_no_numbers():
    body = "1. 영업방향 : 운전자 먼저\n- 운전자로 어프로치하고 치료비로 마무리합니다.\n- 변호사선임비 한도가 1월에 줄어듭니다.\n"
    e = aa.entry_from_mail(date(2026, 1, 5), "x", body, glossary=[{"word": "변호사선임비", "easy": "풀이"}])
    assert len(e["steps"]) == 1 and len(e["steps"][0]["points"]) == 2
    assert e["steps"][0]["terms"] == [["변호사선임비", "풀이"]]


def test_none_when_no_direction():
    assert aa.entry_from_mail(date(2026, 1, 5), "x", "1. 마감 가이드\n- 오늘 4% 필달\n", glossary=[]) is None


def test_merge_replaces_same_day_and_sorts():
    a = {"date": "2026-12-17", "channel": "전속", "title": "old"}
    b = {"date": "2026-12-17", "channel": "전속", "title": "new"}
    c = {"date": "2025-05-02", "channel": "전속", "title": "c"}
    s = aa.merge({"days": [a, c]}, [b, None])
    assert [d["title"] for d in s["days"]] == ["new", "c"]


def test_parse_ids():
    got = aa.parse_ids("2025-05-02:0000000000000aaa, 2025-05-28:0000000000000BBB,bad")
    assert got == [(date(2025, 5, 2), "0000000000000aaa"), (date(2025, 5, 28), "0000000000000bbb")]


def test_daily_flow_and_column_weekly_off():
    src = open("morning_cards.py", encoding="utf-8").read()
    assert "achim_archive.add_mails(mails, target)" in src and "column_auto.capture" not in src
    wk = open(".github/workflows/weekly_columns.yml", encoding="utf-8").read()
    assert "schedule:" not in wk and "workflow_dispatch" in wk
    js = open("app.js", encoding="utf-8").read()
    assert "['arch', '보관함']" in js and "['col', '칼럼']" not in js


if __name__ == "__main__":
    for k, f in list(globals().items()):
        if k.startswith("test_"):
            f()
    print("보관함 테스트 통과")
