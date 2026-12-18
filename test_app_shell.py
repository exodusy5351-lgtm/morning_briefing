"""설치형 앱(PWA) 연결 점검: 앱 파일이 있고, 매일 만드는 index.html에 앱 연결 줄이 들어가는지."""
import json
import os
import re

HERE = os.path.dirname(os.path.abspath(__file__))


def main():
    for f in ["manifest.webmanifest", "sw.js", "app.js", "app.css",
              "icons/icon-192.png", "icons/icon-512.png", "icons/icon-maskable-512.png", "icons/apple-touch-icon.png"]:
        assert os.path.exists(os.path.join(HERE, f)), f"앱 파일 없음: {f}"
    m = json.load(open(os.path.join(HERE, "manifest.webmanifest"), encoding="utf-8"))
    assert m["display"] == "standalone" and m["start_url"].startswith("./")
    sizes = {i["sizes"] for i in m["icons"]}
    assert {"192x192", "512x512"} <= sizes

    src = open(os.path.join(HERE, "briefing_agent.py"), encoding="utf-8").read()
    assert "$PWA_HEAD" in src and 'replace("$PWA_HEAD", PWA_HEAD)' in src
    ver = re.search(r'APP_ASSET_VERSION = "(\w+)"', src).group(1)
    sw = open(os.path.join(HERE, "sw.js"), encoding="utf-8").read()
    assert re.search(r"const VERSION = 'v(\w+)'", sw).group(1) == ver, "APP_ASSET_VERSION과 sw.js VERSION을 같이 올리세요"

    import briefing_agent as b
    html = b.build_html_card_news({}, "2026년 1월 1일", "메일 본문")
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


def test_upload_skips_without_keys(monkeypatch=None):
    import os, card_news as c
    for k in ("CF_ACCOUNT_ID", "CF_API_TOKEN"):
        os.environ.pop(k, None)
    assert c.upload_cards_r2(["x.png"], {"cover": {}, "cards": []}, log=lambda *_: None) is False


if __name__ == "__main__":
    main()
    test_card_tab_and_worker()
    test_day_record_keeps_links()
    test_upload_skips_without_keys()
    print("카드 탭·보관함 테스트 통과")
