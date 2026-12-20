유형: area
상태: 확정
검증상태: 미검증
마지막검증일: 2026-08-30
재검증조건: []
다음행동: ""
근거: []
영향: []
관련조사: []
관련의사결정: []
관련문제사건:


## 상태: 미확인
# governance-adr

## 진행 규약
## 진행 규약
- 조사목표: 조사 대상 상태 확인
- 현재이정표: 이정표 1: 기본 실측 (판정: 진행중)
- 통과기준: 실제 코드/환경과 대조 완료
- 현재판단: 초기 진입
- 다음행동: 실제 실행 경로 확인
- 종료조건: 원인 확정 또는 정상 확인

종료 규칙: 현재 이정표의 통과기준을 충족하지 못했다면 종료하지 않는다. 통과기준을 충족했고 더 이상 남은 이정표가 없으며 종료조건을 충족하면 조사를 종료한다.
## 마지검증: 2026-08-15
## 조사 세션: canonical_scan_20260815

### 정본 후보 디렉토리
- `governance/adr/`


### 조사 방법
- 디렉토리 내 파일 목록: `find governance/adr -maxdepth 1 -type f`
- 실제 실행 경로 확인: 운영 코드/설정에서 `governance/adr/` 하위 파일 직접 참조 여부
- 프로세스/서비스 로드 경로 확인: `systemctl show <unit> -p Environment`, `grep -R "governance/adr" /home/fred9303/.hermes`
### 비고
- 정본 후보가 단일 파일 경로에서 디렉토리로 변경됨. 내부 파일들은 개별 정본 후보 아님.
## related_skills
- research-paper-writing
- claude-code
- v2-strangler-profile-consolidation
- v2-evidence-based-operations
- skill-integration-integrity-audit