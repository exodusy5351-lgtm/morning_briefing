"""구글 뉴스 말고 따로 모으는 출처: 유튜브 인기 영상, 금감원 보도자료·소비자경보, 국회 국민동의청원."""
import json
import re
import ssl
import urllib.parse
import urllib.request
from datetime import datetime
from html import unescape as _html_unescape

import briefing_focus as bf
from briefing_config import CATEGORIES, HEADERS, TOPIC_GENERIC, TOPIC_HISTORY


def is_within_14_days(published_text):
    if not published_text:
        return False
    text = published_text.strip().lower()
    recent_kws = ["방금", "실시간", "초 전", "분 전", "시간 전", "live", "now", "second", "seconds", "minute", "minutes", "hour", "hours"]
    if any(kw in text for kw in recent_kws):
        return True
    match = re.search(r'(\d+)\s*(일\s*전|주\s*전|주일\s*전|day|days|week|weeks)', text)
    if not match:
        return False
    val = int(match.group(1))
    unit = match.group(2)
    if "일" in unit or "day" in unit:
        return val <= 30
    elif "주" in unit or "week" in unit:
        return val <= 4
    return False


def parse_view_count(view_text):
    if not view_text:
        return 0
    text = view_text.replace(",", "").strip()
    if "없음" in text or "no views" in text.lower():
        return 0
    match = re.search(r'([\d\.]+)\s*(만|천|k|m|회|views)?', text, re.IGNORECASE)
    if not match:
        return 0
    val_str = match.group(1)
    unit = match.group(2)
    try:
        val = float(val_str)
    except ValueError:
        return 0
    if not unit:
        return int(val)
    unit = unit.lower()
    if unit == '만':
        return int(val * 10000)
    elif unit in ['천', 'k']:
        return int(val * 1000)
    elif unit == 'm':
        return int(val * 1000000)
    else:
        return int(val)


def fetch_youtube_trends(limit=10, recent_published_urls=None):
    recent_published_urls = recent_published_urls or set()
    queries = [
        "비통치 비특치 암통원치료비",
        "비급여통원치료비 암",
        "비급여특수치료비",
        "수술비 보험 추천",
        "비특치 비통치 보험",
        "무사고 연장 보험",
        "간편심사 3N5 보험",
        "보험 리모델링 필수",
        "암 진료비 지원",
        "비급여 수술비",
        "유병자 암보험",
        "보험 리모델링"
    ]
    all_videos = []
    seen_ids = set()
    context = ssl._create_unverified_context()
    exclude_channels = ["뉴스", "속보", "KBS", "MBC", "SBS", "YTN", "연합뉴스", "뉴스1", "뉴시스", "JTBC", "채널A", "MBN", "국회", "정부", "시사", "TV조선"]
    exclude_titles = ["인사", "동정", "임명", "인사발령", "속보", "보도", "토론회"]
    insurance_kws = ["보험", "실비", "실손", "수술비", "암", "보상", "보험금", "치료비", "간편심사", "유병자", "청구", "설계사", "종수술비", "mdrt"]

    # 전화번호/상담시간 안내성 광고 영상 차단용 정규식·키워드
    phone_re = re.compile(r'(01[016789][-.\s]?\d{3,4}[-.\s]?\d{4})|(\d{2,4}-\d{3,4}-\d{4})')
    time_ad_kws = ["상담시간", "상담 시간", "상담전화", "상담 전화", "문의전화", "문의 전화", "무료상담", "콜센터", "고객센터", "카톡상담", "전화상담", "평일 09"]

    for q in queries:
        try:
            encoded_query = urllib.parse.quote(q)
            url = f"https://www.youtube.com/results?search_query={encoded_query}&hl=ko&gl=KR"
            req = urllib.request.Request(url, headers={
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)",
                "Accept-Language": "ko-KR,ko;q=0.9",
                "Cookie": "PREF=hl=ko&gl=KR"
            })
            with urllib.request.urlopen(req, timeout=8, context=context) as response:
                html = response.read().decode('utf-8')
                match = re.search(r'var ytInitialData = ({.*?});</script>', html)
                if not match:
                    continue
                data = json.loads(match.group(1))
                contents = data.get("contents", {}).get("twoColumnSearchResultsRenderer", {}).get("primaryContents", {}).get("sectionListRenderer", {}).get("contents", [])
                
                for section in contents:
                    items = section.get("itemSectionRenderer", {}).get("contents", [])
                    for item in items:
                        v = item.get("videoRenderer")
                        if not v:
                            continue
                        video_id = v.get("videoId")
                        if not video_id or video_id in seen_ids:
                            continue
                        if f"https://www.youtube.com/watch?v={video_id}" in recent_published_urls:
                            continue
                        title = "".join([r.get("text", "") for r in v.get("title", {}).get("runs", [])])
                        if bf.find_repeat(title, TOPIC_HISTORY, TOPIC_GENERIC):
                            continue  # 최근 14일 안에 다룬 이야기의 영상
                        channel_name = "".join([r.get("text", "") for r in v.get("ownerText", {}).get("runs", [])])
                        published_text = v.get("publishedTimeText", {}).get("simpleText", "")
                        view_count_text = v.get("viewCountText", {}).get("simpleText", "")
                        desc_runs = v.get("detailedMetadataSnippets", [{}])[0].get("snippetText", {}).get("runs", [])
                        description = "".join([r.get("text", "") for r in desc_runs])
                        
                        channel_lower = channel_name.lower()
                        title_lower = title.lower()
                        if any(ec in channel_lower for ec in exclude_channels) or any(et in title_lower for et in exclude_titles):
                            continue
                        if not any(kw in title_lower or kw in channel_lower for kw in insurance_kws):
                            continue
                        # 한글 유효성 안전 필터: 제목+설명에 한글 완성형 음절이 5자 미만인 영문 위주 콘텐츠 배제
                        if len(re.findall(r'[가-힣]', title + description)) < 5:
                            continue
                        combined_text = f"{title} {description}"
                        if phone_re.search(combined_text) or any(kw in combined_text for kw in time_ad_kws):
                            continue
                        if not is_within_14_days(published_text):
                            continue
                        views = parse_view_count(view_count_text)
                        if views < 1000:
                            continue
                        seen_ids.add(video_id)
                        all_videos.append({
                            "title": title.strip(),
                            "link": f"https://www.youtube.com/watch?v={video_id}",
                            "pub_date_str": published_text.strip(),
                            "views": views,
                            "view_count_str": f"조회수 {views:,}회",
                            "source": channel_name.strip(),
                            "description": description.strip(),
                            "category_id": "youtube",
                            "category_label": "유튜브 핫이슈",
                            "badge_color": "#EF4444",
                            "badge_bg": "rgba(239, 68, 68, 0.1)"
                        })
        except Exception:
            pass
    all_videos.sort(key=lambda x: x["views"], reverse=True)
    return all_videos


# =========================================================================
# 금감원 공식 보도자료 / 소비자경보 직접 수집 (뉴스 검색에 잡히기 전에 가장 빠르고 공신력 높음)
# =========================================================================
FSS_BOARDS = [("보도자료", "B0000188", "200218"), ("소비자경보", "B0000175", "200204")]


FSS_KEEP = ["보험", "실손", "간병", "비급여", "백내장", "도수치료", "치매", "요양", "손해사정"]


# 보험 단어가 있어도 설계사 영업과 무관한 공지성 글(합격자 발표, 보험사 결산 등)은 제외
FSS_DROP = ["합격", "채용", "임명", "인사발령", "나눔", "봉사", "후원", "협약", "MOU", "결산", "영업실적",
            "경영실적", "지급여력", "건전성", "당기순이익", "계리사"]


FSS_MAX_AGE_DAYS = 2  # 오늘 포함 3일치: 주말·연휴 직후 브리핑에도 직전 발표분이 남도록


def parse_fss_board(page_html):
    """금감원 게시판 목록 HTML -> [(글번호, 제목, 담당부서, 등록일)]"""
    rows = re.findall(r'<td class="title"><a href="[^"]*nttId=(\d+)[^"]*">(.*?)</a></td>\s*<td>(.*?)</td>\s*<td>\s*(\d{4}-\d{2}-\d{2})\s*</td>', page_html, re.S)
    # 목록 제목은 부제 앞에서 잘려 끝에 여는 괄호(「)만 남는 경우가 있어 제거
    return [(n, re.sub(r'[「『]\s*$', '', _html_unescape(re.sub(r'<[^>]+>', '', t))).strip(), d.strip(), dt) for n, t, d, dt in rows]


def fss_relevant(title):
    return any(k in title for k in FSS_KEEP) and not any(k in title for k in FSS_DROP)


def fss_hook(title, board):
    """금감원 공식 자료용 현장 화법 (주제어별 고정 문장: 공식 발표라 Gemini 쿼터를 쓰지 않음)"""
    if board == "소비자경보":
        return "금감원이 소비자경보를 발령했습니다. 고객님께 같은 피해가 생기지 않도록 사례와 예방 요령을 먼저 안내해 주세요."
    if any(k in title for k in ["영업", "설계사", "불완전판매", "승환", "유의사항", "민원"]):
        return "금감원이 보험 가입·영업 시 유의사항을 안내했습니다. 상담·청약 절차에 문제가 없는지 스스로 점검하고, 고객님께도 확인 요령을 알려 드려 신뢰를 높이세요."
    if "보험사기" in title:
        return "보험사기 관련 공식 발표입니다. 무심코 하는 과장·허위 청구도 문제가 될 수 있음을 고객님께 미리 안내해 주세요."
    if any(k in title for k in ["실손", "백내장", "도수치료", "비급여", "보험금", "지급", "심사", "보상"]):
        return "보험금 지급·심사 기준과 관련된 금감원 공식 발표입니다. 고객님의 기존 실손·보장에 어떻게 적용되는지 점검해 안내해 보세요."
    if any(k in title for k in ["간병", "치매", "요양"]):
        return "간병·요양 관련 금감원 공식 발표입니다. 고객님의 간병인 지원·간병비 보장에 공백이 없는지 함께 확인해 보세요."
    return "금감원의 보험 관련 공식 발표입니다. 고객 상담에 영향이 있는지 확인하고, 바뀐 점과 유의할 점을 미리 안내해 주세요."


# 금감원 공식 자료와 같은 사건을 다룬 뉴스 기사 판별용 (이미 게재한 공식 자료도 포함해 다음 날 재등장 방지)
FSS_TITLES = []


FSS_GENERIC = {"보험", "가입", "소비자", "유의사항", "금감원", "금융감독원", "안내", "발표", "개최", "강화", "점검",
               "경고", "주의", "확대", "개선", "추진", "실시", "보험사", "금융", "관련", "설명", "사례", "조치", "요령",
               "예방", "피해", "보험금", "보험료"}


_PARTICLES = ("에서", "으로", "에게", "까지", "부터", "에도", "에는")


def _fss_tokens(title):
    """공식 자료 제목의 고유 단어 (일반어 제외, 조사 제거)"""
    toks = []
    for w in re.findall(r'[가-힣A-Za-z0-9]{2,}', title):
        for p in _PARTICLES:
            if w.endswith(p) and len(w) - len(p) >= 2:
                w = w[:-len(p)]
                break
        if w not in FSS_GENERIC and w not in toks:
            toks.append(w)
    return toks


def fss_overlap(title):
    """뉴스 제목이 게재 대상 금감원 공식 자료와 같은 사건이면 True (고유 단어 2개 이상 일치)"""
    for ft in FSS_TITLES:
        toks = _fss_tokens(ft)
        if len(toks) >= 2 and sum(1 for t in toks if t in title) >= 2:
            return True
    return False


def fetch_fss_official(recent_urls=(), limit=3):
    """금감원 보도자료·소비자경보 게시판에서 최근 보험 관련 공식 발표를 직접 수집 (최신순 최대 limit건)"""
    today = datetime.now().date()
    info = CATEGORIES["fss_official"]
    FSS_TITLES.clear()
    found = []
    for board, bbs_id, menu_no in FSS_BOARDS:
        try:
            req = urllib.request.Request(f"https://www.fss.or.kr/fss/bbs/{bbs_id}/list.do?menuNo={menu_no}", headers=HEADERS)
            with urllib.request.urlopen(req, timeout=10) as r:
                page = r.read().decode("utf-8", errors="replace")
        except Exception as e:
            print(f"[경고] 금감원 {board} 게시판 수집 실패: {e}")
            continue
        for ntt, title, dept, date_str in parse_fss_board(page):
            link = f"https://www.fss.or.kr/fss/bbs/{bbs_id}/view.do?nttId={ntt}&menuNo={menu_no}"
            dt = datetime.strptime(date_str, "%Y-%m-%d")
            if (today - dt.date()).days > FSS_MAX_AGE_DAYS or not fss_relevant(title):
                continue
            FSS_TITLES.append(title)  # 이미 게재한 공식 자료도 뉴스 중복 판별 기준에 포함
            if link in recent_urls:
                continue
            if bf.find_repeat(title, TOPIC_HISTORY, TOPIC_GENERIC):
                print(f"      [주제반복] 금감원 공식 자료도 최근 다룬 이야기라 제외: {title}")
                continue
            found.append({
                "title": title, "link": link, "source": f"금융감독원 {board}",
                "pub_date_str": f"{date_str} · {dept}", "datetime": dt,
                "category_id": "fss_official", "category_label": info["label"],
                "badge_color": info["badge_color"], "badge_bg": info["badge_bg"],
                "insight": fss_hook(title, board),
            })
    found.sort(key=lambda x: x["datetime"], reverse=True)
    print(f"[정보] 금감원 공식 자료 {len(found[:limit])}건 수집")
    return found[:limit]


def fetch_assembly_petitions():
    # 국회청원 수집 함수
    # 동의 수로 거르지 않고 보험·의료·간병 관련성으로 고른다 (기준: data/quality_rules.json "petition").
    # 예전엔 '중증질환 + 급여화' 단어가 둘 다 있어야 했고 보건의료 분야만 봐서,
    # 5만 명 넘긴 '보험설계사 권익보호' 청원 같은 RC 직결 청원이 빠졌다.
    print("[정보] '국회청원' 보험·의료·간병 관련 청원 수집 시작...")
    api_url = "https://petitions.assembly.go.kr/api/petits?sttusCode=AGRE_PROGRS,CMIT_FRWRD,PETIT_FORMATN&proceedAt=proceed&pageUnit=100&recordCountPerPage=100"
    petitions = []
    try:
        req = urllib.request.Request(api_url, headers={'User-Agent': 'Mozilla/5.0'})
        res = urllib.request.urlopen(req, timeout=10).read().decode('utf-8')
        items = json.loads(res)
        selected = bf.select_petitions(items, datetime.now().strftime('%Y-%m-%d'))
        print(f"[정보] 청원 {len(items)}건 중 보험·의료·간병 관련 {len(selected)}건 선정")

        for item, score, groups, is_50k in selected:
            st_code = item.get('sttusCode', '')
            agre_co = int(item.get('agreCo') or 0)
            title = ("[5만달성] " if is_50k else "") + item.get('petitSj', '')
            path = 'onGoingAll' if st_code == 'AGRE_PROGRS' else ('cmtReferred' if st_code == 'CMIT_FRWRD' else 'registered')
            link = f"https://petitions.assembly.go.kr/proceed/{path}/{item.get('petitId', '')}"
            source_label = "국민동의청원 원문 (5만명 달성 회부)" if is_50k else "국민동의청원 원문 (동의 진행 중)"
            end_de = (item.get('agreEndDe') or '')[:10]
            obj_text = item.get('petitObjet', '') or item.get('petitCn', '') or ''
            tag = "5만 달성" if is_50k else (groups[0] if groups else "보건의료")
            print(f"      [청원] {title[:40]} (동의 {agre_co:,}명, 관련 {'/'.join(groups)} {score}점)")
            petitions.append({
                "title": title,
                "link": link,
                "pub_date_str": f"동의 {agre_co:,}명 · 마감 {end_de}" if end_de else f"동의 {agre_co:,}명",
                "source": source_label,
                "category_id": "assembly_petition",
                "category_label": "국회청원",
                "badge_color": "#EC4899",
                "badge_bg": "rgba(236, 72, 153, 0.1)",
                "disease_tag": f"국회청원 ({tag})",
                "situation": obj_text[:120] + ("..." if len(obj_text) > 120 else ""),
                "agree_count": agre_co,
            })

    except Exception as e:
        print(f"[오류] petitions.assembly.go.kr API 수집 실패: {e}")

    if not petitions:
        print("[정보] 이번 기간 보험·의료·간병 관련 국회청원 없음.")

    return petitions
