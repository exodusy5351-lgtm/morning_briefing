"""아침열기 브리핑 설정: 실행 옵션, 뉴스 테마(검색어·배지 색), 이력 파일 위치.

briefing_agent.py와 나머지 모듈이 같이 쓰는 값만 둔다. 테마를 더하거나 검색어를 바꿀 때는 이 파일의 CATEGORIES만 고치면 된다.
"""
import os
import re
import sys

# =========================================================================
# 실행 옵션 (python briefing_agent.py --ci / --dry-run / --no-gemini)
# =========================================================================
CI_MODE = "--ci" in sys.argv                    # GitHub Actions 실행
DRY_RUN = "--dry-run" in sys.argv               # 이력 파일을 저장하지 않는 시험 실행
DISABLE_GEMINI_FLAG = "--no-gemini" in sys.argv  # 구글 AI를 부르지 않고 규칙만으로
SHOW_TODAY_PICK = False   # 사이트 맨 위 '오늘의 한 건'(고객 문자 예시 포함) 표시 여부 — 2026-12-13 영업단장 요청으로 숨김. 아침열기 초안 메일은 계속 생성·발송

# 이번 실행의 주제 반복 차단 기준 (compile_briefing_data가 채우고, 수집 함수들이 같이 읽는다)
TOPIC_HISTORY = []    # 최근 14일 게재 제목 [(날짜, 제목)]
TOPIC_GENERIC = set()  # 영업 방향 키워드 (주제 반복 판별에서 제외)


# =========================================================================
# .env 파일 즉시 로딩 (모든 환경변수 설정보다 가장 먼저 실행)
# =========================================================================
def _load_dotenv_early():
    """모듈 임포트 직후 .env 전체를 os.environ에 로딩 (로컬 실행 대응)"""
    env_file = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env")
    if os.path.exists(env_file):
        try:
            with open(env_file, "r", encoding="utf-8") as f:
                for line in f:
                    line = line.strip()
                    if "=" in line and not line.startswith("#"):
                        k, v = line.split("=", 1)
                        k, v = k.strip(), v.strip().strip('"').strip("'")
                        if k and v and k not in os.environ:
                            os.environ[k] = v
        except Exception:
            pass


_load_dotenv_early()  # 모듈을 불러오는 즉시 .env 반영


# =========================================================================
# 브리핑 기본 타이틀 정의
# =========================================================================
BRIEFING_TITLE = "북부영업단 아침열기 News"   # 메일 문구용(그대로)
APP_TITLE = "삼성화재 북부영업단 아침열기 News"   # 앱·사이트 이름


# =========================================================================
# 뉴스 카테고리 구성 (8대 실전 테마 + 2대 신규 테마 = 총 10대 실전 테마)
# =========================================================================
# 지자체(군·시·구·도) 예산·시설·복지 기사 판별 기준 — 수집 단계와 CoT 판별 단계가 같은 목록을 쓰도록 한 곳에 둔다
# (예전에는 두 곳에 복사돼 한쪽만 고치면 다른 쪽이 어긋나 같은 유형이 반복해서 새어 나왔음)
LOCAL_GOV_KEYWORDS = ["군립", "시립", "구립", "도립", "군비", "시비", "도비", "군민", "구민", "도민", "군청", "시청", "구청", "도청"]
PROVINCE_RE = re.compile(r"(경기도|강원도|강원특별자치도|충청북도|충청남도|전라북도|전북특별자치도|전라남도|경상북도|경상남도|제주도|제주특별자치도|충북도|충남도|전북도|전남도|경북도|경남도)")
LOCAL_GOV_SUPPORT = ["지원", "시범사업", "조례", "예산", "바우처"]


def is_local_gov_news(title):
    """제목이 지자체 예산·시설·복지 사업 기사면 True (민간 보험 영업과 무관)"""
    t = title.lower()
    return any(k in t for k in LOCAL_GOV_KEYWORDS) or bool(PROVINCE_RE.search(t) and any(k in t for k in LOCAL_GOV_SUPPORT))


RSS_BASE_URL = "https://news.google.com/rss/search"


CATEGORIES = {
    "fss_official": {
        "label": "금감원 공식",
        "query": "",  # 금감원 보도자료/소비자경보 게시판 직접 스크래핑으로 별도 진행
        "badge_color": "#6366F1",  # Indigo (라이트/다크 모두 가독)
        "badge_bg": "rgba(99, 102, 241, 0.12)"
    },
    "silson": {
        "label": "제도·정책 이슈",
        "query": '("실손" OR "실손보험" OR "건강보험" OR "금감원" OR "도수치료") ("개정" OR "변경" OR "사각지대" OR "급여화" OR "자기부담") -MOU -협약 -인사 -동정 -주가 -코스피 -실적 -개원 -봉사 -지사 -지부 -지역본부 -출장소 -캠페인',
        "badge_color": "#3B82F6",  # Blue
        "badge_bg": "rgba(59, 130, 246, 0.1)"
    },
    "fss_reform": {
        "label": "제도·정책 이슈",
        "query": '("금융감독원" OR "금감원" OR "금융위원회") ("가이드라인" OR "개정" OR "간소화" OR "경고" OR "기준") -MOU -협약 -주가 -인사 -동정 -실적 -개원',
        "badge_color": "#3B82F6",  # Blue
        "badge_bg": "rgba(59, 130, 246, 0.1)"
    },
    "hospital_cost": {
        "label": "질병·치료비 리얼리티",
        "query": '("본인부담" OR "비급여" OR "병원비" OR "약제비" OR "수술비" OR "입원 난민" OR "치료비 폭탄") ("부담" OR "사각지대" OR "실태" OR "급증" OR "쓸 약" OR "치료 옵션") -MOU -협약 -개원 -주가 -실적 -봉사 -지사 -지부 -지역본부 -출장소 -캠페인',
        "badge_color": "#10B981",  # Emerald/Green
        "badge_bg": "rgba(16, 185, 129, 0.1)"
    },
    "caregiving": {
        "label": "간병·돌봄 대란",
        "query": '("간병비" OR "간병인" OR "간병파산" OR "간병지옥" OR "요양병원 간병") ("월 300" OR "월 400" OR "급증" OR "부담" OR "일당" OR "사각지대" OR "파산") -MOU -협약 -지자체 -봉사 -지사 -지부',
        "badge_color": "#F59E0B",  # Amber
        "badge_bg": "rgba(245, 158, 11, 0.1)"
    },
    "medtech": {
        "label": "질병·치료비 리얼리티",
        "query": '("암" OR "대장암" OR "신약" OR "전이" OR "폐암" OR "유방암") (급여 OR 비급여 OR 치료비 OR 유병자 OR 재발 OR "쓸 약" OR "치료 옵션") -MOU -주가 -개원 -프로필 -실적',
        "badge_color": "#10B981",  # Emerald/Green
        "badge_bg": "rgba(16, 185, 129, 0.1)"
    },
    # 신의료기술·혁신의료기술(선진입) — 비급여 비용·실손/특약 보장과 이어지는 기사 (2026-12-15 승현님 요청)
    "new_medtech": {
        "label": "질병·치료비 리얼리티",
        "query": '("신의료기술" OR "혁신의료기술" OR "선진입 의료기술" OR "신의료기술평가" OR "혁신의료기기") ("비급여" OR "실손" OR "보장" OR "치료비" OR "급여" OR "환자" OR "통과" OR "평가") -MOU -협약 -주가 -실적 -상장 -투자 -채용 -인사 -개원',
        "badge_color": "#10B981",  # Emerald/Green
        "badge_bg": "rgba(16, 185, 129, 0.1)"
    },
    # 의료정책(상급종합병원 지정·약평위·암질심·급여 결정) — 2026-12-24 승현님 "이런 기사도 긁어오게"(데일리팜 6기 상급종병 지정 기사가 빠짐)
    "medical_policy": {
        "label": "제도·정책 이슈",
        "query": '("상급종합병원" OR "상급종병" OR "진료권역" OR "약평위" OR "암질심" OR "급여 결정" OR "급여기준" OR "약가협상" OR "본인부담률") ("지정" OR "탈락" OR "신규" OR "급여" OR "본인부담" OR "심의" OR "결정" OR "통과" OR "불발") -MOU -협약 -주가 -실적 -인사 -동정 -개원 -채용 -봉사',
        "badge_color": "#3B82F6",  # Blue
        "badge_bg": "rgba(59, 130, 246, 0.1)"
    },
    # 의약·병원 전문지(데일리팜·메디칼타임즈·청년의사·의학신문·데일리메디) — 일반 검색에 잘 안 잡히는 정책 기사
    "trade_press": {
        "label": "제도·정책 이슈",
        "query": '(site:dailypharm.com OR site:medicaltimes.com OR site:docdocdoc.co.kr OR site:bosa.co.kr OR site:dailymedi.com) ("상급종합병원" OR "상급종병" OR "진료권역" OR "약평위" OR "암질심" OR "급여" OR "비급여" OR "본인부담") -주가 -실적 -인사 -동정 -채용',
        "badge_color": "#3B82F6",  # Blue
        "badge_bg": "rgba(59, 130, 246, 0.1)"
    },
    "reform_insurance": {
        "label": "제도·정책 이슈",
        "query": '("건강보험" OR "건보 재정" OR "필수의료" OR "의료개혁" OR "건보료") ("개정" OR "급여" OR "사각지대" OR "부담") -지자체 -MOU -동정 -인사 -주가 -실적 -지사 -지부 -지역본부 -출장소 -캠페인',
        "badge_color": "#3B82F6",  # Blue
        "badge_bg": "rgba(59, 130, 246, 0.1)"
    },
    "product_trend": {
        "label": "상품·시장 동향",
        "query": '("보험" OR "특약" OR "담보" OR "수술비") ("신상품" OR "절판" OR "한도축소" OR "보장강화" OR "인상") -대출 -주담대 -금리 -이자 -저당 -실적발표 -분기 -주식 -목표주가 -영업이익 -주가 -MOU',
        "badge_color": "#06B6D4",  # Cyan
        "badge_bg": "rgba(6, 182, 212, 0.1)"
    },
    "motivation": {
        "label": "성공·동기부여",
        "query": '("보험왕" OR "MDRT" OR "삼성화재 RC" OR "보장분석" OR "설계사") ("성공" OR "노하우" OR "미담" OR "사례") -주가 -주식 -실적 -분기',
        "badge_color": "#C026D3",  # Fuchsia
        "badge_bg": "rgba(192, 38, 211, 0.1)"
    },
    "assembly_petition": {
        "label": "국회청원 (보험·의료)",
        "query": '"국민동의청원" OR "국회 청원" ("급여화" OR "비급여" OR "치료비" OR "신약")',
        "badge_color": "#EC4899",  # Pink
        "badge_bg": "rgba(236, 72, 153, 0.1)"
    },
    "youtube": {
        "label": "유튜브 핫이슈",
        "query": "", # 유튜브 검색 스크래퍼로 별도 진행
        "badge_color": "#EF4444",  # Red
        "badge_bg": "rgba(239, 68, 68, 0.1)"
    }
}


# 브라우저 헤더 설정
HEADERS = {
    'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
    'Accept-Language': 'ko-KR,ko;q=0.9,en-US;q=0.8,en;q=0.7'
}


RECENT_URLS_FILE = "recent_published_urls.json"
# 예전엔 기사 5일·유튜브 3일만 기억해 2주 전 영상이 다시 올라왔음 -> 모두 14일
RECENT_RETENTION_DAYS = 14


# =========================================================================
# 이달의 빈출 키워드 랭킹 (Trend Radar): 날짜별 게재 기사 제목을 누적해 최근 30일 TOP 5 산출
# =========================================================================
KEYWORD_HISTORY_FILE = os.path.join("data", "keyword_history.json")  # {"YYYY-MM-DD": [기사 제목, ...]}
KEYWORD_HISTORY_DAYS = 60
