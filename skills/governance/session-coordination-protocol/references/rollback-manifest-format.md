# Rollback Manifest Format

## Schema

```json
{
  "timestamp": "<ISO8601>",
  "trigger": "user_request|auto_롤백|pre_change_snapshot",
  "actions": [
    {
      "action": "restore_real_dir|move_back|remove_symlink|create_symlink",
      "path": "relative/path/inside/profile",
      "from": "original_symlink_target_or_source",
      "to": "destination_if_any",
      "status": "planned|done|failed",
      "error": ""
    }
  ],
  "검증": {
    "깨진 심링크": 0,
    "real_dirs": 0,
    "real_files": 0
  }
}
```

## Safe Restore Order

1. Snapshot current 상태 first.
2. Restore real dirs before removing 표준 contents.
3. Move 표준 contents back to profile-local path before deleting 표준 dir.
4. Remove symlink only after contents are safely back.
5. Re-create real dir at the original path.
6. Re-stat every changed path; do not trust `mv` exit code alone.

## Notes

- Always write the manifest before and after the 롤백.
- Keep manifests under `거버넌스/.snapshot/` or `런타임/레지스트리/`.
- Do not delete manifests immediately; they are 증거 for the next session.
