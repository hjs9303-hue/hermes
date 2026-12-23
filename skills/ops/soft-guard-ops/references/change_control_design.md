# Change Control v1 설계 노트

## 문제
- 여러 세션이 같은 governance 파일을 동시에 수정하면서 충돌이 발생.
- 변경 후에야 문제를 발견하고 사후 복구하는 구조.
- 변경 의도와 실행 기록이 분리되어 있음.

## 해결
- 변경 요청 생성 → 영향 분석 → 소프트 락 → 사용자 판단 → 실행 → evidence 기록 흐름.
- Hard Gate 아님. Warning만 생성하고 사용자가 판단.
- Gate 대상: SSOT 원본, Constitution, .env 등 핵심 파일만 차단.

## 운영 모드
- Phase 1: 관찰 모드. 모든 변경 기록, Warning만 표시.
- 나중에 반패턴 데이터가 쌓이면 Gate 승격.

## 첫 운영 테스트
- CHANGE_CONTROL_POLICY_v1.md 수정에 적용.
- impact_analyzer.py가 YAML 입력을 지원하도록 패치.
- evidence 정상 저장 확인.
