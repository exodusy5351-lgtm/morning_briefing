"""verify 스킬: 저장소 사본을 '오늘 아직 새벽 실행 전' 상태로 만든다.
(리포에 오늘 새벽 실행 기록이 이미 있으면 두 번째 실행으로 처리되어 카드뉴스·초안 메일 단계가 생략되기 때문)
오늘 날짜로 적힌 기록만 어제 날짜로 바꾼다. 사본에서만 쓴다."""
import json
import os
import sys
from datetime import datetime, timedelta

w = os.path.abspath(sys.argv[1])
today = datetime.now().strftime("%Y-%m-%d")
yday = (datetime.now() - timedelta(days=1)).strftime("%Y-%m-%d")
p = os.path.join(w, "recent_published_urls.json")
d = json.load(open(p, encoding="utf-8"))
n = 0
for k, v in d.items():
    if isinstance(v, dict) and v.get("date") == today:
        v["date"] = yday
        n += 1
json.dump(d, open(p, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
for f in ("data/today_summary.json", "data/card_status.json"):
    fp = os.path.join(w, f)
    if os.path.exists(fp):
        j = json.load(open(fp, encoding="utf-8"))
        if j.get("date") == today:
            j["date"] = yday
            json.dump(j, open(fp, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print(f"오늘({today}) 기록 {n}건을 어제로 옮김")
