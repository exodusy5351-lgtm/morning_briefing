"""브리핑 필터·화법 회귀 테스트 — 실제 운영에서 겪은 오탐/미탐 사례 모음.
실행: python test_briefing_filters.py  (네트워크·Gemini 호출 없음)
"""
import contextlib
import io
import sys
import urllib.error
import json
import os

sys.argv = [sys.argv[0], "--dry-run", "--no-gemini"]
with contextlib.redirect_stdout(io.StringIO()):
    import briefing_agent as b
import google.genai as genai_mod


def adopted(title, body=""):
    with contextlib.redirect_stdout(io.StringIO()):
        return b.evaluate_article_cot(title, body, hook=False)["adopted"]


def score(title):
    return b.calculate_sales_relevance_score({"title": title, "summary": ""})


fails = []

# 1. 영업에 쓸 수 있는데 체크리스트 1개 적중으로 탈락하던 기사 (2026-09-15 실행 로그)
MUST_ADOPT = [
    "똑같은 수술도 로봇이 하면 336배 비싸",
    "“절개·봉합은 단순처치 아닌 수술”…법원, 심평원 ‘비급여 환불’ 취소",
    "첫째 제왕절개 안 알렸다고 둘째 태아보험 해지?…금감원 제동",
    "대학병원 진단에도 의료자문 요구…금감원, 보험사 과잉 자문 '제동'",
    "할인받은 진료비, 실손보험에서 받을 수 있을까?",
    "\"체외충격파 '주 1회', 꼭 7일 간격 아니다\"…금감원, 보상기준 안내",
    "간병비 줄이는 '에이지테크', 연금 장수위험은 키울 수 있다",
    "가족 간병은 못 받는다?…문턱 높인 간병보험",
    "[은지 아빠의 인생 2막 준비학교] 100세 시대의 그늘… 폭증하는 간병비 ②",
    "“하지정맥류 입원 불필요?”…실손 심사 강화에 의료계 반발",
    "방광암 치료환경 변화 '성큼'…'키트루다+파드셉', 약가 협상 타결",
]
for t in MUST_ADOPT:
    if not adopted(t):
        fails.append(f"미탐(채택돼야 함): {t}")
    elif score(t) <= 0:
        fails.append(f"점수 0 이하(최종 컷에서 탈락): {t}")

# 2. 영업과 무관한데 통과했거나 통과할 뻔한 기사 (과거 사고 사례 포함)
MUST_REJECT = [
    "상반기 車보험 총손익 37.7%↓…보험손익 6년만 적자전환",
    "車보험료 올랐는데 1848억 적자…‘나이롱환자’ 잡으면 내려갈까",
    "부산 배달·대리기사 산재보험료 부담 줄인다…본인부담 80% 지원",
    "보험업계, 예보료율 최대 3배 인상안에 ‘반발’...“IFRS17 반영해야”",
    "고흥군, 저소득 어르신 틀니·임플란트 본인부담금 지원 확대",
    "사우디, 국가 재보험사 설립 추진…지정학적 리스크 대응",
    "금감원 임직원, 6년간 주식투자 규정 위반 147명 적발...징계는 단 4명",
    "'제식구 감싸기' 비판 부른 금감원… 주식투자 위반 징계 고작 2.7%",
    "정책금융기관 기후금융 42조원 공급 … 연간 목표 74% 달성",
    "동의대 학생팀, 가족간병 보험 개선안으로 전보련서 금감원장상 “보험은 삶의 질을 높이는 산업”",
]
for t in MUST_REJECT:
    if adopted(t):
        fails.append(f"오탐(탈락해야 함): {t}")

# 3. 스마트 파서 화법
h = b.generate_smart_fact_hook("상반기 車보험 총손익 37.7%↓…보험손익 6년만 적자전환", "", "상품·시장 동향")
if "(7%)" in h or "절판" in h:
    fails.append(f"화법: 소수점 절단/무관한 절판 문구: {h}")
h1 = b.generate_smart_fact_hook("에트카마, 유방암 1차 치료 3상 실패…ESR1 변이 조기 전환은 ‘유효’", "", "질병·치료비 리얼리티")
h2 = b.generate_smart_fact_hook("바이오엔테크 폐암 신약, 생존기간 18.5개월…표준치료 크게 앞서", "", "질병·치료비 리얼리티")
if h1 == h2 or "유방암" not in h1 or "폐암" not in h2:
    fails.append(f"화법: 서로 다른 기사가 같은 문장/병명 누락: {h1} | {h2}")
if "136만 원" not in b.generate_smart_fact_hook("226만 명이 평균 136만 원 돌려받아", "", "질병·치료비 리얼리티"):
    fails.append("화법: 금액 언급 누락")
h = b.generate_smart_fact_hook("신약 허가받아도 건보 적용까지 2년…\"8개월로 줄여야\"", "", "제도·정책 이슈")
if "보험금 청구" in h or "심사" in h:
    fails.append(f"화법: 급여 기사에 심사 문구: {h}")
h = b.generate_smart_fact_hook("똑같은 수술도 로봇이 하면 336배 비싸", "로봇수술 특약", "상품·시장 동향")
if "수술" not in h:
    fails.append(f"화법: 수술비 기사에 무관한 상품 문구: {h}")
cg = {b.generate_smart_fact_hook(t, "", "간병·돌봄 대란") for t in ["간병 기사 A", "간병 기사 B", "간병 기사 C"]}
if len(cg) < 3:
    fails.append(f"화법: 같은 카테고리 카드끼리 문장 중복: {cg}")
t = "“하지정맥류 입원 불필요?”…실손 심사 강화에 의료계 반발"
with contextlib.redirect_stdout(io.StringIO()):
    cat = b.evaluate_article_cot(t, "", hook=False)["category"]
if cat != "제도·정책 이슈":
    fails.append(f"분류: 실손 심사 강화 기사가 {cat}")
if "실손 관련 새 치료" in b.generate_smart_fact_hook(t, "", "질병·치료비 리얼리티"):
    fails.append("화법: 병명이 아닌 단어가 치료 화법 주어로 쓰임")
for cat in ["간병·돌봄 대란", "제도·정책 이슈", "시즌·이슈", "상품·시장 동향", "기타"]:
    if not b.generate_smart_fact_hook("간병비 월 400만원 시대", "", cat):
        fails.append(f"화법: 빈 문장 ({cat})")

# 4. 유튜브 스마트 요약
with contextlib.redirect_stdout(io.StringIO()):
    yt1 = b.analyze_youtube_video(
        "암 진료비 지원받는 7가지 방법ㅣ문용화 교수님 1부ㅣ닥터딩요",
        '문용화 교수님 채널 : https://www.youtube.com/@KO-CANCER/videos "암을 이겨내는 사람들의 비밀 책" 구매 링크 교보문고: ...',
        "닥터딩요")["summary"]
    yt2 = b.analyze_youtube_video(
        "6천만원짜리 전기택시인데 보험료 236만원… 이게 가능합니다",
        "개인택시 사보험, 도대체 얼마나 차이가 날까요? 이번 영상에서는 말로만 “보험료가 내려갑니다”라고 설명하지 않습니다.",
        "이영민의 개인택시")["summary"]
if "http" in yt1 or "구매 링크" in yt1 or "(7, 1)" in yt1:
    fails.append(f"유튜브: 설명란 홍보문구/무의미 숫자 노출: {yt1}")
if "6천만원" not in yt2 or "236만원" not in yt2 or "차이가 날까요" not in yt2:
    fails.append(f"유튜브: 수치/설명 문장 누락: {yt2}")


# 5. Gemini 재시도(503 1번 후 성공, 재시도는 1번까지) + 서킷 브레이커
class _Resp:
    text = '{"ok": 1}'


class _FakeClient:
    calls = 0

    def __init__(self, **kw):
        self.models = self

    def generate_content(self, **kw):
        _FakeClient.calls += 1
        if _FakeClient.calls < 2:
            raise RuntimeError("503 UNAVAILABLE")
        return _Resp()


orig_client, orig_sleep = genai_mod.Client, b.time.sleep
genai_mod.Client, b.time.sleep = _FakeClient, (lambda s: None)
try:
    with contextlib.redirect_stdout(io.StringIO()):
        if b.gemini_generate("k", "p").text != '{"ok": 1}' or _FakeClient.calls != 2:
            fails.append(f"Gemini: 503 재시도 실패 (호출 {_FakeClient.calls}회)")
        _FakeClient.calls = -100  # 이후 계속 실패
        for _ in range(b.GEMINI_BREAKER_LIMIT):
            try:
                b.gemini_generate("k", "p")
            except Exception:
                pass
        before = _FakeClient.calls
        try:
            b.gemini_generate("k", "p")
        except RuntimeError as e:
            if "서킷" not in str(e) or _FakeClient.calls != before:
                fails.append("Gemini: 서킷 브레이커 미동작")
finally:
    genai_mod.Client, b.time.sleep = orig_client, orig_sleep
    b._GEMINI_FAIL_STREAK[0] = 0

# 6. 금감원 게시판 파싱·필터·화법 (실제 목록 HTML 구조 그대로)
SAMPLE = """<tbody>
<tr><td class="num"> 20880 </td><td class="title"><a href="/fss/bbs/B0000188/view.do?nttId=230052&menuNo=200218&pageIndex=1">풍성해야 할 한가위, ‘가짜 투자’에 눈물 흘리지 않으려면「</a></td><td>민생침해대응총괄국</td><td> 2026-09-21 </td><td>x</td></tr>
<tr><td class="num"> 20879 </td><td class="title"><a href="/fss/bbs/B0000188/view.do?nttId=230051&menuNo=200218&pageIndex=1">무료 강연, 박람회에서 보험 가입 시 소비자 유의사항</a></td><td>소비자피해예방국</td><td> 2026-09-21 </td><td>x</td></tr>
<tr><td class="num"> 20870 </td><td class="title"><a href="/fss/bbs/B0000188/view.do?nttId=229239&menuNo=200218&pageIndex=1">2026년 제49회 보험계리사 및 손해사정사 최종 합격자 발표</a></td><td>보험감독국</td><td> 2026-09-18 </td><td>x</td></tr>
</tbody>"""
rows = b.parse_fss_board(SAMPLE)
if len(rows) != 3 or rows[1] != ("230051", "무료 강연, 박람회에서 보험 가입 시 소비자 유의사항", "소비자피해예방국", "2026-09-21"):
    fails.append(f"금감원: 목록 파싱 실패 {rows}")
elif rows[0][1].endswith("「"):
    fails.append(f"금감원: 제목 끝 여는 괄호 미제거 {rows[0][1]}")
else:
    keep = [b.fss_relevant(r[1]) for r in rows]
    if keep != [False, True, False]:
        fails.append(f"금감원: 관련성 필터 오류(가짜투자/보험가입유의/계리사합격 = F,T,F 기대) {keep}")
if "유의사항" not in b.fss_hook(rows[1][1], "보도자료") or "소비자경보" not in b.fss_hook("보험 사칭 주의", "소비자경보"):
    fails.append("금감원: 화법 분기 오류")

# 7. 빈출 키워드: 라벨 매칭 + 최근 30일 창 계산 (경계일 포함, 30일 초과분 제외)
lbl = b.trend_labels("소세포폐암 신약 급여 적용 …간병비 급증, CAR-T 치료제")
if not {"암", "신약", "급여 적용", "간병", "CAR-T"} <= set(lbl) or "치매·요양" in lbl:
    fails.append(f"키워드: 라벨 매칭 오류 {lbl}")
from datetime import date
hist = {"2026-09-21": ["신약 급여 적용"], "2026-08-23": ["간병비 폭증"], "2026-08-22": ["간병 지옥", "간병 파산"]}
top = b.top_keywords(hist, date(2026, 9, 21), days=30, n=5)
if ("간병", 1) not in top or any(k == "간병" and c > 1 for k, c in top):
    fails.append(f"키워드: 30일 창 경계 오류(8/23은 포함, 8/22는 제외) {top}")
if top[0] != ("간병", 1) or top[1][0] != "급여 적용":
    fails.append(f"키워드: 정렬(건수 내림차순, 동률은 가나다순) 오류 {top}")
if b.build_trend_html([]) != "" or "<b>1</b>암<em>50</em>" not in b.build_trend_html([("암", 50)]):
    fails.append("키워드: 티커 HTML 오류")

# 8. 금감원 공식 자료와 같은 사건의 뉴스 기사 판별
b.FSS_TITLES[:] = ["무료 강연, 박람회에서 보험 가입 시 소비자 유의사항"]
SAME = ["무료 강연 뒤 보험 청약…금감원, 암행점검 강화",
        "“케이크 무료 강연이라더니 종신보험 권유”…금감원, 불건전 보험영업 경고",
        "박람회서 보험 가입했다면…금감원 “무료 강연 영업 주의”"]
DIFFERENT = ["실손보험 청구 간소화 시행…금감원 소비자 유의사항 안내",   # 일반어만 겹침
             "무료 진료 봉사 나선 병원",                                  # 고유어 1개만 겹침
             "박람회 참가 보험사 늘었다",                                 # 고유어 1개만 겹침
             "폐암 신약 급여 적용 논의"]
for t in SAME:
    if not b.fss_overlap(t):
        fails.append(f"금감원 중복: 같은 사건인데 통과 {t}")
for t in DIFFERENT:
    if b.fss_overlap(t):
        fails.append(f"금감원 중복: 다른 기사가 제외됨 {t}")
b.FSS_TITLES[:] = ["금감원, 실손보험 유의사항 안내"]  # 고유어가 1개뿐이면 오탐 위험 -> 판별하지 않음
if b.fss_overlap("실손보험 청구 급증, 금감원 대책"):
    fails.append("금감원 중복: 고유어 1개짜리 공식 자료로 뉴스를 제외함")
b.FSS_TITLES.clear()

# 9. 타사·타업권 상품 홍보 기사는 홍보로 판별(=최종 제외), 정책·삼성화재·일반 기사는 오탐 없음
def promo(t):
    with contextlib.redirect_stdout(io.StringIO()):
        return b.evaluate_article_cot(t, "", hook=False)["is_promo"]

for t in ["“보험료 0원으로 내 자산 지킨다”…수협, Sh디지털안심공제 출시",
          "흥국화재, 주행거리 할인 특약 개편···최대 48% 상향",
          "NH농협손보, 암 진단비 3천만원 신규 암보험 출시…가입 이벤트",
          "OO저축은행, 실손 연계 신상품 출시",
          "[이달의 신상품] 삼성생명, ‘팩 건강보험 케어’ 출시…최대 67만원 보상",   # 삼성생명은 타사(삼성화재만 자사)
          "[이달의 신상품] 새 암보험 출시…진단비 최대 3천만원"]:               # 대괄호 태그만 있어도 홍보
    if not promo(t):
        fails.append(f"홍보: 타사 상품 홍보인데 통과 {t}")
for t in ["삼성화재, 신규 암보험 출시",                                  # 자사 상품은 홍보 아님
          "실손보험 4세대 개편…금감원 소비자 유의사항 안내",              # 회사명 없는 제도 기사
          "건강보험 산정특례 개편 논의"]:
    if promo(t):
        fails.append(f"홍보: 홍보가 아닌 기사를 홍보로 오판 {t}")
for t in MUST_ADOPT:                                                     # 채택돼야 하는 기사가 홍보로 뒤바뀌지 않았는지
    if promo(t):
        fails.append(f"홍보: 기존 채택 기사가 홍보로 오판됨 {t}")

# 10. 지자체(군·시·구·도) 예산·시설·복지 기사는 CoT 단계에서 차단 (수집 단계와 같은 목록을 공유)
for t in ["[단독]단양군립노인요양병원, 새 수탁업체 한 달 만에 간병비 22% 인상…군민 부담 키우고 군비로 메우나",
          "순천시, 치매 어르신 간병비 지원 확대",
          "경기도, 요양병원 간병비 지원 시범사업 확대…도민 부담 줄인다",
          "제주도 도민 대상 암 치료비 지원 확대",
          "충남도립 요양병원 간병비 인상…도비 투입 논란"]:
    if adopted(t):
        fails.append(f"지자체: 지자체 기사가 통과 {t}")
    # "○○시/군/구" 이름만 있는 기사는 CoT 정규식이 막고, 수집 단계 함수는 키워드·도 이름을 본다 (역할 분담)
    if not t.startswith("순천시") and not b.is_local_gov_news(t):
        fails.append(f"지자체: 수집 단계 판별이 놓침 {t}")
for t in ["실손보험 4세대 전환 앞두고 경기도 소재 병원 비급여 실태 점검",   # 도 이름만 있고 지원 표현 없음
          "간병비 부담에 가입 늘어…삼성화재 간병인 특약 출시"]:
    if b.is_local_gov_news(t):
        fails.append(f"지자체: 일반 기사를 지자체 기사로 오판 {t}")

# 11. 구글 뉴스 RSS 일시적 실패(503) 재시도: 첫 시도 실패 -> 재시도 성공하면 카테고리가 유실되지 않아야 함
_RSS_XML = ('<?xml version="1.0"?><rss><channel><item><title>테스트 기사 - 실손</title>'
            '<link>https://news.google.com/rss/articles/x</link>'
            '<pubDate>Wed, 30 Sep 2026 01:00:00 GMT</pubDate>'
            '<source url="https://t">t</source></item></channel></rss>').encode("utf-8")

class _FlakyResp:
    def __init__(self, data):
        self._data = data
    def read(self):
        return self._data
    def __enter__(self):
        return self
    def __exit__(self, *a):
        return False

_calls = {"n": 0}

def _flaky_urlopen(req, timeout=None, context=None):
    _calls["n"] += 1
    if _calls["n"] == 1:
        raise urllib.error.HTTPError(req.full_url, 503, "Service Unavailable", None, None)
    return _FlakyResp(_RSS_XML)

_orig_urlopen, _orig_sleep = b.urllib.request.urlopen, b.time.sleep
b.urllib.request.urlopen, b.time.sleep = _flaky_urlopen, (lambda s: None)
try:
    with contextlib.redirect_stdout(io.StringIO()):
        result = b.fetch_category_news("silson", b.CATEGORIES["silson"], limit=5)
    if _calls["n"] < 2:
        fails.append(f"RSS 재시도: 재시도가 실제로 일어나지 않음 (호출 {_calls['n']}회)")
finally:
    b.urllib.request.urlopen, b.time.sleep = _orig_urlopen, _orig_sleep

_calls["n"] = -100  # 항상 503

def _always_fail(req, timeout=None, context=None):
    raise urllib.error.HTTPError(req.full_url, 503, "Service Unavailable", None, None)

_orig_urlopen, _orig_sleep = b.urllib.request.urlopen, b.time.sleep
b.urllib.request.urlopen, b.time.sleep = _always_fail, (lambda s: None)
try:
    with contextlib.redirect_stdout(io.StringIO()):
        result2 = b.fetch_category_news("silson", b.CATEGORIES["silson"], limit=5)
    if result2 != []:
        fails.append(f"RSS 재시도: 계속 실패하는데도 빈 리스트를 반환하지 않음 {result2}")
finally:
    b.urllib.request.urlopen, b.time.sleep = _orig_urlopen, _orig_sleep

# 우편함 연동: 초대 링크 해석 + 글 한도(2000자·4KB) 안에 "다들,"로 시작해 비서 전원을 부르는지
_u = b.parse_mailbox_invite("https://my-mailbox.exodusy5351.workers.dev/r/AbC-12_x/#k=amk_Zz9-_q")
if _u != ("https://my-mailbox.exodusy5351.workers.dev/api/rooms/AbC-12_x/messages", "amk_Zz9-_q"):
    fails.append(f"우편함 초대 링크 해석 오류: {_u}")
if b.parse_mailbox_invite("") is not None or b.parse_mailbox_invite("http://x/r/a/#k=amk_b") is not None:
    fails.append("우편함: 잘못된 초대 링크를 통과시킴")
_big = {cid: [{"title": f"{info['label']} 아주 긴 기사 제목 " * 8} for _ in range(5)] for cid, info in b.CATEGORIES.items()}
_t = b.build_mailbox_text(_big, "오늘")
if not _t.startswith("다들,") or len(_t) > 2000 or len(_t.encode("utf-8")) > 4096:
    fails.append(f"우편함 글 한도 초과 또는 호출어 누락: {len(_t)}자 {len(_t.encode())}바이트")

# 12. 사용자 신고 ("🚫 별로예요" -> GitHub 이슈 -> 다음 브리핑부터 제외)
import json as _json
import urllib.parse as _up
from datetime import datetime as _dt, timedelta as _td

_today = _dt.now().date().isoformat()
_old = (_dt.now().date() - _td(days=90)).isoformat()
_item = {"title": "“보험료 0원으로 내 자산 지킨다”…수협, Sh디지털안심공제 출시",
         "link": "https://news.google.com/rss/articles/abc?oc=5&x=1", "category_label": "상품·시장 동향"}
_url = b.feedback_issue_url(_item)
_q = _up.parse_qs(_up.urlparse(_url).query)
if not _url.startswith("https://github.com/exodusy5351-lgtm/morning_briefing/issues/new?") or not _q["title"][0].startswith("[기사피드백]"):
    fails.append(f"신고: 이슈 작성 주소 형식 오류 {_url[:120]}")
if _item["link"] not in _q["body"][0] or "- [ ] 홍보성/타사 상품 소개" not in _q["body"][0]:
    fails.append("신고: 이슈 본문에 URL/사유 목록이 없음")
_btn = b.feedback_button_html(_item)
if 'class="fb-btn"' not in _btn or "event.stopPropagation()" not in _btn or "&amp;body=" not in _btn:
    fails.append(f"신고: 버튼 HTML 오류(이스케이프/클릭 전파) {_btn[:150]}")

_issue = {"title": _q["title"][0], "created_at": _today + "T01:00:00Z",
          "body": _q["body"][0].replace("- [ ] 홍보성/타사 상품 소개", "- [x] 홍보성/타사 상품 소개")}
_fb = b.parse_feedback_issue(_issue)
if not _fb or _fb["url"] != _item["link"] or _fb["title"] != _item["title"] or _fb["reasons"] != ["홍보성/타사 상품 소개"]:
    fails.append(f"신고: 이슈 파싱 오류 {_fb}")
if b.parse_feedback_issue({"title": "버그 문의", "body": "x"}) is not None or \
        b.parse_feedback_issue({"title": "[기사피드백] x", "body": "x", "pull_request": {}}) is not None:
    fails.append("신고: 신고가 아닌 이슈/PR을 신고로 처리함")
b.FEEDBACK_TRUSTED_ONLY = True
try:
    if b.parse_feedback_issue({**_issue, "author_association": "NONE"}) is not None or \
            b.parse_feedback_issue({**_issue, "author_association": "OWNER"}) is None:
        fails.append("신고: 신뢰 작성자 제한 옵션 오류")
finally:
    b.FEEDBACK_TRUSTED_ONLY = False

_bl = [_fb]
if not b.feedback_blocked({"title": "전혀 다른 제목", "link": _item["link"]}, _bl):
    fails.append("신고: 같은 주소가 제외되지 않음")
if not b.feedback_blocked({"title": _item["title"] + " (종합)", "link": "https://other/1"}, _bl):
    fails.append("신고: 거의 같은 제목이 제외되지 않음")
for _t in ["실손보험 청구 간소화 시행…금감원 안내", "수협, 어민 대상 무이자 대출 확대"]:
    if b.feedback_blocked({"title": _t, "link": "https://other/2"}, _bl):
        fails.append(f"신고: 다른 기사를 오차단 {_t}")

_pages = _json.dumps([_issue,
                      {**_issue, "title": "[기사피드백] 오래된 신고", "created_at": _old + "T01:00:00Z"},
                      {"title": "일반 문의", "body": "", "created_at": _today + "T01:00:00Z"}]).encode("utf-8")
_orig_urlopen = b.urllib.request.urlopen
b.urllib.request.urlopen = lambda req, timeout=None, context=None: _FlakyResp(_pages)
try:
    with contextlib.redirect_stdout(io.StringIO()):
        _got = b.fetch_feedback_blocklist()
    if len(_got) != 1 or _got[0]["title"] != _item["title"]:
        fails.append(f"신고: 이슈 목록 조회 결과 오류(60일 초과/일반 이슈 제외 기대) {_got}")
    def _boom(req, timeout=None, context=None):
        raise OSError("network down")
    b.urllib.request.urlopen = _boom
    with contextlib.redirect_stdout(io.StringIO()):
        if b.fetch_feedback_blocklist() != []:
            fails.append("신고: 조회 실패 시 빈 목록을 반환하지 않음")
finally:
    b.urllib.request.urlopen = _orig_urlopen

# 13. Gemini 화법/영상 요약은 최종 선정된 카드에만, 묶어서 생성
_cnt = {"news": 0, "yt": 0, "news_items": 0}
_orig_gen, _orig_yt = b.generate_sales_hook_gemini, b.analyze_youtube_video
_orig_bn, _orig_by = b.generate_sales_hooks_batch, b.analyze_youtube_videos_batch

def _fake_gen(t, body, is_promo=False, category=None):
    _cnt["news"] += 1
    return "" if "폴백" in t else "G:" + t

def _fake_bn(items):
    _cnt["news"] += 1
    _cnt["news_items"] += len(items)
    return ["" if "폴백" in it["title"] else "G:" + it["title"] for it in items]

def _fake_by(videos):
    _cnt["yt"] += 1
    return [{"summary": "S:" + v["title"], "hashtags": ["#a", "#b"]} for v in videos]

_data = {"silson": [{"title": "실손 청구 간소화", "summary": "본문", "category_label": "제도·정책 이슈", "is_promo": False, "insight": "본문"}],
         "hospital_cost": [{"title": "폐암 신약 폴백 사례", "summary": "", "category_label": "질병·치료비 리얼리티", "is_promo": False, "insight": ""}],
         "youtube": [{"title": "영상", "description": "설명", "source": "채널"}],
         "assembly_petition": [{"title": "청원"}],
         "fss_official": [{"title": "금감원 자료", "insight": "고정 화법"}]}
b.generate_sales_hooks_batch, b.analyze_youtube_videos_batch = _fake_bn, _fake_by
try:
    with contextlib.redirect_stdout(io.StringIO()):
        b.attach_sales_hooks(_data)
finally:
    b.generate_sales_hooks_batch, b.analyze_youtube_videos_batch = _orig_bn, _orig_by
if _cnt != {"news": 1, "yt": 1, "news_items": 2}:
    fails.append(f"화법: 최종 카드만 한 번에 묶어 요청해야 함 {_cnt}")
if _data["silson"][0]["insight"] != "G:실손 청구 간소화":
    fails.append("화법: Gemini 결과가 카드에 반영되지 않음")
if not _data["hospital_cost"][0]["insight"] or _data["hospital_cost"][0]["insight"].startswith("G:"):
    fails.append("화법: Gemini 실패 시 스마트 파서 대체 문장이 없음")
if _data["youtube"][0].get("analysis", {}).get("summary") != "S:영상":
    fails.append("화법: 유튜브 요약이 선정된 영상에 붙지 않음")
if _data["fss_official"][0]["insight"] != "고정 화법" or "insight" in _data["assembly_petition"][0]:
    fails.append("화법: 금감원/청원 카드가 변경됨")

# 13-2. 묶음 요청: 기사 13건이면 6건씩 3번, 응답 번호대로 카드에 붙고 빠진 번호는 빈칸
_calls = []
class _BatchResp:
    def __init__(self, t): self.text = t
def _fake_gg(api_key, prompt, **kw):
    _calls.append(prompt)
    n = prompt.count("\n제목: ")
    return _BatchResp(json.dumps({"hooks": [{"id": i, "sales_hook": f"화법{len(_calls)}-{i}"} for i in range(1, n + 1) if i != 2]}))
_orig_gg, _orig_key = b.gemini_generate, b.get_gemini_api_key
_q = (b.GEMINI_QUOTA_USED, b.GEMINI_QUOTA_LIMIT)
b.gemini_generate, b.get_gemini_api_key = _fake_gg, (lambda: "k")
b.GEMINI_QUOTA_USED, b.GEMINI_QUOTA_LIMIT = 0, 16
_orig_dis = b.DISABLE_GEMINI_FLAG
b.DISABLE_GEMINI_FLAG = False
try:
    with contextlib.redirect_stdout(io.StringIO()):
        _hk = b.generate_sales_hooks_batch([{"title": f"기사{i} 손해율" if i == 0 else f"기사{i}", "body": "본문 30%", "is_promo": i == 1} for i in range(13)])
finally:
    b.gemini_generate, b.get_gemini_api_key = _orig_gg, _orig_key
    b.DISABLE_GEMINI_FLAG = _orig_dis
if len(_calls) != 3 or b.GEMINI_QUOTA_USED != 3:
    fails.append(f"묶음 화법: 13건을 3번에 나눠 요청해야 함 (요청 {len(_calls)}번, 쿼터 {b.GEMINI_QUOTA_USED})")
if _hk[0] != "화법1-1" or _hk[1] != "" or _hk[6] != "화법2-1" or _hk[12] != "화법3-1":
    fails.append(f"묶음 화법: 번호대로 붙지 않음 {_hk}")
if "말투: 손해율" not in _calls[0] or "말투: 경쟁사" not in _calls[0]:
    fails.append("묶음 화법: 기사별 말투(손해율/경쟁사) 표시 없음")
b.GEMINI_QUOTA_USED, b.GEMINI_QUOTA_LIMIT = _q

# 13-3. 하루 한도(429 PerDay)면 재시도 없이 멈추고, 같은 키로는 이번 실행에서 더 부르지 않음
class _DayClient:
    calls = 0
    def __init__(self, **kw): self.models = self
    def generate_content(self, **kw):
        _DayClient.calls += 1
        raise RuntimeError("429 RESOURCE_EXHAUSTED quotaId: GenerateRequestsPerDayPerProjectPerModel-FreeTier")
genai_mod.Client = _DayClient
try:
    with contextlib.redirect_stdout(io.StringIO()):
        for _ in range(3):
            try:
                b.gemini_generate("daykey", "p", use_breaker=False)
            except Exception:
                pass
finally:
    genai_mod.Client = orig_client
if _DayClient.calls != 1 or not b.gemini_day_out("daykey") or b.gemini_day_out("otherkey"):
    fails.append(f"하루 한도: 1번만 부르고 그 키만 멈춰야 함 (호출 {_DayClient.calls}번)")
b._GEMINI_DAY_OUT.discard("daykey")

# 13-4. 카드 전용 키: 있으면 카드가 그 키를 쓰고 기사 쿼터를 안 씀, 없으면 기존 키
_env = {k: os.environ.get(k) for k in ("GEMINI_API_KEY", "GEMINI_CARD_API_KEY")}
os.environ["GEMINI_API_KEY"] = "main-key"
os.environ["GEMINI_CARD_API_KEY"] = "card-key"
_seen = []
b.gemini_generate = lambda api_key, prompt, **kw: (_seen.append(api_key), _BatchResp("{}"))[1]
_q = b.GEMINI_QUOTA_USED
b._card_llm.calls = 0
b.DISABLE_GEMINI_FLAG = False
try:
    with contextlib.redirect_stdout(io.StringIO()):
        b._card_llm("p")
        sep = b.card_key_is_separate()
        os.environ["GEMINI_CARD_API_KEY"] = ""
        b._card_llm.calls = 0
        b._card_llm("p")
        nosep = b.card_key_is_separate()
finally:
    b.gemini_generate = _orig_gg
    b._card_llm.calls = 0
    b.DISABLE_GEMINI_FLAG = _orig_dis
    for k, v in _env.items():
        if v is None:
            os.environ.pop(k, None)
        else:
            os.environ[k] = v
if _seen != ["card-key", "main-key"] or not sep or nosep:
    fails.append(f"카드 전용 키: 키 선택이 틀림 {_seen} {sep} {nosep}")
if b.GEMINI_QUOTA_USED != _q + 1:
    fails.append("카드 전용 키: 전용 키 호출이 기사 쿼터를 쓰면 안 됨")

# 수집 단계(fetch_category_news)에서는 Gemini 화법을 만들지 않아야 함 (탈락할 후보에 쿼터를 쓰지 않도록)
from email.utils import format_datetime as _fmt_dt
from datetime import timezone as _tz
_rss = ('<?xml version="1.0"?><rss><channel><item><title>“실손보험 비급여 수술비 환자 부담 100만원 급증” - 테스트일보</title>'
        '<link>https://news.google.com/rss/articles/zzz9</link><pubDate>' + _fmt_dt(_dt.now(_tz.utc)) + '</pubDate>'
        '<source url="https://t">테스트일보</source></item></channel></rss>').encode("utf-8")
_cnt["news"] = 0
_orig_lru = b.load_recent_urls
b.load_recent_urls = lambda: (set(), [])  # 실제 최근 게재 이력(매일 바뀜)에 중복으로 걸러지지 않도록 비운 상태로 검사
b.generate_sales_hook_gemini = _fake_gen
b.urllib.request.urlopen = lambda req, timeout=None, context=None: _FlakyResp(_rss)
try:
    with contextlib.redirect_stdout(io.StringIO()):
        _res = b.fetch_category_news("silson", b.CATEGORIES["silson"], limit=5)
finally:
    b.generate_sales_hook_gemini = _orig_gen
    b.urllib.request.urlopen = _orig_urlopen
    b.load_recent_urls = _orig_lru
if not _res:
    fails.append("화법: 테스트 전제 실패 - 수집 단계 테스트 기사가 채택되지 않음")
elif _cnt["news"] != 0:
    fails.append(f"화법: 수집 단계에서 Gemini 화법을 호출함 ({_cnt['news']}회)")

# 같은 실행 안에서 '오늘의 한마디'는 한 번만 생성
_n = {"c": 0}
_orig_impl = b._generate_daily_insight_impl
b._generate_daily_insight_impl = lambda d: (_n.__setitem__("c", _n["c"] + 1), "★ 한마디 " + str(_n["c"]))[1]
try:
    _d = {"x": []}
    _r = {b.generate_daily_insight(_d) for _ in range(3)}
    if _n["c"] != 1 or len(_r) != 1:
        fails.append(f"한마디: 메일/웹/노션이 같은 문장을 쓰도록 1회만 생성해야 함 (생성 {_n['c']}회)")
finally:
    b._generate_daily_insight_impl = _orig_impl

if fails:
    print("\n".join(["[FAIL] " + f for f in fails]))
    sys.exit(1)
print(f"[OK] 채택 {len(MUST_ADOPT)}건 · 차단 {len(MUST_REJECT)}건 · 화법/유튜브/Gemini 재시도/금감원/공식자료 중복/타사 홍보/지자체/RSS재시도/신고 버튼/화법 최종선정/빈출 키워드/우편함 연동 검증 통과")
