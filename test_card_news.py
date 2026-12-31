"""카드뉴스(1단계) 테스트 — 네트워크·Gemini·브라우저 호출 없음
실행: python test_card_news.py
"""
import json
from datetime import datetime

import card_news as cn

fails = []


def check(cond, msg):
    if not cond:
        fails.append(msg)


quiet = lambda *_: None
TODAY = datetime(2026, 12, 15, 6, 0)
BODY = ("금융당국은 내년 1월부터 판매수수료를 4년에 나눠 지급하는 분급제를 시행한다. "
        "30년납 통합건강보험은 4년 누적 지급률이 월초보험료 대비 2,500% 수준으로 추정된다. "
        "20년납 상속종신은 2,090%, 5년납 단기납종신은 730%로 가장 낮다. "
        "환수 한도는 체결비용과 해약공제액 중 작은 금액으로 정해지며 2027년 1월 1일 신계약부터 적용된다. ") * 2

# 1. 숫자 검증
check(cn.number_ok("지급률 2,500%", BODY), "원문에 있는 숫자(2,500%)가 탈락")
check(not cn.number_ok("지급률 3,100%", BODY), "원문에 없는 숫자(3,100%)가 통과")
check(cn.number_ok("2027.1 시행", BODY), "2027년 1월 → 2027.1 표기가 탈락")
check(cn.number_ok("숫자 없는 문장", BODY), "숫자 없는 문장이 탈락")

# 2. 카드 검증: 없는 숫자 칸·줄은 빠지고, 제목에 없는 숫자가 있으면 카드째 제외
card = {"id": 1, "tag": "GA", "title1": "4년 분급 수수료,", "title2": "[[상품별 지급률]] 윤곽",
        "sub": "2,500% 수준", "insight": ["받는 시점이 달라집니다."],
        "stats": [{"value": "2,500%", "label": "통합건강", "note": "30년납"},
                  {"value": "9,999%", "label": "가짜", "note": ""}],
        "points": [{"head": "한도", "body": "2027년 1월 1일 신계약부터"},
                   {"head": "가짜", "body": "4,444억원 절감"},
                   {"head": "낮은 상품", "body": "단기납종신 730%"}]}
v = cn.verify_card(card, BODY, log=quiet)
check(v is not None, "정상 카드가 통째로 제외됨")
if v:
    check([s["value"] for s in v["stats"]] == ["2,500%"], f"가짜 숫자 칸이 남음: {v['stats']}")
    check(len(v["points"]) == 2, f"가짜 숫자 줄이 남음: {v['points']}")
    check(v["channel"] == "공통", "채널 기본값이 공통이 아님")
bad = dict(card, title1="지급률 3,300%,")
check(cn.verify_card(bad, BODY, log=quiet) is None, "제목에 없는 숫자가 있는 카드가 통과")

# 2-1. 부제 범위와 숫자 칸 모순 잡기 (예: 부제 700~2,390% / 숫자 칸 2,500%)
check(cn.range_conflicts(["월초보험료 대비 [[700~2,390%]] 수준"], [{"value": "2,500%"}, {"value": "730%"}]) == ["2,500%"],
      "범위 밖 숫자 칸을 못 잡음")
check(cn.range_conflicts(["700~2,390%"], [{"value": "730%"}, {"value": "11건"}]) == [], "범위 안 숫자를 모순으로 봄")
check(cn.range_conflicts(["25~35%"], [{"value": "70:30"}]) == [], "비율 표기를 모순으로 봄")
RBODY = BODY + " 상품별로는 월초보험료 대비 700~2,390% 수준이다." * 2
clash = dict(card, sub="월초보험료 대비 [[700~2,390%]] 수준", stats=card["stats"][:1])
vc = cn.verify_card(clash, RBODY, log=quiet)
check(vc is not None and vc["stats"] == [], f"범위와 모순인 숫자 칸만 빠져야 함: {vc and vc['stats']}")
ok = dict(card, sub="통합건강 [[2,500%]] 수준", stats=card["stats"][:1])
check(cn.verify_card(ok, RBODY, log=quiet) is not None, "모순 없는 카드가 제외됨")

# 3. build_spec: 본문 없는 기사는 카드로 안 만들고, 헤드라인은 검증, 표지 문구 보정
arts = [
    {"id": 1, "title": "4년 분급 지급률 윤곽", "body": BODY, "source": "보험저널", "date_dot": "2026.12.15", "link": "https://example.com/1", "tag": "GA"},
    {"id": 2, "title": "보장한도 가이드라인 2차 내년 1월", "body": "", "source": "보험저널", "date_dot": "2026.12.14", "link": "https://example.com/2", "tag": "제도"},
]
llm = {"cover": {"title1": "4년 분급 수수료,", "title2": "[[지급률]] 윤곽", "sub": "[[주요 뉴스 5가지]]",
                 "headlines": [{"id": 1, "tag": "GA", "text": "지급률 [[2,500%]]"},
                               {"id": 2, "tag": "제도", "text": "가이드라인 [[7차]]"},
                               {"id": 2, "tag": "제도", "text": "가이드라인 [[2차]], 내년 1월"}]},
       "cards": [card, dict(card, id=2)]}
spec = cn.build_spec(llm, arts, TODAY, log=quiet)
check(len(spec["cards"]) == 1, f"본문 없는 기사로 카드가 만들어짐: {len(spec['cards'])}")
texts = [h["text"] for h in spec["cover"]["headlines"]]
check(not any("7차" in t for t in texts), f"원문에 없는 헤드라인 숫자가 남음: {texts}")
check("주요 뉴스 2가지" in spec["cover"]["sub"], f"표지 기사 수 보정 안 됨: {spec['cover']['sub']}")
check(spec["cards"] and spec["cards"][0]["source_line"] == "출처 · 보험저널(2026.12.15)", "출처 줄 형식 다름")

# 4. Gemini를 못 쓴 날: 표지만, 기사 제목으로
spec2 = cn.build_spec(None, arts, TODAY, log=quiet)
check(not spec2["cards"] and len(spec2["cover"]["headlines"]) == 2, "Gemini 없을 때 표지 대체 실패")

# 5. HTML: 하이라이트·각주·브랜드, 숫자 칸 없으면 숫자 섹션 숨김
pages = cn.render_html_pages(spec)
check([n for n, _ in pages] == ["00_cover", "01_news"], f"페이지 이름 다름: {[n for n, _ in pages]}")
html_all = "".join(h for _, h in pages)
check(cn.CARD_FOOTNOTE in html_all, "내부 공유용 각주 누락")
check('class="hl"' in html_all and "[[" not in html_all, "[[강조]] 변환 실패")
no_stats = dict(spec["cards"][0], stats=[])
check("숫자로 보기" not in cn.render_news_card_html(no_stats, 1, 1), "숫자 칸이 없는데 섹션이 보임")

# 6. LLM 응답 파싱 (코드블록 감싸도 됨)
check(cn.parse_llm_json("```json\n" + json.dumps(llm) + "\n```")["cover"]["title1"] == "4년 분급 수수료,", "JSON 파싱 실패")

# 6-1. 리스트로 온 응답도 읽음
check(cn.parse_llm_json(json.dumps([llm]))["cover"]["title1"] == "4년 분급 수수료,", "리스트 응답 파싱 실패")
check(cn.parse_llm_json(json.dumps([card]))["cards"][0]["id"] == 1, "카드 배열 응답 파싱 실패")
check(cn.parse_llm_json("[1, 2]") is None, "엉뚱한 응답을 통과시킴")

# 6-2. 같은 사안 묶기·정부 보도자료 우선
ext = [
    {"title": "[단독] 4년 분급 상품별 수수료 지급률 윤곽", "source": "보험저널", "summary": "가", "link": "a"},
    {"title": "4년 분급 수수료 상품별 지급률 윤곽 나왔다", "source": "보험신보", "summary": "나나", "link": "b"},
    {"title": "현대해상 신임 사장 승진", "source": "한국보험신문", "summary": "", "link": "c"},
    {"title": "보험 판매수수료 개편 시행세칙 의결", "source": "금융위원회", "source_kind": "gov", "summary": "다", "link": "d"},
]
cs = cn.collect_candidates({}, ext)
check(cs[0]["source"] == "금융위원회", f"정부 보도자료가 먼저 오지 않음: {[c['source'] for c in cs]}")
check(any(c["source"] in ("보험신보·보험저널", "보험저널·보험신보") for c in cs), f"같은 사안 묶기 실패: {[c['source'] for c in cs]}")
check(len(cs) == 3, f"후보 수 다름: {len(cs)}")
check(not cn.same_story("현대해상 신임 사장 승진", "4년 분급 수수료 윤곽"), "다른 사안을 같다고 봄")

# 7. 공개 사이트 게시는 꺼져 있어야 함
check(cn.CARD_PUBLISH_SITE is False, "카드 공개 게시가 켜져 있음")

# 표지 제목 기사가 카드에서 빠지면 첫 카드 제목으로 (표지가 없는 카드를 가리키지 않게)
arts2 = [
    {"id": 1, "title": "4년 분급 지급률 윤곽", "body": BODY, "source": "보험저널", "date_dot": "2026.12.15", "link": "", "tag": "GA"},
    {"id": 3, "title": "동물병원 진료비 같은 동네도 4배", "body": "동물병원 진료비가 같은 시군구 안에서도 최대 4배 차이 난다. " * 8, "source": "보험저널", "date_dot": "2026.12.15", "link": "", "tag": "시장"},
]
llm2 = {"cover": {"title1": "4년 분급 수수료", "title2": "윤곽 드러난 총액", "sub": "분급 윤곽부터",
                  "headlines": [{"id": 1, "tag": "GA", "text": "4년 분급 윤곽"}, {"id": 3, "tag": "시장", "text": "진료비 [[4배]]"}]},
        "cards": [{"id": 3, "tag": "시장", "title1": "동물병원 진료비", "title2": "같은 동네도 4배", "sub": "최대 [[4배]]",
                   "insight": ["상담에 쓸 수 있습니다."], "stats": [{"value": "4배", "label": "격차", "note": ""}],
                   "points": [{"head": "격차", "body": "최대 4배"}, {"head": "공개", "body": "개별 공개"}]}]}
sp2 = cn.build_spec(llm2, arts2, __import__("datetime").datetime(2026, 12, 15), log=quiet)
check(sp2["cover"]["title1"] == "동물병원 진료비", f"표지 제목이 카드 없는 기사를 가리킴: {sp2['cover']['title1']}")
check("분급" not in sp2["cover"]["sub"], f"표지 부제가 카드 없는 기사를 가리킴: {sp2['cover']['sub']}")

# 영업 활용도: 질병·의료비 기사가 사회보험 통계·해외 동향보다 앞
check(cn.sales_score({"title": "독감 의심환자 유행기준 6배"}) > cn.sales_score({"title": "청년 고용보험 가입자 51개월째 감소세"}), "질병 기사가 고용보험 통계보다 뒤")
check(cn.sales_score({"title": "피지컬 AI 확산 일본 손보 전용보험"}) <= 0, "해외 업계 동향이 영업 기사로 분류됨")
cs = cn.collect_candidates({}, [{"title": t, "summary": "", "source": "보험저널"} for t in
     ["청년 고용보험 가입자 51개월째 감소세", "피지컬 AI 확산 일본 손보 전용보험", "독감 의심환자 유행기준 6배",
      "암 환자 5년 생존율 73%", "실손보험 비급여 본인부담 상향", "4년 분급 수수료 상품별 윤곽"]])
check(cs[0]["title"].startswith(("4년 분급", "실손")), f"영업 기사가 맨 앞이 아님: {cs[0]['title']}")
check(all("고용보험" not in c["title"] and "일본" not in c["title"] for c in cs), "영업 무관 기사가 후보에 남음")

# 2026-12-31 승현님: "엄한 뉴스가 많고 상품광고를 많이 끌고 온다"
promo_titles = ["진단비 낮췄다…한화손보, 간병 특화로 시장 공략 (영상+)",
                "라이나생명, 새해 상품 라인업 강화…달러종신 첫선",
                "흥국화재, 유병자 가입 문턱 낮추고 암 보장 넓혀",
                "DB손보, 온라인 전용 펫보험 선보여",
                "푸본현대생명, 항암치료 보장 새 암보험 선봬"]
for _t in promo_titles:
    check(cn.is_promo({"title": _t}), f"상품 홍보 기사를 못 걸러냄: {_t}")
for _t in ["금감원, 보험사 소집…새해 수수료·시책 점검",
           "해 바뀌어도 그대로인 보험금 한도…계약일 기준",
           "금감원, 흥국화재 판매수수료 과다 지급 과태료",
           "보험사 의료자문 남용 막는다…소비자 알 권리 확대"]:
    check(not cn.is_promo({"title": _t}), f"제도·보상 기사를 홍보로 봄: {_t}")
for _t in ["[인사] KB손해보험", "[보험주 마감시황] 대부분 하락", "삼성생명, 어린이 체육대회 개최",
           "한화손보, 이웃에 라면 쾌척", "NH농협손보 차기 대표 내정"]:
    check(cn.is_noise({"title": _t}), f"회사 소식을 못 걸러냄: {_t}")
check(cn.sales_score({"title": "수면 습관, 심혈관 위험 상승 연구", "source_kind": "medical"}) < 0, "연구성 의학 기사가 감점되지 않음")
pool = [{"title": t, "summary": "", "source": "보험저널", "link": f"l{i}"} for i, t in enumerate(promo_titles + [
    "새해부터 국민연금 보험료율 오른다",
    "보험금 한도는 계약일 기준…도수치료 한도 확인",
    "4년 분급 수수료테이블 공개…지급방식 여러 가지",
    "[인사] ABL생명"])]
cs = cn.collect_candidates({}, pool)
check(len(cs) == 3 and all(not cn.is_promo(c) for c in cs), f"홍보·인사 기사가 후보에 남음: {[c['title'] for c in cs]}")
# 최근 카드에 쓴 기사는 다시 안 씀
rk = {cn._link_key("l6")}
cs2 = cn.collect_candidates({}, pool, recent_keys=rk)
check(all(c["link"] != "l6" for c in cs2), "어제 카드 기사가 또 후보로 옴")
st = {"recent": cn.remember_card_links({}, datetime(2026, 12, 30), ["l6", "l7"])}
check(cn._link_key("l6") in cn.load_recent_keys(datetime(2026, 12, 31), status=st), "최근 카드 기록을 못 읽음")
check(not cn.load_recent_keys(datetime(2027, 1, 20), status=st), "오래된 카드 기록이 남음")
check("l6" not in json.dumps(st), "공개 리포에 기사 주소가 그대로 남음")
# 우리 회사 상품 기사는 남기되 하루 1건까지만 앞에
own = cn.collect_candidates({}, [{"title": "삼성화재, 반복 치료비 보장 새해 상품", "summary": "", "source": "보험저널"},
                                 {"title": "삼성화재, 새해 간병 특약 출시", "summary": "", "source": "보험저널"}])
check(len(own) == 2 and own[0]["title"].startswith("삼성화재"), "우리 회사 상품 기사가 빠짐")

check(cn._short_tag("질병·치료비 리얼리티") == "질병", "사이트 분류명을 짧은 태그로 못 바꿈")

# 사이트 기사(시간대 있음) + 업계지(시간대 없음) 섞여도 후보 정렬이 돼야 함 (시험 4에서 TypeError)
from datetime import datetime as _dt, timezone as _tz, timedelta as _td
mix = cn.collect_candidates(
    {"hospital_cost": [{"title": "암 치료비 본인부담 급증", "summary": "", "source": "연합뉴스", "datetime": _dt(2026, 12, 14, 9, tzinfo=_tz(_td(hours=9)))}]},
    [{"title": "독감 유행 6배", "summary": "", "source": "보험저널", "datetime": _dt(2026, 12, 14, 10)}])
check(len(mix) == 2 and mix[0].get("from_site"), f"시간대 섞인 후보 정렬 실패: {[c['title'] for c in mix]}")

# 2026-12-31 기준 변경: 의료 전문지 질병 기사는 치료비·보장과 이어질 때만 점수(통계·연구만이면 뒤로)
med = cn.collect_candidates({}, [
    {"title": "4년 분급 수수료 상품별 윤곽", "summary": "", "source": "보험저널", "source_kind": "press"},
    {"title": "뇌졸중 환자 10명 중 3명 재발", "summary": "", "source": "청년의사", "source_kind": "medical"}])
check(med and med[0]["source"] == "보험저널", f"치료비와 무관한 질병 기사가 제도 기사보다 앞: {[c['title'] for c in med]}")
med2 = cn.collect_candidates({}, [
    {"title": "임플란트 수명 늘리는 관리법", "summary": "", "source": "메디컬투데이", "source_kind": "medical"},
    {"title": "희귀·중증질환 본인부담률 7% 인하", "summary": "", "source": "청년의사", "source_kind": "medical"}])
check(med2 and med2[0]["title"].startswith("희귀"), f"본인부담 제도 기사가 앞에 오지 않음: {[c['title'] for c in med2]}")
import json as _j
_src = _j.load(open("data/card_sources.json", encoding="utf-8"))
check(all(s.get("keep_words") for s in _src["sources"] if s.get("kind") == "medical"), "의료 전문지에 keep_words 없음")

# 신의료기술 + 비급여·실손 연결 기사는 일반 업계 기사보다 앞에
nt = cn.collect_candidates({}, [
    {"title": "4년 분급 수수료 상품별 윤곽", "summary": "", "source": "보험저널", "source_kind": "press"},
    {"title": "혁신의료기술 선진입 3건 통과…비급여로 바로 쓴다", "summary": "실손 보장 여부 관심", "source": "청년의사", "source_kind": "medical"}])
check(nt and "혁신의료기술" in nt[0]["title"], f"신의료기술 기사가 앞에 오지 않음: {[c['title'] for c in nt]}")
check(cn.sales_score({"title": "신의료기술평가 통과", "summary": "비급여 진료 가능"}) > cn.sales_score({"title": "신의료기술평가 통과", "summary": ""}), "신의료기술+보장 연결 가점 없음")

# 사이트(briefing_agent): 신의료기술 기사가 제목만으로도 채택되고, 영업 점수가 0보다 커야 최종 컷을 넘는다
import briefing_agent as _ba
for _t in ["선진입 허용한 신의료기술, 정식 평가에 발목 잡히나", "무릎 골관절염 열응고술 등 2건 신의료기술 인정"]:
    check(_ba.evaluate_article_cot(_t, "", hook=False)["adopted"], f"신의료기술 기사 탈락: {_t}")
    check(_ba.calculate_sales_relevance_score({"title": _t, "summary": "", "insight": ""}) > 0, f"신의료기술 기사 점수 0: {_t}")
check(not _ba.evaluate_article_cot("AI 반도체 기술 수출 확대", "", hook=False)["adopted"], "무관한 기술 기사가 채택됨")
check(_ba.validate_theme_domain("new_medtech", "암 치료비 부담") is False, "신의료기술 분야에 일반 기사가 섞임")

# 카드 0장인 날: 표지 PNG를 만들지 않고 실패 안내 메일(이유·후보 링크)만 보내며, 기사 줄여 한 번 더 요청한다
_calls = []
def _fail_llm(prompt):
    _calls.append(len(prompt))
    return None
_fail_llm.last_error = "구글 AI 서버 응답 지연(504)"
_sent = {}
_orig_fail, _orig_cards, _orig_shot, _orig_fetch = cn.send_failure_mail, cn.send_cards_mail, cn.screenshot_pages, cn.fetch_full_article
cn.send_failure_mail = lambda spec, arts, reason, retry_note="", dry_run=False: _sent.update(reason=reason, n=len(arts), note=retry_note,
                                                                                         text=cn.failure_mail_text(spec, arts, reason, retry_note))
cn.send_cards_mail = lambda *a, **k: _sent.update(cover=True)
cn.screenshot_pages = lambda pages, out: _sent.update(png=True) or []
cn.fetch_full_article = lambda url, resolver=None: BODY * 4
_topics = ["암 치료비 부담", "뇌졸중 환자 증가", "치매 간병비", "독감 유행 경보", "실손 청구 간소화", "심근경색 사망률", "투석 환자 의료비", "폐렴 입원 증가"]
_extra = [{"title": f"{_topics[i]} 통계 발표", "summary": BODY, "link": f"https://example.com/{i}", "source": "보험저널",
           "datetime": TODAY, "category_label": "질병", "source_kind": "press"} for i in range(8)]
_r = cn.make_daily_cards({}, TODAY, llm_call=_fail_llm, extra_items=_extra, out_dir="/tmp/_cn_fail", log=quiet,
                         retry_note="다음 실행 때 다시")
check(_r is not None and _r["pngs"] == [] and not _r["spec"]["cards"], "카드 0장인데 결과가 PNG를 가짐")
check("cover" not in _sent and "png" not in _sent, "카드 0장인데 표지 메일·PNG를 만듦")
check(_sent.get("reason") == "구글 AI 서버 응답 지연(504)", f"실패 이유가 메일에 안 들어감: {_sent.get('reason')}")
check(len(_calls) == 2 and _calls[1] < _calls[0], f"실패 후 기사 줄인 재요청이 없음: {_calls}")
check("https://example.com/0" in _sent.get("text", "") and "다음 실행 때 다시" in _sent.get("text", ""), "실패 메일에 링크·재시도 안내 없음")
cn.send_failure_mail, cn.send_cards_mail, cn.screenshot_pages, cn.fetch_full_article = _orig_fail, _orig_cards, _orig_shot, _orig_fetch

if fails:
    print("실패:")
    for m in fails:
        print(" -", m)
    raise SystemExit(1)
print("카드뉴스 테스트 통과")
