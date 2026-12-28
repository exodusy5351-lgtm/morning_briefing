#!/usr/bin/env bash
# playwright 브라우저를 내려받을 수 없는 환경(클라우드 등)에서 npm의 @sparticuz/chromium으로 크롬을 /tmp에 푼다.
# 성공하면 마지막 줄에 쓸 환경변수 두 줄을 출력한다:  export CARD_CHROME_PATH=... ; export LD_LIBRARY_PATH=...
set -euo pipefail
D=/tmp/verify_chromium_pkg
mkdir -p "$D" && cd "$D"
[ -d node_modules/@sparticuz/chromium ] || npm i --silent @sparticuz/chromium@158 >/dev/null
P=$(node -e 'require("'"$D"'/node_modules/@sparticuz/chromium/build/index.js").default.executablePath().then(p=>console.log(p))')
echo "export CARD_CHROME_PATH=$P"
echo "export LD_LIBRARY_PATH=/tmp/al2023/lib:${LD_LIBRARY_PATH:-}"
