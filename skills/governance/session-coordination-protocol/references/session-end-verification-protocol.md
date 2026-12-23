# Session End Verification Protocol (표준 2단계 점검)

## Problem

이전에는 매 turn 마다 `/tmp/hermes-verify-*.py` 스크립트를 새로 생성하는 ad-hoc 루프가 반복됨:
- 검증 → 보고 → 검증 → 보고 패턴이 turn-by-turn으로 반복됨
- 결과가 `/tmp`에만 남아서 다음 세션에서 재사용 불가
- 사용자가 받는 출력은 "검증했다" 반복이라 실제 상태 파악이 어려움

## Solution

점검 2단계 + 자동 보고서 + 구체적 백로그 생성.

### 점검 A: 코드/문서/심링크/스킬 연결
- SESSION_RESUME.md 존재/내용/백로그 섹션
- LANGUAGE_RULES 심링크 일원화
- 주요 스킬 심링크 깨짐 여부
- 거버넌스 산출물 존재

### 점검 B: 런타임/서비스/cron
- systemd 서비스/타이머 상태
- cron jobs.json 유효성 + 상대경로 스크립트
- 포트 리스닝
- 주요 스크립트 존재

### 결과물
1. JSON: `런타임/검증/session_verify_<session_id>.json`
2. stdout: 사람용 요약 (PASS/FAIL + 경고 + 조치필요 + 다음 확인)
3. SESSION_RESUME.md: 구체적 백로그 자동 추가

### 백로그 작성 규칙
- 추상적 표현 금지 ("구조 개선", "검토" 등)
- 구체적 행동/대상/기준 포함
- 실행 가능한 단위로 분해

## 표준 스크립트

`scripts/session_end_verify.py`

사용:
```bash
python3 scripts/session_end_verify.py
```

## Integration

세션 종료 프로토콜:
1. 작업 완료
2. `session_end_verify.py` 실행
3. JSON 결과 저장 + 사람용 요약 확인
4. SESSION_RESUME.md 백로그 검토
5. 세션 종료

이 루프는 turn-by-turn ad-hoc 생성 패턴을 완전히 제거한다.
