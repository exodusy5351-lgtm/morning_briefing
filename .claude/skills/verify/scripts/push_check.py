"""verify 스킬: 앱 아침 알림(push_notify.py)을 내 컴퓨터 Worker로 실제로 돌려 본다.
사용: python push_check.py <workdir> <결과 json>   (workdir = 새벽 수집을 돌린 저장소 사본)
- 오늘 기사 있음 → Worker에 보내기 요청(구독 0명이라 실제 폰 알림은 없음), 같은 날 두 번째 → '이미 보냄'
- 기사 0건 / 오늘 결과 없음 → 안 보냄"""
import json
import os
import socket
import subprocess
import sys
from datetime import datetime, timedelta

here = os.path.dirname(os.path.abspath(__file__))
w, out = os.path.abspath(sys.argv[1]), sys.argv[2]
res = []


def rec(item, ok, detail=""):
    res.append({"item": f"[알림] {item}", "status": "PASS" if ok else "FAIL", "detail": str(detail)[:300]})
    print(("PASS " if ok else "FAIL ") + f"[알림] {item}" + (f" — {detail}" if detail else ""), flush=True)


s = socket.socket(); s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]; s.close()
import tempfile
kv = tempfile.mkdtemp(prefix="verify_push_kv_")
wp = subprocess.Popen(["node", os.path.join(here, "worker_local.mjs"), os.path.join(w, "worker", "src"), kv, str(port),
                       "https://exodusy5351-lgtm.github.io"], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
for _ in range(50):
    if "WORKER_READY" in (wp.stdout.readline() or "") or wp.poll() is not None:
        break
summary_path = os.path.join(w, "data", "today_summary.json")
orig = open(summary_path, encoding="utf-8").read()
api_path = os.path.join(w, "card_api.json")
api_orig = open(api_path, encoding="utf-8").read()
open(api_path, "w").write(json.dumps({"url": f"http://127.0.0.1:{port}"}))
env = {k: v for k, v in os.environ.items() if not k.startswith(("MAIL_", "GEMINI", "CF_"))}
env.update({"CARD_OWNER_CODE": "verify-owner-1234", "PUSH_CHECK_ONLY": "0", "TZ": "Asia/Seoul"})


def run():
    p = subprocess.run([sys.executable, "push_notify.py"], cwd=w, env=env, capture_output=True, text=True, timeout=120)
    return p.returncode, p.stdout + p.stderr


try:
    summ = json.loads(orig)
    rc, o = run()
    rec("오늘 기사 있음 → 알림 보내기 요청 성공(Worker 응답 받음)", rc == 0 and "구독" in o and "보냄" in o and int(summ.get("articles", 0)) > 0, o.strip()[-120:])
    rc, o = run()
    rec("같은 날 두 번째(8시·9시 재실행) → '이미 보냄'으로 생략", rc == 0 and "이미 보냄" in o, o.strip()[-120:])
    json.dump(dict(summ, articles=0), open(summary_path, "w", encoding="utf-8"))
    rc, o = run()
    rec("예외: 기사 0건 → 알림 안 보냄", rc == 0 and "0건" in o and "안 보냄" in o, o.strip()[-80:])
    y = (datetime.now() - timedelta(days=1)).strftime("%Y-%m-%d")
    json.dump(dict(summ, date=y), open(summary_path, "w", encoding="utf-8"))
    rc, o = run()
    rec("예외: 오늘 새벽 결과가 없음(어제 날짜) → 알림 안 보냄", rc == 0 and "아직 없음" in o, o.strip()[-80:])
finally:
    open(summary_path, "w", encoding="utf-8").write(orig)
    open(api_path, "w", encoding="utf-8").write(api_orig)
    wp.terminate()
json.dump(res, open(out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
sys.exit(1 if any(x["status"] == "FAIL" for x in res) else 0)
