#!/usr/bin/env python3
"""
Experience Bootstrap — 기존 경험 자산(INCIDENT/LESSON/DECISION/FINDING)을
Experience Memory로 정규화.

사용:
  experience_bootstrap.py run [--dry-run]
  experience_bootstrap.py stats
"""
import json, sys, re
from pathlib import Path
from datetime import datetime, timezone

HERMES = Path('/home/fred9303/.hermes')
KNOWLEDGE_DIR = HERMES / 'governance' / 'knowledge'
FINDINGS_DIR = HERMES / 'governance' / 'findings'
EXPERIENCE_PATH = HERMES / 'governance' / 'experience' / 'experience_index.jsonl'

def _now():
    return datetime.now(timezone.utc).isoformat()

def _load_frontmatter(text):
    """간단한 YAML frontmatter 파싱."""
    meta = {}
    if not text.startswith('---'):
        return meta
    lines = text.splitlines()
    fm = []
    for line in lines[1:]:
        if line.strip() == '---':
            break
        fm.append(line)
    for line in fm:
        if ':' in line:
            k, v = line.split(':', 1)
            meta[k.strip()] = v.strip()
    return meta

def _classify_risk(meta, body):
    """INCIDENT/LESSON 본문과 메타에서 risk 추정."""
    text = json.dumps(meta, ensure_ascii=False) + ' ' + body
    if any(w in text.lower() for w in ['p0', 'p1', 'critical', '장애', 'fail-fast', 'import 누락']):
        return 80
    if any(w in text.lower() for w in ['p2', 'warning', '주의']):
        return 50
    return 30

def _extract_lesson(body):
    """본문 첫 문단을 lesson으로 사용."""
    lines = [l.strip() for l in body.splitlines() if l.strip()]
    for l in lines:
        if l.startswith('#') or l.startswith('요약') or l.startswith('##'):
            continue
        if len(l) > 10:
            return l[:120]
    return ''

def convert_incident(path):
    text = path.read_text()
    meta = _load_frontmatter(text)
    body = text.split('---', 2)[-1] if '---' in text else text
    risk = _classify_risk(meta, body)
    return {
        'trace_id': f"EXP-HIST-{path.stem.split('-')[1]}",
        'created_at': meta.get('created', _now()),
        'change_type': 'incident',
        'target': meta.get('related', '') or path.stem,
        'operation': 'incident',
        'prediction': {
            'risk_score': risk,
            'decision': 'unknown',
            'reason': f"source=incident id={path.stem}",
        },
        'actual': {
            'result': 'failed' if 'P1' in meta.get('quality_score', '') or 'p1' in text.lower() else 'degraded',
            'notes': _extract_lesson(body),
            'post_snapshot': '',
            'regression': False,
        },
        'calibration': {'accurate': None},
        'source': {
            'type': 'INCIDENT',
            'id': path.stem,
            'session': meta.get('source_session', ''),
        },
        'lesson': _extract_lesson(body),
        'quality': None,
    }

def convert_lesson(path):
    text = path.read_text()
    meta = _load_frontmatter(text)
    body = text.split('---', 2)[-1] if '---' in text else text
    risk = _classify_risk(meta, body)
    return {
        'trace_id': f"EXP-HIST-{path.stem.split('-')[1]}",
        'created_at': meta.get('created', _now()),
        'change_type': 'lesson',
        'target': meta.get('related', '') or path.stem,
        'operation': 'lesson',
        'prediction': {
            'risk_score': risk,
            'decision': 'unknown',
            'reason': f"source=lesson id={path.stem}",
        },
        'actual': {
            'result': 'success_with_warning',
            'notes': _extract_lesson(body),
            'post_snapshot': '',
            'regression': False,
        },
        'calibration': {'accurate': None},
        'source': {
            'type': 'LESSON',
            'id': path.stem,
            'session': meta.get('source_session', ''),
        },
        'lesson': _extract_lesson(body),
        'quality': None,
    }

def convert_finding(path):
    text = path.read_text()
    try:
        data = json.loads(text)
    except Exception:
        return None
    fid = data.get('id', path.stem)
    ftype = data.get('type', 'unknown')
    status = data.get('status', 'OPEN')
    return {
        'trace_id': f"EXP-HIST-{fid}",
        'created_at': data.get('created_at', _now()),
        'change_type': 'finding',
        'target': data.get('detail', '')[:80],
        'operation': 'finding',
        'prediction': {
            'risk_score': 60 if status == 'OPEN' else 30,
            'decision': 'unknown',
            'reason': f"source=finding id={fid} status={status}",
        },
        'actual': {
            'result': 'failed' if status == 'OPEN' else 'success',
            'notes': ftype,
            'post_snapshot': '',
            'regression': False,
        },
        'calibration': {'accurate': None},
        'source': {
            'type': 'FINDING',
            'id': fid,
        },
        'lesson': ftype,
        'quality': None,
    }

def convert_decision(path):
    text = path.read_text()
    # DECISION files use a custom frontmatter block delimited by ---
    meta = {}
    body = text
    if text.startswith('---'):
        parts = text.split('---', 2)
        if len(parts) >= 3:
            body = parts[2]
            fm = parts[1]
            for line in fm.splitlines():
                if ':' in line:
                    k, v = line.split(':', 1)
                    meta[k.strip()] = v.strip()
    status = meta.get('상태', meta.get('status', 'APPLIED'))
    body_text = body.strip()
    return {
        'trace_id': f"EXP-HIST-DEC-{path.stem.replace('DECISION-', '')}",
        'created_at': meta.get('created', _now()),
        'change_type': 'decision',
        'target': meta.get('id', path.stem)[:80],
        'operation': 'decision',
        'prediction': {
            'risk_score': 40 if status == 'APPLIED' else 60,
            'decision': 'allow' if status == 'APPLIED' else 'require_warning',
            'reason': f"source=decision status={status}",
        },
        'actual': {
            'result': 'success' if status == 'APPLIED' else 'unknown',
            'notes': body_text[:120],
            'post_snapshot': '',
            'regression': False,
        },
        'calibration': {'accurate': None},
        'source': {
            'type': 'DECISION',
            'id': path.stem,
        },
        'lesson': body_text[:120],
        'quality': None,
    }

def run(args):
    dry_run = getattr(args, 'dry_run', False)
    entries = []
    # INCIDENT
    for p in sorted(KNOWLEDGE_DIR.glob('INCIDENT/INCIDENT-*.md')):
        try:
            entries.append(convert_incident(p))
        except Exception:
            pass
    # LESSON
    for p in sorted(KNOWLEDGE_DIR.glob('LESSON/LESSON-*.md')):
        try:
            entries.append(convert_lesson(p))
        except Exception:
            pass
    # FINDING
    for p in sorted(FINDINGS_DIR.glob('OPEN/FIND-*.json')):
        try:
            e = convert_finding(p)
            if e:
                entries.append(e)
        except Exception:
            pass
    for p in sorted(FINDINGS_DIR.glob('CLOSED/FIND-*.json')):
        try:
            e = convert_finding(p)
            if e:
                entries.append(e)
        except Exception:
            pass
    # DECISION
    for p in sorted(KNOWLEDGE_DIR.glob('DECISION/DECISION-*.md')):
        try:
            entries.append(convert_decision(p))
        except Exception:
            pass

    if dry_run:
        print(f'BOOTSTRAP_DRY_RUN: {len(entries)} entries would be created')
        for e in entries[:10]:
            print(f"  {e['trace_id']} | {e['source']['type']} | {e['actual']['result']} | {e.get('lesson','')[:40]}")
        return

    EXPERIENCE_PATH.parent.mkdir(parents=True, exist_ok=True)
    existing = []
    if EXPERIENCE_PATH.exists():
        existing = [l for l in EXPERIENCE_PATH.read_text().splitlines() if l.strip()]
    existing_ids = set()
    for line in existing:
        try:
            e = json.loads(line)
            existing_ids.add(e.get('trace_id'))
        except Exception:
            pass
    added = 0
    for e in entries:
        if e['trace_id'] not in existing_ids:
            existing.append(json.dumps(e, ensure_ascii=False))
            existing_ids.add(e['trace_id'])
            added += 1
    EXPERIENCE_PATH.write_text('\n'.join(existing) + '\n')
    print(f'BOOTSTRAP: {added} experiences added → {EXPERIENCE_PATH}')
    print(f'TOTAL: {len(existing_ids)} experiences')

def stats():
    if not EXPERIENCE_PATH.exists():
        print('No experiences.')
        return
    entries = []
    for line in EXPERIENCE_PATH.read_text().splitlines():
        try:
            entries.append(json.loads(line))
        except Exception:
            pass
    by_source = {}
    by_result = {}
    for e in entries:
        src = e.get('source', {}).get('type', 'unknown')
        res = e.get('actual', {}).get('result', 'unknown')
        by_source[src] = by_source.get(src, 0) + 1
        by_result[res] = by_result.get(res, 0) + 1
    print(f'Total experiences: {len(entries)}')
    print(f'By source: {json.dumps(by_source)}')
    print(f'By result: {json.dumps(by_result)}')

def main():
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(1)
    cmd = sys.argv[1]
    if cmd == 'run':
        dry_run = '--dry-run' in sys.argv
        run(type('Args', (), {'dry_run': dry_run})())
    elif cmd == 'stats':
        stats()
    else:
        print(f'unknown: {cmd}')
        sys.exit(1)

if __name__ == '__main__':
    main()
