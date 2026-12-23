#!/usr/bin/env python3
"""Investigation session finalization: auto-promote session-harvest findings.

This script runs at session end to:
1. Find "발견됨" (discovered) entries from session-harvest
2. Apply verification rules to promote status:
   - 발견됨 → 검증됨 (when evidence exists)
   - 검증됨 → 정본 (when execution path confirmed)

5-year sustain: This maintains the lifecycle:
  발견됨 → 검증됨 → 정본
  Changes are tracked via canonical hash, triggering re-validation when needed.
"""

from pathlib import Path
import sqlite3
from datetime import datetime, timezone, timedelta
import yaml
import subprocess
import sys
import os
from investigation_lookup import _save_index as _atomic_save_index

HOME = Path(os.environ.get("HERMES_HOME", "/home/fred9303/.hermes"))
if not HOME.exists():
    HOME = Path.home() / '.hermes'
INDEX_PATH = HOME / 'governance' / 'investigation' / 'INDEX.yaml'
DB_PATH = HOME / 'runtime' / 'state' / 'investigation_facts.db'

# DB schema: id, area, keyword, summary, source_session, verified_at, ttl_until, freshness_days, evidence_paths, status

def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _load_index() -> dict:
    return yaml.safe_load(INDEX_PATH.read_text(encoding='utf-8')) or {'areas': {}}


def _save_index(index: dict) -> None:
    _atomic_save_index(index)


def _normalize_areas(index: dict) -> dict:
    raw = index.get('areas', {})
    if isinstance(raw, dict):
        return raw
    if isinstance(raw, list):
        out = {}
        for item in raw:
            if isinstance(item, dict):
                name = item.get('name') or item.get('identifier') or ''
                if name:
                    out[name] = item
        return out
    return {}


def _areas_to_list(areas: dict) -> list:
    out = []
    for name, meta in areas.items():
        item = dict(meta)
        item.setdefault('name', name)
        out.append(item)
    return out


def _check_file_exists(path: str) -> bool:
    """Verify file actually exists on disk."""
    p = HOME / path if not Path(path).is_absolute() else Path(path)
    return p.exists() and p.is_file()


def _check_execution_path(path: str) -> dict:
    """Check if file is actually used in execution (import, systemd, cron)."""
    p = HOME / path if not Path(path).is_absolute() else Path(path)
    if not p.exists() or not p.is_file():
        return {'exists': False, 'used': False, 'reason': 'file_not_found'}

    rel_path = str(p.relative_to(HOME)) if p.is_absolute() and str(p).startswith(str(HOME)) else path

    # Check imports in Python files
    result = {'exists': True, 'used': False, 'import_lines': [], 'systemd_targets': []}

    # Search for imports
    try:
        find_result = subprocess.run(
                    ['grep', '-r', f'"{rel_path}"', str(HOME / 'libs'), str(HOME / 'core'), str(HOME / 'hermes-agent'), str(HOME / 'services'), str(HOME / 'scripts')],
                    stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True,
                    timeout=30, capture_output=True
                )
        if find_result.returncode == 0:
            result['import_lines'] = find_result.stdout.strip().split('\n')[:5]
            if result['import_lines']:
                result['used'] = True

    except Exception:
        pass

    # Check systemd service includes
    systemd_dir = HOME / 'systemd' / 'user'
    if systemd_dir.exists():
        try:
            for svc in systemd_dir.glob('*.service'):
                content = svc.read_text(encoding='utf-8')
                if str(p) in content or rel_path in content:
                    result['systemd_targets'].append(svc.name)
        except Exception:
            pass

    result['used'] = result['used'] or bool(result['systemd_targets'])

    return result


def _promote_session_harvest_findings() -> dict:
    """Find and promote session-harvest findings based on evidence."""
    index = _load_index()
    areas = _normalize_areas(index)

    # Find session-harvest entries with "발견됨" status
    findings_to_promote = []
    for name, meta in list(areas.items()):
        if meta.get('source_file', '').endswith('SESSION_RESUME.md') and meta.get('status') in ('발견됨', 'discovered'):
            findings_to_promote.append((name, meta))

    if not findings_to_promote:
        return {'promoted': [], 'unchanged': [], 'message': 'No session-harvest findings to promote'}

    promoted = []
    unchanged = []

    for name, meta in findings_to_promote:
        path = meta.get('path', '')
        if not path:
            unchanged.append(name)
            continue

        # Step 1: Verify file existence
        if not _check_file_exists(path):
            # File doesn't exist - mark as 폐기 if appropriate
            meta['status'] = '폐기'
            meta['currently_valid'] = False
            meta['last_verified'] = _now_iso()
            unchanged.append(f"{name}: 파일 미존재 → 폐기")
            continue

        # Step 2: Check execution usage
        exec_check = _check_execution_path(path)
        if exec_check['used']:
            # Has verified usage → promote to 정본
            meta['status'] = '확정'
            meta['lifecycle'] = 'completed'
            meta['currently_valid'] = True
            meta['last_verified'] = _now_iso()
            meta['verification_contract'] = 'runtime-proof'
            promoted.append({
                'area': name,
                'old_status': '발견됨',
                'new_status': '확정',
                'evidence': exec_check,
            })
        elif exec_check['exists']:
            # Exists but not used in execution → 검증됨 (exists but needs manual verification)
            meta['status'] = '완료'
            meta['lifecycle'] = 'active'
            meta['currently_valid'] = True
            meta['last_verified'] = _now_iso()
            meta['verification_contract'] = 'file-exists'
            promoted.append({
                'area': name,
                'old_status': '발견됨',
                'new_status': '완료',
                'evidence': {'exists': True, 'used': False, 'reason': 'exists_but_no_execution_evidence'},
            })
        else:
            unchanged.append(f"{name}: 검증불가")

    # Save updated index
    if promoted or unchanged:
        index['areas'] = _areas_to_list(areas)
        _save_index(index)

    return {
        'promoted': promoted,
        'unchanged': unchanged,
        'total_findings': len(findings_to_promote),
    }


def _update_db_with_verified_status(promoted_findings: list) -> dict:
    """Update DB with verification results for promoted findings.
    
    DB schema: id, area, keyword, summary, source_session, verified_at, ttl_until, freshness_days, evidence_paths, status
    """
    if not DB_PATH.exists() or not promoted_findings:
        return {'updated': [], 'total': 0}

    conn = sqlite3.connect(str(DB_PATH), timeout=15)
    cur = conn.cursor()

    updated = []
    for finding in promoted_findings:
        area = finding['area']
        target_status = 'confirmed' if finding['new_status'] == '확정' else 'verified'

        # Use area, keyword, source_session as unique key per UNIQUE INDEX
        now_iso = _now_iso()
        ttl_until = (datetime.now(timezone.utc) + timedelta(days=30)).isoformat()
        cur.execute('''
            INSERT INTO investigation_facts 
                (area, status, keyword, verified_at, ttl_until, freshness_days, evidence_paths, source_session, summary)
            VALUES (?, ?, ?, ?, ?, 30, '', ?, '')
            ON CONFLICT(area, keyword, source_session) DO UPDATE SET
                status = excluded.status,
                verified_at = excluded.verified_at
        ''', (area, target_status, 'session-investigation-auto-promotion', now_iso, ttl_until, 'auto-promotion'))
        updated.append(area)

    if updated:
        conn.commit()
    conn.close()

    return {'updated': updated, 'total': len(updated)}


def main():
    """Main entry point for session finalization."""
    result = _promote_session_harvest_findings()

    # Update DB with verified status
    db_result = _update_db_with_verified_status(result['promoted'])

    # Summary output
    print(f"Session harvest finalization complete:")
    print(f"  Findings promoted: {len(result['promoted'])}")
    for p in result['promoted']:
        print(f"    - {p['area']}: {p['old_status']} → {p['new_status']}")
    print(f"  Unchanged: {len(result['unchanged'])}")
    print(f"  DB updated: {db_result['total']} entries")

    # Signal completion
    if result['promoted'] or not result['unchanged']:
        print("STATUS: SUCCESS")
        return 0
    else:
        print("STATUS: NEEDS_ATTENTION")
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
