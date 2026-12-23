# 실행 연동 패턴 참조

> 이 문서는 session-specific learning 이 아니라, 실행 연동 표준의 condensed knowledge bank 다.
> 규칙이 문서로만 남는 것을 막기 위해 실제 코드/등록과 연결하는 패턴을 기록한다.

## 1. Enforcement Registry

모든 강제 규칙은 `governance/runtime/enforcement_registry.json`에 등록한다.

필드:
- `rule_id`: 대문자 스네이크
- `level`: `warn` 또는 `error`
- `script_path`: 실제 실행 스크립트
- `last_check`: 마지막 실행 ISO8601
- `total_checks`, `failures`: 운영 데이터

level 정책:
- `warn`으로 시작
- 7일 운영 데이터 수집 후 `error`로 승격 검토
- 승격 조건: 오탐률 < 10%, 실제 위험 감지 사례 존재, 복구 절차 존재

## 2. 신규 스크립트 필수 테스트

신규 거버넌스 스크립트는 두 환경에서 모두 테스트:

```bash
# 글로벌
cd /home/fred9303/.hermes && python3 governance/scripts/<script>.py ...

# profile-local
HERMES_HOME=/home/fred9303/.hermes/profiles/supervisor_bot python3 governance/scripts/<script>.py ...
```

한쪽만 테스트하면 `no_registry`, `path_not_found` 같은 조용한 실패가 발생한다.

## 3. HERMES_HOME 해상 규칙

거버넌스 스크립트 상단:

```python
HERMES_HOME = Path(os.environ.get("HERMES_HOME", Path.home() / ".hermes"))
GLOBAL_HOME = Path.home() / ".hermes"
PROFILE_HOME = HERMES_HOME

if (PROFILE_HOME / "governance" / "module_registry.yaml").exists():
    GOVERNANCE_ROOT = PROFILE_HOME
elif (GLOBAL_HOME / "governance" / "module_registry.yaml").exists():
    GOVERNANCE_ROOT = GLOBAL_HOME
else:
    GOVERNANCE_ROOT = GLOBAL_HOME
```

## 4. 구현 완료 정의

```
규칙 문서 생성
    ↓
실행 강제 코드 생성
    ↓
Enforcement Registry 등록
    ↓
런타임 검증
    ↓
운영 데이터 축적
```

규칙 문서만 추가하는 것은 완료 처리하지 않는다.
