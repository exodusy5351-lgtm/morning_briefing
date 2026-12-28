"""verify 스킬: 결과 json들을 모아 보고서(report.md)를 만든다. 사용: python make_report.py <결과 폴더>
'2. 발견 및 수정한 버그'의 원인·수정 내역은 사람이(또는 Claude가) 고친 뒤 채운다 — 이 스크립트는 FAIL 목록만 적는다."""
import glob
import json
import os
import re
import subprocess
import sys

out = sys.argv[1]
items = []
for f in sorted(glob.glob(os.path.join(out, "r", "*.json"))):
    step = os.path.basename(f)[0]
    try:
        for r in json.load(open(f, encoding="utf-8")):
            items.append(dict(r, step=r.get("step", step), file=os.path.basename(f)))
    except Exception as e:
        items.append({"item": f"{os.path.basename(f)} 결과 읽기", "status": "FAIL", "detail": str(e), "step": step})
exp = os.path.join(out, "expected.txt")
for name in (open(exp, encoding="utf-8").read().split() if os.path.exists(exp) else []):
    if not os.path.exists(os.path.join(out, "r", name + ".json")):
        items.append({"item": f"{name} 단계 결과 파일 없음(검사가 도중에 멈추거나 시간 초과)", "status": "FAIL",
                      "detail": "로그 폴더의 해당 .log를 볼 것", "step": name[0]})
logs = ""
for lg in glob.glob(os.path.join(out, "*.log")):
    logs += open(lg, encoding="utf-8", errors="replace").read()

passed = [i for i in items if i["status"] == "PASS"]
failed = [i for i in items if i["status"] == "FAIL"]
skipped = [i for i in items if i["status"] == "SKIP"]
live_ok = any(i["item"].startswith("실제 인터넷 수집") and i["status"] == "PASS" for i in items)
names = {"1": "1단계 실행 환경", "2": "2단계 정상 동작", "3": "3단계 예외/변경"}

try:
    repo = subprocess.run(["git", "rev-parse", "--show-toplevel"], capture_output=True, text=True).stdout.strip()
    head = subprocess.run(["git", "-C", repo, "log", "-1", "--format=%h %s"], capture_output=True, text=True).stdout.strip()
    dirty = subprocess.run(["git", "-C", repo, "status", "--porcelain"], capture_output=True, text=True).stdout.strip()
except Exception:
    head, dirty = "?", ""

L = ["# verify 결과", "", f"- 기준 커밋: {head}" + (" (+ 커밋 안 한 수정 포함)" if dirty else ""),
     f"- 통과 {len(passed)} · 실패 {len(failed)} · 확인 못 함 {len(skipped)}",
     "- 판정: " + ("**실패 — 원인을 고친 뒤 1단계부터 처음부터 다시 돌릴 것**" if failed else "통과(아래 '확인하지 못한 항목'은 통과가 아님)"), ""]
L += ["## 1. 검증 통과 항목 (실제 실행 결과 요약)", ""]
for st in ("1", "2", "3"):
    grp = [i for i in passed if i["step"] == st]
    if grp:
        L.append(f"**{names[st]}**")
        L += [f"- {i['item']}" + (f" — {i['detail']}" if i.get("detail") else "") for i in grp]
        L.append("")
L += ["## 2. 발견 및 수정한 버그 (원인과 수정 내역)", ""]
if failed:
    L.append("이번 실행에서 실패한 항목(원인을 고치고 1단계부터 다시 돌린 뒤, 여기에 원인·수정 내역을 적는다):")
    L += [f"- FAIL {i['item']}" + (f" — {i['detail']}" if i.get("detail") else "") for i in failed]
else:
    L.append("이번 실행에서 실패한 항목 없음. (앞선 실행에서 고친 버그가 있으면 원인·수정 내역을 여기에 적는다)")
L += ["", "## 3. 확인하지 못한 항목 (미확인 사유 포함)", ""]
L += [f"- {i['item']} — {i.get('detail') or '이 환경에서 실행 못 함'}" for i in skipped]
fixed = [
    (not live_ok, "실제 구글 뉴스·유튜브·금감원·국회청원에서 기사 모으기 — verify는 가짜 인터넷(시험용 RSS)으로 돌림. 실제 사이트 모양이 바뀌어 수집이 깨지는지는 실제 새벽 실행 로그로만 알 수 있음"),
    (True, "구글 AI(Gemini) 실제 응답(화법·오늘의 한 건·카드 문구) — 키 없이 돌림. 카드 문구는 시험용 답으로 대신해 PNG·업로드 경로만 확인"),
    (True, "Gmail에서 실제 아침열기 메일 읽기(IMAP) — 시험 메일로 대신함(메일 해석은 test_morning_cards.py 단위 시험만)"),
    (True, "실제 메일 발송(Gmail SMTP) — 가짜 메일함에 .eml로만 남김"),
    (True, "실제 Cloudflare KV·Worker 배포(deploy_card_worker.yml)와 workers.dev 주소 — 같은 Worker 코드를 내 컴퓨터에서 띄워 확인"),
    (True, "GitHub Actions 예약 실행·커밋/푸시 단계, cron-job.org 깨우기 — 워크플로 자체는 돌리지 않음(커밋 목록과 바뀐 파일이 맞는지만 확인)"),
    (True, "실제 폰에 알림 도착(구독 0명인 내 컴퓨터 Worker로 보내기 요청까지만), 아이폰 Safari·안드로이드 실기기 화면(헤드리스 크롬만)"),
    ("Pretendard 글꼴을 못 불러와" in logs, "카드 PNG의 Pretendard 글꼴 — 이 환경에서 글꼴 CDN이 막혀 기본 글꼴로 찍힘(실제 카드 글꼴·줄바꿈은 확인 못 함)"),
]
L += [f"- {t}" for cond, t in fixed if cond]
open(os.path.join(out, "report.md"), "w", encoding="utf-8").write("\n".join(L) + "\n")
print("\n".join(L))
sys.exit(1 if failed else 0)
