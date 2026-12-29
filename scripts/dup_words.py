#!/usr/bin/env python3
"""dup_words — 중복 판정 토큰 (261214-51)

제목 낱말 겹침으로 '같은 일' 후보를 고를 때 쓰는 토큰기를 한 곳에 모은다.
껍데기 단어(날짜·접두어·화면이름·일반어)는 `공유/중복_제외어.txt` 에서 읽는다.

원칙: 사전이 없거나 못 읽으면 **내장 기본값**으로 떨어진다(판정이 멈추지 않게).
사전을 고치면 코드는 그대로 두고 다음 실행부터 반영된다.

쓰는 곳
- queue_board.py  `_intake_dup_check()`  (티켓 생성 입구 중복 검사)
- hq_report.py    `toks()`               (열린 티켓 묶음 후보 보고)
"""
import os
import re

SHARE = '/mnt/nas_10tb/hermes/04_에이전트_협업/공유'
DICT_PATH = os.path.join(SHARE, '중복_제외어.txt')

# 사전을 못 읽을 때 쓰는 최소 기본값(사전 파일과 같은 취지)
_BUILTIN = set('''auto dev qa test tmp bak fix re
music 뮤직앱 음악앱 chart 차트 invest 투자앱 study 공부앱 aptech 앱테크 dash dashboard
collab 협업관제 home 홈화면 index main
py js ts html css scss json md sh yml yaml service timer 모듈 파일 코드 스크립트 서버 함수
검수 점검 정비 정리 정돈 작업 확인 추가 수정 삭제 진행 준비 통합 목록 대기 완료
문서 공유 뉴스 요약 일별 카드 크론 라이브 반영 개선 정상화
맞추기 고치기 만들기 넣기 바꾸기 올리기 보여주기 돌리기 잡기 닫기 없애기
그리고 그래서 하지만 이것 저것 우리 지금 오늘 이번 다음 위한 대한 통해 관련
하는 하기 있게 되게 후속 티켓 자동 감지 막기 없으면 어디서도
감리자동인계 자동인계 조용한실패 만료 넘김 top top5 patch txt'''.split())

_DATE_RE = re.compile(r'^\d{6,8}(?:-\d+)?$')
_NUMUNIT_RE = re.compile(r'^\d+[가-힣A-Za-z]*$')
_WORD_RE = re.compile(r'[가-힣]{2,}|[A-Za-z]{2,}')

_cache = {'mtime': None, 'words': None}


def stopwords():
    """제외어 집합(소문자). 파일이 바뀌면 다시 읽는다."""
    try:
        st = os.stat(DICT_PATH)
    except OSError:
        return set(_BUILTIN)
    if _cache['mtime'] == st.st_mtime and _cache['words'] is not None:
        return _cache['words']
    out = set(_BUILTIN)
    try:
        with open(DICT_PATH, encoding='utf-8', errors='replace') as fp:
            for line in fp:
                line = line.split('#', 1)[0].strip()
                if line:
                    out.add(line.lower())
    except OSError:
        return set(_BUILTIN)
    _cache['mtime'] = st.st_mtime
    _cache['words'] = out
    return out


def words(title, extra_stop=frozenset()):
    """제목에서 껍데기 단어·날짜·숫자단위를 뺀 낱말 집합."""
    stop = stopwords()
    out = set()
    for w in _WORD_RE.findall(title or ''):
        if _DATE_RE.match(w) or _NUMUNIT_RE.match(w):
            continue
        lw = w.lower()
        if lw in stop or lw in extra_stop:
            continue
        out.add(lw)
    return out


def overlap(a, b):
    """두 제목의 뜻 있는 공통 낱말."""
    return words(a) & words(b)


def is_dup_candidate(a, b, need=2):
    """제목 두 개가 '같은 일' 후보인가 — 뜻 있는 낱말 need개 이상 겹칠 때."""
    return len(overlap(a, b)) >= need
