"""설치형 앱(PWA) 연결 점검: 앱 파일이 있고, 매일 만드는 index.html에 앱 연결 줄이 들어가는지."""
import json
import os
import re

HERE = os.path.dirname(os.path.abspath(__file__))


def main():
    for f in ["manifest.webmanifest", "sw.js", "app.js", "app.css",
              "icons/icon-192.png", "icons/icon-512.png", "icons/icon-maskable-512.png", "icons/apple-touch-icon.png",
              "icons/favicon-32.png"]:
        assert os.path.exists(os.path.join(HERE, f)), f"앱 파일 없음: {f}"
    m = json.load(open(os.path.join(HERE, "manifest.webmanifest"), encoding="utf-8"))
    assert m["display"] == "standalone" and m["start_url"].startswith("./")
    sizes = {i["sizes"] for i in m["icons"]}
    assert {"192x192", "512x512"} <= sizes

    src = open(os.path.join(HERE, "briefing_site.py"), encoding="utf-8").read()
    assert '"$PWA_HEAD": PWA_HEAD' in src
    tpl = open(os.path.join(HERE, "templates", "site.html"), encoding="utf-8").read()
    assert "$PWA_HEAD" in tpl and "site.css?v=$ASSET_VERSION" in tpl and "site.js?v=$ASSET_VERSION" in tpl
    for f in ["site.css", "site.js"]:
        assert os.path.exists(os.path.join(HERE, f)), f"화면 파일 없음: {f}"
    ver = re.search(r'APP_ASSET_VERSION = "(\w+)"', src).group(1)
    sw = open(os.path.join(HERE, "sw.js"), encoding="utf-8").read()
    assert re.search(r"const VERSION = 'v(\w+)'", sw).group(1) == ver, "APP_ASSET_VERSION과 sw.js VERSION을 같이 올리세요"

    import briefing_agent as b
    html = b.build_html_card_news({}, "2026년 1월 1일")
    assert 'rel="manifest" href="manifest.webmanifest"' in html
    assert f'app.js?v={ver}' in html and "$PWA_HEAD" not in html
    print("앱 연결 테스트 통과")


def test_card_tab_and_worker():
    js = open("app.js", encoding="utf-8").read()
    assert "achim-cards.exodusy5351.workers.dev" in js and "X-Card-Code" in js
    assert "누르면 원문 기사" in js and "누르면 오늘 카드 목록" in js
    w = open("worker/src/index.js", encoding="utf-8").read()
    assert "OWNER_CODE" in w and "RC_CODE" in w and "ALLOWED_ORIGINS" in w
    toml = open("worker/wrangler.toml", encoding="utf-8").read()
    assert "OWNER_CODE =" not in toml and "RC_CODE =" not in toml   # 코드는 비밀값으로만
    assert "kv_namespaces" in toml and "__KV_ID__" in toml and "r2_buckets" not in toml   # 카드 등록 없는 KV
    assert "card_api.json" in js   # 계정마다 다른 보관함 주소
    # 아침 알림·익명 조회 수·승현님 전용 아침열기 카드
    assert "/api/push/sub" in js and "/api/hit" in js and "/api/owner" in js and "applicationServerKey" in js
    sw = open("sw.js", encoding="utf-8").read()
    assert "addEventListener('push'" in sw and "notificationclick" in sw
    assert "export { Hub }" in w and "/api/push/send" in w and "role !== \"owner\"" in w
    assert "new_sqlite_classes" in toml and 'class_name = "Hub"' in toml


def test_day_record_keeps_links():
    import card_news as c
    spec = {"date": "2026-12-18", "date_label": "2026.12.18 (금)",
            "cover": {"title1": "a", "title2": "[[b]]", "headlines": []},
            "cards": [{"tag": "질병", "title1": "x", "title2": "y", "link": "https://e.x/1"}]}
    d = c.build_day_record(spec, ["o/00_cover.png", "o/01_news.png"])
    assert d["cover"]["file"] == "00_cover.png" and d["cover"]["title"] == "a b"
    assert d["cards"][0]["link"] == "https://e.x/1" and d["cards"][0]["file"] == "01_news.png"
    ix = c.merge_index({"days": [{"date": "2026-12-17"}]}, d)
    assert [x["date"] for x in ix["days"]] == ["2026-12-18", "2026-12-17"]


def test_kv_upload_calls():
    import os, json as _j, tempfile, card_news as c
    calls = []
    class R:
        def __init__(self, code=200, body=None, content=b""):
            self.status_code, self._b, self.content = code, body, content
        def json(self): return self._b
    class Req:
        def get(self, url, **kw):
            calls.append(("GET", url, kw.get("params")))
            if url.endswith("/namespaces"):
                return R(body={"result": [{"title": "other", "id": "x"}, {"title": "achim-cards", "id": "NS1"}]})
            return R(code=404)
        def put(self, url, **kw):
            calls.append(("PUT", url, kw.get("params"))); return R()
    import sys, types
    sys.modules["requests"] = Req()
    os.environ["CF_ACCOUNT_ID"], os.environ["CF_API_TOKEN"] = "A", "T"
    d = tempfile.mkdtemp()
    paths = []
    for n in ("00_cover.png", "01_news.png"):
        p = os.path.join(d, n); open(p, "wb").write(b"png"); paths.append(p)
    spec = {"date": "2026-12-18", "date_label": "", "cover": {"title1": "a", "title2": "b", "headlines": []},
            "cards": [{"tag": "질병", "title1": "x", "title2": "y", "link": "https://e.x/1"}]}
    try:
        assert c.upload_cards_kv(paths, spec, log=lambda *_: None) is True
    finally:
        del sys.modules["requests"]
        for k in ("CF_ACCOUNT_ID", "CF_API_TOKEN"): os.environ.pop(k, None)
    puts = [u for m, u, _ in calls if m == "PUT"]
    assert all("/storage/kv/namespaces/NS1/values/" in u for u in puts)
    assert puts[0].endswith("cards%2F2026-12-18%2F00_cover.png") and puts[-1].endswith("cards%2Findex.json")
    ttl = [p for m, _, p in calls if m == "PUT"]
    assert ttl[0] == {"expiration_ttl": 400 * 86400} and ttl[-1] is None   # 목록은 지우지 않음


def test_upload_skips_without_keys(monkeypatch=None):
    import os, card_news as c
    for k in ("CF_ACCOUNT_ID", "CF_API_TOKEN"):
        os.environ.pop(k, None)
    assert c.upload_cards_kv(["x.png"], {"cover": {}, "cards": []}, log=lambda *_: None) is False


if __name__ == "__main__":
    main()
    test_card_tab_and_worker()
    test_day_record_keeps_links()
    test_upload_skips_without_keys()
    test_kv_upload_calls()
    print("카드 탭·보관함 테스트 통과")
