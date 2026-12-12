# 임시 진단 스크립트 (claude/diag-tmp 브랜치 전용, main에 합치지 않음)
import json, re, ssl, urllib.request, urllib.parse, collections
import xml.etree.ElementTree as ET
import briefing_agent as ba

print("\n=== 2. 본문 크롤링 성공률 ===")
ctx = ssl._create_unverified_context()
for cat in ["silson", "caregiving", "hospital_cost"]:
    q = ba.CATEGORIES[cat]["query"] + " when:2d"
    u = f"{ba.RSS_BASE_URL}?q={urllib.parse.quote(q)}&hl=ko&gl=KR&ceid=KR:ko"
    root = ET.fromstring(urllib.request.urlopen(urllib.request.Request(u, headers=ba.HEADERS), timeout=15, context=ctx).read())
    its = root.findall('.//item')
    print(f"[{cat}] RSS {len(its)}건")
    ok = 0
    for it in its[:6]:
        t = it.find('title').text; l = it.find('link').text
        r = ba.resolve_google_news_url(l)
        b = ba.fetch_article_body(l)
        ok += bool(b and len(b) > 40)
        print(f"   resolved={'Y' if r else 'N'} body={len(b or '')} | {t[:40]} | {(b or '')[:70]}")
    print(f"   -> 본문 확보 {ok}/6")

print("\n=== 3. CoT 탈락 상세 ===")
_orig = ba.evaluate_article_cot
def _wrap(title, body="", hook=True):
    r = _orig(title, body, hook)
    if body is not None and not r["adopted"] and r["checklist_hits"]:
        print(f"      [진단] 탈락 hits={r['checklist_hits']} ctx={r['has_context']} body={len(body or '')} | {title[:45]}")
    return r
ba.evaluate_article_cot = _wrap
for cat in ["silson", "caregiving"]:
    res = ba.fetch_category_news(cat, ba.CATEGORIES[cat])
    print(f"[{cat}] 통과 {len(res) if res else 0}건")

print("decode stats", ba._GNEWS_STATS)
