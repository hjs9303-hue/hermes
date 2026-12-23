# Watchdog Success-Silent Pattern

## Rule
`no_agent: true` cron jobs using `cron_wrapper.sh` deliver **script stdout** as the Telegram message.
- Success → stdout must be empty → silent
- Failure → stdout must contain failure details → Telegram alert

## Pitfall
Do not use `logger.info()` for success summary and expect silence. Logger writes to stderr, not stdout. If anything is printed to stdout during success (including summary tables, checkmarks, or status lines), the user receives a Telegram message every run.

## Correct Pattern
```python
failures = []
for item in work_list:
    try:
        do_work(item)
    except Exception as exc:
        failures.append(f"{item}: {exc}")

if failures:
    print("❌ operation failed")
    for f in failures:
        print(f"  - {f}")
    raise SystemExit(1)
# implicit return with empty stdout = silent success
```

## Wrong Pattern
```python
summary = [f"{'✅' if ok else '❌'} {sym}" for sym, ok in results]
print(f"감시 종료: {', '.join(summary)}")
# stdout is non-empty even on success → unwanted Telegram message
```

## Source
- `investment_watchdog.py` fix (2026-09-02): removed success summary print, added failure-only stdout with exit 1.
- `cron-operations` skill: `notify_on: failure` requires empty stdout for silent success.
