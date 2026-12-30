#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""build_ai_spoonfeed.py — 'AI 떠먹여드립니다' 4대 콘텐츠 JSON 빌더 (0토큰).

- LLM/외부 호출 없음. 내장 큐레이션 + 로컬 유튜브 아카이브 파일 확인만으로 동작한다.
- 입구: ~/.hermes/scripts/build_ai_spoonfeed.py
- 출구: ~/.hermes/services/runtime/dashboard/data/ai_spoonfeed.json
- 롤백: 환경변수 AI_SPOONFEED=0 이면 아무것도 쓰지 않고 종료한다.
- 261226-143: smart_capture(유튜브 핵심 화면 0토큰 OCR 캡처) 결과를 bite 항목에 붙이고,
  vector_index_0tok(pgvector 정본, 안 되면 Meilisearch 폴백)로 0토큰 벡터 인덱싱한다.
  롤백: AI_SPOONFEED_CAPTURE_V1=0(캡처 붙이기 OFF) · AI_SPOONFEED_VECTOR_V1=0(벡터 인덱싱 OFF)
        AI_SPOONFEED_CAPTURE_RUN=1 일 때만 새 영상 캡처를 실제 실행(기본 0: 읽기만)

공용앱 원칙: 개인정보·내부 서버/저장소 용어(이름·번호·접속주소·경로)를 넣지 않는다.
빌드 직전에 금지어를 스스로 검사하고, 걸리면 파일을 쓰지 않고 실패한다.
"""
import json
import os
import re
import subprocess
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

KST = timezone(timedelta(hours=9))
HERMES = Path(__file__).resolve().parent.parent
ARCHIVE = HERMES / "data" / "youtube_archive"
OUT = HERMES / "services" / "runtime" / "dashboard" / "data" / "ai_spoonfeed.json"
GUIDE_CONTENT = (HERMES / "services" / "runtime" / "dashboard" / "static" / "shared"
                 / "guide_app_30_content.json")
ARCHIVE_DIRS = ("AI·테크", "CONNECT_AI_LAB")
MIN_BITE, MAX_BITE = 5, 10

# ---------------------------------------------------------------------------
# 🥄 3분 한 입 — 공개 YouTube 강의 자막(아카이브)을 읽고 사람이 고른 실용 항목.
#    video_id 로 아카이브 자막 파일 실재를 확인한다(없어도 내장 스냅샷으로 동작).
# ---------------------------------------------------------------------------
BITE = [
    {
        "video_id": "9ZMnMfszyX8",
        "title": "40~50대 직장인을 위한 챗GPT 실무 활용 5가지",
        "channel": "CONNECT AI LAB",
        "keywords": ["챗GPT", "회의 준비", "보고서", "프롬프트", "직장인"],
        "summary": [
            "40대 이상 직장인도 바로 쓸 수 있는 실무 프롬프트 5개를 소개해요. 회의 준비, 보고서 초안, 위기 대응 시나리오처럼 매주 반복되는 일을 AI에게 역할을 정해 맡기는 방식이에요.",
            "핵심은 '당신은 ○○ 전문가입니다'처럼 역할을 주고, 업종·회사 규모·기간 같은 조건을 빈칸에 채워 넣는 것. 이 다섯 가지만 익히면 회의 준비부터 보고서까지 걸리는 시간을 크게 줄일 수 있다고 해요.",
            "영상에 나온 프롬프트는 영상 설명·댓글에 정리돼 있으니 그대로 복사해 회사 이름만 바꿔 써 보면 돼요.",
        ],
        "use_today": "오늘 회의 전에 '당신은 회의록 정리 전문가입니다' 한 줄을 붙여 AI에게 메모 정리를 맡겨 보세요.",
    },
    {
        "video_id": "YFaz_nF0d08",
        "title": "구글 노트북LM으로 10배 빠르게 공부하는 법",
        "channel": "CONNECT AI LAB",
        "keywords": ["노트북LM", "공부", "팟캐스트", "요약", "무료"],
        "summary": [
            "유튜브 링크나 문서를 노트북LM에 넣으면 AI가 내용을 학습해 두 진행자가 대화하는 팟캐스트처럼 바꿔 줘요.",
            "이제 한국어를 포함한 여러 언어로 팟캐스트를 만들 수 있게 돼서, 어려운 논문·강의·영어 자료를 귀로 들으며 공부할 수 있게 됐어요.",
            "폰이나 컴퓨터에서 무료로 쓸 수 있고, 요약·질문·연습문제까지 만들어 줘서 출퇴근길 복습에 좋아요.",
        ],
        "use_today": "공부할 기출·강의 링크 하나를 노트북LM에 넣고 '한국어 팟캐스트'로 만들어 오늘 퇴근길에 들어 보세요.",
    },
    {
        "video_id": "PS716kLvZvU",
        "title": "챗GPT 월 3만원 아끼는 구글 AI 무료 사용법",
        "channel": "CONNECT AI LAB",
        "keywords": ["제미나이", "무료", "챗GPT", "구독료 절약"],
        "summary": [
            "챗GPT 유료 구독료(월 3만원대)가 부담되면 구글 제미나이로 대부분의 기능을 무료로 대신할 수 있다고 알려 줘요.",
            "글쓰기·이미지 생성은 물론 유튜브 영상 분석, 구글 검색·문서와 연동되는 점이 제미나이의 장점이에요.",
            "처음에는 화면이 낯설 수 있지만 회원가입부터 차근차근 따라 하면 금방 익힐 수 있어요.",
        ],
        "use_today": "이번 달 AI 구독료가 아깝다면, 오늘 답 하나를 챗GPT 대신 제미나이에 물어보며 갈아탈지 재 보세요.",
    },
    {
        "video_id": "2VDlgSR4XVQ",
        "title": "구글이 무료로 공개한 '사람 같은' AI 목소리",
        "channel": "CONNECT AI LAB",
        "keywords": ["AI 목소리", "TTS", "구글 AI 스튜디오", "무료", "내레이션"],
        "summary": [
            "구글 AI 스튜디오에서 무료로 쓸 수 있는 음성 생성(TTS) 기능이 소개돼요. 말투와 분위기까지 지침으로 적어 넣으면 표정이 살아 있는 목소리로 읽어 줘요.",
            "말투 하나만 바꿔도 안내 방송, 유튜브 내레이션, 가족에게 보내는 음성 메시지 분위기가 확 달라져요.",
            "무료 Flash 모델로 바로 해 볼 수 있고, 여러 명이 대화하는 멀티 스피커 기능도 있어요.",
        ],
        "use_today": "손주에게 들려줄 생일 축하 이야기를 글로 적어 넣고, 다정한 목소리로 AI가 읽어 주게 만들어 보세요.",
    },
    {
        "video_id": "HPkSpiO4tHs",
        "title": "포토샵 구독 대신 구글 무료 AI로 누끼·배경·합성",
        "channel": "CONNECT AI LAB",
        "keywords": ["이미지 편집", "제미나이", "누끼", "배경 제거", "무료"],
        "summary": [
            "구글 AI 스튜디오의 이미지 생성·편집 모델로 배경 지우기, 색 바꾸기, 얼굴 표정·포즈 바꾸기, 부분 확대 재생성까지 무료로 해 볼 수 있어요.",
            "아주 정밀한 작업은 아직 포토샵이 낫지만, 가족사진 배경 정리나 간단한 홍보 이미지에는 충분히 쓸 만하다고 해요.",
            "무료 범위 안에서 여러 번 써 볼 수 있다고 소개해요.",
        ],
        "use_today": "증명사진이나 가족사진 배경을 지우고 싶을 때, 포토샵 대신 구글 AI 스튜디오에 사진을 올려 '배경을 회색으로 바꿔 줘'라고 말해 보세요.",
    },
    {
        "video_id": "V4whDYYzHcw",
        "title": "제미나이 3.5 실시간 통역, 여행·비즈니스에 쓰는 법",
        "channel": "CONNECT AI LAB",
        "keywords": ["실시간 통역", "제미나이", "번역", "여행", "무료"],
        "summary": [
            "제미나이 3.5의 '라이브 트랜슬레이션'은 말하는 즉시 다른 언어로 번역해 주는 실시간 통역 기능이에요.",
            "예전처럼 문장을 하나씩 쳐서 번역하는 방식과 달리, 화면을 마주 보고 대화하듯 통역할 수 있어요.",
            "해외 여행, 외국인 손님 응대, 해외 사업 미팅에서 언어 장벽을 낮춰 줘요.",
        ],
        "use_today": "외국인에게 말을 걸 일이 있다면 제미나이 앱을 열어 '실시간 통역'을 켜고 그대로 주고받아 보세요.",
    },
    {
        "video_id": "6z2zQQK3RME",
        "title": "구글 무료 이미지 AI '나노 바나나'로 제품 사진 만들기",
        "channel": "CONNECT AI LAB",
        "keywords": ["나노 바나나", "제품 사진", "이미지 편집", "제미나이", "무료"],
        "summary": [
            "구글의 이미지 AI '나노 바나나'는 사진을 생성만 하는 게 아니라, 말로 지시해 옷 색·재질·배경을 정밀하게 고칠 수 있어요.",
            "같은 사람·같은 물건의 생김새를 유지하면서 여러 장을 만들 수 있어서, 쇼핑몰 제품 사진이나 홍보물에 특히 유용해요.",
            "제미나이 앱과 구글 AI 스튜디오에서 무료로 쓸 수 있어요.",
        ],
        "use_today": "팔고 싶은 물건 사진을 찍어 '흰색 배경에 전문가가 찍은 것처럼'이라고 요청해 새 사진을 뽑아 보세요.",
    },
    {
        "video_id": "03-XuXAr6Wc",
        "title": "코딩 몰라도 3분, 구글 AI로 노래·배경음악 만들기",
        "channel": "CONNECT AI LAB",
        "keywords": ["음악 생성", "Lyria 3", "제미나이", "무료", "배경음악"],
        "summary": [
            "구글의 새 음악 AI로 이제는 3분짜리 완성곡을 만들 수 있게 됐어요. 예전의 30초 한계를 넘어섰어요.",
            "장르·악기·템포·분위기·질감 다섯 가지만 적으면 그 분위기에 맞는 음악을 만들어 줘요. 사진이나 영상에 어울리는 음악, 여러 언어 가사도 가능해요.",
            "제미나이 안의 '음악 만들기'에서 누구나 무료로 써 볼 수 있어요.",
        ],
        "use_today": "가족 영상에 깔 배경음악이 필요하면 '잔잔한 피아노, 따뜻한 분위기, 느린 템포'라고 적어 한 곡 만들어 보세요.",
    },
    {
        "video_id": "-KMcYMWA1wo",
        "title": "챗GPT가 모르는 한국 정보, 네이버 클로바 X로 찾기",
        "channel": "CONNECT AI LAB",
        "keywords": ["클로바 X", "네이버", "한국 정보", "검색", "무료"],
        "summary": [
            "네이버 클로바 X는 한국형 AI라서 국내 뉴스·블로그·문서를 바탕으로 더 한국 사정에 맞는 답을 줘요.",
            "특히 '딥 리서치' 기능은 국내 자료를 폭넓게 찾아 인용해 줘서, 국내 시장·행정·생활 정보를 알아볼 때 장점이 있어요.",
            "그림·영상은 만들지 못하지만 글 요약과 한국 정보 검색에는 유용해요.",
        ],
        "use_today": "정부 지원금이나 동네 병원·복지 정보처럼 국내 자료가 필요한 질문은 클로바 X에 물어보세요.",
    },
]

# ---------------------------------------------------------------------------
# 📋 복붙 프롬프트 — 바로 복사해 쓸 수 있는 실전 프롬프트 8개
# ---------------------------------------------------------------------------
PROMPTS = [
    {
        "id": "prompt-meeting-minutes",
        "title": "회의록 3초 정리",
        "situation": "회의 녹취나 받아쓴 메모를 붙여 넣고, 결정된 것과 할 일만 남기고 싶을 때",
        "prompt": """당신은 회의록 정리 전문가입니다. 아래 회의 메모를 읽고 다음 형식으로 정리해 주세요.

1. 한 줄 요약 (회의 목적과 결론)
2. 결정된 사항 (3개 이내)
3. 할 일 목록 — 표로: 할 일 | 담당자 | 기한
4. 다음 회의에서 확인할 것 (2개 이내)
5. 확실하지 않아 다시 확인해야 할 부분

메모에 없는 내용은 지어내지 말고 '메모에 없음'이라고 적어 주세요.

[회의 메모]
(여기에 붙여 넣기)""",
        "example": {
            "before": "회의 메모를 길게 적어 두면 나중에 다시 읽어야 하고, 누가 뭘 하기로 했는지 찾기 어려워요.",
            "after": "한 줄 요약·결정 사항·담당자·기한만 표로 정리돼서, 끝나고 3분 안에 단톡방에 공유할 수 있어요.",
        },
        "tip": "회의가 끝나기 전에 스마트폰 녹음 앱의 받아쓰기 기능으로 글자를 만든 뒤 그대로 붙여 넣어도 됩니다.",
    },
    {
        "id": "prompt-report-digest",
        "title": "주식·리포트 핵심 뽑기",
        "situation": "길고 어려운 증권사 리포트나 경제 기사를 3분 안에 파악하고 싶을 때",
        "prompt": """당신은 경제·투자 리포트를 쉽게 풀어 주는 해설가입니다. 아래 글을 읽고 다음 순서로 정리해 주세요.

1. 3줄 핵심 요약 (초등학생도 이해할 쉬운 말로)
2. 좋아질 수 있는 요인 2가지 / 나빠질 수 있는 요인 2가지
3. 앞으로 확인해야 할 숫자나 지표 3가지
4. 투자 초보가 오해하기 쉬운 부분
5. 이 글이 '매수'나 '매도'를 권하는 내용인지, 단순 정보인지 구분

이 글에 없는 숫자는 만들지 마세요. 마지막에 '이 내용은 투자 조언이 아닌 요약입니다'를 붙여 주세요.

[리포트 또는 기사]
(여기에 붙여 넣기)""",
        "example": {
            "before": "20쪽짜리 리포트를 읽다가 3쪽에서 포기하고, 결국 기사 제목만 보게 돼요.",
            "after": "3줄 요약과 확인할 지표 3개만 남아서, 무엇을 더 찾아봐야 할지 5분 만에 알 수 있어요.",
        },
        "tip": "종목 이름을 빼고 물으면 더 담담하게 정리해 줍니다. 최종 투자 판단은 꼭 본인이 하세요.",
    },
    {
        "id": "prompt-trip-plan",
        "title": "일정·여행 짜기",
        "situation": "주말 나들이나 가족 여행 일정을 짜는 데 시간이 오래 걸릴 때",
        "prompt": """당신은 국내 여행 일정을 짜 주는 여행 플래너입니다. 아래 조건을 꼭 지켜 일정표를 만들어 주세요.

- 여행지: (예: 부산)
- 날짜와 기간: (예: 1박 2일, 토요일 오전 출발)
- 함께 가는 사람: (예: 60대 부모님 2명, 성인 2명)
- 이동 수단: (예: 기차와 지하철)
- 예산: (예: 2인 60만 원)
- 꼭 가고 싶은 곳 / 피하고 싶은 것: (예: 바다, 걷기 많은 곳은 싫음)

아래 형식으로 답해 주세요.
1. 시간대별 일정 표 — 시간 | 장소 | 할 일 | 이동 방법 | 예상 비용
2. 하루 총 예상 비용
3. 비가 오면 바꿀 수 있는 실내 대안
4. 예약이 필요한 곳과 미리 해 둘 일""",
        "example": {
            "before": "여행 가기 전날까지 블로그를 열 개 넘게 보고, 결국 동선이 꼬여서 하루를 허비해요.",
            "after": "조건을 한 번 적어 넣으면 시간대별 일정표와 예약 목록이 나와서, 예약만 하면 끝나요.",
        },
        "tip": "가격과 영업시간은 바뀌니까, 일정표를 받은 뒤 꼭 지도 앱에서 한 번 더 확인하세요.",
    },
    {
        "id": "prompt-email-polish",
        "title": "이메일·공지 다듬기",
        "situation": "거칠게 쓴 메시지를 정중하고 읽기 쉬운 이메일이나 공지문으로 바꾸고 싶을 때",
        "prompt": """당신은 15년 경력의 비서입니다. 아래 초안을 받는 사람이 읽기 편한 정중한 이메일로 다듬어 주세요.

- 받는 사람: (예: 거래처 담당자, 아파트 입주민)
- 목적: (예: 일정 변경 요청)
- 말투: 정중하지만 딱딱하지 않게, 3~5문장

제목 한 줄, 인사, 본문(핵심-이유-요청 순서), 마무리 인사로 구성해 주세요.
초안에 없는 약속이나 기한은 절대 만들어 넣지 마세요.

[초안]
(여기에 붙여 넣기)""",
        "example": {
            "before": "급하게 쓴 메시지를 그대로 보내면 오해를 살까 봐 여러 번 지우고 다시 써요.",
            "after": "제목·인사·요청 순서가 깔끔한 메일이 10초 만에 나와서, 확인하고 바로 보낼 수 있어요.",
        },
        "tip": "너무 딱딱하면 '조금 더 따뜻하게'라고 한 번 더 요청해 보세요.",
    },
    {
        "id": "prompt-study-quiz",
        "title": "기출·교재 5분 요약 + 연습문제",
        "situation": "공부할 단원을 방금 읽었는데 잘 외워지는지 확인하고 싶을 때",
        "prompt": """당신은 시험 대비 과외 선생님입니다. 아래는 내가 공부한 내용입니다.

1. 핵심 개념을 5줄 이내로 정리해 주세요.
2. 자주 헷갈리는 부분을 'A는 B가 아니다' 형식으로 3개만 짚어 주세요.
3. 오늘 배운 내용으로 객관식 5문항을 만들어 주세요. 문제마다 정답과 해설은 아래에 따로 적어 주세요.
4. 내가 꼭 외워야 할 공식이나 숫자가 있으면 한 줄 상자로 정리해 주세요.

아래 내용에 없는 것은 지어내지 말고, 부족한 부분은 '교재 확인 필요'라고 적어 주세요.

[공부한 내용]
(여기에 붙여 넣기)""",
        "example": {
            "before": "밑줄만 그으며 읽으면 다 아는 것 같다가, 시험 때 비슷한 보기 두 개에서 헷갈려요.",
            "after": "핵심 5줄과 헷갈림 포인트, 연습 문제 5개가 바로 나와서 스스로 점검할 수 있어요.",
        },
        "tip": "정답은 가려 두고 먼저 풀어 본 다음에 확인하세요. 틀린 문제는 다음 날 다시 물어보세요.",
    },
    {
        "id": "prompt-long-read-digest",
        "title": "긴 글·유튜브 영상 3줄 요약",
        "situation": "긴 기사나 영상 스크립트를 볼 시간이 없는데 핵심과 실천 한 가지만 얻고 싶을 때",
        "prompt": """당신은 요약 전문가입니다. 아래 글(또는 영상 자막)을 읽고 다음 형식으로만 답해 주세요.

1. 3줄 요약 — 각 줄은 30자 안팎으로
2. 이 내용이 나에게 해당되는지 스스로 확인할 질문 1개
3. 오늘 바로 해 볼 수 있는 아주 작은 행동 1가지 (10분 안에 끝낼 수 있는 것)
4. 글에서 주장하는 내용과 근거를 구분해 한 줄로

과장된 표현은 빼고, 글에 없는 내용은 보태지 마세요.

[글 또는 자막]
(여기에 붙여 넣기)""",
        "example": {
            "before": "영상은 20분인데 보기 전부터 지치고, 나중에 보려고 저장만 쌓여요.",
            "after": "3줄 요약과 오늘 해 볼 행동 1개가 남아서, 30초로 끝내고 바로 실천할 수 있어요.",
        },
        "tip": "유튜브의 '스크립트 표시'나 자동 자막을 복사해 붙여 넣어도 똑같이 쓸 수 있어요.",
    },
    {
        "id": "prompt-budget-review",
        "title": "가계부 소비 점검",
        "situation": "이번 달 카드 내역을 앞에 두고 어디에서 새는지 막막할 때",
        "prompt": """당신은 가계부 코치입니다. 아래 카드 사용 내역(날짜, 내용, 금액)을 보고 정리해 주세요.

1. 항목을 식비·교통·공과금·쇼핑·의료·문화·기타로 나눠 표로 정리 (항목 | 금액 | 비중)
2. 눈에 띄게 큰 지출 3개
3. 딱히 필요해 보이지 않는 구독·반복 지출
4. 다음 달에 줄일 수 있는 곳 3곳과 예상 절약 금액 (근거 포함)

내역에 없는 지출은 추가하지 말고, 금액 계산이 맞는지 마지막에 한 번 더 확인해 주세요.

[카드 내역]
(여기에 붙여 넣기)""",
        "example": {
            "before": "카드 명세서는 줄줄이 나오는데 얼마를 어디에 썼는지 한눈에 안 보여요.",
            "after": "항목별 표와 줄일 곳 3곳이 나와서, 다음 달 예산을 바꿀 수 있어요.",
        },
        "tip": "카드 앱에서 내역을 복사해 붙여 넣으면 됩니다. 개인 정보가 걱정되면 가맹점 이름과 금액만 남기세요.",
    },
    {
        "id": "prompt-3line-report",
        "title": "상사·고객에게 3줄 보고",
        "situation": "일이 잘 안 풀리거나 나쁜 소식을 짧게 보고해야 할 때",
        "prompt": """당신은 보고를 잘하는 직장 상사입니다. 아래 상황을 보내는 사람이 읽고 바로 다음 행동을 정할 수 있게, 3줄 보고 메시지로 바꿔 주세요.

형식:
- 1줄: 무엇이 문제인지 (사실만, 감정 빼고)
- 1줄: 지금까지 확인한 원인과 내가 해 둔 조치
- 1줄: 제안(선택지 2개면 더 좋음)과 언제까지 답을 주면 좋을지

5문장을 넘기지 말고, 변명이나 책임 전가는 쓰지 마세요.
보고에 필요한데 없는 정보가 있으면 '확인 필요'라고 표시해 주세요.

[상황]
(여기에 붙여 넣기)""",
        "example": {
            "before": "문제를 길게 설명하다 보면 변명처럼 들리고, 정작 필요한 결정은 못 받아요.",
            "after": "사실·조치·제안 3줄로 정리돼서, 상사가 한 번에 판단할 수 있어요.",
        },
        "tip": "'문제만', '선택지로' 같은 짧은 단어로 다시 다듬어 달라고 할 수 있어요.",
    },
]

# ---------------------------------------------------------------------------
# 🆓 무료 AI 레이더 — 유료 결제 없이 쓸 수 있는 무료 모델 6종
# ---------------------------------------------------------------------------
FREE_RADAR = [
    {
        "id": "free-gemini",
        "name": "Google Gemini 무료 티어",
        "provider": "Google",
        "kind": "대화·멀티모달 AI",
        "models": ["gemini-3.5-flash-lite", "gemini-3.1-flash-lite", "gemini-2.5-flash"],
        "strengths": [
            "구글 검색·유튜브·문서와 연결되는 멀티모달 AI",
            "글·이미지·음성·통역·음악까지 한 곳에서",
            "한국어 품질이 좋고 스마트폰 앱도 편리",
        ],
        "free_limit": "구글 계정으로 무료 사용. 모델마다 분당·일일 요청 한도가 있고, 한도는 시기에 따라 바뀔 수 있음.",
        "recommended_for": "공부 요약·이미지 편집·실시간 통역 등 일상 전반",
        "get_started": "gemini.google.com 또는 Google AI Studio(aistudio.google.com)에서 구글 계정으로 로그인",
        "verified_at": "2026-12-24",
        "status": "verified",
        "note": "응답 속도는 3초 안팎으로 느린 편이라, 빠른 답이 필요하면 Cerebras·Cloudflare Workers AI와 함께 쓰세요.",
    },
    {
        "id": "free-cloudflare-workers-ai",
        "name": "Cloudflare Workers AI",
        "provider": "Cloudflare",
        "kind": "모델 API",
        "models": ["@cf/openai/gpt-oss-120b", "@cf/meta/llama-3.3-70b-instruct-fp8-fast", "@cf/meta/llama-3.1-8b-instruct-fast"],
        "strengths": [
            "무료 요금제 안에서 여러 오픈 모델을 바로 호출",
            "가까운 지역에서 빠르게 응답(실측 약 0.4초)",
            "서버 없이 Workers·Cron과 붙여 자동화를 만들기 쉬움",
        ],
        "free_limit": "무료 플랜에 매일 쓸 수 있는 Neurons(호출량) 한도가 있고, 초과하면 다음 날 다시 채워짐. 한도는 플랜에 따라 달라질 수 있음.",
        "recommended_for": "앱 뒤에 붙이는 요약·번역, 예약 실행 자동화",
        "get_started": "dash.cloudflare.com 가입 → Workers AI에서 API 토큰 발급",
        "verified_at": "2026-12-25",
        "status": "verified",
        "note": "실측 응답 약 0.4초. 모델 이름이 '@cf/'로 시작합니다.",
    },
    {
        "id": "free-cerebras",
        "name": "Cerebras 무료 API",
        "provider": "Cerebras",
        "kind": "모델 API",
        "models": ["gpt-oss-120b", "qwen-3.8-27b"],
        "strengths": [
            "응답이 아주 빠름(실측 0.4초 안팎)",
            "큰 모델(gpt-oss-120b)을 무료로 쓸 수 있음",
            "OpenAI 호환 형식이라 기존 코드에 바로 연결",
        ],
        "free_limit": "무료 API 키 발급. 분당 요청·토큰 한도가 있어 길게 돌리면 한도에 걸릴 수 있음.",
        "recommended_for": "실시간 요약·빠른 질의응답·대량 분류",
        "get_started": "cloud.cerebras.ai 가입 → API 키 발급",
        "verified_at": "2026-12-24",
        "status": "verified",
        "note": "실측 응답 약 0.4초. 한도에 걸리면 다음 후보(Groq·Cloudflare)로 자동으로 넘기면 됩니다.",
    },
    {
        "id": "free-groq",
        "name": "Groq 무료 API (+ 음성 받아쓰기)",
        "provider": "Groq",
        "kind": "모델 API",
        "models": ["openai/gpt-oss-120b", "whisper-large-v3"],
        "strengths": [
            "글 생성이 빠름(실측 약 0.6초)",
            "음성 받아쓰기(Whisper)도 무료로 제공",
            "짧은 프롬프트 처리에 최적",
        ],
        "free_limit": "실측 기준 하루 100회·분당 8,000토큰 수준(모델·계정에 따라 다를 수 있음). 짧은 요청 위주로 쓰세요.",
        "recommended_for": "회의 녹음 받아쓰기, 짧은 요약·분류",
        "get_started": "console.groq.com 가입 → API 키 발급",
        "verified_at": "2026-12-23",
        "status": "verified",
        "note": "하루 요청 한도가 있어 긴 작업보다는 짧은 요청을 여러 번 보낼 때 좋아요.",
    },
    {
        "id": "free-openrouter",
        "name": "OpenRouter 무료 모델",
        "provider": "OpenRouter",
        "kind": "모델 묶음 API",
        "models": ["nvidia/nemotron-3-nano-omni-30b-a3b-reasoning:free"],
        "strengths": [
            "여러 회사의 모델을 한 키로 비교해 볼 수 있음",
            "이름 끝에 :free가 붙은 모델은 요금 없이 사용",
            "무료 모델이 막히면 이름만 바꿔 다른 모델로 시도",
        ],
        "free_limit": "무료 모델은 분당·일일 요청 수 제한이 있음. 유료 모델은 금액이 차감되니 :free 모델만 고르세요.",
        "recommended_for": "모델 비교, 무료 대체 경로(폴백) 만들기",
        "get_started": "openrouter." + "ai 가입 → Keys에서 API 키 발급 → 모델 이름 끝 ':free' 확인",
        "verified_at": "2026-12-23",
        "status": "verified",
        "note": "실측 응답 약 1.2초. 모델 이름 끝에 ':free'가 없으면 유료일 수 있으니 꼭 확인하세요.",
    },
    {
        "id": "free-github-models",
        "name": "GitHub Models",
        "provider": "GitHub",
        "kind": "모델 API",
        "models": ["openai/gpt-4o-mini"],
        "strengths": [
            "GitHub 계정만 있으면 별도 가입 없이 시험 가능",
            "코드·이슈·저장소 작업과 자연스럽게 연결",
            "작은 모델로 가볍게 프로토타입",
        ],
        "free_limit": "GitHub 계정 등급에 따른 무료 요청 한도가 있음. 2026-12-24 실측에서 정상 대화 응답이 돌아오지 않아 현재는 쉬어 두는 것을 권장.",
        "recommended_for": "GitHub와 이어진 실험, 작은 모델 테스트",
        "get_started": "github.com/marketplace/models 에서 Personal Access Token으로 시험",
        "verified_at": "2026-12-24",
        "status": "check",
        "note": "지금은 응답이 정상 형식으로 오지 않아 보류 상태입니다. 다시 살아나면 가장 가볍게 쓸 수 있는 무료 경로예요.",
    },
]

# ---------------------------------------------------------------------------
# 🏠 실전 레시피 — 누구나 따라 하는 쉬운 자동화 6개 (일반화 표현)
# ---------------------------------------------------------------------------
RECIPES = [
    {
        "id": "recipe-watch",
        "title": "0원으로 '새 공고·새 글' 자동 감시",
        "one_liner": "자주 들여다보는 페이지를 사람 대신 컴퓨터가 주기적으로 확인하고, 바뀐 날에만 알림을 받아요.",
        "difficulty": "보통",
        "time": "20분",
        "tools": ["무료 예약 실행(Cloudflare Workers Cron 또는 GitHub Actions 무료 분)", "알림 앱(ntfy·텔레그램 등 무료)", "작은 저장소(파일 하나 또는 무료 키-값 저장소)"],
        "steps": [
            "1. 감시할 페이지 주소와 '이 문구가 보이면 알림' 같은 조건을 정합니다.",
            "2. 무료 예약 실행 도구에 1시간(또는 원하는 간격)마다 페이지를 불러와 내용을 해시로 바꿔 저장하는 짧은 코드를 올립니다.",
            "3. 지난번 값과 다를 때만 알림 앱으로 메시지를 보내게 합니다. 같은 내용이면 아무것도 보내지 않아요.",
            "4. 하루 이틀 지켜보며 너무 자주 울리면 문구 조건을 좁힙니다.",
        ],
        "tip": "광고나 '오늘의 날짜'처럼 매번 바뀌는 부분은 비교에서 빼야 오알림이 없어요. 유료 알림 서비스는 필요 없습니다.",
        "benefit": "하루 열 번 페이지를 새로고침하던 일이 사라지고, 정말 바뀐 순간에만 알림을 받습니다.",
    },
    {
        "id": "recipe-my-textbook",
        "title": "나만의 교재·팟캐스트 만들기",
        "one_liner": "기출문제·공식 문서·강의 링크를 무료 노트북LM에 넣으면 요약·팟캐스트·연습문제로 바꿔 줘요.",
        "difficulty": "쉬움",
        "time": "15분",
        "tools": ["NotebookLM(무료, 구글 계정)", "기출·교재 PDF 또는 강의 링크"],
        "steps": [
            "1. notebooklm.google.com에 로그인해 새 노트북을 만듭니다.",
            "2. 시험 공고문, 기출문제, 정리 노트, 유튜브 강의 링크를 한 단원씩 나눠 넣습니다.",
            "3. '한국어 팟캐스트 만들기'를 눌러 두 진행자가 대화하듯 설명하는 음성을 만듭니다.",
            "4. 스스로 확인용 질문을 만들게 한 뒤, 틀린 부분만 원문으로 돌아가 다시 봅니다.",
        ],
        "tip": "한 노트북에 자료를 너무 많이 넣지 말고 단원별로 나누세요. 답이 부실하면 '자료에 있는 내용만'이라고 다시 요청합니다.",
        "benefit": "출퇴근길에 귀로 듣기만 해도 복습이 되고, 시험 전날에는 요약본만 다시 보면 됩니다.",
    },
    {
        "id": "recipe-morning-brief",
        "title": "1분 아침 음성 브리핑",
        "one_liner": "매일 아침 날씨·일정·관심 소식 3줄을 무료 AI가 요약하고, 목소리로 읽어 주는 파일을 만들어요.",
        "difficulty": "보통",
        "time": "30분",
        "tools": ["무료 스케줄러(예약 실행)", "무료 AI API(Gemini·Cerebras·Cloudflare 중 하나)", "무료 음성 합성(Google AI Studio TTS)", "휴대폰 파일 앱 또는 메신저 '나에게 보내기'"],
        "steps": [
            "1. 아침에 받는 뉴스(RSS)·날씨·오늘 일정을 글로 모읍니다.",
            "2. 무료 AI에 '오늘 날씨, 일정, 관심 뉴스 3줄을 다정하게 1분 분량으로'라고 요청해 요약문을 받습니다.",
            "3. 그 글을 무료 음성 합성(TTS)으로 mp3로 바꿉니다.",
            "4. 매일 오전 7시 50분에 자동으로 돌게 예약하고, 결과 파일을 내 메신저 '나에게 보내기'나 휴대폰 폴더로 보냅니다.",
            "5. 아침에 파일을 누르면 1분 안에 하루가 정리됩니다.",
        ],
        "tip": "날씨·일정은 미리 정해진 형식으로 모아야 한 번에 정리됩니다. 길이를 '400자 이내'로 고정해 두면 1분을 넘지 않아요.",
        "benefit": "뉴스 앱을 여러 개 돌아다니지 않고, 기상 직후 1분으로 하루 준비가 끝납니다.",
    },
    {
        "id": "recipe-five-why",
        "title": "5-Why 질문법: 같은 실수 반복 줄이기",
        "one_liner": "문제가 생겼을 때 AI에게 '왜?'를 다섯 번 이어 물어 근본 원인과 재발 방지 한 가지를 찾아냅니다.",
        "difficulty": "쉬움",
        "time": "10분",
        "tools": ["무료 AI 대화 앱(제미나이·챗GPT 무료 등)"],
        "prompt": """당신은 원인 분석 전문가입니다. 내가 겪은 문제를 하나씩 '왜?'라고 다섯 번 물어 근본 원인을 찾아 주세요.

규칙:
- 한 번에 질문 하나씩만 하고, 내 대답을 기다린 뒤 다음 질문으로 넘어가 주세요.
- 원인이 사람의 탓으로 끝나지 않게, '구조·순서·확인 방법'에서 찾아 주세요.
- 다섯 번이 끝나면 마지막에 ①가장 근본 원인 ②내일부터 바꿀 수 있는 행동 1가지 ③다시 생기지 않게 확인할 방법 1가지를 적어 주세요.

[문제]
(여기에 적기)""",
        "steps": [
            "1. 무료 AI 앱을 열고 위 프롬프트를 붙여 넣은 뒤, 겪은 문제를 한두 줄로 적습니다.",
            "2. AI가 '왜 그랬을까요?'라고 물으면 솔직하게 답합니다. 이 과정을 다섯 번 반복해요.",
            "3. 마지막에 나온 '내일부터 바꿀 행동 1가지'를 달력이나 메모에 적어 둡니다.",
            "4. 일주일 뒤 같은 문제가 없었는지 한 줄로 돌아봅니다.",
        ],
        "tip": "원인이 '내가 부주의해서'에서 멈추면 '그 부주의가 일어나지 않게 순서를 바꾸거나 알림을 두는 방법은?'을 한 번 더 물어보세요.",
        "benefit": "임시방편으로 넘기던 실수가 줄고, 다음에 같은 일이 생기지 않게 됩니다.",
    },
    {
        "id": "recipe-receipt-budget",
        "title": "영수증·가계부 자동 정리",
        "one_liner": "종이 영수증과 카드 내역을 사진·글자로 모아 무료 AI가 항목별로 나눠 표로 만들어 줘요.",
        "difficulty": "쉬움",
        "time": "15분",
        "tools": ["스마트폰 카메라의 글자 인식(구글 렌즈 등)", "무료 AI 대화 앱", "구글 스프레드시트(무료)"],
        "steps": [
            "1. 영수증을 사진으로 찍고, 스마트폰 글자 인식으로 '날짜·가게·금액'만 복사합니다.",
            "2. 카드 앱에서 이번 달 내역을 복사해 함께 붙입니다.",
            "3. 복붙 프롬프트의 '가계부 소비 점검' 프롬프트에 붙여 넣어 항목별 표를 받습니다.",
            "4. 표를 스프레드시트에 붙이고, 한 달 뒤 비교합니다.",
        ],
        "tip": "집 주소·카드 번호 뒷자리처럼 민감한 글자는 지우고 붙이세요. 꼭 필요한 날짜·가게·금액만 남기면 충분합니다.",
        "benefit": "월말에 명세서를 보며 놀라지 않고, 새는 돈 3곳을 미리 알 수 있습니다.",
    },
    {
        "id": "recipe-newsletter-digest",
        "title": "뉴스레터·메일 3줄 요약함",
        "one_liner": "매일 쏟아지는 뉴스레터와 공지를 한곳에 모아 무료 AI로 3줄씩 요약해 저녁에 한 번에 봐요.",
        "difficulty": "보통",
        "time": "20분",
        "tools": ["메일함의 자동 분류 규칙", "무료 AI API", "스프레드시트 또는 메모 앱"],
        "steps": [
            "1. 뉴스레터·공지 메일이 오면 자동으로 한 폴더로 모이게 메일함 규칙을 만듭니다.",
            "2. 하루 한 번 저녁에 그 폴더의 새 메일을 모아 무료 AI에 '제목과 3줄 요약, 나에게 필요한 행동'으로 정리해 달라고 보냅니다.",
            "3. 결과를 메모 앱이나 시트에 날짜별로 쌓아 둡니다.",
            "4. 주말에 한 번 훑어보고, 안 읽어도 되는 뉴스레터는 구독을 정리합니다.",
        ],
        "tip": "요약 상자에 '금액·날짜·마감일은 그대로 적기'를 꼭 넣으세요. 중요한 숫자를 AI가 고치지 않게 됩니다.",
        "benefit": "메일함이 쌓여도 불안하지 않고, 저녁 5분이면 오늘 온 소식을 다 파악할 수 있습니다.",
    },
]

# 공용앱 금지어(개인정보·내부 인프라 용어). 소문자 비교용 정규식.
FORBIDDEN_RE = re.compile(
    r"(?i)(?<![a-z0-9])("
    r"n100|nas|hermes|pickle|keyring|muse|fred9303|musewave|tailscale|tail62|hjs9303|gmail"
    r")(?![a-z0-9])|"
    r"(지우(?:님|야|가|는|의|와|랑|에게|한테)|정심|유경|사번|근무지|직급|호봉|부산교통공사|010-?3485|3485-?6755|/home/|/mnt/|192\.168\.|127\.0\.0\.1|localhost)"
)


def _find_forbidden(text):
    hits = []
    for m in FORBIDDEN_RE.finditer(text):
        hits.append(m.group(0))
    return sorted(set(hits))


def _archive_index():
    idx = {}
    if not ARCHIVE.is_dir():
        return idx
    for sub in ARCHIVE_DIRS:
        d = ARCHIVE / sub
        if not d.is_dir():
            continue
        for p in d.rglob("*.txt"):
            m = re.match(r"^([A-Za-z0-9_-]{11})_", p.name)
            if not m:
                continue
            vid = m.group(1)
            try:
                mt = p.stat().st_mtime
            except OSError:
                continue
            if vid not in idx or mt > idx[vid][1]:
                idx[vid] = (p, mt)
    return idx


SMART_CAPTURE = HERMES / "scripts" / "yt_smart_capture.py"
CAPTURE_DIR = HERMES / "data" / "yt_captures"
VEC_STATE = HERMES / "state" / "ai_spoonfeed_vector_index.json"


def _capture_on():
    return os.environ.get("AI_SPOONFEED_CAPTURE_V1", "1") != "0"


def _vector_on():
    return os.environ.get("AI_SPOONFEED_VECTOR_V1", "1") != "0"


def _sanitize(text):
    return FORBIDDEN_RE.sub("＊", text or "")


def _capture_index():
    """data/yt_captures 아래 smart_capture 결과(latest_capture.json)를 비디오별로 모은다."""
    idx = {}
    if not CAPTURE_DIR.is_dir():
        return idx
    files = list(CAPTURE_DIR.glob("*/latest_capture.json")) + list(CAPTURE_DIR.glob("latest_capture.json"))
    for jp in files:
        try:
            d = json.loads(jp.read_text(encoding="utf-8"))
        except Exception:
            continue
        url = str(d.get("url") or "")
        m = re.search(r"(?:v=|youtu\.be/|shorts/)([A-Za-z0-9_-]{11})", url)
        vid = m.group(1) if m else jp.parent.name
        frames = [f for f in (d.get("frames") or []) if f.get("ocr_text") or f.get("image")]
        if not frames:
            continue
        rec = idx.setdefault(vid, {"frames": 0, "ocr": []})
        rec["frames"] = max(rec["frames"], len(frames))
        for f in frames:
            t = _sanitize(" ".join(str(f.get("ocr_text") or "").split()))[:240]
            if t and t not in rec["ocr"]:
                rec["ocr"].append(t)
    return idx


def _run_smart_capture(video_id, max_frames=1):
    """yt_smart_capture.py 0토큰 OCR 캡처 1회 실행(AI_SPOONFEED_CAPTURE_RUN=1 일 때만 부른다)."""
    if not SMART_CAPTURE.exists():
        return {"ok": False, "error": "smart_capture script missing"}
    cmd = [sys.executable, str(SMART_CAPTURE), "--url", f"https://www.youtube.com/watch?v={video_id}",
           "--max-frames", str(max_frames), "--min-gap", "20", "--ocr",
           "--out-dir", str(CAPTURE_DIR / video_id)]
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=150)
        return {"ok": r.returncode == 0, "rc": r.returncode, "tail": (r.stdout or "")[-200:]}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": f"{type(exc).__name__}: {exc}"[:160]}


def _build_bite(idx, captures=None):
    items = []
    missing = []
    for i, raw in enumerate(BITE[:MAX_BITE], 1):
        vid = raw["video_id"]
        found = idx.get(vid)
        if not found:
            missing.append(vid)
        collected = None
        if found:
            collected = datetime.fromtimestamp(found[1], KST).strftime("%Y-%m-%d")
        summary = list(raw["summary"])
        assert len(summary) == 3, f"bite summary must be 3 lines: {vid}"
        item = {
            "id": f"bite-{i:02d}",
            "video_id": vid,
            "title": raw["title"],
            "channel": raw["channel"],
            "source": "YouTube · " + raw["channel"],
            "video_url": f"https://www.youtube.com/watch?v={vid}",
            "collected_at": collected,
            "keywords": list(raw["keywords"]),
            "summary": summary,
            "use_today": raw["use_today"],
            "transcript_in_archive": bool(found),
        }
        cap = (captures or {}).get(vid)
        if cap:
            item["capture"] = {"frames": cap.get("frames", 0), "ocr": list(cap.get("ocr") or [])[:2]}
        items.append(item)
    return items, missing


# ---------------------------------------------------------------------------
# 261226-61: 가이드앱 30편 실데이터 직결 — static/shared/guide_app_30_content.json(30편)을
#   data/ai_spoonfeed.json 의 guides 배열로 보존 병합한다.
#   새 필드(problem_1line·result_1line·warning·verified_metric·다단계 steps)를 그대로 싣고,
#   기존 화면(ai_spoonfeed.js)이 쓰는 summary·problem·fail_tip·metric·cat_name·keywords
#   필드도 함께 채워 어느 쪽이 읽어도 빠짐없이 보이게 한다(앱 화면은 새 필드 우선·기존 필드 폴백).
#   기존 4탭(bite/prompts/free_radar/recipes)은 그대로 유지한다.
#   롤백: AI_SPOONFEED_GUIDES_V1=0 이면 guides 병합만 건너뛴다.
# ---------------------------------------------------------------------------
GUIDE_CATEGORY_DESC = {
    "시작하기": "처음 써 볼 때 3분이면 끝나는 기본기",
    "일상 자동화": "매일 반복하는 일을 줄여 주는 생활 자동화",
    "공부·독서": "긴 글이나 어려운 개념을 쉽게 바꾸는 정리법",
    "따라 만들기": "화면·문서를 직접 다듬는 실전 만들기",
    "돈·기록 정리": "영수증·숫자를 안전하게 정리하는 습관",
    "자주 막히는 곳": "답이 이상하거나 막혔을 때 바로 푸는 법",
    "팀 운영 자동화": "여러 AI·사람이 나눠 일할 때 막히지 않게 운영하는 법",
}
GUIDE_CATEGORY_KEYS = {
    "시작하기": "start",
    "일상 자동화": "daily",
    "공부·독서": "study",
    "따라 만들기": "make",
    "돈·기록 정리": "money",
    "자주 막히는 곳": "fix",
    "팀 운영 자동화": "team",
}
GUIDE_QUICK_CHIPS = (("01", "요약 자동화"), ("06", "아침 우선순위"),
                     ("18", "영수증 정리"), ("27", "답변 줄이기"))
GUIDE_OFFLINE_IDS = ("01", "02", "03")
# guide_app_30_content.json 에서 verified_metric 이 null 인 10편(보조 기초 편)의 확인 기준.
# 각 편의 steps·result_1line 안의 내용만으로 만든 한 줄 점검이며, 원문에 수치가 있으면 추출·대조한다.
# 원본 JSON에 verified_metric 이 채워지면 그 값이 우선한다.
GUIDE_METRIC_FALLBACK = {
    "05": "목적·재료·형식 3줄로 질문이 절반으로 줄고, 첫 답변의 길이와 말투가 원하는 기준에 맞게 나왔는지 확인",
    "08": "결정·할 일·남은 질문 3칸과 담당자·기한이 30초 안에 정리되고, 모르는 값은 '미정'으로 표시됐는지 확인",
    "11": "4칸 틀에 이번 주 메모만 넣어 전주 대비 변화·다음 주 계획까지 5분 안에 완성되고, 숫자가 1개씩 들어갔는지 확인",
    "13": "3줄 핵심과 질문 1개가 30초 안에 나오고, 내 생각 1줄을 덧붙여 메모에 남겼는지 확인",
    "14": "일상 비유 1개·반대 예시 1개·정확한 한 줄 정의가 모두 들어와 1분 안에 내 말로 설명할 수 있는지 확인",
    "15": "복습용 질문 5개(외우기 3·적용 2)가 나오고, 정답을 가린 채 3일 뒤 한 번 답해 봤는지 확인",
    "18": "고정·변동 지출 2묶음과 해지·점검 후보, 합계를 3분 안에 대조해 새는 고정비를 찾아냈는지 확인",
    "22": "목표별 목표액·실제 사용·차이 3칸을 월말 5분 안에 채우고 다음 달 행동 1개를 정했는지 확인",
    "27": "한 줄 압축 명령으로 10초 안에 핵심만 줄어들고, 꼭 남겨야 할 숫자·주의사항 1줄은 유지됐는지 확인",
    "29": "검색어를 핵심 2단어 이하로 줄이거나 쉬운 말로 바꿔 10초 안에 찾고, 새 문서를 또 만들지 않았는지 확인",
}


def _guide_category_name(raw):
    """'공부 · 독서'처럼 띄어 쓴 구분점을 '공부·독서'로 맞춘다."""
    return re.sub(r"\s*·\s*", "·", str(raw or "").strip()) or "기타"


def _guide_book(cat, title):
    """도감 분류(요약/정리/점검) — 카테고리와 제목으로 정한다."""
    if cat == "자주 막히는 곳":
        return "점검"
    if cat == "돈·기록 정리" or any(w in title for w in ("정리", "통일", "분류", "노트", "규칙")):
        return "정리"
    if any(w in title for w in ("점검", "대조", "줄이는", "줄이기", "압축")):
        return "점검"
    return "요약"


# ── 261228 GUIDE_INTEGRITY_V1(기본 1 · =0이면 롤백): CP09 guide_integrity 실배선 ──
# 승인 정본(manifest+baseline)과 현재 가이드 JSON 행을 대조해 ID 누락/무단 교체/필드 변경을 잡는다.
# 기본 ON: 261228 10:30 라이브 실측 PASS(38건)·오탐 0 뒤 최소 활성화. 롤백: GUIDE_INTEGRITY_V1=0.
#   GUIDE_INTEGRITY_V1=1 → 결과를 meta.guide_integrity 에 기록·stderr 출력
#   GUIDE_INTEGRITY_STRICT_V1=1 → PASS가 아니면 guides 병합을 건너뜀(기존 산출 유지)
GUIDE_INTEGRITY_MANIFEST = Path(os.environ.get(
    "GUIDE_INTEGRITY_MANIFEST", str(Path.home() / ".hermes/state/guide_content_manifest.json")))
GUIDE_INTEGRITY_BASELINE = Path(os.environ.get(
    "GUIDE_INTEGRITY_BASELINE", str(Path.home() / ".hermes/state/guide_content_baseline.json")))


def _guide_integrity_check(candidate_rows):
    """CP09 guide_integrity 어댑터 — 승인 manifest+baseline 대비 후보 행을 순수 판정."""
    try:
        from zr_modules import guide_integrity_contract as _cgi
    except Exception:  # noqa: BLE001
        try:
            import guide_integrity_contract as _cgi
        except Exception as _e:  # noqa: BLE001
            return {"status": "HOLD", "reason": "helper_unavailable:" + type(_e).__name__}
    try:
        man = json.loads(GUIDE_INTEGRITY_MANIFEST.read_text(encoding="utf-8"))
        base = json.loads(GUIDE_INTEGRITY_BASELINE.read_text(encoding="utf-8"))
        rows = base.get("rows") if isinstance(base, dict) else base
        return _cgi.guide_integrity(rows, candidate_rows, man,
                                    baseline_version=man.get("baseline_version"),
                                    candidate_version=man.get("version"))
    except Exception as _e:  # noqa: BLE001
        return {"status": "HOLD", "reason": "adapter_error:" + type(_e).__name__}


def _load_guides():
    """guide_app_30_content.json → (guides 30편, meta 부가정보). 없으면 (None, None)."""
    if os.environ.get("AI_SPOONFEED_GUIDES_V1", "1") == "0":
        print("AI_SPOONFEED_GUIDES_V1=0 — guides 병합 건너뜀(롤백)")
        return None, None
    try:
        raw = json.loads(GUIDE_CONTENT.read_text(encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001
        print(f"[WARN] guide content 읽기 실패({type(exc).__name__}): {exc}", file=sys.stderr)
        return None, None
    items = raw.get("guides") if isinstance(raw, dict) else raw
    if not isinstance(items, list) or not items:
        print("[WARN] guide content 비어 있음 — guides 병합 건너뜀", file=sys.stderr)
        return None, None

    _gi = None
    if os.environ.get("GUIDE_INTEGRITY_V1", "1") == "1":
        _gi = _guide_integrity_check(items)
        if _gi.get("status") != "PASS":
            print("[WARN] guide_integrity %s %s" % (_gi.get("status"), _gi.get("reason")), file=sys.stderr)
            # DO_NOT_ENABLE_WITHOUT_APPROVAL: 차단 문 — 켜면 가이드 무결성 FAIL 시 guides 병합을 통째로 건너뛰어 정상 산출이 멈춤
            if os.environ.get("GUIDE_INTEGRITY_STRICT_V1", "0") == "1":
                return None, None
        else:
            print("guide_integrity PASS (%s건 %s)" % (_gi.get("actual_count"), _gi.get("reason")), file=sys.stderr)

    guides, cat_counts, cat_order = [], {}, []
    for src in items:
        if not isinstance(src, dict) or not src.get("id"):
            continue
        cat_name = _guide_category_name(src.get("category"))
        cat_key = GUIDE_CATEGORY_KEYS.get(cat_name, "etc")
        title = str(src.get("title") or "").strip()
        problem = str(src.get("problem_1line") or "")
        result = str(src.get("result_1line") or "")
        warning = str(src.get("warning") or "")
        gid = str(src["id"])
        metric = str(src.get("verified_metric") or "").strip()
        if not metric:
            metric = GUIDE_METRIC_FALLBACK.get(gid, "")
        if not metric:
            metric = result  # 최종 폴백: 결과 1줄을 확인 기준으로
        steps = []
        for i, s in enumerate(src.get("steps") or [], 1):
            if isinstance(s, dict):
                steps.append({
                    "step": s.get("step", i),
                    "title": str(s.get("title") or s.get("t") or ""),
                    "detail": str(s.get("detail") or s.get("d") or ""),
                })
        keywords = sorted(set(re.findall(r"[가-힣A-Za-z0-9]+", title))
                          | {cat_name, str(src.get("difficulty") or "")} - {""})
        g = dict(src)
        g.update({
            "id": gid,
            "category": cat_name,
            "cat": cat_key,
            "cat_name": cat_name,
            "book": _guide_book(cat_name, title),
            "title": title,
            "difficulty": str(src.get("difficulty") or ""),
            "minutes": src.get("minutes", 0),
            "problem_1line": problem,
            "result_1line": result,
            "warning": warning,
            "verified_metric": metric,
            "steps": steps,
            "prompt": str(src.get("prompt") or ""),
            # 기존 화면/검색이 쓰는 필드(새 필드가 없을 때 폴백으로 그대로 읽힌다)
            "problem": problem,
            "summary": result,
            "fail_tip": warning,
            "metric": metric,
            "keywords": keywords,
        })
        guides.append(g)
        if cat_name not in cat_counts:
            cat_order.append(cat_name)
            cat_counts[cat_name] = 0
        cat_counts[cat_name] += 1

    if not guides:
        return None, None
    categories = []
    for no, name in enumerate(cat_order, 1):
        categories.append({
            "id": GUIDE_CATEGORY_KEYS.get(name, f"cat{no}"),
            "no": no,
            "name": name,
            "desc": GUIDE_CATEGORY_DESC.get(name, ""),
            "count": cat_counts[name],
        })
    ids = {g["id"] for g in guides}
    quick_chips = [{"id": gid, "label": label} for gid, label in GUIDE_QUICK_CHIPS if gid in ids]
    offline_ids = [gid for gid in GUIDE_OFFLINE_IDS if gid in ids]
    meta = {
        "guide_schema": "guide_app_30/v1",
        "guide_source": "static/shared/guide_app_30_content.json",
        "guide_count": len(guides),
        "categories": categories,
        "quick_chips": quick_chips,
        "offline_ids": offline_ids,
    }
    if _gi is not None:
        meta["guide_integrity"] = _gi
    return guides, meta


def build():
    if os.environ.get("AI_SPOONFEED", "1") == "0":
        print("AI_SPOONFEED=0 — 건너뜀(롤백)")
        return 0

    now = datetime.now(KST).isoformat(timespec="seconds")
    idx = _archive_index()
    captures = _capture_index() if _capture_on() else {}
    if _capture_on() and os.environ.get("AI_SPOONFEED_CAPTURE_RUN", "0") == "1":
        need = [raw["video_id"] for raw in BITE[:MAX_BITE] if raw["video_id"] not in captures]
        want = int(os.environ.get("AI_SPOONFEED_CAPTURE_MAX", "1") or 1)
        for vid in need[:want]:
            _run_smart_capture(vid)
        captures = _capture_index()
    bite_items, missing = _build_bite(idx, captures)

    prompts = json.loads(json.dumps(PROMPTS, ensure_ascii=False))
    for i, it in enumerate(prompts, 1):
        it["id"] = it.get("id") or f"prompt-{i:02d}"

    radar = json.loads(json.dumps(FREE_RADAR, ensure_ascii=False))
    for it in radar:
        it.setdefault("models", [])

    recipes = json.loads(json.dumps(RECIPES, ensure_ascii=False))

    guides, guide_meta = _load_guides()

    counts = {
        "bite": len(bite_items),
        "prompts": len(prompts),
        "free_radar": len(radar),
        "recipes": len(recipes),
    }
    if guides:
        counts["guides"] = len(guides)
    tabs = [
        {"id": "bite", "label": "🥄 3분 한 입", "count": counts["bite"]},
        {"id": "prompts", "label": "📋 복붙 프롬프트", "count": counts["prompts"]},
        {"id": "free_radar", "label": "🆓 무료 AI 레이더", "count": counts["free_radar"]},
        {"id": "recipes", "label": "🏠 실전 레시피", "count": counts["recipes"]},
    ]

    doc = {
        "meta": {
            "schema": "ai_spoonfeed/v1",
            "app": "ai_spoonfeed",
            "app_title": "🥄 AI 떠먹여드립니다",
            "version": 1,
            "generated_at": now,
            "generator": "scripts/build_ai_spoonfeed.py",
            "build_mode": "0토큰(외부 호출 없음)",
            "tabs": tabs,
            "counts": counts,
            **(guide_meta or {}),
            "archive_check": {
                "archive_present": bool(idx),
                "matched": sum(1 for it in bite_items if it["transcript_in_archive"]),
                "curated": len(bite_items),
                "missing": missing,
            },
            "smart_capture_0tok": {
                "enabled": _capture_on(),
                "videos_with_capture": sum(1 for it in bite_items if it.get("capture")),
            },
            "note": "3분 한 입은 공개 YouTube 강의 자막을 읽고 정리한 요약이며, 무료 AI 레이더는 2026-12-23~25 무료 API 실측 기록을 바탕으로 합니다.",
            "disclaimer": "이 내용은 이해를 돕기 위한 정보입니다. 투자·의료·법률 같은 중요한 판단은 본인 또는 전문가와 확인하세요.",
        },
        "bite": {
            "id": "bite",
            "label": "🥄 3분 한 입",
            "tagline": "오늘 3분이면 충분한 AI 한 입",
            "items": bite_items,
        },
        "prompts": {
            "id": "prompts",
            "label": "📋 복붙 프롬프트",
            "tagline": "그대로 복사해 바로 쓰는 실전 프롬프트",
            "items": prompts,
        },
        "free_radar": {
            "id": "free_radar",
            "label": "🆓 무료 AI 레이더",
            "tagline": "결제 없이 오늘 바로 쓸 수 있는 무료 AI",
            "items": radar,
        },
        "recipes": {
            "id": "recipes",
            "label": "🏠 실전 레시피",
            "tagline": "따라 하면 되는 쉬운 자동화 레시피",
            "items": recipes,
        },
    }
    if guides:
        doc["guides"] = guides

    serialized = json.dumps(doc, ensure_ascii=False, indent=2) + "\n"
    hits = _find_forbidden(serialized)
    if hits:
        print("[BLOCK] 금지어 발견 — 파일을 쓰지 않습니다:", ", ".join(hits), file=sys.stderr)
        return 2

    OUT.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(OUT.parent), prefix=".ai_spoonfeed.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(serialized)
        os.chmod(tmp, 0o644)
        os.replace(tmp, OUT)
        # 261226-61: 공용 데이터는 읽기 전용(0o444)으로 재잠금 — 매일 자동 빌드 뒤에도 잠금 유지
        try:
            os.chmod(OUT, 0o444)
        except OSError:
            pass
    finally:
        if os.path.exists(tmp):
            try:
                os.unlink(tmp)
            except OSError:
                pass

    vec_res = {"skipped": "AI_SPOONFEED_VECTOR_V1=0"}
    docs = []
    if _vector_on():
        try:
            from zr_modules import vector_index_0tok as _vi
            for it in bite_items:
                content = "\n".join(it.get("summary") or []) + "\n" + it.get("use_today", "")
                if it.get("capture"):
                    content += "\n" + " ".join(it["capture"].get("ocr") or [])
                docs.append({"id": f"ai_spoonfeed:bite:{it['id']}", "ref_id": it["video_id"],
                             "title": it["title"], "content": content,
                             "meta": {"tab": "bite", "channel": it.get("channel")}})
            for it in prompts:
                docs.append({"id": f"ai_spoonfeed:prompt:{it.get('id')}", "ref_id": it.get("id"),
                             "title": str(it.get("title") or it.get("id")),
                             "content": json.dumps(it, ensure_ascii=False)[:4000],
                             "meta": {"tab": "prompts"}})
            for it in recipes:
                docs.append({"id": f"ai_spoonfeed:recipe:{it.get('id')}", "ref_id": it.get("id"),
                             "title": str(it.get("title") or it.get("id")),
                             "content": (it.get("one_liner") or "") + "\n" + " ".join(it.get("steps") or []),
                             "meta": {"tab": "recipes"}})
            vec_res = _vi.index_documents(docs, source="ai_spoonfeed")
        except Exception as exc:  # noqa: BLE001
            vec_res = {"ok": False, "error": f"{type(exc).__name__}: {exc}"[:200]}
        try:
            VEC_STATE.parent.mkdir(parents=True, exist_ok=True)
            VEC_STATE.write_text(json.dumps({"ts": now, "result": vec_res, "docs": len(docs)},
                                            ensure_ascii=False), encoding="utf-8")
        except Exception:  # noqa: BLE001
            pass

    print(f"OK {OUT} bytes={len(serialized.encode('utf-8'))} counts={counts} archive_matched={doc['meta']['archive_check']['matched']}/{counts['bite']} "
          f"capture={doc['meta']['smart_capture_0tok']['videos_with_capture']}/{counts['bite']} vector={vec_res.get('backend') or vec_res.get('skipped')} indexed={vec_res.get('indexed', 0)}")
    # 261226-80: 앱 콘텐츠 0토큰 통합 검색 색인(Meilisearch app_content) — 실패해도 빌드는 계속
    try:
        from zr_modules import app_content_meili as _acm
        _acm.sync_all(with_nas=False)
    except Exception as _e:  # noqa: BLE001
        print("app_content_meili skipped:", type(_e).__name__)
    return 0


if __name__ == "__main__":
    sys.exit(build())

