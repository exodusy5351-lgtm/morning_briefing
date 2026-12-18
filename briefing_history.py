"""게재 이력: 최근 14일 올린 기사(중복 차단용)와 최근 30일 빈출 키워드."""
import json
import os
from datetime import datetime, timedelta

from briefing_config import (DRY_RUN, KEYWORD_HISTORY_DAYS, KEYWORD_HISTORY_FILE,
                             RECENT_RETENTION_DAYS, RECENT_URLS_FILE)


def load_recent_urls():
    # 최근 5일간 노출되었던 기사 URL 및 제목 목록 로드 (URL 완전일치 + 제목 유사도 이중 체크용)
    if not os.path.exists(RECENT_URLS_FILE):
        return set(), []
    try:
        with open(RECENT_URLS_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
            now = datetime.now()
            valid_urls = set()
            valid_titles = []
            for u, val in data.items():
                try:
                    if isinstance(val, dict):
                        date_str = val.get("date", "")
                        title = val.get("title", "")
                    else:
                        date_str = val
                        title = ""
                    dt = datetime.strptime(date_str, "%Y-%m-%d")
                    # 오늘 날짜 기록은 제외: 같은 날 재실행(아침열기 반영용 두 번째 실행 등)에서
                    # 새벽 실행이 올린 기사까지 '이미 배포됨'으로 걸러져 화면이 비는 것을 막음
                    if date_str == now.strftime("%Y-%m-%d"):
                        continue
                    if (now - dt).days <= RECENT_RETENTION_DAYS:
                        valid_urls.add(u)
                        if title:
                            valid_titles.append(title)
                except Exception:
                    pass
            return valid_urls, valid_titles
    except Exception:
        return set(), []


def save_recent_urls(new_items):
    # 오늘 최종 배포된 기사 URL+제목 저장 및 5일 지나면 자동 정제
    urls_dict = {}
    if os.path.exists(RECENT_URLS_FILE):
        try:
            with open(RECENT_URLS_FILE, "r", encoding="utf-8") as f:
                urls_dict = json.load(f)
        except Exception:
            urls_dict = {}
    today_str = datetime.now().strftime("%Y-%m-%d")
    for item in new_items:
        u = item.get("link") if isinstance(item, dict) else item
        title = item.get("title", "") if isinstance(item, dict) else ""
        if u:
            urls_dict[u] = {"date": today_str, "title": title}
    now = datetime.now()
    cleaned_dict = {}
    for u, val in urls_dict.items():
        try:
            date_str = val.get("date", "") if isinstance(val, dict) else val
            dt = datetime.strptime(date_str, "%Y-%m-%d")
            if (now - dt).days <= RECENT_RETENTION_DAYS:
                cleaned_dict[u] = val if isinstance(val, dict) else {"date": val, "title": ""}
        except Exception:
            pass
    try:
        with open(RECENT_URLS_FILE, "w", encoding="utf-8") as f:
            json.dump(cleaned_dict, f, ensure_ascii=False, indent=2)
        print(f"[완료] 최근 노출 기사 URL {len(cleaned_dict)}건 {RECENT_URLS_FILE}에 저장 완료.")
    except Exception as e:
        print(f"[경고] 최근 기사 URL 저장 실패: {e}")


# ponytail: 고정 사전 방식 — 새로 뜨는 질병·제도 용어는 여기에 한 줄 추가 (형태소 분석은 과잉)
TREND_KEYWORDS = {
    "실손보험": ["실손", "실비"], "비급여": ["비급여"], "간병": ["간병"], "신약": ["신약"],
    "급여 적용": ["급여화", "급여 적용", "급여 등재", "급여등재", "건보 적용", "건강보험 적용"],
    "암": ["항암", "폐암", "유방암", "대장암", "위암", "간암", "췌장암", "갑상선암", "전립선암", "혈액암",
           "방광암", "림프종", "백혈병", "암 진단", "암보험", "암 환자", "암환자", "암 치료", "암치료"],
    "치매·요양": ["치매", "요양"], "산정특례": ["산정특례"], "로봇수술": ["로봇수술", "로봇 수술"],
    "CAR-T": ["car-t"], "고지의무": ["고지의무"], "자동차보험": ["자동차보험", "車보험", "차보험"],
    "손해율": ["손해율"], "절판": ["절판"], "리모델링": ["리모델링"], "유병자": ["유병자"],
    "도수치료": ["도수"], "백내장": ["백내장"], "수술비": ["수술비"],
    "치료비": ["치료비", "진료비", "병원비", "의료비"], "건강보험": ["건강보험", "건보"],
    "약가": ["약가"], "희귀질환": ["희귀"], "보험사기": ["보험사기"], "태아보험": ["태아"],
    "운전자보험": ["운전자보험"], "본인부담": ["본인부담"],
}


def trend_labels(title):
    t = title.lower()
    return [label for label, kws in TREND_KEYWORDS.items() if any(k in t for k in kws)]


def top_keywords(history, today, days=30, n=5):
    """history({날짜: [기사 제목]})에서 최근 days일 안에 가장 많은 기사가 언급한 키워드 TOP n -> [(키워드, 기사 수)]"""
    since = (today - timedelta(days=days - 1)).isoformat()
    cnt = {}
    for d, titles in history.items():
        if d >= since:
            for t in titles:
                for label in trend_labels(t):
                    cnt[label] = cnt.get(label, 0) + 1
    return sorted(cnt.items(), key=lambda kv: (-kv[1], kv[0]))[:n]


def update_keyword_history(data):
    """오늘 게재 기사 제목을 이력에 합치고(같은 날 재실행 시 합집합) 최근 30일 빈출 키워드 TOP 5를 반환.
    청원은 며칠씩 반복 노출돼 빈도를 부풀리므로, 유튜브와 함께 집계에서 제외한다."""
    today = datetime.now().date()
    try:
        with open(KEYWORD_HISTORY_FILE, "r", encoding="utf-8") as f:
            history = json.load(f)
    except Exception:
        history = {}
    titles = [it["title"] for cid, items in data.items()
              if cid not in ("youtube", "assembly_petition") for it in items]
    key = today.isoformat()
    history[key] = sorted(set(history.get(key, [])) | set(titles))
    keep_since = (today - timedelta(days=KEYWORD_HISTORY_DAYS)).isoformat()
    history = {d: t for d, t in history.items() if d >= keep_since}
    if not DRY_RUN:
        try:
            os.makedirs(os.path.dirname(KEYWORD_HISTORY_FILE), exist_ok=True)
            with open(KEYWORD_HISTORY_FILE, "w", encoding="utf-8") as f:
                json.dump(history, f, ensure_ascii=False, indent=1, sort_keys=True)
        except Exception as e:
            print(f"[경고] 키워드 이력 저장 실패(브리핑은 계속 진행): {e}")
    return top_keywords(history, today)


def ran_earlier_today():
    """recent_published_urls.json에 오늘 날짜 기록이 있으면 오늘 이미 실행된 것"""
    try:
        with open(RECENT_URLS_FILE, "r", encoding="utf-8") as f:
            today = datetime.now().strftime("%Y-%m-%d")
            return any(isinstance(v, dict) and v.get("date") == today for v in json.load(f).values())
    except Exception:
        return False
