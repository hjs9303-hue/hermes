# Ownership Evidence Schema

## ResourceEvidence

```yaml
resource_type: gateway_state_file | telegram_bot_token | gateway_lock | pid_file
observed:
  pid: int
  systemd_unit: str
  open_fd_paths: list[str]
  env_HERMES_HOME: str
  fatal_profiles: list[str]          # for telegram errors
  common_error: str | null           # identical message across profiles?
declared:
  - profile: str
    path: str
    inode: int | null
    mtime: str | null                 # RFC3339
    content_hash: str | null
result: OWNERSHIP_DRIFT | SHARED_PID_REFERENCES | TELEGRAM_OWNERSHIP_CONFLICT | TELEGRAM_FATAL_MIXED | STALE_STATE_ACCUMULATION | INTENTIONAL_MULTIPLEXING
checked_at: RFC3339
```

## Field Definitions

- `resource_type`: the resource category being observed
- `observed`: live runtime facts, not inferred from files
- `declared`: what each profile-local file claims
- `result`: classification tag, drives next-step decision
- `checked_at`: UTC timestamp of observation

## Classification Rules

- `OWNERSHIP_DRIFT`: same PID across profiles with different `hermes_home`
- `SHARED_PID_REFERENCES`: same PID but same home directory
- `TELEGRAM_OWNERSHIP_CONFLICT`: identical fatal message across profiles
- `TELEGRAM_FATAL_MIXED`: telegram fatal errors with differing messages
- `STALE_STATE_ACCUMULATION`: PID changed but some files still reference old PID
- `INTENTIONAL_MULTIPLEXING`: same PID + same write timestamp + multiple fd writers
