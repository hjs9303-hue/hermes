# 2026-08-06 Session: Governance Script Path Utility Pattern

## Problem
원점 회고에서 governance 스크립트가 `Path(__file__).resolve().parents[2]`로 profile root를 계산하고 있었다. 파일 위치에 따라 깨지기 쉽고 같은 계산이 여러 파일에 분산되어 있었다.

## Fix
`~/.hermes/scripts/hermes_path_utils.py`를 단일 유틸리티로 사용한다.

```python
for _parent in Path(__file__).resolve().parents:
    if _parent.name == ".hermes":
        _scripts = _parent / "scripts"
        if _scripts.exists() and str(_scripts) not in sys.path:
            sys.path.insert(0, str(_scripts))
        break

from hermes_path_utils import get_profile_root, get_governance_dir, get_runtime_dir
PROFILE_ROOT = get_profile_root(__file__)
GOVERNANCE_DIR = get_governance_dir(__file__)
RUNTIME_DIR = get_runtime_dir(__file__)
```

## Lesson
- `import X as Y` 대신 `importlib.import_module("X")`로 모듈 충돌을 피한다.
- governance 스크립트는 반드시 `~/.hermes/scripts`를 `sys.path`에 추가한 뒤 `hermes_path_utils`를 import 한다.

## Evidence
- `get_profile_root()` PASS
- `prevention_gate.py --verify` PASS
- `change_executor.py create/execute` PASS
