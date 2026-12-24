#!/usr/bin/env python3
"""최근 로그 10개(최신 수정순)의 꼬리만 읽어 반복 오류 후보를 집계한다.

261224: 로그 전체를 read_text()로 읽고 알파벳순 첫 10개만 보던 것을
  (1) 최신 mtime 순 10개 + (2) 파일 끝 32KB만 seek 로 읽도록 바꿨다.
  큰 로그(수 MB)가 끼면 스캐너 CPU가 튀어 L6 성능 래칫이 오탐 경고를 냈다.
"""
import collections, os, re

TAIL_BYTES = 32768
LOGS = '/home/fred9303/.hermes/logs'
OUT = '/home/fred9303/.hermes/state/recurring_error_candidates.txt'
KEYS = ('ERROR', 'Error', 'Exception', 'failed', 'Timeout')
counts = collections.Counter()
try:
    _cand = []
    for _n in os.listdir(LOGS):
        if _n.endswith('.log'):
            _p = os.path.join(LOGS, _n)
            try:
                _cand.append((os.stat(_p).st_mtime, _p))
            except OSError:
                pass
    _cand.sort(reverse=True)
    files = [p for _, p in _cand[:10]]
except Exception:
    files = []
for f in files:
    try:
        sz = os.path.getsize(f)
        with open(f, 'rb') as fh:
            if sz > TAIL_BYTES:
                fh.seek(sz - TAIL_BYTES)
            data = fh.read().decode('utf-8', errors='ignore')
    except Exception:
        continue
    for line in data.splitlines()[-80:]:
        if any(k in line for k in KEYS):
            counts[re.sub(r'\d+', 'N', line.strip())[:70]] += 1

top = [(k, v) for k, v in counts.most_common(5) if v >= 2]
try:
    with open(OUT, 'w', encoding='utf-8') as _o:
        _o.write('\n'.join(f"{v}x | {k}" for k, v in top) or "NO_RECURRING_ERRORS")
except Exception:
    pass
print(f"SCANNER_OK candidates={len(top)}")
