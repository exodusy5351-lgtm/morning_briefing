"""배경자료 탭: 목록 파일 모양, 페이지 경로, 앱 연결 점검."""
import json
import os
import re
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))


def test_index_shape():
    d = json.load(open(os.path.join(HERE, "data", "background", "index.json"), encoding="utf-8"))
    items = d["items"]
    assert items, "배경자료가 하나는 있어야 함"
    dates = [x["date"] for x in items]
    assert dates == sorted(dates, reverse=True), "최신이 맨 위"
    for x in items:
        assert re.fullmatch(r"\d{4}-\d{2}-\d{2}", x["date"]) and x["title"]
        assert x.get("points"), "회사 망용 핵심 요약 필요"
        if x.get("page"):
            assert re.fullmatch(r"background/[\w\-.가-힣]+\.html", x["page"])
            assert os.path.exists(os.path.join(HERE, x["page"])), x["page"]
        if x.get("link"):
            assert x["link"].startswith("https://")


def test_app_wiring():
    js = open(os.path.join(HERE, "app.js"), encoding="utf-8").read()
    assert "['bg', '배경자료']" in js and "AchimBackground.open(bgRoot)" in js and "'#bg': 'bg'" in js
    sw = open(os.path.join(HERE, "sw.js"), encoding="utf-8").read()
    assert "'./background.js'" in sw and "/data/background/" in sw
    import briefing_site
    assert "background.js?v=" in briefing_site.PWA_HEAD
    bj = open(os.path.join(HERE, "background.js"), encoding="utf-8").read()
    assert "innerHTML = '';" in bj and ".innerHTML =" not in bj.replace("innerHTML = '';", "")  # 글자는 textContent로만


def test_add_tool():
    import importlib.util
    spec = importlib.util.spec_from_file_location("ab", os.path.join(HERE, "tools", "add_background.py"))
    ab = importlib.util.module_from_spec(spec); spec.loader.exec_module(ab)
    with tempfile.TemporaryDirectory() as t:
        p = os.path.join(t, "i.json")
        ab.add({"date": "2026-12-20", "title": "a"}, p)
        ab.add({"date": "2026-12-26", "title": "b"}, p)
        d = ab.add({"date": "2026-12-26", "title": "b", "line": "x"}, p)
        assert [x["title"] for x in d["items"]] == ["b", "a"] and d["items"][0]["line"] == "x"


if __name__ == "__main__":
    test_index_shape(); test_app_wiring(); test_add_tool(); print("배경자료 테스트 통과")
