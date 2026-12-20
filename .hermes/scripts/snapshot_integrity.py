#!/usr/bin/env python3
"""
Snapshot Integrity — Evidence Snapshot의 무결성을 검증한다.

동작:
  1. governance/evidence/runtime/*.yaml 대상 sha256 생성
  2. registry/snapshot_hashes.jsonl 기록
  3. 기존 해시와 비교 → 변경 감지 시 ALERT

사용:
  snapshot_integrity.py init        # 초기 해시 생성
  snapshot_integrity.py verify      # 변경 감지 검사
"""
import hashlib, json, sys
from pathlib import Path
from datetime import datetime, timezone

HERMES = Path('/home/fred9303/.hermes')
SNAP_DIR = HERMES / 'governance' / 'evidence' / 'runtime'
REGISTRY = HERMES / 'runtime' / 'registry' / 'snapshot_hashes.jsonl'

def sha256(path):
    h = hashlib.sha256()
    with path.open('rb') as f:
        for chunk in iter(lambda: f.read(8192), b''):
            h.update(chunk)
    return h.hexdigest()[:16]  # 표기용 16자리

def init():
    REGISTRY.parent.mkdir(parents=True, exist_ok=True)
    entries = []
    for snap in sorted(SNAP_DIR.glob('*.yaml')):
        entries.append({
            'snapshot_id': snap.name,
            'sha256_prefix': sha256(snap),
            'size': snap.stat().st_size,
            'created': datetime.now(timezone.utc).isoformat(),
            'action': 'init',
        })
    with REGISTRY.open('a') as f:
        for e in entries:
            f.write(json.dumps(e, ensure_ascii=False) + '\n')
    print(f"INIT: {len(entries)} snapshots registered → {REGISTRY}")

def verify():
    if not REGISTRY.exists():
        print("REGISTRY_MISSING: snapshot_hashes.jsonl 없음. init 먼저 실행.")
        sys.exit(1)

    # 최신 init/verify 레코드 불러오기 (snapshot_id별 마지막 레코드)
    baseline = {}
    for line in REGISTRY.read_text().splitlines():
        try:
            d = json.loads(line)
            baseline[d['snapshot_id']] = d
        except Exception:
            pass

    findings = []
    current_snaps = {p.name: p for p in SNAP_DIR.glob('*.yaml')}

    # 현재 스냅샷 해시 비교
    for sid, path in current_snaps.items():
        current_hash = sha256(path)
        base = baseline.get(sid)
        if base is None:
            findings.append({'snapshot_id': sid, 'status': 'NEW', 'sha256_prefix': current_hash})
        elif base.get('sha256_prefix') != current_hash:
            findings.append({'snapshot_id': sid, 'status': 'MODIFIED',
                             'expected': base.get('sha256_prefix'),
                             'actual': current_hash})
        else:
            findings.append({'snapshot_id': sid, 'status': 'OK'})

    # baseline에만 있고 현재 없는 스냅샷
    for sid in baseline:
        if sid not in current_snaps:
            findings.append({'snapshot_id': sid, 'status': 'MISSING'})

    # 결과 기록
    record = {
        'timestamp': datetime.now(timezone.utc).isoformat(),
        'verified_count': len(current_snaps),
        'findings': findings,
    }
    with REGISTRY.open('a') as f:
        f.write(json.dumps(record, ensure_ascii=False) + '\n')

    modified = [f for f in findings if f['status'] == 'MODIFIED']
    missing = [f for f in findings if f['status'] == 'MISSING']
    if modified or missing:
        print(f"ALERT: {len(modified)} modified, {len(missing)} missing")
        for f in modified:
            print(f"  MODIFIED: {f['snapshot_id']} expected={f.get('expected')} actual={f.get('actual')}")
        for f in missing:
            print(f"  MISSING: {f['snapshot_id']}")
        sys.exit(1)

    print(f"VERIFY OK: {len(findings)} snapshots intact")
    sys.exit(0)

def main():
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(1)
    cmd = sys.argv[1]
    if cmd == 'init':
        init()
    elif cmd == 'verify':
        verify()
    else:
        print(f"unknown: {cmd}")
        sys.exit(1)

if __name__ == '__main__':
    main()
