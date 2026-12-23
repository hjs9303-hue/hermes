# Alert False Positive Case — 2026-08-06 `/bin/bash` specifier substitution

## Symptom
- Telegram alert showed: `/bin/bash` instead of actual unit name and log.
- Users saw: `⚠️ Hermes systemd 실패: /bin bash\n최근 로그:\n/bin/bash`

## Root cause
- `hermes-failure-notify@.service` `ExecStart` used `printf "… %s … %s …" "$unit" "$journal"`.
- systemd treats `%s` in unit files as a specifier meaning "current shell path" → `/bin/bash`.
- Result: actual unit name and journal content were replaced with `/bin/bash`.

## Verification
- `systemctl --user show hermes-failure-notify@hermes-watcher.service.service -p ExecStart`
  - showed the unsubstituted `%s` form because `show` shows unit file content before specifier expansion.
- `systemctl --user start hermes-failure-notify@hermes-watcher.service.service`
  - actual execution produced the `/bin/bash` message in Telegram.

## Fix
- Changed unit file: `printf "… %s …"` → `printf "… %%s …"`.
- systemd translates `%%` → `%` before passing to shell, so bash sees `printf "… %s …"` and substitutes correctly.
- `systemctl --user daemon-reload` applied.

## Generalization
- This is not specific to `printf`. Any `%` specifier in `ExecStart`/`ExecStartPre` bash -c commands can be silently rewritten by systemd.
- Safe patterns:
  - Use `%%s`, `%%d`, etc. for printf placeholders inside systemd unit `ExecStart`.
  - Prefer passing variables via environment files or wrapper scripts when formatting is complex.
- Audit command: `grep -rn '%[sd]' /path/to/*.service` to find other vulnerable templates.

## Related
- `service-preflight-prevention` skill: environment variable prestart check pattern.
- `INC-20260806-preflight-false-negative`: same-day preflight false-negative discovery.
- `hermes-failure-notify@.service`: the fixed unit template.
