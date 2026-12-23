#!/usr/bin/env python3
"""
state_db_retention: state.db 보관 정책 확인
- inactive 비율 계산시 compacted 메시지는 제외 (압축 보관은 정상)
"""
from pathlib import Path
import sqlite3

HERMES = Path.home() / '.hermes'
PROFILES = [
    'jiwoo_hermes_bot', 'supervisor_bot', 'hermes_gpt3_bot',
    'hermes_gpt4_bot', 'hermes_gpt12_bot', 'jiwoo_investing_bot'
]

def run(policy, hermess_root, profiles, auto_repair):
    findings = []
    syncs = []
    for profile in profiles:
        db = hermess_root / 'runtime' / 'state' / f'{profile}' / 'state.db'
        if not db.exists():
            db = hermess_root / 'resources' / 'state' / f'{profile}.db'
        if not db.exists():
            findings.append(('WARNING', f'{profile}: state.db 없음'))
            continue
        try:
            con = sqlite3.connect(db, timeout=15)
            cur = con.cursor()
            cur.execute("SELECT COUNT(*) FROM messages WHERE compacted=0 OR compacted IS NULL")
            total = cur.fetchone()[0]
            cur.execute("SELECT COUNT(*) FROM messages WHERE compacted=0 AND active=0")
            inactive = cur.fetchone()[0]
            con.close()
            ratio = (inactive / total * 100) if total > 0 else 0
            syncs.append((profile, f'uncompacted_inactive={inactive}, ratio={ratio:.1f}%'))
            if ratio > 30:
                findings.append(('WARNING', f'{profile}: inactive 비율 높음 {ratio:.1f}%'))
        except Exception as e:
            findings.append(('ERROR', f'{profile}: state_db 조회 실패 {e}'))
    return findings, syncs
