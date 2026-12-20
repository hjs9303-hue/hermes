#!/usr/bin/env python3
"""
Finding Lifecycle Manager — 검증 실패를 관리 가능한 객체로 추적.

상태: OPEN → ACKNOWLEDGED → FIXING → VERIFIED → CLOSED

사용:
  finding.py create --type phantom_cron --source session_start_verify --severity low --detail "investing_bot old script"
  finding.py list [--status OPEN|ACKNOWLEDGED|FIXING|VERIFIED|CLOSED|ALL]
  finding.py advance <id> --to ACKNOWLEDGED|FIXING|VERIFIED|CLOSED
  finding.py close <id> --reason "cleaned up"
  finding.py summary
"""
import json, sys, uuid, argparse
from pathlib import Path
from datetime import datetime, timezone

HERMES = Path('/home/fred9303/.hermes')
FINDINGS_DIR = HERMES / 'governance' / 'findings'
STATUS_DIRS = ['OPEN', 'ACKNOWLEDGED', 'FIXING', 'VERIFIED', 'CLOSED']
INDEX_PATH = FINDINGS_DIR / 'INDEX.yaml'

VALID_TRANSITIONS = {
    'OPEN': ['ACKNOWLEDGED', 'CLOSED'],
    'ACKNOWLEDGED': ['FIXING', 'CLOSED'],
    'FIXING': ['VERIFIED', 'OPEN'],
    'VERIFIED': ['CLOSED', 'FIXING'],
    'CLOSED': [],
}

def load_baseline():
    """known_issues.yaml 로드."""
    baseline_path = HERMES / 'governance' / 'baseline' / 'known_issues.yaml'
    if not baseline_path.exists():
        return []
    try:
        import yaml
        data = yaml.safe_load(baseline_path.read_text())
        return data.get('known_issues', []) if isinstance(data, dict) else []
    except Exception:
        return []

def classify(finding_type, detail):
    """baseline 패턴과 매칭해서 origin 분류."""
    issues = load_baseline()
    for issue in issues:
        pattern = issue.get('pattern', '')
        if pattern and (pattern in finding_type or pattern in detail):
            return 'pre_existing', issue.get('id')
    return 'new_incident', None

def _now():
    return datetime.now(timezone.utc).isoformat()

def _init():
    for d in STATUS_DIRS:
        (FINDINGS_DIR / d).mkdir(parents=True, exist_ok=True)

def _next_id():
    ts = datetime.now(timezone.utc).strftime('%Y%m%d')
    return f"FIND-{ts}-{str(uuid.uuid4())[:6].upper()}"

def _read_index():
    if not INDEX_PATH.exists():
        return {}
    try:
        import yaml
        return yaml.safe_load(INDEX_PATH.read_text()) or {}
    except ImportError:
        try:
            return json.loads(INDEX_PATH.read_text())
        except Exception:
            return {}
    except Exception:
        return {}

def _write_index(index):
    INDEX_PATH.write_text(json.dumps(index, indent=2, ensure_ascii=False))

def _finding_path(fid, status):
    return FINDINGS_DIR / status / f"{fid}.json"

def create(args):
    _init()
    origin, baseline_id = classify(args.type, args.detail)
    # 중복 방지: 같은 type + detail + source의 OPEN/ACKNOWLEDGED finding 확인
    dup_key = f"{args.type}:{args.detail}:{args.source}"
    for d in ('OPEN', 'ACKNOWLEDGED'):
        for p in (FINDINGS_DIR / d).glob('*.json'):
            try:
                f = json.loads(p.read_text())
                if f.get('status') in ('OPEN', 'ACKNOWLEDGED'):
                    existing_key = f"{f.get('type')}:{f.get('detail','')}:{f.get('source')}"
                    if existing_key == dup_key:
                        print(f"DUPLICATE: {f['id']} already exists ({f['status']})")
                        return
            except Exception:
                pass
    fid = _next_id()
    ts = _now()
    finding = {
        'id': fid,
        'type': args.type,
        'source': args.source,
        'severity': args.severity,
        'detail': args.detail,
        'detected_at': ts,
        'classification': {
            'origin': origin,
            'baseline_id': baseline_id,
        },
        'status': 'OPEN',
        'resolution': {},
        'history': [{'at': ts, 'from': None, 'to': 'OPEN', 'detail': 'created'}],
    }
    path = _finding_path(fid, 'OPEN')
    path.write_text(json.dumps(finding, indent=2, ensure_ascii=False))
    index = _read_index()
    index[fid] = {'status': 'OPEN', 'type': args.type, 'origin': origin, 'path': str(path)}
    _write_index(index)
    print(f"CREATED: {fid} ({args.type}) → OPEN [{origin}]" + (f" (baseline: {baseline_id})" if baseline_id else ""))

def list_(args):
    _init()
    status_filter = args.status if args.status != 'ALL' else None
    items = []
    for d in STATUS_DIRS:
        for p in (FINDINGS_DIR / d).glob('*.json'):
            try:
                f = json.loads(p.read_text())
                if status_filter and f.get('status') != status_filter:
                    continue
                items.append(f)
            except Exception:
                pass
    if not items:
        print('(no findings)')
        return
    for f in items:
        marker = {'OPEN': '🔴', 'ACKNOWLEDGED': '🟡', 'FIXING': '🔧', 'VERIFIED': '🟢', 'CLOSED': '⚪'}.get(f.get('status',''), '•')
        print(f"{marker} {f['id']} [{f.get('status')}] {f.get('type')} — {f.get('detail','')[:60]}")

def advance(args):
    _init()
    fid = args.id
    target = args.to
    # 현재 위치 찾기
    current_file = None
    current_status = None
    for d in STATUS_DIRS:
        p = _finding_path(fid, d)
        if p.exists():
            current_file = p
            current_status = d
            break
    if not current_file:
        print(f"NOT_FOUND: {fid}")
        sys.exit(1)
    if target not in VALID_TRANSITIONS.get(current_status, []):
        print(f"INVALID_TRANSITION: {current_status} → {target} (allowed: {VALID_TRANSITIONS.get(current_status, [])})")
        sys.exit(1)
    try:
        f = json.loads(current_file.read_text())
    except Exception as e:
        print(f"PARSE_오류: {e}")
        sys.exit(1)
    f['status'] = target
    f['history'].append({'at': _now(), 'from': current_status, 'to': target, 'detail': args.reason or ''})
    new_path = _finding_path(fid, target)
    new_path.write_text(json.dumps(f, indent=2, ensure_ascii=False))
    current_file.unlink()
    index = _read_index()
    if fid in index:
        index[fid]['status'] = target
        index[fid]['path'] = str(new_path)
        _write_index(index)
    print(f"ADVANCED: {fid} {current_status} → {target}")

def summary():
    _init()
    counts = {d: 0 for d in STATUS_DIRS}
    for d in STATUS_DIRS:
        counts[d] = len(list((FINDINGS_DIR / d).glob('*.json')))
    total = sum(counts.values())
    print(f"발견 총계: {total}")
    for d in STATUS_DIRS:
        print(f"  {d}: {counts[d]}")

def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest='cmd')
    p_create = sub.add_parser('create')
    p_create.add_argument('--type', required=True)
    p_create.add_argument('--source', required=True)
    p_create.add_argument('--severity', default='medium')
    p_create.add_argument('--detail', default='')
    p_list = sub.add_parser('list')
    p_list.add_argument('--status', default='OPEN')
    p_advance = sub.add_parser('advance')
    p_advance.add_argument('id')
    p_advance.add_argument('--to', required=True)
    p_advance.add_argument('--reason', default='')
    p_close = sub.add_parser('close')
    p_close.add_argument('id')
    p_close.add_argument('--reason', default='')
    sub.add_parser('summary')
    args = ap.parse_args()
    if args.cmd == 'create':
        create(args)
    elif args.cmd == 'list':
        list_(args)
    elif args.cmd == 'advance':
        advance(args)
    elif args.cmd == 'close':
        args.to = 'CLOSED'
        advance(args)
    elif args.cmd == 'summary':
        summary()
    else:
        ap.print_help()
        sys.exit(1)

if __name__ == '__main__':
    main()
