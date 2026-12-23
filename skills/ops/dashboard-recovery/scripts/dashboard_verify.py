#!/usr/bin/env python3
"""Quick dashboard pipeline verification probe.

Runs the checks from dashboard-recovery's verification protocol and prints PASS/FAIL.
No external dependencies beyond stdlib.
"""

import json
import urllib.request
import subprocess
import sys

URLS = [
    ('latest_json', 'http://127.0.0.1:8082/data/latest.json?t=1'),
    ('page', 'http://127.0.0.1:8082/'),
]


def check(url_name, url, expect_json=False):
    try:
        req = urllib.request.Request(url, headers={'User-Agent': 'dashboard-probe'})
        with urllib.request.urlopen(req, timeout=5) as r:
            body = r.read()
            ok = r.status == 200
            if expect_json:
                try:
                    obj = json.loads(body)
                    ok = ok and bool(obj.get('snapshot_timestamp')) and obj.get('health', {}).get('score', 0) > 0
                except Exception:
                    ok = False
            else:
                text = body.decode('utf-8', errors='replace')
                ok = ok and '/data/latest.json' in text
            return ok, f'{url_name}: status={r.status} len={len(body)} ok={ok}'
    except Exception as e:
        return False, f'{url_name}: ERR {e}'


def main():
    results = []

    # Service checks
    for unit in ['hermes-dashboard-web.service', 'dashboard-generate-latest.timer']:
        try:
            out = subprocess.check_output(['systemctl', '--user', 'is-active', unit], text=True).strip()
            results.append((out == 'active', f'{unit}: {out}'))
        except Exception as e:
            results.append((False, f'{unit}: ERR {e}'))

    # URL checks
    for name, url in URLS:
        ok, msg = check(name, url, expect_json=(name == 'latest_json'))
        results.append((ok, msg))

    all_pass = all(ok for ok, _ in results)
    for ok, msg in results:
        print(f'{"PASS" if ok else "FAIL"} {msg}')
    print('ALL_PASS' if all_pass else 'FAIL_PRESENT')
    sys.exit(0 if all_pass else 1)


if __name__ == '__main__':
    main()
