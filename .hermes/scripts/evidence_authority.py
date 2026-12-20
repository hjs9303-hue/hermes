#!/usr/bin/env python3
"""
Evidence Authority Layer — 분석·제안·판단 전 Evidence를 강제하는 계층.

기능:
  1. 신선성 검사 (freshness)
  2. Evidence Coverage 계산
  3. Decision Policy (green/yellow/red)

규칙:
  decision_policy:
    evidence_coverage:
      green:  min=90  → allow
      yellow: min=70  → require_warning
      red:    <70    → block_change

신선성 정책 (max_age_minutes):
  runtime:   30
  service:   10
  network:    5
  filesystem: 30
  config:    30
  process:   10

흐름:
  Reality Gate → Snapshot 저장 → Evidence Authority 검증 → 분석 허용/차단

출력:
  JSON: {"authority": "evidence", "status": "PASS|BLOCKED", "domain": "...",
         "snapshot_age_min": N, "freshness_ok": true/false, "detail": "..."}
  exit 0 = PASS, exit 1 = BLOCKED
"""
import json, sys, os
from pathlib import Path
from datetime import datetime, timezone

HERMES = next(par for par in Path(__file__).resolve().parents if par.name == '.hermes')
if str(HERMES) == '/':
    HERMES = Path.home() / '.hermes'
EVIDENCE_DIR = HERMES / 'governance' / 'evidence'
RUNTIME_SNAP_DIR = EVIDENCE_DIR / 'runtime'

# 신선성 정책 (분)
FRESHNESS_POLICY = {
    'filesystem': 30,
    'process':    10,
    'service':    10,
    'config':     30,
    'network':     5,
    'runtime':    30,
}

def get_latest_snapshot(domain):
    """해당 도메인의 최신 snapshot.yaml 경로와 생성 시각 반환."""
    snap_dir = EVIDENCE_DIR / (domain if domain != 'runtime' else 'runtime')
    if domain == 'service':
        snap_dir = EVIDENCE_DIR / 'service'  # singular (ssot_registry 호환)
    elif domain == 'process':
        snap_dir = EVIDENCE_DIR / 'process'
    elif domain == 'network':
        snap_dir = EVIDENCE_DIR / 'network'
    elif domain == 'filesystem':
        snap_dir = EVIDENCE_DIR / 'filesystem'
    elif domain == 'config':
        snap_dir = EVIDENCE_DIR / 'config'
    else:
        snap_dir = EVIDENCE_DIR / 'runtime'

    if not snap_dir.exists():
        return None, None

    snaps = sorted(snap_dir.glob('*.yaml'), key=os.path.getmtime, reverse=True)
    if not snaps:
        return None, None

    latest = snaps[0]
    mtime = datetime.fromtimestamp(latest.stat().st_mtime, tz=timezone.utc)
    return latest, mtime

def check_domain(domain):
    """단일 도메인 evidence 상태 확인."""
    snap_path, snap_time = get_latest_snapshot(domain)
    if snap_path is None:
        return {
            'domain': domain,
            'status': 'BLOCKED',
            'snapshot_path': None,
            'snapshot_age_min': None,
            'freshness_ok': False,
            'max_age_min': FRESHNESS_POLICY.get(domain, 30),
            'detail': f'no snapshot found for {domain}'
        }

    now = datetime.now(timezone.utc)
    age_min = (now - snap_time).total_seconds() / 60
    max_age = FRESHNESS_POLICY.get(domain, 30)
    fresh = age_min <= max_age

    return {
        'domain': domain,
        'status': 'PASS' if fresh else 'BLOCKED',
        'snapshot_path': str(snap_path),
        'snapshot_age_min': round(age_min, 1),
        'freshness_ok': fresh,
        'max_age_min': max_age,
        'detail': 'fresh' if fresh else f'stale: {age_min:.1f}min > {max_age}min'
    }

def main():
    import argparse
    parser = argparse.ArgumentParser(description='Evidence Authority')
    parser.add_argument('--domain', nargs='*', default=['runtime'],
                        help='확인할 도메인: filesystem process service config network runtime')
    parser.add_argument('--require-all', action='store_true', default=True,
                        help='모든 도메인 PASS여야 통과')
    parser.add_argument('--allow-stale', action='store_true',
                        help='신선성 검사 생략 (emergency only)')
    args = parser.parse_args()

    results = {}
    overall = 'PASS'
    blocked = []

    for d in args.domain:
        r = check_domain(d)
        results[d] = r
        if r['status'] == 'BLOCKED':
            overall = 'BLOCKED'
            blocked.append(f"{d}: {r['detail']}")

    report = {
        'authority': 'evidence',
        'status': overall,
        'timestamp': datetime.now(timezone.utc).isoformat(),
        'domains': results,
        'blocked_count': len(blocked),
        'blocked_details': blocked
    }

    # Decision Policy (coverage → action)
    correction_path = EVIDENCE_DIR / 'corrections' / 'correction_events.jsonl'
    assumption_count = 0
    if correction_path.exists():
        for line in correction_path.read_text().splitlines():
            try:
                d = json.loads(line)
                if d.get('error_type') == 'assumption_without_evidence':
                    assumption_count += 1
            except Exception:
                pass

    runtime_snap_count = len(list(RUNTIME_SNAP_DIR.glob('*.yaml')))
    total_decisions = runtime_snap_count + assumption_count
    coverage_pct = round((runtime_snap_count / total_decisions * 100), 1) if total_decisions > 0 else 100.0

    if coverage_pct >= 90:
        policy_action, policy_level = 'allow', 'green'
    elif coverage_pct >= 70:
        policy_action, policy_level = 'require_warning', 'yellow'
    else:
        policy_action, policy_level = 'block_change', 'red'

    stale_count = sum(1 for r in results.values() if r['status'] == 'BLOCKED')

    report['decision_policy'] = {
        'coverage_pct': coverage_pct,
        'evidence_count': runtime_snap_count,
        'assumption_count': assumption_count,
        'policy_action': policy_action,
        'policy_level': policy_level,
        'stale_domains': stale_count,
    }

    if overall == 'BLOCKED':
        final = 'BLOCKED'
    elif policy_action == 'block_change':
        final = 'BLOCKED'
    elif policy_action == 'require_warning':
        final = 'WARN'
    else:
        final = 'PASS'

    print(json.dumps(report, indent=2, ensure_ascii=False))

    # evidence manifest: stable file for downstream consumers
    try:
        runtime_domain = results.get('runtime', {})
        manifest_path = EVIDENCE_DIR / 'runtime' / '_manifest_latest.json'
        manifest = {
            'timestamp': report.get('timestamp', ''),
            'status': report.get('status', ''),
            'runtime': {
                'snapshot_path': runtime_domain.get('snapshot_path', ''),
                'snapshot_age_min': runtime_domain.get('snapshot_age_min'),
                'freshness_ok': runtime_domain.get('freshness_ok'),
            },
            'manifest_path': str(manifest_path),
        }
        manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False))
    except Exception:
        pass

    if final == 'BLOCKED':
        if overall == 'BLOCKED':
            print("\nBLOCKED: Evidence renewal required before analysis.")
            print("Run: python3 scripts/reality_gate.py")
        else:
            print(f"\nBLOCKED: Evidence coverage {coverage_pct}% < 70% — 실측 없이 판단 차단.")
        sys.exit(1)
    elif final == 'WARN':
        print(f"\nWARN: Evidence coverage {coverage_pct}% — 추정 포함 분석, 주의 필요.")
        sys.exit(0)
    sys.exit(0)

if __name__ == '__main__':
    main()
