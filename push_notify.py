# -*- coding: utf-8 -*-
"""앱 아침 알림: 오늘 사이트에 오른 기사 수를 알림 받기를 켠 폰에 보낸다.

새벽 브리핑이 남긴 data/today_summary.json(기사 수·첫 기사 제목만)을 읽어,
카드 보관함 Worker의 /api/push/send(승현님 코드로만 됨)에 40명씩 나눠 보내게 한다.
알림 키·구독 주소는 Worker 안 비공개 저장소에만 있다(리포·로그에 남지 않음).
필요한 값: CARD_OWNER_CODE(GitHub Secrets, 카드 보관함과 같은 코드)
"""
import json
import os
import sys
import urllib.request
from datetime import datetime, timedelta, timezone

KST = timezone(timedelta(hours=9))
# 기본 'Python-urllib' 이름은 Cloudflare가 막는 일이 있어 이름을 붙인다
UA = "achim-morning-push/1.0 (+https://exodusy5351-lgtm.github.io/morning_briefing/)"
SITE_URL = "https://exodusy5351-lgtm.github.io/morning_briefing/"


def message(summary):
    n = int(summary.get("articles", 0))
    core = int(summary.get("core", 0))
    pet = int(summary.get("petitions", 0))
    head = f"오늘 기사 {n}건" + (f" · 주력 담보 {core}건" if core else "") + (f" · 국회청원 {pet}건" if pet else "")
    top = (summary.get("top") or "").strip()
    return {"title": "아침열기 News", "body": head + (f"\n{top}" if top else ""), "url": SITE_URL}


def card_api():
    with open("card_api.json", "r", encoding="utf-8") as f:
        return json.load(f)["url"].rstrip("/")


def send_all(api, code, msg, poster=None, max_rounds=200):
    """40명씩 끝까지 보낸다 → {sent, failed, gone, total}"""
    def post(body):
        req = urllib.request.Request(api + "/api/push/send", data=json.dumps(body).encode("utf-8"), method="POST",
                                     headers={"X-Card-Code": code, "Content-Type": "application/json",
                                              "Origin": "https://exodusy5351-lgtm.github.io", "User-Agent": UA})
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.loads(r.read().decode("utf-8"))
    poster = poster or post
    tot = {"sent": 0, "failed": 0, "gone": 0, "total": 0, "skipped": False}
    offset = 0
    for _ in range(max_rounds):
        r = poster(dict(msg, offset=offset))
        if r.get("skipped"):
            tot["skipped"] = True
            break
        for k in ("sent", "failed", "gone"):
            tot[k] += int(r.get(k, 0))
        tot["total"] = int(r.get("total", tot["total"]))
        if r.get("next") is None:
            break
        offset = int(r["next"])
    return tot


def http_why(e):
    """HTTPError면 상태 번호와 서버가 준 오류 이름(error 칸, Cloudflare 오류 번호)만 — 코드·구독 정보는 안 찍는다"""
    import re
    import urllib.error
    if not isinstance(e, urllib.error.HTTPError):
        return type(e).__name__
    try:
        body = e.read().decode("utf-8", "replace")[:2000]
    except Exception:
        body = ""
    m = re.search(r'"error"\s*:\s*"([a-z_]{1,20})"', body) or re.search(r"error code:?\s*(\d{3,4})", body, re.I)
    return f"HTTP {e.code}" + (f" ({m.group(1)})" if m else "")


def check(api, code):
    """보내지 않고 서버 상태만 본다: 공개 키 주소와 승현님 코드 확인"""
    for path, hdr in (("/api/push/key", {}), ("/api/check", {"X-Card-Code": code})):
        req = urllib.request.Request(api + path, headers=dict(hdr, Origin="https://exodusy5351-lgtm.github.io", **{"User-Agent": UA}))
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                body = json.loads(r.read().decode("utf-8"))
                print(f"[알림 점검] {path}: HTTP {r.status}" + (f" role={body.get('role')}" if "role" in body else " (키 있음)" if body.get("publicKey") else ""))
        except Exception as e:
            print(f"[알림 점검] {path}: {http_why(e)}")


def main():
    today = datetime.now(KST).strftime("%Y-%m-%d")
    code = os.environ.get("CARD_OWNER_CODE", "").strip()
    if not code:
        print("[알림] CARD_OWNER_CODE 없음 → 생략")
        return 0
    if "--check" in sys.argv[1:] or os.environ.get("PUSH_CHECK_ONLY") == "1":
        check(card_api(), code)
        return 0
    try:
        with open(os.path.join("data", "today_summary.json"), "r", encoding="utf-8") as f:
            summary = json.load(f)
    except Exception:
        print("[알림] 오늘 요약 파일 없음 → 생략")
        return 0
    if summary.get("date") != today:
        print(f"[알림] 오늘({today}) 새벽 브리핑 결과가 아직 없음(마지막 {summary.get('date')}) → 알림 안 보냄")
        return 0
    if int(summary.get("articles", 0)) <= 0:
        print("[알림] 오늘 기사 0건 → 알림 안 보냄")
        return 0
    try:
        tot = send_all(card_api(), code, dict(message(summary), day=today))
    except Exception as e:
        print(f"[알림] 보내기 실패: {http_why(e)}")
        return 1
    if tot["skipped"]:
        print("[알림] 오늘 알림은 이미 보냄 → 생략")
        return 0
    print(f"[알림] 구독 {tot['total']}명 중 보냄 {tot['sent']} · 실패 {tot['failed']} · 해지된 폰 정리 {tot['gone']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
