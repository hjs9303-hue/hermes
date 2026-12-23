# Morning Briefing Cron Name + Symlink Path Merge
2026-09-02 session notes.

## User preference
- When replacing a legacy cron with an improved one, **keep the original cron name** if the user asks. Do not create `..._v2`.
- Procedure: remove the legacy job, then create a new job with the same name/schedule/script/deliver.

## Path reality
- `/home/fred9303/.hermes/bot/libs` is a symlink to `/home/fred9303/.hermes/libs`.
- Fixing imports under `libs/analysis/technical/...` also fixes `bot.libs.analysis.technical....`.
- Verified by `import bot.libs...; print(m.__file__)` and `diff` showing 0-line difference between the two paths.

## Runtime implication
- `state_tracker.py` and `portfolio_checker.py` were migrated from `bot.libs...telegram_formatter` to `libs...telegram_formatter`.
- After import cleanup, `build_state_tracking("TQQQ")` should return a non-None report string when DB rows exist.

## Cron tool quirk
- `cronjob create` with `workdir` may fail with `'<=' not supported between instances of 'str' and 'int'`.
- Workaround: omit `workdir` and rely on `script` only.
