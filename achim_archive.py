"""아침열기 카드 보관함 (승현님 전용, 2026-12-24 승현님 "아침열기 내용을 카드뉴스로 쌓아두는 형태, 과거 썼던 것도")

아침열기 메일의 '영업방향' 부분을 번호별 카드 글(①②③… 한 장씩, 번호가 없으면 한 장)로 바꿔
비공개 보관함(KV owner/archive/all.json, 승현님 코드로만 열림)에 날짜순으로 쌓는다.
- 그림(PNG)을 만들지 않고 글만 쌓는다. 앱이 카드 모양으로 그려 보여 준다(가볍고 빠름).
- 원문 문장만 쓴다(AI 없음). 쉬운 풀이는 data/card_glossary.json 사전에서만.
- 마감·시상·실적 부분은 뺀다(영업방향 부분만).
- 아침열기 원문·카드 글은 리포·로그에 남기지 않는다. 로그에는 개수·날짜만.

쓰는 곳
  1) morning_cards.py: 그날 카드를 만들 때 그날 글을 보관함에 더한다(add_mails).
  2) 과거분 한 번에 넣기: achim_archive.yml (workflow_dispatch) → python achim_archive.py backfill
     ARCHIVE_IDS 환경값에 '날짜:Gmail메일ID' 목록(쉼표)을 넣으면 그 메일을 읽어 넣는다.
     이어서 마지막 날짜 다음 날부터 오늘까지는 메일 제목으로 찾아 넣는다.
"""
import json
import os
import re
import sys
from datetime import date, datetime, timedelta

import morning_cards as mc

ARCHIVE_KEY = "owner/archive/all.json"

# 영업방향이 아닌 부분(마감·시상 등) — morning_cards보다 조금 더 넓게
_DROP = re.compile(r"마감|시상|실적|가이드|KPI|랭크|진척|목표\s*달성|도입|활동\s*관리|책임액|성과\s*지원|운영비|만찬|여행|평가|인센티브|리뷰")
_KEEP = re.compile(r"영업\s*방향|영업\s*포인트|이슈|액션|타겟|화법|상품|판매|절판|담보|치료비|수술비|보장|리모델링|신상품|개정|U/?W|어프로치")
# 옛(강남 시절) 메일: '■ 소제목', '(이슈활용 및 액션플랜)' 같은 줄로 나뉜다
_OLD_HEAD = re.compile(r"^\s*(?:■|□|◆|▣|【)\s*(.+?)\]?】?\s*$|^\s*\(([^()]{3,30})\)\s*$")
_GENERIC_TITLE = re.compile(r"^(이슈\s*활용|액션\s*플랜|영업\s*방향|영업\s*포인트|이슈활용 및 액션플랜)\s*$|이슈활용|액션플랜")


def _old_sections(text):
    secs, cur = [], ("", [])
    for line in (text or "").splitlines():
        s = line.rstrip()
        m = _OLD_HEAD.match(s)
        if m and len(s.strip()) <= 40:
            secs.append(cur)
            cur = ((m.group(1) or m.group(2) or "").strip(), [])
            continue
        if mc._SIGN.search(s.strip()):
            secs.append(cur)
            cur = ("__end__", [])
            continue
        cur[1].append(s)
    secs.append(cur)
    return [(h, ls) for h, ls in secs if h and h != "__end__"]


def direction_text(text):
    """메일 본문 → (소제목, 영업방향 본문). 지금 메일(1. 2. 3.)과 옛 메일(■, (소제목)) 둘 다."""
    secs = [(h, ls) for h, ls in mc.split_sections(text or "") if h]
    picked = [(h, ls) for h, ls in secs if mc._DIRECTION.search(h)]
    if not picked:
        picked = [(h, ls) for h, ls in secs if not _DROP.search(h)]
    if not picked:
        old = _old_sections(text)
        picked = [(h, ls) for h, ls in old if _KEEP.search(h) and not _DROP.search(h)] or \
                 [(h, ls) for h, ls in old if not _DROP.search(h)]
    if not picked:
        return "", ""
    head = re.sub(r"^.*?(영업\s*방향|영업\s*포인트)\s*[:：]?\s*", "", picked[0][0]).strip() or picked[0][0]
    body = "\n".join("\n".join(ls) for _, ls in picked).strip()
    return head, body


def _clean(s):
    return re.sub(r"\s+", " ", (s or "").replace("\u00a0", " ")).strip()


def _ok_line(s):
    s = _clean(s)
    return s and not re.fullmatch(r"[|\s\-–—=_*]+", s)


_TAG_DROP = re.compile(r"%|필달|책임액|시상|마감|G/?L|KPI|가동|달성|랭크|진척|인센티브")
_END = re.compile(r"([.!?)\]…~]|[다요죠까네]|ㅎ+)$")


def join_lines(lines):
    """옛 메일처럼 한 문장이 여러 줄로 끊긴 것을 문장 단위로 다시 잇는다(글자는 그대로)."""
    out, cur = [], ""
    for l in lines:
        l = _clean(l)
        if not _ok_line(l):
            continue
        cur = f"{cur} {l}".strip() if cur else l
        if _END.search(cur):
            out.append(cur)
            cur = ""
    if cur:
        out.append(cur)
    return out


def entry_from_mail(day, subject, text, channel="전속", glossary=None):
    """메일 하나 → 보관함 한 칸(글만). 영업방향을 못 찾으면 None."""
    glossary = mc.load_glossary() if glossary is None else glossary
    head, body = direction_text(text)
    if len(body) < 40:
        return None
    tag = mc.subject_tagline(subject)
    if _TAG_DROP.search(tag):   # 제목 ※ 줄이 마감·시상 얘기면 카드에 안 씀
        tag = ""
    spec = {"title1": head, "title2": "", "sub": tag}
    st = mc.step_spec(spec, body, glossary)
    if st:
        steps = [{"no": x["no"], "head": _clean(x["head"]), "notes": join_lines(x["notes"]),
                  "points": [_clean(p) for p in x["points"] if _ok_line(p)], "terms": [list(t) for t in x["terms"]]}
                 for x in st["steps"]]
        intro = [_clean(x) for x in st["intro"] if _ok_line(x)]
        closing = [_clean(x) for x in st["closing"] if _ok_line(x)]
    else:   # 번호가 없는 날: 한 장(원문 문단 그대로)
        pts = [_clean(p) for p in mc.bullets(body) if _ok_line(p)]
        if not pts:
            return None
        steps = [{"no": "", "head": _clean(head) or tag, "notes": [], "points": pts,
                  "terms": [list(t) for t in mc.easy_terms(" ".join(pts), glossary)]}]
        intro, closing = [], []
    title = _clean(head)
    if not title or _GENERIC_TITLE.search(title):
        title = " · ".join(s["head"] for s in steps if s["head"])[:80] or tag
    return {"date": day.strftime("%Y-%m-%d"), "label": mc.day_label(day), "channel": channel,
            "title": title, "tag": _clean(tag), "intro": intro[:4], "closing": closing[:3], "steps": steps,
            "quotes": [q for q in (_clean(q) for q in mc._QUOTE.findall(body)) if len(q) >= 12 and ("고객" in q or "님" in q)][:3]}


def merge(store, entries):
    """같은 날짜·채널은 새것으로 바꾸고 최신 날짜가 앞에 오게."""
    days = {(d.get("date"), d.get("channel", "전속")): d for d in (store or {}).get("days", []) if isinstance(d, dict)}
    for e in entries:
        if e:
            days[(e["date"], e.get("channel", "전속"))] = e
    out = sorted(days.values(), key=lambda d: (d["date"], d.get("channel", "")), reverse=True)
    return {"updated": datetime.now(mc.KST).isoformat(timespec="seconds"), "days": out}


# ---------- 보관함(KV) ----------
def _kv():
    acct, token = os.environ.get("CF_ACCOUNT_ID", ""), os.environ.get("CF_API_TOKEN", "")
    if not (acct and token):
        return None
    return mc._kv(acct, token)


def load(kv):
    import urllib.parse
    requests, auth, base = kv
    r = requests.get(f"{base}/{urllib.parse.quote(ARCHIVE_KEY, safe='')}", headers=auth, timeout=60)
    if r.status_code != 200:
        return {"days": []}
    try:
        return json.loads(r.content.decode("utf-8")) or {"days": []}
    except ValueError:
        return {"days": []}


def save(kv, store):
    import urllib.parse
    requests, auth, base = kv
    r = requests.put(f"{base}/{urllib.parse.quote(ARCHIVE_KEY, safe='')}", headers={**auth, "Content-Type": "application/octet-stream"},
                     data=json.dumps(store, ensure_ascii=False).encode("utf-8"), timeout=120)   # 기한 없음(계속 쌓기)
    if r.status_code >= 300:
        raise RuntimeError(f"보관함 저장 HTTP {r.status_code}")


def add_mails(mails, day):
    """morning_cards.py가 그날 메일로 부른다. 실패해도 카드는 그대로."""
    entries = [entry_from_mail(day, m["subject"], m.get("text", ""), ch) for ch, m in mails.items()]
    entries = [e for e in entries if e]
    if not entries:
        mc.log("[보관함] 영업방향 부분을 찾지 못해 보관함에 안 넣음")
        return False
    kv = _kv()
    if not kv:
        mc.log("[보관함] 앱 보관함 설정 없음 → 생략")
        return False
    store = merge(load(kv), entries)
    save(kv, store)
    mc.log(f"[보관함] {day:%m/%d} 아침열기 {len(entries)}건 넣음(전체 {len(store['days'])}일)")
    return True


# ---------- 과거분 한 번에 ----------
def parse_ids(raw):
    """'2025-05-02:0000000000000aaa,2025-05-28:…' → [(date, hexid)]"""
    out = []
    for part in re.split(r"[,\s]+", raw or ""):
        m = re.fullmatch(r"(\d{4}-\d{2}-\d{2}):([0-9a-fA-F]{10,20})", part.strip())
        if m:
            out.append((date.fromisoformat(m.group(1)), m.group(2).lower()))
    return out


def _fetch_by_gmail_id(M, hexid):
    typ, data = M.uid("SEARCH", None, "X-GM-MSGID", str(int(hexid, 16)))
    uids = (data[0] or b"").split() if data else []
    if not uids:
        return None
    uid = uids[-1]
    typ, resp = M.uid("FETCH", uid, "(BODY.PEEK[HEADER.FIELDS (SUBJECT)])")
    raw = next((p[1] for p in resp or [] if isinstance(p, tuple)), b"")
    import email
    subject = mc._dec(email.message_from_bytes(raw or b"").get("Subject", "")).strip()
    subject = re.sub(r"^\s*(FW|Fwd|RE)\s*:\s*", "", subject, flags=re.I)
    return subject, mc._fetch_text(M, uid)


def backfill(ids, until=None, recent=True):
    import imaplib
    user = os.environ.get("MAIL_USERNAME", "").strip()
    pw = re.sub(r"\s+", "", os.environ.get("MAIL_APP_PASSWORD", ""))
    kv = _kv()
    if not (user and pw and kv):
        mc.log("[보관함] 메일·보관함 설정 없음 → 생략")
        return 1
    glossary = mc.load_glossary()
    entries, miss, nodir = [], 0, []
    M = imaplib.IMAP4_SSL("imap.gmail.com", 993, timeout=60)
    try:
        M.login(user, pw)
        M.select(f'"{mc._all_mail_box(M)}"', readonly=True)
        for d, hexid in ids:
            try:
                got = _fetch_by_gmail_id(M, hexid)
            except Exception as e:
                mc.log(f"[보관함] {d} 읽기 실패: {type(e).__name__}")
                got = None
            if not got:
                miss += 1
                continue
            e = entry_from_mail(d, got[0], got[1], "전속", glossary)
            if e:
                entries.append(e)
            else:
                nodir.append(d.isoformat())
    finally:
        try:
            M.logout()
        except Exception:
            pass
    # 목록 다음 날부터 오늘까지는 제목으로 찾기
    if recent:
        start = (max(d for d, _ in ids) + timedelta(days=1)) if ids else (date.today() - timedelta(days=14))
        end = until or datetime.now(mc.KST).date()
        d = start
        while d <= end:
            if mc.is_business_day(d):
                try:
                    mails = mc.fetch_morning_mails(user, pw, d, own_address=user)
                except Exception as ex:
                    mc.log(f"[보관함] {d} 메일 찾기 실패: {type(ex).__name__}")
                    mails = {}
                for ch, m in mails.items():
                    e = entry_from_mail(d, m["subject"], m.get("text", ""), ch, glossary)
                    if e:
                        entries.append(e)
                    else:
                        nodir.append(d.isoformat())
            d += timedelta(days=1)
    store = merge(load(kv), entries)
    save(kv, store)
    steps = sum(1 for e in entries if len(e["steps"]) > 1)
    mc.log(f"[보관함] 넣음 {len(entries)}일(번호별 {steps}, 한 장 {len(entries) - steps}) · 메일 못 찾음 {miss} · "
           f"영업방향 못 찾음 {len(nodir)}" + (f" ({', '.join(nodir[:40])})" if nodir else "") + f" · 보관함 전체 {len(store['days'])}일")
    return 0


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "backfill":
        sys.exit(backfill(parse_ids(os.environ.get("ARCHIVE_IDS", ""))))
    print(__doc__)
