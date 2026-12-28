"""verify 스킬: 카드뉴스 문구용 구글 AI 대신 쓰는 시험용 답. 숫자 없는 문장만 넣어 숫자 검증을 그대로 통과시킨다.
프롬프트에 실린 기사 번호를 읽어 그 기사들로 카드를 만든다(내용은 시험 문장)."""
import json
import re


def card_llm(prompt):
    ids = sorted({int(x) for x in re.findall(r'"id"\s*:\s*(\d+)', prompt)} | {int(x) for x in re.findall(r"\[기사 (\d+)\]", prompt)})
    ids = [i for i in ids if 0 < i < 50][:4] or [1, 2, 3, 4]
    return json.dumps({
        "cover": {"title1": "오늘의 보험", "title2": "뉴스 정리", "sub": "시험 카드",
                  "headlines": [{"id": i, "tag": "뉴스", "text": "시험 헤드라인입니다"} for i in ids[:3]]},
        "cards": [{"id": i, "tag": "뉴스", "title1": "시험 카드 제목", "title2": "두 번째 줄", "sub": "시험 부제",
                   "insight": ["시험용 시사점 문장입니다."], "stats": [],
                   "points": [{"head": "요점 하나", "body": "시험용 첫째 요점 문장입니다."}, {"head": "요점 둘", "body": "시험용 둘째 요점 문장입니다."}, {"head": "요점 셋", "body": "시험용 셋째 요점 문장입니다."}]} for i in ids],
    }, ensure_ascii=False)


card_llm.last_error = ""
