"""지난 기사 보관함 처음 채우기(한 번만): git에 남은 날짜별 index.html에서 기사·청원·유튜브 카드를 읽어
data/history/YYYY-MM.json에 넣는다. 새벽 자동 갱신 커밋("아침 브리핑 자동 갱신 YYYY-MM-DD")만 읽는다.

    python tools/history_backfill.py            # git 기록 전체
    python tools/history_backfill.py --until 2026-12-19

이미 보관함에 있는 날은 합친다(같은 링크는 한 번만). 매일 쌓는 것은 briefing_archive.save_history가 한다.
"""
import argparse
import os
import re
import subprocess
import sys
from html.parser import HTMLParser
from urllib.parse import unquote

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import briefing_archive as ba  # noqa: E402

FIELDS = {"badge": "l", "source-tag": "s", "card-title": "t", "hook-text": "x", "card-date": "p", "yt-views": "v"}
VOID = {"br", "img", "input", "meta", "link", "hr", "source", "wbr"}
ONCLICK_URL = re.compile(r"window\.open\('([^']+)'")


class CardParser(HTMLParser):
    """사이트 카드(class에 'card'가 있고 data-category가 있는 div/article)를 한 장씩 뽑는다."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.cards, self.cur, self.depth, self.field = [], None, 0, []

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        cls = (a.get("class") or "").split()
        if self.cur is None:
            if tag in ("div", "article") and "card" in cls and a.get("data-category"):
                href = a.get("data-href") or ""
                m = ONCLICK_URL.search(a.get("onclick") or "")
                self.cur = {"c": a["data-category"], "u": href or (m.group(1) if m else ""), "_txt": {}}
                self.depth = 1
            return
        if tag in VOID:
            return
        self.depth += 1
        if tag == "a" and not self.cur["u"] and ("card-link" in cls or self.field and self.field[-1][1] == "t"):
            self.cur["u"] = a.get("href") or ""
        key = next((FIELDS[c] for c in cls if c in FIELDS), None)
        self.field.append((self.depth, key))

    def handle_endtag(self, tag):
        if self.cur is None or tag in VOID:
            return
        while self.field and self.field[-1][0] >= self.depth:
            self.field.pop()
        self.depth -= 1
        if self.depth == 0:
            self.cards.append(self.cur)
            self.cur, self.field = None, []

    def handle_data(self, data):
        if self.cur is None:
            return
        key = next((k for _, k in reversed(self.field) if k), None)
        if key:
            buf = self.cur["_txt"].setdefault(key, [])
            if key in ("l",) and buf:   # 배지는 첫 배지만
                return
            buf.append(data)


def parse_cards(html):
    p = CardParser()
    p.feed(html)
    rows = []
    for c in p.cards:
        txt = {k: " ".join("".join(v).split()) for k, v in c["_txt"].items()}
        title, link = txt.get("t", ""), unquote(c["u"]) if c["u"].startswith("https://petitions") else c["u"]
        if not title or not link.startswith("http"):
            continue
        if c["c"] == "assembly_petition":
            title = title.replace("[국회청원] ", "").strip()
        item = {"title": title, "link": link, "source": txt.get("s", ""), "pub_date_str": txt.get("p", ""),
                "category_label": txt.get("l", ""), "disease_tag": txt.get("l", "국회청원")}
        if c["c"] == "youtube":
            item["analysis"] = {"summary": txt.get("x", "")}
            if txt.get("v"):
                item["view_count_str"] = txt["v"]
        elif c["c"] == "assembly_petition":
            item["situation"] = txt.get("x", "")
        else:
            item["insight"] = txt.get("x", "")
        r = ba.row_from_item(c["c"], item)
        if r:
            rows.append(r)
    return rows


def daily_commits(until=None):
    out = subprocess.run(["git", "log", "--format=%H %s", "--reverse", "HEAD", "--", "index.html"],
                         capture_output=True, text=True, check=True).stdout
    for line in out.splitlines():
        sha, _, msg = line.partition(" ")
        m = re.search(r"자동 갱신 (\d{4}-\d{2}-\d{2})", msg)
        if m and (not until or m.group(1) <= until):
            yield sha, m.group(1)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--until", help="이 날짜(YYYY-MM-DD)까지만")
    ap.add_argument("--root", default=ba.HISTORY_DIR)
    args = ap.parse_args()
    days = {}
    for sha, day in daily_commits(args.until):
        html = subprocess.run(["git", "show", f"{sha}:index.html"], capture_output=True, text=True).stdout
        days[day] = ba.merge_rows(days.get(day, []), parse_cards(html))
    total = 0
    for day in sorted(days):
        if days[day]:
            total += len(days[day])
            ba.add_day(day, days[day], args.root)
    print(f"{len(days)}일, {total}건 넣음 -> {args.root}")


if __name__ == "__main__":
    main()
