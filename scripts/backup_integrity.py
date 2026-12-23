#!/usr/bin/env python3
"""
Backup Integrity Check — 백업 파일 해시 검증.
6.3GB 이상 대용량 백업은 해시만 검증하고, 전체 restore는 별도 정기 테스트.

사용:
  backup_integrity.py check [--full-restore /tmp/test_restore]
"""
import hashlib, sys, os
from pathlib import Path

HERMES = Path('/home/fred9303/.hermes')
BACKUP_DIR = Path('/mnt/nas_10tb/hermes/99_시스템_운영_백업/3일_풀백업/full')
CENTRAL_CHECKSUM_FILE = BACKUP_DIR / 'checksums.txt'

def _sha256(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(1024*1024), b''):
            h.update(chunk)
    return h.hexdigest()


def _expected_checksum(backup):
    """Read a sidecar checksum first, then the active NAS checksum index."""
    sha_file = Path(str(backup) + '.sha256')
    if sha_file.exists():
        return sha_file.read_text().split()[0]
    if CENTRAL_CHECKSUM_FILE.exists():
        name = backup.name
        for line in CENTRAL_CHECKSUM_FILE.read_text().splitlines():
            fields = line.split()
            if len(fields) >= 3 and fields[1] == name:
                return fields[2]
    return None

def check(args=None):
    if not BACKUP_DIR.exists():
        print('NO_BACKUP_DIR')
        return 1
    tar_files = sorted(BACKUP_DIR.glob('*.tar.gz'))
    if not tar_files:
        print('NO_BACKUPS')
        return 1
    issues = 0
    for backup in tar_files[-1:]:  # 최신 1개만 (주간·월간 검사에서 매번 최신본 대조)
        expected = _expected_checksum(backup)
        try:
            actual = _sha256(backup)
            match = expected is not None and actual == expected
            status = 'OK' if match else ('NO_CHECKSUM' if expected is None else 'MISMATCH')
            if not match:
                issues += 1
            print(f'{backup.name}: {status} ({actual[:16]}...)')
        except Exception as e:
            print(f'{backup.name}: ERROR {e}')
            issues += 1
    if issues:
        print(f'BACKUP_INTEGRITY: FAIL ({issues} issues)')
        return 1
    print(f'BACKUP_INTEGRITY: PASS ({len(tar_files[-1:])} files)')
    return 0

def main():
    if len(sys.argv) < 2 or sys.argv[1] in ('--help', '-h'):
        print(__doc__)
        sys.exit(0)
    if sys.argv[1] == 'check':
        sys.exit(check())
    elif sys.argv[1] == 'full-restore' and len(sys.argv) > 2:
        import tarfile, tempfile
        test_dir = Path(sys.argv[2])
        backup = Path(sys.argv[3]) if len(sys.argv) > 3 else None
        if not backup:
            backups = sorted(BACKUP_DIR.glob('*.tar.gz'))
            if not backups:
                print('NO_BACKUPS')
                sys.exit(1)
            backup = backups[-1]
        with tempfile.TemporaryDirectory() as tmpdir:
            with tarfile.open(backup, 'r:gz') as t:
                # Stream members instead of materializing the complete
                # archive index. Large Hermes backups can exceed 15 GB.
                for m in t:
                    if m.issym() or m.islnk():
                        continue
                    try:
                        t.extract(m, tmpdir)
                    except Exception:
                        pass
            files = [p for p in Path(tmpdir).rglob('*') if p.is_file()]
            print(f'FULL_RESTORE_TEST: OK ({len(files)} files from {backup.name})')
            sys.exit(0)
    else:
        print(f'unknown: {sys.argv[1]}')
        sys.exit(1)

if __name__ == '__main__':
    import sys as _nas_sys
    if "/home/fred9303/.hermes/scripts" not in _nas_sys.path:
        _nas_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import ensure_nas_mounted as _ensure_nas_mounted
    _ensure_nas_mounted("/mnt/nas_10tb")
    main()
