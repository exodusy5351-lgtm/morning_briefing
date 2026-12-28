"""verify 스킬: 사이트(PWA)를 내 컴퓨터에서 띄워 실제 브라우저로 누르며 확인한다.
사용: python site_smoke.py <사이트 폴더> <kv 폴더> <결과 json> [--chrome 경로]
- 사이트 폴더: 저장소 사본(새벽 수집을 돌린 뒤의 index.html이 있는 곳)
- kv 폴더: run_cards.py·run_briefing.py가 가짜 KV에 올린 카드들 → worker_local.mjs로 카드 보관함 서버를 띄움
- 브라우저: playwright 기본 chromium → 없으면 --chrome/CARD_CHROME_PATH 경로
바깥 사이트(글꼴·기사 원문)는 모두 막고, 카드 보관함 주소(*.workers.dev)만 내 컴퓨터 Worker로 돌린다."""
import functools
import http.server
import json
import os
import re
import socket
import subprocess
import sys
import threading
import time
import urllib.parse

here = os.path.dirname(os.path.abspath(__file__))
site, kv_dir, out_path = (os.path.abspath(p) for p in sys.argv[1:4])
chrome = None
if "--chrome" in sys.argv:
    chrome = sys.argv[sys.argv.index("--chrome") + 1]
chrome = chrome or os.environ.get("CARD_CHROME_PATH") or None
OWNER, RC = "verify-owner-1234", "verify-rc-5678"
results = []


def rec(item, ok, detail=""):
    results.append({"item": "[사이트] " + item, "status": "PASS" if ok else "FAIL", "detail": str(detail)[:400],
                    "step": "3" if item.startswith("예외") else "2"})
    print(("PASS " if ok else "FAIL ") + item + (f" — {detail}" if detail else ""), flush=True)


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


class QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass


def main():
    sp, wp = free_port(), free_port()
    origin = f"http://127.0.0.1:{sp}"
    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", sp), functools.partial(QuietHandler, directory=site))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    wproc = subprocess.Popen(["node", os.path.join(here, "worker_local.mjs"), os.path.join(site, "worker", "src"), kv_dir, str(wp), origin],
                             stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    line = ""
    for _ in range(50):
        line = wproc.stdout.readline()
        if "WORKER_READY" in line or wproc.poll() is not None:
            break
    if "WORKER_READY" not in line:
        rec("카드 보관함 Worker 띄우기", False, line or "Worker가 시작하지 않음")
        return finish()
    rec("카드 보관함 Worker 띄우기", True, f"127.0.0.1:{wp}")
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        rec("브라우저 준비(playwright)", False, "playwright 미설치")
        return finish()
    vsw = re.search(r"VERSION\s*=\s*'([^']+)'", open(os.path.join(site, "sw.js"), encoding="utf-8").read()).group(1)
    with sync_playwright() as p:
        browser = None
        tries = ([{"executable_path": chrome}] if chrome else []) + [{}, {"channel": "chrome"}]
        errs = []
        for kw in tries:
            try:
                browser = p.chromium.launch(args=["--no-sandbox"], **kw)
                break
            except Exception as e:
                errs.append(f"{kw or 'chromium'}: {type(e).__name__}")
        if not browser:
            rec("브라우저 준비(playwright)", False, "; ".join(errs))
            return finish()
        rec("브라우저 준비(playwright)", True, browser.version)
        try:
            run_checks(browser, origin, wp, vsw)
        except Exception as e:   # 기다리던 화면이 안 뜨는 등 도중에 멈춤 → 그 자리에서 실패로 기록(뒤 항목은 못 봄)
            last = results[-1]["item"] if results else "-"
            rec("화면 확인 도중 멈춤(이 뒤 항목은 확인 못 함)", False, f"마지막 통과 '{last}' 다음에서 {type(e).__name__}: {str(e)[:200]}")
        finally:
            browser.close()
            wproc.terminate()
            httpd.shutdown()
    return finish()


def make_ctx(browser, wp, state, offline_worker=False):
    ctx = browser.new_context(viewport={"width": 390, "height": 844}, service_workers="allow")
    page_errors, console_errors = [], []

    def route(r):
        u = urllib.parse.urlparse(r.request.url)
        if u.hostname in ("127.0.0.1", "localhost"):
            return r.continue_()
        if u.hostname and re.fullmatch(r"achim-cards\.[a-z0-9-]+\.workers\.dev", u.hostname):
            if offline_worker or state.get("worker_down"):
                return r.abort("internetdisconnected")
            try:
                resp = r.fetch(url=f"http://127.0.0.1:{wp}{u.path}" + (f"?{u.query}" if u.query else ""))
                return r.fulfill(response=resp)
            except Exception:
                return r.abort()
        return r.abort("blockedbyclient")   # 바깥 사이트(글꼴·기사·유튜브 등)
    ctx.route("**/*", route)

    def on_page(pg):
        pg.on("pageerror", lambda e: page_errors.append(str(e)))
        pg.on("console", lambda m: console_errors.append(m.text) if m.type == "error" else None)
    ctx.on("page", on_page)
    return ctx, page_errors, console_errors


def real_console_errors(errs):
    # 바깥 주소를 일부러 막아 생기는 '불러오기 실패'만 뺀다(그 밖의 오류는 모두 실패로 본다)
    return [e for e in errs if "ERR_BLOCKED_BY_CLIENT" not in e and "net::ERR_INTERNET_DISCONNECTED" not in e
            and "Failed to load resource" not in e]


def visible_cards(page):
    return page.evaluate("""() => [...document.querySelectorAll('.grid .card')].filter(c => c.offsetParent !== null).length""")


def run_checks(browser, origin, wp, vsw):
    state = {}
    ctx, perr, cerr = make_ctx(browser, wp, state)
    page = ctx.new_page()
    page.goto(origin + "/index.html", wait_until="load")
    page.wait_for_timeout(800)

    # ---- 정상: 첫 화면 ----
    hdr = page.inner_text("header .brand p")
    m = re.search(r"기사\s*(\d+)건", hdr)
    n_hdr = int(m.group(1)) if m else -1
    n_cards = page.locator(".grid .card").count()
    rec("첫 화면: 머리말 '기사 N건' = 기사 카드 수", m is not None and n_hdr == n_cards and n_cards > 0, f"머리말 {n_hdr}건, 카드 {n_cards}개")
    tabs = page.evaluate("() => [...document.querySelectorAll('.app-tabs button')].map(b => b.dataset.v)")
    rec("앱 아래 탭 4개(카드뉴스·오늘 기사·배경자료·지난 기사), 보관함·자료실은 숨김", tabs == ["cards", "news", "bg", "hist"], tabs)
    rec("처음 온 사람은 '오늘 기사'부터", not page.evaluate("() => /view-(cards|hist|bg|arch|lib)/.test(document.body.className)"),
        page.evaluate("() => document.body.className"))
    shares = page.locator(".grid .card .share-btn").count()
    rec("모든 기사 카드에 공유 버튼", shares == n_cards, f"공유 버튼 {shares}개 / 카드 {n_cards}개")

    # 분야 탭: 누르면 보이는 카드 수 = 탭 옆 숫자 (전체보기는 '꼭 볼 3건'에 오른 카드를 뺌)
    btns = page.locator(".tab-btn")
    bad = []
    for i in range(btns.count()):
        b = btns.nth(i)
        label = b.inner_text().strip().replace("\n", " ")
        want = int(b.locator(".tab-count").inner_text().strip())
        b.click()
        page.wait_for_timeout(150)
        got = visible_cards(page)
        top3 = page.locator(".grid .card.in-top3").count()
        expect = want - top3 if "전체" in label else want
        if got != expect:
            bad.append(f"{label}: 보임 {got}, 기대 {expect}")
    rec("분야 탭마다 보이는 카드 수가 탭 숫자와 맞음", not bad and btns.count() > 0, "; ".join(bad) or f"탭 {btns.count()}개 확인")
    page.locator(".tab-btn").first.click()

    # 지난 기사
    page.click(".app-tabs [data-v=hist]")
    page.wait_for_function("() => { const t = document.querySelector('#hist-view').innerText; return t && !/불러오는 중/.test(t); }", timeout=10000)
    rows = page.locator("#hist-view .hs-row").count()
    rec("지난 기사 탭: 보관함 목록이 뜸", rows > 0 and "불러오지 못했어요" not in page.inner_text("#hist-view"), f"{rows}건")
    q = page.locator("#hist-view .cv-search")
    if q.count():
        first_title = page.locator("#hist-view .hs-title").first.inner_text()[:4]
        q.fill(first_title)
        page.wait_for_timeout(500)
        r2 = page.locator("#hist-view .hs-row").count()
        rec("지난 기사 찾기: 검색어를 넣으면 목록이 줄고 맞는 기사가 남음", 0 < r2 <= rows, f"'{first_title}' → {r2}건")

    # 배경자료
    page.click(".app-tabs [data-v=bg]")
    page.wait_for_function("() => { const t = document.querySelector('#bg-view').innerText; return t && !/불러오는 중/.test(t); }", timeout=10000)
    page.wait_for_timeout(300)
    items = page.locator("#bg-view .bg-item").count()
    rec("배경자료 탭: 자료 목록이 뜸", items > 0 and "못 불러왔어요" not in page.inner_text("#bg-view"), f"{items}건")

    # 카드뉴스: 코드 없으면 잠금 화면
    page.click(".app-tabs [data-v=cards]")
    page.wait_for_selector("#cards-view .cv-lock input", timeout=5000)
    rec("카드뉴스 탭: 코드 없으면 잠금 화면", True)
    page.fill("#cards-view .cv-lock input", "wrong-code-0000")
    page.click("#cards-view .cv-lock button[type=submit]")
    page.wait_for_function("() => /코드가 맞지 않아요/.test(document.querySelector('#cards-view .cv-err').textContent)", timeout=8000)
    rec("틀린 코드: '코드가 맞지 않아요' 안내", True)

    # 승현님 코드 → 보관함·자료실 탭이 생기고 아침열기 카드가 그림까지 뜸
    page.fill("#cards-view .cv-lock input", OWNER)
    page.click("#cards-view .cv-lock button[type=submit]")
    page.wait_for_selector("#cards-view .cv-src, #cards-view .cv-slide, #cards-view .cv-empty", timeout=10000)
    tabs = page.evaluate("() => [...document.querySelectorAll('.app-tabs button')].map(b => b.dataset.v)")
    rec("승현님 코드: 보관함·자료실 탭이 생김", "arch" in tabs and "lib" in tabs, tabs)
    sw = page.locator("#cards-view .cv-src button", has_text="아침열기")
    if sw.count():
        sw.first.click()
    page.wait_for_selector("#cards-view .cv-slide img", timeout=10000)
    page.wait_for_function("() => [...document.querySelectorAll('#cards-view .cv-slide img')].slice(0,2).every(i => i.complete && i.naturalWidth > 0)", timeout=15000)
    n_slides = page.locator("#cards-view .cv-slide").count()
    want = expected_owner_slides()
    rec("신단장의 아침열기 카드: 표지+장별 카드가 그림까지 뜸", n_slides == want and want > 0, f"슬라이드 {n_slides}장 / 보관함 기록 {want}장")

    # 보관함 탭
    page.click(".app-tabs [data-v=arch]")
    page.wait_for_function("() => { const t = document.querySelector('#arch-view').innerText; return t && !/불러오는 중/.test(t); }", timeout=10000)
    arc = page.locator("#arch-view .arc-item").count()
    rec("보관함 탭: 오늘 넣은 아침열기가 목록에 있음", arc >= 1, f"{arc}일")

    # 자료실 탭: 약관 자료가 비어 있어도 화면이 멈추지 않음
    page.click(".app-tabs [data-v=lib]")
    page.wait_for_timeout(1500)
    rec("자료실 탭: 약관 자료가 없을 때도 안내가 뜸(멈추지 않음)", len(page.inner_text("#lib-view").strip()) > 0, page.inner_text("#lib-view")[:60])

    # 새로고침해도 코드·역할 유지 → 카드가 잠금 없이 열림
    page.click(".app-tabs [data-v=cards]")
    page.reload(wait_until="load")
    page.wait_for_timeout(800)
    page.click(".app-tabs [data-v=cards]")
    page.wait_for_selector("#cards-view .cv-slide, #cards-view .cv-src, #cards-view .cv-lock", timeout=10000)
    rec("새로고침 뒤에도 코드 기억(잠금 없이 카드)", page.locator("#cards-view .cv-lock").count() == 0)

    # 서비스워커: 앱 파일이 모두 저장되는지(파일 하나라도 없으면 설치 실패 → 오프라인 안 됨)
    ok_sw = page.evaluate("() => navigator.serviceWorker ? Promise.race([navigator.serviceWorker.ready.then(r => !!r.active), new Promise(ok => setTimeout(() => ok(false), 10000))]) : false")
    cached = page.evaluate(f"() => caches.open('achim-{vsw}').then(c => c.keys()).then(k => k.length)")
    core = len(re.findall(r"'\./[^']*'", open(os.path.join(site, "sw.js"), encoding="utf-8").read().split("];")[0]))
    rec(f"서비스워커 설치·앱 파일 저장(achim-{vsw})", bool(ok_sw) and cached >= core, f"저장 {cached}개 / 목록 {core}개")
    errs = real_console_errors(cerr)
    rec("정상 흐름 중 화면 오류(JS 예외·콘솔 오류) 없음", not perr and not errs, "; ".join(perr + errs)[:400])

    # ---- 예외/변경 ----
    # 1) 인터넷 끊김: 저장된 화면으로 열림
    ctx.set_offline(True)
    try:
        page.reload(wait_until="load")
        page.wait_for_timeout(800)
        ok = "아침열기" in page.inner_text("header")
    except Exception as e:
        ok = False
    rec("예외: 인터넷이 끊겨도 마지막 화면이 열림(오프라인)", ok)
    ctx.set_offline(False)
    ctx.close()

    # 2) 코드가 바뀜(서버가 예전 코드를 거절) → 잠금 화면으로 돌아가 새 코드 안내
    ctx, perr, cerr = make_ctx(browser, wp, state)
    page = ctx.new_page()
    page.goto(origin + "/index.html", wait_until="load")
    page.evaluate("() => { localStorage.setItem('achim_card_code','old-code-9999'); localStorage.setItem('achim_role','rc'); localStorage.setItem('achim_view','cards'); }")
    page.reload(wait_until="load")
    page.wait_for_selector("#cards-view .cv-lock", timeout=10000)
    msg = page.inner_text("#cards-view .cv-err")
    rec("예외: 저장된 코드가 바뀌면 잠금 화면 + '코드가 바뀌었어요'", "바뀌었어요" in msg, msg)
    # 3) RC 코드: 보관함·자료실 탭은 안 보이고 승현님 전용 칸은 막힘
    page.fill("#cards-view .cv-lock input", RC)
    page.click("#cards-view .cv-lock button[type=submit]")
    page.wait_for_selector("#cards-view .cv-slide, #cards-view .cv-empty", timeout=10000)
    want_news = expected_slides("cards")
    if want_news > 0:
        page.wait_for_function("() => [...document.querySelectorAll('#cards-view .cv-slide img')].slice(0,2).every(i => i.complete && i.naturalWidth > 0)", timeout=15000)
    n_news = page.locator("#cards-view .cv-slide").count()
    rec("RC 코드: 새벽 뉴스 카드(표지+기사 카드)가 그림까지 뜸", want_news > 0 and n_news == want_news, f"슬라이드 {n_news}장 / 보관함 기록 {want_news}장")
    tabs = page.evaluate("() => [...document.querySelectorAll('.app-tabs button')].map(b => b.dataset.v)")
    st = page.evaluate("(c) => fetch('https://achim-cards.verify.workers.dev/api/owner/index', {headers: {'X-Card-Code': c}}).then(r => r.status)", RC)
    rec("예외: RC 코드는 보관함·자료실 탭 없음, 승현님 칸은 403", "arch" not in tabs and "lib" not in tabs and st == 403, f"탭 {tabs}, owner 칸 {st}")
    # 4) 예전에 칼럼 탭을 보던 폰(저장된 화면 'col') → 멈추지 않고 카드로
    page.evaluate("() => localStorage.setItem('achim_view','col')")
    page.reload(wait_until="load")
    page.wait_for_timeout(800)
    rec("예외: 예전 '칼럼' 화면 기억 → 카드 화면으로", "view-cards" in page.evaluate("() => document.body.className"))
    # 5) 주소 #hist로 바로 열기(새 창)
    p2 = ctx.new_page()
    p2.goto(origin + "/index.html#hist", wait_until="load")
    p2.wait_for_timeout(800)
    rec("예외: 주소 #hist로 열면 지난 기사 화면", "view-hist" in p2.evaluate("() => document.body.className"))
    p2.close()
    errs = real_console_errors(cerr)
    rec("예외 흐름 중 JS 예외 없음", not perr, "; ".join(perr)[:400])
    ctx.close()

    # 6) 카드 보관함 서버가 안 될 때 → 안내 문구, 화면은 계속
    ctx, perr, cerr = make_ctx(browser, wp, state, offline_worker=True)
    page = ctx.new_page()
    page.goto(origin + "/index.html", wait_until="load")
    page.evaluate(f"() => {{ localStorage.setItem('achim_card_code','{OWNER}'); localStorage.setItem('achim_role','owner'); localStorage.setItem('achim_view','cards'); }}")
    page.reload(wait_until="load")
    page.wait_for_selector("#cards-view .cv-empty", timeout=10000)
    page.wait_for_function("() => !/불러오는 중/.test(document.querySelector('#cards-view').innerText)", timeout=10000)
    t = page.inner_text("#cards-view")
    page.click(".app-tabs [data-v=news]")
    rec("예외: 카드 서버가 안 되면 '불러오지 못했어요' 안내, 기사 화면은 그대로", "불러오지 못했어요" in t and page.locator(".grid .card").count() > 0 and not perr,
        t[:60] + (f" / JS 예외 {perr}" if perr else ""))
    ctx.close()


def expected_slides(prefix):
    """가짜 KV에 올라간 가장 최근 날의 표지+카드 수 (prefix: 'owner/cards' 또는 'cards')"""
    try:
        base = os.path.join(kv_dir, *prefix.split("/"))
        idx = json.load(open(os.path.join(base, "index.json"), encoding="utf-8"))
        d = idx["days"][0]["date"]
        day = json.load(open(os.path.join(base, d, "day.json"), encoding="utf-8"))
        return 1 + len(day["cards"])
    except Exception:
        return -1


def expected_owner_slides():
    return expected_slides("owner/cards")


def finish():
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(results, f, ensure_ascii=False, indent=1)
    return 1 if any(r["status"] == "FAIL" for r in results) else 0


if __name__ == "__main__":
    sys.exit(main())
