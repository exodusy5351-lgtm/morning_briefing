"""지난 기사·유튜브 보관함: 사이트에 올랐던 것을 날짜별로 계속 쌓는다(앱 '지난 기사' 탭이 읽음).

- data/history/YYYY-MM.json  {"YYYY-MM-DD": [기사 한 줄, ...]} — 한 달에 파일 하나
- data/history/index.json    어떤 달이 있는지·건수, 분야 이름표

공개 사이트에 이미 나온 것(제목·링크·출처·날짜·분야·화법/요약 문장)만 담는다.
아침열기 원문·카드뉴스·초안 같은 승현님 전용 내용은 넣지 않는다.
같은 날 다시 돌면(아침열기 반영 재실행) 그날 목록에 새 기사만 더한다(먼저 올랐던 기사도 남김).
"""
import json
import os
from datetime import datetime

import briefing_focus as bf
from briefing_config import DRY_RUN

HISTORY_DIR = os.path.join("data", "history")
SUMMARY_MAX = 220
TITLE_MAX = 200


def group_of(cat_id, label):
    """사이트 분야 탭(briefing_focus.TAB_DEFS)과 같은 기준으로 분야 키 하나를 고른다."""
    for key, _, words, cats in bf.TAB_DEFS:
        if cat_id in cats:
            return key
    for key, _, words, cats in bf.TAB_DEFS:
        if words and any(w in (label or "") for w in words):
            return key
    return "etc"


def _clip(text, n):
    t = " ".join(str(text or "").split())
    return t if len(t) <= n else t[: n - 1].rstrip() + "…"


def _summary(cat_id, item):
    if cat_id == "youtube":
        return ((item.get("analysis") or {}).get("summary") or "")
    if cat_id == "assembly_petition":
        return item.get("situation") or ""
    t = (item.get("insight") or "").strip()
    for lab in ("💡 현장 화법 포인트:", "💡 경쟁사 상품 참고 메모:", "현장 화법 포인트:"):
        if t.startswith(lab):
            t = t[len(lab):].strip()
    return t


def row_from_item(cat_id, item):
    """사이트 카드 한 장 -> 보관함 한 줄 (짧은 키: 파일 크기를 줄이려고)"""
    if not isinstance(item, dict) or not item.get("link") or not item.get("title"):
        return None
    label = bf.card_badge_label(cat_id, item)
    row = {
        "t": _clip(item["title"], TITLE_MAX),
        "u": item["link"],
        "s": _clip(item.get("source", ""), 40),
        "c": cat_id,
        "g": group_of(cat_id, label),
        "l": _clip(label, 30),
        "p": _clip(item.get("pub_date_str", ""), 40),
    }
    x = _clip(_summary(cat_id, item), SUMMARY_MAX)
    if x:
        row["x"] = x
    if cat_id == "youtube" and item.get("view_count_str"):
        row["v"] = _clip(item["view_count_str"], 20)
    if item.get("core_hits"):
        row["k"] = 1   # 주력 담보 기사
    return row


def rows_from_data(data):
    rows = []
    for cat_id, items in (data or {}).items():
        for it in items or []:
            r = row_from_item(cat_id, it)
            if r:
                rows.append(r)
    return rows


def merge_rows(old, new):
    """같은 날 목록 합치기: 링크가 같으면 새 정보로 바꾸고, 처음 보는 기사는 뒤에 붙인다."""
    by_link = {r["u"]: i for i, r in enumerate(old)}
    out = list(old)
    for r in new:
        if r["u"] in by_link:
            out[by_link[r["u"]]] = r
        else:
            by_link[r["u"]] = len(out)
            out.append(r)
    return out


def _load(path, default):
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def _dump(path, obj):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, separators=(",", ":"), sort_keys=True)
        f.write("\n")
    os.replace(tmp, path)


def build_index(root=HISTORY_DIR, updated=None):
    months = []
    for name in sorted(os.listdir(root), reverse=True):
        if len(name) == 12 and name.endswith(".json") and name[4] == "-":
            doc = _load(os.path.join(root, name), {})
            months.append({"m": name[:7], "days": len(doc), "count": sum(len(v) for v in doc.values())})
    groups = [[key, name] for key, name, _, _ in bf.TAB_DEFS]
    return {"updated": updated or datetime.now().strftime("%Y-%m-%d"), "months": months, "groups": groups}


def add_day(day, rows, root=HISTORY_DIR):
    """day(YYYY-MM-DD) 목록에 rows를 합쳐 달 파일과 index.json을 저장한다. 합친 뒤 그날 건수를 돌려준다."""
    os.makedirs(root, exist_ok=True)
    path = os.path.join(root, day[:7] + ".json")
    doc = _load(path, {})
    doc[day] = merge_rows(doc.get(day, []), rows)
    _dump(path, doc)
    _dump(os.path.join(root, "index.json"), build_index(root, updated=day))
    return len(doc[day])


def save_history(data, today=None, root=HISTORY_DIR):
    """오늘 사이트에 오른 기사·청원·유튜브를 보관함에 더한다 (DRY_RUN이면 생략, 실패해도 브리핑은 계속)."""
    if DRY_RUN:
        print("[DRY-RUN] 지난 기사 보관함 저장 생략")
        return
    today = today or datetime.now()
    rows = rows_from_data(data)
    if not rows:
        print("[정보] 오늘 기사 0건 — 지난 기사 보관함은 그대로 둠")
        return
    try:
        n = add_day(today.strftime("%Y-%m-%d"), rows, root)
        print(f"[완료] 지난 기사 보관함에 오늘 {n}건 (data/history)")
    except Exception as e:
        print(f"[경고] 지난 기사 보관함 저장 실패(브리핑은 계속): {type(e).__name__}")
