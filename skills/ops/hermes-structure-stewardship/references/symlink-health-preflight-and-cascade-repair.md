# Symlink Health Preflight and Cascade Repair

## When to use
Before any bulk symlink migration, governance cleanup, or structural refactor.

## Preflight scan
```bash
find /home/fred9303/.hermes -type l -printf '%p -> %l\n' | sort > /tmp/symlinks.txt
python3 -c "
from pathlib import Path
import os
for p in open('/tmp/symlinks.txt'):
  p=p.strip()
  if not p: continue
  path=Path(p.split(' -> ')[0])
  try:
    r=path.resolve()
    print(p, 'ok' if r.exists() else 'broken', 'self' if str(path)==str(r) else '')
  except Exception:
    print(p, 'broken')
"
```

## Self-ref symlink
- Symptom: `readlink /path/link` returns `/path/link`
- Fix: `rm /path/link && ln -s <canonical_target> /path/link`

## Missing canonical cascade
- Symptom: multiple broken symlinks all pointing to the same missing file
- Fix: restore canonical target file first, then rebuild symlinks

## Quarantine exception
broken symlinks inside `governance/verification/quarantine/` are expected and must not block migration.
