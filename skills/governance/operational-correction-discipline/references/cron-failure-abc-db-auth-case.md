# Cron Failure ABC + DB Auth Case

## Trigger
cron 잡 연속 실패 분석 중 공통 원인 추정을 하기 전에 사용한다.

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

## 2026-08-06 실제 사례: KPI/운영/Shadow 리포트 5개

### 증상
- `daily_operations_report.py`, `keyword_quality_report.py`, `shadow_diff_report.py`, `keyword_candidate_generator.py` 모두 `error`
- `shadow_review_queue.py`만 도움말 출력으로 정상
- `sqlalchemy.exc.OperationalError: password authentication failed for user "hermes"` 반복

### 분류 결과
- 공통 원인: **C 계층 DB 인증 실패**
- `.env` 기본값/컨테이너 env 불일치로 판단
- 개별 스크립트 패치 금지 → `.env`/인프라 계열 통일 필요

### 교정 우선순위
1. Docker 컨테이너 `hermes` role 실제 인증 정보 확인
2. `/opt/stacks/investment-os/.env`의 `DATABASE_URL` 갱신
3. 5개 크론 재실행 검증
4. `database-env-loader` 스킬 참조로 표준 패턴 적용
