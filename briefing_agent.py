"""북부영업단 아침열기 News — 매일 새벽 GitHub Actions가 `python briefing_agent.py --ci`로 돌린다.

파일 나눔
- briefing_agent.py    전체 순서(main), 구글 뉴스 수집·영업 관련성 판별, 구글 AI(화법·영상 요약·카드 문구)
- briefing_config.py   실행 옵션, 뉴스 테마(CATEGORIES: 검색어·배지 색), 이력 파일 위치
- briefing_sources.py  유튜브·금감원·국회청원 수집
- briefing_history.py  최근 게재 기사(중복 차단)·빈출 키워드 이력
- briefing_archive.py  지난 기사·유튜브 보관함(data/history, 앱 '지난 기사' 탭)
- briefing_site.py     사이트(index.html) 만들기 — 틀 templates/site.html, 모양 site.css, 동작 site.js
- briefing_delivery.py 우편함 요약·영업단장 전용 아침열기 초안 메일
- briefing_focus.py    아침열기 영업 방향·주제 반복 차단·청원 고르기·탭
- card_news.py         카드뉴스 PNG(메일·앱 보관함)
"""
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
import ssl
import os
import sys
import re
import json
import difflib
import hashlib
import time
import threading
import briefing_focus as bf  # 아침열기 영업 방향 · 주제 반복 차단 · 오늘의 한 건
import briefing_site
import gnews_link  # 구글 뉴스 링크 -> 언론사 원문 주소
from briefing_archive import save_history
from briefing_config import (CATEGORIES, DISABLE_GEMINI_FLAG, DRY_RUN, HEADERS, KEYWORD_HISTORY_FILE,
                             LOCAL_GOV_KEYWORDS, PROVINCE_RE, RECENT_URLS_FILE, RSS_BASE_URL, SHOW_TODAY_PICK,
                             TOPIC_GENERIC, TOPIC_HISTORY, is_local_gov_news)
from briefing_delivery import post_to_mailbox, send_private_draft
from briefing_history import (load_recent_urls, ran_earlier_today, save_daily_records, save_recent_urls,
                              update_keyword_history)
from briefing_sources import fetch_assembly_petitions, fetch_fss_official, fetch_youtube_trends, fss_overlap

SALES_FOCUS = None        # 오늘 적용할 아침열기 영업 방향 (compile_briefing_data에서 로딩)
TODAY_PICK = None         # 오늘의 한 건 (고객 문자·아침열기 초안)
# Windows 콘솔(cp949) 환경에서 제목/본문에 포함된 특수 유니코드 문자(예: ⋯, —)를
# print()로 출력하다 UnicodeEncodeError가 발생해 해당 테마 수집 전체가 통째로 유실되는 것을 방지
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

_QUOTA_LOCK = threading.Lock()

# Gemini 호출 안정화 설정
# - 9개 테마가 병렬로 돌면서 한꺼번에 몰리면 429(무료 한도)/503(과부하)이 폭증하므로 동시 호출 수를 제한
# - 기존 8초 타임아웃은 스레드풀 대기 시간까지 포함돼 순서가 뒤인 요청이 대기만 하다 실패했음 → 요청 자체에만 타임아웃 적용
# - 연속 실패 시 이번 실행에서는 호출을 끊어(서킷 브레이커) 전체 실행 시간이 늘어지지 않게 함
_GEMINI_SEM = threading.Semaphore(2)
_GEMINI_FAIL_STREAK = [0]
# SDK가 이 값을 X-Server-Timeout 헤더로 서버에도 전달함 → 서버가 이 시간 안에 못 끝내면 504 DEADLINE_EXCEEDED
GEMINI_TIMEOUT_MS = 30000
# 재시도도 하루 요청 수에 그대로 잡힌다 → 최대 2번(첫 요청 + 재시도 1번)만
GEMINI_MAX_ATTEMPTS = 2
GEMINI_BREAKER_LIMIT = 4
# 하루 한도(요청 수/일)를 다 쓴 키: 이번 실행에서는 더 부르지 않는다(재시도해도 같은 날엔 안 풀림)
_GEMINI_DAY_OUT = set()


def _is_daily_quota_error(msg):
    """429 중에서 '하루 한도' 소진인지(분당 한도는 잠깐 기다리면 풀림)."""
    m = msg.lower()
    return ("429" in m or "resource_exhausted" in m) and ("perday" in m or "per day" in m or "daily" in m)


def gemini_day_out(api_key):
    return api_key in _GEMINI_DAY_OUT


def gemini_generate(api_key, prompt, temperature=0.2, timeout_ms=None, attempts=None, use_breaker=True):
    """Gemini 공용 호출: 동시성 제한 + 요청 타임아웃 + 429/503/타임아웃 재시도 + 서킷 브레이커.
    최종 실패 시 예외를 그대로 올려 호출부의 폴백 로직이 동작하게 한다.
    카드뉴스처럼 긴 요청은 timeout_ms·attempts를 늘리고 use_breaker=False로 화법 쪽 연속 실패와 분리한다."""
    if api_key in _GEMINI_DAY_OUT:
        raise RuntimeError("429 RESOURCE_EXHAUSTED: 구글 AI 하루 한도 소진 — 이번 실행에서는 호출 생략")
    if use_breaker and _GEMINI_FAIL_STREAK[0] >= GEMINI_BREAKER_LIMIT:
        raise RuntimeError("Gemini 연속 실패로 이번 실행에서 호출 중단(서킷 브레이커)")
    from google import genai
    from google.genai import types
    client = genai.Client(api_key=api_key, http_options=types.HttpOptions(timeout=timeout_ms or GEMINI_TIMEOUT_MS))
    max_attempts = attempts or GEMINI_MAX_ATTEMPTS
    last_err = None
    for attempt in range(max_attempts):
        try:
            with _GEMINI_SEM:
                response = client.models.generate_content(
                    model='gemini-3.5-flash',
                    contents=prompt,
                    config=types.GenerateContentConfig(
                        response_mime_type="application/json",
                        temperature=temperature,
                        # 화법 1~2문장 생성에는 깊은 추론이 불필요 — 생각 단계가 길어 짧은 요청도 20초를 넘겨
                        # 504/타임아웃으로 실패하던 문제(실측 25.8초 후 504) 완화
                        thinking_config=types.ThinkingConfig(thinking_level=types.ThinkingLevel.LOW),
                    ),
                )
            _GEMINI_FAIL_STREAK[0] = 0
            return response
        except Exception as e:
            last_err = e
            msg = f"{type(e).__name__}: {e}"
            if _is_daily_quota_error(msg):
                _GEMINI_DAY_OUT.add(api_key)
                print("      [Gemini] 하루 한도 소진 → 이번 실행에서는 더 부르지 않음(재시도 안 함)")
                break
            retryable = any(k in msg for k in ["429", "RESOURCE_EXHAUSTED", "503", "UNAVAILABLE", "504", "DEADLINE_EXCEEDED",
                                               "500", "INTERNAL", "Timeout", "timed out"])
            if not retryable or attempt == max_attempts - 1:
                break
            # 서버가 알려준 대기 시간(retryDelay)이 있으면 따르고, 없으면 3초 → 6초 지수 백오프 (최대 20초)
            m = re.search(r"retry(?:Delay)?\D{0,6}(\d+(?:\.\d+)?)s", msg, re.I)
            wait = min(float(m.group(1)), 20.0) if m else 3.0 * (2 ** attempt)
            print(f"      [Gemini 재시도 {attempt + 1}/{max_attempts - 1}] {msg[:50]} -> {wait:.1f}초 대기")
            time.sleep(wait)
    if use_breaker:
        _GEMINI_FAIL_STREAK[0] += 1
    raise last_err
def are_titles_similar(title1, title2, threshold=0.35):
    """두 기사 제목의 유사도를 계산하여 중복 여부 판정 (동일 기관/병원명 중복 원천 차단)"""
    t1 = re.sub(r'[^a-zA-Z0-9가-힣]', '', title1).lower()
    t2 = re.sub(r'[^a-zA-Z0-9가-힣]', '', title2).lower()
    
    # 1. 동일 병원/기관명 중복 검사 (예: 은평성모병원, 백병원 등 동일 기관 관련 기사는 1건만 유지)
    hospitals = re.findall(r'[가-힣]+병원|[가-힣]+의료원|[가-힣]+센터', title1)
    for h in hospitals:
        if len(h) >= 3 and h in title2:
            return True

    # 2. SequenceMatcher 기반 검사
    ratio = difflib.SequenceMatcher(None, t1, t2).ratio()
    if ratio >= threshold:
        return True
        
    # 3. 핵심 단어 교집합(Overlap) 검사
    words1 = set(w for w in re.findall(r'[가-힣a-zA-Z0-9]{2,}', title1.lower()) if len(w) >= 2)
    words2 = set(w for w in re.findall(r'[가-힣a-zA-Z0-9]{2,}', title2.lower()) if len(w) >= 2)
    
    stop_words = {"기자", "뉴스", "보도", "오늘", "내일", "관련", "위한", "대한", "통해", "경우", "최대", "국내", "최초"}
    words1 = words1 - stop_words
    words2 = words2 - stop_words

    if words1 and words2:
        intersection = words1.intersection(words2)
        if len(intersection) >= 2:
            return True
            
        union = words1.union(words2)
        if len(union) > 0 and (len(intersection) / len(union)) >= 0.22:
            return True
            
    return False

def evaluate_article_cot(title, body="", hook=True):
    """
    보험설계사 팀('북부영업단') 아침 뉴스 큐레이션용 6단계 Chain of Thought (CoT) 평가 엔진
    카테고리를 먼저 정하지 않고, 영업 관련성 체크리스트(a~f)와 제외 조건부터 검증한 뒤 채택 여부 및 카테고리를 최종 부착합니다.
    """
    clean_title = re.sub(r'\[.*?\]|\(.*?\)', '', title).strip()
    text = (clean_title + " " + (body or "")).lower()

    # STEP 1. 사실 요약
    fact_summary = clean_title if not body or len(body) < 20 else body[:120].strip()

    # STEP 2. 영업 관련성 체크리스트 대조 (a ~ f)
    hits = []

    # a. 구체적 수치 (완치율/재발률/생존율/손해율/청구건수/비용 수치)
    if re.search(r'\d+%\s*|\d+만|\d+억|\d+기|\d+배|\d+원|\d+건|\d+대', text):
        hits.append("a")

    # b. 신약·신의료기술 등장 및 비급여/급여제한 고비용
    # (주의: "수술"/"진료비" 등 핵심 단어가 빠져 있어 "로봇수술 336배" 같은 수술비 기사가 1개만 적중해 탈락하던 문제 보완)
    if any(k in text for k in ["신의료기술", "혁신의료기술", "선진입", "혁신의료기기", "신약", "표적", "항암", "면역항암", "로봇수술", "중입자", "비급여", "치료비", "수술비", "약제비", "치료제", "본인부담", "고액", "암", "희귀질환", "난치", "수술", "진료비", "의료비", "병원비"]):
        hits.append("b")

    # c. 실손보험/기존 보장의 사각지대 (보험금 청구·해지·고지의무·의료자문 등 보험금 분쟁 이슈 포함)
    if any(k in text for k in ["실손", "사각지대", "청구 거절", "보장 안 됨", "지급 제한", "본인부담", "면책", "제한", "부담",
                               "보험금", "해지", "고지의무", "의료자문", "보상기준", "보상 기준", "부지급", "지급 거절", "청구",
                               "문턱", "보장공백", "보장 공백"]):
        hits.append("c")

    # d. 제도/정책 변경 -> 가입/리모델링 필요성 생성 (법원 판결로 보상 기준이 바뀌는 경우 포함)
    if any(k in text for k in ["제도", "개정", "급여화", "관리급여", "정책", "가이드라인", "기준 변경", "전환", "금융감독원", "금감원", "복지부",
                               "판결", "법원", "산정특례", "약관", "심사 강화", "심사기준", "약가",
                               # 의료정책(2026-12-25: 상급종병 지정·암질심 기사가 체크리스트 1개만 적중해 떨어지던 문제 보완)
                               "상급종합병원", "상급종병", "진료권역", "약평위", "암질심", "급여기준", "급여 기준", "급여 결정", "약가협상", "급여 적용", "급여 확대"]):
        hits.append("d")

    # e. 고액 치료비 실사례, 환자/보호자 감정 공감 및 위기의식 형성
    if any(k in text for k in ["재발", "투병", "사연", "환자", "생존", "완치", "눈물", "고통", "가계 붕괴", "전이", "위험", "발병", "사망", "폭증", "급증"]):
        hits.append("e")

    # f. 경쟁사 신상품, 절판 임박, 타사 대비 우위 비교
    if any(k in text for k in ["절판", "신상품", "담보", "한도", "특약", "우위", "비교", "업라이팅", "인상", "출시"]):
        hits.append("f")

    # g. 간병·돌봄·요양 (간병이 체크리스트에 없어 간병 기사가 구조적으로 2개 적중을 못 채워 9일간 0건이던 문제 보완)
    if any(k in text for k in ["간병", "요양", "치매", "돌봄"]):
        hits.append("g")

    hits = sorted(list(set(hits)))

    # STEP 3. 제외 조건 확인 (하나라도 해당하면 무조건 탈락)
    exclusion = False
    # 병원/의료진 단순 개원/수상 홍보이고 체크리스트 0개
    if any(k in text for k in ["개소", "도입", "가동식", "감사패", "표창", "개원"]) and len(hits) == 0:
        exclusion = True
    # 단순 기술/기기 소개이고 비용/보장 언급 전혀 없음
    # (신의료기술·혁신의료기술 기사는 비급여·실손 보장으로 이어지는 소재라 이 조건에서 뺀다 — 2026-12-15 승현님 요청)
    if "기술" in text and not any(w in text for w in ["신의료기술", "혁신의료기술", "선진입", "혁신의료기기"]) and not any(k in text for k in ["비용", "보장", "보험", "급여", "부담", "치료비", "암", "재발"]) and len(hits) < 2:
        exclusion = True
    # 지자체/구청 방문진료 등 단체 복지 사업 기사 (민간 보험 세일즈 무관)
    if any(k in text for k in ["방문진료", "구청", "주민센터", "동사무소", "보건소 지원", "복지관", "무료 진료", "돌봄 바우처", "동대문구", "성북구"]) and not any(ik in text for ik in ["실손", "수술비", "암보험", "비급여", "담보", "약관", "특약", "손해율", "리모델링"]):
        exclusion = True
    # 해외 황당 사건사고 / 해외 기이한 의료비 가십 뉴스 (국내 민간 보험 세일즈 무관) 차단
    if any(k in text for k in ["뱀에 물려", "미국 병원비", "해외 황당", "총기", "마약", "해외 사연", "미국 의료비"]) and not any(ik in text for ik in ["해외여행자보험", "실손", "건강보험"]):
        exclusion = True
    # 지역 공단 지사/지부 등 지엽적 기관 뉴스 원천 차단 (단, 중요 제도 변경 이슈 동반 시 예외 허용)
    local_branch_keywords = [
        "지사", "지부", "지역본부", "출장소", "사업소", "분회", "지회", "보건지소", "보건진료소",
        "국민건강보험공단 경주", "건보공단 경주", "건보 경주", "건보공단 지사", "공단 지사",
        "주민자치", "사회복지관"
    ]
    if any(k in text for k in local_branch_keywords) and not any(
        ik in text for ik in ["실손 개정", "4세대 실손", "급여화 확정", "본인부담상한제 개정"]
    ):
        exclusion = True
    # 국가/거시경제 단위 보험(국가재보험, 수출보험, 지정학적 리스크 대응용 국가지원보험 등) - 개인 보험영업과 무관
    macro_insurance_keywords = [
        "국가 지원 보험", "국가재보험", "국가 재보험", "수출보험", "무역보험", "전쟁보험", "테러보험",
        "지정학적 위험", "지정학적 리스크", "정치적 리스크"
    ]
    if any(k in text for k in macro_insurance_keywords):
        exclusion = True
    # "국가"+"보험"이 함께 등장하지만 개인 보험상품 관련 단어가 전혀 없는 거시/제도 차원 기사 배제
    # (주의: "보장"처럼 지나치게 일반적인 단어는 예외 목록에서 제외 — 크롤링 실패 폴백 문구 등과
    #  우연히 겹쳐 실제로는 무관한 기사가 예외 처리되어 통과되는 사고가 있었음)
    if "국가" in text and "보험" in text and not any(
        pk in text for pk in ["가입", "보험료", "보험금", "특약", "약관", "실손", "청구", "피보험자"]
    ):
        exclusion = True
    # 보험사 자체의 경영/재무/규제 이슈(예보료, 지급여력비율, 실적, 지배구조 등) - 개인 고객에게 팔 보장과 무관
    industry_finance_keywords = [
        "예보료", "예금보험료", "지급여력비율", "k-ics", "킥스", "재무건전성", "자본확충",
        "신용등급", "지배구조", "이사회", "주주총회", "배당", "자사주", "실적발표", "분기 실적",
        "영업이익", "당기순이익", "특별기여금",
        # "상반기 車보험 총손익 37.7%↓…6년만 적자전환" 같은 보험사 손익 기사가 새어 나온 사례 보완
        "총손익", "보험손익", "투자손익", "순손실", "적자", "흑자전환", "순이익"
    ]
    if any(k in text for k in industry_finance_keywords) and not any(
        pk in text for pk in ["가입", "보험료 인상", "특약", "약관", "실손", "담보", "보험금"]
    ):
        exclusion = True
    # 공적 사회보험(산재·고용보험, 국민연금 등) 기사 - 민간 보험 세일즈와 무관
    # (예: "부산 배달·대리기사 산재보험료 부담 줄인다" — "산재보험료"의 "보험료"가 지자체 예외 목록을 통과시켜 새어 나왔음)
    if any(k in text for k in ["산재보험", "산재보상", "고용보험", "국민연금", "기초연금"]) and not any(
        pk in text for pk in ["실손", "특약", "약관", "민간보험", "사보험", "보험사"]
    ):
        exclusion = True
    # 공모전/시상 기사 (예: "동의대 학생팀, 가족간병 보험 개선안으로 금감원장상") - 키워드는 맞아도 영업 소재가 아님
    if any(k in text for k in ["공모전", "시상식", "장관상", "원장상", "수상작", "상 수상"]):
        exclusion = True
    # 기초자치단체(시/군/구) 단위 복지 지원사업 및 군립/시립/구립 요양원·시설 뉴스 - 지자체 예산/공공 정책이지 민간 보험 세일즈와 무관
    if (re.search(r'[가-힣]{2,}(시|군|구)', clean_title) or any(k in text for k in LOCAL_GOV_KEYWORDS) or PROVINCE_RE.search(clean_title)) and any(sk in text for sk in ["지원", "지원금", "지원사업", "요양병원", "요양원", "수탁", "인상", "위탁", "부담"]) and not any(
        pk in text for pk in ["가입", "특약", "약관", "실손", "보험료", "보험금", "사보험", "삼성화재"]
    ):
        exclusion = True

    # STEP 4. 최종 채택 판단 (체크리스트 2개 이상 또는 주요 질병/시즌 이슈 + 보험/치료비 맥락 키워드 필수 + 제외조건 없음)
    context_keywords = [
        "보험", "실손", "보장", "특약", "담보", "치료비", "수술비", "병원비", "비급여",
        "본인부담", "암", "신약", "간병", "리모델링", "수술", "진료비", "의료비", "보상기준",
        "신의료기술", "혁신의료기술", "선진입",
        "상급종합병원", "상급종병", "암질심", "약평위", "급여기준", "급여 결정"
    ]
    has_context = any(k in text for k in context_keywords)
    # 본문 없이 제목만 있을 때(구글뉴스 링크는 본문을 못 읽음): 핵심 보장 단어가 제목에 있으면 체크리스트 1개로도 채택
    # 기준 단어: data/quality_rules.json "title_only"
    title_only_strong = (not body) and len(hits) >= 1 and any(
        w in clean_title for w in bf.QUALITY_RULES.get("title_only", {}).get("strong_words", [])
    )
    adopted = (
        (len(hits) >= 2 or title_only_strong or any(k in text for k in ["대장암", "폐암", "유방암", "재발", "치료비", "신약", "완치율", "폭염", "온열질환", "장마"]))
        and has_context
        and (not exclusion)
    )

    # STEP 5. 타사 상품 홍보 및 상품 소개 기사 판별 (is_promo)
    other_insurers = ["한화생명", "교보생명", "동양생명", "DB손보", "DB손해보험", "현대해상", "KB손보", "KB손해보험", "메리츠", "메리츠화재", "흥국화재", "롯데손보", "신한라이프", "라이나생명", "AIA생명", "하나손보",
                     "삼성생명", "농협", "수협", "신협", "새마을금고", "우체국", "카카오페이", "토스", "캐롯", "MG손보"]
    # 이름 목록에 없는 회사(예: "수협 Sh디지털안심공제")도 잡도록 회사 이름 꼴(○○생명/손보/화재/공제/은행/증권/카드 등)로도 판별
    company_re = re.compile(r"[가-힣A-Za-z]{2,}(생명|손보|손해보험|화재|라이프|공제|은행|증권|카드|캐피탈|페이|협동조합|조합)")
    # ★ promo_keywords: 타사 보험사명 + 이 중 하나라도 있으면 is_promo=True 후보
    promo_keywords = [
        "출시", "개정 출시", "론칭", "내놨", "내놓", "출시 예정",
        "선뵈", "신상품", "보장 강화", "배타적사용권",
        "가입자 끌어", "3단 보장", "3단보장", "특약 신설",
        "혜택 강화", "상품 선보여", "상품 개편", "상품 리뉴얼",
        # 회사가 자사 상품을 새로 내놓거나 손보는 표현 (예: "흥국화재, 주행거리 할인 특약 개편…최대 48% 상향")
        "개편", "신설", "상향", "선보", "신규 가입", "가입 이벤트", "할인 특약", "리뉴얼", "업그레이드"
    ]
    # ★ explicit_product_kw: 타사 사명 없어도 단독으로 is_promo=True
    explicit_product_kw_list = [
        "3단 보장", "3단보장", "신상품", "배타적사용권", "보장 강화 출시"
    ]

    is_promo = False
    if adopted:
        has_other_insurer = any(ins in text for ins in other_insurers) or bool(company_re.search(text))
        has_promo_kw = any(pk in text for pk in promo_keywords)
        # 제목 앞 [이달의 신상품] 같은 대괄호 태그는 clean_title 단계에서 지워지므로 원본 제목도 함께 확인
        explicit_product_kw = any(ep in text for ep in explicit_product_kw_list) or "신상품" in title

        if (has_other_insurer and has_promo_kw) or explicit_product_kw:
            if "삼성화재" not in text:
                is_promo = True

    # STEP 5.5. 카테고리 라벨 부착
    category = None
    if adopted:
        if is_promo or any(k in text for k in ["상품 출시", "신상품", "절판", "한도축소", "한도 축소", "특약", "담보", "보험 상품", "상품 승부", "통합치료비 상품", "손해율", "자동차보험", "차보험", "보험료 인상", "보험료", "3단 보장", "3단보장"]):
            category = "상품·시장 동향"
        elif any(k in text for k in ["실손 개정", "금감원", "건보", "급여화", "관리급여", "가이드라인", "제도 변경", "정책", "심사 강화", "심사기준", "보상기준",
                                     "실손", "실비"]):  # 실손 기사가 마지막 기본값(상품·시장)으로 빠지던 문제
            category = "제도·정책 이슈"
        elif any(k in text for k in ["간병비", "간병인", "간병파산", "간병지옥", "요양병원 간병", "간병"]):
            category = "간병·돌봄 대란"
        elif any(k in text for k in ["암", "재발", "신약", "완치", "치료비", "수술비", "전이", "항암", "표적", "중입자", "투병", "병원비", "입원", "의료비", "본인부담", "억", "날벼락", "환자", "사연", "부담", "치료", "폭염", "온열질환", "물놀이", "장마", "태풍", "식중독", "빙판길", "낙상", "환절기", "독감"]):
            # (시즌·이슈 카테고리는 삭제됨 — 계절성 질환 기사는 치료비 관점으로 흡수)
            category = "질병·치료비 리얼리티"
        elif any(k in text for k in ["성공", "동기부여", "mdrt", "보험왕", "미담", "설계사"]):
            category = "성공·동기부여"
        else:
            category = "상품·시장 동향"

    # STEP 6. 영업포인트 생성 (채택된 기사만 - is_promo 및 카테고리 프롬프트 분기 처리)
    sales_hook = ""
    if adopted and hook:
        # 1차 시도: Gemini 3.5 Flash CoT 기반 팩트 추출 영업 화법 생성
        gemini_hook = generate_sales_hook_gemini(clean_title, body, is_promo=is_promo, category=category)
        if gemini_hook:
            sales_hook = gemini_hook
        else:
            # 2차 시도: 스마트 팩트 화법 파서
            sales_hook = generate_smart_fact_hook(clean_title, body, category, is_promo=is_promo)

    return {
        "title": title,
        "adopted": adopted,
        "checklist_hits": hits,
        "category": category if adopted else None,
        "sales_hook": sales_hook,
        "fact_summary": fact_summary,
        "is_promo": is_promo,
        "has_context": has_context
    }


def get_gemini_api_key():
    key = os.environ.get("GEMINI_API_KEY")
    if key:
        return key
    env_file = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env")
    if os.path.exists(env_file):
        try:
            with open(env_file, "r", encoding="utf-8") as f:
                for line in f:
                    line = line.strip()
                    if "=" in line and not line.startswith("#"):
                        k, v = line.split("=", 1)
                        k = k.strip()
                        v = v.strip().strip('"').strip("'")
                        if k and v and k not in os.environ:
                            os.environ[k] = v
        except Exception:
            pass
    return os.environ.get("GEMINI_API_KEY")


# Gemini API 및 수집 통계 트래킹 객체
GEMINI_STATS = {
    "total_articles": 0,
    "gemini_success": 0,
    "fallback_crawling_failed": 0,
    "fallback_api_failed": 0,
    "crawling_failed_publishers": {}
}

def generate_sales_hook_gemini(title: str, article_body: str, is_promo: bool = False, category: str = None) -> str:
    """
    gemini-3.5-flash 기반 CoT 현장 화법 생성 함수
    - 과잉진료/손해율/누수 기사인 경우 실손 악화 보장대비 톤으로 분기
    - is_promo=True 인 경우 경쟁 참고 톤
    - Rate limit (429) 발생 시 1회 지연 재시도 (Retry) 구동
    """
    global GEMINI_STATS, GEMINI_QUOTA_USED
    GEMINI_STATS["total_articles"] += 1
    
    # 디버그 플래그(--no-gemini) 또는 안전 쿼터 16회 소진 시 스마트 파서로 자동 전환
    if DISABLE_GEMINI_FLAG:
        print(f"      [디버그 플래그 --no-gemini] Gemini API 호출 건너뜀 -> 메인 스마트 파서 구동")
        return ""

    with _QUOTA_LOCK:
        if GEMINI_QUOTA_USED >= GEMINI_QUOTA_LIMIT:
            print(f"      [Gemini 안전 쿼터 소진 ({GEMINI_QUOTA_USED}/{GEMINI_QUOTA_LIMIT}회)] -> 메인 스마트 파서 구동")
            GEMINI_STATS["fallback_api_failed"] += 1
            return ""
        GEMINI_QUOTA_USED += 1
    
    api_key = get_gemini_api_key()
    text_content = (title + "\n" + (article_body or "")).strip()
    
    source_pub = title.rsplit(' - ', 1)[1] if ' - ' in title else "알 수 없음"

    # 1단계: 입력 검증
    if len(text_content) < 10:
        GEMINI_STATS["fallback_crawling_failed"] += 1
        GEMINI_STATS["crawling_failed_publishers"][source_pub] = GEMINI_STATS["crawling_failed_publishers"].get(source_pub, 0) + 1
        print(f"      [Gemini API Skip] 본문 크롤링 부실({len(text_content)}자) -> 언론사: {source_pub} -> 스마트 파서 구동")
        return ""

    if not api_key:
        GEMINI_STATS["fallback_api_failed"] += 1
        return ""

    # 과잉진료 / 실손 손해율 / 비급여 누수 관련 기사 감지
    is_overtreatment = any(ok in text_content.lower() for ok in ["과잉진료", "손해율", "도덕적 해이", "도수치료", "비급여 누수", "의사 탓", "보험금 누수"])

    try:
        if is_overtreatment:
            prompt = f"""
            당신은 실손보험과 보장분석 전문가입니다.
            아래 기사는 실손 손해율 악화, 과잉진료, 비급여 누수 문제를 다루는 업계 구조적 기사입니다.
            단순 상품 비교나 타사 차별점 언급 대신, "과잉진료 단속 및 실손 손해율 악화로 인해 향후 비급여 보장 축소 및 심사 강화가 우려되니, 기존 보장을 사전에 점검하고 대비해야 한다"는 세일즈 현장 화법 포인트를 1~2문장으로 작성하십시오.

            [기사 제목] {title}
            [기사 본문] {article_body[:1000] if article_body else '본문 없음'}

            [작성 조건]
            1. 상품 비교 톤(타사 우위 부각 등)을 절대 사용하지 마십시오.
            2. 손해율 악화나 과잉진료 통제 팩트를 바탕으로, 고객의 기존 실손 및 비급여 보장 틈새를 사전에 점검하도록 설득하는 1~2문장의 전문 화법을 제시하십시오.

            [출력 JSON 형식]
            {{
              "fact_extracted": "기사 내 추출 팩트",
              "sales_hook": "💡 현장 화법 포인트: (실손 손해율 악화 및 보장대비 1~2문장)"
            }}
            """
        elif is_promo:
            prompt = f"""
            당신은 삼성화재 보험 영업 현장을 지원하는 세일즈 마케팅 에디터입니다.
            아래 기사는 경쟁 타사의 상품 출시 및 홍보 기사입니다.
            설계사가 고객 상담 시 경쟁사 상품 대비 우리(삼성화재) 보장 우위를 점검하거나 타사 동향을 견제할 수 있는 1~2문장의 '경쟁 비교/견제용 참고 메모' 톤의 화법을 작성하십시오.

            [기사 제목] {title}
            [기사 본문] {article_body[:1000] if article_body else '본문 없음'}

            [작성 조건]
            1. 타사 상품의 팩트를 언급하되, "경쟁사 A사에서 이런 상품을 출시했으니, 우리 상품 대비 보장 차별점 및 우위를 미리 점검해 두세요" 톤으로 작성하십시오.
            2. 인용한 팩트를 포함하여 설계사가 타사 상품 문의 고객에게 답변하거나 비교 설명할 수 있는 자연스러운 참고 화법을 제시하십시오.

            [출력 JSON 형식]
            {{
              "fact_extracted": "기사 내 추출 팩트",
              "sales_hook": "💡 경쟁사 상품 참고 메모: (비교/견제용 1~2문장)"
            }}
            """
        else:
            prompt = f"""
            당신은 보험 영업 현장을 지원하는 마케팅 컨설턴트입니다.
            아래 기사 정보를 분석하여 설계사가 고객에게 바로 전달할 1~2문장의 고유 현장 화법을 작성하십시오.

            [기사 제목] {title}
            [기사 본문] {article_body[:1000] if article_body else '본문 없음'}

            [작성 조건]
            1. 기사에 존재하는 구체적 수치(%, 원, 건 등) 또는 고유명사(병명, 약제명, 기관명, 특약명)를 최소 1개 직접 인용하십시오.
            2. 인용한 팩트를 바탕으로 고객에게 질문하거나 보장 점검을 제안하는 1~2문장의 자연스러운 현장 화법 포인트를 작성하십시오.

            [출력 JSON 형식]
            {{
              "fact_extracted": "기사 내 추출 팩트",
              "sales_hook": "💡 현장 화법 포인트: (팩트를 포함한 1~2문장)"
            }}
            """

        # 재시도/타임아웃/동시성 제한은 gemini_generate()가 담당
        response = gemini_generate(api_key, prompt, temperature=0.2)
        data = json.loads(response.text)
        fact = data.get("fact_extracted")
        hook = data.get("sales_hook")

        if fact and str(fact).lower() != "null" and hook:
            GEMINI_STATS["gemini_success"] += 1
            print(f"      [Gemini 3.5 Flash (쿼터 사용 {GEMINI_QUOTA_USED}/{GEMINI_QUOTA_LIMIT})] 화법 생성 성공{' (과잉진료/손해율톤)' if is_overtreatment else ''}: '{title[:20]}...'")
            return hook.replace('💡 현장 화법 포인트: ', '').replace('💡 현장 화법 포인트:', '').replace('💡 경쟁사 상품 참고 메모: ', '').replace('💡 경쟁사 상품 참고 메모:', '').strip()

        GEMINI_STATS["fallback_api_failed"] += 1
        return ""
    except Exception as e:
        GEMINI_STATS["fallback_api_failed"] += 1
        print(f"      [Gemini API 실패] ({(str(e) or type(e).__name__)[:40]}) -> 스마트 파서 구동")
        return ""


NEWS_HOOK_BATCH = 6       # 화법: 기사 6건을 한 번에 묶어 요청(예전엔 기사마다 1회)
BATCH_TIMEOUT_MS = 90000  # 묶음 요청은 길어서 화법 1건(30초)보다 넉넉히


def _take_quota():
    global GEMINI_QUOTA_USED
    with _QUOTA_LOCK:
        if GEMINI_QUOTA_USED >= GEMINI_QUOTA_LIMIT:
            return False
        GEMINI_QUOTA_USED += 1
        return True


def _hook_tone(text, is_promo):
    t = text.lower()
    if any(ok in t for ok in ["과잉진료", "손해율", "도덕적 해이", "도수치료", "비급여 누수", "의사 탓", "보험금 누수"]):
        return "손해율"
    return "경쟁사" if is_promo else "일반"


def _strip_hook_label(h):
    for lab in ("💡 현장 화법 포인트:", "💡 경쟁사 상품 참고 메모:"):
        h = h.replace(lab, "")
    return h.strip()


def generate_sales_hooks_batch(items):
    """기사 여러 건의 현장 화법을 한 번의 Gemini 요청으로 만든다(하루 요청 수 절약).
    items: [{"title","body","is_promo"}]. 돌려주는 값: 같은 길이의 리스트, 못 만든 칸은 ""."""
    out = [""] * len(items)
    if DISABLE_GEMINI_FLAG or not items:
        return out
    api_key = get_gemini_api_key()
    if not api_key:
        return out
    for start in range(0, len(items), NEWS_HOOK_BATCH):
        chunk = items[start:start + NEWS_HOOK_BATCH]
        if gemini_day_out(api_key):
            print("      [Gemini] 하루 한도 소진 → 남은 화법은 스마트 파서")
            break
        if not _take_quota():
            print(f"      [Gemini 안전 쿼터 소진 ({GEMINI_QUOTA_USED}/{GEMINI_QUOTA_LIMIT}회)] 남은 화법은 스마트 파서")
            break
        blocks = []
        for i, it in enumerate(chunk, 1):
            body = (it.get("body") or "")[:900] or "본문 없음"
            blocks.append(f"[{i}] 말투: {_hook_tone(it['title'] + ' ' + body, it.get('is_promo'))}\n제목: {it['title']}\n본문: {body}")
        prompt = (
            "당신은 보험 영업 현장을 지원하는 마케팅 컨설턴트입니다. 아래 기사마다 설계사가 고객에게 바로 쓸 1~2문장 현장 화법을 쓰십시오.\n"
            "[공통 조건] 기사 속 구체적 수치(%, 원, 건) 또는 고유명사(병명, 약제명, 기관명, 특약명)를 최소 1개 직접 인용하고, 고객에게 질문하거나 보장 점검을 제안하는 자연스러운 문장으로.\n"
            "[말투별 조건]\n"
            "- 일반: 팩트를 바탕으로 보장 점검을 제안.\n"
            "- 손해율: 상품 비교 톤 금지. 손해율 악화·과잉진료 단속으로 비급여 보장 축소·심사 강화가 우려되니 기존 실손·비급여 보장을 미리 점검하자는 톤.\n"
            "- 경쟁사: 타사 출시 팩트를 언급하되 '우리 상품 대비 보장 차별점과 우위를 미리 점검해 두세요'라는 비교·견제용 참고 메모 톤.\n\n"
            + "\n\n".join(blocks)
            + '\n\n[출력 JSON 형식] {"hooks": [{"id": 1, "sales_hook": "1~2문장"}, ...]} — 모든 기사 번호를 빠짐없이.'
        )
        try:
            resp = gemini_generate(api_key, prompt, temperature=0.2, timeout_ms=BATCH_TIMEOUT_MS)
            data = json.loads(resp.text)
            got = 0
            for h in (data.get("hooks") or []):
                try:
                    k = int(h.get("id")) - 1
                except Exception:
                    continue
                txt = _strip_hook_label(str(h.get("sales_hook") or ""))
                if 0 <= k < len(chunk) and txt and txt.lower() != "null":
                    out[start + k] = txt
                    got += 1
            GEMINI_STATS["gemini_success"] += got
            print(f"      [Gemini 묶음 화법] {got}/{len(chunk)}건 성공 (쿼터 {GEMINI_QUOTA_USED}/{GEMINI_QUOTA_LIMIT})")
        except Exception as e:
            print(f"      [Gemini 묶음 화법 실패] ({(str(e) or type(e).__name__)[:60]}) -> 이 묶음은 스마트 파서")
    GEMINI_STATS["total_articles"] += len(items)
    GEMINI_STATS["fallback_api_failed"] += sum(1 for h in out if not h)
    return out


def analyze_youtube_videos_batch(videos):
    """영상 여러 건의 요약·해시태그를 한 번의 Gemini 요청으로. 못 만든 칸은 None."""
    out = [None] * len(videos)
    if DISABLE_GEMINI_FLAG or not videos:
        return out
    api_key = get_gemini_api_key()
    if not api_key or gemini_day_out(api_key) or not _take_quota():
        return out
    blocks = [f"[{i}] 제목: {v.get('title', '')}\n설명: {(v.get('description') or '')[:400]}" for i, v in enumerate(videos, 1)]
    prompt = ("아래 유튜브 영상마다 보험 설계사가 참고할 1~2문장 한국어 요약과 핵심 명사 해시태그 2~4개를 만드십시오.\n\n"
              + "\n\n".join(blocks)
              + '\n\n[출력 JSON 형식] {"videos": [{"id": 1, "summary": "...", "hashtags": ["#태그", ...]}, ...]}')
    stop = {"이것", "진짜", "놓치면", "필수", "추천", "영상", "분석", "꿀팁", "지금", "오늘", "내일",
            "방법", "이유", "이유는", "가지", "가지고", "하는", "통해", "대한", "관련"}
    try:
        data = json.loads(gemini_generate(api_key, prompt, temperature=0.2, timeout_ms=BATCH_TIMEOUT_MS).text)
        for v in (data.get("videos") or []):
            try:
                k = int(v.get("id")) - 1
            except Exception:
                continue
            summary = str(v.get("summary") or "").strip()
            tags = []
            for tag in (v.get("hashtags") or []):
                t = str(tag).replace("#", "").strip()
                if len(t) >= 2 and t not in stop:
                    tags.append(f"#{t}")
            if 0 <= k < len(videos) and summary and len(tags) >= 2:
                out[k] = {"summary": summary, "hashtags": tags[:4]}
        print(f"      [Gemini 묶음 영상 요약] {sum(1 for o in out if o)}/{len(videos)}건 성공")
    except Exception as e:
        print(f"      [Gemini 묶음 영상 요약 실패] ({(str(e) or type(e).__name__)[:60]}) -> 스마트 파서")
    return out


# Gemini API 일일 안전 쿼터 관리자
GEMINI_QUOTA_LIMIT = 16
GEMINI_QUOTA_USED = 0
_USED_HOOKS = set()  # 이번 실행에서 이미 쓴 스마트 파서 화법 (카드 간 문장 중복 방지)

def generate_smart_fact_hook(title: str, body: str, category: str, is_promo: bool = False) -> str:
    """
    Gemini API 미구동 시에도 기사 제목과 크롤링 본문에서 수치/고유명사를 파싱하여
    제목 재인용(복붙) 없이 기사별 100% 자연스럽고 고유한 팩트 화법을 생성하는 메인 고도화 스마트 파서
    """
    text = (title + " " + (body or "")).strip()

    # 과잉진료 / 실손 손해율 / 비급여 누수 관련 기사 감지 전용 폴백 톤 (최우선 분기)
    is_overtreatment = any(ok in text for ok in ["과잉진료", "손해율", "도덕적 해이", "도수치료", "비급여 누수", "의사 탓", "보험금 누수"])
    if is_overtreatment:
        return "실손 손해율 악화 및 과잉진료 단속 강화로 인해 향후 비급여 보장 축소 및 지급 심사 강화가 우려됩니다. 기존 보유 중인 실손 및 비급여 수술비 보장 한도를 사전에 점검하고 대비하시는 것을 권유합니다."

    if is_promo:
        return "경쟁 타사의 최신 상품 출시 및 특약 한도 변경 동향입니다. 타사의 보장 조건 및 특약 구성을 체크하고, 삼성화재 기존 보장 대비 차별점 및 우위를 사전에 안내해 보세요."
    
    # 완화/지원/상한제 감지 가드레일 (문맥 180도 반대 왜곡 방지)
    relief_kws = ["의료비 부담 완화", "부담 완화", "의료비 완화", "본인부담 상한제", "100만 원 상한제", "100만원 상한제", "지원 조례", "입법예고"]
    is_relief_context = any(rk in text.lower() for rk in relief_kws)

    # 1. 팩트 추출: 주제어(병명/약/제도 용어)와 금액을 분리해서 추출
    #  - 병명 단독("유방암")도 잡히도록 앞 글자를 0개 이상(*) 허용 (기존 +는 단독 병명을 놓쳐 서로 다른 기사 카드에 같은 문장이 찍혔음)
    #  - 숫자는 문장 주어로 쓰지 않음 ("80% 조건의 보장 한도 축소", "(7%)" 같은 비문 방지 — 카드 제목에 이미 수치가 보임)
    #  - 금액만 소수점/천단위 포함해 보조 문장으로 언급 ("37.7%"가 "7%"로 잘리던 정규식 버그 수정)
    topic_words = re.findall(r"[가-힣A-Za-z0-9]*(?:대장암|위암|폐암|간암|유방암|췌장암|갑상선암|전립선암|혈액암|림프종|백혈병|희귀질환|난치질환|치매|뇌졸중|심근경색|치료제|신약|수술비|치료비|진료비|통원비|비급여|고지의무|리모델링|상한제|산정특례|간병비|간병인|특약|실손)", text)
    topics = []
    for w in topic_words:
        if len(w) >= 2 and w not in topics:
            topics.append(w)
    topic = topics[0] if topics else None
    money = next(iter(re.findall(r"\d+(?:[.,]\d+)*\s?(?:천만|백만|만|억|조)\s?원", text)), None)
    money_note = f" 기사에 나온 금액({money})도 상담 때 함께 짚어 보세요." if money else ""

    # 치료 화법의 주어는 병명/약 이름만 사용 ("실손 관련 새 치료 소식" 같은 비문 방지)
    med_topic = next((w for w in topics if re.search(r"(암|종|병|질환|치매|뇌졸중|심근경색|치료제|신약)$", w)), None)

    # 2. 제목 MD5 해시 기반 문장 뼈대 템플릿 로테이션 (반복 인상 제거)
    pattern_idx = int(hashlib.md5(title.encode('utf-8')).hexdigest(), 16) % 4

    def _pick(templates):
        # 같은 실행에서 이미 쓴 문장은 건너뛰어 카드마다 화법이 겹치지 않게 함 (간병 카드 3장이 같은 문장이던 문제)
        for k in range(len(templates)):
            cand = templates[(pattern_idx + k) % len(templates)]
            if cand not in _USED_HOOKS:
                break
        _USED_HOOKS.add(cand)
        return cand

    if is_relief_context:
        return f"{topic + ' 관련 ' if topic else ''}의료비 부담을 줄이는 지원 정책이 추진되고 있습니다. 공적 지원이 늘어나도 비급여·간병비는 여전히 본인 부담이니, 지원 범위와 함께 보유 보험의 보장 틈새를 안내해 보세요."

    if category == "질병·치료비 리얼리티":
        templates = [
            f"{med_topic or '고가 신약·신의료기술'} 관련 소식입니다. 치료가 길어질수록 비급여 약제비와 치료비 부담이 커지니, 기존 보장으로 충분히 커버되는지 점검해 드리세요.",
            f"{med_topic or '중증질환'} 치료 환경이 빠르게 바뀌고 있습니다. 표적항암·신약 치료비와 비급여 통원비 보장 한도가 지금 기준에 맞는지 확인해 보세요.",
            f"{med_topic or '중증질환'} 소식처럼 고액 치료비가 드는 사례가 늘고 있습니다. 진단비만으로는 부족할 수 있으니 치료비·간병비까지 이어지는 보장 공백을 미리 설계해 드리세요.",
            f"{med_topic or '중증질환'} 관련 치료비 부담이 커지고 있습니다. 보유 중인 건강보험이 실제 치료비를 얼마나 돌려주는지 보장 실효성을 점검해 드리세요."
        ]
        return _pick(templates) + money_note

    elif category == "제도·정책 이슈":
        # 보험금 심사·보상 기사와 건강보험 급여 기사는 화법이 달라야 함
        # (기존에는 "신약 건보 적용까지 2년" 기사에도 "보험금 청구·심사 기준" 문장이 붙었음)
        if any(k in text for k in ["금감원", "심사", "보상", "보험금", "청구", "의료자문", "고지의무"]):
            templates = [
                "금융당국이 보험 심사·보상 기준을 손보고 있습니다. 변경 전후 보장 조건을 비교해 기존 가입 조건의 이점을 안내해 보세요.",
                "보험금 청구·심사 기준이 달라지고 있습니다. 가입 고객님의 기존 실손·보장이 그대로 유지되는지 사전에 확인해 드리세요.",
                "보험금 심사가 깐깐해질수록 약관과 보장 범위를 정확히 아는 설계사가 힘이 됩니다. 고객님의 청구 가능 항목을 미리 정리해 드리세요.",
                "보상 기준 변화는 고객이 먼저 묻기 전에 알려드릴 때 신뢰가 쌓입니다. 달라진 기준과 기존 보장의 차이를 안내해 보세요."
            ]
        else:
            templates = [
                f"{topic or '건강보험'} 관련 제도 변경 소식입니다. 기존 실손·수술비 보장이 바뀐 기준에서도 그대로 유효한지 점검해 드리세요.",
                f"{topic or '건강보험'} 관련 급여 기준이 바뀌고 있습니다. 급여 적용 전까지는 비급여 부담이 크니, 보유 보장의 치료비 한도를 점검해 드리세요."
            ]
        return _pick(templates) + money_note

    elif category == "간병·돌봄 대란":
        # (기존에는 간병 분기가 없어 간병 기사가 맨 아래 일반 문구로 빠졌음)
        templates = [
            "간병비 부담이 가계를 위협하는 수준으로 커지고 있습니다. 간병인 사용일당·간병비 보장이 준비돼 있는지 점검해 드리세요.",
            "요양·간병이 필요한 순간은 예고 없이 찾아옵니다. 치매·장기요양 진단비와 간병인 지원 보장을 미리 설계해 드리세요.",
            "간병 문제는 곧 가족 전체의 경제 문제입니다. 간병인 지원·간병비 보장에 공백이 없는지 함께 확인해 보세요.",
            "간병 비용 상승은 은퇴 자산을 빠르게 잠식합니다. 노후 준비와 함께 간병 보장을 점검하시길 권유합니다."
        ]
        return _pick(templates) + money_note

    elif category == "상품·시장 동향":
        # 기사에 실제로 절판/한도 축소/보험료 인상 신호가 있을 때만 그 화법을 쓴다
        # (기존에는 무관한 기사에도 "보장 한도 축소 및 절판 전…" 문구가 붙었음)
        if any(k in text for k in ["절판", "한도 축소", "한도축소", "판매 중단"]):
            return "보장 한도 축소·절판 소식입니다. 변경 전 현재 가입 조건의 이점을 고객님께 빠르게 안내해 보세요." + money_note
        if any(k in text for k in ["보험료 인상", "인상 예고", "인상률"]):
            return "보험료 인상 흐름이 이어지고 있습니다. 인상 전 현재 조건으로 가입·리모델링하는 이점을 안내해 보세요." + money_note
        if any(k in text for k in ["청구", "보험금", "환급"]):
            return "보험금 청구 관련 소식입니다. 고객님이 놓친 청구가 없는지 함께 확인해 드리면 신뢰를 쌓는 좋은 계기가 됩니다." + money_note
        if any(k in text for k in ["수술", "치료비", "진료비", "비급여"]):
            return "수술·치료비 부담을 다룬 소식입니다. 수술비·비급여 치료비 특약이 고객님 보장에 들어 있는지, 한도는 충분한지 점검해 보세요." + money_note
        templates = [
            "보험 시장 흐름이 바뀌고 있습니다. 타사 상품과 비교해 삼성화재 보장의 강점을 정리해 두시면 상담에 도움이 됩니다.",
            f"{topic or '주요 특약'} 관련 상품 경쟁이 치열해지고 있습니다. 현재 가입 중인 특약의 비교 우위를 사전에 점검해 보세요."
        ]
        return _pick(templates) + money_note

    else:
        return "최근 업데이트된 보장 동향을 바탕으로 고객님의 보장 자산 현황을 점검하고 필요한 준비를 상담해 보세요." + money_note




def resolve_google_news_url(google_url, timeout=5):
    # 구글뉴스 RSS URL을 실제 기사 원본 URL로 변환 (먼저 구글 뉴스 화면 방식으로 풀고, 안 되면 예전 방식)
    real = gnews_link.resolve(google_url, timeout=max(timeout, 6))
    if real:
        return real
    try:
        ctx = ssl.create_default_context()
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
            "Accept": "text/html,application/xhtml+xml",
            "Accept-Language": "ko-KR,ko;q=0.9",
        }
        req = urllib.request.Request(google_url, headers=headers)
        # 리다이렉트를 자동으로 추적
        with urllib.request.urlopen(req, context=ctx, timeout=timeout) as resp:
            final_url = resp.geturl()
            # 구글뉴스가 아닌 실제 기사 URL로 이동된 경우
            if "news.google.com" not in final_url:
                return final_url
            html_bytes = resp.read(20000)  # 앞부분만 읽기
        
        try:
            html = html_bytes.decode("utf-8")
        except UnicodeDecodeError:
            html = html_bytes.decode("euc-kr", errors="replace")
        
        # 구글뉴스 JS redirect에서 실제 URL 추출 시도
        patterns = [
            r'data-n-au="([^"]+)"',
            r'"url":"(https?://(?!news\.google)[^"]+)"',
            r'<a[^>]+href="(https?://(?!news\.google\.com)[^"]+)"[^>]*>',
        ]
        for pat in patterns:
            m = re.search(pat, html)
            if m:
                url = m.group(1).replace('\\u003d', '=').replace('\\u0026', '&')
                if "google.com" not in url:
                    return url
        return None
    except Exception:
        return None


def fetch_article_body(url, max_chars=400, timeout=4):
    # og:description 메타태그 및 네이버 블로그 전용 초고속 파서
    try:
        ctx = ssl.create_default_context()
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
        headers = {
            "User-Agent": "Mozilla/5.0 (iPhone; CPU iPhone OS 16_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/16.0 Mobile/15E148 Safari/604.1",
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "ko-KR,ko;q=0.9",
        }
        
        target_url = url
        if "news.google.com" in url:
            resolved = resolve_google_news_url(url)
            if resolved:
                target_url = resolved

        # 네이버 블로그 링크일 경우 모바일 전용 URL로 전환하여 본문 스크래핑 성공률 100%로 보장
        if "blog.naver.com" in target_url and "m.blog.naver.com" not in target_url:
            target_url = target_url.replace("blog.naver.com", "m.blog.naver.com")

        req = urllib.request.Request(target_url, headers=headers)
        with urllib.request.urlopen(req, context=ctx, timeout=timeout) as resp:
            html_bytes = resp.read(50000)  # 앞 50KB 읽기

        try:
            html = html_bytes.decode("utf-8")
        except UnicodeDecodeError:
            html = html_bytes.decode("euc-kr", errors="replace")

        # 1. og:description 메타 태그 검색
        og_desc = re.search(r'<meta[^>]+property=["\']og:description["\'][^>]+content=["\'](.*?)["\']', html, re.I | re.DOTALL)
        if not og_desc:
            og_desc = re.search(r'<meta[^>]+name=["\']description["\'][^>]+content=["\'](.*?)["\']', html, re.I | re.DOTALL)

        if og_desc:
            text = og_desc.group(1).strip()
            text = re.sub(r'\s+', ' ', text)
            if len(text) > 15:
                return text[:max_chars]

        # 2. 네이버 블로그 본문 텍스트 직접 추출 (fallback)
        blog_body = re.search(r'<div[^>]+class=["\'].*?(?:se-main-container|post_main|se-component).*?["\'][^>]*>(.*?)</div>', html, re.I | re.DOTALL)
        if blog_body:
            clean_text = re.sub(r'<[^>]+>', ' ', blog_body.group(1))
            clean_text = re.sub(r'\s+', ' ', clean_text).strip()
            if len(clean_text) > 15:
                return clean_text[:max_chars]

        # 3. 일반 p 태그 텍스트 추출 (fallback)
        paragraphs = re.findall(r'<p[^>]*>(.*?)</p>', html, re.I | re.DOTALL)
        p_texts = [re.sub(r'<[^>]+>', '', p).strip() for p in paragraphs if len(re.sub(r'<[^>]+>', '', p).strip()) > 20]
        if p_texts:
            return " ".join(p_texts)[:max_chars]

        return ""
    except Exception as e:
        return ""




def analyze_youtube_video(title, description, channel="", use_gemini=True):
    global GEMINI_QUOTA_USED
    api_key = get_gemini_api_key() if use_gemini else None
    clean_title = re.sub(r'\[.*?\]|\(.*?\)', '', title).strip()
    
    STOP_WORDS = {
        "이것", "진짜", "놓치면", "필수", "추천", "영상", "분석", "꿀팁", "지금", "오늘", "내일",
        "방법", "이유", "이유는", "가지", "가지고", "하는", "통해", "대한", "관련"
    }

    if DISABLE_GEMINI_FLAG:
        print(f"      [디버그 플래그 --no-gemini] 유튜브 요약 Gemini 호출 건너뜀")
        api_key = None

    if api_key and clean_title:
        with _QUOTA_LOCK:
            if GEMINI_QUOTA_USED >= GEMINI_QUOTA_LIMIT:
                print(f"      [Gemini 안전 쿼터 소진 ({GEMINI_QUOTA_USED}/{GEMINI_QUOTA_LIMIT}회)] 유튜브 요약 폴백")
                api_key = None
            else:
                GEMINI_QUOTA_USED += 1

    if api_key and clean_title:
        try:
            from google import genai
            from google.genai import types

            prompt = (
                f"유튜브 영상 제목: {title}\n"
                f"설명: {description[:500]}\n"
                "요약과 해시태그를 JSON으로 반환하세요."
            )

            response = gemini_generate(api_key, prompt, temperature=0.2)

            data = json.loads(response.text)
            summary_text = data.get("summary", "").strip()
            hashtags_raw = data.get("hashtags", [])

            # 해시태그 2차 가드레일 (불용어 제거 및 의미 있는 명사 검증)
            valid_tags = []
            for tag in hashtags_raw:
                clean_tag = tag.replace('#', '').strip()
                if len(clean_tag) >= 2 and clean_tag not in STOP_WORDS:
                    valid_tags.append(f"#{clean_tag}")

            if summary_text and len(valid_tags) >= 2:
                print(f"      [Gemini 2.5 Flash] 유튜브 개별 요약 성공: '{clean_title[:20]}...'")
                return {
                    "summary": summary_text,
                    "hashtags": valid_tags[:4]
                }
        except Exception as e:
            print(f"      [Gemini 2.5 Flash 유튜브 요약 오류] {e}")
    else:
        print(f"      [정보] GEMINI_API_KEY 미설정으로 스마트 팩트 파서(Fallback) 구동: '{clean_title[:20]}...'")

    # 2단계: 스마트 팩트 파서 (Gemini 미구동 시에도 영상 제목/설명에서 팩트 명사 및 숫자 추출하여 고품질 요약 생성)
    # 제목 및 본문에서 구체적 수치/보험 팩트 패턴 파싱
    # (전화번호/영상 타임라인이 숫자 팩트로 잘못 추출되는 것을 방지하기 위해 먼저 제거)
    fact_source_text = title + " " + description
    fact_source_text = re.sub(r'01[016789][-.\s]?\d{3,4}[-.\s]?\d{4}', '', fact_source_text)
    fact_source_text = re.sub(r'\d{2,4}[-.]\d{3,4}[-.]\d{4}', '', fact_source_text)
    fact_source_text = re.sub(r'\d{1,2}:\d{2}(:\d{2})?', '', fact_source_text)
    # 단위가 붙은 수치만 추출 (단위 선택형이면 "7가지"의 7, "26년9월"의 9 같은 무의미한 숫자가 잡혔음)
    # 소수점/천단위 포함, "6천만원"이 "6"으로 잘리지 않도록 천만/백만 단위 우선
    numbers = []
    for n in re.findall(r'\d+(?:[.,]\d+)*\s?(?:천만\s?원|백만\s?원|만\s?원|억\s?원|천만|백만|만|억|원|%|배)', fact_source_text):
        if n not in numbers:
            numbers.append(n)
    keywords = [w for w in re.findall(r'[가-힣a-zA-Z0-9]+', title + " " + description) 
                if len(w) >= 2 and w not in STOP_WORDS and not w.isdigit()]
    
    # 의미 있는 해시태그 4개선정 (조사성 단어 제외)
    insurance_core_kws = ["수술비", "암보험", "실손보험", "비급여", "표적항암", "독감", "간병비", "유병자", "간편심사", "리모델링", "뇌혈관", "허혈성", "종수술비", "상해", "질병"]
    selected_tags = []
    
    # 1순위: 제목/설명 내 주요 보험 전문 용어
    for kw in keywords:
        if any(ik in kw for ik in insurance_core_kws) and f"#{kw}" not in selected_tags:
            selected_tags.append(f"#{kw}")
            if len(selected_tags) >= 4:
                break
                
    # 2순위: 기타 2자 이상 일반 명사 (불용어 제외)
    if len(selected_tags) < 4:
        for kw in keywords:
            if kw not in STOP_WORDS and f"#{kw}" not in selected_tags:
                selected_tags.append(f"#{kw}")
                if len(selected_tags) >= 4:
                    break

    # 3순위: 기본 태그 보충
    default_tags = ["#보장분석", "#삼성화재", "#실전화법", "#보장점검"]
    for dt in default_tags:
        if len(selected_tags) < 4 and dt not in selected_tags:
            selected_tags.append(dt)

    # 스마트 팩트 문장 조합 (템플릿 문구 전면 제거 및 제목/본문 팩트 결합)
    # 설명란에서 링크·구매처·구독 유도 등 홍보 문장을 걷어내고 내용 문장만 최대 110자까지 사용
    # (기존에는 설명 앞 100자를 그대로 붙여 "채널 : https://... 구매 링크 교보문고:" 같은 문구가 카드에 노출됐음)
    junk_marks = ["http", "www.", "@", "#", "채널", "구독", "좋아요", "알림", "구매", "링크", "문의", "상담",
                  "카톡", "카카오", "오픈채팅", "인스타", "블로그", "협찬", "광고", "교보문고", "예스24", "yes24", "쿠팡"]
    desc_sents = [s.strip() for s in re.split(r'(?<=[.?!])\s+|\n+', description or "")
                  if len(re.findall(r'[가-힣]', s)) >= 8 and not any(j in s.lower() for j in junk_marks)]
    desc_fact = ""
    for s in desc_sents:
        if len(desc_fact) + len(s) > 110:
            break
        desc_fact = (desc_fact + " " + s).strip()
    if not desc_fact and desc_sents:
        desc_fact = desc_sents[0][:107].rsplit(' ', 1)[0] + "…"
    num_note = f" 영상 속 핵심 수치는 {', '.join(numbers[:2])}입니다." if numbers else ""
    
    smart_summary = (f"{channel or '보험 전문'} 채널의 '{clean_title}' 영상입니다.{num_note} "
                     + (desc_fact or "고객 상담 전 영상에서 다룬 보장 항목을 함께 점검해 보세요."))

    return {
        "summary": smart_summary,
        "hashtags": selected_tags[:4]
    }

def is_photo_news_url(url):
    # 포토 전용 섹션 URL 배제 함수
    url_lower = (url or "").lower()
    photo_patterns = [
        "news1.kr/photos/", "/photos/", "/photo/", "photo.naver.com", 
        "photonews", "/photogallery/", "yonhapnews.co.kr/photos/",
        "isplus.com/photo", "sports.donga.com/photo"
    ]
    return any(p in url_lower for p in photo_patterns)

def validate_theme_domain(cat_id, text):
    # 각 테마별 필수 핵심 도메인 단어 검증 및 금융대출/자극적 픽션 뉴스 철통 배제
    t_lower = (text or "").lower()
    
    # 0. 전 테마 공통 강력 배제어 (주택담보대출, 금리, 자극적 오피니언/픽션)
    loan_and_opinion_blocks = [
        "주택담보대출", "주담대", "사업자 대출", "대출 금리", "대출 규제", "담보 대출", "대출 한도",
        "석유자본", "테러 시작", "2000만 사망", "[칼럼]", "[사설]", "[오피니언]", "[기여]", "[시론]",
        "유상증자", "무상증자", "공시", "상장폐지", "회계감리", "감사의견", "불성실공시"
    ]
    for b in loan_and_opinion_blocks:
        if b in t_lower:
            return False

    # 부고 / 인사 / 동정 기사 원천 차단
    if any(ex in t_lower for ex in ["부친상", "모친상", "장인상", "장모상", "빙부상", "빙모상", "부고", "부의", "별세", "부음", "삼가 고인", "인사동정", "발령"]):
        return False

    if cat_id in ["hospital_cost", "medtech"]: # 질병·치료비 리얼리티
        required = ["보험", "질병", "치료", "진료", "병원", "약", "급여", "환자", "수술", "의료", "암", "비급여", "본인부담", "치료비"]
    elif cat_id == "new_medtech": # 신의료기술 — 제목에 기술 평가·선진입 단어가 있어야 통과
        required = ["신의료기술", "혁신의료기술", "선진입", "혁신의료기기", "신의료"]
    elif cat_id == "caregiving": # 간병·돌봄 대란
        required = ["간병비", "간병인", "간병파산", "간병지옥", "요양", "돌봄", "간병"]
    elif cat_id in ["medical_policy", "trade_press"]: # 의료정책·전문지 — 보험·환자 부담과 이어지는 말이 있어야 통과
        required = ["상급종합병원", "상급종병", "진료권역", "약평위", "암질심", "급여", "본인부담", "환자", "입원", "수술", "신약", "약가"]
    elif cat_id in ["silson", "fss_reform", "reform_insurance"]: # 제도·정책 이슈
        required = ["보험", "금융", "금감원", "건보", "실손", "의료", "제도", "정책", "급여", "가이드라인", "개정"]
    elif cat_id == "product_trend": # 상품·시장 동향 (대출 저당물 '담보' 제외하고 '보험담보' '특약' 등 민간보험 관련만 통과)
        if any(lk in t_lower for lk in ["대출", "주담대", "금리", "이자", "저당"]):
            return False
        required = ["보험", "상품", "특약", "수술비", "손해율", "보장", "절판", "신상품", "한도"]
    else:
        return True
        
    return any(req in t_lower for req in required)

def is_outdated_content(title):
    # 제목 및 언론사를 분석해 과거 정보나 선진국 외 불필요한 해외 뉴스 차단
    title_lower = title.lower()
    
    # 1. 동남아 및 기타 개발도상국 관련 단어 원천 차단 (블랙리스트)
    block_regions = [
        "베트남", "vietnam", "viet", "hanoi", "호치민", "하노이", "인도네시아", "필리핀", 
        "태국", "캄보디아", "라오스", "미얀마", "방글라데시", "몽골", "우즈벡", "네팔",
        "스리랑카", "파키스탄", "인도", "india", "말레이시아", "싱가포르", "싱가폴"
    ]
    for br in block_regions:
        if br in title_lower:
            print(f"      [필터링] 허용되지 않은 국가/지역 정보 차단: {br} ({title})")
            return True
            
    # 2. 선진국(한국, 미국, 유럽, 일본, 중국, 호주 등) 정보만 허용되도록 명확히 필터
    
    # 3. 역사 속으로 사라진 옛 보험사 키워드 차단
    old_companies = [
        "제일화재", "제일화재해상", "그린화재", "그린손해", "lig손해", "lig희망", 
        "현대라이프", "에르고다음", "알리안츠", "알리안츠생명", "카디프생명", "pca생명"
    ]
    for comp in old_companies:
        if comp in title_lower:
            print(f"      [필터링] 폐업/인수된 옛 보험사 정보 차단: {comp} ({title})")
            return True
            
    # 4. 2024년 이전의 과거 연도가 명시적으로 제목에 포함된 경우 차단
    for year in range(2000, 2024):
        if str(year) in title_lower:
            print(f"      [필터링] 과거 연도 정보 차단: {year}년 ({title})")
            return True
            
    return False

def fetch_category_news(cat_id, info, limit=8):
    # 구글 뉴스 RSS를 사용하여 각 테마별 실시간 뉴스 수집
    recent_published_urls, recent_published_titles = load_recent_urls()
    query = info["query"]
    time_param = "when:2d"
    full_query = f"{query} {time_param}" if not cat_id.startswith("site:") else query
    encoded_query = urllib.parse.quote(full_query)
    url = f"{RSS_BASE_URL}?q={encoded_query}&hl=ko&gl=KR&ceid=KR:ko"
    
    print(f"[정보] '{info['label']}'({cat_id}) 데이터 수집 중...")
    context = ssl._create_unverified_context()
    
    try:
        # 구글 뉴스 RSS의 일시적 503/타임아웃에 재시도 없이 카테고리 전체가 통째로 유실되던 문제 보완
        # (2026-09-30 09개 테마 전부 503으로 실패, 브리핑이 청원·유튜브 3건만 남았던 실제 사고)
        req = urllib.request.Request(url, headers=HEADERS)
        xml_data = None
        last_err = None
        for attempt in range(3):
            try:
                with urllib.request.urlopen(req, timeout=15, context=context) as response:
                    xml_data = response.read()
                break
            except Exception as e:
                last_err = e
                if attempt < 2:
                    print(f"      [{info['label']}] RSS 요청 실패({e}) -> {attempt + 1}회차 재시도")
                    time.sleep(2 * (attempt + 1))
        if xml_data is None:
            raise last_err

        root = ET.fromstring(xml_data)
        items = []
        
        def _pubdate_key(it):
            el = it.find('pubDate')
            try:
                d = parsedate_to_datetime(el.text)
                if d.tzinfo is None:
                    d = d.replace(tzinfo=timezone.utc)
                return d.timestamp()
            except Exception:
                return 0.0

        _raw_items = root.findall('.//item')
        try:
            _raw_items = sorted(_raw_items, key=_pubdate_key, reverse=True)
        except Exception:
            pass
        _raw_items = _raw_items[:limit * 6]

        for item in _raw_items:
            title_el = item.find('title')
            link_el = item.find('link')
            pub_date_el = item.find('pubDate')
            source_el = item.find('source')
            
            raw_title = title_el.text if title_el is not None else ""
            link = link_el.text if link_el is not None else ""
            pub_date_raw = pub_date_el.text if pub_date_el is not None else ""
            source_raw = source_el.text if source_el is not None else "Google News"
            
            # source 태그의 url 속성에서 실제 기사 원본 URL 추출 (구글뉴스 리다이렉트 우회)
            source_url = source_el.get('url', '') if source_el is not None else ''
            
            parts = raw_title.rsplit(' - ', 1)
            if len(parts) == 2:
                clean_title = parts[0]
                source = parts[1]
            else:
                clean_title = raw_title
                source = source_raw
            source = clean_source_name(source, source_raw)

            # [최상단 강제 필터링] 최근 5일 이내 이미 노출되었던 기사 URL 중복 재노출 차단
            if link in recent_published_urls or source_url in recent_published_urls:
                print(f"      [필터링] 최근 14일 이내 이미 배포된 중복 기사 제외: {clean_title}")
                continue

            # [최상단 강제 필터링] URL이 달라도 제목이 유사하면 이미 배포된 것으로 간주 (구글뉴스 리다이렉트 토큰 변동 대응)
            if any(are_titles_similar(clean_title, rt, threshold=0.5) for rt in recent_published_titles if rt):
                print(f"      [필터링] 최근 14일 이내 유사 제목 기사 제외(URL 상이): {clean_title}")
                continue

            # [주제 단위 반복 차단] 다른 매체가 쓴 같은 이야기 (최근 14일 게재 제목과 고유 단어 2개 이상 겹침)
            _rep = bf.find_repeat(clean_title, TOPIC_HISTORY, TOPIC_GENERIC)
            if _rep:
                print(f"      [주제반복] {_rep[0]} '{_rep[1][:25]}'와 같은 이야기({', '.join(_rep[2])}) 제외: {clean_title}")
                continue

            # [최상단 강제 필터링] 포토 전용 섹션 URL 패턴(news1.kr/photos/ 등 사진 캡션 기사) 즉시 차단
            if is_photo_news_url(link) or is_photo_news_url(source_url):
                print(f"      [최상단필터링] 포토 전용 섹션 뉴스 즉시 차단: {clean_title}")
                continue

            # [최상단 강제 필터링] 블로그 껍데기 포스트(티스토리/네이버 글 목록, 카테고리 등) 즉시 차단
            title_chk = (clean_title + " " + raw_title + " " + source + " " + link + " " + source_url).lower()
            if any(b_domain in title_chk for b_domain in ["blog.naver.com", "tistory.com", "velog.io", "티스토리"]):
                if any(j_kw in title_chk for j_kw in ["글 목록", "글목록", "목록", "카테고리", "전체글", "2026/", "2025/"]):
                    print(f"      [최상단필터링] 껍데기 블로그 포스트 즉시 차단: {clean_title}")
                    continue

            
            pub_dt = None
            pub_date_str = ""
            if pub_date_raw:
                try:
                    pub_dt = parsedate_to_datetime(pub_date_raw)
                    pub_date_str = pub_dt.strftime("%Y-%m-%d %H:%M")
                except Exception:
                    pub_date_str = pub_date_raw
            
            # 최근 48시간(2일) 이내 수집
            if pub_dt:
                now_utc = datetime.now(timezone.utc)
                diff = now_utc - pub_dt
                if diff.total_seconds() > 48 * 3600:
                    continue
            
            # 의료개혁/건보(reform_insurance): 지방 지자체/지방 의료원 뉴스 차단하고 서울/수도권/중앙정책 뉴스만 허용
            if cat_id == "reform_insurance":
                local_keywords = ["경남", "전남", "전북", "경북", "강원", "충남", "충북", "제주", "부산", "대구", "광주", "대전", "울산", "창원", "청주", "전주"]
                if any(lk in clean_title or lk in source for lk in local_keywords):
                    print(f"      [필터링] 의료개혁 지방 뉴스 차단: {clean_title}")
                    continue

            title_lower = clean_title.lower()
            source_lower = source.lower()

            # [최상단 강제 필터링] 과거 연도(2023년 이전) 명시, 폐업/인수된 옛 보험사, 동남아 등 지역 뉴스 즉시 차단
            if is_outdated_content(clean_title):
                continue

            # [최상단 강제 필터링] 개인 블로그(네이버블로그/티스토리/벨로그) 게시물은 신뢰도·팩트 검증이 어려워 카테고리 불문 전면 차단
            blog_domains = ["blog.naver.com", "tistory.com", "velog.io"]
            if any(bd in link.lower() for bd in blog_domains) or any(bd in source_url.lower() for bd in blog_domains):
                print(f"      [최상단필터링] 개인 블로그 게시물 전면 차단: {clean_title}")
                continue

            # [최상단 강제 필터링] 지방 소도시명 + 공단 지사/지부 등 지엽적 기관 뉴스 및 군립/시립 요양병원·군비 지원 기사 즉시 차단
            local_cities = ["경주", "포항", "구미", "창원", "전주", "천안", "춘천", "안동", "군산", "목포", "충주", "원주", "제천", "김천", "영주", "상주", "속초", "강릉", "단양", "옥천", "영월", "평창", "정선", "괴산", "보은", "음성"]
            branch_suffixes = ["지사", "지부", "본부", "출장소"]
            if any(city in title_lower and any(bs in title_lower for bs in branch_suffixes) for city in local_cities):
                print(f"      [최상단필터링] 지역 공단 지사/지부 지엽적 뉴스 즉시 차단: {clean_title}")
                continue

            # [최상단 강제 필터링] 군립/시립/구립/도립 시설 및 지자체 예산(군비/시비/도비) 뉴스 (민간 보험 세일즈 무관) 차단
            if is_local_gov_news(title_lower):
                if not any(ik in title_lower for ik in ["실손", "수술비", "암보험", "특약", "약관", "사보험", "삼성화재"]):
                    print(f"      [최상단필터링] 지자체 군립/시립 시설 및 예산 기사 차단: {clean_title}")
                    continue

            # 지엽적인 지역 단체 수상/행사 뉴스 사전 차단 (위더스상, 개소식, 발대식, 표창 등)
            local_event_keywords = ["위더스", "감사패", "표창", "발대식", "개소", "mou", "출범식", "기념식"]
            if any(lk in title_lower for lk in local_event_keywords):
                print(f"      [필터링] 지엽적 행사/수상 뉴스 차단: {clean_title}")
                continue

            # 미용/피부과/성형 개원 뉴스 사전 차단 (보장 대상 제외 무의미 기사 제거)
            if any(kw in title_lower for kw in ["피부과", "성형", "일반의 개원", "미용 시술"]):
                print(f"      [필터링] 미용/피부과 개원 무의미 기사 차단: {clean_title}")
                continue

            # 타사 사회공헌/후원/기부/봉사/나눔 기사 철통 차단 (오직 '삼성화재' 관련 기사만 허용)
            csr_keywords = ["후원", "기부", "봉사", "사회공헌", "나눔", "전달", "장학금", "esg"]
            if any(csr_kw in title_lower for csr_kw in csr_keywords):
                if "삼성화재" not in title_lower and "삼성화재" not in source_lower:
                    print(f"      [필터링] 타사 사회공헌/후원 기사 원천 차단: {clean_title}")
                    continue

            # 농작물/작황 관련 무관 기사 차단 (쌀값·배추값 등 시황 기사가 세제/보장 키워드에 오검색되는 경우)
            crop_keywords = ["농작물", "작황", "재배", "수확량", "쌀값", "배추값", "농산물", "풍작", "흉작", "김장물가"]
            if any(kw in title_lower for kw in crop_keywords):
                print(f"      [필터링] 농작물/작황 관련 무관 기사 차단: {clean_title}")
                continue

            # 해외 정부/제도 관련 기사 차단 (국내 보험 영업과 무관한 일본/미국 등 타국 정책 뉴스)
            foreign_country_kws = ["일본", "미국", "중국", "영국", "프랑스", "독일", "호주", "캐나다", "스위스", "유럽연합"]
            foreign_system_kws = ["정부", "제도", "정책", "당국", "세제", "법안", "의회", "규제", "국채", "중앙은행"]
            if any(fc in title_lower for fc in foreign_country_kws) and any(fs in title_lower for fs in foreign_system_kws):
                if not any(kk in title_lower for kk in ["한국", "국내", "삼성화재", "금감원"]):
                    print(f"      [필터링] 해외제도/정책 관련 무관 기사 차단: {clean_title}")
                    continue

            # 지자체/구청 방문진료 등 단체 복지 사업 기사 (민간 보험 세일즈 무관) 차단
            local_welfare_keywords = ["방문진료", "구청", "주민센터", "동사무소", "보건소 지원", "복지관", "무료 진료", "돌봄 바우처", "동대문구", "성북구", "강북구"]
            if any(kw in title_lower for kw in local_welfare_keywords):
                if not any(ik in title_lower for ik in ["실손", "수술비", "암보험", "비급여", "담보", "약관", "특약", "손해율", "리모델링"]):
                    print(f"      [필터링] 지자체/구청 방문진료 복지 뉴스 차단: {clean_title}")
                    continue

            # 링크(URL) 및 출처(Source) 기반 베트남/동남아 및 지역케이블/SK브로드밴드 차단 필터
            link_lower = link.lower()
            block_urls = [".vn", "vietnam", "viet", "hanoi", "saigon", "indonesia", "thailand", "philippines", "skbroadband", "btvnews", "chbtv"]
            is_foreign_source = False
            for bu in block_urls:
                if bu in link_lower or bu in source_lower:
                    is_foreign_source = True
                    break
            if is_foreign_source:
                print(f"      [필터링] URL/출처 기반 동남아/지역케이블 뉴스 차단: {source} ({link})")
                continue
                
            # 기사 본문 크롤링 - Google RSS 리다이렉트 해원 후 og:description / 네이버 모바일 블로그 파서 구동
            if cat_id not in ["assembly_petition", "youtube"]:
                _pre = evaluate_article_cot(clean_title, "", hook=False)
                # 제목에 보험/치료비 맥락 단어가 있으면 본문을 읽고 판단 (제목만으로 버리던 기사가 하루 57~95건)
                if not _pre["adopted"] and len(_pre["checklist_hits"]) == 0 and not _pre["has_context"]:
                    print(f"      [사전탈락] 제목 단계 영업관련성 0 → 크롤링 생략: {clean_title[:30]}")
                    continue

            print(f"        [본문크롤링] {clean_title[:30]}...")
            real_url = resolve_google_news_url(link) or link

            if is_photo_news_url(real_url):
                print(f"      [필터링] 리다이렉트 포토 전용 섹션 뉴스 차단: {clean_title}")
                continue

            article_body = fetch_article_body(real_url)
            
            # 크롤링 실패 시 RSS description으로 폴백
            if not article_body:
                desc_el = item.find('description')
                raw_desc = desc_el.text if desc_el is not None else ""
                article_body = re.sub(r'<[^>]*>', '', raw_desc).strip()
                article_body = article_body.split('&nbsp;')[0].strip()
            
            # 2차 도메인 관련도 필터링: 해당 테마 필수 키워드가 제목+본문에 1개 이상 없으면 제외 (주담대/금리 대출뉴스 차단)
            if not validate_theme_domain(cat_id, clean_title + " " + (article_body or "")):
                print(f"      [2차 도메인 검증 탈락] 테마 도메인 무관 기사 차단: {clean_title}")
                continue
            
            # 블로그(네이버블로그, 티스토리 등) 껍데기 글 목록 및 수집 미흡 포스트 100% 자동 제외 (Drop)
            is_blog = any(b_domain in link.lower() for b_domain in ["blog.naver.com", "tistory.com", "velog.io"])
            junk_blog_keywords = ["글 목록", "목록", "카테고리", "전체글", "글목록", "티스토리", "tistory"]
            
            # 1. 블로그 제목이 단순 '글 목록' 이거나 껍데기 키워드 포함 시 필터링
            if is_blog and any(j_kw in clean_title.lower() for j_kw in junk_blog_keywords):
                print(f"      [필터링] 껍데기 블로그 목록/카테고리 포스트 제외: {clean_title}")
                continue

            # 2. 블로그 본문 수집 실패/내용 미흡 시 필터링
            if is_blog and (not article_body or len(article_body) < 20 or article_body.strip() == clean_title.strip()):
                print(f"      [필터링] 내용 부실 블로그 포스트 자동 제외: {clean_title}")
                continue
                
            if not article_body or len(article_body) < 15 or article_body == clean_title:
                # 본문 부실 시 제목만으로 CoT를 평가하도록 빈 문자열 유지
                # (주의: 여기에 "보장"/"보험" 등 실제 CoT 판별 키워드와 겹치는 단어를 채워 넣으면
                #  본문 크롤링 실패 기사가 가짜로 맥락 검증을 통과하는 허점이 생긴다 — 실제 겪은 버그)
                article_body = ""
            
            # 6단계 Chain of Thought (CoT) 영업 관련성 및 인사이트 평가
            cot_eval = evaluate_article_cot(clean_title, article_body, hook=False)  # 화법은 최종 선정 뒤 attach_sales_hooks()에서 생성
            
            # 일반 뉴스 카테고리의 경우 CoT 영업 관련성 검증 미달(adopted==False) 시 즉시 제외
            if cat_id not in ["assembly_petition", "youtube"] and not cot_eval["adopted"]:
                print(f"      [CoT 탈락] 영업 관련성 미달 기사 제외: {clean_title}")
                continue

            sales_insight = cot_eval["sales_hook"] if cot_eval["sales_hook"] else article_body
            cat_label = cot_eval["category"] if cot_eval.get("category") else info["label"]

            # CoT에서 최종 판정된 카테고리에 맞춰 뱃지 색상 및 속성 동적 동기화
            badge_color = info["badge_color"]
            badge_bg = info["badge_bg"]
            target_cat_id = cat_id
            
            if cat_label == "제도·정책 이슈":
                badge_color = "#3B82F6"
                badge_bg = "rgba(59, 130, 246, 0.1)"
                target_cat_id = "silson"
            elif cat_label == "질병·치료비 리얼리티":
                badge_color = "#10B981"
                badge_bg = "rgba(16, 185, 129, 0.1)"
                target_cat_id = "hospital_cost"
            elif cat_label == "간병·돌봄 대란":
                badge_color = "#F59E0B"
                badge_bg = "rgba(245, 158, 11, 0.1)"
                target_cat_id = "caregiving"
            elif cat_label == "상품·시장 동향":
                badge_color = "#06B6D4"
                badge_bg = "rgba(6, 182, 212, 0.1)"
                target_cat_id = "product_trend"
            elif cat_label == "성공·동기부여":
                badge_color = "#C026D3"
                badge_bg = "rgba(192, 38, 211, 0.1)"
                target_cat_id = "motivation"

            # [카테고리 내 동일 기사 실시간 중복 차단] 이미 수집된 기사 중 제목이 대단히 유사한 기사가 있으면 원천 차단
            is_dup = False
            for existing in items:
                if are_titles_similar(clean_title, existing["title"], threshold=0.30):
                    print(f"      [중복제거] 동일 주제/사건 중복 기사 제거: '{clean_title}' vs '{existing['title']}'")
                    is_dup = True
                    break
            if is_dup:
                continue

            # 사이트·히스토리에는 언론사 원문 주소를 건다 (구글 링크는 폰에서 '구글 뉴스로 열까요?' 창이 먼저 뜸)
            shown_link = real_url if (real_url and "news.google.com" not in real_url) else link
            items.append({
                "title": clean_title.strip(),
                "link": shown_link.strip(),
                "gnews_link": link.strip(),
                "pub_date_str": pub_date_str,
                "datetime": pub_dt,
                "source": source.strip(),
                "summary": article_body,  # 100% 팩트 기반 실제 기사 본문 직접 크롤링 (할루시네이션 원천 차단)
                "insight": sales_insight,
                "category_id": target_cat_id,
                "category_label": cat_label,
                "badge_color": badge_color,
                "badge_bg": badge_bg,
                "is_promo": cot_eval.get("is_promo", False)
            })

            if len(items) >= limit:
                break
            
        items.sort(key=lambda x: x["datetime"] if x["datetime"] else datetime.min, reverse=True)
        return items[:limit]
    except Exception as e:
        print(f"[오류] '{info['label']}' 수집 실패: {e}")
        return []


def clean_source_name(name, fallback=""):
    """언론사 이름 자리에 'https://www.medicalworldnews.co.kr/' 같은 주소가 오면 이름(없으면 도메인)으로 바꾼다."""
    def is_url(x):
        x = (x or "").strip().lower()
        return x.startswith(("http://", "https://", "www.")) or ("/" in x and "." in x and " " not in x)
    name = (name or "").strip()
    if not is_url(name):
        return name
    if fallback and not is_url(fallback):
        return fallback.strip()
    host = re.sub(r"^[a-z]+://", "", name.lower()).split("/")[0]
    return re.sub(r"^www\.", "", host) or name


def calculate_sales_relevance_score(item):
    # 영업 현장 활용가치를 자동 계산하는 스코어링 함수
    title = item.get("title", "")
    body = item.get("summary", "") + " " + item.get("insight", "")
    text = title + " " + body
    
    score = 0
    score_details = []
    
    # 1. 홍보성 기사 기본 감점
    if item.get("is_promo"):
        score -= 3
        score_details.append("홍보기사(-3)")
        
    # 2. 특정 보험사/금융사 브랜드명 제목 명시 감점 (-3점)
    brand_names = [
        "kb", "kb손보", "kb손해보험", "한화", "한화생명", "한화손보", "교보", "교보생명", 
        "db", "db손보", "db손해보험", "현대해상", "메리츠", "메리츠화재", "흥국", "흥국화재", 
        "토스", "토스증권", "카카오페이", "동양생명", "신한라이프", "라이나", "aia"
    ]
    title_lower = title.lower()
    found_brand = None
    for bn in brand_names:
        if bn in title_lower:
            found_brand = bn
            break
    if found_brand:
        score -= 3
        score_details.append(f"브랜드명노출({found_brand})(-3)")

    # 3. 추상적/일반적 제목 감점 (-1점)
    abstract_patterns = ["알아보니", "이것만은", "무엇인가", "어떻게 될까", "관심 집중", "눈길", "주목"]
    if any(ap in title_lower for ap in abstract_patterns):
        score -= 1
        score_details.append("추상적제목(-1)")

    # 4. 구체적 수치(금액, %, 건수, 인원) 가점 (+2점)
    if re.search(r'\d+(?:만|억|원|%|건|명|회|세대)', text):
        score += 2
        score_details.append("구체적수치(+2)")

    # 4-1. 고액/급증 수치 크기 가점 세분화 (설득력이 큰 고액 단위·급증 표현일수록 추가 가산, 최대 +3점)
    big_number_patterns = [r'억', r'천만', r'백만', r'\d{2,}%', r'\d+배', r'급증', r'폭등', r'최대']
    big_hits = sum(1 for p in big_number_patterns if re.search(p, text))
    if big_hits > 0:
        bonus = min(big_hits, 3)
        score += bonus
        score_details.append(f"고액/급증수치({big_hits}건 감지)(+{bonus})")

    # 5. 영업 임팩트 키워드 가점 (+2점)
    impact_keywords = [
        "급증", "부담 증가", "제도 변경", "급여 기준", "환자 수", "폭염", "온열질환",
        "사망", "상속세", "증여세", "절세", "수술비", "비급여", "한도 축소", "절판",
        # CoT를 통과한 보험금·간병·수술 기사가 점수 0으로 최종 컷(sales_score > 0)에서 떨어지던 문제 보완
        "수술", "간병", "실손", "보험금", "고지의무", "해지", "의료자문", "보상기준", "진료비", "신약", "암", "약가",
        "신의료기술", "혁신의료기술", "선진입"
    ]
    found_impact = [ik for ik in impact_keywords if ik in text]
    if found_impact:
        score += 2
        score_details.append(f"임팩트키워드({found_impact[0]})(+2)")

    # 5-1. 신의료기술이 비급여 비용·실손/특약 보장과 이어지는 기사 가점 (+3점) (2026-12-15 승현님 요청)
    newtech_words = ["신의료기술", "혁신의료기술", "선진입", "혁신의료기기"]
    cover_words = ["비급여", "실손", "특약", "보장", "본인부담", "치료비"]
    if any(w in text for w in newtech_words) and any(w in text for w in cover_words):
        score += 3
        score_details.append("신의료기술+보장연결(+3)")

    # 6. 긴박성/골든타임 가점 (+3점) - "지금이 마지막 기회" 서사를 만드는 제도 변화·마감 시한 신호
    urgency_keywords = [
        "시행일 확정", "유예기간 종료", "단계적 폐지", "입법예고", "내년 시행", "개정 예고",
        "경과조치", "절판 임박", "한도 축소", "인수 강화", "손해율 악화", "판매 중단", "마지막 기회"
    ]
    found_urgency = [uk for uk in urgency_keywords if uk in text]
    if found_urgency:
        score += 3
        score_details.append(f"긴박성/골든타임({found_urgency[0]})(+3)")

    # 7. 영업 무관/노이즈 감점 강화 (-5점) - 지역 공단 지사, 단순 협약/MOU, 지자체 무료 돌봄 기사
    text_lower = text.lower()
    noise_keywords = ["지사", "지부", "지역본부", "출장소", "mou", "협약", "지자체", "무료 돌봄", "돌봄 바우처", "무료 진료"]
    found_noise = [nk for nk in noise_keywords if nk in text_lower]
    if found_noise:
        score -= 5
        score_details.append(f"영업무관/노이즈({found_noise[0]})(-5)")

    item["sales_score"] = score
    item["score_details"] = ", ".join(score_details) if score_details else "기본(0)"
    return score


HOOK_SKIP_CATEGORIES = ("youtube", "assembly_petition", "fss_official", "motivation")  # 동기부여는 상담 화법이 필요 없음


def attach_sales_hooks(all_data):
    """최종 선정된 카드에만 Gemini 현장 화법(뉴스)과 영상 요약(유튜브)을 생성한다.
    예전에는 후보 기사 전체(하루 40건 안팎)와 후보 영상 전체에 Gemini를 호출해 일일 쿼터 16건이 탈락할 기사에 소진되고,
    정작 화면에 나가는 카드 상당수가 템플릿 문장으로 채워졌다."""
    news = [it for cid, items in all_data.items() if cid not in HOOK_SKIP_CATEGORIES for it in items]
    videos = list(all_data.get("youtube", []))

    def _clean(it):
        return re.sub(r'\[.*?\]|\(.*?\)', '', it["title"]).strip()

    # 기사 화법·영상 요약을 묶어서 요청(하루 요청 수 절약). 못 만든 카드는 아래에서 스마트 파서로 채운다.
    hooks = generate_sales_hooks_batch([{"title": _clean(it), "body": it.get("summary", ""), "is_promo": it.get("is_promo", False)}
                                        for it in news])
    analyses = analyze_youtube_videos_batch(videos)
    analyses = [a or analyze_youtube_video(v["title"], v.get("description", ""), v.get("source", ""), use_gemini=False)
                for v, a in zip(videos, analyses)]

    # Gemini가 실패한 카드의 대체 문장은 순서대로 만들어야 카드 간 문장 중복 방지(_USED_HOOKS)가 안정적이다
    for it, hook in zip(news, hooks):
        it["insight"] = hook or generate_smart_fact_hook(_clean(it), it.get("summary", ""), it.get("category_label"), is_promo=it.get("is_promo", False))
    for v, analysis in zip(videos, analyses):
        v["analysis"] = analysis
    print(f"[정보] 화법 생성 대상: 뉴스 {len(news)}건 + 영상 {len(videos)}건 (Gemini 쿼터 {GEMINI_QUOTA_USED}/{GEMINI_QUOTA_LIMIT} 사용)")


def _pick_llm(prompt):
    """오늘의 한 건용 Gemini 1회 호출 — --no-gemini·일일 안전 쿼터를 지킨다. 못 쓰면 None (템플릿으로 대체)."""
    global GEMINI_QUOTA_USED
    if DISABLE_GEMINI_FLAG:
        return None
    api_key = get_gemini_api_key()
    if not api_key:
        return None
    with _QUOTA_LOCK:
        if GEMINI_QUOTA_USED >= GEMINI_QUOTA_LIMIT:
            return None
        GEMINI_QUOTA_USED += 1
    return gemini_generate(api_key, prompt, temperature=0.4).text


def compile_briefing_data():
    # 뉴스 및 동향 데이터 통합 수집 함수
    flat_items = []
    seen_links = set()
    seen_titles = set()
    recent_published_urls, _ = load_recent_urls()

    # 0. 아침열기 영업 방향 + 최근 14일 다룬 주제 로딩
    global SALES_FOCUS, TODAY_PICK
    SALES_FOCUS = bf.load_sales_focus()
    core = bf.load_core_coverages()   # 주력 담보(data/core_coverages.json): 아침열기가 없는 날에도 늘 가중
    LEAD = bf.load_lead()   # 1번 영업방향(data/core_coverages.json lead): 꼭 볼 3건 맨 앞
    if core:
        print(f"[주력담보] {', '.join(t['name'] for t in core['topics'])} 기사 가중")
    TOPIC_GENERIC.clear()
    TOPIC_GENERIC.update(bf.focus_generic_words(SALES_FOCUS))
    TOPIC_GENERIC.update(bf.focus_generic_words(core))   # 주력 담보 단어가 매일 나오는 건 정상(같은 이야기 판별에서 뺌)
    TOPIC_HISTORY[:] = bf.load_topic_history(KEYWORD_HISTORY_FILE, RECENT_URLS_FILE)
    print(f"[정보] 주제 반복 차단 기준: 최근 {bf.TOPIC_WINDOW_DAYS}일 게재 제목 {len(TOPIC_HISTORY)}건")

    # 1. 뉴스 카테고리별 기사 수집 (한도 10개까지 넉넉히 수집) + 영업 방향 주제별 추가 검색
    import concurrent.futures
    _targets = [(cid, cinfo) for cid, cinfo in CATEGORIES.items() if cid not in ("youtube", "fss_official")]
    _targets += bf.focus_queries(SALES_FOCUS)
    _targets += bf.core_queries(core, SALES_FOCUS)
    _results = {}
    print(f"[정보] 테마 {len(_targets)}개 병렬 수집 시작...")
    with concurrent.futures.ThreadPoolExecutor(max_workers=5) as _ex:
        _futs = {_ex.submit(fetch_category_news, cid, cinfo, 10): cid for cid, cinfo in _targets}
        for _f in concurrent.futures.as_completed(_futs, timeout=900):
            _cid = _futs[_f]
            try:
                _results[_cid] = _f.result()
            except Exception as e:
                print(f"[오류] '{_cid}' 수집 실패: {e}")
                _results[_cid] = []

    for cat_id, info in _targets:
        raw_items = _results.get(cat_id, [])
        for item in raw_items:
            if item.get("category_id") not in CATEGORIES:  # 영업 방향 추가 검색 기사는 CoT가 정한 테마로 들어감
                item["category_id"] = "hospital_cost"
            norm_title = "".join(item["title"].split()).lower()
            if item["link"] in seen_links or norm_title in seen_titles:
                continue
                
            # 글로벌 유사도 중복 검사 (전체 카테고리를 통틀어 유사 기사 중복 배제)
            is_duplicate = False
            for existing_item in flat_items:
                if are_titles_similar(item["title"], existing_item["title"], threshold=0.30):
                    is_duplicate = True
                    break
                    
            if is_duplicate:
                continue
                
            seen_links.add(item["link"])
            seen_titles.add(norm_title)
            flat_items.append(item)
            
    # 2. 유튜브 수집 및 독립 보관 (비통치/비특치 영상 최우선 1번 슬롯 강제 포함)
    youtube_items = fetch_youtube_trends(limit=20, recent_published_urls=recent_published_urls)

    top_youtube = []
    
    # 1순위: 비통치, 비특치, 비급여 치료비 관련 영상 먼저 찾아서 1번 슬롯 고정
    for item in youtube_items:
        t_low = item["title"].lower()
        if "비통치" in t_low or "비특치" in t_low or "비급여" in t_low:
            top_youtube.append(item)
            try:
                print(f"      [유튜브 고정] 비통치/비특치 핵심 영상 1순위 고정: {item['title']}")
            except Exception:
                pass
            break
            
    # 2순위: 나머지 실전 영업 영상으로 3개 꽉 채움
    for item in youtube_items:
        if any(item["link"] == existing["link"] for existing in top_youtube):
            continue
        is_duplicate = False
        for existing_item in top_youtube:
            if are_titles_similar(item["title"], existing_item["title"], threshold=0.35):
                is_duplicate = True
                break
        if not is_duplicate:
            top_youtube.append(item)
            if len(top_youtube) >= 3:
                break
                
    # 3. 각 뉴스 기사별 영업 유용성 스코어(sales_score) 계산
    for item in flat_items:
        calculate_sales_relevance_score(item)
        _bonus = bf.tag_focus(item, SALES_FOCUS)
        if _bonus:
            item["sales_score"] += _bonus
            item["score_details"] += f", 영업방향({'/'.join(item['focus_hits'])})(+{_bonus})"
        _core = bf.tag_core(item, core)
        if _core:
            item["sales_score"] += _core
            item["score_details"] += f", 주력담보({'/'.join(item['core_hits'])})(+{_core})"
        # RC가 고객 앞에서 쓰기 어려운 기사(병원 수상·해외 인허가 등) 감점 — 기준: data/quality_rules.json
        if bf.quality_penalty(item):
            print(f"      [약한 기사 감점] {item['title'][:40]} -> {item['sales_score']}점 ({item['score_details']})")
        bf.tag_lead(item, LEAD)   # 1번 영업방향(data/core_coverages.json lead) — 감점 기사는 빼고
    
    # 4. 테마별 그룹화 및 영업 유용성 스코어 기반 최상위 기사 선택 (promo cap=1 엄격 적용)
    raw_cat_groups = {cat_id: [] for cat_id in CATEGORIES.keys()}
    for item in flat_items:
        title_lower = item["title"].lower()
        # 기부·미담·행사·인사 기사 최종 배제 (기준: data/quality_rules.json drop_titles)
        if bf.dropped_title(item):
            print(f"      [기부·행사 기사 제외] {item['title'][:40]}")
            continue
        raw_cat_groups[item["category_id"]].append(item)

    all_data = {cat_id: [] for cat_id in CATEGORIES.keys()}
    all_data["youtube"] = top_youtube  # 유튜브 전용 독립 보장 노출 (실전 영상 최대 3건)
    all_data["assembly_petition"] = fetch_assembly_petitions()  # 국회청원: 건수는 data/quality_rules.json petition.max_items
    all_data["fss_official"] = fetch_fss_official(recent_published_urls)  # 금감원 공식 자료 최대 3건 (1면 최우선)

    # 테마별 노출 쿼터: 핵심 메인(간병/치료비/제도-긴박성)은 3~4건, 서브 근거는 1~2건으로 차등 배분
    SLOT_QUOTAS = {
        "caregiving": 4,       # 핵심: 간병·돌봄 대란
        "hospital_cost": 4,    # 핵심: 수술·치료비 리얼리티
        "silson": 4,           # 핵심: 제도·긴박성
        "fss_reform": 4,       # 핵심: 제도·긴박성
        "motivation": 2,       # 서브 근거: 동기부여
    }

    for cat_id, cat_items in raw_cat_groups.items():
        if cat_id in ["youtube", "assembly_petition", "fss_official"]:
            continue

        # 영업 유용성 스코어(sales_score) 내림차순 정렬 (동점 시 최신순)
        cat_items.sort(key=lambda x: (x.get("sales_score", 0), x.get("datetime") or datetime.min), reverse=True)

        # 금감원 공식 자료와 같은 사건을 다룬 언론 기사는 공식 자료가 대신하므로 제외 (쿼터는 다음 기사로 채움)
        dup_fss = [it for it in cat_items if fss_overlap(it["title"])]
        for it in dup_fss:
            print(f"      [금감원 공식 자료와 중복] 뉴스 기사 제외: {it['title']}")
        cat_items = [it for it in cat_items if it not in dup_fss]
        pure_facts = [it for it in cat_items if not it.get("is_promo") and bf.passes_min_score(it)]
        promo_items = [it for it in cat_items if it.get("is_promo")]

        slot = SLOT_QUOTAS.get(cat_id, 3)
        selected = pure_facts[:slot]
        if promo_items:
            print(f"      [{cat_id}] 순수 팩트 기사 {len(pure_facts)}건 확보(쿼터 {slot}건) -> 타사 홍보 기사 {len(promo_items)}건 전면 제외")
        else:
            print(f"      [{cat_id}] 순수 팩트 {len(pure_facts)}건 확보(쿼터 {slot}건, 최소 {bf.QUALITY_RULES['min_sales_score']}점)")

        all_data[cat_id] = selected

    all_data["motivation"] = all_data.get("motivation", [])[:1]

    # 오늘의 한 건: Gemini 쿼터를 화법보다 먼저 배정 (1회 호출로 문자+아침열기 초안 생성, 실패 시 템플릿)
    picks = bf.select_today_picks(all_data, SALES_FOCUS)
    TODAY_PICK = bf.build_pick_copy(picks, SALES_FOCUS, llm=_pick_llm)
    if TODAY_PICK:
        print(f"[정보] 오늘의 한 건 {len(picks)}건 ({TODAY_PICK['engine']}): " + " / ".join(p['title'][:25] for p in picks))

    # 최종 노출 카드에만 Gemini 화법/영상 요약 생성 (후보 전체에 쿼터를 쓰던 문제 보완)
    attach_sales_hooks(all_data)
    return all_data

SECOND_RUN_QUOTA = 3  # 같은 날 두 번째 실행: 오늘의 한 건(1회) + 여유분만 사용
CARD_GEMINI_RESERVE = 2  # 카드뉴스용 Gemini 최대 2회(전체 1회 + 기사 줄여 1회), 기존 한도에서 떼어 둔다 (하루 총량은 그대로)


CARD_GEMINI_TIMEOUT_MS = 120000  # 카드 문구는 기사 여러 건을 한 번에 넣어 길다 → 화법(30초)보다 넉넉히
CARD_GEMINI_MAX_CALLS = 2        # 카드용 요청 최대 횟수(전체 기사 1회 + 실패 시 기사 줄여 1회)
CARD_STATUS_FILE = os.path.join("data", "card_status.json")  # 날짜·카드 장수·최근 카드 기사 링크 해시(기사 내용 없음)


def _gemini_error_label(e):
    """메일·로그에 남길 짧은 실패 이유(본문·키 없이 오류 종류만)."""
    msg = f"{type(e).__name__}: {e}"
    for key, label in (("하루 한도", "구글 AI 하루 사용 한도 소진(429)"), ("PerDay", "구글 AI 하루 사용 한도 소진(429)"),
                       ("DEADLINE_EXCEEDED", "구글 AI 서버 응답 지연(504)"), ("504", "구글 AI 서버 응답 지연(504)"),
                       ("RESOURCE_EXHAUSTED", "구글 AI 사용 한도 초과(429)"), ("429", "구글 AI 사용 한도 초과(429)"),
                       ("UNAVAILABLE", "구글 AI 서버 과부하(503)"), ("503", "구글 AI 서버 과부하(503)"),
                       ("INTERNAL", "구글 AI 서버 오류(500)"), ("timed out", "구글 AI 응답 시간 초과"),
                       ("Timeout", "구글 AI 응답 시간 초과")):
        if key in msg:
            return label
    return f"구글 AI 호출 실패({type(e).__name__})"


def get_gemini_card_key():
    """카드뉴스용 키: 별도 구글 프로젝트의 GEMINI_CARD_API_KEY가 있으면 그것(하루 한도를 기사와 나눠 쓰지 않음), 없으면 기존 키."""
    return (os.environ.get("GEMINI_CARD_API_KEY") or "").strip() or get_gemini_api_key()


def card_key_is_separate():
    card = (os.environ.get("GEMINI_CARD_API_KEY") or "").strip()
    return bool(card) and card != (get_gemini_api_key() or "")


def _card_llm(prompt):
    """카드뉴스 문구용 Gemini 호출. 화법 쪽 서킷 브레이커와 분리하고 더 오래 기다린다.
    못 쓰면 None을 돌려주고, 이유는 _card_llm.last_error에 남긴다(카드 실패 메일 본문용)."""
    global GEMINI_QUOTA_USED
    if DISABLE_GEMINI_FLAG:
        _card_llm.last_error = "구글 AI 사용 꺼짐"
        return None
    api_key = get_gemini_card_key()
    if not api_key:
        _card_llm.last_error = "구글 AI 키 없음"
        return None
    if gemini_day_out(api_key):
        _card_llm.last_error = "구글 AI 하루 사용 한도 소진(429)"
        return None
    if _card_llm.calls >= CARD_GEMINI_MAX_CALLS:
        _card_llm.last_error = _card_llm.last_error or "카드용 구글 AI 요청 횟수 소진"
        return None
    _card_llm.calls += 1
    if not card_key_is_separate():  # 카드 전용 키면 기사 쪽 하루 한도와 따로 센다
        with _QUOTA_LOCK:
            GEMINI_QUOTA_USED += 1
    try:
        text = gemini_generate(api_key, prompt, temperature=0.2, timeout_ms=CARD_GEMINI_TIMEOUT_MS,
                               attempts=2, use_breaker=False).text
        _card_llm.last_error = ""
        return text
    except Exception as e:
        _card_llm.last_error = _gemini_error_label(e)
        print(f"[카드뉴스] Gemini 호출 실패: {type(e).__name__} → {_card_llm.last_error}")
        return None


_card_llm.calls = 0
_card_llm.last_error = ""


def _read_card_status():
    try:
        with open(CARD_STATUS_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def _write_card_status(today, cards, links=()):
    try:
        os.makedirs(os.path.dirname(CARD_STATUS_FILE), exist_ok=True)
        status = {"date": today.strftime("%Y-%m-%d"), "cards": int(cards)}
        try:
            import card_news
            # 최근 카드 기사(링크 해시만)를 남겨 다음 날 같은 기사를 또 쓰지 않게 (2026-12-31)
            status["recent"] = card_news.remember_card_links(_read_card_status(), today, links)
        except Exception:
            pass
        with open(CARD_STATUS_FILE, "w", encoding="utf-8") as f:
            json.dump(status, f, ensure_ascii=False)
    except Exception as e:
        print(f"[카드뉴스] 상태 기록 실패: {type(e).__name__}")


def make_card_news(data, today, first_run_today=True):
    """뉴스 카드(표지 + 기사 최대 4장) PNG를 만들어 메일로만 보낸다. 공개 사이트·리포에는 올리지 않는다.
    첫 실행에서 기사 카드를 못 만들었으면(0장) 같은 날 다음 실행에서 한 번 더 만든다."""
    status = _read_card_status()
    made_today = status.get("date") == today.strftime("%Y-%m-%d")
    if not first_run_today:
        if not made_today or status.get("cards", 0) > 0:
            print("[카드뉴스] 오늘 두 번째 실행 — 카드는 첫 실행에서 만듦(생략)")
            return None
        print("[카드뉴스] 첫 실행에서 기사 카드를 못 만들어 이번 실행에서 다시 시도")
    if os.environ.get("CARD_NEWS", "1").strip() == "0":
        print("[카드뉴스] CARD_NEWS=0 — 생략")
        return None
    try:
        import card_news
    except Exception as e:
        print(f"[카드뉴스] 모듈 로드 실패 — 생략: {type(e).__name__}")
        return None
    result = card_news.make_daily_cards(
        data, today,
        llm_call=_card_llm,
        resolver=resolve_google_news_url,
        dry_run=DRY_RUN,
        retry_note=("오늘 다음 자동 실행 때 한 번 더 만들어 봅니다." if first_run_today
                    else "오늘 두 번째 시도였습니다. 내일 새벽 실행에서 다시 만듭니다."),
    )
    if result is not None and not DRY_RUN:
        _cards = result.get("spec", {}).get("cards", [])
        _write_card_status(today, len(_cards), [c.get("link", "") for c in _cards])
    return result


def build_html_card_news(data, today_str, trend_top=None):
    """사이트 화면 만들기(briefing_site)에 이번 실행의 '오늘의 한 건'을 얹어 넘긴다."""
    pick = bf.build_today_pick_html(TODAY_PICK, SALES_FOCUS) if SHOW_TODAY_PICK else ""
    return briefing_site.build_html_card_news(data, today_str, trend_top, pick)


def main():
    import time
    start_t = time.time()
    today = datetime.now()
    today_str = today.strftime("%Y년 %m월 %d일")
    
    global GEMINI_QUOTA_LIMIT
    first_run_today = not ran_earlier_today()
    if not first_run_today:
        GEMINI_QUOTA_LIMIT = SECOND_RUN_QUOTA
        print(f"[정보] 오늘 이미 한 번 실행됨(아침열기 반영 재실행) -> Gemini 안전 쿼터 {SECOND_RUN_QUOTA}회로 축소")
    elif not card_key_is_separate():
        GEMINI_QUOTA_LIMIT -= CARD_GEMINI_RESERVE  # 카드뉴스 몫을 미리 떼어 둠(카드 전용 키가 없을 때만)
    print(f"[정보] 카드뉴스 구글 AI 키: {'카드 전용(별도 프로젝트)' if card_key_is_separate() else '기사와 같은 키'}")

    print("==================================================")
    print(f"  [시작] 고도화된 보험 아침 브리핑 수집 에이전트 ({today_str})")
    print("==================================================")
    
    # 1. 8대 테마 뉴스 및 유튜브 트렌드 데이터 수집
    data = compile_briefing_data()
    if not any(data.values()):
        # 구글 뉴스 장애·인터넷 끊김으로 하나도 못 모은 날: 어제 사이트·기록을 그대로 두고 실패로 끝낸다.
        # (예전에는 기사 0건 화면으로 index.html·오늘 요약을 덮어써 커밋 → RC들이 여는 사이트가 빈 화면이 됐음,
        #  2026-12-28 verify 스킬로 발견) 실패로 끝나면 GitHub Actions가 커밋 단계를 건너뛰고 빨간 표시로 알린다.
        print("::error::오늘 모은 기사·청원·영상이 0건 — 구글 뉴스 장애나 인터넷 끊김일 수 있음. 사이트·기록을 덮어쓰지 않고 멈춤")
        return 1
    
    # 1.2. 오늘 노출된 기사 URL 목록 저장 (최근 5일 중복 차단)
    published_urls = []
    for cat_id, items in data.items():
        for item in items:
            if item.get("link"):
                published_urls.append({"link": item.get("link"), "title": item.get("title", "")})
            if item.get("gnews_link") and item.get("gnews_link") != item.get("link"):   # 구글 링크로도 중복 차단
                published_urls.append({"link": item.get("gnews_link"), "title": item.get("title", "")})
    if not DRY_RUN:
        save_recent_urls(published_urls)
    else:
        print("[DRY-RUN] 최근 URL 중복차단 이력 저장 생략")

    # 1.3. 이달의 빈출 키워드 랭킹 (기사 제목 이력 누적 -> 최근 30일 TOP 5)
    trend_top = update_keyword_history(data)

    # 1.4. 오늘 요약(앱 아침 알림)·주간 기록(금요일 주간 묶음) — 기사 제목·링크·점수만
    save_daily_records(data, today)

    # 1.5. 지난 기사 보관함(앱 '지난 기사' 탭) — 사이트에 오른 제목·링크·요약만 날짜별로 계속 쌓음
    save_history(data, today)

    # 2. 사이트(index.html) 만들기
    print("[정보] 사이트 화면 만드는 중...")
    html_card_news = build_html_card_news(data, today_str, trend_top=trend_top)
    with open("index.html", "w", encoding="utf-8") as f:
        f.write(html_card_news)
    print("[완료] index.html 저장")

    # 내 우편함 '보험마케팅' 방에 요약 전송 (MAILBOX_INVITE 설정 시에만)
    post_to_mailbox(data, today_str)

    # 아침열기 초안은 영업단장 메일로만 (MAIL_USERNAME/MAIL_APP_PASSWORD 설정 시에만)
    send_private_draft(TODAY_PICK, today, first_run_today)

    # 뉴스 카드 PNG (메일로만 발송 — 출처 약관·브랜드 문제로 공개 사이트에는 싣지 않음)
    make_card_news(data, today, first_run_today)

    elapsed = time.time() - start_t
    tot = GEMINI_STATS["total_articles"]
    succ = GEMINI_STATS["gemini_success"]
    c_fail = GEMINI_STATS["fallback_crawling_failed"]
    a_fail = GEMINI_STATS["fallback_api_failed"]
    succ_pct = (succ / tot * 100) if tot > 0 else 0
    c_fail_pct = (c_fail / tot * 100) if tot > 0 else 0
    a_fail_pct = (a_fail / tot * 100) if tot > 0 else 0

    print("\n==================================================")
    print(f"  [성공] 브리핑 에이전트 수집 및 빌드 프로세스 완료 (총 소요시간: {elapsed:.1f}초)")
    print("==================================================")
    print("  [Gemini API 성공률 및 폴백 실증 통계 리포트]")
    print(f"    - 총 평가 대상 기사 수: {tot}건")
    print(f"    - Gemini 3.5 Flash 성공: {succ}건 ({succ_pct:.1f}%)")
    print(f"    - 본문 크롤링 부실 (<20자) 폴백: {c_fail}건 ({c_fail_pct:.1f}%)")
    print(f"    - API Quota 429/타임아웃 폴백: {a_fail}건 ({a_fail_pct:.1f}%)")
    if GEMINI_STATS["crawling_failed_publishers"]:
        print(f"    - 본문 크롤링 실패 언론사 목록: {dict(GEMINI_STATS['crawling_failed_publishers'])}")
    print("==================================================")

if __name__ == "__main__":
    sys.exit(main())
