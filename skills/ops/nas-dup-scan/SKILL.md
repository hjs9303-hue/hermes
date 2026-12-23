---
name: nas-dup-scan
description: Read-only duplicate file scanner by size+MD5.
category: ops
trigger:
  - 중복 파일 찾기
  - NAS 중복
---
# nas_dup_scan
Run `~/.local/bin/nas_dup_scan --help` via `/exec`.

## Duplicate-group hygiene

- Exclude zero-byte and volatile files from any hash-based dedupe BEFORE grouping: `db-shm`/`db-wal`, `.lock`, `.pid`, sockets, heartbeat/tick files, stamp files. They hash identical or churn constantly, so including them turns the scan into tens of thousands of false "duplicate groups" that bury the real ones.
- Group by content hash, not by name or size alone, and verify the final groups are byte-identical before proposing archive moves. Report the representative (keep) file separately from the extras.
- State which tree the count refers to. An archive copy plus its live original inflates the duplicate count, so a count without its tree boundary is meaningless — and it will not match a count taken over a different root.
