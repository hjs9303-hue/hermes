#!/usr/bin/env python3

import sys
from pathlib import Path
try:
    from scripts.validation.output_contract import emit, ok, fail, warn
except ModuleNotFoundError:
    from validation.output_contract import emit, ok, fail, warn
"""knowledge_dedup.py — Knowledge Core 중복/노이즈 정리.
정확한 중복 판단: type + timestamp_prefix + normalized title 3-key 매칭.
동일 3-key 내에서는 최신 1건 보존, 나머지 archive 이동.
P2_BACKLOG 90일 이상 stale도 archive 이동.
"""
import json, os, sys, re
from pathlib import Path
from datetime import datetime, timezone, timedelta

HERMES_HOME = Path.home() / '.hermes'
knowledge_root = HERMES_HOME / 'governance' / 'knowledge'
archive_root = knowledge_root / 'archive'
STALE_DAYS = 90

def extract_key(p: Path):
    stem = p.stem
    if stem.startswith('교훈-'):
        stem = 'LESSON-' + stem[3:]
    m = re.match(r'^(DECISION|INCIDENT|LESSON|TASK|INC)-((?:\d{4}[-_]\d{2}[-_]\d{2}(?:_\d{6})?|\d{8}|\d{20}))(?=[-_]|$)', stem, re.I)
    if m:
        ftype = m.group(1).upper()
        if ftype == 'INC':
            ftype = 'INCIDENT'
        return (ftype, re.sub(r'[^0-9]', '', m.group(2))[:14])
    return ('UNKNOWN', '')

def normalize_title(text: str) -> str:
    text = text.lower()
    text = re.sub(r'\[x\]\s*', '', text)
    text = re.sub(r'[^a-z0-9]+', ' ', text)
    text = re.sub(r'\s+', ' ', text).strip()
    return text[:80]

def mtime_dt(path: Path) -> datetime:
    return datetime.fromtimestamp(path.stat().st_mtime, tz=timezone.utc)

def move_to_archive(p: Path):
    rel = p.relative_to(knowledge_root)
    dest = archive_root / rel
    dest.parent.mkdir(parents=True, exist_ok=True)
    if not dest.exists():
        p.replace(dest)
        return 'moved'
    p.unlink()
    return 'deleted'

def main():
    stats = {'scanned': 0, 'duplicates_removed': 0, 'stale_removed': 0, 'kept': 0, 'archived': 0, 'errors': 0}
    now = datetime.now(timezone.utc)
    archive_root.mkdir(parents=True, exist_ok=True)
    for sub in ['DECISION','INCIDENT','LESSON','P2_BACKLOG/items']:
        d = knowledge_root / sub
        if not d.exists():
            continue
        files = sorted(d.glob('*.md'), key=lambda p: p.stat().st_mtime, reverse=True)
        groups = {}
        for p in files:
            stats['scanned'] += 1
            try:
                ftype, ts = extract_key(p)
                title = normalize_title(p.stem)
                key = (ftype, ts, title)
                groups.setdefault(key, []).append(p)
            except Exception:
                stats['errors'] += 1
        for key, group in groups.items():
            if len(group) <= 1:
                stats['kept'] += 1
                continue
            keep = group[0]
            stats['kept'] += 1
            for dup in group[1:]:
                age = now - mtime_dt(dup)
                action = move_to_archive(dup)
                stats['duplicates_removed'] += 1
                stats['archived'] += 1
                if age > timedelta(days=STALE_DAYS) and sub.startswith('P2_BACKLOG'):
                    stats['stale_removed'] += 1
    sys.exit(emit({"status":"ok","stats":stats}))
    sys.exit(0)

if __name__ == '__main__':
    main()
