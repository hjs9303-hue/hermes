#!/usr/bin/env python3
"""Report investigation-index backup retention without deleting anything."""
from datetime import datetime, timezone
from pathlib import Path
import json

HOME = Path(__file__).resolve().parents[1]
DIR = HOME / 'governance/investigation'
REPORT = HOME / 'runtime/metrics/investigation_backup_report.json'
KEEP = 20


def main() -> int:
    backups = sorted(DIR.glob('INDEX.yaml.bak*'), key=lambda p: p.stat().st_mtime, reverse=True)
    total_bytes = sum(p.stat().st_size for p in backups)
    data = {
        'generated_at': datetime.now(timezone.utc).isoformat(),
        'backup_count': len(backups),
        'total_bytes': total_bytes,
        'keep_target': KEEP,
        'cleanup_candidates': max(0, len(backups) - KEEP),
        'oldest': str(backups[-1]) if backups else None,
        'deletion_performed': False,
    }
    REPORT.parent.mkdir(parents=True, exist_ok=True)
    REPORT.write_text(json.dumps(data, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(data, ensure_ascii=False))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
