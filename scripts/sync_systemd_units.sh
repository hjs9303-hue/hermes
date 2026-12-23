#!/usr/bin/env bash
set -euo pipefail

# sync_systemd_units.sh — runtime registry ↔ systemd unit 동기화
# 용도: runtime/registry/runtime_registry.yaml의 lifecycle section을 보고
#       systemd --user 유닛 존재 여부/활성화 상태를 검증/보고.
# 주의: 이 스크립트는 enable/disable/start/stop을 하지 않는다.
#       검증만 하고, 운영자가 수동으로 적용한다.

RUNTIME_REGISTRY="${HERMES_HOME:-$HOME/.hermes}/runtime/registry/runtime_registry.yaml"
SYSTEMD_USER="$HOME/.config/systemd/user"

if [ ! -f "$RUNTIME_REGISTRY" ]; then
 echo "MISSING_RUNTIME_REGISTRY=$RUNTIME_REGISTRY"
 exit 2
fi

if [ ! -d "$SYSTEMD_USER" ]; then
 echo "MISSING_SYSTEMD_USER_DIR=$SYSTEMD_USER"
 exit 2
fi

python3 - <<'PY'
import sys, yaml
from pathlib import Path
import os

registry_path = os.environ.get('RUNTIME_REGISTRY') or str(Path.home() / '.hermes' / 'runtime' / 'registry' / 'runtime_registry.yaml')
systemd_user = os.environ.get('SYSTEMD_USER') or str(Path.home() / '.config' / 'systemd' / 'user')

registry = Path(registry_path)
systemd = Path(systemd_user)

try:
 d = yaml.safe_load(registry.read_text(encoding='utf-8'))
except Exception as e:
 print(f'REGISTRY_PARSE_FAIL={e}')
 sys.exit(2)

lifecycle = d.get('lifecycle', {})
units = lifecycle.get('units', [])
print(f'REGISTRY_UNITS={len(units)}')

existing = {p.name for p in systemd.glob('hermes-gateway-*.service') if p.is_file()}
print(f'SYSTEMD_UNITS={len(existing)}')

registry_only = []
unit_only = []
common = []

for u in units:
 name = u.get('name')
 if not name:
  continue
 if name in existing:
  common.append(name)
 else:
  registry_only.append(name)

for name in existing:
 # skip generic hermes-gateway.service
 if name == 'hermes-gateway.service':
  continue
 if name not in [u.get('name') for u in units]:
  unit_only.append(name)

print(f'COMMON_UNITS={len(common)}')
if common:
 print('COMMON=' + ','.join(common))
print(f'REGISTRY_ONLY={len(registry_only)}')
if registry_only:
 print('REGISTRY_ONLY_LIST=' + ','.join(registry_only))
print(f'UNIT_ONLY={len(unit_only)}')
if unit_only:
 print('UNIT_ONLY_LIST=' + ','.join(unit_only))

if registry_only:
 print('SYNC_ACTION_NEEDED=create_units')
 sys.exit(3)
else:
 print('SYNC_ACTION_NEEDED=none')
 sys.exit(0)
PY