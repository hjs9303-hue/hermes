# Cron Failure Classification ABC

## Trigger
cron 잡이 연속으로 error 상태일 때, 같은 runner 구조라는 이유로 공통 원인을 추정하기 전에 사용한다.

## 분류 기준

### A: import/환경 계층
- 증상: `ModuleNotFoundError`, `ImportError`, venv 누락
- 검증: `python3 -c "import <module>"`
- 교정 대상: venv dependency, wrapper python 경로

### B: 데이터/분석 계층
- 증상: fetch/analysis timeout, network 대기, API 제한
- 검증: 심볼별 fetch 시간 측정, 전체 main() 실행 시간
- 교정 대상: 타임아웃 설정, 재시도 로직, 호출 빈도

### C: DB/인프라 계층
- 증상: `password authentication failed`, `connection refused`, schema 오류
- 검증: `psql` 직접 연결, `pg_hba.conf` 확인, 컨테이너 env 확인
- 교정 대상: DATABASE_URL, role password, pg_hba 인증 방식

## 절차
1. 샘플 1개 직접 실행 → A 계층 통과 확인
2. 전체 실행 시간 측정 → B 계층 여부 확인
3. DB 연결 직접 테스트 → C 계층 여부 확인
4. 각 계층별로 개별 교정, 공통 원인 추정은 실측 후에만 허용

## Evidence 템플릿
```yaml
runner:
  name: <cron name>
python:
  executable: <path>
venv: <venv name>
dependency:
  <module>:
    installed: <version>
result: PASS|FAIL
failure_layer: A|B|C
```
