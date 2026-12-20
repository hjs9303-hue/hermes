#!/usr/bin/env python3
"""
Experience Memory — 운영 경험 DB.
과거 변경·판단·결과를 통합 검색 가능한 형태로 저장.

사용:
  experience.py index [--rebuild]
  experience.py search --query "python core script change"
  experience.py search --target scripts/reality_gate.py
  experience.py search --type prediction_miss
  experience.py similar <trace_id>
"""
import json, sys, re
from pathlib import Path
from datetime import datetime, timezone

HERMES = Path('/home/fred9303/.hermes')
DECISIONS_DIR = HERMES / 'governance' / 'decisions'
CALIBRATION_PATH = DECISIONS_DIR / 'calibration.jsonl'
EXPERIENCE_PATH = HERMES / 'governance' / 'experience' / 'experience_index.jsonl'

def _now():
    return datetime.now(timezone.utc).isoformat()

def _init():
    EXPERIENCE_PATH.parent.mkdir(parents=True, exist_ok=True)

def _load_trace(trace_id):
    path = DECISIONS_DIR / f'{trace_id}.json'
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text())
    except Exception:
        return None

def _load_calibration():
    if not CALIBRATION_PATH.exists():
        return {}
    result = {}
    for line in CALIBRATION_PATH.read_text().splitlines():
        try:
            d = json.loads(line)
            result[d.get('trace_id')] = d
        except Exception:
            pass
    return result

def build_index():
    """모든 Decision Trace + Calibration + Outcome + Bootstrap 경험을 Experience로 통합."""
    _init()
    existing = []
    if EXPERIENCE_PATH.exists():
        existing = [l for l in EXPERIENCE_PATH.read_text().splitlines() if l.strip()]
    existing_ids = set()
    merged = []
    for line in existing:
        try:
            e = json.loads(line)
            tid = e.get('trace_id', '')
            if tid:
                existing_ids.add(tid)
                merged.append(e)
        except Exception:
            pass

    # 1. Bootstrap legacy experiences (INCIDENT/LESSON/DECISION/FINDING)
    try:
        from experience_bootstrap import convert_incident, convert_lesson, convert_finding, convert_decision
        from pathlib import Path as P2
        KNOWLEDGE = HERMES / 'governance' / 'knowledge'
        FINDINGS = HERMES / 'governance' / 'findings'
        converters = [
            (KNOWLEDGE.glob('INCIDENT/INCIDENT-*.md'), convert_incident),
            (KNOWLEDGE.glob('LESSON/LESSON-*.md'), convert_lesson),
            (FINDINGS.glob('OPEN/FIND-*.json'), convert_finding),
            (FINDINGS.glob('CLOSED/FIND-*.json'), convert_finding),
            (KNOWLEDGE.glob('DECISION/DECISION-*.md'), convert_decision),
        ]
        added = 0
        for paths, fn in converters:
            for p in paths:
                try:
                    e = fn(p)
                    if e and e.get('trace_id') not in existing_ids:
                        merged.append(e)
                        existing_ids.add(e['trace_id'])
                        added += 1
                except Exception:
                    pass
        if added:
            print(f'BOOTSTRAP_MERGE: {added} legacy experiences merged')
    except Exception:
        pass

    # 2. Decision Trace based entries
    traces = sorted(DECISIONS_DIR.glob('TRACE-*.json'))
    calibrations = _load_calibration()
    for path in traces:
        try:
            trace = json.loads(path.read_text())
            trace_id = trace.get('id', path.stem)
            if trace_id in existing_ids:
                continue
            cal = calibrations.get(trace_id, {})
            outcome = trace.get('outcome') or {}
            entry = {
                'trace_id': trace_id,
                'created_at': trace.get('created_at', ''),
                'change_type': _classify_change(trace.get('input', {}).get('target', '')),
                'target': trace.get('input', {}).get('target', ''),
                'operation': trace.get('input', {}).get('operation', ''),
                'prediction': {
                    'risk_score': trace.get('calculation', {}).get('risk_score', 0),
                    'decision': trace.get('output', {}).get('decision', ''),
                    'reason': trace.get('output', {}).get('reason', ''),
                },
                'actual': {
                    'result': outcome.get('result', 'unknown'),
                    'notes': outcome.get('notes', ''),
                    'post_snapshot': outcome.get('post_snapshot', ''),
                    'regression': outcome.get('regression', False),
                },
                'calibration': {
                    'accurate': cal.get('accurate'),
                    'risk_error': cal.get('actual', {}).get('risk_error'),
                },
                'lesson': _extract_lesson(trace, outcome, cal),
            }
            merged.append(entry)
            existing_ids.add(trace_id)
        except Exception:
            pass

    EXPERIENCE_PATH.write_text(''.join(json.dumps(e, ensure_ascii=False) + '\n' for e in merged))
    print(f'INDEXED: {len(merged)} experiences → {EXPERIENCE_PATH}')
    return len(merged)

def _classify_change(target):
    """변경 대상으로 change_type 추정."""
    if not target:
        return 'unknown'
    t = target.lower()
    if 'reality_gate' in t:
        return 'core_measurement'
    elif 'evidence_authority' in t:
        return 'evidence_policy'
    elif 'decision_trace' in t:
        return 'decision_record'
    elif 'finding' in t:
        return 'finding_management'
    elif 'impact' in t:
        return 'impact_analysis'
    elif 'calibration' in t:
        return 'calibration'
    elif 'health_dashboard' in t:
        return 'dashboard'
    elif 'session_start_verify' in t:
        return 'session_verify'
    elif 'change_gate' in t:
        return 'change_control'
    elif 'rule' in t:
        return 'rule_policy'
    elif '.py' in t:
        return 'python_script'
    elif 'config' in t:
        return 'configuration'
    return 'other'

def _extract_lesson(trace, outcome, cal):
    """결과에서 lesson 추출."""
    pred_risk = trace.get('calculation', {}).get('risk_score', 0)
    decision = trace.get('output', {}).get('decision', '')
    result = outcome.get('result', 'unknown')
    accurate = cal.get('accurate')

    if accurate is False:
        if decision == 'allow' and result in ('failed', 'degraded'):
            return 'risk_underestimated'
        elif decision in ('require_warning', 'ask_block') and result == 'success':
            return 'risk_overestimated'
    elif accurate is True:
        if pred_risk < 30 and result == 'success':
            return 'low_risk_confirmed'
        elif pred_risk >= 70 and result in ('failed', 'degraded'):
            return 'high_risk_confirmed'
    return None

def search(args):
    _init()
    if not EXPERIENCE_PATH.exists():
        print('Experience index missing. Run `index` first.')
        return
    query = getattr(args, 'query', '') or ''
    target = getattr(args, 'target', '') or ''
    change_type = getattr(args, 'type', '') or ''
    trace_id = getattr(args, 'trace_id', '') or ''

    results = []
    for line in EXPERIENCE_PATH.read_text().splitlines():
        try:
            e = json.loads(line)
            if trace_id and e.get('trace_id') != trace_id:
                continue
            if target and target not in e.get('target', ''):
                continue
            if change_type and change_type != e.get('change_type'):
                continue
            if query:
                text = json.dumps(e, ensure_ascii=False).lower()
                if not any(q.lower() in text for q in query.split()):
                    continue
            results.append(e)
        except Exception:
            pass

    if not results:
        print('No matching experiences.')
        return []
    for e in results[-20:]:
        pred = e.get('prediction', {})
        act = e.get('actual', {})
        acc = e.get('calibration', {}).get('accurate')
        marker = 'OK' if acc is True else 'MISS' if acc is False else '?'
        print(f"{e['trace_id']} | {e['change_type']} | risk={pred.get('risk_score')} → {act.get('result')} | {marker}")
    return results

def similar(args):
    """과거 유사 사례 검색."""
    trace = _load_trace(args.trace_id)
    if not trace:
        print(f'TRACE_NOT_FOUND: {args.trace_id}')
        return
    target = trace.get('input', {}).get('target', '')
    change_type = _classify_change(target)
    # 같은 change_type의 과거 사례
    _init()
    if not EXPERIENCE_PATH.exists():
        print('Experience index missing. Run `index` first.')
        return
    results = []
    current_risk = trace.get('calculation', {}).get('risk_score', 0)
    for line in EXPERIENCE_PATH.read_text().splitlines():
        try:
            e = json.loads(line)
            if e.get('trace_id') == args.trace_id:
                continue
            if e.get('change_type') == change_type:
                results.append(e)
        except Exception:
            pass

    if not results:
        print(f'No similar experiences for type: {change_type}')
        return
    print(f'Similar to {args.trace_id} ({change_type}, current risk={current_risk}):')
    for e in results[-10:]:
        pred = e.get('prediction', {})
        act = e.get('actual', {})
        print(f"  {e['trace_id']} | risk={pred.get('risk_score')} → {act.get('result')} | lesson={e.get('lesson')}")

def main():
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(1)
    cmd = sys.argv[1]
    if cmd == 'index':
        build_index()
    elif cmd == 'search':
        import argparse
        p = argparse.ArgumentParser()
        p.add_argument('--query', default='')
        p.add_argument('--target', default='')
        p.add_argument('--type', default='')
        p.add_argument('--trace_id', default='')
        args = p.parse_args(sys.argv[2:])
        search(args)
    elif cmd == 'similar':
        if len(sys.argv) < 3:
            print('usage: experience.py similar <trace_id>')
            sys.exit(1)
        similar(type('Args', (), {'trace_id': sys.argv[2]})())
    else:
        print(f'unknown: {cmd}')
        sys.exit(1)

if __name__ == '__main__':
    main()