"""verify 스킬: run_cards.py(아침열기 카드) 결과 검사.
사용: python check_cards.py <로그> <상황> <kv 폴더> <메일 폴더> <결과 json>
상황: first(그날 첫 메일) / again(같은 메일로 다시 실행) / force(다시 만들기) / nodir(영업방향 없는 메일) / nosecret(메일 설정 없음)"""
import email
import json
import os
import re
import sys

log_path, mode, kv, mail_dir, out = sys.argv[1:6]
log = open(log_path, encoding="utf-8", errors="replace").read()
res = []


def rec(item, ok, detail=""):
    res.append({"item": f"[카드 {mode}] {item}", "status": "PASS" if ok else "FAIL", "detail": str(detail)[:400]})
    print(("PASS " if ok else "FAIL ") + f"[카드 {mode}] {item}" + (f" — {detail}" if detail else ""), flush=True)


m = re.search(r"VERIFY_CARDS (\{.*\})", log)
r = json.loads(m.group(1)) if m else {}
puts, day = r.get("kv_puts", []), r.get("day", "")
rec("끝까지 실행(종료 코드 0, 오류 추적 없음)", bool(m) and r.get("exit") == 0 and "Traceback" not in log, f"종료 {r.get('exit')}")
pngs = [k for k in puts if k.startswith(f"owner/cards/{day}/") and k.endswith(".png")]
if mode in ("first", "force"):
    rec("카드 PNG(표지+장별)·day.json·index.json이 승현님 전용 칸에 올라감",
        len(pngs) >= 2 and f"owner/cards/{day}/day.json" in puts and "owner/cards/index.json" in puts, f"PNG {len(pngs)}장")
    try:
        d = json.load(open(os.path.join(kv, "owner", "cards", day, "day.json"), encoding="utf-8"))
        files = [d["cover"]["file"]] + [c["file"] for c in d["cards"]]
        missing = [f for f in files if not os.path.exists(os.path.join(kv, "owner", "cards", day, f))]
        idx = json.load(open(os.path.join(kv, "owner", "cards", "index.json"), encoding="utf-8"))
        rec("day.json의 그림 파일이 모두 있고 index.json 맨 앞이 오늘", not missing and idx["days"][0]["date"] == day, missing or idx["days"][0]["date"])
        rec("day.json에 어느 메일로 만들었는지(src) 기록", bool(d.get("src")), d.get("src"))
    except Exception as e:
        rec("day.json의 그림 파일이 모두 있고 index.json 맨 앞이 오늘", False, e)
    try:
        a = json.load(open(os.path.join(kv, "owner", "archive", "all.json"), encoding="utf-8"))
        rec("아침열기 보관함(all.json)에 오늘이 한 번만 들어감", sum(1 for x in a["days"] if x["date"] == day) == 1, f"전체 {len(a['days'])}일")
        txt = json.dumps(a, ensure_ascii=False)
        rec("보관함에 마감·시상 문장은 안 들어감(영업방향만)", "마감 문장" not in txt, "")
    except Exception as e:
        rec("아침열기 보관함(all.json)에 오늘이 한 번만 들어감", False, e)
    mails = sorted(os.listdir(mail_dir)) if os.path.isdir(mail_dir) else []
    if mails:
        msg = email.message_from_file(open(os.path.join(mail_dir, mails[-1]), encoding="utf-8"))
        imgs = [p for p in msg.walk() if p.get_content_type() == "image/png"]
        rec("카드 메일에 올린 PNG와 같은 수의 그림이 붙음", len(imgs) == len(pngs), f"메일 그림 {len(imgs)} / PNG {len(pngs)}")
    else:
        rec("카드 메일에 올린 PNG와 같은 수의 그림이 붙음", False, "메일 없음")
if mode == "again":
    rec("같은 메일로 다시 돌면 카드를 또 만들지 않음(업로드 0건)", not puts and "이미 있음" in log, puts)
if mode == "nodir":
    rec("영업방향이 없는 메일 → 카드 안 만들고 아무것도 안 올림", not pngs and f"owner/cards/{day}/day.json" not in puts and "영업방향 부분을 찾지 못함" in log, puts)
if mode == "nosecret":
    rec("메일 설정이 없으면 조용히 생략(실패로 안 끝남)", not puts and "생략" in log, "")
json.dump(res, open(out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
sys.exit(1 if any(x["status"] == "FAIL" for x in res) else 0)
