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
# governance-audit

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

### 정본 후보
- `governance/HERMES_EFFICIENCY_AUDIT_20.md`
- `governance/audit/ARCHITECTURAL_DRIFT_AUDIT_v1.0_2026-07-28.md`
- `governance/audit/ASSET_AUDIT_REPORT_20260728.md`
- `governance/audit/DR_AUDIT_REPORT_20260729.md`
- `governance/audit/FMEA_ANALYSIS.md`



### 조사 방법
- 파일 존재 확인: `test -f governance/HERMES_EFFICIENCY_AUDIT_20.md`
- 파일 존재 확인: `test -f governance/audit/ARCHITECTURAL_DRIFT_AUDIT_v1.0_2026-07-28.md`
- 파일 존재 확인: `test -f governance/audit/ASSET_AUDIT_REPORT_20260728.md`
- 파일 존재 확인: `test -f governance/audit/DR_AUDIT_REPORT_20260729.md`
- 파일 존재 확인: `test -f governance/audit/FMEA_ANALYSIS.md`
- 실제 운영 코드에서 참조 여부: `grep -R`로 호출부 검색
- 프로세스/서비스에서 실제 사용 여부 확인: `systemctl show <unit> -p Environment`, `lsof`
## related_skills
- v2-structure-audit
- v2-safe-structural-transition
- v2-operational-readiness
- v2-migration-playbook
- v2-migration-impact-analysis