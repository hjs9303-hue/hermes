# 실행 경로 게이트 배선 검증 패턴 (2026-10-31)

## 문제 상황

진단용 도구로만 존재하는 게이트가 실제 런타임 실행 경로에 배선되지 않은 구조적 드리프트가 발견됨.

### 구체적 사례: 전략 계약 게이트

| 구성요소 | 상태 |
|----------|------|
| 게이트 구현 | `scripts/strategy_contract_gate.py` - 검증 완료 (6/6 테스트 통과) |
| 실제 계약 | `runtime/contracts/infinite-buying-v4-normal.yaml` - `status: verified`, 게이트 PASS |
| 진단 호출 | `scripts/long_term_compounding_audit.py`에서만 호출됨 |
| **런타임 실행 경로 호출** | **누락** - HXL loop, paper_trader.execute(), news_consumer_v2 어디에도 없음 |

### 영향

- `handoff.json`의 `active_strategy: unassigned` 상태에서 전략 의존 작업이 차단되어야 하나, 실제 실행 경로는 게이트를 거치지 않고 바로 실행됨
- 진단 시점과 실행 시점의 상태가 다름 → "검증된 것 같으나 실제로는 보호되지 않음"

## 검증 패턴: 실행 경로 게이트 배선 확인

모든 진단/보호 게이트에 대해 다음을 **런타임 검증 루프**에 포함해야 함:

```python
# 패턴: 게이트가 실제 실행 경로에서 호출되는지 확인
def verify_gate_wiring(gate_module: str, execution_paths: list[str]) -> dict:
    """
    게이트 모듈이 지정된 실행 경로 파일들에서 import/호출되는지 확인
    """
    findings = []
    for path_str in execution_paths:
        path = Path(path_str)
        if not path.exists():
            findings.append(f"path_missing:{path_str}")
            continue
        content = path.read_text(encoding="utf-8")
        # import 문 또는 직접 호출 확인
        if gate_module not in content and gate_module.replace("_", ".") not in content:
            findings.append(f"gate_not_wired:{path_str}")
    return {
        "gate": gate_module,
        "checked_paths": execution_paths,
        "ok": len(findings) == 0,
        "findings": findings
    }
```

### 적용 대상 게이트 (2026-10-31 기준)

| 게이트 | 모듈 | 확인할 실행 경로 |
|--------|------|-----------------|
| 전략 계약 게이트 | `scripts.strategy_contract_gate` | `libs/core/hxl_loop.py`, `libs/core/paper_trader.py`, `libs/core/news_consumer_v2.py` |
| 승인 토큰 게이트 | `libs.core.approval_token.ApprovalToken.validate` | `libs/core/paper_trader.py` (이미 배선됨) |
| 세션 시작 검증 | `scripts/session_start_check.py` | cron 진입점, 수동 실행 |

## 드리프트 감지 규칙 확장

기존 드리프트 감지 규칙에 다음 추가:

- **진단 도구와 실행 경로의 게이트 배선 불일치**: 진단 스크립트에서만 게이트를 호출하고, 실제 실행 경로에서는 호출하지 않는 경우
- **handoff의 active_strategy 상태와 실행 경로의 보호 로직 불일치**: handoff는 `unassigned`로 차단을 선언하나, 실행 경로는 게이트를 확인하지 않음
- **게이트 테스트 통과를 런타임 보호로 착각**: 단위/통합 테스트가 통과해도 실행 경로에 배선되지 않으면 보호 효과 없음

## 수정 워크플로

1. **영향도 조사**: 게이트가 호출되어야 할 모든 실행 경로 식별 (grep으로 import/호출 확인)
2. **5Why**: 왜 진단에서만 호출되고 실행 경로엔 없는가? → "게이트를 라이브러리 함수로 노출만 하고 배선 안 함"
3. **최소 배선**: 각 실행 경로 진입점에 게이트 호출 추가
4. **런타임 검증**: 실제 실행 시 게이트가 작동하는지 확인 (unassigned 상태에서 실행 차단 확인)
5. **회귀 방지**: `runtime_structure_verify.py`에 게이트 배선 검증 추가

## 회귀 방지: runtime_structure_verify.py 확장 항목

```python
# 실행 경로 게이트 배선 검증
GATE_WIRING_CHECKS = [
    {
        "gate": "strategy_contract_gate",
        "module": "scripts.strategy_contract_gate",
        "execution_paths": [
            "libs/core/hxl_loop.py",
            "libs/core/paper_trader.py", 
            "libs/core/news_consumer_v2.py"
        ]
    },
    # 향후 게이트 추가 시 여기에 등록
]

def verify_gate_wiring() -> list[str]:
    issues = []
    for check in GATE_WIRING_CHECKS:
        result = verify_gate_wiring(check["module"], check["execution_paths"])
        if not result["ok"]:
            issues.extend(result["findings"])
    return issues
```

## 교훈

> **"테스트가 통과하는 것과 런타임에서 보호되는 것은 다르다."**

진단 도구(감사, 헬스체크, 게이트 검증)는 **실행 경로에 배선된 뒤에야** 의미를 가진다. 배선되지 않은 게이트는 "문서화된 의도"일 뿐 실제 보호 장치가 아니다.

이 패턴은 모든 보호 게이트(승인, 전략, 세션, 리소스 한도 등)에 공통 적용된다.