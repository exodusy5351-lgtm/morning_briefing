"""사이트 밖으로 보내는 것: 내 우편함 '보험마케팅' 방 요약, 영업단장 전용 아침열기 초안 메일."""
import json
import os
import re
import urllib.request

from briefing_config import BRIEFING_TITLE, CATEGORIES, CI_MODE, DRY_RUN


# =========================================================================
# 내 우편함(arsen-mailbox) 연동: 브리핑 요약을 '보험마케팅' 방에 올리고 비서들을 부른다
# =========================================================================
# GitHub Secret MAILBOX_INVITE = 우편함에서 '사람' 참가자(뉴스봇)로 받은 초대 링크 전체
#   예) https://my-mailbox.exodusy5351.workers.dev/r/<방ID>/#k=amk_...
# 설정이 없으면 이 단계는 조용히 건너뛴다(기존 브리핑에는 영향 없음).
MAILBOX_MAX_BYTES = 3900   # 우편함 글 한 건 한도: 4KB · 2000자


MAILBOX_MAX_CHARS = 1900


MAILBOX_PER_LABEL = 2      # 테마별로 올릴 기사 수


def build_mailbox_text(data, today_str):
    """우편함용 짧은 브리핑. '다들,'로 시작해야 방의 비서 전원에게 질문으로 걸린다."""
    head = [
        f"다들, 확인 부탁해요. [{BRIEFING_TITLE}] {today_str}",
        "카드뉴스: https://exodusy5351-lgtm.github.io/morning_briefing/",
    ]
    tail = ["", "요청: 각자 오늘 영업에 쓸 포인트 1개와 고객 상담 멘트 1줄씩 답글로 달아주세요."]
    by_label = {}
    for cat_id, info in CATEGORIES.items():
        items = data.get(cat_id) or []
        if isinstance(items, list):
            by_label.setdefault(info["label"], []).extend(i for i in items if isinstance(i, dict) and i.get("title"))
    body = []
    for label, items in by_label.items():
        if items:
            body.append(f"■ {label}")
            body.extend(f"- {i['title'][:70]}" for i in items[:MAILBOX_PER_LABEL])

    def fits(lines):
        text = "\n".join(lines)
        return len(text) <= MAILBOX_MAX_CHARS and len(text.encode("utf-8")) <= MAILBOX_MAX_BYTES

    lines = list(head)
    for line in body:  # 한도 안에서 앞쪽 테마부터 채운다
        if not fits(lines + [line] + tail):
            break
        lines.append(line)
    return "\n".join(lines + tail)


def parse_mailbox_invite(link):
    """초대 링크 -> (메시지 API 주소, 열쇠). 형식이 틀리면 None."""
    m = re.match(r"^(https://[^/]+)/r/([\w-]+)/?#k=(amk_[\w-]+)$", re.sub(r"\s+", "", link or ""))
    if not m:
        return None
    base, room, key = m.groups()
    return f"{base}/api/rooms/{room}/messages", key


def post_to_mailbox(data, today_str):
    parsed = parse_mailbox_invite(os.environ.get("MAILBOX_INVITE", ""))
    if not parsed:
        raw = re.sub(r"\s+", "", os.environ.get("MAILBOX_INVITE", ""))
        if not raw:
            print("[정보] MAILBOX_INVITE 미설정 — 우편함 전송 생략")
        else:  # 값은 비밀이라 내용 대신 형식 단서만 남긴다
            print("[오류] MAILBOX_INVITE 형식 오류 — 우편함 전송 생략. "
                  f"길이 {len(raw)}자, https 시작 {raw.startswith('https://')}, '/r/' 포함 {'/r/' in raw}, "
                  f"'#k=amk_' 포함 {'#k=amk_' in raw}, 공간열쇠(ams_) 여부 {'ams_' in raw}, 연결문구 여부 {'[ARSEN' in raw or 'X-Mailbox-Key' in raw}")
        return
    if DRY_RUN:
        print("[DRY-RUN] 우편함 전송 생략")
        return
    url, key = parsed
    text = build_mailbox_text(data, today_str)
    req = urllib.request.Request(
        url,
        data=json.dumps({"text": text}).encode("utf-8"),
        method="POST",
        headers={"x-mailbox-key": key, "content-type": "application/json", "user-agent": "morning-briefing/1.0"},
    )
    try:
        with urllib.request.urlopen(req, timeout=20) as res:
            print(f"[완료] 우편함 전송 성공 (HTTP {res.status}, {len(text)}자)")
    except Exception as e:  # 우편함 실패가 브리핑 전체를 막지 않도록
        print(f"[오류] 우편함 전송 실패 — 브리핑은 정상 완료: {type(e).__name__} {getattr(e, 'code', '')}")


# =========================================================================
# 아침열기 초안: 공개 사이트(RC도 봄)에는 싣지 않고 영업단장 메일로만 보낸다
# GitHub Secrets: MAIL_USERNAME(보내는 Gmail 주소), MAIL_APP_PASSWORD(Gmail 앱 비밀번호),
#                 MAIL_TO(받는 주소, 없으면 MAIL_USERNAME). 하나라도 없으면 조용히 건너뜀.
# 로그는 공개 리포에서 누구나 볼 수 있으므로 주소·초안 내용은 로그에 찍지 않는다.
# =========================================================================
def send_private_draft(pick_result, today, first_run_today=True):
    if not pick_result or not pick_result.get("morning_draft"):
        print("[정보] 아침열기 초안 없음 — 메일 발송 생략")
        return False
    draft = pick_result["morning_draft"]
    body_lines = [draft, "", "-" * 30, "오늘의 한 건 기사"]
    for p in pick_result.get("picks", []):
        it = p["item"]
        body_lines += [f"· {it['title']}", f"  {it.get('link', '')}"]
    body_lines += ["", "이 초안은 공개 사이트에 올라가지 않고 이 메일로만 보내집니다."]
    body = "\n".join(body_lines)

    if not CI_MODE:  # 로컬 실행: 파일로도 남김 (.gitignore의 morning_briefing_*.txt 패턴)
        path = f"morning_briefing_draft_{today.strftime('%Y%m%d')}.txt"
        try:
            with open(path, "w", encoding="utf-8") as f:
                f.write(body)
            print(f"[완료] 아침열기 초안 파일 저장: {path}")
        except Exception as e:
            print(f"[오류] 아침열기 초안 파일 저장 실패: {e}")

    user = os.environ.get("MAIL_USERNAME", "").strip()
    pw = re.sub(r"\s+", "", os.environ.get("MAIL_APP_PASSWORD", ""))
    to = os.environ.get("MAIL_TO", "").strip() or user
    if not (user and pw):
        print("[정보] MAIL_USERNAME/MAIL_APP_PASSWORD 미설정 — 아침열기 초안 메일 발송 생략")
        return False
    if not first_run_today:
        print("[정보] 오늘 두 번째 실행 — 아침열기 초안 메일은 새벽 실행에서 이미 보냄, 생략")
        return False
    if DRY_RUN:
        print("[DRY-RUN] 아침열기 초안 메일 발송 생략")
        return False

    import smtplib
    from email.mime.text import MIMEText
    from email.header import Header
    msg = MIMEText(body, "plain", "utf-8")
    msg["Subject"] = Header(f"[모닝브리핑] {today.month}/{today.day} 아침열기 초안", "utf-8")
    msg["From"] = user
    msg["To"] = to
    try:
        with smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=30) as smtp:
            smtp.login(user, pw)
            smtp.sendmail(user, [to], msg.as_string())
        print("[완료] 아침열기 초안 메일 발송 성공")
        return True
    except Exception as e:  # 메일 실패가 브리핑 전체를 막지 않도록. 예외 메시지에 주소가 섞일 수 있어 종류만 남김
        print(f"[오류] 아침열기 초안 메일 발송 실패: {type(e).__name__}")
        return False
