# Korean Output Rules for Governance Companion Script
Date: 2026-08-06

## 적용 범위
사용자에게 보이는 모든 텍스트:
- print 출력 메시지
- 사용자 오류/안내 문구
- 사용법 도움말

## 금지
- 영어 단독 사용: ABORT, BLOCKED, EXECUTED, Usage, invalid destinations 등
- 직역투/번역투 금지: "실행 완료되었습니다", "확인되었습니다" 등

## 허용
- 코드 내부 키/변수/파일명: 그대로 유지
- JSON 키: 증거 파일 호환성 위해 그대로 유지
- 디렉터리 경로: 실제 경로라 변경 불가
- 함수/변수명: import 호환성 위해 그대로 유지

## 교정 예시
- ABORT: 차단된 계획 → 중단: 차단된 계획
- BLOCKED: invalid destinations → 차단: 허용되지 않은 목적지
- EXECUTED: ... operations → 실행 완료: ... 건 처리
- Usage: → 사용법:
- broken_symlink → 깨진 심링크
- destination_exists → 목적지가 이미 존재
