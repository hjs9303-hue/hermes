#!/usr/bin/env python3
"""
Decision Trace Graph — 변경 결정의 전체 흐름을 추적.
Outcome → Calibration → Finding 자동 연결.

사용:
  decision_trace.py record --change_id CHG-001 --target <path> --operation <op> --rules <rules> --risk_score <0-100> --decision <allow|require_warning|ask_block> --reason <text>
  decision_trace.py outcome --trace_id TRACE-001 --result <success|degraded|failed|rollback_required> [--notes <text>]
  decision_trace.py list
  decision_trace.py calibrate --trace_id TRACE-001 --accurate <true|false|partial>
"""
import json, sys
from pathlib import Path
from datetime import datetime, timezone

HERMES = Path('/home/fred9303/.hermes')
DECISIONS_DIR = HERMES / 'governance' / 'decisions'
INDEX_PATH = DECISIONS_DIR / 'INDEX.json'
CALIBRATION_PATH = DECISIONS_DIR / 'calibration.jsonl'
HUMAN_OVERRIDES_PATH = DECISIONS_DIR / 'human_overrides.jsonl'

def _now():
    return datetime.now(timezone.utc).isoformat()

def _init():
    DECISIONS_DIR.mkdir(parents=True, exist_ok=True)

def _next_id():
    _init()
    if INDEX_PATH.exists():
        try:
            data = json.loads(INDEX_PATH.read_text())
            last = data.get('last_trace_id', '')
            if last:
                num = int(last.split('-')[-1]) + 1
                return f'TRACE-{num:03d}'
        except Exception:
            pass
    return 'TRACE-001'

def _update_index(trace_id):
    """INDEX.json에 trace_id 추가/갱신 (schema: decisions array + last_trace_id)."""
    _init()
    data = {'decisions': [], 'last_trace_id': trace_id}
    if INDEX_PATH.exists():
        try:
            existing = json.loads(INDEX_PATH.read_text())
            if isinstance(existing, dict):
                data['decisions'] = existing.get('decisions', [])
                data['last_trace_id'] = trace_id
        except Exception:
            pass
    if not any(isinstance(x, dict) and x.get('trace_id') == trace_id for x in data['decisions']):
        data['decisions'].append({'trace_id': trace_id})
    INDEX_PATH.write_text(json.dumps(data, indent=2, ensure_ascii=False))

class _Args:
    def __init__(self, **kwargs):
        for k, v in kwargs.items():
            setattr(self, k, v)


def record(change_id, target, operation, rules, risk_score, decision, reason):
    """Python API wrapper for decision_trace record."""
    args = _Args(
        change_id=change_id,
        target=target,
        operation=operation,
        rules=rules,
        risk_score=int(risk_score),
        decision=decision,
        reason=reason,
    )
    _record(args)


def outcome(trace_id, result, notes=''):
    """Python API wrapper for decision_trace outcome."""
    args = _Args(trace_id=trace_id, result=result, notes=notes)
    _outcome(args)


def _record(args):
    trace_id = _next_id()
    trace = {
        'id': trace_id,
        'created_at': _now(),
        'input': {
            'change_id': args.change_id,
            'target': args.target,
            'operation': args.operation,
        },
        'evidence': {},
        'rules': [r.strip() for r in (args.rules.split(',') if isinstance(args.rules, str) else args.rules) if r.strip()],
        'calculation': {
            'risk_score': args.risk_score,
        },
        'output': {
            'decision': args.decision,
            'reason': args.reason,
        },
        'outcome': None,
        'experience_influence': getattr(args, 'experience_influence', []) or [],
    }
    path = DECISIONS_DIR / f'{trace_id}.json'
    path.write_text(json.dumps(trace, indent=2, ensure_ascii=False))
    _update_index(trace_id)
    return trace_id

def outcome(args):
    _init()
    _outcome(args)


def _outcome(args):
    path = DECISIONS_DIR / f'{args.trace_id}.json'
    if not path.exists():
        print(f'NOT_FOUND: {args.trace_id}')
        sys.exit(1)
    trace = json.loads(path.read_text())
    trace['outcome'] = {
        'recorded_at': _now(),
        'result': args.result,
        'notes': args.notes or '',
        'post_snapshot': getattr(args, 'post_snapshot', '') or '',
        'regression': getattr(args, 'regression', '') == 'true',
        'unexpected_change': getattr(args, 'unexpected_change', '') == 'true',
    }
    path.write_text(json.dumps(trace, indent=2, ensure_ascii=False))
    print(f'OUTCOME: {args.trace_id} → {args.result}')

    # Calibration 자동 생성
    try:
        from calibration import record as record_cal
        record_cal(type('Args', (), {
            'trace_id': args.trace_id,
            'actual_result': args.result,
            'actual_risk_delta': None,
        })())
    except Exception:
        pass

    # Experience 자동 갱신
    try:
        from experience import build_index
        build_index()
        from experience_lifecycle import refresh as lifecycle_refresh
        lifecycle_refresh()
    except Exception:
        pass

    # failed/degraded → Finding 자동 생성
    if args.result in ('failed', 'degraded', 'rollback_required'):
        try:
            from finding import create as record_finding
            severity = 'high' if args.result == 'failed' else 'medium'
            record_finding(type('Args', (), {
                'type': 'prediction_miss',
                'source': 'decision_trace',
                'severity': severity,
                'detail': f"{args.trace_id}: predicted={trace['output']['decision']} actual={args.result} risk={trace['calculation']['risk_score']}",
            })())
        except Exception:
            pass

def list_traces(args=None):
    _init()
    if not INDEX_PATH.exists():
        print('No traces.')
        return
    try:
        data = json.loads(INDEX_PATH.read_text())
        ids = [x.get('id', '') for x in data.get('decisions', []) if isinstance(x, dict)]
    except Exception:
        ids = []
    for tid in ids:
        path = DECISIONS_DIR / f'{tid}.json'
        if not path.exists():
            continue
        try:
            t = json.loads(path.read_text())
            decision = t.get('output', {}).get('decision', '?')
            target = t.get('input', {}).get('target', '?')
            created = t.get('created_at', '?')[:19]
            print(f'{tid} | {created} | {decision} | {target}')
        except Exception:
            pass

def main():
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(1)
    cmd = sys.argv[1]
    if cmd == 'record':
        p = __import__('argparse').ArgumentParser()
        p.add_argument('--change_id', required=True)
        p.add_argument('--target', required=True)
        p.add_argument('--operation', required=True)
        p.add_argument('--rules', required=True)
        p.add_argument('--risk_score', required=True, type=int)
        p.add_argument('--decision', required=True)
        p.add_argument('--reason', required=True)
        _record(p.parse_args(sys.argv[2:]))
    elif cmd == 'outcome':
        p = __import__('argparse').ArgumentParser()
        p.add_argument('--trace_id', required=True)
        p.add_argument('--result', required=True)
        p.add_argument('--notes', default='')
        p.add_argument('--post_snapshot', default='')
        p.add_argument('--regression', default='')
        p.add_argument('--unexpected_change', default='')
        _outcome(p.parse_args(sys.argv[2:]))
    elif cmd == 'list':
        list_traces()
    else:
        print(f'unknown: {cmd}')
        sys.exit(1)

if __name__ == '__main__':
    main()
