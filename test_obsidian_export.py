"""옵시디언 묶음: 하루 한 파일, 담보·주제 모음, 보관함 글 그대로."""
import io
import zipfile

import obsidian_export as ox

STORE = {"days": [
    {"date": "2026-01-02", "label": "1/2(금)", "channel": "전속", "title": "가 담보 절판", "tag": "",
     "intro": ["다음 달부터 비통치 한도가 줄어듭니다."], "closing": [], "quotes": [],
     "steps": [{"no": "①", "head": "반복 보장", "notes": ["치료받을 때마다 나옵니다."], "points": [], "terms": [["절판", "마지막으로 파는 것"]]},
               {"no": "②", "head": "수술비도 함께", "notes": [], "points": ["5대수술비를 같이 권합니다."], "terms": []}]},
    {"date": "2025-12-30", "label": "12/30(화)", "channel": "전속", "title": "운전자 먼저", "tag": "변호사 비용",
     "intro": [], "closing": [], "quotes": ["고객님, 지금 넣어 두세요."],
     "steps": [{"no": "", "head": "운전자 먼저", "notes": [], "points": ["운전자보험으로 어프로치합니다."], "terms": []}]},
]}


def test_build_files_and_links():
    f = ox.build(STORE)
    assert "날짜/2026-01-02.md" in f and "날짜/2025-12-30.md" in f and "처음 읽기.md" in f
    d = f["날짜/2026-01-02.md"]
    assert d.startswith("---\ndate: 2026-01-02") and "## ① 반복 보장" in d and "- 5대수술비를 같이 권합니다." in d
    assert "[[비통치]]" in d and "[[5대수술비]]" in d and "> **절판** 마지막으로 파는 것" in d
    assert "[[2026-01-02]]" in f["담보/비통치.md"] and "[[2025-12-30]]" in f["담보/운전자.md"]
    assert "“고객님, 지금 넣어 두세요.”" in f["날짜/2025-12-30.md"] and "> ★ 변호사 비용" in f["날짜/2025-12-30.md"]


def test_zip():
    z = zipfile.ZipFile(io.BytesIO(ox.to_zip(ox.build(STORE))))
    assert "신단장의 아침열기/날짜/2026-01-02.md" in z.namelist()


def test_day_bundle_only_that_day_and_hubs():
    b = ox.day_bundle(STORE, "2026-01-02")
    assert "날짜/2026-01-02.md" in b and "날짜/2025-12-30.md" not in b
    assert "처음 읽기.md" in b and "담보/운전자.md" in b and "[[2025-12-30]]" in b["담보/운전자.md"]


if __name__ == "__main__":
    test_day_bundle_only_that_day_and_hubs()
    test_build_files_and_links()
    test_zip()
    print("옵시디언 묶음 테스트 통과")
