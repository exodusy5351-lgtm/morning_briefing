"""영업 방향·주제 반복 차단·오늘의 한 건 테스트 (네트워크·Gemini 호출 없음)
실행: python test_briefing_focus.py
"""
import json
import os
import tempfile
from datetime import date

import briefing_focus as bf

fails = []


def check(cond, msg):
    if not cond:
        fails.append(msg)


TODAY = date(2026, 12, 14)

# 1. 아침열기 원문(로컬 전용) -> 사전 주제 추출. 숫자·이름은 결과에 남지 않아야 함
raw = """[필독] 아침열기 (12/14, 월)
1. 이번 주 활동 안내
2. 5대수술비 굿바이 준비 - 수술비 보장 점검, 비관혈 수술 강조
3. 간병인지원일당 신규 안내"""
f = bf.parse_sales_focus(raw, today=TODAY)
names = [t["name"] for t in f["topics"]] if f else []
check(names and names[0].startswith("수술비"), f"원문 파싱 1순위가 수술비가 아님: {names}")
check(any(n.startswith("간병") for n in names), f"간병 주제 누락: {names}")

# 2. Apps Script가 커밋하는 키워드 전용 JSON -> 주제
f2 = bf.focus_from_topic_list({"date": "2026-12-14", "topics": ["수술비(비관혈·종수술비)", "치매·요양"]}, today=TODAY)
check(f2 and [t["name"] for t in f2["topics"]] == ["수술비(비관혈·종수술비)", "치매·요양"], "JSON 주제 매핑 실패")
q = bf.focus_queries(f2)
check(len(q) == 2 and q[0][0] == "sales_focus_1" and "-MOU" in q[0][1]["query"], "추가 검색어 생성 실패")
# 오래된 방향은 무시
f3 = bf.focus_from_topic_list({"date": "2026-12-01", "topics": ["치매·요양"]}, today=TODAY)
check(f3 and f3["stale"], "오래된 영업 방향이 stale 처리되지 않음")

# 3. 영업 방향 가산점
item = {"title": "로봇수술 336배 비싸…수술비 부담 커져", "summary": ""}
bonus = bf.tag_focus(item, f2)
check(bonus == bf.FOCUS_TITLE_BONUS and item["focus_hits"], f"제목 적중 가산점 오류: {bonus}")
item2 = {"title": "보건복지부 정책 발표", "summary": "장기요양 등급 기준이 바뀐다"}
check(bf.tag_focus(item2, f2) == bf.FOCUS_BODY_BONUS, "본문 적중 가산점 오류")

# 4. 주제 단위 반복 차단 (다른 매체가 쓴 같은 이야기)
history = [("2026-12-05", "희귀·중증난치질환 본인부담 10%→7%로 낮춘다 - 연합뉴스"),
           ("2026-12-03", "루닛, AI 유방암 진단 美 FDA 허가 - 한국경제")]
check(bf.find_repeat("중증난치·희귀질환 본인부담률 7% 인하…내년 시행 - 뉴시스", history), "같은 이야기 차단 실패(본인부담 인하)")
check(bf.find_repeat("루닛 AI 진단 FDA 승인 획득 - 매일경제", history), "같은 이야기 차단 실패(루닛)")
check(not bf.find_repeat("치매 간병비 월 300만원 시대…가족 부담 커져 - 조선일보", history), "다른 이야기를 잘못 차단")
check(not bf.find_repeat("실손보험 5세대 개편 내년 출시 - 머니투데이", history), "다른 이야기를 잘못 차단(실손)")

# 5. 오늘 날짜 기록은 주제 기억에서 제외 (같은 날 재실행 대비)
with tempfile.TemporaryDirectory() as d:
    kh = os.path.join(d, "kh.json")
    ru = os.path.join(d, "ru.json")
    json.dump({"2026-12-14": ["오늘 기사"], "2026-12-13": ["어제 기사"], "2026-11-20": ["오래된 기사"]},
              open(kh, "w", encoding="utf-8"), ensure_ascii=False)
    json.dump({"https://youtube.com/x": {"date": "2026-12-10", "title": "유튜브 영상"},
               "https://a.com/1": {"date": "2026-12-14", "title": "오늘 유튜브"}},
              open(ru, "w", encoding="utf-8"), ensure_ascii=False)
    titles = [t for _d, t in bf.load_topic_history(kh, ru, today=TODAY)]
    check(set(titles) == {"어제 기사", "유튜브 영상"}, f"주제 기억 기간/오늘 제외 오류: {titles}")

# 6. 오늘의 한 건 선택 + 템플릿 문구
all_data = {
    "hospital_cost": [
        {"title": "로봇수술 336배 비싸…수술비 부담 커져", "summary": "[서울=뉴시스] 홍길동 기자 = 같은 수술도 로봇으로 하면 비용이 336배까지 차이가 난다. 둘째 문장.",
         "link": "https://example.com/a", "source": "뉴시스", "category_id": "hospital_cost", "category_label": "병원비", "sales_score": 4},
        {"title": "로봇수술 비용 336배 차이 논란", "summary": "중복", "link": "https://example.com/b", "source": "X",
         "category_id": "hospital_cost", "category_label": "병원비", "sales_score": 9},
    ],
    "caregiving": [
        {"title": "치매 환자 장기요양 등급 받기 어려워져", "summary": "요양 등급 판정 기준이 강화된다.", "link": "https://example.com/c",
         "source": "Y", "category_id": "caregiving", "category_label": "간병", "sales_score": 2},
    ],
    "youtube": [{"title": "영상", "sales_score": 99}],
}
for its in all_data.values():
    for it in its:
        it.pop("focus_hits", None)
picks = bf.select_today_picks(all_data, f2)
pt = [p["title"] for p in picks]
check(len(picks) == 2, f"오늘의 한 건 2건이 아님: {pt}")
check(pt and "로봇수술" in pt[0], f"1순위가 영업방향 적중 기사가 아님: {pt}")
check(len(pt) < 2 or "치매" in pt[1], f"2순위에 같은 이야기가 들어감: {pt}")
check("영상" not in pt, "유튜브가 오늘의 한 건에 들어감")
fact = bf.key_fact(picks[0])
check("기자" not in fact and "뉴시스" not in fact, f"핵심 사실에 기자명/매체 머리가 남음: {fact}")

res = bf.build_pick_copy(picks, f2, llm=None, today=TODAY)
draft = res["morning_draft"]
check(res["engine"] == "template", "Gemini 없이 템플릿이 아님")
check(draft.startswith("★") and all(c in draft for c in "①②③④"), f"아침열기 초안 형식 오류:\n{draft}")
check(res["picks"][0]["sms"].startswith("고객님"), "고객 문자 첫 줄 오류")

# Gemini 응답이 형식에 맞으면 사용, 깨지면 템플릿 유지
good = json.dumps({"sms": ["고객님 안녕하세요, 로봇수술 비용 차이 기사 보셨나요? 보장 점검해 드릴게요.",
                           "고객님 안녕하세요, 장기요양 등급 기준이 바뀐다고 해요. 한번 확인해 보세요."],
                   "morning_draft": "★ 12/14 아침열기\n① 뉴스\n② 이유\n③ 화법\n④ 실천"}, ensure_ascii=False)
check(bf.build_pick_copy(picks, f2, llm=lambda p: good, today=TODAY)["engine"] == "gemini", "정상 Gemini 응답 미사용")
bad = bf.build_pick_copy(picks, f2, llm=lambda p: '{"sms": "x"}', today=TODAY)
check(bad["engine"] == "template" and bad["morning_draft"] == draft, "깨진 Gemini 응답이 템플릿을 덮어씀")
check(bf.build_pick_copy(picks, f2, llm=lambda p: (_ for _ in ()).throw(RuntimeError("quota")), today=TODAY)["engine"] == "template",
      "Gemini 예외 시 템플릿 대체 실패")

# 7. HTML: 복사 버튼, 이스케이프
picks[0]["title"] = "<script>alert(1)</script> 로봇수술"
html = bf.build_today_pick_html(bf.build_pick_copy(picks, f2, today=TODAY), f2)
check("today-pick" in html and html.count("tpCopy('") >= 3, "오늘의 한 건 HTML/복사 버튼 누락")
check("<script>alert(1)</script>" not in html, "제목 HTML 이스케이프 누락")
check(bf.build_today_pick_html(None, None) == "", "기사 없을 때 빈 문자열이 아님")

if fails:
    print(f"실패 {len(fails)}건")
    for m in fails:
        print(" -", m)
    raise SystemExit(1)
print("test_briefing_focus: 모두 통과")
