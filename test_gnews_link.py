"""구글 뉴스 링크 -> 원문 주소 풀기 (인터넷 없이 되는 부분만 시험)"""
import base64
import json
import urllib.parse

import gnews_link as g


def test_article_id():
    assert g.article_id("https://news.google.com/rss/articles/CBMiXkFV_x-1?oc=5") == "CBMiXkFV_x-1"
    assert g.article_id("https://www.yna.co.kr/view/AKR1") is None


def test_old_format_has_url_inside():
    raw = b"\x08\x13\x22\x1ehttps://www.example.co.kr/n/1234\xd2\x01\x00"
    aid = base64.urlsafe_b64encode(raw).decode().rstrip("=")
    assert g.decode_old_format(aid) == "https://www.example.co.kr/n/1234"
    new = base64.urlsafe_b64encode(b"\x08\x13\x22\x5aAU_yqLNxyz").decode().rstrip("=")
    assert g.decode_old_format(new) is None


def test_signature_and_body():
    html = '<c-wiz><div jscontroller="x" data-n-a-sg="AZ5r3eQabc" data-n-a-ts="1734500000" data-n-a-id="CBMi"></div>'
    sg, ts = g.parse_signature(html)
    assert (sg, ts) == ("AZ5r3eQabc", "1734500000")
    body = g.build_batch_body("CBMiQQ", sg, ts)
    req = json.loads(urllib.parse.unquote(body[len("f.req="):]))
    assert req[0][0][0] == "Fbv4je" and '"CBMiQQ",1734500000,"AZ5r3eQabc"' in req[0][0][1]


def test_parse_response():
    inner = json.dumps(["garturlres", "https://www.example.com/a?b=1", 1])
    text = ")]}'\n\n" + json.dumps([["wrb.fr", "Fbv4je", inner, None, None, None, "generic"], ["di", 42], ["af.httprm", 41, "x", 1]]) + "\n\n25\n[[\"e\",4,null,null,1]]"
    assert g.parse_batch_response(text) == "https://www.example.com/a?b=1"
    assert g.parse_batch_response("garbage") is None


def test_non_google_passthrough():
    assert g.resolve("https://www.yna.co.kr/view/AKR1") == "https://www.yna.co.kr/view/AKR1"


if __name__ == "__main__":
    for f in [test_article_id, test_old_format_has_url_inside, test_signature_and_body, test_parse_response, test_non_google_passthrough]:
        f()
    print("구글 뉴스 링크 풀기 테스트 통과")
