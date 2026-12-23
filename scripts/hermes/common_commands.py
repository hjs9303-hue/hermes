"""Single user-facing command catalog shared by every Telegram Hermes bot.

The runtime behind a command may differ (Codex, Antigravity, or a gateway),
but the public command menu must not drift between bots.
"""

from __future__ import annotations

# Telegram command names must be lowercase ASCII.  Aliases remain available in
# the handlers; this is the canonical menu shown to users.
TELEGRAM_COMMANDS = (
    ("new", "새 대화 시작"),
    ("reset", "대화 맥락 초기화"),
    ("model", "AI 모델 선택"),
    ("help", "도움말"),
    ("textbook", "유튜브 투자 교재"),
    ("book", "책 독서 리포트"),
    ("chart", "종목 차트 분석"),
    ("invest", "모의투자 시스템 및 대시보드"),
    ("menu", "빠른 메뉴"),
    ("strategy", "실전 매매 타점"),
    ("mybooks", "내 독서 리포트 목록"),
    ("booksearch", "내 서재 검색"),
    ("morning", "모닝 투자 리포트"),
    ("calendar", "오늘 일정·일정 등록"),
    ("knowledge", "저장 지식 검색"),
    ("session", "현재 세션 확인"),
    ("sessions", "저장 세션 목록"),
    ("switch", "세션 전환"),
    ("cancel", "진행 작업 취소"),
    ("tokens", "토큰 사용량·한도"),
    ("usage", "토큰 사용량·한도"),
    ("status", "봇·작업 상태"),
    ("health", "전체 시스템 점검"),
    ("queue", "뉴스 작업 대기열"),
    ("handoff", "다음 세션 인계"),
    ("incident", "최근 장애 확인"),
    ("bash", "쉘 명령 실행"),
    ("capabilities", "사용 가능한 공통 기능"),
    ("last", "최근 결과 다시 보기"),
    ("export", "최근 결과 파일 저장"),
    ("feedback", "오류·개선 의견 접수"),
    ("jobs", "작업 상태 확인"),
)
