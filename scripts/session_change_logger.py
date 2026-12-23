#!/usr/bin/env python3
"""session_change_logger.py — 세션 종료 시 변경 파일/커밋 수집.
제외: .git, runtime/, archive/, .pyc, .snapshot, backups/

Git ignore 또는 긴 세션의 mtime window 밖에 있는 변경은
SESSION_CHANGE_PATHS(운영 루트 기준, OS path separator로 구분)로 명시한다.
명시 경로는 해시와 함께 기록해 다음 세션이 실제 저장본을 재확인할 수 있다.
"""
import hashlib, json, sys, subprocess, os
from pathlib import Path
from datetime import datetime, timezone

HERMES_HOME = Path(os.environ.get('HERMES_HOME', Path.home()/'.hermes')).expanduser()
PROFILE = os.environ.get('HERMES_PROFILE', 'jiwoo_hermes_bot')
ts = sys.argv[1] if len(sys.argv) > 1 else datetime.now(timezone.utc).strftime('%Y%m%d_%H%M%S')
out = Path(sys.argv[2]) if len(sys.argv) > 2 else HERMES_HOME/'profiles'/PROFILE/'runtime'/f'session_changes_{ts}.json'
session_id = sys.argv[3] if len(sys.argv) > 3 and sys.argv[3] else None

EXCLUDE_PREFIXES = ('.git', 'runtime/', 'archive/', 'backups/', '__pycache__', '.snapshot')
EXCLUDE_SUFFIXES = ('.pyc', '.pyo', '.swp', '.tmp', '.log')

def should_include(path_str: str) -> bool:
    low = path_str.lower()
    if any(low.startswith(pre) for pre in EXCLUDE_PREFIXES):
        return False
    if any(low.endswith(suf) for suf in EXCLUDE_SUFFIXES):
        return False
    return True

changes = []


def add_explicit_paths() -> None:
    raw = os.environ.get("SESSION_CHANGE_PATHS", "")
    for entry in filter(None, raw.split(os.pathsep)):
        candidate = Path(entry)
        if not candidate.is_absolute():
            candidate = HERMES_HOME / candidate
        try:
            resolved = candidate.resolve(strict=True)
            relative = resolved.relative_to(HERMES_HOME)
        except (FileNotFoundError, ValueError):
            changes.append({"type": "explicit_path_error", "path": entry})
            continue
        if not resolved.is_file():
            changes.append({"type": "explicit_path_error", "path": str(relative), "reason": "not_file"})
            continue
        changes.append({
            "type": "explicit_path",
            "path": str(relative),
            "sha256": hashlib.sha256(resolved.read_bytes()).hexdigest(),
        })


add_explicit_paths()
git_repo = HERMES_HOME
try:
    status = subprocess.run(['git','-C',str(git_repo),'status','--short'], capture_output=True, text=True, timeout=60)
    for line in status.stdout.splitlines():
        parts = line.strip().split(maxsplit=1)
        if len(parts) == 2:
            p = parts[1]
            if should_include(p):
                changes.append({'type':'git_status','status':parts[0],'path':p})
    diff = subprocess.run(['git','-C',str(git_repo),'diff','--name-only'], capture_output=True, text=True, timeout=60)
    for line in diff.stdout.splitlines():
        p = line.strip()
        if p and should_include(p):
            changes.append({'type':'git_diff','path':p})
except Exception as e:
    changes.append({'type':'git_error','message':str(e)})

cutoff = datetime.now(timezone.utc).timestamp() - 10*60
for base in [HERMES_HOME/'governance', HERMES_HOME/'scripts', HERMES_HOME/'profiles'/PROFILE]:
    if not base.exists():
        continue
    for f in base.rglob('*'):
        if f.is_file() and f.stat().st_mtime > cutoff:
            rel = str(f.relative_to(HERMES_HOME))
            if should_include(rel):
                changes.append({'type':'fs_mtime','path':rel})

seen = set()
uniq = []
for c in changes:
    key = (c.get('type'), c.get('path'))
    if key in seen:
        continue
    seen.add(key)
    uniq.append(c)

git_count = sum(1 for c in uniq if c.get('type') in ('git_status','git_diff'))
mtime_count = sum(1 for c in uniq if c.get('type') == 'fs_mtime')
noise_ratio = round((mtime_count / max(len(uniq), 1)) * 100, 2)

out.parent.mkdir(parents=True, exist_ok=True)
payload = {
  'version': 3,
  'created_at': datetime.now(timezone.utc).isoformat(),
  'session_id': session_id,
  'changes': uniq,
  'metrics': {
    'total': len(uniq),
    'git_count': git_count,
    'fs_mtime_count': mtime_count,
    'fs_mtime_noise_ratio': noise_ratio,
    'mtime_window_minutes': 10,
  }
}
out.write_text(json.dumps(payload, ensure_ascii=False, indent=2))
print(f'session_changes={len(uniq)} noise_ratio={noise_ratio}% -> {out}')
