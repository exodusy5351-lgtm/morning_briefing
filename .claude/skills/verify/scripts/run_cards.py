"""verify 스킬: 저장소 사본(workdir)에서 morning_cards.py의 main()을 실제로 돌린다.
Gmail 읽기만 시험용 메일로 바꾸고(fetch_morning_mails), 업로드는 가짜 KV 폴더, 메일은 가짜 SMTP로 받는다.
사용: python run_cards.py <workdir> <kv_dir> <mail_dir> [--force] [--no-direction]
시험 메일 글은 지어낸 것이다(실제 아침열기 원문 아님)."""
import json
import os
import sys
from datetime import datetime, timedelta, timezone

here = os.path.dirname(os.path.abspath(__file__))
workdir, kv_dir, mail_dir = (os.path.abspath(p) for p in sys.argv[1:4])
flags = sys.argv[4:]
for k in list(os.environ):
    if k.startswith(("MAIL_", "GEMINI", "CF_", "MAILBOX", "CARD_OWNER", "ARCHIVE_RULES")):
        del os.environ[k]
os.environ.update({"MAIL_USERNAME": "verify@example.com", "MAIL_APP_PASSWORD": "verify-dummy",
                   "MAIL_TO": "verify@example.com", "MORNING_CARD_AI": "0", "OBSIDIAN_DAILY": "0",
                   "VERIFY_MAIL_DIR": mail_dir})
if "--no-secrets" in flags:   # 메일 비밀값이 없는 날(설정 빠짐)
    del os.environ["MAIL_USERNAME"], os.environ["MAIL_APP_PASSWORD"]
sys.path.insert(0, here)
import fake_kv  # noqa: E402
import fake_net  # noqa: E402
import fake_smtp  # noqa: E402

fake_net.MODE = "down"   # 바깥 인터넷은 전부 막는다(가짜 KV·메일만 씀)
fake_net.install()
fake_kv.install(kv_dir)
fake_smtp.install()
os.chdir(workdir)
sys.path.insert(0, workdir)
import morning_cards as mc  # noqa: E402

TEXT = """수 신 : 지점장, 센터장
발 신 : 영업단
------------------------------
안녕하십니까.

1. 마감 가이드
- 시험용 마감 문장입니다. 오늘 3% 챙겨 주십쇼.

3. 영업방향 : 치료가 길어질수록 치료비 준비가 중요합니다
들어가는 말 시험 문장입니다. 치료 기간이 길어지고 있습니다.
① 치료 기간이 길어집니다
- 신약이 나오며 치료를 오래 받는 환자가 늘었습니다.
- 치료가 길어질수록 치료비 부담도 커집니다.
② 반복 보장을 확인합니다
- 특정 약물치료비 담보는 매년 1회씩 반복해서 지급합니다.
- 급여 치료 기준입니다.
③ 오늘 고객 한 분께 말해 봅니다
- "고객님, 치료받을 때마다 나오는 보장인지 확인해 보시죠."
맺음말 시험 문장입니다.

이번 주도 끝까지 붙여 봅시다.
"""
NO_DIR = """1. 마감 가이드
- 시험용 마감 문장만 있고 영업방향이 없는 메일입니다. 오늘 3% 챙겨 주십쇼.
"""
KST = timezone(timedelta(hours=9))
now = datetime.now(KST).replace(hour=9, minute=5, second=0, microsecond=0)
sent = now.replace(hour=8, minute=40)


def fake_fetch(user, pw, target, own_address=None, max_scan=1500):
    body = NO_DIR if "--no-direction" in flags else TEXT
    return {"전속": {"subject": f"[필독] 아침열기 ({target:%m/%d}) ※ 시험", "text": body, "when": sent, "uid": b"1001"}}


mc.fetch_morning_mails = fake_fetch
argv = ["--force"] if "--force" in flags else []
code = mc.main(argv, now=now)
print("VERIFY_CARDS " + json.dumps({"exit": code, "kv_puts": fake_kv.PUTS, "mails": fake_smtp.SENT,
                                     "day": now.strftime("%Y-%m-%d")}, ensure_ascii=False))
sys.exit(code or 0)
