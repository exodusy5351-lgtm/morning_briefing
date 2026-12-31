# -*- coding: utf-8 -*-
"""아침열기 카드: 아침열기 메일의 '영업방향'으로 이슈·제안·화법 카드를 만든다 (전속/GA 구분).

흐름 (2026-12-22 승현님: "쓰는 날은 보낸 뒤 바로 새로 띄우고, 안 쓰는 날은 전날 것을 계속 보여 주자")
  0) 카드 날짜 = 아침열기 메일을 보낸 날. 보통 8:30~9:00에 보내므로 평일 8:50·9:10·9:30·10:00·11:00에 본다
     (GitHub 예약이 늦거나 빠지는 날이 있어 여러 번). 그날 메일이 없으면 아무것도 안 만들고,
     앱은 보관함의 가장 최근 카드(전날 것)를 그대로 보여 준다.
     같은 메일로는 한 번만 만들고(보관함의 출처 표시로 확인), 새 메일(예: GA)이 오면 그날 카드를 다시 만든다.
  1) 승현님 Gmail(MAIL_USERNAME, 앱 비밀번호 MAIL_APP_PASSWORD)에서 그날 카드용 "아침열기" 메일을 IMAP으로 읽는다.
     - 제목에 [GA]가 있으면 GA 카드, 아니면 전속 카드. 모닝브리핑이 보낸 메일([모닝브리핑])은 뺀다.
     - 같은 날 여러 통이면 회사 주소에서 온 마지막 것(없으면 마지막 것)을 쓴다.
  2) 본문에서 '영업방향' 부분만 떼어 쓴다. 마감 가이드·시상·실적 숫자는 카드에도, 구글 AI에도 넘기지 않는다.
  3) 카드를 만든다. 기본은 '번호별'(표지 + 영업방향의 ①②③④를 한 장씩, 원문 문장 그대로 + 쉬운 풀이).
     ①② 번호가 없는 날은 한 장(1매형: ★ 한 줄·오늘의 흐름·고객 화법·오늘 할 일).
     MORNING_CARD_LAYOUT=one이면 늘 한 장, multi면 예전 4장(표지·이슈·제안·고객 화법).
     MORNING_CARD_AI=1이면 구글 AI(카드 전용 키)로 문구를 다듬고, 숫자·담보명이 원문에 없으면 그 줄을 뺀다.
  4) PNG로 찍어 승현님 Gmail로 보내고, 앱 보관함(비공개 KV)의 승현님 전용 칸(owner/cards/)에 올린다.
  5) 영업방향에서 찾은 주제 이름만 sales_focus.json에 적는다(다음 새벽 기사 검색에 반영, 원문 없음).

공개 리포·공개 로그 원칙: 아침열기 원문·카드 문구는 커밋하지도, 로그에 찍지도 않는다. 로그에는 장수·상태만.
"""
import email
import hashlib
import html
import imaplib
import json
import os
import re
import sys
from datetime import date, datetime, time, timedelta, timezone
from email.header import decode_header, make_header
from email.utils import parseaddr, parsedate_to_datetime

import card_news as cn

KST = timezone(timedelta(hours=9))
SUBJECT_KEY = "아침열기"
SELF_PREFIX = "[모닝브리핑]"            # 이 앱이 보낸 메일(초안·카드)은 읽지 않는다
FORWARD = re.compile(r"^\s*(FW|FWD|RE|전달|답장|회신)\s*[:：]|\.eml\s*$", re.I)   # 옛 아침열기를 전달한 메일은 쓰지 않음
GA_MARK = re.compile(r"\[\s*GA\s*\]|GA\s*용|\(GA\)", re.I)
MAX_BODY_BYTES = 400_000               # 본문 글자 부분만, 첨부(영상·PPT)는 받지 않는다
FOOTNOTE = "※ 영업단 내부 교육용 · 고객 배포·외부 공유 금지 · 금액·담보는 아침열기 원문 기준"
CARD_LAYOUT = os.environ.get("MORNING_CARD_LAYOUT", "steps").strip() or "steps"   # steps = 표지+①②③④ 한 장씩(기본, 번호가 없으면 one) · one = 한 장 · multi = 표지+3장(예전)
OWNER_PREFIX = "owner/cards/"          # 앱 보관함에서 승현님 코드로만 열리는 칸
MONTHS = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()
OPEN_HOUR = 6                          # 카드가 열리는 시각(KST) — 이 시각 전에 온 메일까지 그날 카드
LOOKBACK_DAYS = 10                     # 연휴 뒤에도 마지막 아침열기를 찾게
CHANNEL_FILE = {"전속": "j", "GA": "g"}


def log(msg):
    print(msg, flush=True)


# =========================================================================
# 1. Gmail(IMAP)에서 오늘 아침열기 메일 읽기
# =========================================================================
def _dec(value):
    try:
        return str(make_header(decode_header(value or "")))
    except Exception:
        return value or ""


def _tokens(data):
    """IMAP 응답(괄호 목록·따옴표 글자·{n} 리터럴) → 중첩 리스트"""
    i, n = 0, len(data)

    def parse():
        nonlocal i
        out = []
        while i < n:
            c = data[i:i + 1]
            if c in (b" ", b"\r", b"\n"):
                i += 1
            elif c == b"(":
                i += 1
                out.append(parse())
            elif c == b")":
                i += 1
                return out
            elif c == b'"':
                i += 1
                buf = bytearray()
                while i < n and data[i:i + 1] != b'"':
                    if data[i:i + 1] == b"\\":
                        i += 1
                    buf += data[i:i + 1]
                    i += 1
                i += 1
                out.append(bytes(buf).decode("utf-8", "replace"))
            elif c == b"{":
                j = data.index(b"}", i)
                size = int(data[i + 1:j])
                i = j + 1
                while data[i:i + 1] in (b"\r", b"\n"):
                    i += 1
                out.append(data[i:i + size].decode("utf-8", "replace"))
                i += size
            else:
                j = i
                while j < n and data[j:j + 1] not in (b" ", b"(", b")", b"\r", b"\n"):
                    j += 1
                tok = data[i:j].decode("ascii", "replace")
                out.append(None if tok.upper() == "NIL" else tok)
                i = j
        return out
    return parse()


def _flatten_fetch(resp):
    buf = b""
    for part in resp or []:
        if isinstance(part, tuple):
            buf += part[0] + b"\r\n" + part[1]
        elif isinstance(part, bytes):
            buf += part
    return buf


def _find_bodystructure(tree):
    if isinstance(tree, list):
        for k, v in enumerate(tree):
            if isinstance(v, str) and v.upper() == "BODYSTRUCTURE" and k + 1 < len(tree):
                return tree[k + 1]
            r = _find_bodystructure(v)
            if r is not None:
                return r
    return None


def text_parts(bs, prefix=""):
    """BODYSTRUCTURE → [(부분번호, 'text/plain', charset, encoding, 첨부여부)]"""
    out = []
    if not isinstance(bs, list) or not bs:
        return out
    if isinstance(bs[0], list):   # multipart: 앞쪽 리스트들이 하위 부분
        k = 0
        for child in bs:
            if not isinstance(child, list):
                break
            k += 1
            out += text_parts(child, f"{prefix}{k}.")
        return out
    num = prefix[:-1] if prefix else "1"
    mtype = f"{(bs[0] or '').lower()}/{(bs[1] or '').lower()}"
    params = bs[2] if len(bs) > 2 and isinstance(bs[2], list) else []
    charset = ""
    for a, b in zip(params[::2], params[1::2]):
        if isinstance(a, str) and a.lower() == "charset":
            charset = b or ""
    encoding = (bs[5] or "7bit").lower() if len(bs) > 5 and isinstance(bs[5], str) else "7bit"
    attach = any(isinstance(x, list) and x and isinstance(x[0], str) and x[0].lower() == "attachment" for x in bs[7:])
    out.append((num, mtype, charset, encoding, attach))
    return out


def decode_part(raw, encoding, charset):
    import base64
    import quopri
    if encoding == "base64":
        raw = base64.b64decode(re.sub(rb"[^A-Za-z0-9+/=]", b"", raw) + b"===")
    elif encoding == "quoted-printable":
        raw = quopri.decodestring(raw)
    cs = (charset or "utf-8").lower()
    if cs in ("ks_c_5601-1987", "euc-kr", "ks_c_5601", "korean"):
        cs = "cp949"
    try:
        return raw.decode(cs, "replace")
    except LookupError:
        return raw.decode("utf-8", "replace")


def html_to_text(h):
    h = re.sub(r"(?is)<(script|style).*?</\1>", "", h)
    h = re.sub(r"(?i)<br\s*/?>", "\n", h)
    h = re.sub(r"(?i)</(p|div|li|tr|h\d)>", "\n", h)
    h = re.sub(r"<[^>]+>", "", h)
    return html.unescape(h).replace("\xa0", " ")


# =========================================================================
# 0. 카드가 열리는 날 정하기 (주말·공휴일 건너뜀)
# =========================================================================
_HOLIDAYS = {}


def is_holiday(d):
    """한국 공휴일(대체공휴일 포함). holidays 패키지가 없으면 주말만 본다."""
    if d.year not in _HOLIDAYS:
        try:
            import holidays
            _HOLIDAYS[d.year] = set(holidays.KR(years=d.year).keys())
        except Exception:
            _HOLIDAYS[d.year] = set()
    return d in _HOLIDAYS[d.year]


def is_business_day(d):
    return d.weekday() < 5 and not is_holiday(d)


def show_day_for(when):
    """메일(또는 지금) 시각 → 카드 날짜 = 그 시각의 한국 날짜(보낸 날 바로 띄움)"""
    return when.astimezone(KST).date()


def day_label(d):
    return f"{d.month}/{d.day}({'월화수목금토일'[d.weekday()]})"


def _all_mail_box(M):
    typ, boxes = M.list()
    for b in boxes or []:
        line = b.decode("utf-8", "replace") if isinstance(b, bytes) else str(b)
        if "\\All" in line:
            m = re.search(r'"([^"]+)"\s*$', line) or re.search(r"(\S+)\s*$", line)
            if m:
                return m.group(1)
    return "INBOX"


def _scan_headers(M, uids, chunk=150):
    """UID 묶음으로 제목·보낸이·날짜 머리만 읽는다 → [(uid, header)]"""
    out = []
    for i in range(0, len(uids), chunk):
        part = uids[i:i + chunk]
        typ, resp = M.uid("FETCH", b",".join(part), "(UID BODY.PEEK[HEADER.FIELDS (SUBJECT FROM DATE)])")
        for p in resp or []:
            if not isinstance(p, tuple):
                continue
            m = re.search(rb"UID (\d+)", p[0] or b"")
            if m:
                out.append((m.group(1), email.message_from_bytes(p[1] or b"")))
    return out


def pick_mails(headers, target, own_address=None):
    """머리 목록 → 카드 열리는 날이 target인 아침열기 메일 {채널: info} (내용은 아직 안 읽음)"""
    found = {}
    for uid, hdr in headers:
        subject = _dec(hdr.get("Subject", "")).strip()
        if SUBJECT_KEY not in subject or subject.startswith(SELF_PREFIX) or FORWARD.search(subject):
            continue
        try:
            when = parsedate_to_datetime(hdr.get("Date")).astimezone(KST)
        except Exception:
            continue
        if show_day_for(when) != target:
            continue
        sender = parseaddr(_dec(hdr.get("From", "")))[1].lower()
        channel = "GA" if GA_MARK.search(subject) else "전속"
        from_self = bool(own_address) and sender == own_address.lower()
        prev = found.get(channel)
        # 회사 주소에서 보낸 최종본을 우선, 같은 조건이면 나중 것
        if prev and (prev["from_self"] < from_self or (prev["from_self"] == from_self and prev["when"] > when)):
            continue
        found[channel] = {"uid": uid, "subject": subject, "when": when, "from_self": from_self}
    return found


def fetch_morning_mails(user, password, target, own_address=None, max_scan=1500):
    """카드가 target 날 열릴 아침열기 메일 → {채널: {"subject", "text", "when", ...}} (메일 내용은 로그에 안 찍음)"""
    M = imaplib.IMAP4_SSL("imap.gmail.com", 993, timeout=60)
    try:
        M.login(user, password)
        box = _all_mail_box(M)
        M.select(f'"{box}"', readonly=True)
        start = target - timedelta(days=LOOKBACK_DAYS)
        since = f"{start.day:02d}-{MONTHS[start.month - 1]}-{start.year}"
        # 임시보관함(초안)은 빼고 본다 — 2026-12-31: 1/1용 '[영업방향] 아침열기' 초안이 12/31 카드로 잘못 쓰였음
        typ, data = M.uid("SEARCH", None, "SINCE", since, "UNDRAFT")
        uids = (data[0] or b"").split()[-max_scan:]
        found = pick_mails(_scan_headers(M, uids), target, own_address)
        for channel, info in found.items():
            info["text"] = _fetch_text(M, info["uid"])
        return found
    finally:
        try:
            M.logout()
        except Exception:
            pass


# 지난 하루 다시 만들기(2027-01-01 승현님: 12/31 아침열기를 개인메일로 안 보내 카드가 엉뚱하게 만들어짐 → 회사메일에서 전달한 원본으로 다시)
_ORIG_DATE = re.compile(r"Date\W{0,4}[:：]\s*(\d{4})-(\d{1,2})-(\d{1,2})\s+(\d{1,2}):(\d{2})")
_FW_PREFIX = re.compile(r"^\s*((FW|FWD|전달)\s*[:：]\s*)+", re.I)


def original_sent(text):
    """전달 메일 본문의 'Original Message … Date : 2026-12-31 08:41' → 원래 보낸 시각(KST). 없으면 None"""
    head = text or ""
    i = head.find("Original Message")
    if i < 0:
        return None
    m = _ORIG_DATE.search(head[i:i + 1500])
    if not m:
        return None
    y, mo, d, hh, mm = (int(x) for x in m.groups())
    try:
        return datetime(y, mo, d, hh, mm, tzinfo=KST)
    except ValueError:
        return None


def redo_mail(subject, text, day, uid=""):
    """메일 하나 → {채널: info}. 전달 메일이면 앞의 FW:를 떼고 원래 보낸 시각을 쓴다(없으면 그날 9:00)."""
    subject = _FW_PREFIX.sub("", subject or "").strip()
    when = original_sent(text) or datetime.combine(day, time(9, 0), tzinfo=KST)
    channel = "GA" if GA_MARK.search(subject) else "전속"
    return {channel: {"uid": uid, "subject": subject, "when": when, "from_self": False, "text": text}}


def fetch_mail_by_id(user, password, hexid, day):
    """Gmail 메일 ID(16진수) 하나로 그날 카드용 메일을 읽는다(내용은 로그에 안 찍음)."""
    M = imaplib.IMAP4_SSL("imap.gmail.com", 993, timeout=60)
    try:
        M.login(user, password)
        M.select(f'"{_all_mail_box(M)}"', readonly=True)
        typ, data = M.uid("SEARCH", None, "X-GM-MSGID", str(int(hexid, 16)))
        uids = (data[0] or b"").split() if data else []
        if not uids:
            return {}
        uid = uids[-1]
        hdr = dict(_scan_headers(M, [uid])).get(uid)
        subject = _dec(hdr.get("Subject", "")).strip() if hdr is not None else ""
        return redo_mail(subject, _fetch_text(M, uid), day, uid=hexid)
    finally:
        try:
            M.logout()
        except Exception:
            pass


def source_key(mails):
    """어느 메일로 만들었는지 표시(내용 없음): 채널·메일 번호·보낸 시각의 해시"""
    raw = "|".join(f"{ch}:{(m.get('uid') or b'').decode() if isinstance(m.get('uid'), bytes) else m.get('uid')}:"
                   f"{m['when'].isoformat() if m.get('when') else ''}" for ch, m in sorted(mails.items()))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]


def _fetch_text(M, uid):
    typ, resp = M.uid("FETCH", uid, "(BODYSTRUCTURE)")
    bs = _find_bodystructure(_tokens(_flatten_fetch(resp)))
    parts = [p for p in text_parts(bs) if not p[4] and p[1] in ("text/plain", "text/html")]
    parts.sort(key=lambda p: p[1] != "text/plain")
    for num, mtype, charset, enc, _ in parts[:2]:
        typ, resp = M.uid("FETCH", uid, f"(BODY.PEEK[{num}]<0.{MAX_BODY_BYTES}>)")
        raw = next((p[1] for p in resp or [] if isinstance(p, tuple)), b"")
        text = decode_part(raw, enc, charset)
        if mtype == "text/html":
            text = html_to_text(text)
        if len(text.strip()) > 50:
            return text
    return ""


# =========================================================================
# 2. 영업방향 부분만 떼기 (실적·시상은 버림)
# =========================================================================
# 큰 소제목은 '1. 2. 3.' 번호 줄만 본다(영업방향 안의 ①②·■ 같은 작은 항목에서 자르지 않게)
_HEAD_RE = re.compile(r"^\s*\d{1,2}\s*[.)]\s*(\S.*)$")
_DIRECTION = re.compile(r"영업\s*방향|영업\s*포인트|타겟|화법|상품\s*포인트|판매\s*포인트")
_DROP = re.compile(r"마감|시상|실적|가이드|KPI|랭크|진척|목표\s*달성|도입|활동\s*관리")
_SIGN = re.compile(r"(드림|올림)\s*$|^\s*(오늘도|이번\s*주).{0,20}(화이팅|파이팅|붙여)")


def split_sections(text):
    """번호 소제목(1. 2. 3.) 단위로 나눈다 → [(소제목, [줄])]"""
    secs, cur = [], ("", [])
    for line in text.splitlines():
        s = line.rstrip()
        m = _HEAD_RE.match(s)
        if m and len(s.strip()) <= 70 and not s.strip().startswith("-"):
            secs.append(cur)
            cur = (m.group(1).strip(), [])
            continue
        if _SIGN.search(s.strip()):
            secs.append(cur)
            cur = ("__end__", [])
            continue
        cur[1].append(s)
    secs.append(cur)
    return [(h, ls) for h, ls in secs if h != "__end__" and (h or any(x.strip() for x in ls))]


def direction_section(text):
    """→ (소제목, 본문) — 영업방향 부분. 없으면 실적·시상 부분을 뺀 나머지 소제목들."""
    secs = split_sections(text or "")
    picked = [(h, ls) for h, ls in secs if h and _DIRECTION.search(h)]
    if not picked:
        picked = [(h, ls) for h, ls in secs if h and not _DROP.search(h)]
    if not picked:
        return "", ""
    head = re.sub(r"^.*?(영업\s*방향|영업\s*포인트)\s*[:：]?\s*", "", picked[0][0]).strip() or picked[0][0]
    body = "\n".join("\n".join(ls) for _, ls in picked).strip()
    return head, body


def subject_tagline(subject):
    """'[필독] 아침열기 (12/17, 목) ※ 한 줄' → '한 줄'"""
    m = re.search(r"※\s*(.+)$", subject or "")
    return m.group(1).strip() if m else ""


# =========================================================================
# 3. 카드 내용 만들기 (규칙: 원문 문장을 줄여 씀 · AI: 다듬은 뒤 원문 대조)
# =========================================================================
_QUOTE = re.compile(r"[\"“]([^\"”]{8,400})[\"”]", re.S)
_BENEFIT = re.compile(r"[‘'「]([^’'」]{3,40}(?:치료비|진단비|수술비|일당|입원비|담보|특약|보장|지원금|생활비))[’'」]")
_BENEFIT_WORDS = ("치료비", "진단비", "수술비", "일당", "담보", "특약", "보장", "지급")


def bullets(body):
    """'- ' 문단 단위로 묶는다 → [문단]"""
    out, cur = [], []
    for line in body.splitlines():
        s = line.strip()
        if not s:
            continue
        if s.startswith(("-", "·", "•", "○", "▷")):
            if cur:
                out.append(" ".join(cur))
            cur = [s.lstrip("-·•○▷ ").strip()]
        else:
            cur.append(s)
    if cur:
        out.append(" ".join(cur))
    return [re.sub(r"\s+", " ", b).strip() for b in out if len(b.strip()) >= 6]


def sentences(text):
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+|(?<=다\.)|(?<=요\.)", text) if len(s.strip()) >= 4]


def split_title(t, maxlen=15):
    t = re.sub(r"\s+", " ", (t or "").strip()).rstrip(".")
    if "," in t:
        a, b = t.split(",", 1)
        return a.strip() + ",", b.strip()
    if len(t) <= maxlen:
        return t, ""
    words = t.split(" ")
    best = (99, t, "")
    for i in range(1, len(words)):
        a, b = " ".join(words[:i]), " ".join(words[i:])
        best = min(best, (abs(len(a) - len(b)), a, b))
    return best[1], best[2]


def customer_quote(body):
    qs = [re.sub(r"\s+", " ", q).strip() for q in _QUOTE.findall(body)]
    qs = [q for q in qs if "고객" in q or "님" in q or len(q) > 25] or qs
    return max(qs, key=len) if qs else ""


def benefits_in(body):
    names = []
    for m in _BENEFIT.finditer(body):
        n = re.sub(r"\s+", " ", m.group(1)).strip()
        if n not in names:
            names.append(n)
    return names[:3]


_ISSUE_WORDS = ("결국", "지금", "때문", "인상", "축소", "중지", "시작", "늘어", "낫는", "치료", "보험료", "손해율", "부담", "급증",
                "바뀌", "달라", "1월", "내년", "올해", "환자", "비용")
_SKIP_LEAD = re.compile(r"^(제가|요즘|오늘\s*고객|이렇게|그러면서)")


def _issue_point(paragraph):
    """이슈 문단 → 결론에 가까운 마지막 문장을 굵게, 바로 앞 문장을 설명으로"""
    ss = sentences(paragraph)
    if not ss:
        return {"head": cn._shorten(paragraph, 70), "body": ""}
    return {"head": cn._shorten(ss[-1], 70), "body": cn._shorten(ss[-2], 90) if len(ss) > 1 else ""}


def _issue_score(paragraph):
    return sum(w in paragraph for w in _ISSUE_WORDS) + (2 if re.search(r"\d", paragraph) else 0) - (3 if _SKIP_LEAD.match(paragraph) else 0)


def _offer_points(paragraphs, bens):
    """담보 이름·보장·지급이 들어간 문장만 골라 제안 칸으로"""
    out = []
    for b in paragraphs:
        for x in sentences(b):
            if any(n in x for n in bens) or any(w in x for w in ("보장합니다", "지급합니다", "보장해", "지급해", "나옵니다")):
                out.append({"head": cn._shorten(x, 95), "body": ""})
    return out[:3]


def rule_spec(channel, subject, head, body):
    """AI 없이 원문 문장만으로 카드 4장 내용을 만든다."""
    bl = bullets(body)
    quote = customer_quote(body)
    bens = benefits_in(body)
    title = head or subject_tagline(subject) or "오늘의 영업방향"
    t1, t2 = split_title(title)
    is_talk = lambda b: bool(quote) and quote[:12] in b
    is_offer = lambda b: any(n in b for n in bens)
    # 이슈: 화법·담보 문단을 뺀 문단 중 '왜 지금'에 가까운 3개(원래 순서 유지)
    pool = [b for b in bl if not is_talk(b) and not is_offer(b)] or [b for b in bl if not is_talk(b)]
    best = sorted(sorted(range(len(pool)), key=lambda i: -_issue_score(pool[i]))[:3])
    issue_pts = [_issue_point(pool[i]) for i in best]
    offer_pts = _offer_points([b for b in bl if not is_talk(b)], bens)
    tagline = subject_tagline(subject)
    cards = []
    if issue_pts:
        cards.append({"kind": "이슈", "title1": "지금 고객에게", "title2": "꺼낼 이야기", "sub": cn._shorten(tagline, 44),
                      "points": issue_pts, "insight": []})
    if offer_pts or bens:
        cards.append({"kind": "제안", "title1": "이렇게", "title2": "제안해 보세요", "sub": cn._shorten(tagline, 44),
                      "benefits": bens, "points": offer_pts, "label": "보장 포인트"})
    if quote:
        cards.append({"kind": "화법", "title1": "고객에게", "title2": "이렇게 말해 보세요", "sub": "", "quote": cn._shorten(quote, 240)})
    return {"channel": channel, "title1": t1, "title2": t2, "sub": cn._shorten(tagline, 44), "cards": cards, "engine": "규칙"}


def ai_prompt(channel, subject, head, body):
    return f"""당신은 보험 영업단의 교육 카드 편집자입니다. 아래 '아침열기 영업방향' 글로 RC 교육용 카드 문구를 만드세요.
반드시 지킬 것
- 글에 있는 내용만 쓴다. 숫자·금액·담보 이름·비율은 글에 있는 것을 글자 그대로만 쓴다. 새 숫자·담보를 만들지 않는다.
- '무조건', '최고', '100%' 같은 단정·과장 표현, 타사 비교는 쓰지 않는다.
- 짧게: 제목 줄 15자 안, 소제목 38자 안, 설명 60자 안.
JSON 하나로만 답한다:
{{"title1": "표지 제목 앞줄", "title2": "표지 제목 뒷줄(강조)", "sub": "표지 한 줄",
 "issue": {{"title1": "", "title2": "", "points": [{{"head": "", "body": ""}}, ...3개], "insight": "한 줄 정리"}},
 "offer": {{"title1": "", "title2": "", "target": [{{"head": "이런 고객", "body": "이유"}}, ...2~3개], "benefits": ["글에 나온 담보 이름 그대로"]}},
 "talk": {{"quote": "글에 있는 고객 화법을 그대로(없으면 빈칸)"}}}}

채널: {channel}
메일 제목: {subject}
영업방향 소제목: {head}
영업방향 본문:
{body[:3500]}
"""


def _norm(s):
    return re.sub(r"\s+", "", s or "")


def ai_spec(channel, subject, head, body, llm, fallback):
    """AI 문구를 원문과 대조해 통과한 칸만 쓰고, 빠진 카드는 규칙 카드로 채운다."""
    data = cn.parse_llm_json(llm(ai_prompt(channel, subject, head, body))) if llm else None
    if not isinstance(data, dict):
        return fallback
    src = subject + "\n" + head + "\n" + body
    ok = lambda t: cn.number_ok(str(t or ""), src)
    spec = dict(fallback, engine="구글 AI")
    if ok(data.get("title1")) and ok(data.get("title2")) and data.get("title1"):
        spec["title1"], spec["title2"] = data["title1"][:20], (data.get("title2") or "")[:20]
        spec["sub"] = data.get("sub", "")[:44] if ok(data.get("sub")) else spec["sub"]
    cards = {c["kind"]: c for c in fallback["cards"]}
    iss = data.get("issue") or {}
    pts = [p for p in iss.get("points") or [] if isinstance(p, dict) and ok(p.get("head")) and ok(p.get("body"))][:3]
    if pts and ok(iss.get("title1")) and ok(iss.get("title2")):
        cards["이슈"] = {"kind": "이슈", "title1": iss.get("title1", "")[:20], "title2": iss.get("title2", "")[:20], "sub": spec["sub"],
                       "points": pts, "insight": [iss["insight"][:70]] if ok(iss.get("insight")) and iss.get("insight") else []}
    off = data.get("offer") or {}
    tg = [p for p in off.get("target") or [] if isinstance(p, dict) and ok(p.get("head")) and ok(p.get("body"))][:3]
    bens = [b for b in off.get("benefits") or [] if isinstance(b, str) and _norm(b) and _norm(b) in _norm(src)][:3]
    if tg and ok(off.get("title1")) and ok(off.get("title2")):
        cards["제안"] = {"kind": "제안", "title1": off.get("title1", "")[:20], "title2": off.get("title2", "")[:20], "sub": spec["sub"],
                       "benefits": bens or (cards.get("제안") or {}).get("benefits", []), "points": tg}
    q = ((data.get("talk") or {}).get("quote") or "").strip().strip('"“”')
    if q and _norm(q)[:20] in _norm(body):   # 화법은 원문 그대로일 때만
        cards["화법"] = {"kind": "화법", "title1": "고객에게", "title2": "이렇게 말해 보세요", "sub": "", "quote": q[:240]}
    spec["cards"] = [cards[k] for k in ("이슈", "제안", "화법") if k in cards]
    return spec


# =========================================================================
# 4. HTML 틀 → PNG (뉴스 카드와 같은 디자인)
# =========================================================================
EXTRA_CSS = """
.quote{position:relative;margin-top:36px;background:#f8fafc;border-left:10px solid #0b3fd8;border-radius:18px;padding:44px 48px 44px 56px}
.quote:before{content:'\\201C';position:absolute;left:18px;top:-6px;font-size:120px;font-weight:800;color:#c7d2fe;line-height:1}
.quote p{font-size:38px;font-weight:700;line-height:1.6;color:#111827;word-break:keep-all}
.tip{margin-top:30px;font-size:24px;font-weight:600;color:#4b5563;line-height:1.6}
.ben{display:flex;align-items:center;padding:18px 0;border-bottom:2px solid #e5e7eb}
.ben .htag{background:#fef3c7;color:#b45309}
.ben .btxt{font-size:30px;font-weight:800;color:#111827;white-space:nowrap;overflow:hidden}
.ph,.pb{white-space:normal!important;line-height:1.42;word-break:keep-all}
.ph{font-size:27px}
"""
KIND_PILL = {"이슈": "오늘의 이슈", "제안": "타겟·제안", "화법": "고객 화법"}


def _page(inner):
    return f'<!DOCTYPE html><html lang="ko"><head><meta charset="utf-8"><style>{cn.CSS}{EXTRA_CSS}</style></head><body>{inner}</body></html>'


def _foot():
    return f'<div class="foot">{html.escape(FOOTNOTE)}</div>'


def render_pages(spec, date_label, prefix):
    ch = spec["channel"]
    brand = cn.CARD_BRAND
    rows = "".join(f'<div class="hrow"><div class="htag">{html.escape(c["kind"])}</div>'
                   f'<div class="htxt">{cn._plain(c["title1"] + " " + c["title2"])}</div></div>' for c in spec["cards"])
    cover = (f'<div class="card">{cn._top(brand, date_label + " · 아침열기", "오늘의 영업방향", spec["title1"], spec["title2"], spec["sub"], ch)}'
             f'<div class="body"><div class="sec">오늘 카드</div><div class="hlines">{rows}</div></div>{_foot()}</div>')
    pages = [(f"{prefix}_00_cover", _page(cover))]
    total = len(spec["cards"])
    for i, c in enumerate(spec["cards"], 1):
        meta = f"신단장의 아침열기 {i} / {total}"
        top = cn._top(brand, meta, KIND_PILL[c["kind"]], c["title1"], c["title2"], c.get("sub", ""), ch)
        if c["kind"] == "화법":
            body = (f'<div class="body"><div class="sec">이렇게 꺼내 보세요</div><div class="quote"><p>{html.escape(c["quote"])}</p></div>'
                    f'<div class="tip">고객 상황에 맞게 말투만 바꿔 쓰세요. 보장 내용·금액은 설계서로 다시 확인해 주세요.</div></div>')
            pages.append((f"{prefix}_{i:02d}_talk", _page(f'<div class="card">{top}{body}{_foot()}</div>')))
            continue
        bens = ""
        if c.get("benefits"):
            bens = ('<div class="sec">제안 담보</div>' + "".join(
                f'<div class="ben"><div class="htag">담보</div><div class="btxt">{html.escape(b)}</div></div>' for b in c["benefits"]))
        pts = "".join(f'<div class="pt"><div class="pn">{k:02d}</div><div style="min-width:0;flex:1"><div class="ph">{cn._plain(p.get("head"))}</div>'
                      f'<div class="pb">{cn._plain(p.get("body"))}</div></div></div>' for k, p in enumerate(c.get("points", []), 1))
        label = c.get("label") or ("이런 고객께" if c["kind"] == "제안" else "왜 지금인가")
        sec_gap = ' style="margin-top:26px"' if bens else ""
        ins = ""
        if c.get("insight"):
            ins = f'<div class="ins"><span class="lab">한 줄 정리</span><p>{"<br>".join(cn._hl(x) for x in c["insight"][:2])}</p></div>'
        body = f'<div class="body">{bens}<div class="sec"{sec_gap}>{label}</div><div class="points" style="margin-top:0">{pts}</div></div>'
        name = "issue" if c["kind"] == "이슈" else "offer"
        pages.append((f"{prefix}_{i:02d}_{name}", _page(f'<div class="card">{top}{body}{ins}{_foot()}</div>')))
    return pages


# ---- 한 장짜리(1매형): 승현님 12/23 "신단장의 아침열기는 1매형으로" ----
ONE_PILL = "신단장의 아침열기"
_STAR = re.compile(r"^\s*★\s*(.+)$")
_CIRCLED = re.compile(r"^\s*([①②③④⑤⑥⑦⑧⑨])\s*(.+)$")
_TODO = re.compile(r"^\s*[□■☐✔✓]\s*(.+)$")


def one_page_spec(spec, body):
    """카드 여러 장 내용 + 영업방향 본문 → 한 장에 넣을 칸.
    원문 구조(★ 한 줄, ①~⑤ 소제목, 따옴표 화법, □ 오늘 할 일)를 그대로 쓰고, 없으면 기존 카드 내용으로 채운다."""
    lines = [l.strip() for l in (body or "").splitlines()]
    star = next((m.group(1).strip() for m in map(_STAR.match, lines) if m), "")
    flow = [f"{m.group(1)} {m.group(2).strip()}" for m in map(_CIRCLED.match, lines) if m][:5]
    todo = [cn._shorten(re.sub(r"\s*\([^)]*\)", "", m.group(1).split("※")[0]).strip(), 44) for m in map(_TODO.match, lines) if m][:3]
    # 화법: '고객께는 ~' 같은 화법 소제목 아래 따옴표를 먼저, 없으면 본문 전체에서
    talk_seg, on = [], False
    for l in lines:
        c = _CIRCLED.match(l) or _TODO.match(l)
        if c:
            on = bool(_CIRCLED.match(l)) and ("고객" in l and any(w in l for w in ("마디", "화법", "이렇게", "말씀")))
            continue
        if on:
            talk_seg.append(l)
    qs = [re.sub(r"\s+", " ", q).strip() for q in _QUOTE.findall("\n".join(talk_seg) or body or "")]
    qs = [q for q in qs if len(q) >= 12][:3]
    kinds = {c["kind"]: c for c in spec.get("cards", [])}
    if not flow and kinds.get("이슈"):
        flow = [cn._shorten(p.get("head", ""), 46) for p in kinds["이슈"].get("points", [])][:4]
    if not qs and kinds.get("화법"):
        qs = [kinds["화법"]["quote"]]
    if not star:
        star = spec.get("sub", "")
    bens = (kinds.get("제안") or {}).get("benefits", [])[:3]
    t1, t2 = spec.get("title1", ""), spec.get("title2", "")
    if not t2:   # '신약은 릴레이입니다 — 비통치 1억 고객께…' → 뒷부분을 둘째 줄로
        tail = re.split(r"\s+[—–-]\s+", spec.get("sub", ""), maxsplit=1)
        t2 = tail[1].strip() if len(tail) == 2 and tail[0].strip() == t1.strip() else ""
    return {"t1": t1, "t2": cn._shorten(t2, 30), "star": cn._shorten(star, 80), "flow": [cn._shorten(f, 46) for f in flow],
            "quotes": [cn._shorten(q, 90) for q in qs[:3]], "todo": todo, "benefits": bens}


ONE_CSS = """
.one .top{padding:40px 72px 26px}
.one .t1,.one .t2{font-size:58px}
.fitbox{padding:24px 72px 0}
.star{background:#0d1b4c;color:#fff;border-radius:20px;padding:24px 32px;font-size:29px;font-weight:800;line-height:1.5;word-break:keep-all}
.star b{color:#ffd166;margin-right:8px}
.one .sec{margin-top:24px;padding-bottom:12px}
.frow{padding:12px 0;border-bottom:2px solid #e5e7eb;font-size:25px;font-weight:700;line-height:1.4;word-break:keep-all}
.qrow{margin-top:12px;background:#f8fafc;border-left:8px solid #0b3fd8;border-radius:12px;padding:14px 22px;font-size:23px;font-weight:600;line-height:1.5;color:#111827;word-break:keep-all}
.trow{display:flex;align-items:flex-start;padding:10px 0;font-size:23px;font-weight:600;line-height:1.45;word-break:keep-all}
.trow:before{content:'□';color:#0b3fd8;font-weight:800;margin-right:12px}
.bchips{margin-top:12px}
.bchip{display:inline-block;background:#fef3c7;color:#b45309;font-size:21px;font-weight:700;padding:8px 14px;border-radius:8px;margin:0 8px 8px 0}
"""


def render_one(spec, one, date_label, prefix):
    """1매형 카드 한 장 → [(이름, html)]"""
    top = cn._top(cn.CARD_BRAND, date_label + " · 아침열기", ONE_PILL, one["t1"], one["t2"], "", spec["channel"])
    parts = []
    if one["star"]:
        parts.append(f'<div class="star"><b>★</b>{html.escape(one["star"])}</div>')
    if one["flow"]:
        parts.append('<div class="sec">오늘의 흐름</div>' + "".join(f'<div class="frow">{html.escape(f)}</div>' for f in one["flow"]))
    if one["benefits"]:
        parts.append('<div class="sec">제안 담보</div><div class="bchips">'
                     + "".join(f'<span class="bchip">{html.escape(b)}</span>' for b in one["benefits"]) + '</div>')
    if one["quotes"]:
        parts.append('<div class="sec">고객께는 이렇게</div>' + "".join(f'<div class="qrow">“{html.escape(q)}”</div>' for q in one["quotes"]))
    if one["todo"]:
        parts.append('<div class="sec">오늘 할 일</div>' + "".join(f'<div class="trow">{html.escape(t)}</div>' for t in one["todo"]))
    inner = f'<div class="card one">{top}<div class="fitbox">{"".join(parts)}</div>{_foot()}</div>'
    doc = f'<!DOCTYPE html><html lang="ko"><head><meta charset="utf-8"><style>{cn.CSS}{EXTRA_CSS}{ONE_CSS}</style></head><body>{inner}</body></html>'
    return [(f"{prefix}_00_one", doc)]


# ---- 번호별(①②③④ 한 장씩): 승현님 12/24 "1번, 2번, 3번, 4번을 카드 뉴스로 보여주는 게 맞을 것 같은데" ----
_BULLET = ("-", "·", "•", "○", "▷")
GLOSSARY_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "card_glossary.json")


def load_glossary(path=GLOSSARY_PATH):
    try:
        with open(path, encoding="utf-8") as f:
            return [t for t in json.load(f).get("terms", []) if t.get("word") and t.get("easy")]
    except Exception:
        return []


def easy_terms(text, glossary, limit=3, skip=()):
    """카드 글에 나온 어려운 말 → [(말, 풀이)] (글에 먼저 나온 순서, 최대 limit개)"""
    found = []
    for t in glossary:
        words = [t["word"]] + list(t.get("also") or [])
        pos = [text.find(w) for w in words if w and text.find(w) >= 0]
        if not pos:
            continue
        # '비급여' 안의 '급여', '비관혈' 안의 '관혈'처럼 '비'가 붙은 말에만 들어 있으면 빼기
        if ("비" + t["word"]) in text and not re.search(r"(?<!비)" + re.escape(t["word"]), text):
            continue
        if t["word"] in skip:
            continue
        found.append((min(pos), t["word"], t["easy"]))
    found.sort()
    out, seen = [], set()
    for _, w, e in found:
        if w not in seen:
            seen.add(w)
            out.append((w, e))
    return out[:limit]


def step_spec(spec, body, glossary=None):
    """영업방향 본문에서 ①②③… 소제목별로 원문 문장을 나눈다. 번호가 2개 미만이면 None.
    → {"title1","title2","sub","intro","closing","steps":[{"no","head","notes","points","terms"}]}"""
    glossary = load_glossary() if glossary is None else glossary
    steps, intro, cur = [], [], None
    for raw in (body or "").splitlines():
        l = raw.strip()
        if not l:
            continue
        m = _CIRCLED.match(l)
        if m:
            cur = {"no": m.group(1), "head": m.group(2).strip(), "notes": [], "points": [], "tail": []}
            steps.append(cur)
            continue
        if cur is None:
            intro.append(l)
        elif l.startswith(_BULLET):
            cur["points"].append(l.lstrip("".join(_BULLET) + " ").strip())
        elif cur["points"]:
            cur["tail"].append(l)
        else:
            cur["notes"].append(l)
    if len(steps) < 2:
        return None
    closing = steps[-1].pop("tail")   # 마지막 번호 뒤 맺음말
    for st in steps[:-1]:
        st["points"] += st.pop("tail")
    used = set()   # 앞 카드에서 푼 말은 다시 풀지 않는다
    for st in steps:
        st["terms"] = easy_terms(" ".join([st["head"]] + st["notes"] + st["points"]), glossary, skip=used)
        used.update(w for w, _ in st["terms"])
    return {"title1": spec.get("title1", ""), "title2": spec.get("title2", ""), "sub": spec.get("sub", ""),
            "intro": intro, "closing": closing[:3], "steps": steps}


STEP_CSS = """
.step .top{padding:40px 72px 24px}
.step .t1,.step .t2{font-size:56px}
.stepno{display:inline-flex;align-items:center;justify-content:center;width:64px;height:64px;border-radius:50%;background:#0b3fd8;color:#fff;font-size:36px;font-weight:900;margin-right:14px}
.prow{display:flex;gap:16px;padding:18px 0;border-bottom:2px solid #e5e7eb;font-size:30px;font-weight:700;line-height:1.45;color:#111827;word-break:keep-all}
.prow:before{content:'';flex:0 0 12px;height:12px;margin-top:17px;border-radius:50%;background:#0b3fd8}
.prow b{color:#d93a3f;font-weight:900}
.note{font-size:26px;font-weight:600;color:#374151;line-height:1.55;margin-bottom:6px;word-break:keep-all}
.easy{margin-top:26px;background:#fffbeb;border:2px solid #fde68a;border-radius:18px;padding:18px 24px}
.easy .el{font-size:21px;font-weight:800;color:#b45309;margin-bottom:6px}
.easy .er{font-size:22px;line-height:1.5;color:#374151;margin:6px 0;word-break:keep-all}
.easy .er b{color:#111827;margin-right:8px}
.close{margin-top:24px;background:#0d1b4c;color:#fff;border-radius:18px;padding:22px 28px;font-size:28px;font-weight:800;line-height:1.5;word-break:keep-all}
.crow{display:flex;align-items:center;padding:16px 0;border-bottom:2px solid #e5e7eb;font-size:30px;font-weight:800;color:#111827;word-break:keep-all}
"""
_NUM = re.compile(r"(약\s*)?\d[\d,.]*(?:\s*(?:억|천만|천|만))*(?:\s*(?:원|개월|일|%|년|명|개))?")


def _num_hl(text):
    """숫자·금액만 굵게(글자는 모두 escape)"""
    out, i = [], 0
    for m in _NUM.finditer(text):
        g = m.group(0)
        if (len(g.strip()) < 2 and not re.search(r"[원월일%년]", g)) or text[m.end():m.end() + 1] == "/" or text[max(m.start() - 1, 0):m.start()] == "/":
            continue   # 날짜(12/23)·한 자리 숫자는 그대로
        out.append(html.escape(text[i:m.start()]))
        out.append(f"<b>{html.escape(m.group(0))}</b>")
        i = m.end()
    out.append(html.escape(text[i:]))
    return "".join(out)


def render_steps(spec, st, date_label, prefix):
    """표지 + 번호별 카드 → [(이름, html)]"""
    ch, brand, n = spec["channel"], cn.CARD_BRAND, len(st["steps"])
    css = f"{cn.CSS}{EXTRA_CSS}{ONE_CSS}{STEP_CSS}"
    page = lambda inner: f'<!DOCTYPE html><html lang="ko"><head><meta charset="utf-8"><style>{css}</style></head><body>{inner}</body></html>'
    top = cn._top(brand, date_label + " · 아침열기", ONE_PILL, st["title1"], st["title2"], "", ch)
    parts = []
    if st["sub"]:
        parts.append(f'<div class="star"><b>★</b>{html.escape(st["sub"])}</div>')
    parts.append(f'<div class="sec">오늘 카드 {n}장</div>' + "".join(
        f'<div class="crow"><span class="stepno">{html.escape(x["no"])}</span>{html.escape(x["head"])}</div>' for x in st["steps"]))
    if st["closing"]:
        parts.append('<div class="close">' + "<br>".join(html.escape(c) for c in st["closing"]) + '</div>')
    pages = [(f"{prefix}_00_cover", page(f'<div class="card one step">{top}<div class="fitbox">{"".join(parts)}</div>{_foot()}</div>'))]
    for i, x in enumerate(st["steps"], 1):
        t1, t2 = split_title(x["head"], 12)
        top = cn._top(brand, f"아침열기 {i} / {n}", f"{x['no']} 신단장의 아침열기", t1, t2, "", ch)
        parts = [f'<div class="note">{html.escape(t)}</div>' for t in x["notes"]]
        parts += [f'<div class="prow"><span>{_num_hl(p)}</span></div>' for p in x["points"]]
        if x["terms"]:
            parts.append('<div class="easy"><div class="el">💡 쉬운 풀이</div>' + "".join(
                f'<div class="er"><b>{html.escape(w)}</b>{html.escape(e)}</div>' for w, e in x["terms"]) + '</div>')
        if i == n and st["closing"]:
            parts.append('<div class="close">' + "<br>".join(html.escape(c) for c in st["closing"]) + '</div>')
        pages.append((f"{prefix}_{i:02d}_step", page(f'<div class="card one step">{top}<div class="fitbox">{"".join(parts)}</div>{_foot()}</div>')))
    return pages


# =========================================================================
# 5. 보내기 (메일 · 앱 보관함 승현님 전용 칸)
# =========================================================================
def day_record(day, date_label, specs, png_by_prefix):
    """앱이 읽는 그날 정보. 첫 채널 표지가 그날 표지, 나머지는 카드 목록."""
    cards, cover = [], None
    for spec in specs:
        files = png_by_prefix.get(CHANNEL_FILE[spec["channel"]], [])
        names = [os.path.basename(p) for p in files]
        if not names:
            continue
        cv = names[0]
        if cover is None:
            cover = {"file": cv, "title": f"{spec['title1']} {spec['title2']}".strip(), "headlines": [c["kind"] for c in spec["cards"]]}
        else:
            cards.append({"file": cv, "tag": f"{spec['channel']} · 표지", "title": f"{spec['title1']} {spec['title2']}".strip(),
                          "sub": spec["sub"], "channel": spec["channel"], "source": "", "link": ""})
        for c, fname in zip(spec["cards"], names[1:]):
            cards.append({"file": fname, "tag": f"{spec['channel']} · {c['kind']}", "title": f"{c['title1']} {c['title2']}".strip(),
                          "sub": c.get("sub", ""), "channel": spec["channel"], "source": "", "link": ""})
    if not cover:
        return None
    return {"date": day.strftime("%Y-%m-%d"), "label": date_label, "cover": cover, "cards": cards}


def _kv(acct, token):
    import requests
    auth = {"Authorization": f"Bearer {token}"}
    ns = cn._kv_namespace_id(requests, acct, auth)
    if not ns:
        return None
    return requests, auth, f"{cn.CF_API}/accounts/{acct}/storage/kv/namespaces/{ns}/values"


def made_source(day):
    """그날 카드가 이미 있으면 그 출처 표시(없던 옛 카드는 "old"), 없으면 None"""
    acct, token = os.environ.get("CF_ACCOUNT_ID", ""), os.environ.get("CF_API_TOKEN", "")
    if not (acct and token):
        return None
    try:
        kv = _kv(acct, token)
        if not kv:
            return None
        requests, auth, base = kv
        import urllib.parse
        r = requests.get(f"{base}/{urllib.parse.quote(OWNER_PREFIX + day.strftime('%Y-%m-%d') + '/day.json', safe='')}", headers=auth, timeout=30)
        if r.status_code != 200:
            return None
        try:
            return json.loads(r.content.decode("utf-8")).get("src") or "old"
        except ValueError:
            return "old"
    except Exception as e:
        log(f"[아침열기 카드] 보관함 확인 실패(그냥 진행): {type(e).__name__}")
        return None


def upload_owner(record, pngs):
    acct, token = os.environ.get("CF_ACCOUNT_ID", ""), os.environ.get("CF_API_TOKEN", "")
    if not (acct and token):
        log("[아침열기 카드] 앱 보관함 설정 없음 → 업로드 생략")
        return False
    import urllib.parse
    try:
        kv = _kv(acct, token)
        if not kv:
            log("[아침열기 카드] 앱 보관함(KV)이 아직 없음 → 업로드 생략")
            return False
        requests, auth, base = kv

        def put(key, data, ttl=cn.CARD_TTL_SECONDS):
            r = requests.put(f"{base}/{urllib.parse.quote(key, safe='')}", headers={**auth, "Content-Type": "application/octet-stream"},
                             params={"expiration_ttl": ttl} if ttl else None, data=data, timeout=60)
            if r.status_code >= 300:
                raise RuntimeError(f"업로드 HTTP {r.status_code}")
        for p in pngs:
            with open(p, "rb") as f:
                put(f"{OWNER_PREFIX}{record['date']}/{os.path.basename(p)}", f.read())
        # 그날 먼저 붙은 '담보 공부' 카드(dambo_card.py)는 새로 쓸 때도 남긴다
        try:
            r0 = requests.get(f"{base}/{urllib.parse.quote(OWNER_PREFIX + record['date'] + '/day.json', safe='')}", headers=auth, timeout=30)
            if r0.status_code == 200:
                import dambo_card
                record = dambo_card.carry_over(json.loads(r0.content.decode("utf-8")), record)
        except Exception as e:
            log(f"[아침열기 카드] 담보 공부 줄 옮기기 실패(그냥 진행): {type(e).__name__}")
        put(f"{OWNER_PREFIX}{record['date']}/day.json", json.dumps(record, ensure_ascii=False).encode("utf-8"))
        index = {}
        r = requests.get(f"{base}/{urllib.parse.quote(OWNER_PREFIX + 'index.json', safe='')}", headers=auth, timeout=30)
        if r.status_code == 200:
            try:
                index = json.loads(r.content.decode("utf-8"))
            except ValueError:
                index = {}
        merged = cn.merge_index(index, record)
        for d in merged["days"]:
            if d["date"] == record["date"]:
                d["tags"] = list(dict.fromkeys(c["channel"] for c in record["cards"])) or ["전속"]
        put(OWNER_PREFIX + "index.json", json.dumps(merged, ensure_ascii=False).encode("utf-8"), ttl=None)
        log(f"[아침열기 카드] 앱 보관함(승현님 전용) 업로드 완료: {len(pngs)}장")
        return True
    except Exception as e:
        log(f"[아침열기 카드] 앱 보관함 업로드 실패: {type(e).__name__}")
        return False


def send_mail(pngs, specs, date_label, dry_run=False):
    user = os.environ.get("MAIL_USERNAME", "").strip()
    pw = re.sub(r"\s+", "", os.environ.get("MAIL_APP_PASSWORD", ""))
    to = os.environ.get("MAIL_TO", "").strip() or user
    if not (user and pw and pngs) or dry_run:
        return False
    import smtplib
    from email.header import Header
    from email.mime.image import MIMEImage
    from email.mime.multipart import MIMEMultipart
    from email.mime.text import MIMEText
    chans = "·".join(s["channel"] for s in specs)
    msg = MIMEMultipart()
    msg["Subject"] = Header(f"{SELF_PREFIX} {date_label} 신단장의 아침열기 {len(pngs)}장 ({chans})", "utf-8")
    msg["From"], msg["To"] = user, to
    lines = [f"{date_label} 아침에 열리는 카드입니다. 바로 전 아침열기의 '영업방향'으로 만들었습니다."]
    for s in specs:
        lines.append(f"· {s['channel']}: {s['title1']} {s['title2']} — {', '.join(c['kind'] for c in s['cards'])} ({s['engine']}로 만듦)")
    lines += ["", "금액·담보 이름은 아침열기 원문에 있는 것만 넣었습니다. 마감·시상·실적 숫자는 넣지 않았습니다.",
              "영업단 내부 교육용입니다. 고객에게 보내거나 밖으로 공유하기 전에 준법 확인이 필요합니다.",
              "앱 카드 탭에서 '신단장의 아침열기'를 누르면 승현님 코드로만 다시 볼 수 있습니다."]
    msg.attach(MIMEText("\n".join(lines), "plain", "utf-8"))
    for p in pngs:
        with open(p, "rb") as f:
            img = MIMEImage(f.read(), _subtype="png")
        img.add_header("Content-Disposition", "attachment", filename=f"achim_{os.path.basename(p)}")
        msg.attach(img)
    try:
        with smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=60) as smtp:
            smtp.login(user, pw)
            smtp.sendmail(user, [to], msg.as_string())
        log(f"[아침열기 카드] 메일 발송 성공 ({len(pngs)}장)")
        return True
    except Exception as e:
        log(f"[아침열기 카드] 메일 발송 실패: {type(e).__name__}")
        return False


def write_focus(day, head, body, path="sales_focus.json"):
    """영업방향에서 찾은 사전 주제 이름만 적는다(원문·숫자 없음). 바뀌었으면 True."""
    import briefing_focus as bf
    f = bf.parse_sales_focus(head + "\n" + body, today=day)
    names = [t["name"] for t in (f or {}).get("topics", [])]
    if not names:
        return False
    new = {"date": day.strftime("%Y-%m-%d"), "topics": names}
    old = {}
    try:
        with open(path, "r", encoding="utf-8") as fp:
            old = json.load(fp) or {}
    except Exception:
        pass
    # 최근 며칠 아침열기 주제도 같이 남긴다(주제 이름·날짜만) — 새벽 기사 고르기가 '최근 강조 담보'를 보게
    recent = [{"date": e.get("date"), "topics": e.get("topics")} for e in [old] + list(old.get("recent") or [])
              if isinstance(e, dict) and e.get("date") and e.get("topics") and e.get("date") != new["date"]]
    recent.sort(key=lambda e: e["date"], reverse=True)
    new["recent"] = recent[:9]
    if {k: old.get(k) for k in ("date", "topics", "recent")} == new:
        return False
    with open(path, "w", encoding="utf-8") as fp:
        json.dump(new, fp, ensure_ascii=False, indent=2)
        fp.write("\n")
    log(f"[아침열기 카드] 영업 방향 주제 {len(names)}개를 sales_focus.json에 적음(다음 새벽 기사 검색에 반영)")
    return True


# =========================================================================
# 6. 한 번에 돌리기
# =========================================================================
def make_cards(mails, day, llm=None, out_dir=None, screenshot=cn.screenshot_pages):
    """mails: {채널: {"subject", "text"}} → (specs, pngs, record)"""
    date_label = day_label(day)
    specs = []
    for channel in ("전속", "GA"):
        m = mails.get(channel)
        if not m or not m.get("text"):
            continue
        head, body = direction_section(m["text"])
        if len(body) < 40:
            log(f"[아침열기 카드] {channel}: 영업방향 부분을 찾지 못함 → 생략")
            continue
        spec = rule_spec(channel, m["subject"], head, body)
        if llm:
            spec = ai_spec(channel, m["subject"], head, body, llm, spec)
        if not spec["cards"]:
            log(f"[아침열기 카드] {channel}: 카드로 만들 문단이 없음 → 생략")
            continue
        spec["_head"], spec["_body"] = head, body
        specs.append(spec)
        log(f"[아침열기 카드] {channel}: " + {"one": "한 장짜리", "steps": "번호별(없으면 한 장)"}.get(CARD_LAYOUT, f"카드 {len(spec['cards'])}장 + 표지") + f" ({spec['engine']})")
    if not specs:
        return [], [], None
    out_dir = out_dir or f"card_news_achim_{day.strftime('%Y%m%d')}"
    pngs, by_prefix = [], {}
    for spec in specs:
        prefix = CHANNEL_FILE[spec["channel"]]
        st = step_spec(spec, spec.get("_body", "")) if CARD_LAYOUT == "steps" else None
        if st:
            spec["steps"] = st
            spec["cards"] = [{"kind": f"{x['no']} {x['head']}", "title1": x["head"], "title2": "", "sub": ""} for x in st["steps"]]
            pages = render_steps(spec, st, date_label, prefix)
        elif CARD_LAYOUT in ("one", "steps"):
            spec["one"] = one_page_spec(spec, spec.get("_body", ""))
            pages = render_one(spec, spec["one"], date_label, prefix)
        else:
            pages = render_pages(spec, date_label, prefix)
        shot = screenshot(pages, out_dir)
        by_prefix[prefix] = shot
        pngs += shot
    return specs, pngs, day_record(day, date_label, specs, by_prefix)


def main(argv=None, now=None):
    argv = argv or sys.argv[1:]
    force = "--force" in argv or os.environ.get("MORNING_CARDS_FORCE") == "1"
    now = now or datetime.now(KST)
    target = show_day_for(now)
    redo_day = os.environ.get("MORNING_CARDS_DATE", "").strip()
    redo_id = os.environ.get("MORNING_CARDS_MSGID", "").strip().lower()
    if redo_day or redo_id:
        if not (re.fullmatch(r"\d{4}-\d{2}-\d{2}", redo_day) and re.fullmatch(r"[0-9a-f]{10,20}", redo_id)):
            log("[아침열기 카드] 다시 만들기: 날짜(YYYY-MM-DD)와 Gmail 메일 ID를 둘 다 넣어 주세요 → 생략")
            return 1
        target, force = date.fromisoformat(redo_day), True
        log(f"[아침열기 카드] 다시 만들기: {day_label(target)} 카드를 지정한 메일로 새로 만듦")
    else:
        log(f"[아침열기 카드] 지금 {now.astimezone(KST):%m/%d %H:%M} → {day_label(target)} 보낸 아침열기로 카드 준비")
    user = os.environ.get("MAIL_USERNAME", "").strip()
    pw = re.sub(r"\s+", "", os.environ.get("MAIL_APP_PASSWORD", ""))
    if not (user and pw):
        log("[아침열기 카드] MAIL_USERNAME/MAIL_APP_PASSWORD 없음 → 생략")
        return 0
    try:
        if redo_id:
            mails = fetch_mail_by_id(user, pw, redo_id, target)
        else:
            mails = fetch_morning_mails(user, pw, target, own_address=user)
    except Exception as e:
        log(f"[아침열기 카드] Gmail 읽기 실패: {type(e).__name__} (앱 비밀번호·IMAP 사용 확인)")
        return 1
    log(f"[아침열기 카드] 쓸 아침열기 메일: " + (", ".join(f"{k} {m['when']:%m/%d %H:%M}" for k, m in mails.items()) or "아직 없음"))
    if not mails:
        return 0
    src = source_key(mails)
    made = made_source(target)
    if made and not force and (made == src or made == "old"):
        log("[아침열기 카드] 이 메일로 만든 카드가 이미 있음 → 생략")
        return 0
    # 아침열기 보관함(승현님 전용 '보관함' 탭, 2026-12-24 승현님: 칼럼 대신 아침열기를 카드로 날짜순 쌓기).
    # 원문 문장만 글로 넣는다(AI·그림 없음). 실패해도 카드는 그대로 만든다.
    # (예전 칼럼 주간 업데이트용 모음 넣기는 12/24 접음 — column_auto.py는 지우지 않고 둔다)
    try:
        import achim_archive
        achim_archive.add_mails(mails, target)
    except Exception as e:
        log(f"[보관함] 보관함 넣기 실패(카드는 계속): {type(e).__name__}")
    llm = None
    if os.environ.get("MORNING_CARD_AI", "0").strip() == "1":
        import briefing_agent as ba   # 카드 전용 구글 AI 키(GEMINI_CARD_API_KEY) · 최대 2번
        llm = ba._card_llm
        log("[아침열기 카드] 구글 AI로 문구 다듬기 켜짐(영업방향 부분만 보냄)")
    specs, pngs, record = make_cards(mails, target, llm=llm)
    if not pngs:
        log("[아침열기 카드] 만든 카드 없음")
        return 0
    record["src"] = src
    record["source"] = " · ".join(f"{ch} {day_label(m['when'].date())} 아침열기" for ch, m in mails.items())
    send_mail(pngs, specs, record["label"])
    upload_owner(record, pngs)
    s0 = next((s for s in specs if s["channel"] == "전속"), None)
    if s0:
        write_focus(mails["전속"]["when"].date(), s0["_head"], s0["_body"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
