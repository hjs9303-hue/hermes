#!/usr/bin/env python3
"""knowledge_promoter.py — PROMOTION_QUEUE candidate를 Knowledge Core로 승격.
주의: 이 스크립트는 직접 호출하지 말라.
승격 판단의 단일 권위는 candidate_approve_runner.py이다.
이 스크립트는 안전 게이트만 보유하며, session_cleanup_protocol.sh는
candidate_approve_runner.py만 호출한다.
"""
import json, os, sys, re
from datetime import datetime, timezone
from pathlib import Path

HERMES_HOME = Path.home() / '.hermes'
PROFILE = os.environ.get('HERMES_PROFILE', 'jiwoo_hermes_bot')
_promotion_queue_profile = HERMES_HOME / 'profiles' / PROFILE / 'governance' / 'PROMOTION_QUEUE'
queue = _promotion_queue_profile if _promotion_queue_profile.exists() else HERMES_HOME / 'governance' / 'PROMOTION_QUEUE'
knowledge_root = HERMES_HOME / 'governance' / 'knowledge'

def extract_type(candidate: dict) -> str:
    try:
        data = json.loads(candidate.get('content', '{}'))
        return data.get('source_section', data.get('type', 'TASK')).upper()
    except Exception:
        return 'TASK'

def quality_score(candidate: dict) -> int:
    try:
        data = json.loads(candidate.get('content', '{}'))
        return data.get('quality_score', 0)
    except Exception:
        return 0

def candidate_requires_human(candidate: dict, ftype: str, score: int) -> bool:
    raw = candidate.get('requires_human_approval')
    if raw is not None:
        return str(raw).lower() not in ('false', '0', 'no')
    if ftype in ('DECISION', 'INCIDENT'):
        return score < 30
    if ftype == 'LESSON':
        return score < 70
    return score < 70

_NEEDS_HUMAN_PATTERNS = [
    "decision", "결정", "policy", "규칙", "rule", "governance",
    "approval", "human", "p0", "p1",
]

def _needs_human_by_pattern(candidate: dict) -> bool:
    blob = (candidate.get('title', '') + ' ' + candidate.get('content', '')).lower()
    return any(k in blob for k in _NEEDS_HUMAN_PATTERNS)

def _severity_ok(candidate: dict) -> bool:
    try:
        data = json.loads(candidate.get('content', '{}'))
        return data.get('severity', 'P3').upper() not in ('P0', 'P1')
    except Exception:
        return True

def _source_ok(candidate: dict) -> bool:
    try:
        data = json.loads(candidate.get('content', '{}'))
        src = data.get('source', '').lower()
        return 'session_harvest' not in src
    except Exception:
        return True

def target_dir(ftype: str) -> Path:
    if ftype == 'DECISION':
        return knowledge_root / 'DECISION'
    if ftype == 'INCIDENT':
        return knowledge_root / 'INCIDENT'
    if ftype == 'LESSON':
        return knowledge_root / 'LESSON'
    return knowledge_root / 'P2_BACKLOG' / 'items'

def clean_title(text: str) -> str:
    text = re.sub(r'\[x\]\s*', '', text)
    text = re.sub(r'[^a-zA-Z0-9_\- ]+', ' ', text)
    return text.strip()[:120]

def main():
    if not queue.exists():
        print('promotion queue missing')
        sys.exit(2)
    files = sorted(queue.glob('*.json'))
    print(f'promoter: loaded {len(files)} candidates')
    safe = []
    unsafe = []
    for f in files:
        try:
            candidate = json.loads(f.read_text(encoding='utf-8'))
        except Exception:
            continue
        score = quality_score(candidate)
        ftype = extract_type(candidate)
        human_required = candidate_requires_human(candidate, ftype, score)
        if human_required:
            unsafe.append((f.name, 'requires_human_approval'))
            continue
        if not _severity_ok(candidate):
            unsafe.append((f.name, 'P0/P1 severity'))
            continue
        if not _source_ok(candidate):
            unsafe.append((f.name, 'session_harvest source blocked'))
            continue
        if not _needs_human_by_pattern(candidate):
            unsafe.append((f.name, 'blocked pattern in title/content'))
            continue
        target = target_dir(ftype)
        safe.append((f.name, str(target)))
    for name, target_path in safe:
        print(f'promoter: safe {name} -> {target_path}')
    for name, reason in unsafe:
        print(f'promoter: blocked {name} — {reason}')
    print(f'promoter: safe={len(safe)} blocked={len(unsafe)}')
    sys.exit(0 if len(unsafe) == 0 else 2)

if __name__ == '__main__':
    main()
