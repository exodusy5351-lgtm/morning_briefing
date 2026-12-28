"""verify 스킬용 가짜 인터넷: briefing_agent.py를 실제로 끝까지 돌리되, 바깥 사이트 대신 정해 둔 응답을 준다.

VERIFY_NET 값
- ok     : 구글 뉴스 RSS는 시험용 기사, 기사 본문은 시험용 HTML, 나머지(유튜브·금감원·청원·구글 링크 풀기)는 연결 실패
- down   : 모든 바깥 연결 실패 (인터넷 끊김·구글 뉴스 장애)
- flaky  : 구글 뉴스 RSS가 검색어마다 처음 2번은 503, 3번째에 정상 (재시도 확인)
- badxml : 구글 뉴스 RSS가 절반은 깨진 XML (일부 테마만 실패)
시험용 기사 제목·주소는 지어낸 것이다(example.com). 실제 기사·사내 자료가 아니다.
"""
import io
import zlib
import os
import threading
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from email.utils import format_datetime

MODE = os.environ.get("VERIFY_NET", "ok")
CALLS = {"rss": 0, "body": 0, "other": 0, "rss_fail": 0}
_lock = threading.Lock()
_flaky_seen = {}

# 지어낸 시험용 기사 제목 (테마별 필수 단어를 하나 이상 담음)
TITLES = [
    "실손보험 자기부담률 개정안 다음 달 시행, 도수치료 보장 범위 조정",
    "금감원, 보험금 지급 지연 관행 점검 가이드라인 마련",
    "간병비 하루 15만원 넘어서 간병인 구하기 어려운 요양병원",
    "암 환자 표적항암제 비급여 치료비 부담 연 수천만원",
    "상급종합병원 진료권역 개편에 환자 본인부담 늘어날 듯",
    "수술비 특약 한도 축소 앞두고 절판 상품 문의 늘어",
    "중증 치매 돌봄 가족 부담 커져 요양 시설 대기 길어",
    "건강보험 급여 기준 바뀌며 항암 신약 환자 접근성 개선",
    "혁신의료기술 선진입 제도로 신의료기술 평가 기간 단축",
    "보험 손해율 상승에 내년 보장 한도 조정 검토",
    "뇌혈관 질환 수술 후 재활 치료비 환자 부담 여전",
    "심장 질환 입원 환자 늘며 의료비 지출 증가",
]


class _Resp(io.BytesIO):
    def __init__(self, body, url, status=200, ctype="text/html; charset=utf-8"):
        super().__init__(body if isinstance(body, bytes) else body.encode("utf-8"))
        self.url = url
        self.status = status
        self.code = status
        self.headers = {"Content-Type": ctype}

    def geturl(self):
        return self.url

    def getcode(self):
        return self.status

    def info(self):
        return self.headers

    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.close()


def _rss(query):
    now = datetime.now(timezone.utc)
    items = []
    for i, t in enumerate(TITLES):
        link = f"https://news.example.com/article/{i + 1}"
        pub = format_datetime(now - timedelta(hours=1 + i))
        items.append(
            f"<item><title>{t} - 시험일보</title><link>{link}</link>"
            f"<pubDate>{pub}</pubDate><description>{t}</description>"
            f'<source url="https://news.example.com">시험일보</source></item>')
    return ("<?xml version='1.0' encoding='UTF-8'?><rss version='2.0'><channel><title>t</title>"
            + "".join(items) + "</channel></rss>")


def _article(url):
    n = url.rstrip("/").rsplit("/", 1)[-1]
    try:
        t = TITLES[int(n) - 1]
    except Exception:
        t = "시험 기사"
    body = (f"{t}. 환자와 가족의 치료비·간병비 부담이 커지고 있다는 지적이 나온다. "
            "전문가들은 보험 보장 내용을 미리 점검할 필요가 있다고 말했다.")
    return (f'<html><head><meta property="og:description" content="{body}"></head>'
            f"<body><article><p>{body}</p><p>{body}</p></article></body></html>")


def _url_of(req):
    return req.full_url if isinstance(req, urllib.request.Request) else str(req)


def fake_urlopen(req, *a, **kw):
    url = _url_of(req)
    host = urllib.parse.urlparse(url).hostname or ""
    if MODE == "down":
        with _lock:
            CALLS["other"] += 1
        raise urllib.error.URLError("verify: network down")
    if host == "news.google.com" and "/rss/search" in url:
        with _lock:
            CALLS["rss"] += 1
            n = _flaky_seen.get(url, 0)
            _flaky_seen[url] = n + 1
        if MODE == "flaky" and n < 2:
            with _lock:
                CALLS["rss_fail"] += 1
            raise urllib.error.HTTPError(url, 503, "Service Unavailable", {}, None)
        if MODE == "badxml" and (zlib.crc32(url.encode()) % 2 == 0):
            with _lock:
                CALLS["rss_fail"] += 1
            return _Resp("<rss><channel><item><title>깨진", url, ctype="application/xml")
        return _Resp(_rss(url), url, ctype="application/xml")
    if host == "news.example.com":
        with _lock:
            CALLS["body"] += 1
        return _Resp(_article(url), url)
    with _lock:
        CALLS["other"] += 1
    raise urllib.error.URLError(f"verify: no fake for {host}")


def install():
    urllib.request.urlopen = fake_urlopen
