"""오늘의 담보 공부 카드 테스트 (네트워크·브라우저 없음). 실행: python test_dambo_card.py
시험 내용은 지어낸 예시다(실제 담보 공부 내용·삽화는 공개 리포에 두지 않는다)."""
import json
from datetime import date

import dambo_card as dc

fails = []


def check(cond, msg):
    if not cond:
        fails.append(msg)


SPEC = {
    "date": "2027-01-04", "date_label": "2027.01.04", "topic": "시험 담보", "coverage": "시험 치료비",
    "product": "", "source": "근거 · 시험 약관 1쪽", "todo": ["시험 확인 항목"],
    "basis": {"title1": "시험 치료비,", "title2": "치료마다 나와요", "hero": "펜_인물_놀람_01",
              "rows": [{"art": "펜_치료_약병_01", "name": "약물", "when": "1년에 1번", "how": "시험 설명", "amount": "1,000만"},
                       {"art": "펜_치료_주사_01", "name": "주사", "when": "1년에 1번", "how": "시험 설명", "amount": ""}],
              "band": {"title": "다 받으면?", "calc": "합계", "value": "2,000만"}, "how_lines": ["<b>1년</b> 단위"]},
    "cases": {"title1": "시험 치료비,", "title2": "이렇게 나와요", "hero": "펜_인물_상담_01",
              "items": [{"art": "펜_치료_약병_01", "who": "시험 사례", "question": "받았다면?", "treatments": "약물",
                         "calc": "1,000만", "total": "1,000만원", "compare": ""}],
              "talk": ["시험 화법 <script>"]},
}


class FakeKV:
    def __init__(self, data=None):
        self.d = dict(data or {})
        self.puts = []

    def get(self, k):
        return self.d.get(k)

    def put(self, k, v, ttl=None):
        self.d[k] = v
        self.puts.append(k)


def fake_shot(pages, out_dir):
    import os
    os.makedirs(out_dir, exist_ok=True)
    out = []
    for name, doc in pages:
        p = os.path.join(out_dir, name + ".png")
        open(p, "wb").write(b"PNG")
        out.append(p)
    return out


# 1) 빈 값은 '확인 필요' 빈칸, 화법은 이스케이프, 하단 표시 문구
h1, h2 = dc.render_basis_html(SPEC), dc.render_case_html(SPEC)
check(h1.count('class="blank"') == 2, "빈 금액·빈 상품이 '확인 필요' 빈칸으로 안 찍힘")
check("확인 필요 · 시험 확인 항목" in h1 and "확인 필요 · 시험 확인 항목" in h2, "todo 줄이 안 찍힘")
check("판매자 교육용 · 준법 확인 전 초안" in h1 and "판매자 교육용 · 준법 확인 전 초안" in h2, "하단 표시 문구 없음")
check("<script>" not in h2 and "&lt;script&gt;" in h2, "화법 글이 이스케이프 안 됨")
check("기준 1/2" in h1 and "사례 2/2" in h2, "장 번호 표시 없음")
check([n for n, _ in dc.render_pages(SPEC)] == ["dambo_1", "dambo_2"], "파일 이름이 보관함 규칙(영문)과 다름")
check(dc.art_names(SPEC) == ["펜_인물_놀람_01", "펜_인물_상담_01", "펜_치료_약병_01", "펜_치료_주사_01"], "삽화 이름 목록이 다름")
check(dc.load_art("없는그림", {}) == "", "없는 삽화가 빈칸이 아님")

# 2) 그날 아침열기 카드 뒤에 붙이기 + 같은 내용이면 건너뛰기
morning = {"date": "2027-01-04", "label": "1/4(월)", "src": "x", "cover": {"file": "j_00.png", "title": "아침", "headlines": []},
           "cards": [{"file": "j_01.png", "tag": "전속 · 1", "title": "t", "sub": "", "channel": "전속", "source": "", "link": ""}]}
raw = json.dumps(SPEC, ensure_ascii=False).encode("utf-8")
kv = FakeKV({"owner/dambo/spec/2027-01-04.json": raw, "owner/cards/2027-01-04/day.json": json.dumps(morning).encode("utf-8"),
             "owner/dambo/art/펜_치료_약병_01.png": b"x"})
import tempfile
res = dc.run(date(2027, 1, 4), kv=kv, shot=fake_shot, out_dir=tempfile.mkdtemp())
check(res == "done", f"run 결과 {res}")
rec = json.loads(kv.d["owner/cards/2027-01-04/day.json"])
check([c["file"] for c in rec["cards"]] == ["j_01.png", "dambo_1.png", "dambo_2.png"], f"붙인 순서 {[c['file'] for c in rec['cards']]}")
check(rec["cover"]["file"] == "j_00.png", "아침열기 표지가 바뀜")
idx = json.loads(kv.d["owner/cards/index.json"])
check(idx["days"][0]["tags"] == ["전속", "담보공부"], f"보관함 태그 {idx['days'][0]['tags']}")
check(dc.run(date(2027, 1, 4), kv=kv, shot=fake_shot, out_dir=tempfile.mkdtemp()) == "same", "같은 내용인데 다시 찍음")
check(dc.run(date(2027, 1, 5), kv=kv, shot=fake_shot) == "none", "내용 없는 날에 찍음")

# 3) 아침열기 카드가 없는 날: 담보 공부만으로 그날 카드
kv2 = FakeKV({"owner/dambo/spec/2027-01-04.json": raw})
dc.run(date(2027, 1, 4), kv=kv2, shot=fake_shot, out_dir=tempfile.mkdtemp())
rec2 = json.loads(kv2.d["owner/cards/2027-01-04/day.json"])
check(rec2["cover"]["file"] == "dambo_1.png" and [c["file"] for c in rec2["cards"]] == ["dambo_2.png"], "담보 공부만 있는 날 구성이 다름")

# 4) 나중에 아침열기 카드가 새로 써도 담보 공부 줄은 남는다
new = {"date": "2027-01-04", "label": "1/4(월)", "cover": {"file": "j_00.png", "title": "아침"}, "cards": [{"file": "j_01.png", "channel": "전속"}]}
out = dc.carry_over(rec2, json.loads(json.dumps(new)))
check([c["file"] for c in out["cards"]] == ["j_01.png", "dambo_1.png", "dambo_2.png"], f"옮긴 뒤 {[c['file'] for c in out['cards']]}")
out2 = dc.carry_over(rec, json.loads(json.dumps(new)))
check([c["file"] for c in out2["cards"]] == ["j_01.png", "dambo_1.png", "dambo_2.png"] and out2.get("dambo"), "붙어 있던 담보 공부가 사라짐")
check(dc.carry_over({"cards": []}, new) is new, "담보 공부 없는 날 그대로가 아님")

# 5) PNG를 못 찍으면 붙이지 않는다
kv3 = FakeKV({"owner/dambo/spec/2027-01-04.json": raw})
check(dc.run(date(2027, 1, 4), kv=kv3, shot=lambda p, o: []) == "fail" and "owner/cards/2027-01-04/day.json" not in kv3.d, "찍기 실패인데 붙임")

# 6) 자료실(승현님만) 칸: 메일 묶음 → owner/library/
import base64 as _b64, os as _os
_png = b"\x89PNG\r\n\x1a\nfake"
_d = tempfile.mkdtemp()
for i in (1, 2):
    open(_os.path.join(_d, f"c{i}.png"), "wb").write(_png)
bp = dc.bundle_from_pngs("2027-01-01", "비통치 담보 공부", [(_os.path.join(_d, "c1.png"), "기준", "담보 공부 · 기준"), (_os.path.join(_d, "c2.png"), "사례", "담보 공부 · 사례")], _os.path.join(_d, "b.json"))
raw_b = open(bp, "rb").read()
kv5 = FakeKV()
check(dc.library_inbox(kv=kv5, bundles=[raw_b]) == 1, "자료실 넣기 실패")
lrec = json.loads(kv5.d["owner/library/2027-01-01/day.json"])
check(lrec["cover"]["file"] == "dambo_1.png" and [c["file"] for c in lrec["cards"]] == ["dambo_2.png"], "자료실 그날 구성이 다름")
check(kv5.d["owner/library/2027-01-01/dambo_2.png"] == _png, "자료실 그림이 안 들어감")
check(json.loads(kv5.d["owner/library/index.json"])["days"][0]["tags"] == ["담보 공부"], "자료실 목록 태그")
check(not any(k.startswith("owner/cards/") for k in kv5.d), "자료실 카드가 아침열기 칸에 섞임")
n_puts = len(kv5.puts)
check(dc.library_inbox(kv=kv5, bundles=[raw_b]) == 0 and len(kv5.puts) == n_puts, "같은 묶음을 다시 씀")
bad = json.loads(raw_b); bad["png"] = {"../x.png": bad["png"]["dambo_1.png"]}
check(dc.library_inbox(kv=FakeKV(), bundles=[json.dumps(bad).encode()]) == 0, "이상한 파일 이름을 받음")
bad2 = json.loads(raw_b); bad2["png"]["dambo_1.png"] = _b64.b64encode(b"<html>").decode()
check(dc.library_inbox(kv=FakeKV(), bundles=[json.dumps(bad2).encode()]) == 0, "PNG 아닌 첨부를 받음")

if fails:
    print("실패:")
    for f in fails:
        print(" -", f)
    raise SystemExit(1)
print("담보 공부 카드 테스트 통과")
