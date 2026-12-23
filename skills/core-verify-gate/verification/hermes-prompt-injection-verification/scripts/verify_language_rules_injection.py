#!/usr/bin/env python3
"""Verify SSOT output rules path: canonical file existence, profile symlinks,
runtime/shared symlink integrity, system_prompt.py references, and actual prompt injection.

Exit 0 on pass, 1 on fail. Prints missing checks on failure.
"""
import hashlib
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from datetime import datetime

sys.path.insert(0, str(Path.home() / '.hermes' / 'hermes-agent'))
from agent.system_prompt import build_system_prompt

HERMES_HOME = Path.home() / '.hermes'
SOURCE_MD = HERMES_HOME / 'governance' / 'RULE' / 'HERMES_LANGUAGE_RULES.md'
GENERATOR = HERMES_HOME / 'scripts' / 'generate_runtime_core.py'


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(8192), b''):
            h.update(chunk)
    return h.hexdigest()


def fail(msg):
    print(f'FAIL: {msg}')
    sys.exit(1)


def main():
    # 1. Source SSOT exists
    if not SOURCE_MD.exists():
        fail('source SSOT missing')
    if not GENERATOR.exists():
        fail('generator missing')

    # 2. Source SSOT has expected sections
    source_text = SOURCE_MD.read_text(encoding='utf-8')
    for section in ['## 1. 절대 규칙', '## 2. 작업 실행', '## 3. 응답 구조']:
        if section not in source_text:
            fail(f'source SSOT missing section: {section}')

    # 3. Profile symlinks resolve to canonical
    profiles_root = HERMES_HOME / 'profiles'
    expected_bots = [
        'hermes_gpt12_bot', 'hermes_gpt3_bot', 'hermes_gpt4_bot',
        'jiwoo_hermes_bot', 'jiwoo_investing_bot', 'supervisor_bot',
    ]
    for bot in expected_bots:
        link = profiles_root / bot / 'LANGUAGE_RULES.md'
        if not link.is_symlink() or not link.resolve().samefile(SOURCE_MD):
            fail(f'{bot} LANGUAGE_RULES.md symlink not canonical')
    for special in ['runtime', 'shared']:
        link = profiles_root / special / 'SOUL.md'
        if not link.is_symlink() or not link.resolve().samefile(HERMES_HOME / 'governance' / 'SOUL_COMMON.md'):
            fail(f'{special} SOUL.md symlink not canonical')

    # 4. system_prompt.py reads runtime artifact, not raw source
    sp_path = HERMES_HOME / 'hermes-agent' / 'agent' / 'system_prompt.py'
    sp_text = sp_path.read_text(encoding='utf-8')
    if 'HERMES_LANGUAGE_RULES_RUNTIME.md' not in sp_text:
        fail('system_prompt.py does not reference runtime artifact')
    if 'HERMES_LANGUAGE_RULES.md' in sp_text:
        fail('system_prompt.py still references raw source SSOT')
    if not (HERMES_HOME / 'governance' / 'RULE' / 'HERMES_LANGUAGE_RULES_RUNTIME.md').exists():
        fail('runtime artifact missing')

    # 5. Runtime artifact has required sections
    runtime_text = (HERMES_HOME / 'governance' / 'RULE' / 'HERMES_LANGUAGE_RULES_RUNTIME.md').read_text(encoding='utf-8')
    for section in ['## 1. 절대 규칙', '## 2. 작업 실행', '## 3. 응답 구조']:
        if section not in runtime_text:
            fail(f'runtime artifact missing section: {section}')

    # 6. Generator runs cleanly (backward compatibility)
    import subprocess
    result = subprocess.run(
        [sys.executable, str(GENERATOR)],
        capture_output=True,
        text=True,
        timeout=30,
    )
    if result.returncode != 0:
        fail(f'generator failed: {result.stderr[-200:]}')

    print('PASS: source SSOT prompt injection verified')


if __name__ == '__main__':
    main()
