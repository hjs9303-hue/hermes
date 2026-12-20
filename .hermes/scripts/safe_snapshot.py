#!/usr/bin/env python3

import sys
from pathlib import Path
try:
    from scripts.validation.output_contract import emit, ok, fail, warn
except ModuleNotFoundError:
    from validation.output_contract import emit, ok, fail, warn

"""
safe_snapshot.py - 변경 전 L0 스냅샷 자동 생성
기존 백업 구조와 호환, tar 생성 + sha256 + 롤백 스크립트 자동 생성
"""
import tarfile
import hashlib
import os
import sys
import json
import time
import shutil
from datetime import datetime
from pathlib import Path


def sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b''):
            h.update(chunk)
    return h.hexdigest()


def create_snapshot(
    source_dir: str,
    exclude_dirs: list,
    staging_dir: str,
) -> dict:
    ts = datetime.now().strftime('%Y%m%d_%H%M%S')
    snap_name = f"pre_change_{ts}"
    tar_path = os.path.join(staging_dir, f"{snap_name}.tar.gz")
    sha_path = tar_path + '.sha256'
    rollback_path = os.path.join(staging_dir, f"rollback_{ts}.sh")
    manifest_path = os.path.join(staging_dir, "change_manifest.jsonl")

    os.makedirs(staging_dir, exist_ok=True)
    source = Path(source_dir).resolve()

    # tar 생성
    print(f"[SNAPSHOT] source={source} exclude={exclude_dirs}")
    with tarfile.open(tar_path, 'w:gz', compresslevel=1) as tar:
        for item in sorted(source.rglob('*')):
            if not item.exists():
                continue
            # 제외 디렉터리 체크
            rel = item.relative_to(source)
            skip = any(
                (source / ex).resolve() in item.parents or
                item == (source / ex).resolve()
                for ex in exclude_dirs
                if (source / ex).exists()
            )
            if skip:
                continue
            arcname = str(Path('.hermes') / rel)
            if item.is_file() and not item.is_symlink():
                tar.add(item, arcname=arcname, recursive=False)
            elif item.is_symlink():
                tar.add(item, arcname=arcname, recursive=False)

    # sha256
    sha = sha256_file(tar_path)
    with open(sha_path, 'w') as f:
        f.write(f"{sha}  {os.path.basename(tar_path)}\n")

    size_mb = os.path.getsize(tar_path) / 1024 / 1024

    # 롤백 스크립트
    rollback_script = f"""#!/bin/bash
set -euo pipefail
SNAP_TAR="{tar_path}"
SNAP_SHA="{sha_path}"
ROLLBACK_DIR="$HOME/.hermes/backups/_rollback_{ts}"
echo "[$(date '+%Y-%m-%d %H:%M:%S')] ROLLBACK_START"
mkdir -p "$ROLLBACK_DIR"
tar czf "$ROLLBACK_DIR/post_change.tar.gz" -C "$HOME" .hermes \
  {' '.join('--exclude=' + ex for ex in exclude_dirs)} 2>/dev/null || true
tar xzf "$SNAP_TAR" -C "$HOME" 2>/dev/null
echo "[$(date '+%Y-%m-%d %H:%M:%S')] ROLLBACK_OK restored={snap_name}"
"""
    with open(rollback_path, 'w') as f:
        f.write(rollback_script)
    os.chmod(rollback_path, 0o755)

    # manifest
    entry = {
        'time': datetime.now().isoformat(),
        'event': 'SNAPSHOT_CREATED',
        'name': snap_name,
        'tar_path': tar_path,
        'sha_path': sha_path,
        'sha256': sha,
        'size_mb': round(size_mb, 2),
        'rollback': rollback_path,
    }
    with open(manifest_path, 'a') as f:
        f.write(json.dumps(entry, ensure_ascii=False) + '\n')

    print(f"[OK] SNAPSHOT_CREATED")
    print(f"  name:      {snap_name}")
    print(f"  tar:       {tar_path}")
    print(f"  sha256:    {sha}")
    print(f"  size:      {size_mb:.1f} MB")
    print(f"  rollback:  {rollback_path}")
    return entry


def main():
    # HERMES_HOME은 profile-local일 수 있으므로 실제 .hermes 루트를 사용
    source_dir = '/home/fred9303/.hermes'
    staging_dir = os.path.join(source_dir, 'backups', 'staging')
    exclude_dirs = [
        'logs', 'backups', 'state', 'cache', 'tmp',
        '_reports', '_meta_loop_out', '_archive',
    ]

    if len(sys.argv) > 1:
        staging_dir = sys.argv[1]
    if len(sys.argv) > 2:
        exclude_dirs = sys.argv[2:]

    try:
        entry = create_snapshot(source_dir, exclude_dirs, staging_dir)
        sys.exit(emit(entry))
    except Exception as e:
        print(f"[ERROR] {e}", file=sys.stderr)
        sys.exit(1)


if __name__ == '__main__':
    main()
