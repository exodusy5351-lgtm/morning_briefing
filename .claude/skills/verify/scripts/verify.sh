#!/usr/bin/env bash
# verify 스킬 전체 실행: 1단계(환경) → 2단계(정상 흐름) → 3단계(예외/변경). 결과는 $OUT/report.md
# 사용: bash .claude/skills/verify/scripts/verify.sh            (저장소 어디서든)
#       VERIFY_OUT=/tmp/v bash ...                              (결과 폴더 지정)
# 지금 작업 중인 파일(커밋 안 한 것 포함)을 사본으로 복사해서 돌린다. 저장소 자체·실제 서비스에는 아무것도 쓰지 않는다.
set -u
REPO=$(git rev-parse --show-toplevel)
S="$REPO/.claude/skills/verify/scripts"
OUT=${VERIFY_OUT:-$(mktemp -d /tmp/verify.XXXXXX)}
rm -rf "$OUT"; mkdir -p "$OUT/r"
export TZ=Asia/Seoul PYTHONDONTWRITEBYTECODE=1
for k in $(env | grep -oE '^(MAIL_[A-Z_]*|GEMINI[A-Z_]*|CF_[A-Z_]*|MAILBOX[A-Z_]*|CARD_OWNER_CODE|CARD_RC_CODE|ARCHIVE_RULES)=' | tr -d '='); do unset "$k"; done
echo "verify 결과 폴더: $OUT"

copy_repo() {   # $1 = 대상 폴더. 작업 중인 파일 그대로(커밋 안 한 수정·새 파일 포함, .gitignore 제외)
  mkdir -p "$1"
  (cd "$REPO" && git ls-files -co --exclude-standard -z | xargs -0 -I{} sh -c '[ -e "{}" ] && printf "%s\0" "{}"' | tar --null -T - -cf -) | tar -xf - -C "$1"
  (cd "$1" && git init -q && git add -A && git -c user.email=verify@example.com -c user.name=verify commit -qm "verify base")
}
snap() { (cd "$1" && git add -A && git -c user.email=verify@example.com -c user.name=verify commit -qm "$2" --allow-empty); }
step() { echo; echo "=================== $* ==================="; }
expect() { echo "$1" >> "$OUT/expected.txt"; }   # 이 결과 파일이 없으면 보고서가 실패로 적는다(검사가 멈추거나 빠진 것)

# ---------------- 1단계: 실행 환경 ----------------
step "1단계 실행 환경"
expect 1a_env; python3 "$S/env_check.py" "$OUT/r/1a_env.json"
ENV_RC=$?
if [ $ENV_RC -ne 0 ]; then
  echo "꼭 필요한 것이 없어 검증을 진행할 수 없음 (위 FAIL 참고)"
  python3 "$S/make_report.py" "$OUT"; exit 2
fi
BROWSER=$(python3 -c "import json;print(next(r['status'] for r in json.load(open('$OUT/r/1a_env.json')) if r['item'].startswith('브라우저')))")
LIVE=$(python3 -c "import json;print(next(r['status'] for r in json.load(open('$OUT/r/1a_env.json')) if '구글 뉴스 RSS' in r['item']))")

# ---------------- 2단계: 정상 동작 ----------------
step "2-1 저장소 시험 파일 전부(test_*.py, Worker 시험)"
W0="$OUT/unit"; copy_repo "$W0"; expect 2a_unit
python3 - "$W0" "$OUT/r/2a_unit.json" <<'PY'
import json, os, subprocess, sys, glob
w, out = sys.argv[1:3]; res = []
for f in sorted(glob.glob(os.path.join(w, "test_*.py"))):
    p = subprocess.run([sys.executable, os.path.basename(f)], cwd=w, capture_output=True, text=True, timeout=600)
    ok = p.returncode == 0
    tail = (p.stdout + p.stderr).strip().splitlines()[-1:] or [""]
    res.append({"item": f"시험 {os.path.basename(f)}", "status": "PASS" if ok else "FAIL", "detail": tail[0][:200]})
    print(("PASS " if ok else "FAIL ") + os.path.basename(f), "—", tail[0][:120], flush=True)
p = subprocess.run(["node", "worker/test/worker.test.mjs", os.path.join(w, "worker", "src"), "/tmp/verify_push.json"], cwd=w, capture_output=True, text=True, timeout=300)
ok = p.returncode == 0 and "worker test ok" in p.stdout
res.append({"item": "시험 worker/test/worker.test.mjs(카드 보관함 경로·권한·알림 암호화)", "status": "PASS" if ok else "FAIL", "detail": (p.stdout + p.stderr).strip()[-200:]})
print(("PASS " if ok else "FAIL ") + "worker.test.mjs", flush=True)
try:
    import http_ece  # noqa
    p = subprocess.run([sys.executable, "worker/test/check_push.py", "/tmp/verify_push.json"], cwd=w, capture_output=True, text=True, timeout=120)
    ok = p.returncode == 0
    res.append({"item": "시험 worker/test/check_push.py(알림 암호문을 표준 라이브러리로 풀기)", "status": "PASS" if ok else "FAIL", "detail": (p.stdout + p.stderr).strip()[-200:]})
except ImportError:
    res.append({"item": "시험 worker/test/check_push.py(알림 암호문을 표준 라이브러리로 풀기)", "status": "SKIP", "detail": "http_ece 없음"})
print(res[-1]["status"], res[-1]["item"], flush=True)
p = subprocess.run(["git", "status", "--porcelain"], cwd=w, capture_output=True, text=True)
res.append({"item": "시험을 돌려도 저장소 파일이 바뀌지 않음", "status": "PASS" if not p.stdout.strip() else "FAIL", "detail": p.stdout.strip()[:200]})
print(res[-1]["status"], res[-1]["item"], flush=True)
json.dump(res, open(out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
PY

step "2-2 새벽 수집 실제 실행(첫 실행, 가짜 인터넷·가짜 KV·가짜 메일)"
W="$OUT/w"; KV="$OUT/kv"; ML="$OUT/mail"; copy_repo "$W"
python3 "$S/prep_first_run.py" "$W"; snap "$W" "prep first run"
(cd "$W" && VERIFY_NET=ok VERIFY_FAKE_CARD_AI=1 VERIFY_KV_DIR="$KV" VERIFY_MAIL_DIR="$ML/briefing" timeout 900 python3 "$S/run_briefing.py" "$W" > "$OUT/briefing_ok.log" 2>&1)
expect 2b_pipeline_ok; python3 "$S/check_pipeline.py" "$W" "$OUT/briefing_ok.log" ok "$OUT/r/2b_pipeline_ok.json"
snap "$W" "after first run"

step "2-3 아침열기 카드 실제 실행(시험 메일 → PNG → 보관함 → 메일)"
(cd "$W" && timeout 600 python3 "$S/run_cards.py" "$W" "$KV" "$ML/cards" > "$OUT/cards_first.log" 2>&1)
expect 2c_cards_first; python3 "$S/check_cards.py" "$OUT/cards_first.log" first "$KV" "$ML/cards" "$OUT/r/2c_cards_first.json"
snap "$W" "after cards"   # 카드 작업이 바꾼 sales_focus.json은 실제로도 카드 작업이 커밋함

step "2-4 앱 알림(push_notify.py → 내 컴퓨터 Worker)"
expect 2d_push; timeout 300 python3 "$S/push_check.py" "$W" "$OUT/r/2d_push.json"

step "2-5 사이트(PWA) 브라우저 확인 + 3단계 화면 예외"
expect 2e_site
if [ "$BROWSER" = "PASS" ]; then
  timeout 900 python3 "$S/site_smoke.py" "$W" "$KV" "$OUT/r/2e_site.json"
else
  echo '[{"item":"사이트(PWA) 브라우저 확인 전체","status":"SKIP","detail":"브라우저를 띄울 수 없음(1단계 참고)"}]' > "$OUT/r/2e_site.json"
fi

if [ "$LIVE" = "PASS" ]; then
  step "2-6 실제 인터넷으로 새벽 수집(--dry-run --no-gemini: 기록·메일 없음)"
  WL="$OUT/live"; copy_repo "$WL"; expect 2f_live
  (cd "$WL" && timeout 1200 python3 briefing_agent.py --dry-run --no-gemini > "$OUT/briefing_live.log" 2>&1; echo "VERIFY_EXIT $?" >> "$OUT/briefing_live.log")
  python3 - "$WL" "$OUT/briefing_live.log" "$OUT/r/2f_live.json" <<'PY'
import json, re, sys
w, lg, out = sys.argv[1:4]; log = open(lg, encoding="utf-8", errors="replace").read()
html = open(w + "/index.html", encoding="utf-8").read()
m = re.search(r"기사 (\d+)건", html); n = int(m.group(1)) if m else 0
ok = "VERIFY_EXIT 0" in log and n > 0
json.dump([{"item": "실제 인터넷 수집: 끝까지 실행되고 기사 1건 이상", "status": "PASS" if ok else "FAIL", "detail": f"기사 {n}건"}], open(out, "w"), ensure_ascii=False)
print(("PASS" if ok else "FAIL"), "실제 인터넷 수집", n)
PY
fi

# ---------------- 3단계: 예외/변경 ----------------
step "3-1 같은 날 두 번째 새벽 수집(아침열기 반영 재실행)"
(cd "$W" && VERIFY_NET=ok VERIFY_FAKE_CARD_AI=1 VERIFY_KV_DIR="$KV" VERIFY_MAIL_DIR="$ML/briefing2" timeout 900 python3 "$S/run_briefing.py" "$W" > "$OUT/briefing_second.log" 2>&1)
expect 3_pipeline_second; python3 "$S/check_pipeline.py" "$W" "$OUT/briefing_second.log" second "$OUT/r/3_pipeline_second.json"

step "3-2 아침열기 카드: 같은 메일로 다시 / 다시 만들기 / 영업방향 없는 메일 / 메일 설정 없음"
(cd "$W" && timeout 600 python3 "$S/run_cards.py" "$W" "$KV" "$ML/cards2" > "$OUT/cards_again.log" 2>&1)
expect 3_cards_again; python3 "$S/check_cards.py" "$OUT/cards_again.log" again "$KV" "$ML/cards2" "$OUT/r/3_cards_again.json"
(cd "$W" && timeout 600 python3 "$S/run_cards.py" "$W" "$KV" "$ML/cards3" --force > "$OUT/cards_force.log" 2>&1)
expect 3_cards_force; python3 "$S/check_cards.py" "$OUT/cards_force.log" force "$KV" "$ML/cards3" "$OUT/r/3_cards_force.json"
KV2="$OUT/kv_nodir"
(cd "$W" && timeout 600 python3 "$S/run_cards.py" "$W" "$KV2" "$ML/cards4" --no-direction > "$OUT/cards_nodir.log" 2>&1)
expect 3_cards_nodir; python3 "$S/check_cards.py" "$OUT/cards_nodir.log" nodir "$KV2" "$ML/cards4" "$OUT/r/3_cards_nodir.json"
(cd "$W" && timeout 600 python3 "$S/run_cards.py" "$W" "$KV2" "$ML/cards5" --no-secrets > "$OUT/cards_nosecret.log" 2>&1)
expect 3_cards_nosecret; python3 "$S/check_cards.py" "$OUT/cards_nosecret.log" nosecret "$KV2" "$ML/cards5" "$OUT/r/3_cards_nosecret.json"

for MODE in flaky badxml down; do
  step "3-3 새벽 수집 예외: $MODE"
  WX="$OUT/w_$MODE"; copy_repo "$WX"
  python3 "$S/prep_first_run.py" "$WX" > /dev/null; snap "$WX" "prep"
  (cd "$WX" && VERIFY_NET=$MODE VERIFY_KV_DIR="$OUT/kv_$MODE" VERIFY_MAIL_DIR="$ML/$MODE" timeout 900 python3 "$S/run_briefing.py" "$WX" > "$OUT/briefing_$MODE.log" 2>&1)
  expect "3_pipeline_$MODE"; python3 "$S/check_pipeline.py" "$WX" "$OUT/briefing_$MODE.log" "$MODE" "$OUT/r/3_pipeline_$MODE.json"
done

step "보고서"
python3 "$S/make_report.py" "$OUT"
