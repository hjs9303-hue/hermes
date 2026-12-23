# 2026-08-07 quarantine self-symlink loop fix

## 문제
`/home/fred9303/.hermes/governance/quarantine` 심링크가 자기 자신을 가리키는 self-ref 상태가 반복됐다.
- `readlink governance/quarantine` -> `/home/fred9303/.hermes/governance/quarantine`
- `readlink -f governance/quarantine` -> `/home/fred9303/.hermes/governance/governance/quarantine` (broken)

## 원인
canonical quarantine target이 `runtime/quarantine`과 `governance/quarantine` 사이를 반복 변경하면서
심링크가 자기 자신을 가리키는 상태가 생성됐다.

## 해결
1. canonical quarantine 정책 고정: `/home/fred9303/.hermes/runtime/quarantine`
2. `/home/fred9303/.hermes/governance/quarantine` 은 alias 심링크로만 사용
3. 모든 profile-local quarantine 은 `governance/quarantine` alias 심링크를 가리킴
4. `runtime/quarantine` 직접 참조 금지

## 검증 패턴
```python
import os
from pathlib import Path
canon = Path('/home/fred9303/.hermes/governance/quarantine')
assert canon.exists() and canon.is_symlink() and os.path.exists(os.path.realpath(canon))
for p in Path('/home/fred9303/.hermes/profiles').glob('*/governance/quarantine'):
    assert p.is_symlink() and os.readlink(str(p)) == str(canon) and os.path.exists(os.path.realpath(p))
```

## 교훈
- quarantine canonical target을 반복 변경하면 profile-local 심링크가 연쇄 깨진다.
- self-ref 심링크는 `readlink == path` 일 때 탐지.
- `readlink -f` 결과가 `governance/governance/...` 이면 self-ref 상태.
