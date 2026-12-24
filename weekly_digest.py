# -*- coding: utf-8 -*-
"""금요일 주간 묶음: 이번 주 핵심 기사 5건 + 카드 + 익명 조회 통계를 승현님 Gmail로 한 통.

- 기사: 새벽 브리핑이 남긴 data/week_log.json(사이트에 올린 기사 제목·링크·점수)
- 조회 수: 카드 보관함 Worker /api/stats(승현님 코드로만). 기사별 누른 횟수·하루 앱 연 기기 수·알림 받는 폰 수. 누가 봤는지는 없음.
- 순서: 조회 수 많은 순 → 같으면 영업 점수 높은 순
- 카드: 앱 보관함(비공개 KV)에서 그 기사로 만든 뉴스 카드, 이번 주 아침열기 카드 표지
필요한 값: MAIL_USERNAME, MAIL_APP_PASSWORD, CARD_OWNER_CODE, CF_ACCOUNT_ID, CF_API_TOKEN (없으면 그 부분만 빠짐)
"""
import json
import os
import re
import sys
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone

KST = timezone(timedelta(hours=9))
TOP_N = 5
MAX_CARD_FILES = 12
WEEKDAY = "월화수목금토일"


def log(msg):
    print(msg, flush=True)


def week_range(now):
    """이번 주 월요일 ~ 오늘(금요일 실행이면 월~금)"""
    start = (now - timedelta(days=now.weekday())).date()
    return start, now.date()


def week_articles(log_data, start, end):
    """날짜 범위의 기사(같은 링크는 한 번) → [{link, title, label, score, core, date}]"""
    seen = {}
    for day in sorted(log_data):
        if not (start.isoformat() <= day <= end.isoformat()):
            continue
        for a in log_data[day]:
            if a.get("cat") == "assembly_petition":
                continue
            cur = seen.get(a["link"])
            if not cur or a.get("score", 0) > cur.get("score", 0):
                seen[a["link"]] = dict(a, date=cur["date"] if cur else day)
    return list(seen.values())


def rank(articles, stats):
    views = {a["link"]: int(a.get("views", 0)) for a in (stats or {}).get("articles", [])}
    for a in articles:
        a["views"] = views.get(a["link"], 0)
    return sorted(articles, key=lambda a: (a["views"], a.get("score", 0), bool(a.get("core"))), reverse=True)


def owner_get(api, code, path):
    req = urllib.request.Request(api + path, headers={"X-Card-Code": code, "Origin": "https://exodusy5351-lgtm.github.io",
                                                      "User-Agent": "achim-weekly-digest/1.0 (+https://exodusy5351-lgtm.github.io/morning_briefing/)"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read().decode("utf-8"))


class KV:
    """앱 보관함(비공개 Workers KV) 읽기 — Cloudflare API"""
    def __init__(self, acct, token):
        import requests
        import card_news as cn
        self.requests = requests
        self.auth = {"Authorization": f"Bearer {token}"}
        ns = cn._kv_namespace_id(requests, acct, self.auth)
        self.base = f"{cn.CF_API}/accounts/{acct}/storage/kv/namespaces/{ns}/values" if ns else None

    def get(self, key):
        if not self.base:
            return None
        r = self.requests.get(f"{self.base}/{urllib.parse.quote(key, safe='')}", headers=self.auth, timeout=30)
        return r.content if r.status_code == 200 else None


def collect_cards(kv, start, end, top):
    """top 기사로 만든 뉴스 카드(+ 남는 자리는 이번 주 다른 뉴스 카드) + 아침열기 표지 → [(파일이름, 바이트)]"""
    if not kv:
        return [], 0, 0
    news, owner = [], []
    d = start
    while d <= end:
        ds = d.isoformat()
        raw = kv.get(f"cards/{ds}/day.json")
        if raw:
            day = json.loads(raw.decode("utf-8"))
            for c in day.get("cards", []):
                news.append((ds, c))
        raw = kv.get(f"owner/cards/{ds}/day.json")
        if raw:
            day = json.loads(raw.decode("utf-8"))
            if day.get("cover", {}).get("file"):
                owner.append((ds, day["cover"]["file"]))
        d += timedelta(days=1)
    order = {a["link"]: i for i, a in enumerate(top)}
    news.sort(key=lambda x: order.get(x[1].get("link"), 999))
    picked = news[:max(0, MAX_CARD_FILES - len(owner))]
    files = []
    for ds, c in picked:
        b = kv.get(f"cards/{ds}/{c['file']}")
        if b:
            files.append((f"news_{ds}_{c['file']}", b))
    n_news = len(files)
    for ds, f in owner:
        b = kv.get(f"owner/cards/{ds}/{f}")
        if b:
            files.append((f"achim_{ds}_{f}", b))
    return files, n_news, len(files) - n_news


def mail_text(start, end, top, stats, n_news, n_owner):
    def md(ds):
        d = datetime.strptime(ds, "%Y-%m-%d")
        return f"{d.month}/{d.day}({WEEKDAY[d.weekday()]})"
    lines = [f"이번 주({md(start.isoformat())}~{md(end.isoformat())}) 모닝브리핑 묶음입니다.", "", f"■ 이번 주 핵심 기사 {len(top)}건 (많이 본 순, 같으면 영업 점수 순)"]
    for i, a in enumerate(top, 1):
        tag = (" · ⭐주력 담보" if a.get("core") else "")
        lines.append(f"{i}. {a['title']}\n   {a.get('label', '')} · {md(a['date'])} · 조회 {a.get('views', 0)}회{tag}\n   {a['link']}")
    lines += ["", "■ 이번 주 조회 통계 (익명: 누가 봤는지는 모으지 않음)"]
    if stats:
        opens = stats.get("opens", [])
        if opens:
            lines.append("- 앱 연 폰 수: " + " · ".join(f"{md(o['day'])} {o['n']}대" for o in opens)
                         + f" (하루 평균 {round(sum(o['n'] for o in opens) / len(opens))}대)")
        else:
            lines.append("- 앱 연 폰 수: 아직 기록 없음")
        lines.append(f"- 아침 알림 받는 폰: {stats.get('subscribers', 0)}대")
        arts = stats.get("articles", [])[:10]
        if arts:
            lines.append("- 많이 본 기사 10건:")
            lines += [f"  {i}. {a.get('title') or a['link']} — {a['views']}회" for i, a in enumerate(arts, 1)]
        else:
            lines.append("- 기사 조회 기록이 아직 없습니다.")
    else:
        lines.append("- 조회 통계를 불러오지 못했습니다(보관함 서버·코드 확인 필요).")
    lines += ["", f"■ 첨부 카드: 뉴스 카드 {n_news}장, 신단장의 아침열기 표지 {n_owner}장",
              "카드는 영업단 내부용입니다. 전체 카드는 앱 카드 탭에서 볼 수 있습니다."]
    return "\n".join(lines)


def send(subject, body, files):
    user = os.environ.get("MAIL_USERNAME", "").strip()
    pw = re.sub(r"\s+", "", os.environ.get("MAIL_APP_PASSWORD", ""))
    to = os.environ.get("MAIL_TO", "").strip() or user
    if not (user and pw):
        log("[주간 묶음] MAIL_USERNAME/MAIL_APP_PASSWORD 없음 → 생략")
        return False
    import smtplib
    from email.header import Header
    from email.mime.image import MIMEImage
    from email.mime.multipart import MIMEMultipart
    from email.mime.text import MIMEText
    msg = MIMEMultipart()
    msg["Subject"] = Header(subject, "utf-8")
    msg["From"], msg["To"] = user, to
    msg.attach(MIMEText(body, "plain", "utf-8"))
    for name, data in files:
        img = MIMEImage(data, _subtype="png")
        img.add_header("Content-Disposition", "attachment", filename=name)
        msg.attach(img)
    with smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=60) as smtp:
        smtp.login(user, pw)
        smtp.sendmail(user, [to], msg.as_string())
    return True


def main():
    now = datetime.now(KST)
    start, end = week_range(now)
    try:
        with open(os.path.join("data", "week_log.json"), "r", encoding="utf-8") as f:
            log_data = json.load(f)
    except Exception:
        log_data = {}
    arts = week_articles(log_data, start, end)
    stats = None
    code = os.environ.get("CARD_OWNER_CODE", "").strip()
    if code:
        try:
            api = json.load(open("card_api.json", encoding="utf-8"))["url"].rstrip("/")
            stats = owner_get(api, code, f"/api/stats?from={start.isoformat()}&to={end.isoformat()}")
        except Exception as e:
            log(f"[주간 묶음] 조회 통계 불러오기 실패: {type(e).__name__}")
    top = rank(arts, stats)[:TOP_N]
    kv = None
    acct, token = os.environ.get("CF_ACCOUNT_ID", ""), os.environ.get("CF_API_TOKEN", "")
    if acct and token:
        try:
            kv = KV(acct, token)
        except Exception as e:
            log(f"[주간 묶음] 카드 보관함 접속 실패: {type(e).__name__}")
    files, n_news, n_owner = collect_cards(kv, start, end, top)
    subject = f"[모닝브리핑] {start.month}/{start.day}~{end.month}/{end.day} 주간 묶음 — 핵심 기사 {len(top)}건·카드 {len(files)}장"
    body = mail_text(start, end, top, stats, n_news, n_owner)
    try:
        ok = send(subject, body, files)
    except Exception as e:
        log(f"[주간 묶음] 메일 발송 실패: {type(e).__name__}")
        return 1
    if ok:
        log(f"[주간 묶음] 발송: 기사 {len(top)}건, 카드 {len(files)}장, 통계 {'있음' if stats else '없음'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
