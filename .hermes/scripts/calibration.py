#!/usr/bin/env python3
"""
Decision Calibration Engine — 예측과 실제 결과를 비교해서 판단 정확도를 측정.

사용:
  calibration.py record --trace_id TRACE-004 --predicted_risk 10 --predicted_decision allow \
    --actual_result success --actual_risk_delta 0

  calibration.py stats
  calibration.py accuracy
"""
import json, sys
from pathlib import Path
from datetime import datetime, timezone

HERMES = Path('/home/fred9303/.hermes')
DECISIONS_DIR = HERMES / 'governance' / 'decisions'
CALIBRATION_PATH = DECISIONS_DIR / 'calibration.jsonl'

def _now():
    return datetime.now(timezone.utc).isoformat()

def record(args):
    """Trace의 예측과 실제 결과를 기록."""
    trace_path = DECISIONS_DIR / f'{args.trace_id}.json'
    if not trace_path.exists():
        print(f'TRACE_NOT_FOUND: {args.trace_id}')
        sys.exit(1)

    trace = json.loads(trace_path.read_text())
    predicted_risk = trace.get('calculation', {}).get('risk_score', 0)
    predicted_decision = trace.get('output', {}).get('decision', 'unknown')

    actual_result = args.actual_result
    predicted_decision_normalized = predicted_decision.replace('-', '_')

    # delta 계산
    if args.actual_risk_delta is not None:
        risk_error = args.actual_risk_delta
    else:
        risk_error = None

    # accuracy
    if actual_result in ('success', 'success_with_warning', 'degraded'):
        actual_safe = True
    elif actual_result in ('failed', 'rollback_required'):
        actual_safe = False
    else:
        actual_safe = None

    if predicted_decision == 'allow':
        predicted_safe = True
    elif predicted_decision in ('require_warning', 'ask_block'):
        predicted_safe = False
    else:
        predicted_safe = None

    if actual_safe is not None and predicted_safe is not None:
        accurate = (predicted_safe == actual_safe)
    else:
        accurate = None

    entry = {
        'recorded_at': _now(),
        'trace_id': args.trace_id,
        'predicted': {
            'risk_score': predicted_risk,
            'decision': predicted_decision,
            'safe': predicted_safe,
        },
        'actual': {
            'result': actual_result,
            'safe': actual_safe,
            'risk_error': risk_error,
        },
        'accurate': accurate,
    }

    with CALIBRATION_PATH.open('a') as f:
        f.write(json.dumps(entry, ensure_ascii=False) + '\n')
    print(f'CALIBRATED: {args.trace_id} | predicted={predicted_decision} actual={actual_result} accurate={accurate}')
    return entry

def stats():
    if not CALIBRATION_PATH.exists():
        print('No calibration data.')
        return
    lines = [l for l in CALIBRATION_PATH.read_text().splitlines() if l.strip()]
    total = len(lines)
    accurate_count = 0
    by_decision = {}
    by_result = {}
    by_risk_range = {'0-30': {'total': 0, 'accurate': 0}, '31-60': {'total': 0, 'accurate': 0}, '61-100': {'total': 0, 'accurate': 0}}
    bias_overestimate = 0
    bias_underestimate = 0
    for line in lines:
        try:
            d = json.loads(line)
            acc = d.get('accurate')
            pred = d.get('predicted', {})
            act = d.get('actual', {})
            pred_decision = pred.get('decision', 'unknown')
            pred_risk = pred.get('risk_score', 0)
            actual_result = act.get('result', 'unknown')
            actual_safe = act.get('safe')

            if acc is True:
                accurate_count += 1
            elif acc is False:
                pass
            else:
                total -= 1
                continue

            by_decision[pred_decision] = by_decision.get(pred_decision, 0) + 1
            by_result[actual_result] = by_result.get(actual_result, 0) + 1

            # risk range
            if pred_risk <= 30:
                rng = '0-30'
            elif pred_risk <= 60:
                rng = '31-60'
            else:
                rng = '61-100'
            by_risk_range[rng]['total'] += 1
            if acc is True:
                by_risk_range[rng]['accurate'] += 1

            # bias
            if pred_decision == 'allow' and actual_safe is False:
                bias_underestimate += 1
            elif pred_decision in ('require_warning', 'ask_block') and actual_safe is True:
                bias_overestimate += 1
        except Exception:
            pass

    accuracy = (accurate_count / total * 100) if total > 0 else 0
    print(f'Total calibrated: {total}')
    print(f'Accuracy: {accuracy:.1f}%')
    print(f'By decision: {json.dumps(by_decision)}')
    print(f'By result: {json.dumps(by_result)}')
    print('By risk range:')
    for rng, data in by_risk_range.items():
        if data['total'] > 0:
            pct = data['accurate'] / data['total'] * 100
            print(f'  {rng}: {data["accurate"]}/{data["total"]} = {pct:.0f}%')
    if bias_overestimate:
        print(f'Bias: overestimate {bias_overestimate} (allowed when should block)')
    if bias_underestimate:
        print(f'Bias: underestimate {bias_underestimate} (blocked when should allow)')

def accuracy():
    stats()

def export_dataset():
    """Calibration 데이터를 Simulation 학습용 dataset으로 내보내기."""
    if not CALIBRATION_PATH.exists():
        print('No calibration data.')
        return
    dataset_dir = HERMES / 'governance' / 'calibration'
    dataset_dir.mkdir(parents=True, exist_ok=True)

    lines = [l for l in CALIBRATION_PATH.read_text().splitlines() if l.strip()]
    dataset_path = dataset_dir / 'dataset.jsonl'
    with dataset_path.open('w') as f:
        for line in lines:
            try:
                d = json.loads(line)
                trace_id = d.get('trace_id')
                trace_path = DECISIONS_DIR / f'{trace_id}.json'
                trace = {}
                if trace_path.exists():
                    try:
                        trace = json.loads(trace_path.read_text())
                    except Exception:
                        pass
                entry = {
                    'trace_id': trace_id,
                    'prediction': {
                        'risk_score': d.get('predicted', {}).get('risk_score'),
                        'decision': d.get('predicted', {}).get('decision'),
                        'safe': d.get('predicted', {}).get('safe'),
                    },
                    'actual': {
                        'result': d.get('actual', {}).get('result'),
                        'safe': d.get('actual', {}).get('safe'),
                    },
                    'accurate': d.get('accurate'),
                    'input': trace.get('input', {}),
                    'evidence': trace.get('evidence', {}),
                    'rules': trace.get('rules', []),
                    'outcome': trace.get('outcome', {}),
                }
                f.write(json.dumps(entry, ensure_ascii=False) + '\n')
            except Exception:
                pass

    # stats.yaml 생성
    stats_path = dataset_dir / 'stats.yaml'
    total = len(lines)
    accurate_count = sum(1 for l in lines if json.loads(l).get('accurate') is True)
    accuracy = (accurate_count / total * 100) if total > 0 else 0
    stats_yaml = f"""generated_at: {_now()}
total_calibrated: {total}
accuracy: {accuracy:.1f}%
by_decision:
"""
    by_decision = {}
    for line in lines:
        try:
            d = json.loads(line)
            pred = d.get('predicted', {}).get('decision', 'unknown')
            by_decision[pred] = by_decision.get(pred, 0) + 1
        except Exception:
            pass
    for k, v in sorted(by_decision.items()):
        stats_yaml += f"  {k}: {v}\n"
    stats_path.write_text(stats_yaml)

    print(f'EXPORTED: {total} entries → {dataset_path}')
    print(f'STATS: {stats_path}')

def main():
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(1)
    cmd = sys.argv[1]
    if cmd == 'record':
        parser = json.loads  # placeholder
        import argparse
        p = argparse.ArgumentParser()
        p.add_argument('--trace_id', required=True)
        p.add_argument('--actual_result', required=True)
        p.add_argument('--actual_risk_delta', type=int, default=None)
        args = p.parse_args(sys.argv[2:])
        record(args)
    elif cmd in ('stats', 'accuracy'):
        stats()
    elif cmd == 'export':
        export_dataset()
    else:
        print(f'unknown: {cmd}')
        sys.exit(1)

if __name__ == '__main__':
    main()
