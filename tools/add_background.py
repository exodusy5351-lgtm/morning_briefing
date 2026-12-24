"""배경자료 한 건 추가: 페이지(html)를 background/ 에 복사하고 data/background/index.json 맨 위에 넣는다.

예) python tools/add_background.py 자료.html --date 2026-12-26 --title "제목" --line "한 문장" \
      --point "요약1" --point "요약2" --term "암질심=항암제 건보 첫 관문" --tag 신약 --slug sinyak
"""
import argparse
import json
import os
import re
import shutil

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
INDEX = os.path.join(HERE, "data", "background", "index.json")


def add(entry, index_path=INDEX):
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", entry.get("date", "")) or not entry.get("title"):
        raise ValueError("date(YYYY-MM-DD)와 title은 꼭 있어야 합니다")
    data = {"items": []}
    if os.path.exists(index_path):
        data = json.load(open(index_path, encoding="utf-8"))
    items = [x for x in data.get("items", []) if not (x.get("date") == entry["date"] and x.get("title") == entry["title"])]
    data["items"] = [entry] + items
    data["items"].sort(key=lambda x: x.get("date", ""), reverse=True)
    os.makedirs(os.path.dirname(index_path), exist_ok=True)
    with open(index_path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
        f.write("\n")
    return data


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("page", nargs="?", help="자세한 페이지 html (없어도 됨)")
    ap.add_argument("--date", required=True)
    ap.add_argument("--title", required=True)
    ap.add_argument("--line", default="")
    ap.add_argument("--point", action="append", default=[])
    ap.add_argument("--talk", default="")
    ap.add_argument("--term", action="append", default=[], help="'말=풀이'")
    ap.add_argument("--tag", action="append", default=[])
    ap.add_argument("--link", default="")
    ap.add_argument("--source", default="")
    ap.add_argument("--slug", default="jaryo")
    a = ap.parse_args()
    e = {"date": a.date, "title": a.title}
    if a.line: e["line"] = a.line
    if a.tag: e["tags"] = a.tag
    if a.point: e["points"] = a.point
    if a.talk: e["talk"] = a.talk
    if a.term: e["terms"] = [t.split("=", 1) for t in a.term if "=" in t]
    if a.page:
        name = f"{a.date}_{re.sub(r'[^0-9A-Za-z가-힣_-]', '', a.slug) or 'jaryo'}.html"
        shutil.copyfile(a.page, os.path.join(HERE, "background", name))
        e["page"] = "background/" + name
    if a.link.startswith("https://"): e["link"] = a.link
    if a.source: e["source"] = a.source
    add(e)
    print("넣었습니다:", e["date"], e["title"])


if __name__ == "__main__":
    main()
