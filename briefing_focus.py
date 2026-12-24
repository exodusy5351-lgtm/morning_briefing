"""
아침열기 영업 방향 연동 · 주제 단위 반복 차단 · 오늘의 한 건

briefing_agent.py에서 불러 쓰는 보조 모듈. 네트워크·Gemini를 직접 부르지 않는다
(Gemini는 briefing_agent가 쿼터를 지키는 호출 함수를 llm 인자로 넘겨줄 때만 쓴다).

1) 영업 방향: sales_focus.json(Apps Script가 Gmail 아침열기에서 주제 이름만 뽑아 커밋)에서
   주력 상품·담보 주제를 뽑아, 검색 쿼리 추가와 기사 점수 가산에 쓴다.
   입력 경로를 바꾸려면 FOCUS_SOURCES에 함수 하나만 추가하면 된다.
2) 주제 반복 차단: 최근 14일 게재 기사·영상 제목에서 고유 단어를 뽑아,
   다른 매체가 쓴 같은 이야기(고유 단어 2개 이상 겹침)를 거른다.
3) 오늘의 한 건: 최종 선정 기사 중 영업 방향과 맞는 1~2건을 골라
   고객 문자 예시와 아침열기 초안(★ 헤더, ①~④)을 만든다.
   사이트는 RC도 보므로 화면에는 고객 문자 예시만 싣고, 아침열기 초안은 영업단장 메일로만 보낸다.
4) 준법 점검: 고객 문자 예시에 상품명·보장 금액·보험료·타사 비교·단정 표현이 있으면
   안전한 기본 문구로 바꾼다. 기준은 data/compliance_rules.json.
5) 약한 기사 감점: 병원 수상·해외 인허가 같은 기사 감점, 최소 점수 미달 탈락. 기준은 data/quality_rules.json.
"""
import json
import os
import re
from datetime import datetime, timedelta, date
from html import escape as _esc

# =========================================================================
# 1. 아침열기 영업 방향
# =========================================================================
FOCUS_MAX_AGE_DAYS = 3   # 금요일 아침열기가 월요일 새벽 실행까지 쓰이도록 (그보다 오래되면 무시)
CORE_MAX_TOPICS = 5          # 주력 담보(고정) 주제 수 — 아침열기 영업방향 주제(3개)와 따로
FOCUS_MAX_TOPICS = 3         # 검색 쿼리를 추가할 주제 수 (RSS 요청 수 = 주제 수)
FOCUS_TITLE_BONUS = 5        # 제목에 영업 방향 키워드가 있으면 가산
FOCUS_BODY_BONUS = 3         # 본문에만 있으면 가산

_NEWS_EXCLUDES = "-MOU -협약 -주가 -인사 -동정 -실적 -개원 -봉사 -지사 -지부"

# 주제 사전: data/focus_dictionary.json (Apps Script도 같은 파일을 읽어 주제 이름을 맞춘다)
# triggers: 아침열기에서 이 단어가 보이면 해당 주제 / keywords: 기사에서 찾을 단어
# query: 구글 뉴스 추가 검색어 / pitch: 고객 문자·아침열기 초안에 넣을 한 줄
FOCUS_DICTIONARY_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "focus_dictionary.json")


def load_focus_dictionary(path=FOCUS_DICTIONARY_FILE):
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)["topics"]
    except Exception as e:
        print(f"[영업방향] 주제 사전({path}) 읽기 실패: {e}")
        return []


FOCUS_DICTIONARY = load_focus_dictionary()

_DATE_PATTERNS = [
    re.compile(r"(20\d{2})[.\-/년 ]\s*(\d{1,2})[.\-/월 ]\s*(\d{1,2})"),
    re.compile(r"(?<!\d)(\d{1,2})\s*[/월.]\s*(\d{1,2})\s*일?(?!\d)"),
]


# 공개 리포라 아침열기 원문(진척률·시상·이름 등)은 절대 커밋하지 않는다.
# 리포에는 Apps Script가 사전 매칭으로 뽑은 주제 이름·날짜만 담긴 sales_focus.json이 올라온다.
FOCUS_JSON_FILE = "sales_focus.json"          # {"date": "2026-12-12", "topics": ["간병인지원일당·간병", ...]}
FOCUS_LOCAL_TEXT_FILE = "sales_focus.local.md"  # 로컬 테스트용 원문 (.gitignore 대상)


def _focus_from_json(path=FOCUS_JSON_FILE):
    if not os.path.exists(path):
        return None
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def _focus_from_env():
    return os.environ.get("SALES_FOCUS_TEXT") or None


def _focus_from_local_text(path=FOCUS_LOCAL_TEXT_FILE):
    if not os.path.exists(path):
        return None
    with open(path, "r", encoding="utf-8") as f:
        return f.read()


# 입력 경로를 바꾸려면 여기에 (이름, 함수) 하나만 추가 — 앞에서부터 처음 내용이 있는 것을 쓴다.
# 함수가 dict를 주면 주제 목록, str을 주면 아침열기 원문으로 보고 사전 매칭한다.
FOCUS_SOURCES = [("환경변수 SALES_FOCUS_TEXT", _focus_from_env),
                 (FOCUS_LOCAL_TEXT_FILE, _focus_from_local_text),
                 (FOCUS_JSON_FILE, _focus_from_json)]


def _strip_template(text):
    """주석(<!-- -->)과 '#'으로 시작하는 안내 줄은 버리고 실제 아침열기 본문만 남긴다."""
    text = re.sub(r"<!--.*?-->", "", text, flags=re.S)
    lines = [ln for ln in text.splitlines() if not ln.lstrip().startswith("#")]
    return "\n".join(lines).strip()


def _parse_date(text, today):
    for i, pat in enumerate(_DATE_PATTERNS):
        m = pat.search(text[:300])  # 날짜는 보통 글 첫머리에 있다
        if not m:
            continue
        try:
            if i == 0:
                return date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
            d = date(today.year, int(m.group(1)), int(m.group(2)))
            return d if d <= today else date(today.year - 1, d.month, d.day)  # 1월에 12월 글을 읽는 경우
        except ValueError:
            continue
    return None


def _headings(text):
    """★ 헤더와 ①~④ / 1. 형식의 소제목 줄"""
    out = []
    for ln in text.splitlines():
        s = ln.strip()
        if not s:
            continue
        if s[0] in "★☆■▶◆●①②③④⑤⑥⑦⑧⑨" or re.match(r"^\d{1,2}[.)]\s", s):
            out.append(re.sub(r"^[★☆■▶◆●\s]+", "", s)[:60])
    return out[:8]


def parse_sales_focus(text, today=None, source=""):
    """아침열기 글 -> {"topics": [...], "headings": [...], "date": date|None, "stale": bool, "text": 본문}
    Gemini 없이 사전(FOCUS_DICTIONARY)으로 주제를 뽑는다. 소제목에 나온 주제는 가중치 2배."""
    today = today or datetime.now().date()
    body = _strip_template(text or "")
    if len(body) < 10:
        return None
    low = body.lower()
    heads = _headings(body)
    head_low = " ".join(heads).lower()
    scored = []
    for order, entry in enumerate(FOCUS_DICTIONARY):
        cnt = sum(low.count(t.lower()) for t in entry["triggers"])
        if not cnt:
            continue
        cnt += sum(head_low.count(t.lower()) for t in entry["triggers"])  # 소제목 등장은 한 번 더 셈
        first = min(low.find(t.lower()) for t in entry["triggers"] if t.lower() in low)
        scored.append((-cnt, first, order, entry))
    scored.sort(key=lambda x: x[:3])
    topics = [dict(e) for *_, e in scored[:FOCUS_MAX_TOPICS]]
    written = _parse_date(body, today)
    stale = bool(written and (today - written).days > FOCUS_MAX_AGE_DAYS)
    return {"topics": topics, "headings": heads, "date": written, "stale": stale,
            "text": body, "source": source}


def focus_from_topic_list(spec, today=None, source="", max_topics=None):
    """{"date": "YYYY-MM-DD", "topics": [주제 이름...], "keywords": [추가 단어...]} -> focus
    사전에 없는 이름도 받아서 그 이름 자체를 검색어·키워드로 쓴다."""
    today = today or datetime.now().date()
    by_name = {e["name"]: e for e in FOCUS_DICTIONARY}
    topics = []
    for name in (spec.get("topics") or [])[:max_topics or FOCUS_MAX_TOPICS]:
        if name in by_name:
            topics.append(dict(by_name[name]))
        elif isinstance(name, str) and 2 <= len(name) <= 20:
            topics.append({"name": name, "triggers": [name], "keywords": [name],
                           "query": f'"{name}" ("보험" OR "치료비" OR "환자" OR "부담")', "pitch": _DEFAULT_PITCH})
    extra = [k for k in (spec.get("keywords") or []) if isinstance(k, str) and 2 <= len(k) <= 20][:10]
    if extra and topics:
        topics[0]["keywords"] = list(topics[0]["keywords"]) + extra
    if not topics:
        return None
    written = None
    try:
        written = datetime.strptime(str(spec.get("date", "")), "%Y-%m-%d").date()
    except ValueError:
        pass
    stale = bool(written and (today - written).days > FOCUS_MAX_AGE_DAYS)
    text = "영업 방향 주제: " + ", ".join(t["name"] for t in topics)
    return {"topics": topics, "headings": [], "date": written, "stale": stale, "text": text, "source": source}


FOCUS_RECENT_DAYS = 7   # 최근 며칠 아침열기에서 강조한 주제를 함께 본다 (주말 포함 약 5영업일)


def merge_recent_focus(spec, today=None, days=FOCUS_RECENT_DAYS):
    """sales_focus.json의 오늘 주제 + recent(최근 며칠 기록)를 합쳐 주제 순서를 정한다.
    여러 날 나온 주제 > 최근에 나온 주제 > 그날 순서. 가장 최근 날짜가 days보다 오래되면 None."""
    today = today or datetime.now().date()
    days_list = []
    for e in [spec] + list(spec.get("recent") or []):
        try:
            d = datetime.strptime(str(e.get("date", "")), "%Y-%m-%d").date()
        except (ValueError, AttributeError):
            continue
        if 0 <= (today - d).days <= days:
            days_list.append((d, [n for n in (e.get("topics") or []) if isinstance(n, str)]))
    if not days_list:
        return None
    seen_days = {}
    for d, names in sorted(set((d, tuple(n)) for d, n in days_list), reverse=True):
        for pos, n in enumerate(names):
            cnt, last, first_pos = seen_days.get(n, (0, d, pos))
            seen_days[n] = (cnt + 1, max(last, d), min(first_pos, pos))
    ranked = sorted(seen_days, key=lambda n: (-seen_days[n][0], -seen_days[n][1].toordinal(), seen_days[n][2]))
    latest = max(d for d, _ in days_list)
    return {"date": latest.strftime("%Y-%m-%d"), "topics": ranked, "keywords": spec.get("keywords") or []}


def load_sales_focus(today=None):
    for name, fn in FOCUS_SOURCES:
        try:
            raw = fn()
        except Exception as e:
            print(f"[영업방향] {name} 읽기 실패(건너뜀): {e}")
            continue
        if not raw:
            continue
        if isinstance(raw, dict):
            merged = merge_recent_focus(raw, today=today)
            if not merged:
                print(f"[영업방향] {name}의 최근 {FOCUS_RECENT_DAYS}일 기록이 없어 적용하지 않음")
                return None
            focus = focus_from_topic_list(merged, today=today, source=name + " (최근 아침열기 합산)")
        else:
            focus = parse_sales_focus(raw, today=today, source=name)
        if not focus or not focus["topics"]:
            continue
        if focus["stale"]:
            print(f"[영업방향] {name}의 날짜({focus['date']})가 {FOCUS_MAX_AGE_DAYS}일보다 오래돼 적용하지 않음")
            return None
        names = ", ".join(t["name"] for t in focus["topics"])
        print(f"[영업방향] {name} 읽음 ({focus['date'] or '날짜 미기재'}) -> 주제: {names}")
        return focus
    print("[영업방향] 아침열기 입력 없음 -> 기존 테마만으로 수집")
    return None


def focus_queries(focus):
    """compile_briefing_data의 수집 대상에 붙일 (cat_id, info) 목록"""
    if not focus:
        return []
    out = []
    for i, t in enumerate(focus["topics"], 1):
        out.append((f"sales_focus_{i}", {
            "label": f"영업방향 근거({t['name']})",
            "query": f"{t['query']} {_NEWS_EXCLUDES}",
            "badge_color": "#0EA5E9", "badge_bg": "rgba(14, 165, 233, 0.12)",
        }))
    return out


def focus_generic_words(focus):
    """영업 방향 키워드는 매일 나오는 게 정상이므로 '같은 이야기' 판별에서 빼야 한다."""
    if not focus:
        return set()
    words = set()
    for t in focus["topics"]:
        words.update(k.lower() for k in t["keywords"])
    return words


def tag_focus(item, focus):
    """기사에 영업 방향 적중 주제를 붙이고 가산점을 반환 (sales_score에 더한다)"""
    item["focus_hits"] = []
    if not focus:
        return 0
    title = item.get("title", "").lower()
    body = (item.get("summary", "") or "").lower()
    bonus = 0
    for t in focus["topics"]:
        kws = [k.lower() for k in t["keywords"]]
        if any(k in title for k in kws):
            item["focus_hits"].append(t["name"])
            bonus = max(bonus, FOCUS_TITLE_BONUS)
        elif any(k in body for k in kws):
            item["focus_hits"].append(t["name"])
            bonus = max(bonus, FOCUS_BODY_BONUS)
    item["focus_in_title"] = bonus == FOCUS_TITLE_BONUS
    return bonus


# -------------------------------------------------------------------------
# 1-2. 주력 담보 (아침열기가 없는 날에도 늘 가중) — 설정: data/core_coverages.json
# -------------------------------------------------------------------------
CORE_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "core_coverages.json")


def _active_core_names(topics, today):
    """topics: 이름 또는 {"name", "from": "YYYY-MM-DD"} — from 날짜 전이면 아직 빼 둔다"""
    out = []
    for t in topics or []:
        if isinstance(t, str):
            out.append(t)
        elif isinstance(t, dict) and t.get("name"):
            try:
                start = datetime.strptime(str(t.get("from") or "1900-01-01"), "%Y-%m-%d").date()
            except ValueError:
                start = datetime(1900, 1, 1).date()
            if today >= start:
                out.append(t["name"])
    return out


def load_core_coverages(path=CORE_FILE, today=None):
    """{"topics": [사전 주제 dict...], "title_bonus", "body_bonus", "show_first"} — 파일이 없거나 비면 None"""
    today = today or datetime.now().date()
    try:
        with open(path, "r", encoding="utf-8") as f:
            cfg = json.load(f)
    except Exception as e:
        print(f"[주력담보] 설정({path}) 읽기 실패 → 주력 담보 가중 없이 진행: {e}")
        return None
    spec = focus_from_topic_list({"topics": _active_core_names(cfg.get("topics"), today)}, max_topics=CORE_MAX_TOPICS)
    if not spec:
        return None
    return {"topics": spec["topics"], "title_bonus": int(cfg.get("title_bonus", 8)),
            "body_bonus": int(cfg.get("body_bonus", 4)), "show_first": bool(cfg.get("show_first", True))}


def load_lead(path=CORE_FILE):
    """지금 1번 영업방향(data/core_coverages.json의 lead) → {"name", "label", "keywords", "need_any"} 또는 None"""
    try:
        with open(path, "r", encoding="utf-8") as f:
            lead = (json.load(f) or {}).get("lead")
    except Exception:
        return None
    if not isinstance(lead, dict) or not lead.get("keywords"):
        return None
    return {"name": lead.get("name", ""), "label": lead.get("label") or lead.get("name", ""),
            "keywords": [k.lower() for k in lead["keywords"]], "need_any": [k.lower() for k in lead.get("need_any") or []]}


def tag_lead(item, lead):
    """기사가 1번 영업방향에 맞으면 item["lead_hit"]=1(제목)·2(본문만)… 아니면 0. 감점 기사는 늘 0."""
    item["lead_hit"] = 0
    if not lead or item.get("weak"):
        return 0
    title = (item.get("title", "") or "").lower()
    body = (item.get("summary", "") or "").lower()
    for text, level in ((title, 2), (title + " " + body, 1)):
        if any(k in text for k in lead["keywords"]) and (not lead["need_any"] or any(k in text for k in lead["need_any"])):
            item["lead_hit"] = level
            return level
    return 0


def core_queries(core, focus=None):
    """주력 담보 추가 검색(아침열기 영업 방향이 같은 주제를 이미 찾으면 빼서 RSS 요청이 겹치지 않게)"""
    if not core:
        return []
    taken = {t["name"] for t in (focus or {}).get("topics", [])} if focus else set()
    out = []
    for i, t in enumerate(core["topics"], 1):
        if t["name"] in taken:
            continue
        out.append((f"core_{i}", {
            "label": f"주력 담보({t['name']})",
            "query": f"{t['query']} {_NEWS_EXCLUDES}",
            "badge_color": "#B45309", "badge_bg": "rgba(245, 158, 11, 0.14)",
        }))
    return out


def tag_core(item, core):
    """기사에 주력 담보 적중을 붙이고 가산점을 반환 (sales_score에 더한다)"""
    item["core_hits"] = []
    if not core:
        return 0
    title = item.get("title", "").lower()
    body = (item.get("summary", "") or "").lower()
    bonus = 0
    for t in core["topics"]:
        kws = [k.lower() for k in t["keywords"]]
        if any(k in title for k in kws):
            item["core_hits"].append(t["name"])
            bonus = max(bonus, core["title_bonus"])
        elif any(k in body for k in kws):
            item["core_hits"].append(t["name"])
            bonus = max(bonus, core["body_bonus"])
    item["core_first"] = bool(item["core_hits"]) and core["show_first"]
    return bonus


# =========================================================================
# 2. 주제 단위 반복 차단
# =========================================================================
TOPIC_WINDOW_DAYS = 14
TOPIC_MIN_SHARED = 2   # 고유 단어가 이만큼 겹치면 같은 이야기로 본다

# 어느 기사에나 나오는 단어 — 이것만 겹쳐서는 같은 이야기라고 할 수 없다
TOPIC_GENERIC = {
    "보험", "보험료", "보험금", "보험사", "보험업계", "보장", "실손", "실손보험", "실비", "환자", "환자들", "치료", "치료비",
    "병원", "병원비", "의료", "의료비", "진료", "진료비", "비용", "급여", "비급여", "건강보험", "건보", "정부", "금감원",
    "금융당국", "금융감독원", "당국", "부담", "본인부담", "증가", "급증", "확대", "추진", "개선", "강화", "논의", "검토",
    "도입", "시행", "내년", "올해", "최대", "최소", "이상", "이하", "국내", "시대", "문제", "사각지대", "제도", "정책",
    "기준", "차이", "가능", "필요", "대상", "지원", "신약", "수술", "수술비", "간병", "간병비", "항암", "가입", "고객",
    "소비자", "시장", "업계", "관련", "위한", "대한", "통해", "이유", "방법", "단독", "기획", "뉴스", "속보", "결국",
    "이제", "다시", "이번", "어떻게", "무엇", "지금", "명의", "현장에서", "영상", "생보사", "손보사", "보험추천",
    "총정리", "하나로", "반드시", "무조건", "필수", "완벽", "주의", "알아야", "모르면", "손해", "추천", "정리", "방송",
    "인터뷰", "기자", "칼럼", "사설", "전망", "분석", "발표", "공개", "확인", "조사", "결과", "사례", "실태", "현실",
    "질환", "질병", "중증", "적용", "개정", "변경", "전환", "인상", "인하", "확정", "예정", "시작", "효과", "치료제",
    "가족", "노후", "보호자", "의사", "의료계", "약값", "약가", "건강", "위험", "사망", "생존", "생존율", "검사",
    "진단", "진단비", "특약", "담보", "상품", "신상품", "출시", "설계사", "보험설계사", "유튜브", "사람", "우리",
    "이것", "그냥", "진짜", "정말", "바로", "모두", "모든", "대부분", "새로운", "최신", "올바른", "제대로",
    # 12/12 과거 30일 이력 점검에서 서로 다른 기사를 같은 이야기로 묶던 단어
    "재발", "조기", "전략", "논란", "관리", "면역", "병용", "감소", "수상", "교수", "연구", "임상", "반발",
    "간병인", "요양", "장기", "체계", "혈액", "대학", "치료법", "기술", "개발", "성과", "선택지", "희망",
}
_ENDINGS = sorted(["으로부터", "에서는", "이라도", "까지", "부터", "에서", "으로", "에게", "에는", "에도", "인데", "처럼",
                   "보다", "마저", "조차", "라도", "이나", "에선", "의", "은", "는", "이", "가", "을", "를", "도", "만",
                   "에", "와", "과", "로"], key=len, reverse=True)


# 같은 말을 붙여 쓴 꼬리 (희귀질환=희귀, 본인부담률=본인부담)
_SUFFIXES = ("질환", "률", "율")


def _norm_word(w):
    for e in _ENDINGS:
        if w.endswith(e) and len(w) - len(e) >= 2:
            w = w[:-len(e)]
            break
    for e in _SUFFIXES:
        if w.endswith(e) and len(w) - len(e) >= 2:
            return w[:-len(e)]
    return w


def topic_tokens(title, extra_generic=()):
    """제목의 고유 단어 집합 (대괄호 꼬리표·숫자·일반어·서술어 제외, 조사 제거)"""
    t = re.sub(r"\[[^\]]*\]|【[^】]*】|<[^>]*>", " ", title or "")
    t = re.split(r"\s[-|]\s", t)[0]  # " - 언론사" 꼬리 제거
    toks = set()
    for w in re.findall(r"[가-힣A-Za-z0-9]+", t):
        if re.search(r"\d", w):
            continue
        w = _norm_word(w.lower())
        if len(w) < 2 or w.endswith("다") or w in TOPIC_GENERIC or w in extra_generic:
            continue
        toks.add(w)
    return toks


def _tok_match(a, b):
    # 앞부분 일치는 짧은 쪽이 3자 이상일 때만 (2자는 "장기"→"장기요양"처럼 엉뚱하게 붙음)
    return a == b or (min(len(a), len(b)) >= 3 and (a.startswith(b) or b.startswith(a)))


def shared_tokens(t1, t2):
    return {a for a in t1 if any(_tok_match(a, b) for b in t2)}


def load_topic_history(keyword_history_file, recent_urls_file, today=None, days=TOPIC_WINDOW_DAYS):
    """최근 days일(오늘 제외) 게재 제목 -> [(날짜, 제목)]
    - keyword_history.json: 날짜별 게재 뉴스 제목 (60일 보관, 리포에 커밋됨)
    - recent_published_urls.json: URL별 날짜·제목 (유튜브 포함)
    오늘 날짜는 빼야 같은 날 재실행 때 오늘 기사가 스스로를 막지 않는다."""
    today = today or datetime.now().date()
    since = today - timedelta(days=days)
    rows = []
    try:
        with open(keyword_history_file, "r", encoding="utf-8") as f:
            for d, titles in json.load(f).items():
                dd = datetime.strptime(d, "%Y-%m-%d").date()
                if since <= dd < today:
                    rows += [(d, t) for t in titles]
    except Exception:
        pass
    try:
        with open(recent_urls_file, "r", encoding="utf-8") as f:
            for _u, v in json.load(f).items():
                if not isinstance(v, dict) or not v.get("title"):
                    continue
                dd = datetime.strptime(v.get("date", ""), "%Y-%m-%d").date()
                if since <= dd < today:
                    rows.append((v["date"], v["title"]))
    except Exception:
        pass
    seen, out = set(), []
    for d, t in rows:
        if t not in seen:
            seen.add(t)
            out.append((d, t))
    return out


def find_repeat(title, history, extra_generic=()):
    """최근에 다룬 같은 이야기가 있으면 (날짜, 예전 제목, 겹친 단어) 반환, 없으면 None"""
    mine = topic_tokens(title, extra_generic)
    if len(mine) < TOPIC_MIN_SHARED:
        return None
    for d, old in history:
        shared = shared_tokens(mine, topic_tokens(old, extra_generic))
        if len(shared) >= TOPIC_MIN_SHARED:
            return d, old, sorted(shared)
    return None


# =========================================================================
# 3. 오늘의 한 건
# =========================================================================
PICK_SKIP = ("youtube", "assembly_petition", "motivation")

_THEME_PITCH = {
    "간병·돌봄 대란": "간병은 기간이 길어질수록 비용이 쌓이는 부분이라, 지금 보장으로 어디까지 되는지 미리 확인해 두시면 좋아요.",
    "질병·치료비 리얼리티": "치료 방법에 따라 본인 부담이 크게 달라질 수 있어서, 지금 보장으로 어디까지 되는지 확인해 두시면 좋아요.",
    "제도·정책 이슈": "제도가 바뀌면 기존 보장에서 달라지는 부분이 생길 수 있어서, 한번 점검해 드리고 싶어요.",
    "금감원 공식": "금감원이 직접 발표한 내용이라, 고객님 계약에 해당되는 부분이 있는지 확인해 드리고 싶어요.",
    "상품·시장 동향": "보험 조건이 바뀌는 경우가 있어서, 지금 가지고 계신 보장이 어떤 조건인지 한번 확인해 보시면 좋아요.",
}
_DEFAULT_PITCH = "비슷한 상황이 생기면 지금 보장으로 어디까지 되는지, 한번 같이 확인해 보시면 좋아요."


def _pick_rank(it):
    return (0 if compliance_hits(it.get("title", "")) else 1,   # 고객 문자에 제목을 그대로 못 쓰는 기사는 뒤로
            1 if it.get("focus_in_title") else 0,
            1 if it.get("focus_hits") else 0,
            it.get("sales_score", 0) + (2 if it.get("category_id") == "fss_official" else 0))


def select_today_picks(all_data, focus=None, n=2):
    """최종 선정된 카드 중 영업 방향과 맞는 기사 우선으로 1~2건. 두 번째는 첫 번째와 다른 이야기일 때만."""
    cands = [it for cid, items in all_data.items() if cid not in PICK_SKIP
             for it in items if isinstance(it, dict) and not it.get("is_promo") and it.get("title")]
    for it in cands:
        if "focus_hits" not in it:
            tag_focus(it, focus)
    cands.sort(key=_pick_rank, reverse=True)
    picks = []
    for it in cands:
        if len(picks) >= n:
            break
        if picks:
            first = picks[0]
            if shared_tokens(topic_tokens(it["title"]), topic_tokens(first["title"])):
                continue
            # 두 번째는 영업 방향 적중이거나 점수가 충분할 때만 (억지로 채우지 않음)
            if not it.get("focus_hits") and it.get("sales_score", 0) < 3:
                continue
        picks.append(it)
    return picks


def key_fact(it, limit=110):
    """기사 요약(og:description)에서 첫 문장을 사실 한 줄로. 없으면 빈 문자열."""
    s = (it.get("summary") or "").strip()
    s = re.sub(r"^\s*[\[(【][^\])】]{0,30}[\])】]\s*", "", s)           # [서울=뉴시스] 같은 머리
    s = re.sub(r"^[가-힣]{2,4}\s?(기자|특파원)\s*=?\s*", "", s)
    s = re.sub(r"\s+", " ", s)
    if len(s) < 20 or s.startswith("본 기사는"):
        return ""
    m = re.search(r"^(.+?(?:다|요)\.)\s", s + " ")
    sent = m.group(1) if m else s
    return sent if len(sent) <= limit else sent[:limit].rstrip() + "…"


def _pitch_for(it, focus):
    if focus and it.get("focus_hits"):
        for t in focus["topics"]:
            if t["name"] == it["focus_hits"][0]:
                return t["pitch"]
    return _THEME_PITCH.get(it.get("category_label", ""), _DEFAULT_PITCH)


_SMS_HEAD = "고객님, 안녕하세요. ○○○ 설계사입니다."
_SMS_TAIL = "편하실 때 5분만 통화 주시면 같이 확인해 드릴게요."


def _sms(title=None, fact=None, pitch=_DEFAULT_PITCH):
    lines = [_SMS_HEAD]
    if title:
        lines += ["오늘 아침 이런 기사가 나와 먼저 전해 드려요.", "", f"“{title}”"]
        if fact:
            lines.append(fact)
    else:
        lines.append("오늘 아침 건강·의료비와 관련된 기사가 나와 먼저 전해 드려요.")
    lines += ["", pitch, _SMS_TAIL]
    return "\n".join(lines)


def fallback_sms(it, focus, rules=None):
    """기사 공유 + 상담 제안 톤의 템플릿 문자. 준법 기준에 걸리는 부분(사실 한 줄 → 제목 → 문구)을 차례로 빼서
    걸리는 게 없는 첫 버전을 쓴다. 마지막 버전(제목·사실 없이 기본 문구)은 항상 통과하도록 기준을 관리한다."""
    fact, pitch = key_fact(it), _pitch_for(it, focus)
    for cand in (_sms(it["title"], fact, pitch), _sms(it["title"], None, pitch), _sms(None, None, pitch), _sms()):
        if not compliance_hits(cand, rules):
            return cand
    return _sms()


def guard_sms(text, it, focus, rules=None):
    """문자 예시 준법 점검. 걸리면 (템플릿 문자, 걸린 목록), 아니면 (원문, [])."""
    hits = compliance_hits(text, rules)
    if not hits:
        return text, []
    return fallback_sms(it, focus, rules), hits


def fallback_morning_draft(picks, focus, today):
    head_topic = (focus["topics"][0]["name"] if focus and focus["topics"] else picks[0].get("category_label", "오늘의 이슈"))
    out = [f"★ {today.month}/{today.day} 아침열기 | {head_topic}", "", "① 오늘의 뉴스"]
    for it in picks:
        out.append(f"· {it['title']}")
        fact = key_fact(it, limit=80)
        if fact:
            out.append(f"  → {fact}")
    out += ["", "② 왜 지금인가", _pitch_for(picks[0], focus).replace("확인해 두시면 좋아요.", "지금이 점검 타이밍입니다.")
            .replace("확인해 보시면 좋아요.", "지금이 점검 타이밍입니다."), "",
            "③ 고객에게 이렇게 꺼내 보세요",
            f"“오늘 이런 기사가 나왔는데요, {picks[0]['title'][:30]}… 고객님 보장으로는 어디까지 되는지 같이 볼까요?”", "",
            "④ 오늘의 실천",
            "기사 문자 3분께 보내기",
            "답장 주신 분은 오늘 안에 보장 점검 통화 잡기"]
    return "\n".join(out)


def _llm_prompt(picks, focus, today):
    arts = []
    for i, it in enumerate(picks, 1):
        arts.append(f"[기사{i}] 제목: {it['title']}\n출처: {it.get('source', '')}\n요약: {(it.get('summary') or '')[:500]}")
    focus_txt = (focus["text"][:1500] if focus else "(입력 없음)")
    return f"""
당신은 삼성화재 영업단장의 아침열기 작성을 돕는 에디터입니다. 아래 기사와 영업단장이 최근에 쓴 아침열기를 바탕으로 두 가지를 쓰십시오.

[최근 아침열기(영업 방향)]
{focus_txt}

[오늘의 기사]
{chr(10).join(arts)}

[작성 1: 고객 문자] 기사마다 하나씩. 설계사가 고객에게 보내는 4~6줄 문자.
- 첫 줄 "고객님, 안녕하세요. ○○○ 설계사입니다."
- 내용은 '기사 공유 + 보장 점검 상담 제안' 두 가지뿐. 설계사가 심의 없이 보내는 문자라 아래를 지킬 것
- 기사 제목이나 기사 속 사실 1개를 그대로 인용 (기사에 없는 수치·사실을 만들지 말 것)
- 쓰지 말 것: 보험사·상품·특약 이름, 보장 금액·보험금 액수, 보험료, 타사 비교·갈아타기·해지 권유,
  단정·과장(무조건, 100%, 확정, 최고, 보장됩니다, 절판, 마지막 기회), 수익·원금 보장, 가입 권유

[작성 2: 아침열기 초안] 기사 전체를 묶어 1개.
- 첫 줄은 "★ "로 시작하는 헤더
- ① ② ③ ④ 번호 소제목 4개, 각 소제목 아래 1~3줄
- 한 줄은 짧게(25자 안팎), 줄바꿈으로 호흡
- 최근 아침열기의 영업 방향과 기사를 연결하고, ④는 오늘의 실천 행동

[출력 JSON]
{{"sms": ["기사1 문자", "기사2 문자"], "morning_draft": "아침열기 초안"}}
"""


def build_pick_copy(picks, focus=None, llm=None, today=None):
    """picks -> {"picks": [{item, sms}], "morning_draft": str, "engine": "gemini"|"template"}
    llm(prompt)->str 은 쿼터를 지키는 호출 함수(실패 시 None/예외). 결과 형식이 틀리면 템플릿으로 대체."""
    today = today or datetime.now().date()
    if not picks:
        return None
    result = {"picks": [{"item": it, "sms": fallback_sms(it, focus)} for it in picks],
              "morning_draft": fallback_morning_draft(picks, focus, today), "engine": "template"}
    if llm:
        try:
            raw = llm(_llm_prompt(picks, focus, today))
            data = json.loads(raw) if raw else None
        except Exception as e:
            print(f"[오늘의 한 건] Gemini 생성 실패 -> 템플릿 사용: {str(e)[:60]}")
            data = None
        if isinstance(data, dict):
            sms = data.get("sms") or []
            draft = (data.get("morning_draft") or "").strip()
            if isinstance(sms, list) and len(sms) >= len(picks) and all(isinstance(s, str) and len(s) > 20 for s in sms[:len(picks)]):
                for p, s in zip(result["picks"], sms):
                    p["sms"] = s.strip()
                result["engine"] = "gemini"
            if draft.startswith("★") and all(c in draft for c in "①②③④"):
                result["morning_draft"] = draft
                result["engine"] = "gemini"
    # RC가 그대로 복사해 보낼 수 있으니, Gemini 문구든 템플릿이든 마지막에 한 번 더 준법 점검
    for i, p in enumerate(result["picks"], 1):
        p["sms"], hits = guard_sms(p["sms"], p["item"], focus)
        if hits:
            print(f"[준법 점검] 고객 문자 {i} 교체 -> 기본 문구: " + ", ".join(f"{g}({w})" for g, w in hits[:3]))
    return result


_PICK_CSS = """
<style>
.tp-wrap{background:var(--bg-card);border:1px solid var(--border-color);border-left:5px solid #0ea5e9;border-radius:16px;padding:1.2rem;margin-bottom:2rem;box-shadow:var(--shadow-sm)}
.tp-head{display:flex;flex-wrap:wrap;align-items:center;gap:8px;margin-bottom:10px}
.tp-title{font-size:1.05rem;font-weight:800;color:var(--text-main)}
.tp-focus{font-size:.78rem;color:var(--text-sub)}
.tp-chip{display:inline-block;font-size:.72rem;font-weight:700;color:#0284c7;background:rgba(14,165,233,.12);border-radius:999px;padding:2px 9px;margin:2px 4px 2px 0}
.tp-item{border-top:1px solid var(--border-color);padding-top:12px;margin-top:12px}
.tp-item a{color:var(--text-main);font-weight:800;text-decoration:none;line-height:1.5}
.tp-item a:hover{text-decoration:underline}
.tp-meta{font-size:.75rem;color:var(--text-muted);margin:4px 0 6px}
.tp-fact{font-size:.88rem;color:var(--text-sub);line-height:1.55;margin-bottom:8px}
.tp-box{position:relative;background:rgba(14,165,233,.06);border-radius:10px;padding:10px 12px;margin-top:8px}
.tp-box h4{font-size:.78rem;font-weight:800;color:#0284c7;margin:0 0 6px}
.tp-box pre{white-space:pre-wrap;word-break:keep-all;font-family:inherit;font-size:.86rem;line-height:1.6;color:var(--text-main);margin:0}
.tp-copy{position:absolute;top:8px;right:8px;border:1px solid #0ea5e9;background:var(--bg-card);color:#0284c7;font-weight:700;font-size:.75rem;border-radius:8px;padding:3px 10px;cursor:pointer}
.tp-copy.done{background:#0ea5e9;color:#fff}
.tp-note{font-size:.72rem;color:var(--text-muted);margin:-2px 70px 6px 0;line-height:1.4}
</style>
<script>
function tpCopy(id, btn){
  var t = document.getElementById(id).innerText;
  var ok = function(){ btn.classList.add('done'); btn.innerText='복사됨'; setTimeout(function(){btn.classList.remove('done'); btn.innerText='복사';},1800); };
  if (navigator.clipboard && window.isSecureContext) { navigator.clipboard.writeText(t).then(ok, function(){ tpCopyOld(t); ok(); }); }
  else { tpCopyOld(t); ok(); }
}
function tpCopyOld(t){ var a=document.createElement('textarea'); a.value=t; document.body.appendChild(a); a.select(); try{document.execCommand('copy');}catch(e){} document.body.removeChild(a); }
</script>
"""


def build_today_pick_html(result, focus=None):
    if not result:
        return ""
    focus_html = ""
    if focus and focus.get("topics"):
        when = f"{focus['date'].month}/{focus['date'].day} 아침열기 기준" if focus.get("date") else "최근 아침열기 기준"
        chips = "".join(f"<span class='tp-chip'>{_esc(t['name'])}</span>" for t in focus["topics"])
        focus_html = f"<div class='tp-focus'>영업 방향({_esc(when)}) {chips}</div>"
    notice = (COMPLIANCE_RULES or {}).get("notice", "")
    parts = [_PICK_CSS, "<section class='tp-wrap' id='today-pick'>",
             f"<div class='tp-head'><span class='tp-title'>🎯 오늘의 한 건</span>{focus_html}</div>"]
    for i, p in enumerate(result["picks"], 1):
        it = p["item"]
        fact = key_fact(it)
        hits = "".join(f"<span class='tp-chip'>{_esc(h)}</span>" for h in it.get("focus_hits", []))
        parts.append(
            "<div class='tp-item'>"
            f"<a href='{_esc(it['link'], quote=True)}' target='_blank' rel='noopener noreferrer'>{_esc(it['title'])}</a>"
            f"<div class='tp-meta'>{_esc(it.get('source', ''))} · {_esc(it.get('category_label', ''))} {hits}</div>"
            + (f"<div class='tp-fact'>{_esc(fact)}</div>" if fact else "") +
            f"<div class='tp-box'><h4>고객 문자 예시</h4><div class='tp-note'>{_esc(notice)}</div><button class='tp-copy' onclick=\"tpCopy('tp-sms-{i}', this)\">복사</button>"
            f"<pre id='tp-sms-{i}'>{_esc(p['sms'])}</pre></div></div>")
    # 아침열기 초안은 공개 화면에 싣지 않는다 (영업단장 메일로만 발송: briefing_agent.send_private_draft)
    parts.append("</section>")
    return "\n".join(parts)


# =========================================================================
# 4. 고객 문자 준법 점검 (기준: data/compliance_rules.json)
# =========================================================================
COMPLIANCE_RULES_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "compliance_rules.json")


def load_compliance_rules(path=COMPLIANCE_RULES_FILE):
    """{"notice": str, "groups": [(그룹 이름, [단어], [정규식])]}. 파일을 못 읽으면 None (점검 없이 템플릿 그대로)."""
    try:
        with open(path, "r", encoding="utf-8") as f:
            raw = json.load(f)
        groups = []
        for name, g in raw.get("groups", {}).items():
            groups.append((name, [w for w in g.get("words", []) if w], [re.compile(p) for p in g.get("patterns", [])]))
        return {"notice": raw.get("notice", ""), "groups": groups}
    except Exception as e:
        print(f"[준법 점검] 기준 파일({path}) 읽기 실패: {e}")
        return None


COMPLIANCE_RULES = load_compliance_rules()


def compliance_hits(text, rules=None):
    """걸린 [(그룹, 단어 또는 일치 부분)]. 영문 단어는 대소문자 무시."""
    rules = rules or COMPLIANCE_RULES
    if not rules or not text:
        return []
    low = text.lower()
    hits = []
    for name, words, pats in rules["groups"]:
        for w in words:
            if w.lower() in low:
                hits.append((name, w))
        for p in pats:
            m = p.search(text)
            if m:
                hits.append((name, m.group(0)))
    return hits


# =========================================================================
# 5. 약한 기사 감점 (기준: data/quality_rules.json)
# =========================================================================
QUALITY_RULES_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "quality_rules.json")
_QUALITY_DEFAULT = {"min_sales_score": 1, "penalties": {}, "petition": {}, "title_only": {}}


def load_quality_rules(path=QUALITY_RULES_FILE):
    try:
        with open(path, "r", encoding="utf-8") as f:
            raw = json.load(f)
        return {**_QUALITY_DEFAULT, **{k: v for k, v in raw.items() if not k.startswith("_")}}
    except Exception as e:
        print(f"[기사 품질] 기준 파일({path}) 읽기 실패 -> 기본값: {e}")
        return dict(_QUALITY_DEFAULT)


QUALITY_RULES = load_quality_rules()


def petition_relevance(item, rules=None):
    """청원 제목·취지가 보험·의료·간병과 얼마나 관련 있는지. (점수, 맞은 그룹 이름 목록)"""
    cfg = (rules or QUALITY_RULES).get("petition", {})
    text = f"{item.get('petitSj', '')} {item.get('petitObjet') or ''}"
    score, groups = 0, []
    for name, g in cfg.get("groups", {}).items():
        if any(w in text for w in g.get("words", [])):
            score += int(g.get("weight", 0))
            groups.append(name)
    return score, groups


def select_petitions(items, today_str, rules=None):
    """동의 진행 중·회부된 청원 중 보험·의료·간병 관련 청원 고르기 (동의 수로는 거르지 않음).
    돌려주는 값: [(청원, 점수, 그룹들, 5만달성여부), ...]"""
    cfg = (rules or QUALITY_RULES).get("petition", {})
    realms = set(cfg.get("realms", []))
    exclude = cfg.get("exclude", [])
    min_score = int(cfg.get("min_score", 3))
    picked = []
    for it in items:
        if realms and it.get("petitRealmNm") not in realms:
            continue
        end = (it.get("agreEndDe") or "")[:10]
        if end and end < today_str:
            continue
        title = it.get("petitSj", "")
        if any(x in title or x in (it.get("petitObjet") or "") for x in exclude):
            continue
        score, groups = petition_relevance(it, rules)
        if score < min_score:
            continue
        agree = int(it.get("agreCo") or 0)
        fast = agree >= 50000 or it.get("sttusCode") == "CMIT_FRWRD"
        picked.append((it, score, groups, fast))
    picked.sort(key=lambda x: (x[3], x[1], int(x[0].get("agreCo") or 0)), reverse=True)
    return picked[: int(cfg.get("max_items", 4))]


def quality_penalty(item, rules=None):
    """제목·요약에 약한 기사 신호가 있으면 감점 (sales_score, score_details 갱신). 감점 합계를 돌려준다."""
    rules = rules or QUALITY_RULES
    text = f"{item.get('title', '')} {item.get('summary', '')}"
    low = text.lower()
    total = 0
    for name, rule in rules.get("penalties", {}).items():
        hit = next((w for w in rule.get("words", []) if w.lower() in low), None)
        if not hit or any(u.lower() in low for u in rule.get("unless", [])):
            continue
        pen = int(rule.get("penalty", 0))
        total += pen
        item["weak"] = True   # 감점 기사는 '오늘 꼭 볼 3건' 우선 자리에 못 올라감
        item["sales_score"] = item.get("sales_score", 0) - pen
        item["score_details"] = (item.get("score_details", "") + f", {name}({hit})(-{pen})").lstrip(", ")
    return total


def dropped_title(item, rules=None):
    """기부·미담·행사·인사 기사면 True (기준: data/quality_rules.json drop_titles)"""
    rules = rules or QUALITY_RULES
    cfg = rules.get("drop_titles") or {}
    title = (item.get("title", "") or "").lower()
    source = (item.get("source", "") or "").lower()
    if not any(w.lower() in title for w in cfg.get("words", [])):
        return False
    return not any(u.lower() in title or u.lower() in source for u in cfg.get("unless", []))


def passes_min_score(item, rules=None):
    rules = rules or QUALITY_RULES
    return item.get("sales_score", 0) >= rules.get("min_sales_score", 1)


# =========================================================================
# 6. 카테고리 탭 (기사 0건인 탭은 숨김)
# =========================================================================
# (탭 키, 이름, 라벨에 들어가면 해당하는 단어, 해당 카테고리 id) — 화면의 filterCategory JS와 같은 규칙
TAB_DEFS = [
    ("fss_official", "금감원 공식", (), ("fss_official",)),
    ("policy", "제도·정책 이슈", ("제도", "정책"), ("silson", "fss_reform", "reform_insurance")),
    ("reality", "질병·치료비 리얼리티", ("질병", "치료비"), ("hospital_cost", "medtech")),
    ("caregiving", "간병·돌봄 대란", ("간병", "돌봄"), ("caregiving",)),
    ("market", "상품·시장 동향", ("상품", "시장"), ("product_trend",)),
    ("motivation", "성공·동기부여", ("성공", "동기부여"), ("motivation",)),
    ("assembly_petition", "국회청원 (보험·의료)", (), ("assembly_petition",)),
    ("youtube", "유튜브 핫이슈", (), ("youtube",)),
]


def card_badge_label(cat_id, item):
    return item.get("disease_tag", "국회청원") if cat_id == "assembly_petition" else item.get("category_label", "")


def tab_counts(cards):
    """cards: [(cat_id, 배지 라벨)] -> {탭 키: 카드 수}"""
    counts = {key: 0 for key, *_ in TAB_DEFS}
    for cat_id, label in cards:
        for key, _, words, cats in TAB_DEFS:
            if cat_id in cats or any(w in label for w in words):
                counts[key] += 1
    return counts


def build_tab_buttons(cards):
    counts = tab_counts(cards)
    btns = [f"<button class=\"tab-btn active\" onclick=\"filterCategory('all', this)\">전체보기 <span class=\"tab-count\">{len(cards)}</span></button>"]
    for key, name, _, _ in TAB_DEFS:
        if counts[key]:
            btns.append(f"<button class=\"tab-btn\" onclick=\"filterCategory('{key}', this)\">{_esc(name)} "
                        f"<span class=\"tab-count\">{counts[key]}</span></button>")
    return "\n                ".join(btns)
