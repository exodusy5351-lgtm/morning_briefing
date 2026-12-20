# -*- coding: utf-8 -*-
"""영업방향 칼럼 주간 업데이트: 한 주 동안 쓴 아침열기 '영업방향'을 모아, 같은 주제 칼럼 뒤에 '주간 업데이트'로 붙인다.

흐름 (2026-12-21 승현님 "지금까지 써져 있는 거는 그대로 두고, 일주일 단위로 매일 쓰는 내용을 업데이트로 붙이자")
  1) 매일: morning_cards.py가 새 아침열기 메일을 읽을 때 capture()가 영업방향 부분만 보관함의 '이번 주 모음'에 넣는다.
     (AI·기사 찾기 없음. 같은 메일은 한 번만.)
  2) 매주 토요일 07시(KST): weekly_columns.yml → weekly()가 모음을 주제별로 나눠
     구글 AI(카드 전용 키) 한 번에 '주제마다 이번 주 새 내용만' 칼럼체로 받는다. 숫자는 그 주 메일에 있는 것만 통과.
     같은 이야기뿐이면 날짜만 더한다. 이미 쓴 칼럼 본문은 건드리지 않고 맨 뒤에 덧붙이기만 한다.
     주제를 못 정했거나 AI를 못 쓰면 '주제를 못 정한 아침열기'(inbox)에 원문 영업방향을 넣어 둔다.
  3) 그 주 앱 기사(data/history) 가운데 주제에 맞는 것을 원문 주소로 바꿔 '근거 후보'로 붙인다(제목·매체·날짜만).
  저장: 비공개 보관함(KV) owner/columns/all.json 한 칸. 앱 '칼럼' 탭이 승현님 코드로만 읽는다.

공개 리포·공개 로그 원칙: 칼럼 글·아침열기 원문은 커밋하지도, 로그에 찍지도 않는다. 로그에는 개수만.
"""
import json
import os
import re
import urllib.parse
from datetime import timedelta

import card_news as cn

COLUMNS_KEY = "owner/columns/all.json"
TOPICS_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "column_topics.json")
HISTORY_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "history")
MAX_TOPICS = 2          # 메일 하나가 붙을 수 있는 주제 수
MAX_WEEK_TOPICS = 6     # 한 주에 AI로 업데이트를 쓰는 주제 수(나머지는 날짜만)
MAX_AI_CALLS = 1        # 주 1회, 구글 AI 한 번
BODY_KEEP = 4000
WEEK_CHARS = 2500
INBOX_KEEP = 40
CAND_KEEP = 12
CAND_PER_RUN = 2


def log(msg):
    print(msg, flush=True)


def load_topics(path=TOPICS_FILE):
    with open(path, "r", encoding="utf-8") as f:
        return [t for t in json.load(f).get("topics", []) if t.get("id") and t.get("pattern")]


def match_topics(text, topics, column_ids=None, limit=MAX_TOPICS):
    """영업방향 글 → 걸린 주제 id (많이 걸린 순). column_ids가 있으면 이미 있는 칼럼만."""
    scored = []
    for i, t in enumerate(topics):
        if column_ids is not None and t["id"] not in column_ids:
            continue
        n = len(re.findall(t["pattern"], text or ""))
        if n:
            scored.append((-n, i, t["id"]))
    scored.sort()
    return [s[2] for s in scored[:limit]]


def week_prompt(groups, cols):
    """groups: {주제 id: [entry]} → 한 번에 묻는 글"""
    parts = []
    for tid, ents in groups.items():
        c = cols[tid]
        heads = " / ".join(x.get("heading", "") for x in (c.get("sections") or [])[-8:])
        texts = "\n\n".join(f"({e['date']}) {e.get('head', '')}\n{e.get('body', '')}" for e in ents)[:WEEK_CHARS]
        parts.append(f"### 주제 id: {tid}\n칼럼 제목: {c.get('title', '')}\n칼럼 요지: {c.get('lead', '')}\n"
                     f"이미 다룬 소제목: {heads}\n\n[이번 주 아침열기 영업방향]\n{texts}")
    return f"""당신은 보험 영업단장의 '영업방향 칼럼' 편집자입니다. 칼럼은 주제별로 이미 쓰여 있고, 매주 그 주에 쓴 아침열기로 '주간 업데이트'를 덧붙입니다.
아래 주제마다 이번 주 아침열기에서 칼럼에 없던 새 내용(새 제도·일정 변화, 새 근거, 새 사례, 새 고객 화법)만 골라 덧붙일 글을 쓰세요.
이미 다룬 이야기뿐이면 new를 false로 하세요.

규칙
- 영업단장 1인칭 칼럼체, 지점장·센터장에게 말하는 존댓말, 짧은 문단 2~4개, 주제마다 600자 이내.
- 숫자·금액·비율·날짜·담보명은 그 주제의 이번 주 메일에 적힌 것만. 새 주장·과장 금지.
- 마감 가이드·시상·실적·순위 숫자는 쓰지 않기. 사람 이름은 쓰지 않고 역할로(예: 한 GA 지점장).

JSON만 답하세요: {{"updates": [{{"id": "주제 id", "new": true 또는 false, "heading": "소제목 20자 이내", "body": "문단\\n\\n문단"}}]}}

{chr(10).join(parts)}
"""


def check_update(u, src):
    """AI가 준 한 주제 업데이트를 원문과 대조 → (상태, heading, body) 상태: 'new' | 'same' | 'fail'"""
    if not isinstance(u, dict):
        return "fail", "", ""
    if u.get("new") is False:
        return "same", "", ""
    heading = str(u.get("heading") or "").strip()[:40]
    text = str(u.get("body") or "").strip()
    if not heading or len(text) < 40 or len(text) > 1500:
        return "fail", "", ""
    if not cn.number_ok(heading + "\n" + text, src):
        return "fail", "", ""
    return "new", heading, text


def md(d):
    y, m, dd = d.split("-")
    return f"{int(m)}/{int(dd)}"


# ---------- 근거 후보: 최근 기사 ----------
def recent_articles(day, days=7, history_dir=HISTORY_DIR):
    out, months = [], {}
    for i in range(days):
        d = day - timedelta(days=i)
        ym = d.strftime("%Y-%m")
        if ym not in months:
            try:
                with open(os.path.join(history_dir, ym + ".json"), "r", encoding="utf-8") as f:
                    months[ym] = json.load(f) or {}
            except Exception:
                months[ym] = {}
        for a in months[ym].get(d.strftime("%Y-%m-%d"), []) or []:
            if a.get("t") and a.get("u"):
                out.append({"title": a["t"], "source": a.get("s", ""), "date": d.strftime("%Y-%m-%d"), "url": a["u"]})
    return out


def add_candidates(col, pattern, articles, resolver=None, limit=CAND_PER_RUN):
    have = {r.get("url") for r in (col.get("refs") or []) + (col.get("ref_candidates") or [])}
    seen_titles = {r.get("title") for r in (col.get("ref_candidates") or [])}
    added = 0
    for a in articles:
        if added >= limit:
            break
        if a["title"] in seen_titles or not re.search(pattern, a["title"]):
            continue
        url = a["url"]
        if "news.google.com" in url:
            url = resolver(url) if resolver else None
        if not url or not url.startswith("https://") or "news.google.com" in url or url in have:
            continue
        col.setdefault("ref_candidates", []).append(dict(a, url=url))
        have.add(url); seen_titles.add(a["title"]); added += 1
    col["ref_candidates"] = (col.get("ref_candidates") or [])[-CAND_KEEP:]
    return added


# ---------- 매일: 이번 주 모음에 넣기 ----------
def capture_mail(store, day, channel, head, body):
    """영업방향을 store['week_buffer']에 넣는다. 같은 메일(날짜·채널)은 한 번만. → 넣었으면 True"""
    key = f"{day.strftime('%Y-%m-%d')}:{channel}"
    seen = store.setdefault("seen", [])
    if key in seen:
        return False
    store.setdefault("week_buffer", []).append({"date": day.strftime("%Y-%m-%d"), "channel": channel,
                                                "head": (head or "")[:80], "body": (body or "")[:BODY_KEEP]})
    seen.append(key)
    store["seen"] = seen[-300:]
    return True


# ---------- 매주: 주제별 업데이트 ----------
def weekly_apply(store, topics, llm=None, articles=None, resolver=None, max_topics=MAX_WEEK_TOPICS):
    """이번 주 모음 → 주제 칼럼 뒤에 '주간 업데이트'. 모음은 비운다. → 요약 dict(개수만)"""
    buf = sorted(store.get("week_buffer") or [], key=lambda e: e["date"])
    res = {"mails": len(buf), "topics": 0, "new": 0, "same": 0, "inbox": 0, "cands": 0}
    if not buf:
        return res
    cols = {c["id"]: c for c in store.setdefault("columns", []) if isinstance(c, dict) and c.get("id")}
    pats = {t["id"]: t["pattern"] for t in topics}
    groups, loose = {}, []
    for e in buf:
        hit = match_topics(e.get("head", "") + "\n" + e.get("body", ""), topics, set(cols))
        for tid in hit:
            groups.setdefault(tid, []).append(e)
        if not hit:
            loose.append(e)
    # 많이 나온 주제부터 최대 max_topics개만 AI에 (나머지는 날짜만)
    order = sorted(groups, key=lambda t: (-len(groups[t]), t))
    ask = {t: groups[t] for t in order[:max_topics]}
    res["topics"] = len(groups)
    updates = {}
    if ask and llm:
        data = cn.parse_llm_json(llm(week_prompt(ask, cols)))
        for u in (data or {}).get("updates") or []:
            if isinstance(u, dict) and u.get("id") in ask:
                updates[u["id"]] = u
    failed = []
    for tid in order:
        col, ents = cols[tid], groups[tid]
        dates = sorted({e["date"] for e in ents})
        for d in dates:
            if d not in (col.get("dates") or []):
                col.setdefault("dates", []).append(d)
        if tid in ask:
            src = "\n".join(e.get("head", "") + "\n" + e.get("body", "") for e in ents)
            state, heading, text = check_update(updates.get(tid), src)
            if state == "new":
                span = md(dates[0]) + (f"~{md(dates[-1])}" if dates[-1] != dates[0] else "")
                col.setdefault("sections", []).append({"heading": f"주간 업데이트 {span} · {heading}", "body": text,
                                                       "from_dates": dates, "added": True, "week": dates[0]})
                res["new"] += 1
            elif state == "same":
                res["same"] += 1
            else:
                failed += [e for e in ents if e not in failed]
        res["cands"] += add_candidates(col, pats[tid], articles or [], resolver)
    inbox = store.setdefault("inbox", [])
    for e in loose + [e for e in failed if e not in loose]:
        inbox.append({"date": e["date"], "channel": e.get("channel", "전속"), "head": e.get("head", ""),
                      "text": e.get("body", "")[:1500],
                      "topics": match_topics(e.get("head", "") + "\n" + e.get("body", ""), topics, set(cols))})
        res["inbox"] += 1
    store["inbox"] = inbox[-INBOX_KEEP:]
    store["week_buffer"] = []
    store["last_week"] = {"from": buf[0]["date"], "to": buf[-1]["date"]}
    return res


# ---------- 보관함(KV) ----------
def _kv():
    acct, token = os.environ.get("CF_ACCOUNT_ID", ""), os.environ.get("CF_API_TOKEN", "")
    if not (acct and token):
        return None
    import requests
    auth = {"Authorization": f"Bearer {token}"}
    ns = cn._kv_namespace_id(requests, acct, auth)
    if not ns:
        return None
    return requests, auth, f"{cn.CF_API}/accounts/{acct}/storage/kv/namespaces/{ns}/values/{urllib.parse.quote(COLUMNS_KEY, safe='')}"


def load_store(kv):
    requests, auth, url = kv
    r = requests.get(url, headers=auth, timeout=30)
    if r.status_code == 404:
        return {"columns": [], "inbox": []}
    if r.status_code != 200:
        raise RuntimeError(f"칼럼 읽기 HTTP {r.status_code}")
    try:
        return json.loads(r.content.decode("utf-8")) or {"columns": [], "inbox": []}
    except ValueError:
        raise RuntimeError("칼럼 저장값이 깨짐")   # 덮어쓰지 않는다


def save_store(kv, store):
    from datetime import datetime, timezone
    requests, auth, url = kv
    store["updated"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    r = requests.put(url, headers={**auth, "Content-Type": "application/octet-stream"},
                     data=json.dumps(store, ensure_ascii=False).encode("utf-8"), timeout=60)
    if r.status_code >= 300:
        raise RuntimeError(f"칼럼 저장 HTTP {r.status_code}")


def make_llm():
    """카드 전용 구글 AI 키로 최대 2번. 못 쓰면 None."""
    try:
        import briefing_agent as ba
    except Exception:
        return None
    key = ba.get_gemini_card_key()
    if ba.DISABLE_GEMINI_FLAG or not key or ba.gemini_day_out(key):
        return None
    calls = [0]

    def llm(prompt):
        if calls[0] >= MAX_AI_CALLS:
            return None
        calls[0] += 1
        try:
            return ba.gemini_generate(key, prompt, temperature=0.2, timeout_ms=ba.CARD_GEMINI_TIMEOUT_MS,
                                      attempts=2, use_breaker=False).text
        except Exception as e:
            log(f"[칼럼] 구글 AI 호출 실패: {type(e).__name__}")
            return None
    return llm


def capture(mails, direction_section):
    """매일(morning_cards.py): 새 아침열기의 영업방향을 이번 주 모음에 넣기만 한다(AI 없음)."""
    kv = _kv()
    if not kv:
        log("[칼럼] 앱 보관함 설정 없음 → 생략")
        return False
    store = load_store(kv)
    n = 0
    for channel, m in mails.items():
        head, body = direction_section(m.get("text") or "")
        if len(body or "") >= 40 and capture_mail(store, m["when"].date(), channel, head, body):
            n += 1
    if n:
        save_store(kv, store)
        log(f"[칼럼] 이번 주 모음에 {n}건 넣음(모음 {len(store.get('week_buffer') or [])}건, 토요일에 칼럼 업데이트)")
    return n > 0


def weekly(now=None):
    """매주(weekly_columns.yml): 이번 주 모음 → 주제 칼럼 '주간 업데이트'."""
    from datetime import datetime, timezone
    kv = _kv()
    if not kv:
        log("[칼럼] 앱 보관함 설정 없음 → 생략")
        return 0
    store = load_store(kv)
    if not store.get("week_buffer"):
        log("[칼럼] 이번 주 모음이 비어 있음 → 생략")
        return 0
    today = (now or datetime.now(timezone(timedelta(hours=9)))).date()
    use_ai = os.environ.get("MORNING_CARD_AI", "0").strip() == "1"
    llm = make_llm() if use_ai else None
    resolver = None
    try:
        import gnews_link
        resolver = gnews_link.resolve
    except Exception:
        pass
    res = weekly_apply(store, load_topics(), llm=llm, articles=recent_articles(today), resolver=resolver)
    save_store(kv, store)
    log(f"[칼럼] 주간 업데이트: 메일 {res['mails']} · 주제 {res['topics']} · 새 내용 {res['new']} · 같은 이야기 {res['same']} · "
        f"정리 대기 {res['inbox']} · 근거 후보 {res['cands']}")
    return 0


if __name__ == "__main__":
    import sys
    sys.exit(weekly())
