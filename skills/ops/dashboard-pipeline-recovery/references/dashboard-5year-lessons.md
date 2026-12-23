# 8082 Dashboard: 5-Year Durability Lessons

This reference captures the durable operational lessons from the 2026-08-06 recovery.
It is intentionally concise so future sessions can scan it in seconds.

## Canonical Structure

- Dashboard systemd units live only in `~/.config/systemd/user/`.
- Project-local duplicates (`bot/dashboard/*.service`, `*.timer`) are forbidden.
- `.env` canonical path: `/home/fred9303/bot/.env`.
- Web server is owned by exactly one systemd service, e.g. `hermes-dashboard-web.service`.

## Data Flow Contract

```
Observatory -> observatory_snapshots/snapshot_*.json
generate_latest.py -> dashboard/data/latest.json
server.py -> HTTP 8082 -> index.html
```

Any change to Observatory keys requires a matching change in `index.html` JS reads.

## Maintenance Invariants

- `MAX_SNAPSHOT_AGE_SECONDS >= 21600`.
- `server.py` must strip query strings before path matching.
- `dashboard/data/` must not contain `.bak.*` files.
- No debug patches left in `index.html` after issue resolution.
- If `pytest` is unavailable in venv, use the verification protocol:
  1) `generate_latest.py` manual run must print nonzero Health
  2) Observatory manual run must create a new snapshot
  3) `curl 'http://127.0.0.1:8082/data/latest.json?t=1'` returns 200 with real data
  4) Browser hard refresh renders numbers

## Failure Modes

1. **Query-string rejection** - `fetch()` adds `?t=...`; server must strip it.
2. **Snapshot freshness race** - timer skew + Observatory runtime variance; keep window >= 6h.
3. **Field-name drift** - JSON keys and HTML/JS keys must be validated together.
4. **Unit collision** - multiple units on same port cause silent restart loops.
5. **DB auth drift** - shared `DATABASE_URL` causes cross-component DB collisions.
