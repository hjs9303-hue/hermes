#!/usr/bin/env python3
"""투자 스크립트 task 이름이 providers.yaml의 tasks 섹션과 일치하는지 검증."""
import re, sys
from pathlib import Path

ROOT = Path('/home/fred9303/.hermes')
PROVIDERS = ROOT / 'config/providers.yaml'
SCRIPTS = [
    ROOT / 'scripts/investment/nas_investment_image_pipeline.py',
    ROOT / 'scripts/investment/nas_investment_chart_pipeline.py',
    ROOT / 'scripts/investment/investment_replay.py',
]

# providers.yaml의 tasks 섹션에서 task 이름 추출
in_tasks = False
valid_tasks = set()
for line in PROVIDERS.read_text().splitlines():
    stripped = line.rstrip()
    if stripped == 'tasks:' or stripped.endswith(':') and re.match(r'^  tasks:', stripped):
        in_tasks = True
        continue
    if in_tasks:
        # 상위 들여쓰기로 돌아가면 tasks 섹션 종료
        if stripped and not stripped.startswith('    ') and not stripped.startswith('#'):
            break
        m = re.match(r'^    (\w+):', stripped)
        if m:
            valid_tasks.add(m.group(1))

print(f'providers.yaml tasks: {sorted(valid_tasks)}')

errors = []
for script in SCRIPTS:
    if not script.exists():
        continue
    for i, line in enumerate(script.read_text().splitlines(), 1):
        m = re.search(r"task=['\"]([^'\"]+)['\"]", line)
        if m and m.group(1) not in valid_tasks:
            errors.append(f'{script}:{i}: task={m.group(1)} (not in providers.yaml tasks)')

if errors:
    print('MISMATCH:')
    for e in errors:
        print(f'  {e}')
    sys.exit(1)
else:
    print('OK: all task names match providers.yaml tasks')
    sys.exit(0)
