# 2026-09-02 크론 5년 유지 구조 원점 회고

## 전후 비교
- 전: 상태값(`last_status`) 신뢰, 수동 추적, 건강점수 47.6/100
- 후: jobs.json SSOT → cron_wrapper.sh 표준 실행 → evidence 자동 수집, 건강점수 86.8/100

## 핵심 교정
1. `runtime_path_verify.py` keyword 필터 → jobs.json SSOT 필터로 변경
   - 시스템d false positive 제거
   - 크론 관련 unit만 검사
2. `meta_loop_verify.py` exit code 수정
   - ALL_OK/CRON_OK → exit 0
   - ISSUES_FOUND → exit 1
3. `telegram_chart_handler.py` 깨진 함수 복원
   - `_extract_past_judgments` 함수 내부에 잘못 삽입된 모듈 독스트링 제거
   - IndentationError 해결, `analysis.technical` 임포트 가능

## 재발 방지 패턴
- evidence 기반 운영: 상태값 신뢰 금지, 실제 실행 증거로 판단
- systemd 이슈와 크론 이슈는 별도 경로로 분리
- 다음 세션 진입점: evidence 디렉토리만 확인하면 전체 상태 파악 가능

## 5년 유지 구조
- 단일 진실점(SSOT): jobs.json
- 최소 부품: wrapper + 2개 검증 스크립트 + 1개 유지보수 루프
- 자가복구 + 자가진단 표준화
