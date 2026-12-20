#!/usr/bin/env python3
"""hq_secret_guard.py — 비밀값이 로그로 새는지, 스크립트가 금고를 우회하는지 본다.

2026-12-13 피클4 제안 5번의 첫 조각. 값은 절대 출력하지 않는다 —
"몇 번 나왔는지"만 센다. 실행은 토큰 0(LLM 안 씀).
"""
import glob
import json
import os
import re
import subprocess
import time
from pathlib import Path

HOME = os.path.expanduser('~')
SEC_DIRS = [
    f'{HOME}/.hermes/resources/secrets/telegram/bots',
    f'{HOME}/.hermes/registry/secrets',
]
OUT = Path(f'{HOME}/.hermes/hq/last_secret_check.json')
SCRIPTS = Path(f'{HOME}/.hermes/scripts')


def secret_files():
    out = []
    for d in SEC_DIRS:
        for f in glob.glob(f'{d}/*.secret'):
            out.append(f)
    return out


def journal_text(hours=24):
    try:
        r = subprocess.run(['journalctl', '--user', '--since', f'-{hours}h', '--no-pager', '-o', 'cat'],
                           capture_output=True, text=True, timeout=180)
        return r.stdout or ''
    except Exception:
        return ''


def main():
    text = journal_text()
    leaks = []
    for f in secret_files():
        try:
            val = open(f, encoding='utf-8', errors='replace').read().strip()
        except Exception:
            continue
        if len(val) < 12:
            continue
        n = text.count(val)
        if n:
            leaks.append({'key': os.path.basename(f), '곳': n})

    # 스크립트가 금고 파일을 직접 여는지(정본 경유 우회). 허용 목록만 뺀다.
    allowed = {'canonical_loader.py', 'telegram_sender.py', 'hq_secret_guard.py',
           'chart_telegram_sender.py', 'hermes_secrets.py', 'hq_truth.py'}
    direct = []
    for p in sorted(SCRIPTS.glob('*.py')):
        if '.bak' in p.name or p.name in allowed:
            continue
        try:
            t = p.read_text(encoding='utf-8', errors='replace')
        except Exception:
            continue
        if re.search(r'(registry|resources)/secrets', t):
            direct.append(p.name)

    # 봇 토큰 모양(숫자:35자)이 로그에 보이는지
    token_shape = len(re.findall(r'\b\d{8,10}:[A-Za-z0-9_-]{35}\b', text))

    result = {
        '시각': time.strftime('%Y-%m-%dT%H:%M:%S'),
        '비밀_값_노출': leaks,
        '금고_직접읽기_스크립트': direct,
        '로그의_토큰모양': token_shape,
        '감시한_비밀파일': len(secret_files()),
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
