# -*- coding: utf-8 -*-
"""매일 카드뉴스(PNG) 자동 생성 — 1단계: 뉴스 카드(표지 + 기사 카드 최대 4장)

흐름
  1) 브리핑이 모은 기사(+ data/card_sources.json 에서 켜 둔 업계지 RSS)에서 카드 후보를 고른다
  2) 후보 기사 본문을 읽는다 (원문 링크를 열 수 있는 경우만 길게 읽힘)
  3) Gemini 1회 호출로 카드 칸(JSON)을 채운다  ← 디자인은 아래 HTML 틀로 고정, AI는 글만 쓴다
  4) 숫자 검증: 카드에 들어간 숫자가 그 기사 본문(또는 제목)에 실제로 있는지 확인,
     없으면 그 숫자 칸/줄을 빼고, 제목·부제·시사점에 없는 숫자가 있으면 카드 자체를 뺀다
  5) 헤드리스 크롬으로 PNG(1080x1350, 2배 해상도)를 찍는다
  6) 결과는 영업단장 메일로만 보낸다 (공개 저장소·사이트에는 올리지 않음 — CARD_PUBLISH_SITE)

2단계(아침열기 → 이슈·타겟 카드) 확장을 위해 카드마다 channel(공통/전속/GA) 칸과
benefits(담보·금액) 칸을 두었다. 금액은 아침열기 원문에 있는 것만 쓰도록 같은 숫자 검증을 거친다.
"""
import html
import json
import os
import sys
import re
import ssl
import urllib.request
import urllib.parse
from datetime import datetime

CARD_W, CARD_H = 1080, 1350          # 카드 비율 4:5 (보내주신 시안 2160x2700의 절반, 2배로 찍음)
CARD_SCALE = 2
MAX_NEWS_CARDS = 4
RETRY_ARTICLES = 6       # 첫 요청 실패 시 다시 보낼 기사 수(본문 있는 기사 중 상위)
RETRY_BODY_CHARS = 900   # 그때 기사당 본문 글자 수
MAX_HEADLINES = 8
BODY_CHARS_FOR_PROMPT = 1500
CARD_BRAND = os.environ.get("CARD_BRAND", "삼성화재")   # 표지·카드 왼쪽 위 글자
CARD_FOOTNOTE = "※ 내부 공유용 뉴스 요약 · 상세 내용은 원문 기사 확인"
# 공개 사이트(GitHub Pages)에 카드 이미지를 올릴지. 기본은 올리지 않음(메일로만).
CARD_PUBLISH_SITE = False
CARD_SOURCES_FILE = os.path.join("data", "card_sources.json")
WEEKDAYS = "월화수목금토일"
SKIP_CATEGORIES = ("youtube", "motivation")  # 동기부여 칸은 고객 상담 카드에 넣지 않음
CHANNELS = ("공통", "전속", "GA")


# -------------------------------------------------------------------------
# 1. 후보 기사 · 본문
# -------------------------------------------------------------------------
_UA = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124 Safari/537.36",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "ko-KR,ko;q=0.9",
}
_BODY_PATTERNS = [
    r'<article[^>]+id=["\']article-view-content-div["\'][^>]*>(.*?)</article>',   # ndsoft 계열(보험저널 등 다수 업계지)
    r'<div[^>]+id=["\']article-view-content-div["\'][^>]*>(.*?)</div>\s*<',
    r'<[^>]+itemprop=["\']articleBody["\'][^>]*>(.*?)</(?:div|section|article)>',
    r'<div[^>]+id=["\'](?:articleBody|article_body|articeBody|newsct_article|dic_area)["\'][^>]*>(.*?)</div>',
    r'<div[^>]+class=["\'][^"\']*(?:article_body|article-body|news_body|view_con)[^"\']*["\'][^>]*>(.*?)</div>',
]


def _clean_text(fragment):
    t = re.sub(r"<(script|style|figure|figcaption|table)[^>]*>.*?</\1>", " ", fragment, flags=re.S | re.I)
    t = re.sub(r"<br\s*/?>|</p>", "\n", t, flags=re.I)
    t = re.sub(r"<[^>]+>", " ", t)
    t = html.unescape(t)
    t = re.sub(r"[ \t\r\f\v]+", " ", t)
    t = re.sub(r"\n\s*\n+", "\n", t)
    return t.strip()


def fetch_full_article(url, max_chars=4000, timeout=8, resolver=None):
    """원문 본문을 길게 읽는다. 실패하면 빈 문자열."""
    if not url:
        return ""
    try:
        target = url
        if "news.google.com" in url:
            target = resolver(url) if resolver else ""
            if not target:
                return ""
        ctx = ssl.create_default_context()
        req = urllib.request.Request(target, headers=_UA)
        with urllib.request.urlopen(req, context=ctx, timeout=timeout) as resp:
            raw = resp.read(600000)
        for enc in ("utf-8", "euc-kr"):
            try:
                page = raw.decode(enc)
                break
            except UnicodeDecodeError:
                page = raw.decode("utf-8", errors="replace")
        for pat in _BODY_PATTERNS:
            m = re.search(pat, page, re.S | re.I)
            if m:
                text = _clean_text(m.group(1))
                if len(text) > 200:
                    return text[:max_chars]
        paras = [_clean_text(p) for p in re.findall(r"<p[^>]*>(.*?)</p>", page, re.S | re.I)]
        paras = [p for p in paras if len(p) > 30]
        return "\n".join(paras)[:max_chars]
    except Exception:
        return ""


def _load_sources_file():
    try:
        with open(CARD_SOURCES_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def load_card_sources():
    return [s for s in _load_sources_file().get("sources", []) if s.get("enabled")]


def _parse_rss_date(text):
    text = (text or "").strip()
    for fmt in ("%Y-%m-%d %H:%M:%S", "%a, %d %b %Y %H:%M:%S %z", "%a, %d %b %Y %H:%M:%S %Z",
                "%Y-%m-%d %H:%M", "%Y-%m-%d", "%Y.%m.%d"):
        try:
            dt = datetime.strptime(text, fmt)
            return dt.replace(tzinfo=None)
        except ValueError:
            continue
    return None


def fetch_extra_sources(now=None, max_age_hours=30, per_source=25):
    """data/card_sources.json 에서 켜 둔 RSS(원문 링크가 바로 오는 업계지)를 읽는다."""
    import xml.etree.ElementTree as ET
    now = now or datetime.now()
    out = []
    for src in load_card_sources():
        try:
            req = urllib.request.Request(src["rss"], headers=_UA)
            with urllib.request.urlopen(req, context=ssl.create_default_context(), timeout=12) as resp:
                root = ET.fromstring(resp.read())
        except Exception as e:
            print(f"[카드뉴스] 추가 출처 '{src.get('name')}' 읽기 실패: {type(e).__name__} {getattr(e, 'code', '')}")
            continue
        drop = list(src.get("drop_words", [])) + list(_load_sources_file().get("drop_words_all", []))
        keep = src.get("keep_words") or []
        for it in root.iter("item"):
            title = html.unescape((it.findtext("title") or "").strip())
            link = (it.findtext("link") or "").strip()
            dt = _parse_rss_date(it.findtext("pubDate"))
            if not title or not link or (dt and (now - dt).total_seconds() > max_age_hours * 3600):
                continue
            if any(w in title for w in drop) and not any(w in title for w in NEWTECH_WORDS):   # 신의료기술 기사는 "허가" 등이 있어도 살림
                continue
            desc = _clean_text(it.findtext("description") or "")
            if keep and not any(w in title + desc for w in keep):
                continue
            out.append({"title": title, "link": link, "source": src["name"], "datetime": dt,
                        "summary": desc, "category_id": "card_extra", "category_label": src.get("label", "업계"),
                        "source_kind": src.get("kind", "press")})
            if len([o for o in out if o["source"] == src["name"]]) >= per_source:
                break
    nt = [o for o in out if any(w in o["title"] + o["summary"] for w in NEWTECH_WORDS)]
    print(f"[카드뉴스] 추가 출처 기사 {len(out)}건 중 신의료기술 {len(nt)}건"
          + "".join(f"\n[카드뉴스]   신의료기술 · {o['source']} · {_shorten(o['title'], 50)}" for o in nt[:6]))
    return out


_STOP = {"보험", "보험사", "업계", "관련", "위해", "통해", "대한", "올해", "내년", "확대", "추진", "단독", "종합"}


def _words(title):
    t = re.sub(r"\[[^\]]*\]|\([^)]*\)", " ", title or "")
    return {w for w in re.findall(r"[가-힣A-Za-z0-9]{2,}", t) if w not in _STOP}


def same_story(t1, t2):
    """두 제목이 같은 사안인지 (핵심어 겹침 + 글자 유사도)."""
    import difflib
    a, b = _words(t1), _words(t2)
    if not a or not b:
        return False
    overlap = len(a & b) / min(len(a), len(b))
    ratio = difflib.SequenceMatcher(None, re.sub(r"\s+", "", t1), re.sub(r"\s+", "", t2)).ratio()
    return overlap >= 0.6 or (overlap >= 0.4 and ratio >= 0.5)


_TAG_MAP = {"질병·치료비 리얼리티": "질병", "간병·돌봄 대란": "간병", "제도·정책 이슈": "제도",
            "상품·시장 동향": "상품", "성공·동기부여": "현장", "금감원 공식": "제도", "국회청원 (보험·의료)": "청원"}


def _short_tag(label):
    return _TAG_MAP.get(label or "", (label or "뉴스")[:2])


# 카드 후보 고르는 기준 — data/card_rules.json (2026-12-31 승현님: "엄한 뉴스가 많고 상품광고를 많이 끌고 온다")
#   1) 보험사·GA 상품 출시 홍보, 인사·주가·행사 소식은 후보에서 뺀다
#   2) 제도·감독, 수수료·판매, 연금, 보상·약관, 실손·의료비 제도 기사를 앞으로
#   3) 질병 기사는 치료비·보장과 이어질 때만 점수, 연구 결과·통계만 있는 기사는 감점
#   4) 최근 카드에 쓴 기사(같은 링크)는 다시 쓰지 않는다
CARD_RULES_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "card_rules.json")
CORE_CARD_BONUS = 5   # 주력 담보 기사 카드 후보 가산
NEWTECH_WORDS = ("신의료기술", "혁신의료기술", "선진입", "혁신의료기기")
_RULES_CACHE = {}


def load_card_rules(path=None):
    path = path or CARD_RULES_FILE
    if path not in _RULES_CACHE:
        try:
            with open(path, "r", encoding="utf-8") as f:
                _RULES_CACHE[path] = json.load(f)
        except Exception:
            _RULES_CACHE[path] = {}
    return _RULES_CACHE[path]


def _has(text, words):
    return any(w and w in text for w in (words or []))


def is_own_company(item, rules=None):
    rules = rules or load_card_rules()
    return _has(item.get("title") or "", (rules.get("promo") or {}).get("own_company"))


def is_promo(item, rules=None):
    """보험사·GA 이름 + 출시·선봬·라인업 같은 홍보 표현이 제목에 같이 있으면 상품 광고성 기사."""
    rules = rules or load_card_rules()
    pr = rules.get("promo") or {}
    title = item.get("title") or ""
    if _has(title, pr.get("unless")):
        return False
    if _has(title, pr.get("own_company")):   # 우리 회사 상품 기사는 빼지 않고 collect_candidates에서 하루 own_max건까지만
        return False
    return bool(_has(title, pr.get("companies")) and _has(title, pr.get("words")))


def is_noise(item, rules=None):
    """인사·주가·행사·사회공헌·회사 경영 소식."""
    rules = rules or load_card_rules()
    nz = rules.get("noise") or {}
    title = item.get("title") or ""
    return _has(title, nz.get("words")) and not _has(title, nz.get("unless"))


def topic_hits(item, rules=None):
    rules = rules or load_card_rules()
    title = item.get("title") or ""
    text = title + " " + (item.get("summary") or "")
    out = {}
    for name, t in (rules.get("topics") or {}).items():
        if name.startswith("_"):
            continue
        w = int(t.get("weight", 0))
        if _has(title, t.get("words")):
            out[name] = w * 2
        elif _has(text, t.get("words")):
            out[name] = w
    return out


def main_topic(item, rules=None):
    """기사의 대표 주제: 가장 점수 큰 주제(제도·감독은 다른 주제가 없을 때만)."""
    hits = topic_hits(item, rules)
    if len(hits) > 1:
        hits.pop("제도·감독", None)
    return max(hits, key=hits.get) if hits else ""


def is_medical_only(item, rules=None):
    """질병 이야기는 있는데 치료비·보장·제도와 이어지지 않는 기사."""
    rules = rules or load_card_rules()
    d = rules.get("disease") or {}
    text = (item.get("title") or "") + " " + (item.get("summary") or "")
    return _has(text, d.get("words")) and not _has(text, d.get("link")) and not topic_hits(item, rules)


def sales_score(item, rules=None):
    """RC가 오늘 고객 상담·문자에 바로 쓸 만한 정도. 클수록 앞으로."""
    rules = rules or load_card_rules()
    d = rules.get("disease") or {}
    title = item.get("title") or ""
    text = title + " " + (item.get("summary") or "")
    topics = topic_hits(item, rules)
    score = sum(topics.values())
    linked = _has(text, d.get("link"))
    if _has(text, d.get("words")):
        if linked:
            score += int(d.get("weight", 2)) * (2 if _has(title, d.get("words")) else 1)
        elif item.get("source_kind") == "medical":
            score -= int(d.get("medical_nolink_penalty", 6))
        else:
            score += int(d.get("plain_weight", 1))
    if _has(title, d.get("research")) and not linked and not topics:
        score -= int(d.get("research_penalty", 6))
    # 신의료기술이 비급여 비용·실손/특약 보장과 이어지면 앞으로 (2026-12-15 승현님 요청)
    if _has(text, NEWTECH_WORDS) and _has(text, ("비급여", "실손", "특약", "보장", "본인부담", "치료비")):
        score += 6
    return score


def _link_key(link):
    """최근 카드 기사 비교용 짧은 열쇠(공개 리포엔 기사 주소 대신 이 값만 남긴다)."""
    import hashlib
    link = (link or "").strip()
    return hashlib.sha1(link.encode("utf-8")).hexdigest()[:12] if link else ""


CARD_STATUS_FILE = os.path.join("data", "card_status.json")


def load_recent_keys(today, status=None, days=None):
    """data/card_status.json 의 recent(최근 카드 기사 열쇠)에서 days일 안의 것만."""
    if status is None:
        try:
            with open(CARD_STATUS_FILE, "r", encoding="utf-8") as f:
                status = json.load(f)
        except Exception:
            status = {}
    days = int(days if days is not None else load_card_rules().get("repeat_days", 7))
    keys = set()
    for row in (status or {}).get("recent", []):
        try:
            d = datetime.strptime(row.get("d", ""), "%Y-%m-%d")
        except ValueError:
            continue
        if 0 <= (today.replace(tzinfo=None) - d).days <= days and d.date() != today.date():
            keys.update(row.get("k", []))
    return keys


def remember_card_links(status, today, links, days=14):
    """오늘 카드에 쓴 기사 열쇠를 status["recent"]에 더하고 오래된 날은 지운다."""
    rows = [r for r in (status or {}).get("recent", []) if r.get("d") != today.strftime("%Y-%m-%d")]
    keys = [k for k in (_link_key(l) for l in links) if k]
    if keys:
        rows.append({"d": today.strftime("%Y-%m-%d"), "k": keys})
    cut = today.replace(tzinfo=None)
    def _ok(r):
        try:
            return (cut - datetime.strptime(r.get("d", ""), "%Y-%m-%d")).days <= days
        except ValueError:
            return False
    return [r for r in rows if _ok(r)][-days:]


def _naive(dt):
    """사이트 기사(시간대 있음)와 업계지 RSS(시간대 없음)를 같이 비교할 수 있게 현지 시각으로 맞춘다."""
    if not isinstance(dt, datetime):
        return None
    return dt.astimezone().replace(tzinfo=None) if dt.tzinfo else dt


def filter_pool(pool, rules=None, recent_keys=None, log=None):
    """광고·홍보성, 회사 소식, 최근 카드에 쓴 기사를 뺀다. (남은 기사, 뺀 기사[(이유, 기사)])"""
    rules = rules or load_card_rules()
    recent = set(recent_keys or ())
    keep, dropped = [], []
    for it in pool:
        if not it.get("title"):
            continue
        if is_promo(it, rules):
            dropped.append(("상품 홍보", it))
        elif is_noise(it, rules):
            dropped.append(("회사 소식", it))
        elif recent and _link_key(it.get("link")) in recent:
            dropped.append(("최근 카드에 씀", it))
        else:
            keep.append(it)
    if log:
        from collections import Counter
        cnt = Counter(r for r, _ in dropped)
        log("[카드뉴스] 후보에서 뺌: " + (", ".join(f"{k} {v}건" for k, v in cnt.items()) or "없음"))
    return keep, dropped


def collect_candidates(data, extra_items=None, limit=12, rules=None, recent_keys=None, log=None):
    """브리핑 결과(data: {category_id: [items]}) + 추가 출처에서 카드 후보를 모은다.
    광고·홍보성·회사 소식·최근 카드 기사를 빼고, 같은 사안은 여러 매체를 한 후보로 묶고(출처 함께 표기),
    영업 활용 점수(제도·수수료·연금·보상·실손·주력 담보) 높은 순, 같으면 최신 순으로 고른다."""
    rules = rules or load_card_rules()
    pool = list(extra_items or [])
    for cat_id, items in (data or {}).items():
        if cat_id in SKIP_CATEGORIES:
            continue
        pool.extend(dict(x, from_site=True) for x in items)   # 사이트가 이미 영업관련성으로 거른 기사
    pool, _ = filter_pool(pool, rules, recent_keys, log=log)
    groups = []
    for it in pool:
        for g in groups:
            if same_story(g[0]["title"], it["title"]):
                if it.get("source") not in {x.get("source") for x in g}:
                    g.append(it)
                break
        else:
            groups.append([it])
    oldest = datetime(1970, 1, 1)

    def rank(g):
        gov = any(x.get("source_kind") == "gov" for x in g)
        latest = max(_naive(x.get("datetime")) or oldest for x in g)
        site = any(x.get("from_site") for x in g)
        core = any(x.get("core_hits") for x in g)   # 주력 담보 기사(data/core_coverages.json)는 카드에도 먼저
        score = (max(sales_score(x, rules) for x in g) + (4 if gov else 0) + (2 if site else 0) + min(len(g) - 1, 3)
                 + (CORE_CARD_BONUS if core else 0))
        return (score, latest)

    groups.sort(key=rank, reverse=True)
    good = [g for g in groups if rank(g)[0] > 0]
    groups = good if len(good) >= 4 else groups      # 영업과 무관한 기사(점수 0 이하)는 쓸 기사가 충분하면 뺀다
    # 질병만 다룬 기사·우리 회사 상품 기사는 하루 몇 건까지만(나머지는 뒤로)
    d = rules.get("disease") or {}
    max_med = int(d.get("max_medical_cards", 1))
    own_max = int((rules.get("promo") or {}).get("own_max", 1))
    max_same = int(rules.get("max_same_topic", 2))
    front, back, n_med, n_own, n_topic = [], [], 0, 0, {}
    for g in groups:
        med = all(is_medical_only(x, rules) for x in g)
        own = any(is_own_company(x, rules) for x in g)
        main = main_topic(g[0], rules)
        if (med and n_med >= max_med) or (own and n_own >= own_max) or (main and n_topic.get(main, 0) >= max_same):
            back.append(g)
            continue
        n_med += med
        n_own += own
        if main:
            n_topic[main] = n_topic.get(main, 0) + 1
        front.append(g)
    groups = front + back
    cands = []
    for g in groups[:limit]:
        g = sorted(g, key=lambda x: (x.get("source_kind") != "gov", -len(x.get("summary") or "")))
        lead = dict(g[0])
        lead["also"] = g[1:]
        lead["source"] = "·".join(dict.fromkeys(x.get("source", "") for x in g if x.get("source")))
        lead["sales_score"] = rank(g)[0]
        lead["topics"] = sorted({k for x in g for k in topic_hits(x, rules)})
        cands.append(lead)
    return cands


# -------------------------------------------------------------------------
# 2. Gemini 프롬프트 · 응답 정리
# -------------------------------------------------------------------------
def build_prompt(articles, today, body_chars=BODY_CHARS_FOR_PROMPT):
    """articles: [{"id", "title", "source", "date", "body"}]"""
    blocks = []
    for a in articles:
        body = (a.get("body") or "")[:body_chars] or "(본문 없음 — 제목만 사용 가능)"
        blocks.append(f"[기사 {a['id']}] 출처: {a['source']} | 날짜: {a['date']}\n제목: {a['title']}\n본문:\n{body}")
    wd = WEEKDAYS[today.weekday()]
    return f"""너는 보험 영업 조직(설계사·지점장)에게 매일 아침 보내는 '보험 뉴스 카드뉴스'의 편집자다.
아래 기사들만 근거로 카드 문구를 JSON으로 써라. 디자인은 정해져 있고 너는 칸만 채운다.

[절대 규칙]
1. 기사에 없는 사실·숫자·회사명·상품명·보장 금액을 쓰지 않는다. 숫자는 기사 본문(또는 제목)에 적힌 그대로 옮긴다.
2. 보험료·보장 금액·수수료율 같은 판매 조건을 지어내거나 계산하지 않는다. 권유·과장 표현(최고, 무조건, 꼭 가입) 금지.
3. 본문이 없거나 숫자가 부족한 기사는 카드로 고르지 말고 표지 헤드라인에만 쓴다.
4. 강조하고 싶은 핵심어는 [[ ]]로 감싼다 (한 문장에 한 번, 짧게). 예: "1월 1일 신계약부터 [[수수료 지급한도]]가 바뀝니다."
5. 문장은 쉬운 우리말, 존댓말 '~입니다/~합니다'. 줄임 글자 수를 지킨다(공백 포함).
6. 한 카드 안의 숫자끼리 서로 맞아야 한다. 부제·제목·핵심에 "A~B%" 같은 범위를 쓰면 숫자 칸의 같은 단위 숫자도 그 범위 안이어야 한다. 기사 제목과 본문 숫자가 다르면 본문의 상품별·항목별 숫자를 쓰고, 범위는 쓰지 않는다.

[고르는 기준] 읽는 사람은 설계사(RC)다. RC가 오늘 고객 상담이나 고객 문자에 바로 꺼내 쓸 수 있는 기사를 카드로 고른다.
- 1순위: 제도·감독 변화(금감원·금융위·복지부 발표, 새해 달라지는 제도), 수수료·판매 제도(분급·시책·GA), 연금·사회보험(국민연금 보험료율 등), 보상·약관 해석(보험금 한도·지급 기준·분쟁 사례), 실손·의료비 제도(급여·본인부담·도수치료 등)
- 2순위: 질병·치료비 기사 중 치료비·간병비 부담이나 보장과 바로 이어지는 것
- 빼기: 보험사·GA의 상품 출시·라인업 홍보 기사, 연구 결과·질병 통계만 있고 보험·치료비와 무관한 기사, 해외 업계 동향, 회사 실적·주가, 인사·수상·인증·사회공헌·행사
- 기사 번호가 작을수록 영업 활용도가 높게 미리 골라 둔 기사다. 비슷하면 번호 작은 기사를 고른다.
- 시사점은 "고객에게 이렇게 말할 수 있다" 수준으로 쓰되, 기사에 없는 보장 금액·상품명은 쓰지 않는다.

[출력 JSON 형식]
{{
  "cover": {{
    "title1": "표지 큰 제목 첫 줄 (12자 이내, 검정)",
    "title2": "표지 큰 제목 둘째 줄 (14자 이내, 파랑)",
    "sub": "표지 부제 (34자 이내, 예: 수수료 한도 개편부터 새 상품설명서까지, [[주요 뉴스 8가지]].)",
    "headlines": [{{"id": 기사번호, "tag": "분야 2~3자(GA·제도·상품·시장·인사·연금·증시·질병 등)", "text": "헤드라인 (24자 이내, 핵심어 [[ ]])"}}]
  }},
  "cards": [{{
    "id": 기사번호,
    "tag": "분야 · 시점이나 핵심 (14자 이내, 예: GA · 4년 분급 D-1개월)",
    "title1": "큰 제목 첫 줄 (11자 이내)",
    "title2": "큰 제목 둘째 줄 (12자 이내, 파랑)",
    "sub": "부제 한 줄 (30자 이내, 핵심어 [[ ]])",
    "stats": [{{"value": "숫자 (8자 이내, 예: 70:30, 25~35%, 11건)", "label": "무슨 숫자인지 (12자 이내)", "note": "보충 (20자 이내)"}}],
    "points": [{{"head": "키워드 — 핵심 한 줄 (26자 이내)", "body": "보충 한 줄 (28자 이내)"}}],
    "insight": ["시사점 첫 줄 (28자 이내, 핵심어 [[ ]])", "시사점 둘째 줄 (30자 이내)"]
  }}]
}}
- headlines: 기사 중 영업에 의미 있는 것 최대 {MAX_HEADLINES}개, 중요한 순.
- cards: 본문이 충분한 기사 최대 {MAX_NEWS_CARDS}개. stats는 정확히 3개(본문 숫자가 모자라면 2개), points는 정확히 3개.
- 표지 제목은 가장 중요한 카드 기사의 제목을 쓴다.

오늘: {today.year}.{today.month:02d}.{today.day:02d} ({wd})

{chr(10).join(blocks)}
"""


def parse_llm_json(text):
    if not text:
        return None
    t = text.strip()
    t = re.sub(r"^```(?:json)?\s*|\s*```$", "", t)
    try:
        obj = json.loads(t)
    except Exception:
        m = re.search(r"\{.*\}", t, re.S)
        try:
            obj = json.loads(m.group(0)) if m else None
        except Exception:
            obj = None
    if isinstance(obj, list):       # [{cover, cards}] 또는 카드 배열로 오는 경우
        if len(obj) == 1 and isinstance(obj[0], dict) and ("cover" in obj[0] or "cards" in obj[0]):
            obj = obj[0]
        elif all(isinstance(x, dict) for x in obj):
            obj = {"cards": obj}
        else:
            obj = None
    return obj if isinstance(obj, dict) else None


# -------------------------------------------------------------------------
# 3. 숫자 검증
# -------------------------------------------------------------------------
_NUM_RE = re.compile(r"\d+(?:\.\d+)?")


def _nums(text):
    return _NUM_RE.findall((text or "").replace(",", ""))


def number_ok(text, source_text):
    """text 속 숫자가 모두 source_text에 있으면 True.
    '2027.4'처럼 원문에 '2027년 4월'로 적힌 경우를 위해, 소수점 숫자는 정수 조각이 모두 있으면 통과."""
    src_tokens = set(_nums(source_text))
    src_ints = set(_NUM_RE.findall(re.sub(r"[.,]", " ", source_text or "")))
    for tok in _nums(text):
        if tok in src_tokens:
            continue
        if "." in tok and all(p in src_ints for p in tok.split(".")):
            continue
        return False
    return True


_UNIT = r"(%|%p|배|만원|억원|조원|원|명|건)"
_RANGE_RE = re.compile(r"(\d[\d,]*(?:\.\d+)?)\s*" + _UNIT + r"?\s*[~∼～\-–]\s*(\d[\d,]*(?:\.\d+)?)\s*" + _UNIT)
_VALUE_RE = re.compile(r"^\s*(\d[\d,]*(?:\.\d+)?)\s*" + _UNIT + r"\s*$")


def _f(x):
    return float(x.replace(",", ""))


def range_conflicts(texts, stats):
    """texts 속 'A~B단위' 범위와 같은 단위의 숫자 칸 값이 범위 밖이면 그 값들을 돌려준다 (서로 모순 검사)."""
    ranges = []
    for t in texts:
        for lo, u1, hi, u2 in _RANGE_RE.findall(_plain(t or "")):
            if u1 and u1 != u2:
                continue
            a, b = sorted((_f(lo), _f(hi)))
            ranges.append((a, b, u2))
    bad = []
    for st in stats:
        m = _VALUE_RE.match(_plain(str(st.get("value", ""))))
        if not m:
            continue
        val, unit = _f(m.group(1)), m.group(2)
        for a, b, u in ranges:
            if u == unit and not (a <= val <= b):
                bad.append(st.get("value"))
                break
    return bad


def verify_card(card, source_text, log=print):
    """숫자 검증을 통과한 카드(dict)를 돌려주거나, 카드를 쓰면 안 되면 None."""
    label = (card.get("title1", "") + card.get("title2", ""))[:20]
    for key in ("tag", "title1", "title2", "sub"):
        if not number_ok(card.get(key, ""), source_text):
            log(f"[카드뉴스] 숫자 검증 실패({key}) → 카드 제외: {label}")
            return None
    if not all(number_ok(line, source_text) for line in card.get("insight", [])):
        log(f"[카드뉴스] 숫자 검증 실패(시사점) → 카드 제외: {label}")
        return None
    stats = []
    for s in card.get("stats", [])[:3]:
        joined = " ".join(str(s.get(k, "")) for k in ("value", "label", "note"))
        if s.get("value") and number_ok(joined, source_text):
            stats.append(s)
        else:
            log(f"[카드뉴스] 원문에 없는 숫자 → 숫자 칸 제외: {s.get('value')} ({label})")
    points = []
    for p in card.get("points", [])[:3]:
        if number_ok(p.get("head", "") + " " + p.get("body", ""), source_text):
            points.append(p)
        else:
            log(f"[카드뉴스] 원문에 없는 숫자 → 핵심 줄 제외: {p.get('head', '')[:20]}")
    if len(points) < 2:
        log(f"[카드뉴스] 핵심 내용이 2줄 미만 → 카드 제외: {label}")
        return None
    texts = [card.get(k, "") for k in ("tag", "title1", "title2", "sub")] + list(card.get("insight", []))
    texts += [p.get("head", "") + " " + p.get("body", "") for p in points]
    bad = range_conflicts(texts, stats)
    if bad:
        # 글의 범위와 안 맞는 숫자 칸만 뺀다 (카드 전체를 버리면 그날 가장 중요한 기사가 빠질 수 있음)
        log(f"[카드뉴스] 부제·제목의 범위와 숫자 칸이 서로 안 맞음({', '.join(map(str, bad))}) → 그 숫자 칸만 제외: {label}")
        stats = [st for st in stats if st.get("value") not in bad]
    benefits = []
    for b in card.get("benefits", []):          # 2단계용: 담보·금액은 원문(아침열기)에 있는 것만
        if number_ok(b.get("name", "") + " " + b.get("amount", ""), source_text):
            benefits.append(b)
        else:
            log(f"[카드뉴스] 원문에 없는 금액 → 담보 줄 제외: {b.get('name', '')}")
    out = dict(card)
    out["stats"], out["points"], out["benefits"] = stats, points, benefits
    out["channel"] = card.get("channel") if card.get("channel") in CHANNELS else "공통"
    return out


def build_spec(llm, articles, today, log=print):
    """LLM 응답 + 기사 → 검증된 렌더링 명세. 카드가 하나도 없어도 표지는 만든다."""
    by_id = {a["id"]: a for a in articles}

    def src_text(a):
        return f"{a['title']}\n{a.get('body') or ''}"

    cards = []
    used = set()
    for c in (llm or {}).get("cards", []):
        a = by_id.get(c.get("id"))
        if not a or a["id"] in used or len(a.get("body") or "") < 200:
            continue
        v = verify_card(c, src_text(a), log=log)
        if v:
            v["source_line"] = f"출처 · {a['source']}({a['date_dot']})"
            v["link"] = a.get("link", "")
            cards.append(v)
            used.add(a["id"])
        if len(cards) >= MAX_NEWS_CARDS:
            break

    cover = (llm or {}).get("cover") or {}
    heads = []
    for h in cover.get("headlines", []):
        a = by_id.get(h.get("id"))
        card_stats = next((c["stats"] for c in cards if c.get("id") == h.get("id")), [])
        if a and h.get("text") and range_conflicts([h["text"]], card_stats):
            log(f"[카드뉴스] 헤드라인 범위가 기사 카드 숫자와 안 맞음 → 제외: {_plain(h['text'])[:20]}")
            continue
        if a and h.get("text") and number_ok(h["text"], src_text(a)):
            heads.append({"tag": h.get("tag", "뉴스")[:4], "text": h["text"], "source": a["source"], "date": a["date_dot"]})
        elif a:
            log(f"[카드뉴스] 헤드라인 숫자 검증 실패 → 제외: {h.get('text', '')[:20]}")
        if len(heads) >= MAX_HEADLINES:
            break
    if not heads:   # Gemini를 못 쓴 날: 기사 제목 그대로
        for a in articles[:MAX_HEADLINES]:
            heads.append({"tag": a.get("tag", "뉴스"), "text": _shorten(a["title"], 30), "source": a["source"], "date": a["date_dot"]})

    t1, t2 = cover.get("title1", ""), cover.get("title2", "")
    lead_id = (cover.get("headlines") or [{}])[0].get("id")
    card_ids = {c.get("id") for c in cards}
    if cards and lead_id not in card_ids:
        # 표지 제목이 카드로 안 나온 기사를 가리키면 안 됨 → 첫 카드 제목·기본 부제로
        log("[카드뉴스] 표지 제목 기사가 카드에서 빠짐 → 첫 카드 제목으로 대체")
        t1, t2 = cards[0]["title1"], cards[0]["title2"]
        cover = dict(cover, sub="")
    top_src = by_id.get((cards[0] if cards else {}).get("id"))
    cover_src = src_text(top_src) if top_src else "\n".join(src_text(a) for a in articles)
    if not (t1 and number_ok(t1 + t2, cover_src)):
        t1, t2 = (cards[0]["title1"], cards[0]["title2"]) if cards else ("오늘의", "보험 뉴스")
    if cards and range_conflicts([t1, t2], cards[0]["stats"]):
        log("[카드뉴스] 표지 제목 범위가 첫 카드 숫자와 안 맞음 → 첫 카드 제목으로 대체")
        t1, t2 = cards[0]["title1"], cards[0]["title2"]
    sub = cover.get("sub", "")
    if cards and range_conflicts([sub], [s for c in cards for s in c["stats"]]):
        log("[카드뉴스] 표지 부제 범위가 카드 숫자와 안 맞음 → 기본 부제로 대체")
        sub = ""
    sub_nums_ok = number_ok(sub.replace(str(len(heads)), ""), "\n".join(src_text(a) for a in articles))
    if not sub or not sub_nums_ok:
        sub = f"오늘 영업 현장에서 알아 둘 [[주요 뉴스 {len(heads)}가지]]."
    else:
        sub = re.sub(r"주요 뉴스 \d+가지", f"주요 뉴스 {len(heads)}가지", sub)

    srcs = list(dict.fromkeys(x for h in heads for x in h["source"].split("·") if x))
    dates = sorted({h["date"] for h in heads})
    date_range = dates[0] if len(dates) == 1 else f"{dates[0]}~{dates[-1][5:]}" if dates else ""
    cover_line = f"출처 · {'·'.join(srcs[:3])}{'' if len(srcs) <= 3 else ' 외'}({date_range})"
    return {
        "date": today.strftime("%Y-%m-%d"),
        "date_label": f"{today.year}.{today.month:02d}.{today.day:02d} ({WEEKDAYS[today.weekday()]})",
        "cover": {"title1": t1, "title2": t2, "sub": sub, "headlines": heads, "source_line": cover_line},
        "cards": cards,
    }


def _shorten(s, n):
    s = re.sub(r"\s+", " ", s or "").strip()
    return s if len(s) <= n else s[: n - 1] + "…"


# -------------------------------------------------------------------------
# 4. HTML 틀 (보내주신 시안 디자인 고정)
# -------------------------------------------------------------------------
def _hl(text, cls="hl"):
    """[[강조]] → 파란 글자. 나머지는 HTML 이스케이프."""
    out, pos = [], 0
    for m in re.finditer(r"\[\[(.+?)\]\]", text or ""):
        out.append(html.escape(text[pos:m.start()]))
        out.append(f'<span class="{cls}">{html.escape(m.group(1))}</span>')
        pos = m.end()
    out.append(html.escape((text or "")[pos:]))
    return "".join(out)


def _plain(text):
    return html.escape(re.sub(r"\[\[(.+?)\]\]", r"\1", text or ""))


CSS = """
@font-face{font-family:'PretendardCard';font-weight:400;src:local('Pretendard Regular'),local('Pretendard-Regular'),url('https://cdn.jsdelivr.net/npm/pretendard@1.3.9/dist/public/static/Pretendard-Regular.otf')}
@font-face{font-family:'PretendardCard';font-weight:500;src:local('Pretendard Medium'),local('Pretendard-Medium'),url('https://cdn.jsdelivr.net/npm/pretendard@1.3.9/dist/public/static/Pretendard-Medium.otf')}
@font-face{font-family:'PretendardCard';font-weight:600;src:local('Pretendard SemiBold'),local('Pretendard-SemiBold'),url('https://cdn.jsdelivr.net/npm/pretendard@1.3.9/dist/public/static/Pretendard-SemiBold.otf')}
@font-face{font-family:'PretendardCard';font-weight:700;src:local('Pretendard Bold'),local('Pretendard-Bold'),url('https://cdn.jsdelivr.net/npm/pretendard@1.3.9/dist/public/static/Pretendard-Bold.otf')}
@font-face{font-family:'PretendardCard';font-weight:800;src:local('Pretendard ExtraBold'),local('Pretendard-ExtraBold'),url('https://cdn.jsdelivr.net/npm/pretendard@1.3.9/dist/public/static/Pretendard-ExtraBold.otf')}
*{margin:0;padding:0;box-sizing:border-box}
html,body{width:1080px;height:1350px;background:#fff}
body{font-family:'PretendardCard','Pretendard',sans-serif;color:#111827;letter-spacing:-0.02em;-webkit-font-smoothing:antialiased;word-break:keep-all}
.card{position:relative;width:1080px;height:1350px;overflow:hidden;background:#fff}
.top{background:#eef2ff;padding:46px 72px 30px}
.brand-row{display:flex;justify-content:space-between;align-items:baseline}
.brand{font-size:40px;font-weight:800;color:#0b3fd8;letter-spacing:-0.04em}
.meta{font-size:21px;font-weight:600;color:#4b5563}
.pill{display:inline-block;margin-top:30px;background:#0b3fd8;color:#fff;font-size:23px;font-weight:700;padding:11px 22px;border-radius:9px}
.chan{display:inline-block;margin-left:10px;background:#fff;color:#0b3fd8;border:2px solid #0b3fd8;font-size:20px;font-weight:700;padding:8px 16px;border-radius:9px}
.t1,.t2{font-size:64px;font-weight:800;line-height:1.2;letter-spacing:-0.045em;white-space:nowrap}
.t1{margin-top:22px;color:#111827}
.t2{color:#0b3fd8}
.sub{margin-top:18px;font-size:25px;font-weight:500;color:#1f2937}
.hl{color:#0b3fd8}
.body{padding:28px 72px 0}
.sec{display:flex;align-items:center;font-size:26px;font-weight:700;color:#0b3fd8;padding-bottom:16px;border-bottom:2px solid #e5e7eb}
.sec:before{content:'';width:7px;height:27px;background:#0b3fd8;margin-right:14px}
.stats{display:flex;padding:20px 0 4px}
.stat{flex:1 1 0;min-width:0;padding-right:20px}
.stat+.stat{border-left:2px solid #e5e7eb;padding-left:28px}
.sv{font-size:58px;font-weight:800;letter-spacing:-0.04em;line-height:1.1;white-space:nowrap;overflow:hidden}
.stat:first-child .sv{color:#0b3fd8}
.sl{margin-top:12px;font-size:22px;font-weight:700}
.sn{margin-top:8px;font-size:19px;font-weight:500;color:#4b5563;line-height:1.4}
.points{margin-top:24px}
.pt{display:flex;align-items:center;padding:17px 0;border-bottom:2px solid #e5e7eb}
.pn{width:86px;font-size:36px;font-weight:800;color:#0b3fd8}
.ph{font-size:25px;font-weight:700;white-space:nowrap;overflow:hidden}
.pb{margin-top:8px;font-size:21px;font-weight:500;color:#4b5563;white-space:nowrap;overflow:hidden}
.ins{position:absolute;left:72px;right:72px;bottom:110px;background:#0d1b4c;border-radius:22px;padding:26px 36px 30px;color:#fff}
.ins .lab{display:inline-block;background:#0b3fd8;font-size:20px;font-weight:700;padding:7px 16px;border-radius:7px}
.ins p{margin-top:14px;font-size:26px;font-weight:700;line-height:1.55}
.ins .hl{color:#7fb2ff}
.foot{position:absolute;left:72px;bottom:42px;font-size:15px;color:#9ca3af;line-height:1.75}
.hlines{margin-top:6px}
.hrow{display:flex;align-items:center;padding:15px 0;border-bottom:2px solid #e5e7eb}
.htag{width:94px;text-align:center;background:#eef2ff;color:#0b3fd8;font-size:20px;font-weight:700;padding:9px 0;border-radius:8px;margin-right:26px;flex:none}
.htxt{font-size:25px;font-weight:700;white-space:nowrap;overflow:hidden}
"""

FIT_JS = """
() => {
  // 1) 한 줄짜리 글이 폭을 넘으면 글자를 줄인다 (줄바꿈 없이 한 줄 유지)
  const fitW = (sel, min) => document.querySelectorAll(sel).forEach(el => {
    let fs = parseFloat(getComputedStyle(el).fontSize);
    while (el.scrollWidth > el.clientWidth + 1 && fs > min) { fs -= 1; el.style.fontSize = fs + 'px'; }
  });
  document.querySelectorAll('.t1,.t2,.htxt').forEach(el => { el.style.display = 'block'; el.style.overflow = 'hidden'; });
  fitW('.t1', 40); fitW('.t2', 40); fitW('.htxt', 18); fitW('.sv', 30); fitW('.ph', 19); fitW('.pb', 16);
  // 숫자 칸은 셋 다 같은 크기로 (가장 작은 값에 맞춤)
  const svs = [...document.querySelectorAll('.sv')];
  if (svs.length) { const m = Math.min(...svs.map(e => parseFloat(e.style.fontSize || getComputedStyle(e).fontSize))); svs.forEach(e => e.style.fontSize = m + 'px'); }
  // 2) 핵심 내용이 시사점 상자와 겹치면 줄 간격 → 글자 크기 순으로 줄인다
  const pts = [...document.querySelectorAll('.pt')], ins = document.querySelector('.ins');
  const over = () => (pts.length && ins) ? pts[pts.length - 1].getBoundingClientRect().bottom + 18 - ins.getBoundingClientRect().top : 0;
  let pad = 17, guard = 0;
  while (over() > 0 && guard++ < 40) {
    if (pad > 8) { pad -= 1; pts.forEach(e => { e.style.paddingTop = pad + 'px'; e.style.paddingBottom = pad + 'px'; }); }
    else { document.querySelectorAll('.ph,.pb,.sn,.sl').forEach(e => e.style.fontSize = (parseFloat(getComputedStyle(e).fontSize) - 1) + 'px'); }
  }
  const hl = [...document.querySelectorAll('.hrow')], foot = document.querySelector('.foot');
  let hpad = 15; guard = 0;
  while (hl.length && foot && hl[hl.length - 1].getBoundingClientRect().bottom + 20 > foot.getBoundingClientRect().top && hpad > 6 && guard++ < 20) {
    hpad -= 1; hl.forEach(e => { e.style.paddingTop = hpad + 'px'; e.style.paddingBottom = hpad + 'px'; });
  }
  // 3) 한 장짜리(.fitbox): 아래 안내 글과 겹치면 통째로 조금씩 줄인다
  const box = document.querySelector('.fitbox');
  let z = 1; guard = 0;
  while (box && foot && box.getBoundingClientRect().bottom + 16 > foot.getBoundingClientRect().top && z > 0.7 && guard++ < 40) {
    z -= 0.02; box.style.zoom = z;
  }
  const boxOver = box && foot ? box.getBoundingClientRect().bottom + 16 > foot.getBoundingClientRect().top : false;
  return { font: document.fonts.check('800 40px PretendardCard'), overlap: over() > 0 || boxOver };
}
"""


def _page(inner):
    return f'<!DOCTYPE html><html lang="ko"><head><meta charset="utf-8"><style>{CSS}</style></head><body>{inner}</body></html>'


def _top(brand, meta, pill, t1, t2, sub, channel="공통"):
    chan = f'<span class="chan">{html.escape(channel)}</span>' if channel == "GA" else ""
    return (f'<div class="top"><div class="brand-row"><div class="brand">{html.escape(brand)}</div>'
            f'<div class="meta">{html.escape(meta)}</div></div>'
            f'<div><span class="pill">{_plain(pill)}</span>{chan}</div>'
            f'<div class="t1">{_hl(t1)}</div><div class="t2">{_plain(t2)}</div>'
            f'<div class="sub">{_hl(sub)}</div></div>')


def render_cover_html(spec, brand=CARD_BRAND):
    c = spec["cover"]
    rows = "".join(f'<div class="hrow"><div class="htag">{_plain(h["tag"])}</div><div class="htxt">{_hl(h["text"])}</div></div>'
                   for h in c["headlines"])
    inner = (f'<div class="card">{_top(brand, spec["date_label"] + " · 보험 뉴스 브리핑", "오늘의 보험 뉴스", c["title1"], c["title2"], c["sub"])}'
             f'<div class="body"><div class="sec">오늘의 헤드라인</div><div class="hlines">{rows}</div></div>'
             f'<div class="foot">{html.escape(c["source_line"])}<br>{html.escape(CARD_FOOTNOTE)}</div></div>')
    return _page(inner)


def render_news_card_html(card, idx, total, brand=CARD_BRAND):
    stats = card.get("stats", [])
    stats_html = ""
    if stats:
        cols = "".join(f'<div class="stat"><div class="sv">{_plain(s.get("value"))}</div>'
                       f'<div class="sl">{_plain(s.get("label"))}</div><div class="sn">{_plain(s.get("note"))}</div></div>'
                       for s in stats)
        stats_html = f'<div class="sec">숫자로 보기</div><div class="stats">{cols}</div>'
    pts = "".join(f'<div class="pt"><div class="pn">{i:02d}</div><div style="min-width:0;flex:1"><div class="ph">{_plain(p.get("head"))}</div>'
                  f'<div class="pb">{_plain(p.get("body"))}</div></div></div>'
                  for i, p in enumerate(card.get("points", []), 1))
    ins = "<br>".join(_hl(line) for line in card.get("insight", [])[:2])
    sec_gap = ' style="margin-top:26px"' if stats else ""
    inner = (f'<div class="card">{_top(brand, f"카드뉴스 {idx} / {total}", card.get("tag", ""), card.get("title1", ""), card.get("title2", ""), card.get("sub", ""), card.get("channel", "공통"))}'
             f'<div class="body">{stats_html}<div class="sec"{sec_gap}>핵심 내용</div><div class="points" style="margin-top:0">{pts}</div></div>'
             f'<div class="ins"><span class="lab">시사점</span><p>{ins}</p></div>'
             f'<div class="foot">{html.escape(card.get("source_line", ""))}<br>{html.escape(CARD_FOOTNOTE)}</div></div>')
    return _page(inner)


def render_html_pages(spec, brand=CARD_BRAND):
    pages = [("00_cover", render_cover_html(spec, brand))]
    n = len(spec["cards"])
    for i, c in enumerate(spec["cards"], 1):
        pages.append((f"{i:02d}_news", render_news_card_html(c, i, n, brand)))
    return pages


# -------------------------------------------------------------------------
# 5. PNG 찍기 (헤드리스 크롬)
# -------------------------------------------------------------------------
def screenshot_pages(pages, out_dir, chrome_path=None):
    """pages: [(이름, html)] → out_dir/이름.png. 실패하면 [] (브리핑 전체를 막지 않음)."""
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        print("[카드뉴스] playwright 미설치 → PNG 생략 (HTML만 저장)")
        return []
    os.makedirs(out_dir, exist_ok=True)
    chrome_path = chrome_path or os.environ.get("CARD_CHROME_PATH")
    args = ["--no-sandbox", "--font-render-hinting=none"]
    paths = []
    with sync_playwright() as p:
        browser = None
        tries = ([{"executable_path": chrome_path}] if chrome_path else []) + [{"channel": "chrome"}, {}]
        for kw in tries:
            try:
                browser = p.chromium.launch(args=args, **kw)
                break
            except Exception as e:
                print(f"[카드뉴스] 브라우저 실행 실패({kw or 'chromium'}): {type(e).__name__}")
        if not browser:
            return []
        try:
            page = browser.new_page(viewport={"width": CARD_W, "height": CARD_H}, device_scale_factor=CARD_SCALE)
            for name, doc in pages:
                page.set_content(doc, wait_until="networkidle")
                page.evaluate("document.fonts.ready.then(() => true)")
                res = page.evaluate(FIT_JS) or {}
                if not res.get("font"):
                    print("[카드뉴스] 경고: Pretendard 글꼴을 못 불러와 기본 글꼴로 찍힘")
                if res.get("overlap"):
                    print(f"[카드뉴스] 경고: {name} 글이 길어 시사점 상자와 겹침")
                path = os.path.join(out_dir, f"{name}.png")
                page.screenshot(path=path, clip={"x": 0, "y": 0, "width": CARD_W, "height": CARD_H})
                paths.append(path)
        finally:
            browser.close()
    return paths


# -------------------------------------------------------------------------
# 6. 전달 (메일 — 공개 저장소·사이트에는 올리지 않음)
# -------------------------------------------------------------------------
def send_cards_mail(png_paths, spec, dry_run=False):
    user = os.environ.get("MAIL_USERNAME", "").strip()
    pw = re.sub(r"\s+", "", os.environ.get("MAIL_APP_PASSWORD", ""))
    to = os.environ.get("MAIL_TO", "").strip() or user
    if not png_paths:
        return False
    if not (user and pw):
        print("[카드뉴스] MAIL_USERNAME/MAIL_APP_PASSWORD 미설정 — 카드 메일 발송 생략")
        return False
    if dry_run:
        print("[DRY-RUN] 카드 메일 발송 생략")
        return False
    import smtplib
    from email.header import Header
    from email.mime.image import MIMEImage
    from email.mime.multipart import MIMEMultipart
    from email.mime.text import MIMEText
    msg = MIMEMultipart()
    msg["Subject"] = Header(f"[모닝브리핑] {spec['date_label']} 보험 뉴스 카드 {len(png_paths)}장", "utf-8")
    msg["From"], msg["To"] = user, to
    lines = ["오늘의 보험 뉴스 카드입니다. 원문 링크:"]
    lines += [f"· {_plain(c.get('title1'))} {_plain(c.get('title2'))}\n  {c.get('link', '')}" for c in spec["cards"]]
    lines += ["", "카드의 숫자는 모두 원문 기사에 있는 숫자만 남겼습니다. 공유 전 한 번 확인해 주세요.",
              "이 이미지는 공개 사이트에 올라가지 않고 이 메일로만 보내집니다."]
    msg.attach(MIMEText("\n".join(lines), "plain", "utf-8"))
    for pth in png_paths:
        with open(pth, "rb") as f:
            img = MIMEImage(f.read(), _subtype="png")
        img.add_header("Content-Disposition", "attachment", filename=f"card_{spec['date']}_{os.path.basename(pth)}")
        msg.attach(img)
    try:
        with smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=60) as smtp:
            smtp.login(user, pw)
            smtp.sendmail(user, [to], msg.as_string())
        print(f"[카드뉴스] 카드 메일 발송 성공 ({len(png_paths)}장)")
        return True
    except Exception as e:
        print(f"[카드뉴스] 카드 메일 발송 실패: {type(e).__name__}")
        return False


# -------------------------------------------------------------------------
# 카드를 못 만든 날 보내는 안내 메일
# -------------------------------------------------------------------------
def failure_mail_text(spec, articles, reason, retry_note=""):
    """기사 카드를 못 만든 날 보내는 안내 메일(본문만, 첨부 없음)."""
    lines = [f"오늘({spec['date_label']}) 기사 카드를 만들지 못했습니다.",
             f"이유: {reason}"]
    if retry_note:
        lines.append(retry_note)
    picked = [a for a in articles if len(a.get("body") or "") >= 200][:6] or articles[:6]
    if picked:
        lines += ["", "오늘 카드 후보로 고른 기사(원문 링크):"]
        lines += [f"· {a['title']} ({a['source']})\n  {a.get('link', '')}" for a in picked]
    lines += ["", "표지 한 장만 보내던 방식은 없앴습니다. 카드가 만들어지면 평소처럼 이미지로 보내 드립니다."]
    return "\n".join(lines)


def send_failure_mail(spec, articles, reason, retry_note="", dry_run=False):
    user = os.environ.get("MAIL_USERNAME", "").strip()
    pw = re.sub(r"\s+", "", os.environ.get("MAIL_APP_PASSWORD", ""))
    to = os.environ.get("MAIL_TO", "").strip() or user
    if not (user and pw):
        print("[카드뉴스] MAIL_USERNAME/MAIL_APP_PASSWORD 미설정 — 실패 안내 메일 생략")
        return False
    if dry_run:
        print("[DRY-RUN] 실패 안내 메일 생략")
        return False
    import smtplib
    from email.header import Header
    from email.mime.text import MIMEText
    msg = MIMEText(failure_mail_text(spec, articles, reason, retry_note), "plain", "utf-8")
    msg["Subject"] = Header(f"[모닝브리핑] {spec['date_label']} 카드 생성 실패 — {reason}", "utf-8")
    msg["From"], msg["To"] = user, to
    try:
        with smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=60) as smtp:
            smtp.login(user, pw)
            smtp.sendmail(user, [to], msg.as_string())
        print("[카드뉴스] 실패 안내 메일 발송 성공")
        return True
    except Exception as e:
        print(f"[카드뉴스] 실패 안내 메일 발송 실패: {type(e).__name__}")
        return False


# -------------------------------------------------------------------------
# 7. 앱 카드 보관함(비공개 Cloudflare Workers KV) 올리기
#    공개 리포·공개 사이트에는 카드 이미지를 두지 않는다. 앱은 접속 코드로 Worker를 거쳐서만 본다.
#    CF_ACCOUNT_ID / CF_API_TOKEN 이 없으면 조용히 건너뛴다(메일은 그대로).
# -------------------------------------------------------------------------
CF_API = "https://api.cloudflare.com/client/v4"
CARD_KV_TITLE = os.environ.get("CARD_KV_TITLE", "achim-cards")   # 비공개 Workers KV 이름
CARD_TTL_SECONDS = 400 * 86400   # 카드 이미지·그날 정보는 400일 뒤 자동 삭제(무료 1GB 안에 머물게)
INDEX_KEEP_DAYS = 400


def _txt(text):
    """[[강조]] 표시만 뺀 글자(앱이 글자로 넣으므로 HTML 변환 안 함)."""
    return re.sub(r"\[\[(.+?)\]\]", r"\1", str(text or "")).strip()


def build_day_record(spec, png_paths):
    """앱이 읽는 그날 카드 정보. 카드를 누르면 원문 기사로 가도록 링크를 같이 둔다."""
    names = [os.path.basename(p) for p in png_paths]
    cover = next((n for n in names if n.startswith("00_")), names[0] if names else "")
    news = [n for n in names if n != cover]
    c = spec.get("cover", {})
    cards = []
    for card, fname in zip(spec.get("cards", []), news):
        cards.append({
            "file": fname,
            "tag": _txt(card.get("tag", "")),
            "title": _txt(f"{card.get('title1', '')} {card.get('title2', '')}").strip(),
            "sub": _txt(card.get("sub", "")),
            "channel": card.get("channel", "공통"),
            "source": card.get("source_line", ""),
            "link": card.get("link", ""),
        })
    return {
        "date": spec.get("date", ""),
        "label": spec.get("date_label", ""),
        "cover": {"file": cover, "title": _txt(f"{c.get('title1', '')} {c.get('title2', '')}").strip(),
                  "headlines": [_txt(h.get("text", "")) for h in c.get("headlines", [])]},
        "cards": cards,
    }


def merge_index(index, day):
    """cards/index.json: 최신 날짜가 앞. 같은 날짜는 새것으로 바꾼다."""
    days = [d for d in (index or {}).get("days", []) if d.get("date") != day["date"]]
    days.append({
        "date": day["date"], "label": day["label"], "title": day["cover"]["title"],
        "cover": day["cover"]["file"], "count": 1 + len(day["cards"]),
        "tags": list(dict.fromkeys(c["tag"] for c in day["cards"] if c["tag"])),
        "titles": [c["title"] for c in day["cards"]],
    })
    days.sort(key=lambda d: d["date"], reverse=True)
    return {"days": days[:INDEX_KEEP_DAYS]}


def _kv_namespace_id(requests, acct, auth):
    """이름이 CARD_KV_TITLE인 KV id를 찾는다(배포 워크플로가 만들어 둠)."""
    page = 1
    while page <= 10:
        r = requests.get(f"{CF_API}/accounts/{acct}/storage/kv/namespaces",
                         params={"per_page": 100, "page": page}, headers=auth, timeout=30)
        if r.status_code != 200:
            raise RuntimeError(f"KV 목록 HTTP {r.status_code}")
        items = r.json().get("result") or []
        for ns in items:
            if ns.get("title") == CARD_KV_TITLE:
                return ns.get("id")
        if len(items) < 100:
            break
        page += 1
    return None


def upload_cards_kv(png_paths, spec, dry_run=False, log=print):
    """카드 PNG·그날 정보·날짜 목록을 비공개 Workers KV에 올린다(앱 카드 탭용)."""
    acct, token = os.environ.get("CF_ACCOUNT_ID", ""), os.environ.get("CF_API_TOKEN", "")
    if not (acct and token):
        log("[카드뉴스] 앱 보관함 설정 없음(CF_ACCOUNT_ID/CF_API_TOKEN) → 앱 업로드 생략")
        return False
    if not png_paths:
        return False
    day = build_day_record(spec, png_paths)
    if dry_run:
        log(f"[카드뉴스] (시험) 앱 보관함에 {len(png_paths)}장 올릴 예정: {day['date']}")
        return True
    import requests
    auth = {"Authorization": f"Bearer {token}"}
    try:
        ns = _kv_namespace_id(requests, acct, auth)
        if not ns:
            log("[카드뉴스] 앱 보관함(KV)이 아직 없음 → 'Deploy card worker'를 먼저 실행해 주세요. 업로드 생략")
            return False
        base = f"{CF_API}/accounts/{acct}/storage/kv/namespaces/{ns}/values"

        def put(key, data, ttl=None):
            params = {"expiration_ttl": ttl} if ttl else None
            r = requests.put(f"{base}/{urllib.parse.quote(key, safe='')}", headers={**auth, "Content-Type": "application/octet-stream"},
                             params=params, data=data, timeout=60)
            if r.status_code >= 300:
                raise RuntimeError(f"{key} 업로드 실패 HTTP {r.status_code}")

        for p in png_paths:
            with open(p, "rb") as f:
                put(f"cards/{day['date']}/{os.path.basename(p)}", f.read(), CARD_TTL_SECONDS)
        put(f"cards/{day['date']}/day.json", json.dumps(day, ensure_ascii=False).encode("utf-8"), CARD_TTL_SECONDS)
        index = {}
        r = requests.get(f"{base}/{urllib.parse.quote('cards/index.json', safe='')}", headers=auth, timeout=30)
        if r.status_code == 200:
            try:
                index = json.loads(r.content.decode("utf-8"))
            except ValueError:
                index = {}
        put("cards/index.json", json.dumps(merge_index(index, day), ensure_ascii=False).encode("utf-8"))
        log(f"[카드뉴스] 앱 보관함 업로드 완료: {day['date']} {len(png_paths)}장")
        return True
    except Exception as e:   # 앱 업로드 실패가 메일·브리핑을 막지 않도록
        log(f"[카드뉴스] 앱 보관함 업로드 실패: {type(e).__name__}: {e}")
        return False


upload_cards_r2 = upload_cards_kv   # 예전 이름


# -------------------------------------------------------------------------
# 한 번에 돌리기 (briefing_agent.main 에서 호출)
# -------------------------------------------------------------------------
def make_daily_cards(data, today, llm_call=None, resolver=None, out_dir=None, dry_run=False, send=True,
                     extra_items=None, log=print, retry_note="", recent_keys=None):
    """llm_call(prompt) -> str|None. None이면 표지(기사 제목)만 만든다."""
    try:
        if extra_items is None:
            extra_items = fetch_extra_sources(now=today)
        if recent_keys is None:
            recent_keys = load_recent_keys(today)
        cands = collect_candidates(data, extra_items, recent_keys=recent_keys, log=log)
        if not cands:
            log("[카드뉴스] 후보 기사 없음 → 생략")
            return None
        articles = []
        for i, it in enumerate(cands, 1):
            body = fetch_full_article(it.get("link"), resolver=resolver)
            if len(body) < len(it.get("summary") or ""):
                body = it.get("summary") or ""
            for other in it.get("also", []):     # 같은 사안을 다룬 다른 매체의 요약도 숫자 검증 근거로 붙임
                if other.get("summary"):
                    body += f"\n[{other.get('source', '')}] {other['summary']}"
            dt = _naive(it.get("datetime")) or today
            articles.append({"id": i, "title": it.get("title", ""), "source": it.get("source", ""),
                             "date": dt.strftime("%Y-%m-%d"), "date_dot": dt.strftime("%Y.%m.%d"),
                             "body": body, "link": it.get("link", ""), "tag": _short_tag(it.get("category_label", "뉴스"))})
        for a, it in zip(articles, cands):
            log(f"[카드뉴스] 후보 {a['id']:>2} 점수 {it.get('sales_score', 0):>3} · {'사이트' if it.get('from_site') else '업계지'} · "
                f"본문 {len(a['body']):>4}자 · {'/'.join(it.get('topics') or []) or '-'} · {a['source']} · {_shorten(a['title'], 36)}")
        log(f"[카드뉴스] 후보 {len(articles)}건, 본문 200자 이상 {sum(len(a['body']) >= 200 for a in articles)}건")
        has_body = [a for a in articles if len(a["body"]) >= 200]
        reason = ""
        llm = None
        if not llm_call:
            reason = "구글 AI 연결 없음"
        elif not has_body:
            reason = "기사 원문을 열지 못함(본문 200자 이상 기사 0건)"
            log("[카드뉴스] 본문을 연 기사가 없어 Gemini 호출 생략")
        else:
            llm = parse_llm_json(llm_call(build_prompt(articles, today)))
            if llm is None:
                # 긴 요청이 서버에서 시간 초과(504)되는 날이 있어, 본문 있는 기사만 줄여서 한 번 더
                small = has_body[:RETRY_ARTICLES]
                log(f"[카드뉴스] Gemini 응답을 못 읽음 → 기사 {len(small)}건·본문 {RETRY_BODY_CHARS}자로 줄여 다시 요청")
                llm = parse_llm_json(llm_call(build_prompt(small, today, body_chars=RETRY_BODY_CHARS)))
            if llm is None:
                reason = getattr(llm_call, "last_error", "") or "구글 AI 응답을 읽지 못함"
                log(f"[카드뉴스] Gemini 응답 최종 실패: {reason}")
        spec = build_spec(llm, articles, today, log=log)
        if not spec["cards"]:
            # 기사 카드가 0장이면 표지만 보내지 않고, 실패 이유와 후보 기사 링크를 메일 본문으로 보낸다
            reason = reason or "카드 문구가 원문 숫자 확인을 통과하지 못함"
            log(f"[카드뉴스] 기사 카드 0장 → 표지 생략, 실패 안내 메일: {reason}")
            if send:
                send_failure_mail(spec, articles, reason, retry_note=retry_note, dry_run=dry_run)
            return {"spec": spec, "pngs": [], "dir": None, "reason": reason}
        out_dir = out_dir or f"card_news_{today.strftime('%Y%m%d')}"
        os.makedirs(out_dir, exist_ok=True)
        pages = render_html_pages(spec)
        for name, doc in pages:
            with open(os.path.join(out_dir, f"{name}.html"), "w", encoding="utf-8") as f:
                f.write(doc)
        with open(os.path.join(out_dir, "spec.json"), "w", encoding="utf-8") as f:
            json.dump(spec, f, ensure_ascii=False, indent=2)
        pngs = screenshot_pages(pages, out_dir)
        log(f"[카드뉴스] 표지 1장 + 기사 카드 {len(spec['cards'])}장, PNG {len(pngs)}장 → {out_dir}")
        if send:
            send_cards_mail(pngs, spec, dry_run=dry_run)
            upload_cards_kv(pngs, spec, dry_run=dry_run, log=log)
        return {"spec": spec, "pngs": pngs, "dir": out_dir}
    except Exception as e:   # 카드뉴스 실패가 브리핑 전체를 막지 않도록
        log(f"[카드뉴스] 생성 실패: {type(e).__name__}: {e}")
        return None


if __name__ == "__main__":
    # 카드만 따로 만들어 보는 수동 실행: python card_news.py
    # (사이트·이력 파일은 건드리지 않음. 메일·노션 설정이 있으면 그대로 보냄)
    import briefing_agent as ba
    data = {}
    if os.environ.get("CARD_TEST_SITE", "1") != "0":
        # 운영과 비슷하게: 사이트의 질병·치료비·간병·제도 분야 기사를 먼저 모은다 (Gemini 안 씀)
        for cid in ("hospital_cost", "medtech", "new_medtech", "caregiving", "silson", "reform_insurance"):
            try:
                data[cid] = ba.fetch_category_news(cid, ba.CATEGORIES[cid], limit=5)
            except Exception as e:
                print(f"[카드뉴스] 사이트 분야 '{cid}' 수집 실패: {type(e).__name__}")
        print(f"[카드뉴스] 사이트 분야 기사 {sum(len(v) for v in data.values())}건 모음 · "
              + ", ".join(f"{k} {len(v)}" for k, v in data.items()))
        for it in data.get("new_medtech", []):
            print(f"[카드뉴스] 사이트 신의료기술 기사 · {it.get('source', '')} · {_shorten(it.get('title', ''), 50)}")
    if os.environ.get("CARD_APP_ONLY") == "1":
        # 앱 보관함에만 올리기(메일·노션 안 보냄): 'Deploy card worker'의 오늘 카드 올리기 단계
        r = make_daily_cards(data, datetime.now(), llm_call=ba._card_llm, resolver=ba.resolve_google_news_url, send=False)
        ok = bool(r and r.get("pngs")) and upload_cards_kv(r["pngs"], r["spec"])
        print(f"[카드뉴스] 앱 보관함 올리기: {'완료' if ok else '실패'} (PNG {len(r['pngs']) if r and r.get('pngs') else 0}장)")
        sys.exit(0 if ok else 1)
    r = ba.make_card_news(data, datetime.now(), first_run_today=True)
    print(f"[카드뉴스] 수동 실행 결과: PNG {len(r['pngs']) if r else 0}장")
