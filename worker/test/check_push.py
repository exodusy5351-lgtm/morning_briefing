# 워커가 만든 알림 암호문을 표준 라이브러리(http_ece)로 풀어 보고, 보낸 서버 서명(VAPID)을 확인한다.
import base64, json, sys
import http_ece
from cryptography.hazmat.primitives.serialization import load_der_private_key
from cryptography.hazmat.primitives.asymmetric import ec, utils
from cryptography.hazmat.primitives import hashes
d = json.load(open(sys.argv[1]))
priv = load_der_private_key(base64.b64decode(d["uaPriv"]), None)
def ub(s): return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))
plain = http_ece.decrypt(base64.b64decode(d["body"]), private_key=priv, auth_secret=ub(d["auth"]), version="aes128gcm")
msg = json.loads(plain)
assert msg["title"] == "아침열기" and msg["body"] == "오늘 기사 12건", msg
h = d["headers"]; assert h["Content-Encoding"] == "aes128gcm"
t = h["Authorization"].split("t=")[1].split(",")[0]; k = h["Authorization"].split("k=")[1]
assert k == d["vapidPub"]
hd, cl, sig = t.split(".")
claims = json.loads(ub(cl)); assert claims["aud"] == "https://fcm.googleapis.com" and claims["sub"].startswith("https://"), claims
pub = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), ub(k))
raw = ub(sig); der = utils.encode_dss_signature(int.from_bytes(raw[:32], "big"), int.from_bytes(raw[32:], "big"))
pub.verify(der, f"{hd}.{cl}".encode(), ec.ECDSA(hashes.SHA256()))
print("push crypto ok:", msg)
