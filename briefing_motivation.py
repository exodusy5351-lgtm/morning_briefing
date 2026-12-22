"""'오늘의 힘이 되는 이야기': RC·관리자에게 힘이 되는 이야기를 하루 1건(max_items) 고른다.
(2026-12-22 승현님: "하루에 하나만, 동기부여와 상관없는 건 빼자" — 제목에 극복·비결 같은 센 말이 있어야 하고 연예·영화 이야기는 뺀다.
 홀수 날은 기사, 짝수 날은 영상을 먼저 보고 없으면 다른 쪽.)

- 기준·분야·채널은 data/motivation_sources.json (켜고 끄기, 단어 바꾸기는 그 파일만 고치면 됨)
- 기사: 분야별 구글 뉴스 검색(최근 7일) → 제목에 나쁜 단어 없고 좋은 단어 있는 것만 → 분야를 날마다 돌려 가며 고름
- 영상: 고른 채널·재생목록의 공식 RSS(최근 영상 15개) → 나쁜 단어 빼고 → 채널을 날마다 돌려 가며 1건
- 한 번 올린 것은 data/motivation_log.json에 남겨 repeat_days 동안 다시 올리지 않음
- 고객 상담용 기사 판정(CoT)·화법 생성·카드뉴스·'오늘 꼭 볼 3건'과는 따로 돈다(구글 AI 호출 없음)
"""
import json
import os
import re
import ssl
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import date, datetime, timedelta, timezone
from email.utils import parsedate_to_datetime

SOURCES_FILE = os.path.join("data", "motivation_sources.json")
LOG_FILE = os.path.join("data", "motivation_log.json")
RSS_BASE_URL = "https://news.google.com/rss/search"
YT_FEED = "https://www.youtube.com/feeds/videos.xml"
HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
    "Accept-Language": "ko-KR,ko;q=0.9",
}
BADGE_COLOR, BADGE_BG = "#C026D3", "rgba(192, 38, 211, 0.1)"
ATOM = {"a": "http://www.w3.org/2005/Atom", "yt": "http://www.youtube.com/xml/schemas/2015",
        "media": "http://search.yahoo.com/mrss/"}


def load_sources(path=SOURCES_FILE):
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception as e:
        print(f"[동기부여] 기준 파일을 못 읽어 건너뜀: {e}")
        return None


def load_log(path=LOG_FILE):
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def recent_shown(log, today, repeat_days):
    """repeat_days 안에 올린 주소. 오늘 날짜 기록은 빼서 같은 날 다시 돌 때 같은 것을 다시 고를 수 있게 한다."""
    since = (today - timedelta(days=repeat_days)).isoformat()
    t = today.isoformat()
    return {u for u, d in log.items() if since <= str(d) < t}


def save_log(log, picked, today, keep_days=120, path=LOG_FILE):
    t = today.isoformat()
    for it in picked:
        log[it["link"]] = t
    since = (today - timedelta(days=keep_days)).isoformat()
    log = {u: d for u, d in log.items() if str(d) >= since}
    with open(path, "w", encoding="utf-8") as f:
        json.dump(log, f, ensure_ascii=False, indent=1, sort_keys=True)


def _has(text, words):
    low = text.lower()
    return [w for w in words if w.lower() in low]


def judge_title(title, cfg):
    """제목만 보고 점수(int) 또는 None(탈락).
    나쁜 단어·주제 밖 단어(연예·영화·연애·입시 등)가 있으면 탈락, strong_words가 정해져 있으면 그중 하나는 꼭 있어야 한다."""
    t = re.sub(r"\s+", " ", title or "").strip()
    if len(t) < 8:
        return None
    if _has(t, cfg.get("block_words", [])) or _has(t, cfg.get("off_topic_words", [])):
        return None
    good = _has(t, cfg.get("good_words", []))
    strong = _has(t, cfg.get("strong_words", []))
    if cfg.get("strong_words") and not strong:
        return None
    if not good and not strong:
        return None
    score = len(good) + 2 * len(strong)
    if _has(t, cfg.get("other_insurers", [])) and "삼성화재" not in t:
        score -= 2   # 다른 보험사 이름이 앞에 선 기사는 뒤로(특정 회사 홍보로 읽히지 않게)
    return score


def _rotate(seq, today):
    if not seq:
        return []
    k = today.toordinal() % len(seq)
    return list(seq[k:]) + list(seq[:k])


def _fetch(url, timeout=12):
    req = urllib.request.Request(url, headers=HEADERS)
    ctx = ssl._create_unverified_context()
    with urllib.request.urlopen(req, timeout=timeout, context=ctx) as r:
        return r.read()


def parse_news_rss(xml_bytes):
    root = ET.fromstring(xml_bytes)
    out = []
    for it in root.findall(".//item"):
        raw = (it.findtext("title") or "").strip()
        parts = raw.rsplit(" - ", 1)
        title, source = (parts[0], parts[1]) if len(parts) == 2 else (raw, (it.findtext("source") or "").strip())
        try:
            dt = parsedate_to_datetime(it.findtext("pubDate") or "")
            dt = dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
        except Exception:
            dt = None
        out.append({"title": title.strip(), "link": (it.findtext("link") or "").strip(),
                    "source": source.strip(), "datetime": dt})
    return out


def parse_youtube_feed(xml_bytes):
    root = ET.fromstring(xml_bytes)
    out = []
    for e in root.findall("a:entry", ATOM):
        vid = e.findtext("yt:videoId", default="", namespaces=ATOM)
        if not vid:
            continue
        try:
            dt = datetime.fromisoformat((e.findtext("a:published", default="", namespaces=ATOM)).replace("Z", "+00:00"))
        except Exception:
            dt = None
        stats = e.find("media:group/media:community/media:statistics", ATOM)
        views = int(stats.get("views", "0")) if stats is not None and (stats.get("views") or "").isdigit() else 0
        out.append({"title": (e.findtext("a:title", default="", namespaces=ATOM)).strip(),
                    "link": f"https://www.youtube.com/watch?v={vid}",
                    "source": (e.findtext("a:author/a:name", default="", namespaces=ATOM)).strip(),
                    "description": (e.findtext("media:group/media:description", default="", namespaces=ATOM) or "").strip(),
                    "datetime": dt, "views": views})
    return out


def _news_item(raw, field, real_link=None):
    dt = raw.get("datetime")
    return {
        "title": raw["title"], "link": real_link or raw["link"], "gnews_link": raw["link"],
        "source": raw.get("source", ""), "datetime": dt,
        "pub_date_str": dt.strftime("%Y-%m-%d %H:%M") if dt else "",
        "summary": "", "insight": "", "category_id": "motivation",
        "category_label": "성공·동기부여", "boost_field": field["label"],
        "badge_color": BADGE_COLOR, "badge_bg": BADGE_BG, "is_promo": False, "sales_score": 0,
    }


def _video_item(raw, channel):
    dt = raw.get("datetime")
    item = {
        "title": raw["title"], "link": raw["link"], "source": raw.get("source") or channel["name"],
        "datetime": dt, "pub_date_str": dt.strftime("%Y-%m-%d") if dt else "",
        "summary": "", "insight": "", "category_id": "motivation",
        "category_label": "성공·동기부여", "boost_field": "영상", "is_video": True,
        "badge_color": BADGE_COLOR, "badge_bg": BADGE_BG, "is_promo": False, "sales_score": 0,
    }
    if raw.get("views"):
        item["view_count_str"] = f"조회수 {raw['views']:,}회"
    return item


def pick_articles(cands_by_field, cfg, today, shown, recent_titles=(), similar=None):
    """cands_by_field: {field_id: [raw 기사]} → 분야를 날마다 돌려 가며 서로 다른 분야에서 최대 max_articles건."""
    fields = [f for f in cfg.get("fields", []) if f.get("on")]
    scored = {}
    for f in fields:
        best = []
        for raw in cands_by_field.get(f["id"], []):
            if raw["link"] in shown or (similar and any(similar(raw["title"], t) for t in recent_titles)):
                continue
            if _has(f"{raw.get('source', '')} {raw['link']}", cfg.get("block_sources", [])):
                continue   # 외국 사이트 기계 번역 기사
            if f.get("need_words") and not _has(raw["title"], f["need_words"]):
                continue   # 분야와 맞는 말이 제목에 있어야 함(예: 영업 1등 칸에 '판매·영업·고객')
            s = judge_title(raw["title"], cfg)
            if s is None:
                continue
            stamp = raw["datetime"].timestamp() if raw.get("datetime") else 0
            best.append((s, stamp, raw))
        best.sort(key=lambda x: (x[0], x[1]), reverse=True)
        scored[f["id"]] = best
    picked, titles = [], []
    for f in _rotate(fields, today):
        for _, _, raw in scored.get(f["id"], []):
            if similar and any(similar(raw["title"], t) for t in titles):
                continue
            picked.append((raw, f))
            titles.append(raw["title"])
            break
        if len(picked) >= int(cfg.get("max_articles", 2)):
            break
    return picked


def pick_videos(cands_by_channel, cfg, today, shown):
    chans = [c for c in cfg.get("channels", []) if c.get("on")]
    max_age = int(cfg.get("video_max_age_days", 120))
    vblock = [w.lower() for w in cfg.get("video_block_words", [])] + [w.lower() for w in cfg.get("block_words", [])]
    now = datetime.combine(today, datetime.min.time(), tzinfo=timezone.utc)
    picked = []
    for c in _rotate(chans, today):
        ok = []
        for raw in cands_by_channel.get(c["name"], []):
            low = raw["title"].lower()
            if raw["link"] in shown or any(w in low for w in vblock):
                continue
            if len(re.findall(r"[가-힣]", raw["title"])) < 4 and "mdrt" not in c["name"].lower():
                continue   # 한글 제목이 아닌 영상(MDRT는 영어 채널이라 예외)
            if c.get("need_good_word") and not _has(raw["title"], cfg.get("good_words", [])):
                continue
            if (cfg.get("strong_words") or cfg.get("off_topic_words")) and judge_title(raw["title"], cfg) is None:
                continue   # 극복·비결 같은 말이 없거나 연예·영화 이야기면 뺀다
            dt = raw.get("datetime")
            if not c.get("no_age_limit") and dt and (now - dt).days > max_age:
                continue
            ok.append(raw)
        if ok:
            ok.sort(key=lambda r: ((judge_title(r["title"], cfg) or 0), len(_has(r["title"], cfg.get("good_words", []))),
                                   r["datetime"].timestamp() if r.get("datetime") else 0), reverse=True)
            picked.append((ok[0], c))
        if len(picked) >= int(cfg.get("max_videos", 1)):
            break
    return picked


def choose_daily(arts, vs, cfg, today):
    """하루 max_items건만 남긴다. 기사는 분야 priority(보험·영업 이야기 먼저)와 제목 점수 순,
    홀수 날은 기사·짝수 날은 영상을 먼저(없으면 다른 쪽)."""
    n = cfg.get("max_items")
    if not n:
        return arts, vs
    n = int(n)
    arts = sorted(arts, key=lambda x: (x[1].get("priority", 0), judge_title(x[0]["title"], cfg) or 0), reverse=True)
    order = [("a", a) for a in arts] + [("v", v) for v in vs]
    if today.toordinal() % 2 == 0:
        order = [("v", v) for v in vs] + [("a", a) for a in arts]
    picked = order[:n]
    return [x for k, x in picked if k == "a"], [x for k, x in picked if k == "v"]


def feed_url(feed):
    key = next((k for k in ("channel_id", "playlist_id", "user") if feed.get(k)), None)
    return f"{YT_FEED}?{key}={urllib.parse.quote(feed[key])}" if key else None


def collect(today=None, recent_urls=(), recent_titles=(), similar=None, resolve_link=None,
            fetch=_fetch, cfg=None, log=None, write_log=True):
    """오늘 올릴 동기부여 기사·영상 목록(사이트 카드 모양). 실패해도 빈 목록만 돌려주고 브리핑은 계속."""
    cfg = cfg if cfg is not None else load_sources()
    if not cfg:
        return []
    today = today or datetime.now().date()
    log = log if log is not None else load_log()
    shown = recent_shown(log, today, int(cfg.get("repeat_days", 60))) | set(recent_urls or ())

    news = {}
    for f in cfg.get("fields", []):
        if not f.get("on"):
            continue
        q = f"{f['query']} {cfg.get('news_window', 'when:7d')}"
        url = f"{RSS_BASE_URL}?q={urllib.parse.quote(q)}&hl=ko&gl=KR&ceid=KR:ko"
        try:
            news[f["id"]] = parse_news_rss(fetch(url))[:40]
        except Exception as e:
            print(f"[동기부여] '{f['label']}' 기사 검색 실패: {e}")
    vids = {}
    for c in cfg.get("channels", []):
        if not c.get("on"):
            continue
        url = feed_url(c.get("feed", {}))
        if not url:
            continue
        try:
            vids[c["name"]] = parse_youtube_feed(fetch(url))
        except Exception as e:
            print(f"[동기부여] 채널 '{c['name']}' 영상 목록 실패: {e}")

    pick_cfg = cfg
    if cfg.get("max_items"):   # 하루 1건이면 분야마다 후보를 하나씩 받아 두고 그중 우선순위로 고른다
        pick_cfg = dict(cfg, max_articles=len(cfg.get("fields", [])) or 1)
    arts = pick_articles(news, pick_cfg, today, shown, recent_titles, similar)
    vs = pick_videos(vids, cfg, today, shown)
    arts, vs = choose_daily(arts, vs, cfg, today)
    items = []
    for raw, f in arts:
        real = None
        if resolve_link:
            try:
                real = resolve_link(raw["link"])
            except Exception:
                real = None
        if real and "news.google.com" in real:
            real = None
        items.append(_news_item(raw, f, real))
    for raw, c in vs:
        items.append(_video_item(raw, c))
    print(f"[동기부여] 기사 {len(arts)}건({', '.join(f['label'] for _, f in arts) or '없음'}), "
          f"영상 {len(vs)}건({', '.join(c['name'] for _, c in vs) or '없음'})")
    if write_log and items:
        try:
            save_log(log, items, today)
        except Exception as e:
            print(f"[동기부여] 올린 기록 저장 실패: {e}")
    return items
