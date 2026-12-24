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
RULES_KEY = "owner/archive/rules.json"

# 빼는 말 목록(마감·시상·가이드·지점 운영 말 등)은 공개 리포에 두지 않는다(승현님 12/24 "목록은 보관함에").
# 실제 목록은 잠긴 곳에만: GitHub 비밀값 ARCHIVE_RULES(JSON) → 비공개 보관함 KV owner/archive/rules.json.
# 아래 기본값은 목록을 못 읽었을 때만 쓰는 아주 일반적인 말이다.
_DEFAULT_RULES = {
    "drop": r"마감|시상|실적|가이드|진척|인센티브",
    "num_para": r"%|시상|마감|진척|인센티브",
    "tag_drop": r"%|시상|마감|진척|인센티브",
    "not_direction": r"\d+(\.\d+)?\s*%|시상|마감|진척|인센티브|가이드(?!라인)",
    "cheer": r"^(화이팅|파이팅)",
    "step_drop": r"시상|가이드(?!라인)|마감|진척|인센티브",
}
_NEVER = re.compile(r"(?!x)x")   # 아무것도 안 맞는 식


def set_rules(rules):
    """빼는 말 목록을 바꾼다(KV·비밀값에서 읽은 것, 또는 시험용)."""
    global _DROP, _NUM_PARA, _TAG_DROP, _NOT_DIRECTION, _CHEER, _STEP_DROP, RULES_SOURCE
    r = {**_DEFAULT_RULES, **{k: v for k, v in (rules or {}).items() if isinstance(v, str)}}
    def c(k):
        try:
            return re.compile(r[k]) if r[k] else _NEVER
        except re.error:
            return re.compile(_DEFAULT_RULES[k])
    _DROP, _NUM_PARA, _TAG_DROP = c("drop"), c("num_para"), c("tag_drop")
    _NOT_DIRECTION, _CHEER, _STEP_DROP = c("not_direction"), c("cheer"), c("step_drop")


def _env_rules():
    raw = os.environ.get("ARCHIVE_RULES", "").strip()
    if not raw:
        return None
    try:
        r = json.loads(raw)
        return r if isinstance(r, dict) else None
    except ValueError:
        return None


set_rules(_env_rules())


def load_rules(kv):
    """비밀값이 있으면 그걸 쓰고 보관함(KV)에도 사본을 둔다. 없으면 보관함에서 읽는다. 로그엔 출처만."""
    import urllib.parse
    env = _env_rules()
    requests, auth, base = kv
    url = f"{base}/{urllib.parse.quote(RULES_KEY, safe='')}"
    if env:
        set_rules(env)
        try:
            requests.put(url, headers={**auth, "Content-Type": "application/octet-stream"},
                         data=json.dumps(env, ensure_ascii=False).encode("utf-8"), timeout=60)
        except Exception:
            pass
        return "비밀값"
    try:
        r = requests.get(url, headers=auth, timeout=60)
        if r.status_code == 200:
            set_rules(json.loads(r.content.decode("utf-8")))
            return "보관함"
    except Exception:
        pass
    got = _draft_rules()   # 처음 한 번: 승현님 Gmail 임시보관함의 목록 초안을 읽어 보관함(KV)으로 옮긴다
    if got:
        set_rules(got)
        try:
            requests.put(url, headers={**auth, "Content-Type": "application/octet-stream"},
                         data=json.dumps(got, ensure_ascii=False).encode("utf-8"), timeout=60)
            return "임시보관함 초안 → 보관함에 저장"
        except Exception:
            return "임시보관함 초안"
    return "기본값"


RULES_DRAFT_SUBJECT = "ARCHIVE-RULES"


def _draft_rules():
    """Gmail 임시보관함에서 제목 ARCHIVE-RULES 초안을 찾아 목록(JSON)을 읽는다. 내용은 로그에 안 남긴다."""
    import email
    import imaplib
    user = os.environ.get("MAIL_USERNAME", "").strip()
    pw = re.sub(r"\s+", "", os.environ.get("MAIL_APP_PASSWORD", ""))
    if not (user and pw):
        return None
    try:
        M = imaplib.IMAP4_SSL("imap.gmail.com", 993, timeout=60)
        M.login(user, pw)
        try:
            box = None
            for raw in M.list()[1] or []:
                line = raw.decode("utf-8", "replace")
                if "\\Drafts" in line:
                    box = line.rsplit(' "/" ', 1)[-1].strip()
                    break
            if not box or M.select(box, readonly=True)[0] != "OK":
                return None
            typ, data = M.search(None, "SUBJECT", RULES_DRAFT_SUBJECT)
            ids = (data[0] or b"").split() if typ == "OK" else []
            if not ids:
                return None
            typ, msg = M.fetch(ids[-1], "(RFC822)")
            m = email.message_from_bytes(msg[0][1])
            part = next((x for x in m.walk() if x.get_content_type() == "text/plain"), m)
            text = part.get_payload(decode=True).decode(part.get_content_charset() or "utf-8", "replace")
            j = text[text.find("{"): text.rfind("}") + 1]
            r = json.loads(j)
            return r if isinstance(r, dict) else None
        finally:
            try:
                M.logout()
            except Exception:
                pass
    except Exception:
        return None

_KEEP = re.compile(r"영업\s*방향|영업\s*포인트|이슈|액션|타겟|화법|상품|판매|절판|담보|치료비|수술비|보장|리모델링|신상품|개정|U/?W|어프로치")
# 옛(강남 시절) 메일: '■ 소제목', '(이슈활용 및 액션플랜)' 같은 줄로 나뉜다
_OLD_HEAD = re.compile(r"^\s*(?:■|□|◆|▣|【|★|#)\s*(.+?)\]?】?\s*$|^\s*\(([^()]{3,30})\)\s*$|^\s*[\[(]([^\])]{2,12})[\])]\s*(.*)$")
# 소제목이 하나도 없는 날: 영업 얘기 문단만 고른다(마감·시상 숫자 문단은 뺌)
_SALES_PARA = re.compile(r"영업\s*(꺼리|방향|포인트)|영방|담보|치료비|수술비|진단비|일당|절판|신상품|상품|화법|리모델링|어프로치|보장|가입|고객|한도|보험료")
_GENERIC_TITLE = re.compile(r"^(이슈\s*활용|액션\s*플랜|영업\s*방향|영업\s*포인트|이슈활용 및 액션플랜)\s*$|이슈활용|액션플랜")


def _old_sections(text):
    secs, cur = [], ("", [])
    for line in (text or "").splitlines():
        s = line.rstrip()
        m = _OLD_HEAD.match(s)
        if m and len(s.strip()) <= 40:
            secs.append(cur)
            cur = ((m.group(1) or m.group(2) or " ".join(x for x in (m.group(3), m.group(4)) if x) or "").strip(), [])
            continue
        if mc._SIGN.search(s.strip()):
            secs.append(cur)
            cur = ("__end__", [])
            continue
        cur[1].append(s)
    secs.append(cur)
    return [(h, ls) for h, ls in secs if h and h != "__end__"]


def _untable(text):
    """메일 속 표(| … |) 줄은 칸 선을 지우고, 한 줄에 붙은 ①②③은 줄을 나눈다."""
    out = []
    for line in (text or "").splitlines():
        s = line.strip()
        if s.startswith("|"):
            s = re.sub(r"\s*\|\s*", " ", s).strip()
            if not s:
                continue
            s = re.sub(r"\s*([①②③④⑤⑥⑦⑧⑨])\s*", lambda m: "\n" + m.group(1) + " ", s).strip()
            out.extend(x.strip() for x in s.split("\n") if x.strip())
        else:
            out.append(line)
    return "\n".join(out)


def sales_sentences(text):
    """소제목이 영업 얘기가 아닌 날: 문단을 문장으로 나눠 영업 얘기 문장만 고른다(마감·시상 문장은 뺌). 원래 순서대로 문단 단위로 묶는다."""
    out = []
    for p in mc.bullets(_untable(text or "")) or join_lines((text or "").splitlines()):
        for para in join_lines(re.split(r"\n+", p)) if "\n" in p else [p]:
            sents = [x.strip() for x in re.split(r"(?<=[.!?])\s+", para) if x.strip()]
            kept = [x for x in sents if _SALES_PARA.search(x) and not _NUM_PARA.search(x) and not _NOT_DIRECTION.search(x)]
            if kept:
                out.append(" ".join(kept))
    return out


def direction_text(text):
    """메일 본문 → (소제목, 영업방향 본문). 지금 메일(1. 2. 3.)과 옛 메일(■, (소제목)) 둘 다."""
    secs = [(h, ls) for h, ls in mc.split_sections(text or "") if h]
    picked = [(h, ls) for h, ls in secs if mc._DIRECTION.search(h)]
    if not picked:
        picked = [(h, ls) for h, ls in secs if not _DROP.search(h)]
    if not picked:
        old = _old_sections(text)
        picked = [(h, ls) for h, ls in old if _KEEP.search(h) and not _DROP.search(h)]
        if not picked:   # '# 아침열기 메시지'처럼 소제목이 영업 얘기가 아니면 영업 문단만
            loose = "\n".join("\n".join(ls) for h, ls in old if not _DROP.search(h)) if old else text
            if len(re.findall(r"^\s*[①②③④⑤⑥⑦⑧⑨]", loose or "", re.M)) >= 2:   # 번호 항목이면 항목별로 걸러 쓴다
                return "", _untable(loose).strip()
            return "", "\n".join("- " + p for p in sales_sentences(loose))
    head = re.sub(r"^.*?(영업\s*방향|영업\s*포인트)\s*[:：]?\s*", "", picked[0][0]).strip() or picked[0][0]
    body = _untable("\n".join("\n".join(ls) for _, ls in picked)).strip()
    return head, body


def _clean(s):
    return re.sub(r"\s+", " ", (s or "").replace("\u00a0", " ")).strip()


def _ok_line(s):
    s = _clean(s)
    return s and not re.fullmatch(r"[|\s\-–—=_*]+", s)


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




def keep_direction(lines):
    """문장 단위로 마감·시상·가이드·응원 문장을 뺀다. 남은 문장만 원래 순서대로."""
    out = []
    for l in lines:
        sents = re.split(r"(?<=[.!?])\s+", l)
        kept = [x.strip() for x in sents if x.strip() and not _NOT_DIRECTION.search(x) and not _CHEER.search(x.strip())]
        t = " ".join(kept).strip()
        if len(t) >= 6:
            out.append(t)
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
        steps, used = [], set()
        for x in st["steps"]:
            if _STEP_DROP.search(x["head"]):
                continue
            hd, notes0 = _clean(x["head"]), join_lines(x["notes"])
            if " - " in hd and len(hd) > 12:   # 표 칸 '① 제목 - 설명'은 제목과 설명으로 나눈다
                hd, rest = hd.split(" - ", 1)
                notes0 = [rest] + notes0
            notes = keep_direction(notes0)
            points = keep_direction([_clean(p) for p in x["points"] if _ok_line(p)])
            if not (notes or points or hd):
                continue
            steps.append({"no": x["no"], "head": hd, "notes": notes, "points": points,
                          "terms": [list(t) for t in mc.easy_terms(" ".join([hd] + notes + points), glossary, skip=used)]})
            used.update(t[0] for t in steps[-1]["terms"])
        intro = keep_direction(join_lines(st["intro"]))
        closing = keep_direction(join_lines(st["closing"]))
        if not steps:
            return None
    else:   # 번호가 없는 날: 한 장(원문 문단 그대로)
        pts = keep_direction([_clean(p) for p in mc.bullets(body) if _ok_line(p)])
        if not pts:
            return None
        steps = [{"no": "", "head": _clean(head) or tag or "오늘의 영업방향", "notes": [], "points": pts,
                  "terms": [list(t) for t in mc.easy_terms(" ".join(pts), glossary)]}]
        intro, closing = [], []
    title = _clean(head)
    if not title or _GENERIC_TITLE.search(title):
        title = " · ".join(s["head"] for s in steps if s["head"])[:80] or tag or "오늘의 영업방향"
    return {"date": day.strftime("%Y-%m-%d"), "label": mc.day_label(day), "channel": channel,
            "title": title, "tag": _clean(tag), "intro": intro[:4], "closing": closing[:3], "steps": steps,
            "quotes": [q for q in (_clean(q) for q in mc._QUOTE.findall(body)) if len(q) >= 12 and ("고객" in q or "님" in q)][:3]}


def merge(store, entries, drop=()):
    """같은 날짜·채널은 새것으로 바꾸고 최신 날짜가 앞에 오게. drop: 새 기준으로 영업방향이 없는 (날짜, 채널)은 옛 카드를 지운다."""
    days = {(d.get("date"), d.get("channel", "전속")): d for d in (store or {}).get("days", []) if isinstance(d, dict)}
    for k in drop:
        days.pop(k, None)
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
    kv = _kv()
    if not kv:
        mc.log("[보관함] 앱 보관함 설정 없음 → 생략")
        return False
    mc.log(f"[보관함] 빼는 말 목록: {load_rules(kv)}")
    entries = [entry_from_mail(day, m["subject"], m.get("text", ""), ch) for ch, m in mails.items()]
    entries = [e for e in entries if e]
    if not entries:
        mc.log("[보관함] 영업방향 부분을 찾지 못해 보관함에 안 넣음")
        return False
    store = merge(load(kv), entries)
    save(kv, store)
    mc.log(f"[보관함] {day:%m/%d} 아침열기 {len(entries)}건 넣음(전체 {len(store['days'])}일)")
    if os.environ.get("OBSIDIAN_DAILY", "0").strip() == "1":
        try:
            mail_obsidian_day(store, day)
        except Exception as e:
            mc.log(f"[보관함] 옵시디언 하루 묶음 메일 실패(카드는 계속): {type(e).__name__}")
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
    mc.log(f"[보관함] 빼는 말 목록: {load_rules(kv)}")
    glossary = mc.load_glossary()
    entries, miss, nodir, gone = [], 0, [], []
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
                gone.append((d.isoformat(), "전속"))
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
                        gone.append((d.isoformat(), ch))
            d += timedelta(days=1)
    store = merge(load(kv), entries, drop=gone)
    save(kv, store)
    steps = sum(1 for e in entries if len(e["steps"]) > 1)
    mc.log(f"[보관함] 넣음 {len(entries)}일(번호별 {steps}, 한 장 {len(entries) - steps}) · 메일 못 찾음 {miss} · "
           f"영업방향 못 찾음 {len(nodir)}" + (f" ({', '.join(nodir[:80])})" if nodir else "") + f" · 보관함 전체 {len(store['days'])}일")
    return 0


OBSIDIAN_DAY_SUBJECT = "옵시디언 하루"   # 승현님 Google Apps Script가 이 제목 메일의 첨부를 드라이브 보관함 폴더에 붙인다


def _mail_zip(subject, body, data, filename):
    """zip 한 개를 승현님 메일(MAIL_TO, 없으면 보내는 주소)로만 보낸다."""
    import smtplib
    from email.header import Header
    from email.mime.application import MIMEApplication
    from email.mime.multipart import MIMEMultipart
    from email.mime.text import MIMEText
    user = os.environ.get("MAIL_USERNAME", "").strip()
    pw = re.sub(r"\s+", "", os.environ.get("MAIL_APP_PASSWORD", ""))
    to = os.environ.get("MAIL_TO", "").strip() or user
    if not (user and pw):
        return False
    msg = MIMEMultipart()
    msg["Subject"] = Header(f"{mc.SELF_PREFIX} {subject}", "utf-8")
    msg["From"], msg["To"] = user, to
    msg.attach(MIMEText(body, "plain", "utf-8"))
    att = MIMEApplication(data, _subtype="zip")
    att.add_header("Content-Disposition", "attachment", filename=filename)
    msg.attach(att)
    with smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=60) as smtp:
        smtp.login(user, pw)
        smtp.sendmail(user, [to], msg.as_string())
    return True


def mail_obsidian_day(store, day):
    """매일(승현님 12/24 '매일 붙게 해줘'): 그날 파일 + 담보·주제 모음·처음 읽기를 zip으로 메일. 실패해도 카드는 그대로."""
    import obsidian_export as ox
    files = ox.day_bundle(store, day.strftime("%Y-%m-%d"))
    if not any(k.startswith("날짜/") for k in files):
        return False
    ok = _mail_zip(f"{OBSIDIAN_DAY_SUBJECT} {day:%Y-%m-%d}", "옵시디언 보관함에 붙일 그날 아침열기와 갱신된 모음 페이지입니다(자동으로 드라이브 보관함 폴더에 붙습니다).",
                   ox.to_zip(files), f"obsidian_day_{day:%Y%m%d}.zip")
    if ok:
        mc.log(f"[보관함] 옵시디언 하루 묶음 메일 보냄: 파일 {len(files)}개")
    return ok


def export():
    """보관함 → 옵시디언 폴더 zip → 승현님 메일(MAIL_TO, 없으면 보내는 주소)로만 보낸다. 리포·로그엔 개수만."""
    import obsidian_export as ox
    kv = _kv()
    if not kv:
        mc.log("[보관함] 메일·보관함 설정 없음 → 생략")
        return 1
    store = load(kv)
    files = ox.build(store)
    data = ox.to_zip(files)
    today = datetime.now(mc.KST).strftime("%Y%m%d")
    if not _mail_zip(f"옵시디언용 보관함 {len(store.get('days', []))}일 ({today})",
                     "신단장의 아침열기 보관함을 옵시디언 폴더로 묶은 파일입니다. 압축을 풀고 옵시디언에서 '폴더를 보관소로 열기'로 여시면 됩니다.",
                     data, f"obsidian_achim_{today}.zip"):
        mc.log("[보관함] 메일·보관함 설정 없음 → 생략")
        return 1
    mc.log(f"[보관함] 옵시디언 묶음 메일 보냄: {len(store.get('days', []))}일, 파일 {len(files)}개, {len(data) // 1024}KB")
    return 0


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "export":
        sys.exit(export())
    if len(sys.argv) > 1 and sys.argv[1] == "backfill":
        sys.exit(backfill(parse_ids(os.environ.get("ARCHIVE_IDS", ""))))
    print(__doc__)
