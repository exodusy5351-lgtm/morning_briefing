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
check("today-pick" in html and html.count("tpCopy('") >= 2, "오늘의 한 건 HTML/복사 버튼 누락")
check("tp-draft" not in html and "아침열기 초안" not in html and "①" not in html, "아침열기 초안이 공개 화면에 남아 있음")
check(bf.COMPLIANCE_RULES["notice"] in html, "고객 문자 예시 옆 준법 안내 문구 누락")
check("<script>alert(1)</script>" not in html, "제목 HTML 이스케이프 누락")
check(bf.build_today_pick_html(None, None) == "", "기사 없을 때 빈 문자열이 아님")

# 8. 고객 문자 준법 점검
check(bf.COMPLIANCE_RULES and bf.COMPLIANCE_RULES["groups"], "준법 기준 파일을 못 읽음")
for bad_text, group in [("삼성화재 간병인지원일당 특약이면 하루 15만원까지 보장됩니다.", "상품명·회사명"),
                        ("수술하시면 최대 2,000만 원까지 받으실 수 있어요", "보장 금액·보험료"),
                        ("다음 달부터 보험료가 오릅니다", "보장 금액·보험료"),
                        ("다른 보험사보다 저렴하게 갈아타실 수 있어요", "타사 비교·갈아타기"),
                        ("무조건 나오는 보장, 절판 전에 준비하세요", "단정·과장 표현"),
                        ("원금 보장에 수익률도 좋아요", "수익·원금 보장")]:
    hits = bf.compliance_hits(bad_text)
    check(any(g == group for g, _ in hits), f"준법 점검 누락({group}): {bad_text} -> {hits}")
for ok_text in ["위암 환자의 31%는 헬리코박터균에 감염돼 있다는 기사가 나왔어요.",
                "같은 갑상선암 로봇수술도 병원 따라 600만원부터 2500만원까지 차이가 난대요.",
                bf._DEFAULT_PITCH] + [t["pitch"] for t in bf.FOCUS_DICTIONARY] + list(bf._THEME_PITCH.values()):
    check(not bf.compliance_hits(ok_text), f"정상 문구를 잘못 걸러냄: {ok_text} -> {bf.compliance_hits(ok_text)}")

# 걸리는 Gemini 문자는 템플릿으로 교체, 제목이 걸리면 제목 없이
risky = json.dumps({"sms": ["고객님, 삼성화재 간병 특약은 하루 15만원까지 무조건 보장됩니다. 지금 가입하세요!",
                            "고객님 안녕하세요, 장기요양 등급 기준이 바뀐다고 해요. 한번 같이 확인해 보시면 좋아요."],
                    "morning_draft": "★ 12/14\n① a\n② b\n③ c\n④ d"}, ensure_ascii=False)
picks[0]["title"] = "로봇수술 336배 비싸…수술비 부담 커져"
g = bf.build_pick_copy(picks, f2, llm=lambda p: risky, today=TODAY)
check(not bf.compliance_hits(g["picks"][0]["sms"]) and "로봇수술" in g["picks"][0]["sms"], f"걸린 문자가 템플릿으로 안 바뀜:\n{g['picks'][0]['sms']}")
check("장기요양" in g["picks"][1]["sms"], "문제없는 Gemini 문자까지 바뀜")
brand = {"title": "AIG손해보험 재진단암 특약, 첫 진단이 전립선암이라면?", "summary": "재진단암 진단비는 2년 뒤부터 받을 수 있다.",
         "link": "https://e.com/x", "category_label": "상품·시장 동향", "sales_score": 9}
sms = bf.fallback_sms(brand, None)
check(not bf.compliance_hits(sms) and "AIG" not in sms and sms.startswith("고객님"), f"제목이 걸리는 기사 템플릿 문자 오류:\n{sms}")
# 제목이 걸리는 기사는 오늘의 한 건 순위에서 뒤로
p2 = bf.select_today_picks({"product_trend": [dict(brand)], "caregiving": [dict(all_data["caregiving"][0])]}, None, n=1)
check(p2 and "치매" in p2[0]["title"], f"상품명 기사가 오늘의 한 건 1순위로 뽑힘: {[x['title'] for x in p2]}")

# 9. 약한 기사 감점·탈락
award = {"title": "OO대병원, 보건복지부 평가 최우수 병원 선정돼", "summary": "", "sales_score": 4}
check(bf.quality_penalty(award) > 0 and not bf.passes_min_score(award), f"병원 수상 기사 미탈락: {award}")
fda = {"title": "루닛, AI 유방암 진단 美 FDA 허가 획득", "summary": "", "sales_score": 3}
check(bf.quality_penalty(fda) > 0 and not bf.passes_min_score(fda), f"해외 인허가 기사 미탈락: {fda}")
drug = {"title": "FDA 승인 항암 신약, 내년부터 건강보험 급여 적용", "summary": "", "sales_score": 4}
check(bf.quality_penalty(drug) == 0 and bf.passes_min_score(drug), "국내 급여 연결 기사를 감점함")
plain = {"title": "간병비 월 300만원 시대…가족 부담 커져", "summary": "", "sales_score": 4}
check(bf.quality_penalty(plain) == 0 and bf.passes_min_score(plain), "일반 기사를 감점함")
check("petition_min_agree" not in bf.QUALITY_RULES, "청원을 동의 수로 거르는 기준이 남아 있음")
rank_award = {"title": "순천향대서울병원 '간호·간병통합서비스 성과평가' 전국 1위", "summary": "", "sales_score": 3}
check(bf.quality_penalty(rank_award) > 0 and not bf.passes_min_score(rank_award), "병원 평가 1위 기사 미탈락")

# 11. 국회청원: 동의 수가 아니라 보험·의료·간병 관련성으로 선정 (2026-12-12 실제 목록 기준)
def _pet(sj, realm, agree, obj="", st="AGRE_PROGRS", end="2026-12-25"):
    return {"petitSj": sj, "petitRealmNm": realm, "agreCo": str(agree), "petitObjet": obj, "sttusCode": st, "agreEndDe": end}
pets = [
    _pet("전국 보험설계사 권익보호에 관한 청원", "재정/세제/금융/예산", 55545, "보험 판매수수료 분급제", st="CMIT_FRWRD", end="2027-01-01"),
    _pet("국민 생명 보호를 위한 마음건강심리사 및 마음건강상담사에 관한 법률 제정에 관한 청원", "보건의료", 4108, "자살률이 가장 높은 나라"),
    _pet("경기도 재가노인지원서비스 도비 예산 유지에 관한 청원", "복지/보훈", 1252, "도비 보조금 일몰"),
    _pet("지역가입자 건강보험료의 재산 부과제도 폐지에 관한 청원", "보건의료", 881, "보험료 부과기준"),
    _pet("도수치료 제도 개선에 관한 청원", "보건의료", 458, "실비 보험료는 비싸게 내고 있으나 병원치료혜택을 못받으므로", end="2026-12-13"),
    _pet("국가책임통합양육체계 구축 및 태아 생명권 완전 보장에 관한 청원", "보건의료", 393, "온 마을이 필요하다"),
    _pet("초기 알츠하이머병 치료제 레켐비의 건강보험 적용 요청에 관한 청원", "보건의료", 365, "알츠하이머병 환자와 가족"),
    _pet("소아·청소년 중증 아토피피부염 환자의 듀피젠트 건강보험 급여 기준 개선에 관한 청원", "보건의료", 288, "", end="2026-12-12"),
    _pet("LH 공공임대주택 입주민 안전 보장 촉구", "국토/해양/교통", 204, "폭력"),
    _pet("이미 끝난 실손보험 청원", "보건의료", 9000, "실손", end="2026-12-01"),
]
sel = bf.select_petitions(pets, "2026-12-12")
names = [p["petitSj"][:8] for p, *_ in sel]
check(len(sel) == bf.QUALITY_RULES["petition"]["max_items"], f"청원 선정 수 오류: {names}")
check(sel[0][0]["petitSj"].startswith("전국 보험설계사") and sel[0][3], f"5만 달성 설계사 청원이 맨 앞이 아님: {names}")
check(any("레켐비" in p["petitSj"] for p, *_ in sel) and any("듀피젠트" in p["petitSj"] for p, *_ in sel),
      f"급여화 청원(동의 1,000명 미만)이 빠짐: {names}")
check(not any(k in n for n in names for k in ("마음건강", "태아", "LH", "이미 끝난")), f"무관하거나 마감된 청원이 들어감: {names}")

# 12. 본문 없이 제목만 있을 때 핵심 보장 기사 살리기 (구글뉴스 링크는 본문을 못 읽음)
import briefing_agent as _ba
for t in ["실손보험 갈아타기 안내문 받았다면…가입자가 따져볼 세 가지", "[금상소] 암보험의 진화⋯진단비 넘어 치료·회복까지",
          "군산의료원, 간호·간병통합 병상 확대…간병비 걱정 '뚝'"]:
    check(_ba.evaluate_article_cot(t, "", hook=False)["adopted"], f"제목만으로 핵심 기사 탈락: {t}")
check(_ba.evaluate_article_cot("실손보험 갈아타기 안내문 받았다면…가입자가 따져볼 세 가지", "", hook=False)["category"] == "제도·정책 이슈",
      "실손 기사가 제도·정책으로 분류되지 않음")
for t in ["국가교육위, 국민의견 수렴 절차 간소화하는 고시 개정안 심의", "[투자 노하우] 연말 맞아 가계 고정지출과 보험료 점검 필요",
          "임신중지약 먹으려면 병원에 최소 세 번…건강보험도 안 돼"]:
    check(not _ba.evaluate_article_cot(t, "", hook=False)["adopted"], f"제목만 있는 무관 기사가 채택됨: {t}")

# 10. 기사 0건 탭 숨김
tabs = bf.build_tab_buttons([("hospital_cost", "질병·치료비 리얼리티"), ("hospital_cost", "질병·치료비 리얼리티"),
                             ("assembly_petition", "국회청원 (중증급여화)"), ("product_trend", "상품·시장 동향")])
check("filterCategory('reality'" in tabs and "filterCategory('market'" in tabs and "filterCategory('assembly_petition'" in tabs,
      f"기사 있는 탭 누락: {tabs}")
check("caregiving" not in tabs and "motivation" not in tabs and "policy" not in tabs and "youtube" not in tabs,
      f"기사 없는 탭이 보임: {tabs}")
check(bf.tab_counts([("hospital_cost", "질병·치료비 리얼리티")])["reality"] == 1, "탭 기사 수 오류")

# 11. 주력 담보(data/core_coverages.json): 설정 파일의 주제로 늘 가중, 아침열기와 겹치는 검색은 빼기
from datetime import date as _date
core = bf.load_core_coverages(today=_date(2026, 12, 20))   # 날짜를 고정해 'from' 붙은 주제가 아직 안 켜진 날로 본다
check(core and [t["name"] for t in core["topics"]] == ["간병인지원일당·간병", "간·폐·신장 통합치료비"], f"주력 담보 설정 읽기: {core}")
core21 = bf.load_core_coverages(today=_date(2026, 12, 21))
check(core21 and core21["topics"][0]["name"] == "비급여 암 통합치료비" and len(core21["topics"]) == 3, f"12/21부터 비통치 맨 앞: {core21}")
it = {"title": "투석 환자 치료비 부담 급증", "summary": ""}
b = bf.tag_core(it, core)
check(b == core["title_bonus"] and it["core_hits"] == ["간·폐·신장 통합치료비"] and it["core_first"], f"주력 담보 제목 가산: {b} {it}")
it2 = {"title": "요양병원 이야기", "summary": "간병비 부담"}
check(bf.tag_core(it2, core) > 0, "주력 담보 본문 가산 누락")
it3 = {"title": "자동차보험 손해율", "summary": "정비수가"}
check(bf.tag_core(it3, core) == 0 and it3["core_hits"] == [], "무관한 기사에 주력 담보 가산")
focus = bf.focus_from_topic_list({"topics": ["간병인지원일당·간병"]})
qs = bf.core_queries(core, focus)
check(len(qs) == 1 and "간·폐·신장" in qs[0][1]["label"], f"아침열기와 겹치는 주력 검색 제외 실패: {qs}")
with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8") as tf:
    tf.write('{"topics": []}')
check(bf.load_core_coverages(tf.name) is None, "빈 주력 담보 설정은 None이어야 함")
os.unlink(tf.name)

# 12/24 승현님 지적: 기부 기사가 '수술비' 낱말로 꼭 볼 3건 1번에 오름 / 1번 영업방향(비통치) 맨 앞 / 주소가 언론사 이름 자리에
check(bf.dropped_title({"title": "마창대교 운영사, 수술비 1000만 원 기탁"}), "기부·기탁 기사는 빼야 함")
check(not bf.dropped_title({"title": "로봇수술비 병원마다 4배 차이"}), "보통 수술비 기사는 남겨야 함")
_lead = bf.load_lead()
check(_lead and _lead["name"] == "비급여 암 통합치료비", f"1번 영업방향 설정: {_lead}")
_a = {"title": "억대 신약의 시대, 건강보험은 어디까지 책임져야 하나", "summary": ""}
check(bf.tag_lead(_a, _lead) == 2, "신약 기사는 1번 영업방향(제목)")
_b = {"title": "독감 유행 시작", "summary": "백신 접종 권고"}
check(bf.tag_lead(_b, _lead) == 0, "상관없는 기사는 1번 영업방향 아님")
_c = {"title": "가수 ○○, 항암 치료 중 근황", "summary": "", "sales_score": 5}
bf.quality_penalty(_c)
check(_c.get("weak") and bf.tag_lead(_c, _lead) == 0, "연예인 근황(감점)은 1번 영업방향 자리에 못 감")
import briefing_site as bs
_d = {"title": "학회 추계심포지엄서 로봇수술 비교", "summary": "", "sales_score": 9, "focus_hits": ["수술비(비관혈·종수술비)"], "category_label": "가"}
bf.quality_penalty(_d)
_e = dict(_a, sales_score=1, lead_hit=2, category_label="나")
_f = {"title": "간병비 사각지대", "summary": "", "sales_score": 3, "core_hits": ["간병인지원일당·간병"], "category_label": "다"}
_top = [it["title"] for _, it in bs.pick_top3({"hospital_cost": [_d, _e, _f]})]
check(_top[0] == _a["title"] and _top[-1] == _d["title"], f"꼭 볼 3건 순서(1번 영업방향 > 주력 > 감점 기사): {_top}")
import briefing_agent as ba
check(ba.clean_source_name("https://www.medicalworldnews.co.kr/") == "medicalworldnews.co.kr", "주소는 도메인으로")
check(ba.clean_source_name("https://www.seoulilbo.co.kr/", "서울일보") == "서울일보", "이름이 따로 있으면 이름으로")
check(ba.clean_source_name("동아일보") == "동아일보", "언론사 이름은 그대로")

if fails:
    print(f"실패 {len(fails)}건")
    for m in fails:
        print(" -", m)
    raise SystemExit(1)
print("test_briefing_focus: 모두 통과")
