"""앱 아침 알림·금요일 주간 묶음·오늘 요약 테스트 (네트워크 없음). 실행: python test_weekly_push.py"""
from datetime import datetime, date

import briefing_history as bh
import push_notify as pn
import weekly_digest as wd

fails = []


def check(cond, msg):
    if not cond:
        fails.append(msg)


# 1. 오늘 요약·주간 기록: 유튜브·청원 빼고 기사 수, 주력 담보 수, 1등 기사 제목
data = {
    "hospital_cost": [{"title": "투석 환자 급증", "link": "https://n/a", "sales_score": 20, "core_hits": ["간·폐·신장 통합치료비"], "category_label": "질병"},
                      {"title": "수술비 부담", "link": "https://n/b", "sales_score": 9, "category_label": "질병"}],
    "assembly_petition": [{"title": "청원", "link": "https://p/1", "sales_score": 3}],
    "youtube": [{"title": "영상", "link": "https://y/1"}],
}
s = bh.build_today_summary(data, datetime(2026, 12, 21, 3, 0))
check(s == {"date": "2026-12-21", "articles": 2, "petitions": 1, "videos": 1, "core": 1, "top": "투석 환자 급증"}, f"오늘 요약: {s}")
log = bh.update_week_log(data, datetime(2026, 12, 21), path="/nonexistent.json")
check(set(log) == {"2026-12-21"} and len(log["2026-12-21"]) == 3, f"주간 기록: {log}")
check(all(r["cat"] != "youtube" for r in log["2026-12-21"]), "주간 기록에 유튜브가 들어감")

# 2. 알림 문구·40명씩 이어 보내기
m = pn.message(s)
check(m["body"].startswith("오늘 기사 2건 · 주력 담보 1건 · 국회청원 1건") and "투석 환자 급증" in m["body"], f"알림 문구: {m}")
calls = []


def fake_post(body):
    calls.append(body["offset"])
    return {"sent": 40, "failed": 0, "gone": 1, "total": 85, "next": None if body["offset"] >= 78 else body["offset"] + 39}


tot = pn.send_all("https://w", "c", m, poster=fake_post)
skip = pn.send_all("https://w", "c", m, poster=lambda b: {"skipped": True, "next": None})
check(skip["skipped"] and skip["sent"] == 0, f"오늘 이미 보냄 처리: {skip}")
check(calls == [0, 39, 78] and tot["sent"] == 120 and tot["gone"] == 3 and tot["total"] == 85, f"나눠 보내기: {calls} {tot}")

# 3. 주간 묶음: 월~오늘, 같은 링크 한 번, 조회 수 → 점수 순
start, end = wd.week_range(datetime(2026, 12, 25, 17, 30))
check((start, end) == (date(2026, 12, 21), date(2026, 12, 25)), f"주 범위: {start} {end}")
wlog = {"2026-12-19": [{"link": "https://old", "title": "지난주", "cat": "silson", "score": 99}],
        "2026-12-21": [{"link": "https://n/a", "title": "A", "cat": "hospital_cost", "score": 20, "core": ["x"]},
                       {"link": "https://p/1", "title": "청원", "cat": "assembly_petition", "score": 50}],
        "2026-12-22": [{"link": "https://n/a", "title": "A", "cat": "hospital_cost", "score": 25},
                       {"link": "https://n/b", "title": "B", "cat": "silson", "score": 5},
                       {"link": "https://n/c", "title": "C", "cat": "silson", "score": 30}]}
arts = wd.week_articles(wlog, start, end)
check(sorted(a["link"] for a in arts) == ["https://n/a", "https://n/b", "https://n/c"], f"주간 기사: {arts}")
check(next(a for a in arts if a["link"] == "https://n/a")["date"] == "2026-12-21", "처음 올린 날을 남겨야 함")
top = wd.rank(arts, {"articles": [{"link": "https://n/b", "views": 7}]})
check([a["link"] for a in top] == ["https://n/b", "https://n/c", "https://n/a"], f"순서: {[a['link'] for a in top]}")
txt = wd.mail_text(start, end, top, {"articles": [{"link": "https://n/b", "title": "B", "views": 7}],
                                     "opens": [{"day": "2026-12-21", "n": 30}, {"day": "2026-12-22", "n": 40}], "subscribers": 55}, 3, 2)
check("조회 7회" in txt and "12/21(월) 30대" in txt and "하루 평균 35대" in txt and "알림 받는 폰: 55대" in txt, txt)
check("뉴스 카드 3장, 신단장의 아침열기 표지 2장" in txt, "첨부 안내")


class FakeKV:
    def __init__(self, store):
        self.store = store

    def get(self, k):
        return self.store.get(k)


import json
kv = FakeKV({"cards/2026-12-22/day.json": json.dumps({"cards": [{"file": "01.png", "link": "https://n/c"}, {"file": "02.png", "link": "https://n/b"}]}).encode(),
             "cards/2026-12-22/01.png": b"c", "cards/2026-12-22/02.png": b"b",
             "owner/cards/2026-12-21/day.json": json.dumps({"cover": {"file": "j_00_cover.png"}}).encode(),
             "owner/cards/2026-12-21/j_00_cover.png": b"o"})
files, n_news, n_owner = wd.collect_cards(kv, start, end, top)
check([f[0] for f in files] == ["news_2026-12-22_02.png", "news_2026-12-22_01.png", "achim_2026-12-21_j_00_cover.png"] and (n_news, n_owner) == (2, 1),
      f"카드 묶기: {files}")

if fails:
    print(f"실패 {len(fails)}건")
    for x in fails:
        print(" -", x)
    raise SystemExit(1)
print("test_weekly_push: 모두 통과")
