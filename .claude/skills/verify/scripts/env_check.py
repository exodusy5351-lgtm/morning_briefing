"""verify 1단계: 실행 환경 확인. 결과: <out json> (PASS / FAIL / SKIP)
FAIL = 검증을 돌릴 수 없음(꼭 있어야 하는 것이 없음). SKIP = 그 항목이 필요한 검증은 '확인하지 못한 항목'으로 감."""
import importlib
import json
import os
import shutil
import subprocess
import sys
import urllib.request

out = sys.argv[1]
res = []


def rec(item, status, detail=""):
    res.append({"item": item, "status": status, "detail": str(detail)[:300]})
    print(f"{status} {item}" + (f" — {detail}" if detail else ""), flush=True)


v = sys.version_info
rec("Python 3.10 이상", "PASS" if v >= (3, 10) else "FAIL", sys.version.split()[0])
for mod, need in (("requests", True), ("holidays", True), ("google.genai", True), ("dotenv", True),
                  ("playwright", False), ("http_ece", False), ("cryptography", False)):
    try:
        importlib.import_module(mod)
        rec(f"파이썬 모듈 {mod}", "PASS")
    except Exception as e:
        rec(f"파이썬 모듈 {mod}", "FAIL" if need else "SKIP",
            f"없음 → pip install {'google-genai' if mod == 'google.genai' else 'python-dotenv' if mod == 'dotenv' else mod.replace('_', '-') if mod != 'http_ece' else 'http_ece'}")
node = shutil.which("node")
if node:
    ver = subprocess.run([node, "--version"], capture_output=True, text=True).stdout.strip()
    major = int(ver.lstrip("v").split(".")[0] or 0)
    rec("Node.js 22 이상(카드 보관함 Worker 시험에 node:sqlite 필요)", "PASS" if major >= 22 else "FAIL", ver)
else:
    rec("Node.js 22 이상(카드 보관함 Worker 시험에 node:sqlite 필요)", "FAIL", "node 없음")
rec("git", "PASS" if shutil.which("git") else "FAIL")

browser = "SKIP"
detail = "playwright 없음"
try:
    from playwright.sync_api import sync_playwright
    chrome = os.environ.get("CARD_CHROME_PATH")
    with sync_playwright() as p:
        errs = []
        for kw in ([{"executable_path": chrome}] if chrome else []) + [{}, {"channel": "chrome"}]:
            try:
                b = p.chromium.launch(args=["--no-sandbox"], **kw)
                pg = b.new_page()
                pg.set_content("<p>한글</p>")
                detail = f"{kw or 'playwright chromium'} {b.version}"
                b.close()
                browser = "PASS"
                break
            except Exception as e:
                errs.append(f"{kw or 'chromium'}: {type(e).__name__}")
        if browser != "PASS":
            detail = "; ".join(errs) + " → python -m playwright install chromium, 안 되면 scripts/fetch_chromium.sh"
except ImportError:
    pass
rec("브라우저(카드 PNG·사이트 화면 확인용)", browser, detail)


def reach(url):
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"}), timeout=8) as r:
            return r.status < 500
    except Exception as e:
        return False


live = reach("https://news.google.com/rss/search?q=%EC%8B%A4%EC%86%90&hl=ko&gl=KR&ceid=KR:ko")
rec("인터넷으로 구글 뉴스 RSS 접속(실제 수집 확인용)", "PASS" if live else "SKIP", "" if live else "이 환경에서 막힘 → 실제 인터넷 수집은 확인 못 함")
# 비밀값은 '있는지'만 본다(값은 절대 찍지 않음). 검증 스크립트는 비밀값을 지운 채 돌린다.
names = ["GEMINI_API_KEY", "GEMINI_CARD_API_KEY", "MAIL_USERNAME", "MAIL_APP_PASSWORD", "CF_ACCOUNT_ID", "CF_API_TOKEN", "CARD_OWNER_CODE"]
have = [n for n in names if os.environ.get(n)]
rec("실제 비밀값(구글 AI·메일·Cloudflare)", "SKIP", f"있는 것: {have or '없음'} — verify는 비밀값 없이 가짜 서비스로 돌림(실제 발송·업로드 확인 못 함)")
json.dump(res, open(out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
sys.exit(1 if any(r["status"] == "FAIL" for r in res) else 0)
