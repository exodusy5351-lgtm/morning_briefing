"""verify 스킬: 저장소 사본(workdir)에서 briefing_agent.py를 가짜 인터넷으로 실제 실행한다.
사용: python run_briefing.py <workdir> [추가 인자...]   (VERIFY_NET 환경변수로 상황 선택)
비밀값(메일·구글 AI·Cloudflare·우편함)은 지운 채 돌리므로 아무것도 밖으로 나가지 않는다."""
import json
import os
import sys

here = os.path.dirname(os.path.abspath(__file__))
workdir = os.path.abspath(sys.argv[1])
extra = sys.argv[2:] or ["--ci", "--no-gemini"]
for k in list(os.environ):
    if k.startswith(("MAIL_", "GEMINI", "CF_", "MAILBOX", "CARD_OWNER", "ARCHIVE_RULES")):
        del os.environ[k]
sys.path.insert(0, here)
import fake_net  # noqa: E402

fake_net.install()
if os.environ.get("VERIFY_KV_DIR"):      # 카드 보관함 업로드를 가짜 KV 폴더로
    import fake_kv
    fake_kv.install(os.environ["VERIFY_KV_DIR"])
if os.environ.get("VERIFY_MAIL_DIR"):    # 메일을 가짜 SMTP로(보내는 척만, .eml로 남김)
    import fake_smtp
    fake_smtp.install()
    os.environ.update({"MAIL_USERNAME": "verify@example.com", "MAIL_APP_PASSWORD": "verify-dummy", "MAIL_TO": "verify@example.com"})
os.chdir(workdir)
sys.path.insert(0, workdir)
sys.argv = ["briefing_agent.py"] + extra
code = 0
try:
    import briefing_agent as ba   # `python briefing_agent.py`의 `if __name__ == "__main__": main()`과 같은 길
    if os.environ.get("VERIFY_FAKE_CARD_AI") == "1":
        # 카드뉴스 문구용 구글 AI 자리에 시험용 답을 넣는다(카드 PNG·보관함 업로드까지 실제로 돌게)
        import fake_card_ai
        ba._card_llm = fake_card_ai.card_llm
    r = ba.main()
    code = r if isinstance(r, int) else 0
except SystemExit as e:
    code = e.code if isinstance(e.code, int) else (0 if e.code is None else 1)
except Exception:
    import traceback
    traceback.print_exc()
    code = 1
finally:
    print(f"VERIFY_EXIT {code}")
    print("VERIFY_NET_CALLS " + json.dumps(fake_net.CALLS))
    if "fake_kv" in sys.modules:
        print("VERIFY_KV_PUTS " + json.dumps(sys.modules["fake_kv"].PUTS, ensure_ascii=False))
    if "fake_smtp" in sys.modules:
        print("VERIFY_MAILS " + json.dumps(sys.modules["fake_smtp"].SENT, ensure_ascii=False))
sys.exit(code)
