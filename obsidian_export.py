"""아침열기 보관함 → 옵시디언 폴더(마크다운) 만들기. (2026-12-24 승현님 "뽑아줘")

보관함(owner/archive/all.json)의 날짜별 카드 글을 하루 한 파일로 바꾼다. 글은 보관함 글 그대로(원문 발췌), 새 글을 만들지 않는다.
- 날짜/YYYY-MM-DD.md : 맨 위 속성(date·title·tags·담보) + ★ 줄 + 번호별 소제목(①②③) + 쉬운 풀이 + 담보·주제 링크
- 담보/<이름>.md    : 그 담보가 나온 날짜 목록(최신순)
- 주제/<이름>.md    : 주제 9개(앱 보관함 탭과 같은 기준)별 날짜 목록
- 처음 읽기.md       : 달별 목록
이 파일은 공개 리포에 결과를 쓰지 않는다. 결과는 zip으로 승현님 메일에만 보낸다(achim_archive.py export).
"""
import io
import json
import re
import zipfile

# 앱(archive.js)과 같은 주제·담보 기준
THEMES = [
    ("암", r"암|비통치|비특치"),
    ("뇌·심장", r"뇌|심장|순환|순통치|중환자실"),
    ("수술비", r"수술비"),
    ("간병·치매", r"간병|치매|레켐비"),
    ("실손 대체", r"실손"),
    ("절판·제도", r"절판|가이드라인|보험료\s*인상|예정이율|U/W|인수\s*기준"),
    ("만성질환", r"간폐신|간·폐·신장|투석|만성|고혈압|당뇨|근골격"),
    ("리모델링", r"리모델링|새로고침|종전환|대체계약"),
    ("운전자·생활", r"운전자|급배수|배상책임|가정생활"),
]
BENEFITS = [
    ("비통치", r"비통치|비급여\s*암\s*통합|비급여\s*치료비"),
    ("종수술비", r"종\s*수술비|1~5종|1-5종"),
    ("5대수술비", r"5대\s*수술비|5대\s*기관|비관혈"),
    ("간폐신장", r"간폐신|간·폐·신"),
    ("비특치", r"비특치"),
    ("유사암", r"유사암"),
    ("순통치", r"순통치|순환계\s*통합"),
    ("운전자", r"운전자|변호사\s*선임"),
    ("레켐비", r"레켐비|표적\s*치매"),
    ("간병인지원", r"간병인\s*지원"),
    ("온통보장", r"온통보장|근골격"),
    ("회복지원금", r"회복지원금"),
    ("마이핏", r"마이핏"),
    ("어카운트", r"어카운트"),
    ("중환자실", r"중환자실"),
    ("새로고침", r"새로고침|당당"),
    ("급배수", r"급배수"),
    ("실손대체", r"실손\s*대체"),
]


def _heads(e):
    return " ".join([e.get("title", ""), e.get("tag", "")] + [s.get("head", "") for s in e.get("steps", [])])


def _text(e):
    parts = [_heads(e)] + list(e.get("intro", [])) + list(e.get("closing", []))
    for s in e.get("steps", []):
        parts += list(s.get("notes", [])) + list(s.get("points", []))
    return " ".join(parts)


def themes_of(e):
    hd, allt = _heads(e), _text(e)
    return [n for n, p in THEMES if re.search(p, hd) or len(re.findall(p, allt)) >= 2]


def benefits_of(e):
    t = _text(e)
    return [n for n, p in BENEFITS if re.search(p, t)]


def _y(s):
    return json.dumps(s, ensure_ascii=False)


def _name(e):
    return e["date"] + ("" if e.get("channel", "전속") == "전속" else f" {e['channel']}")


def day_md(e):
    th, bn = themes_of(e), benefits_of(e)
    tags = ["아침열기"] + ["주제/" + t.replace("·", "-").replace(" ", "") for t in th]
    lines = ["---", f"date: {e['date']}", f"title: {_y(e.get('title', ''))}",
             f"channel: {_y(e.get('channel', '전속'))}", f"tags: [{', '.join(_y(t) for t in tags)}]",
             f"담보: [{', '.join(_y('[[' + b + ']]') for b in bn)}]", "---", "",
             f"# {e.get('label', e['date'])} {e.get('title', '')}".rstrip(), ""]
    if e.get("tag"):
        lines += [f"> ★ {e['tag']}", ""]
    lines += [x for t in e.get("intro", []) for x in (t, "")]
    steps = e.get("steps", [])
    for s in steps:
        if len(steps) > 1 or s.get("no"):
            lines += [f"## {s.get('no', '')} {s.get('head', '')}".replace("##  ", "## "), ""]
        lines += [x for t in s.get("notes", []) for x in (t, "")]
        lines += [f"- {p}" for p in s.get("points", [])]
        if s.get("points"):
            lines.append("")
        if s.get("terms"):
            lines += ["> [!tip] 쉬운 풀이"] + [f"> **{w}** {d}" for w, d in s["terms"]] + [""]
    if len(steps) <= 1 and e.get("quotes"):
        lines += ["**고객께는 이렇게**", ""] + [f"> “{q}”" for q in e["quotes"]] + [""]
    if e.get("closing"):
        lines += [" ".join(e["closing"]), ""]
    lines += ["---", "담보: " + (" ".join(f"[[{b}]]" for b in bn) or "-"),
              "주제: " + (" ".join(f"[[{t}]]" for t in th) or "-"), ""]
    return "\n".join(lines)


def _list(entries):
    return "\n".join(f"- [[{_name(e)}]] {e.get('title', '')}".rstrip() for e in entries)


def build(store):
    """보관함 → {경로: 글}"""
    days = sorted([d for d in (store or {}).get("days", []) if isinstance(d, dict) and d.get("date")],
                  key=lambda d: (d["date"], d.get("channel", "")), reverse=True)
    files = {}
    by_b, by_t, by_m = {}, {}, {}
    for e in days:
        files[f"날짜/{_name(e)}.md"] = day_md(e)
        for b in benefits_of(e):
            by_b.setdefault(b, []).append(e)
        for t in themes_of(e):
            by_t.setdefault(t, []).append(e)
        by_m.setdefault(e["date"][:7], []).append(e)
    for b, es in by_b.items():
        files[f"담보/{b}.md"] = f"# {b}\n\n아침열기에서 {b}을(를) 다룬 날 {len(es)}일 (최신순)\n\n{_list(es)}\n"
    for t, es in by_t.items():
        files[f"주제/{t}.md"] = f"# {t}\n\n이 주제의 아침열기 {len(es)}일 (최신순)\n\n{_list(es)}\n"
    idx = ["# 신단장의 아침열기 보관함", "",
           f"아침열기 영업방향 {len(days)}일. 원문에서 영업방향 문장만 옮겼어요(마감·시상·주간 가이드 문장은 뺐어요).", "",
           "## 담보", " ".join(f"[[{b}]]({len(es)})" for b, es in sorted(by_b.items(), key=lambda x: -len(x[1]))), "",
           "## 주제", " ".join(f"[[{t}]]({len(by_t[t])})" for t, _ in THEMES if t in by_t), ""]
    for m in sorted(by_m, reverse=True):
        idx += [f"## {m[:4]}년 {int(m[5:])}월", _list(by_m[m]), ""]
    files["처음 읽기.md"] = "\n".join(idx)
    return files


def to_zip(files, root="신단장의 아침열기"):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for path, text in sorted(files.items()):
            z.writestr(f"{root}/{path}", text.encode("utf-8"))
    return buf.getvalue()


def day_bundle(store, date):
    """그날 파일(채널별) + 담보·주제 모음 + 처음 읽기만. 매일 드라이브 보관함 폴더에 덮어쓴다."""
    return {k: v for k, v in build(store).items() if not k.startswith("날짜/") or k[3:].startswith(date)}
