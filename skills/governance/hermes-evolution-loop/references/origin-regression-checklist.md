# Origin Regression Checklist

원점회귀 검토용 체크리스트. 세션 종료 전 모든 운영 부품을 이 체크리스트로 검증한다.

## 대상 파일 자동 탐지

```bash
find governance -type f \( -name "*.py" -o -name "*.sh" \) | sort
```

## 체크리스트

| 파일 | 경로 계산 | 데이터 소스 | 저장 경로 | 런타임 검증 | 비고 |
|------|----------|------------|----------|------------|------|
| | | | | | |

## 검사 항목 상세

### 1. 경로 계산 오류
- `readlink -f <file>`로 실제 depth 확인
- `PROFILE_ROOT`가 실제 profile 루트를 가리키는지 확인
- `parents[N]` 값이 실제 depth와 일치하는지 확인
- 잘못된 경우 즉시 수정 + 동일 패턴 규칙 추가

### 2. 데이터 소스 오류
- 정적 테스트 데이터 사용 여부 확인
- 실제 운영 데이터 경로 사용 여부 확인
- `/tmp/` 또는 하드코딩 데이터 사용 금지
- 실제 데이터 파일 경로로 변경

### 3. 저장 경로 오류
- evidence/결과가 의도한 디렉터리에 저장되는지 확인
- 단일 저장 원칙 적용: 운영 데이터는 `runtime/evidence/`만 사용
- `governance/` 아래에는 최신 결과 파일만 유지
- 중복 저장 금지

### 4. 런타임 검증
- 각 컴포넌트 직접 실행
- exit code 0 확인
- 예상 출력/결과 파일 생성 확인
- 실패 시 원인 분석 후 수정

### 5. 교정
- 발견 오류 즉시 수정
- 동일 패턴은 규칙으로 추가
- 수정 후 재검증

### 6. 미흡 항목 백로그
- 미흡 항목은 다음 세션에 `[원점회귀 미흡]`으로 등록
- 우선순위와 활성화 조건 명시

## 최소 부품 사용

원점회귀 검증은 아래 3개 최소 부품을 사용한다.

- `common_path.py`: PROFILE_ROOT/GOVERNANCE_DIR/RUNTIME_DIR/EVIDENCE_DIR 기준점
- `file_creation_verify.py`: evidence/governance/profile-local 경로 생성 전 검증
- `session_end_verify.py`: 13개 자동 검증 실행

규칙: 새 운영 파일 생성 시 `file_creation_verify`로 경로를 검증하고, 세션 종료 전 `session_end_verify.py`를 반드시 실행한다.

## 자동화

```bash
python3 session_end_verify.py
```

exit 0 = PASS. 실패 항목은 즉시 교정 후 재실행.

## 참고
- `hermes-evolution-loop` Phase: origin_regression_review
- 관련 규칙: `patch-discipline` RULE-PD05, `hermes-path-드리프트-discipline` Core Principle 1
- 참조: `references/cron-lifecycle-classification.md`
