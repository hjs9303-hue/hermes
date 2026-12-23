# Hermes Dashboard 5-Year Maintenance Lessons
Captured during the 2026-08-06 recovery. These are durable operational lessons, not one-off fixes.

## Architecture Canon
- Single source of truth for dashboard systemd units: `~/.config/systemd/user/`
- Project-local copies of `.service`/`.timer` are forbidden. They cause drift and double-activation.
- One web service owns 8082. Canonical owner: `hermes-dashboard-web.service`.
- Observatory writes to `observatory_snapshots/`. `generate_latest.py` reads snapshots and writes `dashboard/data/latest.json`. `server.py` serves files. One web service, one port.

## Data Flow Contract
- `snapshot_timestamp` must exist in `latest.json` or the pipeline is considered broken.
- `generate_latest.py` must emit keys that `index.html` reads. Mismatched keys are the most common "empty UI" failure mode.
- `MAX_SNAPSHOT_AGE_SECONDS` must be at least 21600. The timer interval plus Observatory runtime variance can exceed shorter windows.

## Failure Patterns
- DB URL collision: `.env` should use `OS_DATABASE_URL` for Observatory. Do not let Observatory share the app `DATABASE_URL`.
- Snapshot freshness filter race: keep `MAX_SNAPSHOT_AGE_SECONDS >= 21600`.
- HTML/JSON field mismatch: JS reads legacy keys while generator emits new keys.
- Query-string cache buster: `server.py` must strip `?t=...` before path match.
- Port collision: only one systemd service should own 8082. Duplicate units cause crash-loop rebinding.
- `.env` location drift: `EnvironmentFile` must point to `/home/fred9303/bot/.env`, not `/home/fred9303/.env/bot/.env`.
- pytest missing: if venv lacks pytest, switch to the verification protocol below instead of running module tests.

## Stable HTML Pattern
- Prefer server-rendered HTML with `setInterval(refresh, 30000)` over complex browser module systems.
- Avoid exposing internal functions like `fetchData` to `window` for debugging. If debug is needed, write to a visible DOM element, then remove it.
- Keep HTML self-contained. Do not rely on external JS/CSS unless the project explicitly supports CDN dependencies.

## Maintenance Rules
- No duplicate `.bak.*` files in dashboard directory.
- No duplicate systemd unit files outside `~/.config/systemd/user/`.
- No debug patch left in `index.html` after issue is resolved.
- Change units only via `~/.config/systemd/user/`, then `daemon-reload`.

## Verification Protocol
1. `generate_latest.py` manual run must print nonzero Health.
2. Observatory manual run must create a new snapshot with matching keys.
3. `curl 'http://127.0.0.1:8082/data/latest.json?t=1'` must return 200 with real data.
4. Browser hard refresh must render numbers; if not, inject temporary visible debug text into the UI rather than trusting console alone.
