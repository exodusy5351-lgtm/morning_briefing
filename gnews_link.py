"""구글 뉴스 RSS 링크(news.google.com/rss/articles/CBMi...)를 언론사 원문 주소로 바꾼다.

왜: 사이트에 구글 뉴스 링크를 그대로 두면 폰에서 누를 때 '구글 뉴스 앱으로 열까요?' 같은 창이 먼저 뜨고,
본문 읽기(og:description)도 구글 화면에 막혀 실패한다.

방법 (구글 뉴스 화면이 쓰는 방식 그대로):
 1) 예전 형식 기사 번호는 안에 원문 주소가 그대로 들어 있어 풀기만 하면 된다.
 2) 요즘 형식(AU_yqL…)은 기사 화면에서 서명(data-n-a-sg)·시각(data-n-a-ts)을 읽고,
    구글 뉴스 batchexecute(garturlreq)에 물어 원문 주소를 받는다.
못 풀면 None — 부르는 쪽이 구글 링크를 그대로 쓴다.
"""
import base64
import json
import re
import ssl
import urllib.parse
import urllib.request

_ID_RE = re.compile(r"news\.google\.com/(?:rss/)?(?:articles|read)/([A-Za-z0-9_\-]+)")
_UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"
_BATCH_URL = "https://news.google.com/_/DotsSplashUi/data/batchexecute"
_cache = {}


def article_id(url):
    m = _ID_RE.search(url or "")
    return m.group(1) if m else None


def _ok(u):
    return bool(u) and u.startswith(("http://", "https://")) and "news.google.com" not in u and len(u) < 2000


def decode_old_format(aid):
    """예전 형식: 기사 번호(base64) 안에 원문 주소가 그대로 있다. 요즘 형식이면 None."""
    try:
        raw = base64.urlsafe_b64decode(aid + "=" * (-len(aid) % 4))
    except Exception:
        return None
    if b"AU_yqL" in raw[:12]:
        return None
    m = re.search(rb"https?://[\x21-\x7e]+", raw)
    if not m:
        return None
    u = m.group(0).decode("ascii", "replace")
    return u if _ok(u) else None


def parse_signature(html):
    sg = re.search(r'data-n-a-sg="([^"]+)"', html or "")
    ts = re.search(r'data-n-a-ts="([^"]+)"', html or "")
    return (sg.group(1), ts.group(1)) if sg and ts else (None, None)


def build_batch_body(aid, signature, timestamp):
    req = ["Fbv4je",
           '["garturlreq",[["X","X",["X","X"],null,null,1,1,"US:en",null,1,null,null,null,null,null,0,1],'
           '"X","X",1,[1,1,1],1,1,null,0,0,null,0],"%s",%s,"%s"]' % (aid, int(timestamp), signature)]
    return "f.req=" + urllib.parse.quote(json.dumps([[req]]))


def parse_batch_response(text):
    """batchexecute 답에서 원문 주소 하나를 꺼낸다."""
    try:
        chunk = text.split("\n\n")[1]
        rows = json.loads(chunk)
        for row in rows:
            if isinstance(row, list) and len(row) > 2 and row[1] == "Fbv4je" and row[2]:
                inner = json.loads(row[2])
                if isinstance(inner, list) and len(inner) > 1 and _ok(inner[1]):
                    return inner[1]
    except Exception:
        pass
    m = re.search(r'garturlres\\",\\"(https?://[^"\\]+)', text or "")
    return m.group(1) if m and _ok(m.group(1)) else None


def _get(url, timeout):
    req = urllib.request.Request(url, headers={"User-Agent": _UA, "Accept-Language": "ko-KR,ko;q=0.9"})
    with urllib.request.urlopen(req, context=ssl.create_default_context(), timeout=timeout) as r:
        return r.read(400000).decode("utf-8", "replace")


def _post(body, timeout):
    req = urllib.request.Request(_BATCH_URL, data=body.encode("utf-8"), method="POST", headers={
        "User-Agent": _UA, "Content-Type": "application/x-www-form-urlencoded;charset=UTF-8",
        "Referer": "https://news.google.com/"})
    with urllib.request.urlopen(req, context=ssl.create_default_context(), timeout=timeout) as r:
        return r.read(200000).decode("utf-8", "replace")


def resolve(url, timeout=6):
    """구글 뉴스 링크 -> 원문 주소. 구글 링크가 아니면 그대로, 못 풀면 None."""
    aid = article_id(url)
    if not aid:
        return url if _ok(url) else None
    if aid in _cache:
        return _cache[aid]
    out = decode_old_format(aid)
    if not out:
        for page in (f"https://news.google.com/articles/{aid}", f"https://news.google.com/rss/articles/{aid}"):
            try:
                sg, ts = parse_signature(_get(page, timeout))
            except Exception:
                continue
            if sg and ts:
                try:
                    out = parse_batch_response(_post(build_batch_body(aid, sg, ts), timeout))
                except Exception:
                    out = None
                break
    _cache[aid] = out
    return out
