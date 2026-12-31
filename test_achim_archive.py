"""아침열기 보관함: 메일 → 날짜별 글 카드(원문 문장만), 지금 메일·옛 메일 형식, 합치기."""
from datetime import date

import achim_archive as aa

# 실제 빼는 말 목록은 잠긴 곳에만 있다. 시험은 일반적인 말로 만든 시험용 목록으로 한다.
aa.set_rules({
    "drop": r"마감|시상|실적|가이드|진척|목표|리뷰",
    "num_para": r"%|시상|마감|진척|계획",
    "tag_drop": r"%|시상|마감|진척|목표",
    "not_direction": r"%\s*(목표|달성)|(오늘|누계|주간)\s*\d+(\.\d+)?\s*%|시상|마감|진척|가이드(?!라인)|목표|상금",
    "cheer": r"^(화이팅|파이팅|오늘도)",
    "step_drop": r"시상|가이드(?!라인)|마감|진척|환경\s*정리",
})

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
    assert [s["head"] for s in e["steps"]] == ["유사암치료비"]   # '절판모드 환경정리'(운영 얘기)는 뺌
    assert e["steps"][0]["notes"] == ["유사암치료비는 한도확대가 풀린지 얼마 안되, 추가가입 여력이 있는 고객이 많습니다."]
    assert "55.5" not in str(e)
    assert e["title"] == "유사암치료비"
    e = aa.entry_from_mail(date(2025, 10, 20), "아침열기 ※ 3주차 11%, 당일 1% 필달!", OLD, glossary=[])
    assert e["tag"] == ""   # 제목 ※ 줄이 마감 얘기면 뺌


def test_bracket_star_heads_and_table():
    txt = ("★ 1/7(수) 현재 진척\n| 영업단 00.0 (비교 △0.0) |\n목금 0% 가이드\n"
           "[영업방향] 가 담보 플랜으로 올인!\n가 담보는 반복해서 보장합니다.\n"
           "| ① 업계비교 - 가 담보가 좋습니다 ② 플랜 - 보험료 2만원대 |\n")
    e = aa.entry_from_mail(date(2026, 1, 8), "x ※ 0% 목표", txt, glossary=[])
    assert e["title"] == "가 담보 플랜으로 올인!" and [s["no"] for s in e["steps"]] == ["①", "②"]
    assert e["intro"] == ["가 담보는 반복해서 보장합니다."] and "00.0" not in str(e)


def test_generic_head_keeps_only_sales_paragraphs():
    txt = ("# 아침열기 메시지\n - 지난달 마감이 끝났습니다.\n - 날짜별 계획을 세웠습니다.\n"
           "- 영업꺼리는 지난주 회의 때 정한 대로 가 상품 중심으로, 중고액 계약을 새로 찾아봅니다!\n")
    e = aa.entry_from_mail(date(2025, 5, 2), "x ※ 누계 0% 목표", txt, glossary=[])
    assert e["title"] == "오늘의 영업방향" and e["steps"][0]["points"] == ["영업꺼리는 지난주 회의 때 정한 대로 가 상품 중심으로, 중고액 계약을 새로 찾아봅니다!"]


def test_drops_award_and_guide_sentences():
    txt = ("1. 영업방향 : 가 담보 절판\n"
           "① 반복 보장\n 가 담보는 치료받을 때마다 반복해서 보장합니다. 이번 주 팀시상은 오늘 마감입니다.\n"
           " 오늘 4% 가이드 두고 챙겨봐 주십쇼.\n"
           "② 주간 시상 관리\n 20만원 해둔 RC님은 시상금이 달라집니다.\n"
           "③ 지금이 가장 저렴\n 다음 달부터 보험료가 오릅니다.\n 화이팅입니다.\n")
    e = aa.entry_from_mail(date(2026, 3, 2), "x", txt, glossary=[])
    assert [s["head"] for s in e["steps"]] == ["반복 보장", "지금이 가장 저렴"]
    assert e["steps"][0]["notes"] == ["가 담보는 치료받을 때마다 반복해서 보장합니다."]
    assert e["steps"][1]["notes"] == ["다음 달부터 보험료가 오릅니다."]


def test_paren_head_with_text_on_same_line():
    txt = ("■ 마감 현황\n(마감 리뷰)\n사업단 진척 0% 입니다.\n(행사)\n① 첫 행사\n② 둘째 행사\n"
           "(영업방향) 가 담보 한도 축소 확정\n다음 주부터 가 담보 한도가 줄어듭니다.\n지금이 가입할 마지막 주입니다.\n")
    e = aa.entry_from_mail(date(2025, 11, 5), "x", txt, glossary=[])
    assert e["title"] == "가 담보 한도 축소 확정"
    assert e["steps"][0]["points"] == ["다음 주부터 가 담보 한도가 줄어듭니다. 지금이 가입할 마지막 주입니다."]


def test_numbered_items_under_other_heading_keep_only_sales_items():
    txt = ("■ 마감 현황\n(관리 포인트)\n① 시상 도전군 관리\n도전군 관리 부탁드립니다.\n"
           "② 이슈 정리\n가 담보 연계 원복과 나 담보 한도 축소가 가장 아픕니다.\n")
    e = aa.entry_from_mail(date(2025, 10, 28), "x", txt, glossary=[])
    assert [x["head"] for x in e["steps"]] == ["이슈 정리"]


def test_merge_drops_days_without_direction():
    s = aa.merge({"days": [{"date": "2025-01-02", "channel": "전속", "title": "old"}]}, [], drop=[("2025-01-02", "전속")])
    assert s["days"] == []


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
    assert "['arch', '아침열기 칼럼']" in js and "['lib', '약관 찾기']" in js and "['col', '칼럼']" not in js


if __name__ == "__main__":
    for k, f in list(globals().items()):
        if k.startswith("test_"):
            f()
    print("보관함 테스트 통과")
