#!/usr/bin/env python3
"""
Experience Lifecycle Manager — 경험 데이터의 품질과 신선도를 관리.

상태: NEW → VALIDATED → TRUSTED → STALE → ARCHIVED

자동 판단 규칙:
 - outcome 없음 → NEW
 - outcome 1회 + accurate → VALIDATED
 - outcome 3회 이상 + 정확도 >= 80% → TRUSTED
 - 30일 경과 + 사용량 적음 → STALE
 - 90일 경과 → ARCHIVED

사용:
  experience_lifecycle.py status [--trace_id TRACE-004]
  experience_lifecycle.py refresh
  experience_lifecycle.py stats
  experience_lifecycle.py archive
"""
import json, sys
from pathlib import Path
from datetime import datetime, timezone

HERMES = Path('/home/fred9303/.hermes')
DECISIONS_DIR = HERMES / 'governance' / 'decisions'
CALIBRATION_PATH = DECISIONS_DIR / 'calibration.jsonl'
EXPERIENCE_PATH = HERMES / 'governance' / 'experience' / 'experience_index.jsonl'

def _now():
    return datetime.now(timezone.utc)

def _days_since(iso_str):
    try:
        dt = datetime.fromisoformat(iso_str.replace('Z', '+00:00'))
        return (_now() - dt).days
    except Exception:
        return 999

def _load_jsonl(path):
    if not path.exists():
        return []
    return [json.loads(l) for l in path.read_text().splitlines() if l.strip()]

def _load_trace(trace_id):
    path = DECISIONS_DIR / f'{trace_id}.json'
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text())
    except Exception:
        return None

def _quality_score(entry):
    trace_id = entry.get('trace_id', '')
    trace = _load_trace(trace_id) or {}
    created_at = trace.get('created_at', entry.get('created_at', ''))
    days = _days_since(created_at)
    freshness = 100 if days <= 7 else (50 if days <= 30 else 0)

    outcome = trace.get('outcome') or entry.get('actual', {})
    outcome_verified = 100 if outcome and outcome.get('result') else 0

    calibrations = {d.get('trace_id'): d for d in _load_jsonl(CALIBRATION_PATH)}
    cal = calibrations.get(trace_id)
    cal_accurate = 100 if cal and cal.get('accurate') is True else (50 if cal and cal.get('accurate') is False else 0)

    overrides = [d for d in _load_jsonl(DECISIONS_DIR / 'human_overrides.jsonl') if d.get('trace_id') == trace_id]
    override_score = 100 if not overrides else 50

    confidence = int(freshness * 0.25 + outcome_verified * 0.25 + cal_accurate * 0.30 + override_score * 0.20)

    if confidence >= 80:
        quality = 'high'
    elif confidence >= 50:
        quality = 'medium'
    else:
        quality = 'low'
    return confidence, quality, days

def _status(entry, confidence, quality, days):
    actual = entry.get('actual') or {}
    outcome = actual.get('result')
    if not outcome:
        return 'NEW'
    if confidence >= 80 and quality == 'high':
        return 'TRUSTED'
    if confidence >= 50 and quality in ('medium', 'high'):
        return 'VALIDATED'
    if days > 90:
        return 'ARCHIVED'
    if days > 30:
        return 'STALE'
    return 'VALIDATED'

def refresh():
    if not EXPERIENCE_PATH.exists():
        print('No experiences.')
        return
    updated = 0
    lines = []
    for line in EXPERIENCE_PATH.read_text().splitlines():
        try:
            e = json.loads(line)
            confidence, quality, days = _quality_score(e)
            status = _status(e, confidence, quality, days)
            e['quality'] = {
                'confidence': confidence,
                'quality': quality,
                'days_since': days,
                'status': status,
            }
            lines.append(json.dumps(e, ensure_ascii=False))
            updated += 1
        except Exception:
            pass
    EXPERIENCE_PATH.write_text('\n'.join(lines) + '\n')
    print(f'REFRESHED: {updated} experiences')

def status(args):
    trace_id = args.trace_id
    trace = _load_trace(trace_id)
    if not trace:
        print(f'TRACE_NOT_FOUND: {trace_id}')
        return
    entry = {'trace_id': trace_id, 'actual': trace.get('outcome', {})}
    confidence, quality, days = _quality_score(entry)
    status = _status(entry, confidence, quality, days)
    print(json.dumps({
        'trace_id': trace_id,
        'status': status,
        'confidence': confidence,
        'quality': quality,
        'days_since': days,
    }, indent=2, ensure_ascii=False))

def stats():
    if not EXPERIENCE_PATH.exists():
        print('No experiences.')
        return
    entries = []
    for line in EXPERIENCE_PATH.read_text().splitlines():
        try:
            e = json.loads(line)
            entries.append(e)
        except Exception:
            pass
    by_status = {}
    for e in entries:
        q = e.get('quality', {})
        s = q.get('status', 'NEW')
        by_status[s] = by_status.get(s, 0) + 1
    print(f'Total experiences: {len(entries)}')
    print(f'By status: {json.dumps(by_status)}')

def main():
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(1)
    cmd = sys.argv[1]
    if cmd == 'refresh':
        refresh()
    elif cmd == 'status':
        if len(sys.argv) < 3:
            print('usage: experience_lifecycle.py status <trace_id>')
            sys.exit(1)
        status(type('Args', (), {'trace_id': sys.argv[2]})())
    elif cmd == 'stats':
        stats()
    else:
        print(f'unknown: {cmd}')
        sys.exit(1)

if __name__ == '__main__':
    main()
