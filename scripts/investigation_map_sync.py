#!/usr/bin/env python3
"""Investigation map sync: AREA md files <-> INDEX.yaml integrity + status reconciliation.

Modes:
- sync (default): reconcile status from AREA files into INDEX.
- verify: report drift without writing.
- repair: reconcile status + auto-register orphan AREA files + remove dead AREA entries.
"""
import re
import sqlite3
from pathlib import Path
import yaml
from datetime import datetime, timezone
from investigation_lookup import (
    _save_index as _atomic_save_index, INDEX_PATH, AREAS_DIR,
)

# Read, resolve and write the same shared map even inside a profile worker.
HOME = INDEX_PATH.parents[2]
_ALLOWED_STATUSES = {
    '확정', '완료', '미확인', '폐기', '검증완료',
    '문제', '미확인-조사필요', '실패', '발견됨', '확인',
    'confirmed', 'verified', 'unverified', 'active', 'completed', 'deprecated', 'discovered', 'expired', 'stale-canonical-change', '진행중',
}
# 2026-09-06: Added '진행중' for 5-year sustainability - INDEX.yaml uses this hard-coded value
# Non-standard status values encountered in the wild → standard mapping
# Per investigation-map-status-normalization: only transform when meaning is clearly mappable
_STATUS_NORMALIZE = {
    '확인됨': '확정',
    'confirmed': '확정',
    'fixed': '완료',
    'resolved': '완료',
    'completed': '완료',
    'active': '진행중',
    'discovered': '발견됨',
    '부분확인': '미확인-조사필요',
    'partial': '미확인-조사필요',
    '진행중': '진행중',
    'stale-canonical-change': '미확인',  # 2026-09-06: DB status normalizing - requires re-investigation
}
_STATUS_RE = re.compile(r'^[ \t>]*[#>*\s-]*\s*상태\s*[:*]+\s*(.+)', re.M)


def _status_for_compare(value: str | None) -> str:
    """Compare Korean and legacy-English statuses by meaning, not spelling."""
    normalized = _STATUS_NORMALIZE.get(str(value or '').strip(), str(value or '').strip())
    return {
        'confirmed': '확정',
        'verified': '완료',
        'completed': '완료',
        'unverified': '미확인',
        'discovered': '발견됨',
        'active': '진행중',
        'deprecated': '폐기',
        'expired': '폐기',
    }.get(normalized, normalized)


def _now_iso():
    return datetime.now(timezone.utc).isoformat()


def _normalize_areas(index):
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


def _areas_to_list(areas):
    out = []
    for name, meta in areas.items():
        item = dict(meta)
        item.setdefault('name', name)
        out.append(item)
    return out


def _load_index():
    return yaml.safe_load(INDEX_PATH.read_text(encoding='utf-8')) or {'areas': {}}


def _save_index(index):
    _atomic_save_index(index)


def _read_area_status(path: Path) -> str | None:
    text = path.read_text(encoding='utf-8', errors='replace')
    m = _STATUS_RE.search(text)
    if not m:
        return None
    raw = m.group(1).strip()
    if raw.startswith(('"', "'")) and raw.endswith(('"', "'")):
        raw = raw[1:-1]
    raw = raw.split()[0]  # Take first token only
    if raw in _ALLOWED_STATUSES:
        return raw
    if raw in _STATUS_NORMALIZE:
        return _STATUS_NORMALIZE[raw]
    return None


def _derive_domain(rel_path: str) -> str:
    path = rel_path.lower()
    if 'governance/' in path:
        return 'governance'
    if 'knowledge' in path or 'youtube' in path or 'nas' in path or 'ocr' in path:
        return 'knowledge'
    if 'database' in path or path.startswith('db-'):
        return 'database'
    if 'skill' in path or 'skills' in path:
        return 'skills'
    return 'other'


def _hash_path(rel_path: str) -> str:
    import hashlib
    return hashlib.sha256(rel_path.encode('utf-8')).hexdigest()[:12]


def _area_meta_from_file(path: Path) -> dict:
    rel = str(path.relative_to(HOME))
    name = path.stem
    status = _read_area_status(path) or '미확인'
    domain = _derive_domain(rel)
    priority = 'high' if status in {'미확인', '문제', '발견됨'} else 'medium'
    return {
        'title': name,
        'path': rel,
        'path_type': 'file',
        'status': status,
        'last_verified': _now_iso(),
        'currently_valid': True,
        'lifecycle': 'active',
        'domain': domain,
        'priority': priority,
        'verification_contract': 'file-exists',
        'keywords': [name],
        'source_session': '',
        'source_file': '',
        'source_line': '',
        'related_skills': [],
        'canonical_for_path': True,
        'dedupe_action': 'canonical',
        'path_stable_id': _hash_path(rel),
        'name': name,
    }


def verify(index=None):
    """Return drift report without writing."""
    if index is None:
        index = _load_index()
    areas = _normalize_areas(index)

    status_updates = []
    missing = []
    orphans = []
    external_issues = []

    # Separate AREA file entries from others
    area_file_entries = {}
    other_entries = {}
    for name, meta in areas.items():
        path_type = str(meta.get('path_type', '')).lower()
        rel = meta.get('path', '')
        if path_type == 'file' and rel.startswith('governance/investigation/AREAS/') and rel.endswith('.md'):
            area_file_entries[name] = meta
        else:
            other_entries[name] = meta

    # Check AREA file entries
    for name, meta in area_file_entries.items():
        rel = meta.get('path', '')
        area_path = HOME / rel
        if not area_path.exists() or not area_path.is_file():
            missing.append((name, rel))
            continue
        file_status = _read_area_status(area_path)
        if file_status is None:
            continue
        idx_status = meta.get('status')
        if _status_for_compare(idx_status) != _status_for_compare(file_status):
            status_updates.append((name, idx_status, file_status, rel))

    # Detect orphan AREA files on disk (not represented anywhere in INDEX)
    disk_files = {str(p.relative_to(HOME)) for p in AREAS_DIR.glob('*.md') if p.is_file()}
    all_indexed_paths = {meta.get('path', '') for meta in areas.values()}
    for rel in sorted(disk_files - all_indexed_paths):
        orphans.append(rel)

    # Quick check on other entries (external/glob/directory)
    for name, meta in other_entries.items():
        path_type = str(meta.get('path_type', '')).lower()
        rel = meta.get('path', '')
        if not rel:
            continue
        p = HOME / rel
        if path_type == 'directory' and not p.exists():
            external_issues.append((name, rel, 'directory missing'))
        elif path_type == 'external' and not p.exists():
            # External may be outside HOME; only flag if it looks like it should exist
            # Some legacy entries document a symlink as "link -> target".
            # Validate the actual link path, not the human-readable suffix.
            external_path = str(rel).split(' -> ', 1)[0]
            if external_path.startswith('/') and not Path(external_path).exists():
                external_issues.append((name, rel, 'external path missing'))
        elif path_type == 'glob':
            # Check if glob matches anything
            matches = list(HOME.glob(rel))
            if not matches:
                external_issues.append((name, rel, 'glob matches nothing'))

    return {
        'status_updates': status_updates,
        'missing': missing,
        'orphans': orphans,
        'external_issues': external_issues,
    }


def repair(dry_run=False, reconcile_status=True, remove_missing=True):
    """Fix path integrity and status drift for AREA files.

    ``--repair`` remains the full reconciliation path.  Callers that only
    need to register new AREA files must use ``--register-orphans`` so a
    narrow repair cannot silently rewrite unrelated historical statuses.
    """
    index = _load_index()
    areas = _normalize_areas(index)

    report = verify(index)
    updates = list(report['status_updates']) if reconcile_status else []
    missing = list(report['missing']) if remove_missing else []
    orphans = list(report['orphans'])

    area_file_entries = {}
    other_entries = {}
    for name, meta in areas.items():
        path_type = str(meta.get('path_type', '')).lower()
        rel = meta.get('path', '')
        if path_type == 'file' and rel.startswith('governance/investigation/AREAS/') and rel.endswith('.md'):
            area_file_entries[name] = meta
        else:
            other_entries[name] = meta

    # Remove dead AREA entries (missing files)
    removed = []
    for name, rel in missing:
        if name in area_file_entries:
            del area_file_entries[name]
            removed.append((name, rel))

    # Register orphan AREA files
    registered = []
    disk_files = {str(p.relative_to(HOME)) for p in AREAS_DIR.glob('*.md') if p.is_file()}
    for rel in sorted(orphans):
        p = HOME / rel
        if not p.exists() or not p.is_file():
            continue
        base_name = p.stem
        # Prevent name collision with any existing INDEX entry
        name = base_name
        if name in area_file_entries or name in other_entries:
            name = f"{base_name}-area"
            suffix = 2
            while name in area_file_entries or name in other_entries:
                name = f"{base_name}-area-{suffix}"
                suffix += 1
        meta = _area_meta_from_file(p)
        meta['name'] = name
        area_file_entries[name] = meta
        registered.append((name, rel))

    # Apply status updates
    for name, old, new, rel in updates:
        if name in area_file_entries:
            area_file_entries[name]['status'] = new

    # Rebuild index
    merged = dict(other_entries)
    merged.update(area_file_entries)
    index['areas'] = _areas_to_list(merged)

    if not dry_run and (updates or missing or orphans):
        _save_index(index)

    return {
        'status_updates': updates,
        'missing': missing,
        'removed': removed,
        'orphans': orphans,
        'registered': registered,
        'external_issues': report['external_issues'],
    }


def sync(dry_run=False):
    """Sync INDEX with DB verification results (DB is source of truth for status).
    
    5-year sustain principle: investigation_facts.db contains actual verification.
    INDEX is SSOT - DB results must be reflected, not overwritten by AREA files.
    
    CRITICAL: This function MUST enforce DB status as truth, regardless of 
    what AREA files or INDEX currently contains.
    
    Matching strategy: 
    1. Direct name match (when DB area name matches INDEX name exactly)
    2. Path-based inference (extract key from path and find matching DB record)
    """
    index = _load_index()
    areas = _normalize_areas(index)
    updates = []
    missing = []
    
    # Load DB verification results
    DB_PATH = HOME / 'runtime' / 'state' / 'investigation_facts.db'
    if DB_PATH.exists():
        conn = sqlite3.connect(str(DB_PATH), timeout=15)
        cursor = conn.cursor()
        
        # Load all entries ordered by verified_at DESC (most recent first)
        cursor.execute("""
            SELECT area, status, keyword, verified_at 
            FROM investigation_facts 
            ORDER BY verified_at DESC
        """)
        all_rows = cursor.fetchall()
        
        # Status priority mapping: higher number = higher status priority
        # 'confirmed' (확정) > 'completed'/'verified' (완료) > 'discovered' (발견됨)
        _STATUS_PRIORITY = {
            'confirmed': 5, 'active': 2, 'verified': 3, 'completed': 3,
            'partial': 1,
            'unverified': 2, 'discovered': 1, 'stale-canonical-change': 0,
            'deprecated': -1, 'expired': -1, 'fixed': 2, 'resolved': 3,
        }
        
        db_facts = {}
        for row in all_rows:
            area, status, keyword, verified_at = row
            new_priority = _STATUS_PRIORITY.get(status, -999)
            
            if area not in db_facts:
                db_facts[area] = status
            else:
                # Take the HIGHER priority status (not just first by verified_at)
                existing_priority = _STATUS_PRIORITY.get(db_facts[area], -999)
                if new_priority > existing_priority:
                    db_facts[area] = status
                # Always override if this is session-investigation-auto-promotion
                if keyword == 'session-investigation-auto-promotion':
                    db_facts[area] = status
        
        conn.close()
    else:
        db_facts = {}
    
    # Status normalization: DB → INDEX
    # DB 'confirmed' = proven verified → INDEX '확정'
    # DB 'stale-canonical-change' = needs re-investigation → INDEX '미확인'
    DB_STATUS_MAP = {
        'confirmed': '확정',
        'verified': '완료',
        'unverified': '미확인',
        'active': '진행중',
        'partial': '미확인-조사필요',
        'stale-canonical-change': '미확인',  
        'fixed': '완료',
        'completed': '완료',
        'discovered': '발견됨',
        'deprecated': '폐기',
        'expired': '폐기',
    }
    
    # Helper: Find DB status by inferring relationship from path
    def find_db_status_for_path(index_name, path):
        """Try to match INDEX entry to DB record based on path inference."""
        # Extract potential key from path (filename without extension)
        path_key = Path(path).stem if path else ''
        
        # Direct match: name equals path key
        if path_key == index_name:
            if index_name in db_facts:
                return db_facts[index_name], 'direct-path-match'
        
        # Substring match: path key is contained in DB name or vice versa
        for db_name, status in db_facts.items():
            if path_key in db_name or db_name in path_key:
                return status, 'substring-match'
        
        # Pattern match: check for common prefixes/suffixes
        # e.g., 'relay-runtime' matches 'hermes-agent/agent/relay_runtime.py'
        path_lower = path.lower()
        for db_name, status in db_facts.items():
            db_lower = db_name.lower().replace('-', '_')
            name_lower = index_name.lower().replace('-', '_')
            if name_lower in db_lower or db_lower in name_lower:
                return status, 'pattern-match'
        
        return None, None
    
    # CRITICAL FIX: Always apply DB status first, treat AREA file as fallback ONLY
    for name, meta in areas.items():
        path_type = str(meta.get('path_type', '')).lower()
        rel = meta.get('path', '')
        
        # Skip non-file entries (directory, external, glob)
        if path_type in {'directory', 'external', 'glob'}:
            continue
        if not rel:
            continue
        area_path = HOME / rel
        if not area_path.exists() or not area_path.is_file():
            missing.append((name, rel))
            continue
        
        # CRITICAL: Check DB first - always prioritize DB status
        db_status = None
        db_status_source = None
        
        # Strategy 1: Direct name match
        if name in db_facts:
            db_status = db_facts[name]
            db_status_source = 'name'
        
        # Strategy 2: Path-based inference (only for AREA.md files)
        if db_status is None and rel.startswith('governance/investigation/AREAS/'):
            inferred_status, source = find_db_status_for_path(name, rel)
            if inferred_status:
                db_status = inferred_status
                db_status_source = f'path-inference ({source})'
        
        # Apply DB status if found
        if db_status is not None:
            target_status = DB_STATUS_MAP.get(db_status, db_status)
            current_status = meta.get('status')
            if current_status != target_status:
                updates.append((name, current_status, target_status, rel, f'DB 우선 적용 ({db_status_source})'))
                if not dry_run:
                    meta['status'] = target_status
        # REMOVED: AREA file fallback logic (was causing dekae-ciping)
    
    if not dry_run and updates:
        index['areas'] = _areas_to_list(areas)
        _save_index(index)
    
    return {'updates': updates, 'missing': missing}


def main():
    import sys
    _args = sys.argv[1:]
    _usage = "사용법: investigation_map_sync.py [--verify|--repair|--register-orphans] [--dry-run]  (무인자=동기화)"
    if _args in (["-h"], ["--help"]):
        print(_usage); sys.exit(0)
    _modes = [a for a in _args if a in ("--verify", "--repair", "--register-orphans")]
    if len(_modes) > 1 or len(_args) != len(set(_args)) or any(a not in ("--verify", "--repair", "--register-orphans", "--dry-run") for a in _args):
        print(_usage, file=sys.stderr); sys.exit(2)
    mode = _modes[0][2:] if _modes else 'sync'
    dry = '--dry-run' in _args

    if mode == 'verify':
        result = verify()
        print(f"status drift: {len(result['status_updates'])}")
        for name, old, new, rel in result['status_updates']:
            print(f"  {name}: {old} -> {new} ({rel})")
        print(f"missing AREA files: {len(result['missing'])}")
        for name, rel in result['missing']:
            print(f"  {name}: {rel}")
        print(f"orphan AREA files (on disk, not in INDEX): {len(result['orphans'])}")
        for rel in result['orphans']:
            print(f"  {rel}")
        print(f"external issues: {len(result['external_issues'])}")
        for name, rel, issue in result['external_issues']:
            print(f"  {name}: {rel} ({issue})")
        if not any([result['status_updates'], result['missing'], result['orphans'], result['external_issues']]):
            print("INDEX and AREA files are fully consistent.")
        sys.exit(0 if not any([result['status_updates'], result['missing'], result['orphans']]) else 1)

    if mode == 'repair':
        result = repair(dry_run=dry)
        print(f"status updates: {len(result['status_updates'])}")
        for name, old, new, rel in result['status_updates']:
            print(f"  {name}: {old} -> {new} ({rel})")
        print(f"missing AREA files removed from INDEX: {len(result['removed'])}")
        for name, rel in result['removed']:
            print(f"  {name}: {rel}")
        print(f"orphan AREA files registered: {len(result['registered'])}")
        for name, rel in result['registered']:
            print(f"  {name}: {rel}")
        print(f"external issues (not auto-fixed): {len(result['external_issues'])}")
        for name, rel, issue in result['external_issues']:
            print(f"  {name}: {rel} ({issue})")
        if not any([result['status_updates'], result['removed'], result['registered'], result['missing']]):
            print("INDEX and AREA files are in sync.")
        sys.exit(0)

    if mode == 'register-orphans':
        result = repair(dry_run=dry, reconcile_status=False, remove_missing=False)
        print(f"orphan AREA files registered: {len(result['registered'])}")
        for name, rel in result['registered']:
            print(f"  {name}: {rel}")
        print("status reconciliation skipped")
        print("missing-entry removal skipped")
        sys.exit(0)

    # Default sync mode
    result = sync(dry_run=dry)
    print(f"status updates: {len(result['updates'])}")
    for update in result['updates']:
        if len(update) == 5:
            name, old, new, rel, reason = update
            print(f"  {name}: {old} -> {new} ({rel}) [{reason}]")
        else:
            name, old, new, rel = update
            print(f"  {name}: {old} -> {new} ({rel})")
    if result['missing']:
        print(f"missing area files: {len(result['missing'])}")
        for name, rel in result['missing']:
            print(f"  {name}: {rel}")
    if not result['updates'] and not result['missing']:
        print("INDEX and AREA files are in sync.")


if __name__ == '__main__':
    main()
