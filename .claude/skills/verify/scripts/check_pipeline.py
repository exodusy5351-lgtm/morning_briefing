"""verify 스킬: 새벽 수집(briefing_agent.py)을 돌린 뒤 결과물을 검사한다.
사용: python check_pipeline.py <workdir> <로그 파일> <상황> <결과 json>
상황: ok(첫 실행) / second(같은 날 두 번째) / flaky / badxml / down
workdir은 git 저장소(실행 직전 상태가 커밋돼 있어야 함) — 무엇이 바뀌었는지 git으로 본다."""
import json
import os
import re
import subprocess
import sys
from datetime import datetime
from html.parser import HTMLParser

w, log_path, mode, out = sys.argv[1:5]
w = os.path.abspath(w)
log = open(log_path, encoding="utf-8", errors="replace").read()
today = datetime.now().strftime("%Y-%m-%d")
res = []


def rec(item, ok, detail=""):
    res.append({"item": f"[{mode}] {item}", "status": "PASS" if ok else "FAIL", "detail": str(detail)[:400]})
    print(("PASS " if ok else "FAIL ") + f"[{mode}] {item}" + (f" — {detail}" if detail else ""), flush=True)


def exit_code():
    m = re.search(r"VERIFY_EXIT (\d+)", log)
    return int(m.group(1)) if m else None


def changed():
    r = subprocess.run(["git", "-C", w, "status", "--porcelain"], capture_output=True, text=True)
    return sorted(l[3:].strip() for l in r.stdout.splitlines() if l.strip())


def committed_paths():
    """update_threads.yml의 'git add' 줄에 적힌 경로(새벽 작업이 실제로 리포에 올리는 파일)"""
    y = open(os.path.join(w, ".github", "workflows", "update_threads.yml"), encoding="utf-8").read()
    paths = []
    for line in y.splitlines():
        m = re.search(r"git add ([^|&;#]+)", line)
        if m:
            paths += [p for p in m.group(1).split() if not p.startswith("2>")]
    return paths


def covered(path, allowed):
    return any(path == a or path.startswith(a.rstrip("/") + "/") for a in allowed)


class Cards(HTMLParser):
    def __init__(self):
        super().__init__()
        self.cards, self.assets, self._in_title, self._cur = [], [], False, None

    def handle_starttag(self, tag, a):
        a = dict(a)
        cls = a.get("class", "") or ""
        if tag == "div" and "news-row" in cls.split():
            self._cur = {"href": a.get("data-href", ""), "cat": a.get("data-category", ""), "title": ""}
            self.cards.append(self._cur)
        if tag == "h3" and "card-title" in cls:
            self._in_title = True
        if tag in ("script", "link") and (a.get("src") or a.get("href")):
            u = a.get("src") or a.get("href")
            if not re.match(r"https?://", u):
                self.assets.append(u)

    def handle_endtag(self, tag):
        if tag == "h3":
            self._in_title = False

    def handle_data(self, d):
        if self._in_title and self._cur is not None:
            self._cur["title"] += d


code = exit_code()
idx = os.path.join(w, "index.html")
html = open(idx, encoding="utf-8").read()
ch = changed()

if mode == "down":
    rec("인터넷이 끊겨도 프로그램이 멈추지 않고 끝남(오류 추적 없음)", "Traceback" not in log, "Traceback 있음" if "Traceback" in log else "")
    rec("기사 0건이면 사이트(index.html)를 빈 화면으로 덮어쓰지 않음", "index.html" not in ch, f"바뀐 파일: {ch}")
    rec("기사 0건이면 오늘 요약·지난 기사 보관함을 0건으로 바꾸지 않음",
        not any(c.startswith("data/today_summary") or c.startswith("data/history") for c in ch), f"바뀐 파일: {ch}")
    rec("기사 0건이면 작업이 실패로 끝나 GitHub에서 빨간 표시(커밋·알림 안 함)", code not in (0, None), f"종료 코드 {code}")
else:
    rec("끝까지 실행(종료 코드 0, 오류 추적 없음)", code == 0 and "Traceback" not in log and "[성공]" in log, f"종료 코드 {code}")
    p = Cards()
    p.feed(html)
    m = re.search(r"(\d{4})년 (\d{2})월 (\d{2})일 · 기사 (\d+)건", html)
    n = int(m.group(4)) if m else -1
    rec("사이트 머리말 날짜가 오늘", bool(m) and f"{m.group(1)}-{m.group(2)}-{m.group(3)}" == today, m.group(0) if m else "머리말 없음")
    rec("사이트에 기사가 1건 이상, 머리말 건수 = 카드 수", n > 0 and n == len(p.cards), f"머리말 {n}건, 카드 {len(p.cards)}개")
    bad = [c for c in p.cards if not c["title"].strip() or not re.match(r"https?://", c["href"] or "")]
    rec("모든 기사 카드에 제목·링크가 있음(빈 값 없음)", not bad and p.cards, f"문제 {len(bad)}개: {bad[:2]}")
    junk = [t for t in ("None", "undefined", "NaN", "{{", "}}", "{title}", "{link}") if t in re.sub(r"<script.*?</script>", "", html, flags=re.S)]
    rec("사이트에 'None'·'undefined'·빈 틀 자국 없음", not junk, junk)
    vsw = re.search(r"VERSION\s*=\s*'v(\d+)'", open(os.path.join(w, "sw.js"), encoding="utf-8").read()).group(1)
    miss, wrongv = [], []
    for u in p.assets:
        path = u.split("?")[0]
        if not os.path.exists(os.path.join(w, path)):
            miss.append(path)
        mv = re.search(r"\?v=(\d+)", u)
        if mv and mv.group(1) != vsw:
            wrongv.append(u)
    rec("사이트가 부르는 앱 파일이 모두 있음", not miss and p.assets, miss or f"{len(p.assets)}개")
    rec(f"앱 파일 버전(?v=)이 서비스워커 버전 v{vsw}와 같음", not wrongv, wrongv)
    core = re.findall(r"'\./([^']*)'", open(os.path.join(w, "sw.js"), encoding="utf-8").read().split("];")[0])
    cmiss = [c for c in core if c and not os.path.exists(os.path.join(w, c))]
    rec("서비스워커 저장 목록의 파일이 모두 있음(하나라도 없으면 앱 설치 실패)", not cmiss, cmiss or f"{len(core)}개")
    try:
        s = json.load(open(os.path.join(w, "data", "today_summary.json"), encoding="utf-8"))
        rec("오늘 요약(앱 아침 알림용) 날짜=오늘, 기사 수>0", s.get("date") == today and int(s.get("articles", 0)) > 0, s)
    except Exception as e:
        rec("오늘 요약(앱 아침 알림용) 날짜=오늘, 기사 수>0", False, e)
    try:
        hi = json.load(open(os.path.join(w, "data", "history", "index.json"), encoding="utf-8"))
        mon = json.load(open(os.path.join(w, "data", "history", today[:7] + ".json"), encoding="utf-8"))
        txt = json.dumps(mon, ensure_ascii=False)
        links = [c["href"] for c in p.cards]
        got = [l for l in links if l in txt]
        rec("지난 기사 보관함에 오늘 기사가 들어감", today in txt and len(got) == len(links), f"오늘 기사 {len(got)}/{len(links)}건")
        rec("지난 기사 목록(index.json)에 이번 달이 있음", today[:7] in json.dumps(hi), hi.get("months", hi)[:3] if isinstance(hi.get("months"), list) else "")
    except Exception as e:
        rec("지난 기사 보관함에 오늘 기사가 들어감", False, e)
    try:
        ru = json.load(open(os.path.join(w, "recent_published_urls.json"), encoding="utf-8"))
        miss_u = [c["href"] for c in p.cards if c["href"] not in ru and "news.example.com" in c["href"]]
        rec("오늘 올린 기사 주소가 중복 차단 목록에 저장됨", not miss_u, miss_u[:3])
    except Exception as e:
        rec("오늘 올린 기사 주소가 중복 차단 목록에 저장됨", False, e)
    allowed = committed_paths()
    lost = [c for c in ch if not covered(c, allowed) and not c.startswith(("card_news_", "morning_briefing_"))]
    rec("새벽 작업이 바꾼 파일은 모두 커밋 목록(update_threads.yml git add)에 있음", not lost, f"빠진 파일: {lost}" if lost else f"{len(ch)}개 모두 포함")
    if mode == "ok":
        rec("첫 실행: 아침열기 초안 메일·카드 메일이 만들어짐(가짜 메일함)", log.count("메일 발송 성공") >= 2, re.findall(r"\S*메일 발송 \S+", log))
        puts = re.search(r"VERIFY_KV_PUTS (\[.*\])", log)
        puts = json.loads(puts.group(1)) if puts else []
        rec("첫 실행: 뉴스 카드 PNG·day.json·index.json이 보관함(가짜 KV)에 올라감",
            any(k.endswith("00_cover.png") for k in puts) and f"cards/{today}/day.json" in puts and "cards/index.json" in puts, puts[-3:])
        # 카드 기사 고르는 기준(2026-12-31): 홍보·회사 소식 걸러내기가 돌고, 최근 카드 기록은 링크 해시만 남김
        rec("첫 실행: 카드 후보에서 상품 홍보·회사 소식 걸러내기가 돎", "[카드뉴스] 후보에서 뺌:" in log,
            (re.findall(r"\[카드뉴스\] 후보에서 뺌: [^\n]*", log) or ["로그 없음"])[0])
        try:
            st = json.load(open(os.path.join(w, "data", "card_status.json"), encoding="utf-8"))
            rows = st.get("recent") or []
            keys = [k for r in rows for k in r.get("k", [])]
            ok = st.get("date") == today and rows and all(re.fullmatch(r"[0-9a-f]{12}", k) for k in keys) \
                and "http" not in json.dumps(st)
            rec("첫 실행: 카드 상태에 오늘 카드 기사 해시만 기록(기사 주소는 안 남김)", ok, f"{len(rows)}일·{len(keys)}건")
        except Exception as e:
            rec("첫 실행: 카드 상태에 오늘 카드 기사 해시만 기록(기사 주소는 안 남김)", False, e)
    if mode == "second":
        rec("두 번째 실행: 초안 메일 다시 안 보냄", "초안 메일은 새벽 실행에서 이미 보냄" in log or "초안 메일 발송 생략" in log)
        rec("두 번째 실행: 카드뉴스 다시 안 만듦(첫 실행에서 만듦)", "카드는 첫 실행에서 만듦" in log)
    if mode == "flaky":
        rec("구글 뉴스 503 → 재시도해서 기사 수집", "회차 재시도" in log and n > 0, f"재시도 {log.count('회차 재시도')}번, 기사 {n}건")
    if mode == "badxml":
        calls = json.loads(re.search(r"VERIFY_NET_CALLS (\{.*\})", log).group(1))
        broken = len(re.findall(r"수집 실패: no element found", log))
        rec("깨진 RSS를 받은 테마만 '수집 실패'로 빠지고 나머지 테마로 사이트가 만들어짐",
            calls["rss_fail"] > 0 and broken == calls["rss_fail"] and n > 0, f"깨진 RSS {calls['rss_fail']}개, 실패 기록 {broken}개, 기사 {n}건")

json.dump(res, open(out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
sys.exit(1 if any(r["status"] == "FAIL" for r in res) else 0)
