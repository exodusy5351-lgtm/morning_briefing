"""오늘의 담보 공부 카드 — 틀 2종(기준 1/2 · 사례 2/2). 2026-12-31 승현님 '담보 공부 틀 만들어줘' → '붙이기·반영'.

- 글·숫자·사례·화법은 spec(JSON 한 덩어리), 삽화는 이름(예: 펜_치료_약병_01)으로만 가리킨다.
- spec·삽화는 공개 리포에 넣지 않는다. 비공개 보관함(KV)에만 둔다:
    owner/dambo/spec/YYYY-MM-DD.json   그날 카드 내용
    owner/dambo/art/<삽화 이름>.png     펜 삽화(드라이브 06_삽화/01_펜_담보공부)
- 평일 아침 카드 작업(morning_cards.yml)이 끝난 뒤 `python dambo_card.py run`이 그날 spec을 찾아
  2장을 찍고, 앱 '신단장의 아침열기'(승현님 코드 전용)의 그날 카드 뒤에 '담보공부'로 붙인다. spec이 없으면 아무것도 안 한다.
- 자료실(승현님만) 칸: 다 찍은 PNG를 승현님 Gmail→승현님 Gmail 'DAMBO-CARD 날짜' 메일로 보내면 library_inbox 작업이 owner/library/에 넣음(아래 설명)
- PC에서 올리기: `python dambo_card.py upload spec.json --art-dir 삽화폴더 [--date YYYY-MM-DD]`
  (CF_ACCOUNT_ID·CF_API_TOKEN이 있으면 API로, 없으면 로그인된 npx wrangler로 올린다)
- 미리 보기: `python dambo_card.py render spec.json --art-dir 삽화폴더 --out 폴더`

숫자 규칙: 금액은 약관 지급표에서 옮긴 것만. 확인 못 한 값은 ""로 두면 카드에 빨간 '확인 필요' 빈칸으로 찍히고,
spec["todo"] 항목은 하단 근거 줄 위에 '확인 필요 · …'로 따로 찍힌다(추측한 숫자를 넣지 않기 위한 장치).
"""
import argparse, base64, hashlib, html, io, json, os, re, shutil, subprocess, sys, tempfile, urllib.parse
from datetime import datetime, timedelta, timezone

CARD_W, CARD_H = 1080, 1528      # A4 세로 비율(1:1.414), 2배로 찍어 2160x3056

TINTS = [("#fbe9e1", "#b4442a"), ("#e6eefb", "#1f4fbf"), ("#e5f2ea", "#1d6b45"),
         ("#efe9f8", "#5b3fa6"), ("#fbf2dc", "#9a6a07")]

FONT = """
@font-face{font-family:'PretendardCard';font-weight:400;src:local('Pretendard Regular'),local('Pretendard-Regular'),url('https://cdn.jsdelivr.net/npm/pretendard@1.3.9/dist/public/static/Pretendard-Regular.otf')}
@font-face{font-family:'PretendardCard';font-weight:500;src:local('Pretendard Medium'),local('Pretendard-Medium'),url('https://cdn.jsdelivr.net/npm/pretendard@1.3.9/dist/public/static/Pretendard-Medium.otf')}
@font-face{font-family:'PretendardCard';font-weight:700;src:local('Pretendard Bold'),local('Pretendard-Bold'),url('https://cdn.jsdelivr.net/npm/pretendard@1.3.9/dist/public/static/Pretendard-Bold.otf')}
@font-face{font-family:'PretendardCard';font-weight:800;src:local('Pretendard ExtraBold'),local('Pretendard-ExtraBold'),url('https://cdn.jsdelivr.net/npm/pretendard@1.3.9/dist/public/static/Pretendard-ExtraBold.otf')}
"""

CSS = FONT + """
@page{size:%(w)dpx %(h)dpx;margin:0}
*{margin:0;padding:0;box-sizing:border-box}
html,body{width:%(w)dpx;height:%(h)dpx;background:#fff}
body{font-family:'PretendardCard','Pretendard','Noto Sans CJK KR',sans-serif;color:#172033;letter-spacing:-0.02em;word-break:keep-all}
.card{position:relative;width:%(w)dpx;height:%(h)dpx;overflow:hidden;background:#fff}
.head{background:#eef3fb;padding:40px 56px 28px;height:360px;position:relative}
.top{display:flex;align-items:center}
.pill{white-space:nowrap;background:#16305f;color:#fff;font-size:24px;font-weight:700;padding:10px 20px;border-radius:9px}
.topic{white-space:nowrap;margin-left:20px;font-size:24px;font-weight:700;color:#16305f}
.date{white-space:nowrap;margin-left:auto;font-size:24px;font-weight:700;color:#16305f}
.t1,.t2{font-size:58px;font-weight:800;line-height:1.18;letter-spacing:-0.045em;white-space:nowrap}
.t1{margin-top:22px}.t2{color:#1f4fbf}
.cov{white-space:nowrap;margin-top:16px;font-size:24px;font-weight:700}
.prod{white-space:nowrap;margin-top:4px;font-size:21px;font-weight:500;color:#5a6476}
.hero{position:absolute;right:50px;top:92px;width:250px;height:250px;object-fit:contain}
.body{padding:24px 56px 0}
.lead{font-size:27px;font-weight:700}
.lead2{margin-top:4px;font-size:22px;font-weight:500;color:#3a4558}
.th{display:flex;align-items:center;height:50px;margin-top:18px;background:#16305f;color:#fff;border-radius:12px;font-size:20px;font-weight:700}
.th div{text-align:center;line-height:50px;height:50px}
.c1{width:350px}.c2{flex:1}.c3{width:230px}
.row{display:flex;align-items:center;margin-top:9px;border-radius:14px;height:100px}
.row .c1{display:flex;align-items:center;padding-left:16px}
.row img{width:84px;height:84px;object-fit:contain;margin-right:12px}
.nm{white-space:nowrap;font-size:24px;font-weight:800;line-height:1.2}
.wh{white-space:nowrap;margin-top:2px;font-size:18px;font-weight:700}
.row .c2{border-left:2px solid rgba(0,0,0,.12);padding:0 16px;font-size:19px;font-weight:500;color:#2e3a4e;line-height:1.4}
.row .c3{text-align:center}
.amt{font-size:34px;font-weight:800;letter-spacing:-0.04em;white-space:nowrap}
.amt small{font-size:22px;font-weight:700}
.sub{font-size:17px;font-weight:600;color:#4a5568}
.band{display:flex;align-items:center;margin-top:14px;background:#16305f;color:#fff;border-radius:14px;padding:16px 28px;height:96px}
.band .bl{flex:1}
.band .bt{white-space:nowrap;font-size:24px;font-weight:800}
.band .bs{white-space:nowrap;margin-top:2px;font-size:17px;font-weight:500;color:#d7e1f5}
.band .bc{font-size:20px;font-weight:600;margin-right:18px;color:#d7e1f5;white-space:nowrap}
.band .bv{font-size:40px;font-weight:800;color:#ffd75e;white-space:nowrap}
.how{margin-top:16px}
.how h3{font-size:25px;font-weight:800;color:#1f4fbf}
.how p{margin-top:4px;font-size:20px;font-weight:500;line-height:1.45}
.how b{font-weight:800}
.case{display:flex;align-items:center;margin-top:12px;border-radius:14px;padding:0 22px 0 10px;height:226px}
.case img{width:160px;height:160px;object-fit:contain;margin-right:16px}
.case .cb{flex:1}
.tag{white-space:nowrap;font-size:20px;font-weight:800}
.q{white-space:nowrap;margin-top:4px;font-size:27px;font-weight:800;letter-spacing:-0.035em}
.tr{white-space:nowrap;margin-top:2px;font-size:19px;font-weight:500;color:#3a4558}
.calc{display:flex;align-items:center;margin-top:10px;background:#fff;border-radius:10px;padding:8px 18px}
.calc .f{flex:1;white-space:nowrap;font-size:20px;font-weight:700}
.calc .v{font-size:34px;font-weight:800;white-space:nowrap}
.cmp{margin-top:6px;font-size:16px;line-height:1.35;font-weight:600;color:#4a5568}
.talk{margin-top:20px}
.talk h3{font-size:25px;font-weight:800;color:#1f4fbf}
.talk p{margin-top:4px;font-size:21px;font-weight:600;line-height:1.5}
.blank{display:inline-block;min-width:120px;border-bottom:3px dashed #c0392b;color:#c0392b;font-size:18px;font-weight:700;text-align:center}
.foot{position:absolute;left:56px;right:56px;bottom:24px;border-top:2px solid #d9dee7;padding-top:12px}
.todo{font-size:16px;font-weight:700;color:#c0392b;margin-bottom:6px}
.src{font-size:14px;font-weight:500;color:#6b7280;line-height:1.55}
.warn{margin-top:8px;text-align:center;font-size:19px;font-weight:800;color:#b42318}
"""


# ---------- 삽화 ----------
def art_key(name):
    return name[:-4] if name.endswith(".png") else name


def load_art(name, art, max_px=520):
    """art: 폴더 경로 또는 {이름: PNG bytes}. 흰 바탕을 걷어 내고(투명), 여백을 잘라 data URI로.
    삽화가 없으면 빈 문자열(그림 자리만 비고 카드는 그대로 찍힘)."""
    if not name:
        return ""
    name = art_key(name)
    if isinstance(art, dict):
        data = art.get(name)
    else:
        path = os.path.join(art or "", name + ".png")
        data = open(path, "rb").read() if os.path.exists(path) else None
    if not data:
        return ""
    try:
        from PIL import Image
    except ImportError:   # Pillow가 없으면 원본 그대로(흰 바탕 그대로 보임)
        return "data:image/png;base64," + base64.b64encode(data).decode()
    try:
        im = Image.open(io.BytesIO(data)).convert("RGB")
    except Exception:          # 깨진 그림이면 그림 자리만 비운다
        return ""
    gray = im.convert("L")
    mask = gray.point(lambda v: 255 if v < 238 else 0)
    box = mask.getbbox()
    if box:
        pad = 12
        box = (max(box[0]-pad, 0), max(box[1]-pad, 0), min(box[2]+pad, im.width), min(box[3]+pad, im.height))
        im, gray = im.crop(box), gray.crop(box)
    alpha = gray.point(lambda v: 0 if v >= 246 else min(255, int((246 - v) * 2.2)))
    im.putalpha(alpha)
    im.thumbnail((max_px, max_px))
    buf = io.BytesIO()
    im.save(buf, "PNG", optimize=True)
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()


def e(s):
    return html.escape(str(s or ""))


def val(s, label="확인 필요"):
    """빈 값은 '확인 필요' 빈칸으로 — 추측한 숫자를 넣지 않기 위한 장치."""
    if s is None or str(s).strip() == "":
        return f'<span class="blank">{label}</span>'
    return e(s)


def _head(spec, kind_label, title1, title2, hero_uri):
    return f"""
<div class="head">
  <div class="top"><span class="pill">오늘의 담보 공부</span><span class="topic">{e(spec.get('topic'))}</span>
  <span class="date">{e(spec.get('date_label'))} &nbsp;|&nbsp; {e(kind_label)}</span></div>
  <div class="t1">{e(title1)}</div><div class="t2">{e(title2)}</div>
  <div class="cov">{e(spec.get('coverage'))}</div>
  <div class="prod">{val(spec.get('product'))}</div>
  {f'<img class="hero" src="{hero_uri}">' if hero_uri else ''}
</div>"""


def _foot(spec):
    todo = spec.get("todo") or []
    t = f'<div class="todo">확인 필요 · {" · ".join(e(x) for x in todo)}</div>' if todo else ""
    return f"""<div class="foot">{t}<div class="src">{e(spec.get('source'))}</div>
<div class="warn">{e(spec.get('notice') or '판매자 교육용 · 준법 확인 전 초안')}</div></div>"""


def _doc(body):
    return f"<!doctype html><html><head><meta charset='utf-8'><style>{CSS % {'w': CARD_W, 'h': CARD_H}}</style></head><body><div class='card'>{body}</div></body></html>"


def render_basis_html(spec, art_dir=None):
    b = spec["basis"]
    rows = []
    for i, r in enumerate(b["rows"]):
        bg, fg = TINTS[i % len(TINTS)]
        img = load_art(r.get("art"), art_dir, 260)
        rows.append(f"""
<div class="row" style="background:{bg}">
  <div class="c1">{f'<img src="{img}">' if img else ''}<div><div class="nm">{e(r['name'])}</div><div class="wh" style="color:{fg}">{e(r.get('when'))}</div></div></div>
  <div class="c2">{e(r.get('how'))}</div>
  <div class="c3"><div class="amt" style="color:{fg}">{val(r.get('amount'))}</div><div class="sub">{e(r.get('amount_note'))}</div></div>
</div>""")
    band = b.get("band") or {}
    band_html = f"""
<div class="band"><div class="bl"><div class="bt">{e(band.get('title'))}</div><div class="bs">{e(band.get('sub'))}</div></div>
<div class="bc">{e(band.get('calc'))}</div><div class="bv">{val(band.get('value'))}</div></div>""" if band else ""
    how = "".join(f"<p>{x}</p>" for x in (b.get("how_lines") or []))   # how_lines는 <b> 강조 허용(내부 작성 문구만)
    body = _head(spec, b.get("label", "기준 1/2"), b["title1"], b["title2"], load_art(b.get("hero"), art_dir)) + f"""
<div class="body">
  <div class="lead">{e(b.get('lead'))}</div><div class="lead2">{e(b.get('lead2'))}</div>
  <div class="th"><div class="c1">치료 종류</div><div class="c2">어떻게 나오나요?</div><div class="c3">받는 금액</div></div>
  {''.join(rows)}
  {band_html}
  <div class="how"><h3>{e(b.get('how_title', '금액은 이렇게 쌓여요'))}</h3>{how}</div>
</div>""" + _foot(spec)
    return _doc(body)


def render_case_html(spec, art_dir=None):
    c = spec["cases"]
    items = []
    for i, k in enumerate(c["items"][:3]):
        bg, fg = TINTS[i % len(TINTS)]
        img = load_art(k.get("art"), art_dir, 340)
        items.append(f"""
<div class="case" style="background:{bg}">
  {f'<img src="{img}">' if img else ''}
  <div class="cb">
    <div class="tag" style="color:{fg}">{i+1:02d} &nbsp;{e(k.get('who'))}</div>
    <div class="q">{e(k.get('question'))}</div>
    <div class="tr">{e(k.get('treatments'))}</div>
    <div class="calc"><div class="f">{e(k.get('calc'))}</div><div class="v" style="color:{fg}">{val(k.get('total'))}</div></div>
    <div class="cmp">{e(k.get('compare'))}</div>
  </div>
</div>""")
    talk = "".join(f"<p>“{e(x)}”</p>" for x in (c.get("talk") or []))
    body = _head(spec, c.get("label", "사례 2/2"), c["title1"], c["title2"], load_art(c.get("hero"), art_dir)) + f"""
<div class="body">
  <div class="lead">{e(c.get('lead'))}</div><div class="lead2">{e(c.get('lead2'))}</div>
  {''.join(items)}
  <div class="talk"><h3>고객에게 이렇게 말해 보세요</h3>{talk}</div>
</div>""" + _foot(spec)
    return _doc(body)


FILES = ("dambo_1", "dambo_2")          # 보관함 파일 이름(영문만 — 보관함 서버 규칙)


def render_pages(spec, art=None):
    return [(FILES[0], render_basis_html(spec, art)), (FILES[1], render_case_html(spec, art))]


def art_names(spec):
    """spec이 가리키는 삽화 이름 전부(올리기·내려받기용)."""
    b, c = spec.get("basis") or {}, spec.get("cases") or {}
    names = [b.get("hero"), c.get("hero")] + [r.get("art") for r in b.get("rows") or []] + [k.get("art") for k in c.get("items") or []]
    return list(dict.fromkeys(art_key(n) for n in names if n))




# ---------- PNG ----------
def screenshot(pages, out_dir):
    """[(이름, html)] → out_dir/이름.png (2배). 크롬(Playwright)이 기본, 크롬이 없는 곳(미리 보기)은 WeasyPrint로."""
    os.makedirs(out_dir, exist_ok=True)
    paths = []
    try:
        from playwright.sync_api import sync_playwright
        with sync_playwright() as p:
            browser = None
            for kw in ([{"executable_path": os.environ["CARD_CHROME_PATH"]}] if os.environ.get("CARD_CHROME_PATH") else []) + [{"channel": "chrome"}, {}]:
                try:
                    browser = p.chromium.launch(args=["--no-sandbox", "--font-render-hinting=none"], **kw)
                    break
                except Exception:
                    continue
            if browser:
                try:
                    page = browser.new_page(viewport={"width": CARD_W, "height": CARD_H}, device_scale_factor=2)
                    for name, doc in pages:
                        page.set_content(doc, wait_until="networkidle")
                        page.evaluate("document.fonts.ready.then(() => true)")
                        path = os.path.join(out_dir, f"{name}.png")
                        page.screenshot(path=path, clip={"x": 0, "y": 0, "width": CARD_W, "height": CARD_H})
                        paths.append(path)
                finally:
                    browser.close()
                return paths
    except ImportError:
        pass
    try:
        import weasyprint
    except ImportError:
        log("[담보 공부] 크롬도 WeasyPrint도 없음 → PNG 생략")
        return []
    for name, doc in pages:
        with tempfile.TemporaryDirectory() as td:
            pdf, stem = os.path.join(td, "c.pdf"), os.path.join(td, "c")
            weasyprint.HTML(string=doc).write_pdf(pdf)
            subprocess.run(["pdftoppm", "-png", "-r", "192", "-singlefile", pdf, stem], check=True)
            path = os.path.join(out_dir, f"{name}.png")
            shutil.move(stem + ".png", path)
            paths.append(path)
    return paths


# ---------- 앱 보관함(그날 카드에 붙이기) ----------
KST = timezone(timedelta(hours=9))
CHANNEL = "담보공부"
SPEC_PREFIX = "owner/dambo/spec/"
ART_PREFIX = "owner/dambo/art/"
OWNER_PREFIX = "owner/cards/"           # morning_cards.OWNER_PREFIX와 같은 칸
CARD_TTL_SECONDS = 400 * 86400
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
WEEK = "월화수목금토일"


def log(msg):
    print(msg, flush=True)


def spec_digest(raw):
    return hashlib.sha256(raw).hexdigest()[:12]


def card_entries(spec):
    """앱 '이날 카드' 목록에 들어갈 두 줄."""
    b, c = spec.get("basis") or {}, spec.get("cases") or {}
    cov = spec.get("coverage", "")
    return [
        {"file": FILES[0] + ".png", "tag": f"{CHANNEL} · 기준", "title": f"{b.get('title1', '')} {b.get('title2', '')}".strip(),
         "sub": cov, "channel": CHANNEL, "source": "", "link": ""},
        {"file": FILES[1] + ".png", "tag": f"{CHANNEL} · 사례", "title": f"{c.get('title1', '')} {c.get('title2', '')}".strip(),
         "sub": cov, "channel": CHANNEL, "source": "", "link": ""},
    ]


def day_label(day):
    return f"{day.month}/{day.day}({WEEK[day.weekday()]})"


def merge_into_day(record, entries, date, label, digest):
    """그날 카드 정보(day.json)에 담보 공부 2장을 붙인다. 그날 아침열기 카드가 아직 없으면 담보 공부만으로 만든다.
    같은 날 다시 찍으면 예전 담보 공부 줄은 바꾼다(겹치지 않게)."""
    if not record or not record.get("cover"):
        return {"date": date, "label": label, "src": "dambo",
                "cover": {"file": entries[0]["file"], "title": entries[0]["title"], "headlines": ["담보 공부"]},
                "cards": entries[1:], "dambo": digest}
    rec = json.loads(json.dumps(record))
    rec["cards"] = [x for x in rec.get("cards") or [] if x.get("channel") != CHANNEL]
    if str(rec["cover"].get("file", "")).startswith("dambo_"):
        rec["cover"] = {"file": entries[0]["file"], "title": entries[0]["title"], "headlines": ["담보 공부"]}
        rec["cards"] = entries[1:] + rec["cards"]
    else:
        rec["cards"] += entries
    rec["dambo"] = digest
    return rec


def carry_over(old, new):
    """morning_cards가 그날 카드(day.json)를 새로 쓸 때, 먼저 붙어 있던 담보 공부 줄을 잃지 않게 옮겨 준다."""
    if not old or not new:
        return new
    keep = [x for x in old.get("cards") or [] if x.get("channel") == CHANNEL]
    cv = old.get("cover") or {}
    if str(cv.get("file", "")).startswith("dambo_"):
        keep.insert(0, {"file": cv["file"], "tag": f"{CHANNEL} · 기준", "title": cv.get("title", ""), "sub": "",
                        "channel": CHANNEL, "source": "", "link": ""})
    if not keep:
        return new
    for x in keep:                     # 보관함 목록(index)이 읽는 칸은 꼭 채워 둔다
        for k, v in (("tag", CHANNEL), ("title", ""), ("sub", ""), ("channel", CHANNEL), ("source", ""), ("link", "")):
            x.setdefault(k, v)
    have = {x.get("file") for x in new.get("cards") or []} | {(new.get("cover") or {}).get("file")}
    new["cards"] = list(new.get("cards") or []) + [x for x in keep if x.get("file") not in have]
    if old.get("dambo"):
        new["dambo"] = old["dambo"]
    return new


def day_tags(record):
    return list(dict.fromkeys(x.get("channel") for x in record.get("cards") or [] if x.get("channel"))) or ["전속"]


class KV:
    def __init__(self, acct, token):
        import requests
        import card_news as cn
        self.r = requests
        self.auth = {"Authorization": f"Bearer {token}"}
        ns = cn._kv_namespace_id(requests, acct, self.auth)
        if not ns:
            raise RuntimeError("보관함 KV 없음")
        self.base = f"{cn.CF_API}/accounts/{acct}/storage/kv/namespaces/{ns}/values"

    def get(self, key):
        r = self.r.get(f"{self.base}/{urllib.parse.quote(key, safe='')}", headers=self.auth, timeout=30)
        if r.status_code == 404:
            return None
        if r.status_code >= 300:
            raise RuntimeError(f"읽기 HTTP {r.status_code}")
        return r.content

    def put(self, key, data, ttl=None):
        r = self.r.put(f"{self.base}/{urllib.parse.quote(key, safe='')}", headers={**self.auth, "Content-Type": "application/octet-stream"},
                       params={"expiration_ttl": ttl} if ttl else None, data=data, timeout=60)
        if r.status_code >= 300:
            raise RuntimeError(f"쓰기 HTTP {r.status_code}")


def run(day=None, force=False, kv=None, shot=screenshot, out_dir=None):
    """그날 spec이 보관함에 있으면 2장을 찍어 그날 카드에 붙인다. 반환: 'none' | 'same' | 'done' | 'fail'."""
    day = day or datetime.now(KST).date()
    date = day.strftime("%Y-%m-%d")
    if kv is None:
        acct, token = os.environ.get("CF_ACCOUNT_ID", ""), os.environ.get("CF_API_TOKEN", "")
        if not (acct and token):
            log("[담보 공부] 보관함 설정 없음 → 생략")
            return "none"
        kv = KV(acct, token)
    raw = kv.get(SPEC_PREFIX + date + ".json")
    if not raw:
        log(f"[담보 공부] {date} 카드 내용 없음 → 생략")
        return "none"
    digest = spec_digest(raw)
    day_raw = kv.get(f"{OWNER_PREFIX}{date}/day.json")
    record = json.loads(day_raw.decode("utf-8")) if day_raw else None
    if record and record.get("dambo") == digest and not force:
        log("[담보 공부] 같은 내용으로 이미 붙어 있음 → 생략")
        return "same"
    spec = json.loads(raw.decode("utf-8"))
    art = {}
    for n in art_names(spec):
        data = kv.get(ART_PREFIX + n + ".png")
        if data:
            art[n] = data
        else:
            log(f"[담보 공부] 삽화 없음(그림 자리 비움): {n}")
    pngs = shot(render_pages(spec, art), out_dir or tempfile.mkdtemp(prefix="dambo_"))
    if len(pngs) != len(FILES):
        log("[담보 공부] PNG를 못 찍음 → 붙이지 않음")
        return "fail"
    for p in pngs:
        with open(p, "rb") as f:
            kv.put(f"{OWNER_PREFIX}{date}/{os.path.basename(p)}", f.read(), ttl=CARD_TTL_SECONDS)
    rec = merge_into_day(record, card_entries(spec), date, (record or {}).get("label") or day_label(day), digest)
    kv.put(f"{OWNER_PREFIX}{date}/day.json", json.dumps(rec, ensure_ascii=False).encode("utf-8"), ttl=CARD_TTL_SECONDS)
    import card_news as cn
    idx_raw = kv.get(OWNER_PREFIX + "index.json")
    try:
        index = json.loads(idx_raw.decode("utf-8")) if idx_raw else {}
    except ValueError:
        index = {}
    merged = cn.merge_index(index, rec)
    for d in merged["days"]:
        if d["date"] == date:
            d["tags"] = day_tags(rec)
    kv.put(OWNER_PREFIX + "index.json", json.dumps(merged, ensure_ascii=False).encode("utf-8"))
    log(f"[담보 공부] {date} 그날 카드에 2장 붙임")
    return "done"


# ---------- 자료실(승현님만) 칸: Gmail로 받기 ----------
# 2027-01-01 승현님: "배경자료를 자료실로 바꾸고 거기에 하나씩 올리자" → 담보 공부 카드는 '승현님만 먼저'(준법 확인 전).
# Duet이 다 찍은 카드 PNG를 승현님 Gmail에서 승현님 Gmail로 보낸다: 제목 'DAMBO-CARD 날짜', 첨부 dambo_bundle.json
#   {"date": "YYYY-MM-DD", "title": "...", "cards": [{"file": "dambo_1.png", "title": "...", "tag": "..."}], "png": {"dambo_1.png": base64}}
# 'library_inbox' 작업이 '보낸편지함'에서만 꺼내(남이 보낸 메일은 안 씀) 비공개 보관함 owner/library/ 에 넣는다.
# 앱 '자료실' 탭 맨 위 '승현님만' 칸이 승현님 코드로만 읽는다. 공개 리포·로그에는 내용이 남지 않는다.
INBOX_SUBJECT = "DAMBO-CARD"
BUNDLE_NAME = "dambo_bundle.json"
LIB_PREFIX = "owner/library/"
LIB_FILE_RE = re.compile(r"^[0-9A-Za-z_-]{1,40}\.png$")      # 보관함 서버 FILE_RE와 같게
BUNDLE_MAX = 20_000_000


def _sent_box(M):
    typ, boxes = M.list()
    for b in boxes or []:
        line = b.decode("utf-8", "replace") if isinstance(b, bytes) else str(b)
        if "\\Sent" in line:
            m = re.search(r'"([^"]+)"\s*$', line) or re.search(r"(\S+)\s*$", line)
            if m:
                return m.group(1)
    return None


def parse_bundle(raw):
    """첨부 묶음 검사 → (record, {파일: png bytes}). 틀리면 ValueError."""
    if len(raw) > BUNDLE_MAX:
        raise ValueError("too big")
    b = json.loads(raw.decode("utf-8"))
    date = b.get("date")
    if not (isinstance(date, str) and DATE_RE.match(date)):
        raise ValueError("date")
    pngs = {}
    for name, data in (b.get("png") or {}).items():
        if not LIB_FILE_RE.match(name):
            raise ValueError("file name")
        png = base64.b64decode(data)
        if not png.startswith(b"\x89PNG"):
            raise ValueError("png")
        pngs[name] = png
    cards = []
    for c in b.get("cards") or []:
        f = str(c.get("file", ""))
        if f in pngs:
            cards.append({"file": f, "tag": str(c.get("tag") or "담보 공부")[:40], "title": str(c.get("title") or "")[:120],
                          "sub": "", "channel": CHANNEL, "source": "", "link": ""})
    if not cards:
        raise ValueError("cards")
    y, m, d = (int(x) for x in date.split("-"))
    from datetime import date as _d
    rec = {"date": date, "label": day_label(_d(y, m, d)),
           "cover": {"file": cards[0]["file"], "title": str(b.get("title") or cards[0]["title"])[:120], "headlines": ["담보 공부"],
                     "tag": cards[0]["tag"], "card_title": cards[0]["title"]},   # 자료실 격자가 첫 장도 담보별로 묶게
           "cards": cards[1:], "digest": hashlib.sha256(raw).hexdigest()[:12]}
    return rec, pngs


def fetch_bundles(user, password, since_days=14):
    """보낸편지함의 'DAMBO-CARD' 메일 첨부 → [raw bytes] (같은 날짜는 나중 메일이 이김, 날짜순)."""
    import email
    import email.utils
    import imaplib
    M = imaplib.IMAP4_SSL("imap.gmail.com", 993, timeout=60)
    out = []
    try:
        M.login(user, password)
        box = _sent_box(M)
        if not box:
            log("[담보 공부] 보낸편지함을 못 찾음")
            return []
        M.select(f'"{box}"', readonly=True)
        d = datetime.now(KST).date() - timedelta(days=since_days)
        since = f"{d.day:02d}-{'Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec'.split()[d.month - 1]}-{d.year}"
        typ, data = M.uid("SEARCH", None, "SINCE", since, "SUBJECT", INBOX_SUBJECT)
        for uid in (data[0] or b"").split():
            typ, msg = M.uid("FETCH", uid, "(RFC822)")
            raw = next((x[1] for x in msg or [] if isinstance(x, tuple)), None)
            if not raw:
                continue
            m = email.message_from_bytes(raw)
            if email.utils.parseaddr(m.get("From", ""))[1].lower() != user.lower():
                continue
            for part in m.walk():
                if (part.get_filename() or "") == BUNDLE_NAME:
                    out.append(part.get_payload(decode=True) or b"")
    finally:
        try:
            M.logout()
        except Exception:
            pass
    return out


def library_store(kv, rec, pngs):
    """같은 묶음이면 건너뛴다. 넣었으면 True."""
    import card_news as cn
    key = f"{LIB_PREFIX}{rec['date']}/day.json"
    old = kv.get(key)
    if old:
        try:
            if json.loads(old.decode("utf-8")).get("digest") == rec["digest"]:
                return False
        except ValueError:
            pass
    for name, png in pngs.items():
        kv.put(f"{LIB_PREFIX}{rec['date']}/{name}", png, ttl=CARD_TTL_SECONDS)
    kv.put(key, json.dumps(rec, ensure_ascii=False).encode("utf-8"), ttl=CARD_TTL_SECONDS)
    idx_raw = kv.get(LIB_PREFIX + "index.json")
    try:
        index = json.loads(idx_raw.decode("utf-8")) if idx_raw else {}
    except ValueError:
        index = {}
    merged = cn.merge_index(index, rec)
    for d in merged["days"]:
        if d["date"] == rec["date"]:
            d["tags"] = ["담보 공부"]
    kv.put(LIB_PREFIX + "index.json", json.dumps(merged, ensure_ascii=False).encode("utf-8"))
    return True


def library_inbox(kv=None, bundles=None):
    if bundles is None:
        user = os.environ.get("MAIL_USERNAME", "").strip()
        pw = re.sub(r"\s+", "", os.environ.get("MAIL_APP_PASSWORD", ""))
        if not (user and pw):
            log("[담보 공부] 메일 설정 없음 → 생략")
            return 0
        bundles = fetch_bundles(user, pw)
    parsed = {}
    for raw in bundles:
        try:
            rec, pngs = parse_bundle(raw)
            parsed[rec["date"]] = (rec, pngs)
        except Exception as e:
            log(f"[담보 공부] 묶음 형식이 틀려 건너뜀: {type(e).__name__}")
    if not parsed:
        log("[담보 공부] 새로 온 담보 공부 카드 없음")
        return 0
    if kv is None:
        kv = KV(os.environ["CF_ACCOUNT_ID"], os.environ["CF_API_TOKEN"])
    n = 0
    for date in sorted(parsed):
        rec, pngs = parsed[date]
        if library_store(kv, rec, pngs):
            n += 1
            log(f"[담보 공부] {date} 카드 {len(pngs)}장을 자료실(승현님만)에 넣음")
    if not n:
        log("[담보 공부] 이미 넣은 카드뿐 → 그대로")
    return n


def bundle_from_pngs(date, title, cards, out_path):
    """Duet 쪽: 찍은 PNG로 메일 첨부 묶음 만들기. cards=[(png 경로, 제목, 꼬리표)]"""
    b = {"date": date, "title": title, "cards": [], "png": {}}
    for i, (path, t, tag) in enumerate(cards, 1):
        name = f"dambo_{i}.png"
        b["cards"].append({"file": name, "title": t, "tag": tag})
        b["png"][name] = base64.b64encode(open(path, "rb").read()).decode()
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(b, f, ensure_ascii=False)
    return out_path


# ---------- PC에서 올리기 ----------
def _wrangler_ns_id(worker_dir):
    out = subprocess.run(["npx", "wrangler", "kv", "namespace", "list"], cwd=worker_dir, capture_output=True, text=True, shell=os.name == "nt")
    m = re.search(r"\[.*\]", out.stdout, re.S)
    for ns in json.loads(m.group(0)) if m else []:
        if ns.get("title") == "achim-cards":
            return ns["id"]
    raise RuntimeError("wrangler로 achim-cards 보관함을 못 찾음(npx wrangler login 확인)")


def upload(spec_path, art_dir, date=None):
    raw = open(spec_path, "rb").read()
    spec = json.loads(raw.decode("utf-8"))
    date = date or spec.get("date")
    if not (date and DATE_RE.match(date)):
        raise SystemExit("날짜(YYYY-MM-DD)가 없음: spec의 date 또는 --date")
    items = [(SPEC_PREFIX + date + ".json", raw)]
    for n in art_names(spec):
        p = os.path.join(art_dir, n + ".png")
        if os.path.exists(p):
            items.append((ART_PREFIX + n + ".png", open(p, "rb").read()))
        else:
            log(f"[담보 공부] 삽화 파일 없음(그림 자리 비움): {p}")
    acct, token = os.environ.get("CF_ACCOUNT_ID", ""), os.environ.get("CF_API_TOKEN", "")
    if acct and token:
        kv = KV(acct, token)
        for k, data in items:
            kv.put(k, data)
    else:
        wd = os.path.join(os.path.dirname(os.path.abspath(__file__)), "worker")
        ns = _wrangler_ns_id(wd)
        with tempfile.TemporaryDirectory() as td:
            for i, (k, data) in enumerate(items):
                f = os.path.join(td, f"{i}.bin")
                open(f, "wb").write(data)
                subprocess.run(["npx", "wrangler", "kv", "key", "put", k, "--namespace-id", ns, "--path", f, "--remote"],
                               cwd=wd, check=True, shell=os.name == "nt")
    log(f"[담보 공부] {date} 올림: 내용 1개 + 삽화 {len(items) - 1}개 → 다음 평일 아침 카드 작업 때(또는 수동 실행) 붙음")


def main(argv=None):
    ap = argparse.ArgumentParser(description="오늘의 담보 공부 카드")
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run", help="보관함의 그날 내용으로 찍어서 그날 카드에 붙이기")
    r.add_argument("--date")
    r.add_argument("--force", action="store_true")
    sub.add_parser("library-inbox", help="Gmail 보낸편지함의 DAMBO-CARD 카드를 자료실(승현님만)에 넣기")
    u = sub.add_parser("upload", help="PC에서 내용·삽화를 보관함에 올리기")
    u.add_argument("spec")
    u.add_argument("--art-dir", required=True)
    u.add_argument("--date")
    v = sub.add_parser("render", help="미리 보기(PNG·HTML을 폴더에)")
    v.add_argument("spec")
    v.add_argument("--art-dir", required=True)
    v.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    if a.cmd == "run":
        day = datetime.strptime(a.date, "%Y-%m-%d").date() if a.date else None
        force = a.force or os.environ.get("DAMBO_FORCE") == "1"
        try:
            run(day, force=force)
        except Exception as e:      # 아침 카드 작업 전체를 막지 않는다
            log(f"[담보 공부] 실패(다른 카드는 그대로): {type(e).__name__}")
        return 0
    if a.cmd == "library-inbox":
        try:
            library_inbox()
        except Exception as e:
            log(f"[담보 공부] 자료실 넣기 실패: {type(e).__name__}")
            return 1
        return 0
    if a.cmd == "upload":
        upload(a.spec, a.art_dir, a.date)
        return 0
    spec = json.load(open(a.spec, encoding="utf-8"))
    pages = render_pages(spec, a.art_dir)
    os.makedirs(a.out, exist_ok=True)
    for name, doc in pages:
        open(os.path.join(a.out, name + ".html"), "w", encoding="utf-8").write(doc)
    for p in screenshot(pages, a.out):
        print(p)
    return 0


if __name__ == "__main__":
    sys.exit(main())
