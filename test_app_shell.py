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


if __name__ == "__main__":
    main()
