"""verify 스킬용 가짜 Cloudflare KV: requests.get/put 중 api.cloudflare.com 요청만 가로채
폴더(VERIFY_KV_DIR)에 파일로 저장한다. 실제 Cloudflare에는 아무것도 보내지 않는다.
card_news.py·morning_cards.py·achim_archive.py의 업로드 코드는 고치지 않고 그대로 돈다.
같은 폴더를 worker_local.mjs가 읽어 앱(브라우저)에 내준다."""
import json
import os
import urllib.parse

KV_TITLE = "achim-cards"
NS_ID = "verify-kv"
PUTS = []


class _R:
    def __init__(self, status, content=b""):
        self.status_code = status
        self.content = content if isinstance(content, bytes) else content.encode("utf-8")
        self.text = self.content.decode("utf-8", "replace")

    def json(self):
        return json.loads(self.content.decode("utf-8"))


def _path(root, key):
    key = urllib.parse.unquote(key)
    if ".." in key.split("/") or key.startswith("/"):
        raise ValueError("bad key")
    return os.path.join(root, *key.split("/")), key


def install(root):
    import requests
    os.makedirs(root, exist_ok=True)
    real_get, real_put = requests.get, requests.put

    def is_cf(url):
        return urllib.parse.urlparse(url).hostname == "api.cloudflare.com"

    def fake_get(url, *a, **kw):
        if not is_cf(url):
            raise requests.ConnectionError("verify: outside network blocked")
        if url.rstrip("/").endswith("/storage/kv/namespaces"):
            return _R(200, json.dumps({"success": True, "result": [{"title": KV_TITLE, "id": NS_ID}]}))
        if f"/namespaces/{NS_ID}/values/" in url:
            p, _ = _path(root, url.split("/values/", 1)[1].split("?", 1)[0])
            if os.path.exists(p):
                with open(p, "rb") as f:
                    return _R(200, f.read())
            return _R(404, b'{"success":false}')
        return _R(404, b"{}")

    def fake_put(url, *a, data=None, **kw):
        if not is_cf(url):
            raise requests.ConnectionError("verify: outside network blocked")
        if f"/namespaces/{NS_ID}/values/" not in url:
            return _R(404, b"{}")
        p, key = _path(root, url.split("/values/", 1)[1].split("?", 1)[0])
        os.makedirs(os.path.dirname(p), exist_ok=True)
        body = data if isinstance(data, bytes) else (data or "").encode("utf-8")
        with open(p, "wb") as f:
            f.write(body)
        PUTS.append(key)
        return _R(200, b'{"success":true}')

    requests.get, requests.put = fake_get, fake_put
    for k in ("CF_ACCOUNT_ID", "CF_API_TOKEN"):
        os.environ[k] = "verify-dummy"
    return real_get, real_put
