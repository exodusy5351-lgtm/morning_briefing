"""verify 스킬용 가짜 메일 서버: smtplib.SMTP_SSL을 바꿔 보낸 메일을 VERIFY_MAIL_DIR에 .eml로 남긴다(밖으로 안 나감)."""
import os
import smtplib

SENT = []


class FakeSMTP:
    def __init__(self, host, port=0, *a, **kw):
        self.host = host

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def login(self, user, pw):
        return (235, b"ok")

    def sendmail(self, frm, to, msg):
        d = os.environ.get("VERIFY_MAIL_DIR", "")
        n = len(SENT) + 1
        if d:
            os.makedirs(d, exist_ok=True)
            with open(os.path.join(d, f"mail_{n}.eml"), "w", encoding="utf-8") as f:
                f.write(msg)
        SENT.append({"from": frm, "to": list(to), "bytes": len(msg)})
        return {}

    def send_message(self, msg, *a, **kw):
        return self.sendmail(msg.get("From", ""), [msg.get("To", "")], msg.as_string())

    def quit(self):
        pass


def install():
    smtplib.SMTP_SSL = FakeSMTP
    smtplib.SMTP = FakeSMTP
