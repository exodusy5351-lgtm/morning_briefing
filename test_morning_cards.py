"""아침열기 카드 테스트 (네트워크·Gemini·브라우저 없음). 실행: python test_morning_cards.py
시험 글은 지어낸 예시다(실제 아침열기 원문은 공개 리포에 두지 않는다)."""
import json
import os
import tempfile
from datetime import date, timezone

import morning_cards as mc

fails = []


def check(cond, msg):
    if not cond:
        fails.append(msg)


SAMPLE = """수 신 : 지점장, 센터장
발 신 : 영업단
------------------------------
안녕하십니까! 영업단장입니다.

1. 마감 가이드
- 전일 9.9%, 본부 7위입니다. 오늘 3% 가이드 두고 챙겨 주십쇼.

2. 시상전략 : 팀 시상 관리
- 지금 10만원 해둔 RC님은 팀목표 달성 여부에 따라 시상금이 달라집니다.

3. 영업방향 : 치료는 길어지고, 남는 건 치료비입니다
- 신약이 나오면서 예전엔 절반만 낫던 병이 이제 90% 넘게 낫는 병이 됐습니다.
  치료가 길어질수록 치료비 부담은 커집니다.
- 그 신약 치료를 지금 우리 '특정 간·폐·신장질환 특정 약물치료비'가 보장합니다.
  매년 1회씩 반복해서 지급합니다.
  ① 급여 치료 기준입니다.
- 보험료는 과거 통계로 만들기 때문에 새 치료가 청구로 쌓이면 보험료 인상, 한도 축소가 따라옵니다.
- 오늘 고객 한 분께만 이렇게 말해 보시죠.
  "고객님, 요즘은 병을 못 고쳐서가 아니라 치료비가 없어서 못 고치는 시대입니다.
  이 보장은 치료받을 때마다 나옵니다."

이번 주 남은 이틀, 끝까지 붙여 봅시다.
영업단장 드림
"""

# 1. 영업방향만 떼기: 마감·시상 숫자는 빠져야 함
head, body = mc.direction_section(SAMPLE)
check(head == "치료는 길어지고, 남는 건 치료비입니다", f"소제목: {head!r}")
check("9.9%" not in body and "10만원" not in body and "시상금" not in body, "실적·시상 내용이 영업방향에 섞임")
check("90%" in body and "①" in body, "영업방향 본문이 잘림(① 항목에서 끊기면 안 됨)")
check("끝까지 붙여" not in body and "드림" not in body, "맺음말이 섞임")

# 2. 규칙 카드: 이슈·제안·화법, 담보 이름은 원문 그대로
spec = mc.rule_spec("전속", "[필독] 아침열기 (12/17, 목) ※ 반복보장 지금 팔아야 합니다!", head, body)
kinds = [c["kind"] for c in spec["cards"]]
check(kinds == ["이슈", "제안", "화법"], f"카드 종류: {kinds}")
offer = spec["cards"][1]
check(offer["benefits"] == ["특정 간·폐·신장질환 특정 약물치료비"], f"담보 이름: {offer['benefits']}")
check(spec["cards"][2]["quote"].startswith("고객님, 요즘은"), f"화법: {spec['cards'][2]['quote'][:20]}")
check(spec["title1"] == "치료는 길어지고," and spec["title2"] == "남는 건 치료비입니다", f"표지 제목: {spec['title1']}/{spec['title2']}")
check(spec["sub"] == "반복보장 지금 팔아야 합니다!", f"표지 한 줄: {spec['sub']}")

# 3. AI 문구 대조: 원문에 없는 숫자·담보는 버리고 규칙 카드 유지
def fake_llm(prompt):
    check("9.9%" not in prompt and "시상금" not in prompt, "AI 요청에 실적·시상 내용이 들어감")
    return json.dumps({
        "title1": "치료는 길어지고", "title2": "치료비는 남습니다", "sub": "반복 보장이 답",
        "issue": {"title1": "신약 시대", "title2": "치료비가 숙제", "insight": "치료가 길수록 부담",
                  "points": [{"head": "90% 넘게 낫는 병", "body": "신약 덕분"}, {"head": "완치율 99%", "body": "지어낸 숫자"}]},
        "offer": {"title1": "반복 보장", "title2": "제안하기", "target": [{"head": "만성질환 가족력", "body": "치료가 길 수 있음"}],
                  "benefits": ["특정 간·폐·신장질환 특정 약물치료비", "없는 담보 진단비"]},
        "talk": {"quote": "고객님, 요즘은 병을 못 고쳐서가 아니라 치료비가 없어서 못 고치는 시대입니다."}}, ensure_ascii=False)


ai = mc.ai_spec("전속", "[필독] 아침열기 ※ 반복보장", head, body, fake_llm, spec)
iss = ai["cards"][0]
check([p["head"] for p in iss["points"]] == ["90% 넘게 낫는 병"], f"원문에 없는 숫자 줄이 남음: {iss['points']}")
check(ai["cards"][1]["benefits"] == ["특정 간·폐·신장질환 특정 약물치료비"], f"없는 담보가 남음: {ai['cards'][1]['benefits']}")
check(ai["engine"] == "구글 AI", "AI 엔진 표시")
bad = mc.ai_spec("전속", "x", head, body, lambda p: "엉뚱한 답", spec)
check(bad is spec, "AI 응답이 깨지면 규칙 카드를 그대로 써야 함")

# 4. 카드 HTML·앱 기록 (PNG 대신 가짜 찍기)
shots = []


def fake_shot(pages, out_dir):
    names = [n for n, _ in pages]
    shots.extend(pages)
    return [os.path.join(out_dir, n + ".png") for n in names]


mc.CARD_LAYOUT = "multi"   # 예전 4장 방식(설정으로 되돌릴 수 있게 남겨 둠)
specs, pngs, rec = mc.make_cards({"전속": {"subject": "[필독] 아침열기 ※ 반복보장", "text": SAMPLE},
                                  "GA": {"subject": "[GA] 아침열기 ※ 독감", "text": SAMPLE}},
                                 date(2026, 12, 17), screenshot=fake_shot, out_dir="/tmp/achim_test")
check(len(pngs) == 8 and pngs[0].endswith("j_00_cover.png") and pngs[4].endswith("g_00_cover.png"), f"PNG 이름: {pngs}")
check(rec["cover"]["file"] == "j_00_cover.png" and len(rec["cards"]) == 7, f"앱 기록: {rec['cover']} {len(rec['cards'])}")
check(rec["cards"][3]["tag"] == "GA · 표지" and rec["cards"][0]["tag"] == "전속 · 이슈", f"태그: {[c['tag'] for c in rec['cards']]}")
check(all(c["link"] == "" for c in rec["cards"]), "아침열기 카드에 링크가 있으면 안 됨")
doc = dict(shots)["j_03_talk"]
check("고객님, 요즘은" in doc and mc.FOOTNOTE in doc and 'class="chan">전속' not in doc, "화법 카드 HTML")
check("9.9%" not in "".join(d for _, d in shots), "카드에 실적 숫자가 들어감")
shots.clear()
mc.CARD_LAYOUT = "one"
specs, pngs, rec = mc.make_cards({"전속": {"subject": "[필독] 아침열기 ※ 반복보장", "text": SAMPLE},
                                  "GA": {"subject": "[GA] 아침열기 ※ 독감", "text": SAMPLE}},
                                 date(2026, 12, 17), screenshot=fake_shot, out_dir="/tmp/achim_test")
check(len(pngs) == 2 and pngs[0].endswith("j_00_one.png") and pngs[1].endswith("g_00_one.png"), f"1매형 PNG: {pngs}")
check(rec["cover"]["file"] == "j_00_one.png" and [c["tag"] for c in rec["cards"]] == ["GA · 표지"], f"1매형 앱 기록: {rec}")
check("9.9%" not in "".join(d for _, d in shots), "1매형 카드에 실적 숫자가 들어감")
check(all(len(os.path.basename(p)) <= 44 for p in pngs), "파일 이름이 보관함 규칙(40자)보다 김")

# 5. 메일 구조 읽기(BODYSTRUCTURE): 첨부 영상·PPT는 건너뛰고 글자 부분만
bs = (b'* 12 FETCH (UID 99 BODYSTRUCTURE ((("TEXT" "PLAIN" ("CHARSET" "UTF-8") NIL NIL "BASE64" 1200 20 NIL NIL NIL)'
      b'("TEXT" "HTML" ("CHARSET" "UTF-8") NIL NIL "QUOTED-PRINTABLE" 9000 120 NIL NIL NIL) "ALTERNATIVE" ("BOUNDARY" "x") NIL NIL)'
      b'("APPLICATION" "OCTET-STREAM" ("NAME" {6}\r\nab.pptx) NIL NIL "BASE64" 9999999 NIL ("ATTACHMENT" ("FILENAME" "a.pptx")) NIL)'
      b' "MIXED" ("BOUNDARY" "y") NIL NIL))')
parts = mc.text_parts(mc._find_bodystructure(mc._tokens(bs)))
check([(p[0], p[1], p[3]) for p in parts[:2]] == [("1.1", "text/plain", "base64"), ("1.2", "text/html", "quoted-printable")], f"구조: {parts}")
check(parts[2][4] is True, f"첨부 표시: {parts[2]}")
check(mc.decode_part(b"7JWE7Lmo7Je06riw", "base64", "utf-8") == "아침열기", "base64 풀기")
check(mc.decode_part("아침".encode("cp949"), "8bit", "ks_c_5601-1987") == "아침", "ks_c_5601 풀기")
check(mc.html_to_text("<p>가</p><br>나&amp;다").split() == ["가", "나&다"], "HTML 글자 뽑기")
check(mc.subject_tagline("[필독] 아침열기 (12/17, 목) ※ 한 줄 ") == "한 줄", "제목 한 줄")

# 6. 영업 방향 주제 이름만 sales_focus.json에 (원문 없음)
with tempfile.TemporaryDirectory() as d:
    p = os.path.join(d, "f.json")
    check(mc.write_focus(date(2026, 12, 17), head, body, path=p), "주제 적기 실패")
    saved = json.load(open(p, encoding="utf-8"))
    check(saved["topics"] and saved["topics"][0] == "간·폐·신장 통합치료비" and set(saved) == {"date", "topics", "recent"} and all(set(e) == {"date", "topics"} for e in saved["recent"]), f"주제: {saved}")
    check(not mc.write_focus(date(2026, 12, 17), head, body, path=p), "같은 내용이면 다시 안 씀")

# 7. 카드 날짜 = 아침열기를 보낸 날 — 2026-12-22 승현님 '보낸 뒤 바로 띄우고, 안 쓴 날은 전날 것 유지'
from datetime import datetime as _dt
K = mc.KST
check(mc.show_day_for(_dt(2026, 12, 22, 8, 40, tzinfo=K)) == date(2026, 12, 22), "화 8:40 메일 → 화 카드")
check(mc.show_day_for(_dt(2026, 12, 21, 23, 50, tzinfo=K)) == date(2026, 12, 21), "밤 메일 → 그날")
check(mc.show_day_for(_dt(2026, 12, 21, 23, 50, tzinfo=timezone.utc)) == date(2026, 12, 22), "UTC 시각도 한국 날짜로")

import email as _email
def _h(subj, when, frm="boss@company.example"):
    return _email.message_from_string(f"Subject: {subj}\nFrom: {frm}\nDate: {when}\n\n")
hdrs = [(b"1", _h("[필독] 아침열기 (12/17) ※ 가", "Thu, 17 Dec 2026 08:31:00 +0900")),
        (b"2", _h("[필독] 아침열기 (12/18) ※ 나", "Fri, 18 Dec 2026 08:33:00 +0900")),
        (b"3", _h("[GA] 아침열기 (12/18)", "Fri, 18 Dec 2026 08:50:00 +0900")),
        (b"4", _h("[모닝브리핑] 12/21(월) 아침열기 카드", "Sun, 20 Dec 2026 18:50:00 +0900")),
        (b"5", _h("회의 안내", "Sat, 19 Dec 2026 10:00:00 +0900")),
        (b"6", _h("FW: [필독] 아침열기 (10/28, 화) ※ 옛 메일", "Sun, 20 Dec 2026 15:49:00 +0900", "me@naver.example")),
        (b"7", _h("RE: [필독] 아침열기 (12/18)", "Sun, 20 Dec 2026 16:00:00 +0900")),
        (b"8", _h("[필독] 아침열기 (10/30) .eml", "Sun, 20 Dec 2026 16:10:00 +0900"))]
got = mc.pick_mails(hdrs, date(2026, 12, 18))
check(set(got) == {"전속", "GA"} and got["전속"]["uid"] == b"2" and got["GA"]["uid"] == b"3", f"금요일 카드용 메일: {got}")
check(mc.pick_mails(hdrs, date(2026, 12, 17))["전속"]["uid"] == b"1", "목요일 카드 = 목 메일")
check(mc.pick_mails(hdrs, date(2026, 12, 21)) == {}, "월요일에 메일이 없으면 아무것도 안 고름(앱은 전날 카드 유지)")
check(mc.pick_mails(hdrs, date(2026, 12, 20)) == {}, "전달·답장·.eml 메일은 안 씀")
k1 = mc.source_key(got)
check(k1 == mc.source_key(dict(got)) and len(k1) == 16, "출처 표시는 같은 메일이면 같다")
check(k1 != mc.source_key({"전속": got["전속"]}), "GA 메일이 더해지면 출처 표시가 바뀐다(다시 만듦)")

# 1매형(한 장 카드): ★ 한 줄·①② 소제목·화법 소제목 아래 따옴표·□ 할 일을 그대로 쓴다 (예시 글은 지어낸 것)
_one_body = """오늘은 결론부터 말씀드립니다.
★ 예시 담보를 기가입 고객께 한 번 더 권해 주세요.
① 예시 소제목 하나입니다
- 흔히 "이건 예시 반론 문장입니다"라고 하십니다.
② 고객께는 두 마디면 됩니다
  · "예시 화법 첫째 문장입니다, 그렇죠?"
  · "예시 화법 둘째 문장으로 마무리합니다."
□ 예시 할 일 하나 (괄호는 뺌)
□ 예시 할 일 둘"""
_one = mc.one_page_spec({"title1": "예시 제목", "title2": "", "sub": "예시 제목 — 둘째 줄입니다", "cards": []}, _one_body)
check(_one["star"].startswith("예시 담보를"), f"★ 한 줄: {_one['star']}")
check(_one["flow"] == ["① 예시 소제목 하나입니다", "② 고객께는 두 마디면 됩니다"], f"오늘의 흐름: {_one['flow']}")
check(_one["quotes"] == ["예시 화법 첫째 문장입니다, 그렇죠?", "예시 화법 둘째 문장으로 마무리합니다."], f"화법은 화법 소제목 아래 것만: {_one['quotes']}")
check(_one["todo"] == ["예시 할 일 하나", "예시 할 일 둘"], f"오늘 할 일: {_one['todo']}")
check(_one["t2"] == "둘째 줄입니다", f"제목 둘째 줄: {_one['t2']}")
_pages = mc.render_one({"channel": "전속"}, _one, "12/24(목)", "achim")
check(len(_pages) == 1 and "fitbox" in _pages[0][1] and mc.ONE_PILL in _pages[0][1], "한 장짜리는 페이지 1개")
_rec = mc.day_record(date(2026, 12, 24), "12/24(목)", [{"channel": "전속", "title1": "예시", "title2": "", "sub": "", "cards": [{"kind": "이슈", "title1": "a", "title2": "b"}]}],
                     {mc.CHANNEL_FILE["전속"]: ["/tmp/achim_00_one.png"]})
check(_rec["cover"]["file"] == "achim_00_one.png" and _rec["cards"] == [], f"앱 기록: 한 장이 표지, 나머지 카드 없음 {_rec}")

# 9. 번호별 카드(①②③④ 한 장씩) — 2026-12-24 승현님 "1번, 2번, 3번, 4번을 카드 뉴스로"
_step_body = """예시 들어가는 말입니다.
① 예시 첫째 소제목
- 예시 암질심에서 급여 불발, 1회 약 3천만 원
- 예시 둘째 줄
② 예시 둘째 소제목
설명 한 줄
- 예시 생존기간 13.6개월 vs 8.3개월, 아직 비급여
- 예시 암질심 다시 나옴
③ 예시 셋째 소제목
- 예시 마지막 줄
맺음말 한 줄입니다.
맺음말 둘째 줄!"""
_st = mc.step_spec({"title1": "예시", "title2": "제목", "sub": "예시 ★ 한 줄"}, _step_body)
check(_st and [x["no"] for x in _st["steps"]] == ["①", "②", "③"], f"번호 나누기: {_st and _st['steps']}")
check(_st["intro"] == ["예시 들어가는 말입니다."] and _st["closing"] == ["맺음말 한 줄입니다.", "맺음말 둘째 줄!"], f"앞말·맺음말: {_st['intro']} {_st['closing']}")
check(_st["steps"][0]["points"] == ["예시 암질심에서 급여 불발, 1회 약 3천만 원", "예시 둘째 줄"] and _st["steps"][1]["notes"] == ["설명 한 줄"], "원문 문장 그대로")
check([w for w, _ in _st["steps"][0]["terms"]] == ["암질심", "급여"] and "암질심" not in [w for w, _ in _st["steps"][1]["terms"]], f"쉬운 풀이(앞 장에서 푼 말은 빼기): {[x['terms'] for x in _st['steps']]}")
check("비급여" in [w for w, _ in _st["steps"][1]["terms"]], "비급여 풀이")
check(mc.step_spec({}, "① 하나만\n- 줄") is None, "번호 1개면 번호별 아님")
_pg = mc.render_steps({"channel": "전속"}, _st, "12/24(목)", "achim")
check([n for n, _ in _pg] == ["achim_00_cover", "achim_01_step", "achim_02_step", "achim_03_step"], f"번호별 페이지: {[n for n, _ in _pg]}")
check("<b>약 3천만 원</b>" in _pg[1][1] and "쉬운 풀이" in _pg[1][1] and "맺음말 둘째 줄!" in _pg[3][1] and "fitbox" in _pg[2][1], "번호별 카드 내용")
check("12/23" not in mc._num_hl("어제(12/23)").replace("<b>", "") or "<b>12</b>" not in mc._num_hl("어제(12/23)"), "날짜는 굵게 안 함")
shots.clear()
mc.CARD_LAYOUT = "steps"
specs, pngs, rec = mc.make_cards({"전속": {"subject": "[필독] 아침열기 ※ 예시", "text": "3. 영업방향 : 예시\n" + _step_body}},
                                 date(2026, 12, 24), screenshot=fake_shot, out_dir="/tmp/achim_test")
check(len(pngs) == 4 and rec["cover"]["file"] == "j_00_cover.png" and [c["tag"] for c in rec["cards"]][0] == "전속 · ① 예시 첫째 소제목", f"번호별 앱 기록: {rec}")
shots.clear()
specs, pngs, rec = mc.make_cards({"전속": {"subject": "[필독] 아침열기 ※ 반복보장", "text": SAMPLE}},
                                 date(2026, 12, 17), screenshot=fake_shot, out_dir="/tmp/achim_test")
check(len(pngs) == 1 and pngs[0].endswith("j_00_one.png"), f"번호 없는 날은 한 장: {pngs}")

if fails:
    print(f"실패 {len(fails)}건")
    for m in fails:
        print(" -", m)
    raise SystemExit(1)
print("test_morning_cards: 모두 통과")


def test_redo_mail_forward_uses_original_date():
    import morning_cards as mc
    from datetime import date
    text = ("---------* Original Message* ---------\n*Sender* : 보낸이 <a@example.com>\n"
            "*Date* : 2026-12-31 08:41 (GMT+9)\n*Title* : [필독] 아침열기 (12/31, 목) ※ 예시\n\n본문")
    got = mc.redo_mail("FW: [필독] 아침열기 (12/31, 목) ※ 예시", text, date(2026, 12, 31), uid="abc")
    info = got["전속"]
    assert info["subject"] == "[필독] 아침열기 (12/31, 목) ※ 예시"
    assert (info["when"].month, info["when"].day, info["when"].hour, info["when"].minute) == (12, 31, 8, 41)
    assert info["text"] == text


def test_redo_mail_without_original_header_falls_back_to_day():
    import morning_cards as mc
    from datetime import date
    got = mc.redo_mail("[필독] 아침열기 (GA) 예시", "본문만", date(2026, 12, 31))
    assert list(got) == ["GA"]
    assert got["GA"]["when"].date() == date(2026, 12, 31) and got["GA"]["when"].hour == 9


def test_redo_needs_both_date_and_id(monkeypatch):
    import morning_cards as mc
    monkeypatch.setenv("MORNING_CARDS_DATE", "2026-12-31")
    monkeypatch.delenv("MORNING_CARDS_MSGID", raising=False)
    assert mc.main([]) == 1
