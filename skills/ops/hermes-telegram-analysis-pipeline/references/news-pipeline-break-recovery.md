# News pipeline break recovery

Session finding: when the user asks "파이프라인 끊긴곳 조사해", inspect the full 4-stage Hermes news analysis pipeline, not just inbound collection.

## 4-stage Hermes news analysis flow

```text
raw_messages (Telethon inbound)
  -> [bridge-raw-messages.service] -> raw_news
    -> [bridge-raw-news.service] -> news_queue (PENDING/PROCESSING)
      -> [hermes-news-consumer.service] -> events + signal_outcome + llm_audit_log
```

## Stage checklist

| Stage | Unit/file | Common actual 상태 |
|-------|-----------|----------------------|
| 1. inbound collection | `hermes-watcher.service` | Often active; produces `raw_messages` / `telegram_messages` |
| 2. raw_messages -> raw_news | `bridge-raw-messages.service` | Often `disabled` despite valid unit file |
| 3. raw_news -> news_queue | `bridge-raw-news.service` | Often `disabled` despite valid unit file |
| 4. news_queue -> events/signals | `hermes-news-consumer.service` + `.timer` | `.service` may be missing; `.timer` may be `disabled` |

## Pitfalls

- Stale row counts in `raw_news`, `news_queue`, `events`, `signal_outcome` do not prove the pipeline is running. Tables can retain old data while services are `inactive (dead)`. Always check `systemctl --user status` and `journalctl` for each stage.
- `telegram_youtube_db_watcher.service` may reference a missing script path, yet the running process still works because the venv python resolves the 모듈 from cwd. Do not declare it broken solely from path absence.
- `bridge-raw-messages.service` and `bridge-raw-news.service` often show `Loaded: loaded ... disabled`. That only blocks autostart; the unit can still be started manually.
- `hermes-news-consumer.timer` can exist while `hermes-news-consumer.service` does not. Enabling the timer in that case still fails at trigger time. Check both files before trusting the timer.
- Bridge unit files may contain `StartLimitIntervalSec=0` under `[Service]`, which systemd user instances treat as an unknown key and log on every start. This is harmless noise, not a startup failure.
- Missing consumer `.service` is recoverable: create a minimal unit that calls `run_news_consumer.sh`, then `daemon-reload` and `enable --now` both service and timer.

## Recovery sequence

1. Identify the break with `systemctl --user status` for each stage unit/timer.
2. For disabled but valid bridge services: `systemctl --user enable --now <unit>`. If the unit file includes `StartLimitIntervalSec=0` under `[Service]`, ignore the "Unknown key" warning; it is harmless.
3. For a missing consumer service file: recreate a minimal `.service` that calls the existing `run_news_consumer.sh`, then `systemctl --user daemon-reload && systemctl --user enable --now hermes-news-consumer.service hermes-news-consumer.timer`.
4. Verify with DB deltas over 10-20 minutes, not counts alone. A rising `events` / `signal_outcome` count plus consumer `Event Saved` log lines is 증거 the full chain is working.
5. Verify real send/receive with `hermes send --to telegram` or dispatcher logs; do not use `telegram_pinger.sh` as proof of delivery.

## Known-good template

```ini
[Unit]
Description=Hermes News Consumer (news_consumer_v2)
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
ExecStart=/usr/bin/env bash /home/fred9303/bot/run_news_consumer.sh
Environment=HOME=/home/fred9303
Environment=HERMES_HOME=/home/fred9303/.hermes
Environment=DATABASE_URL=postgresql://hermes:hermes@localhost:5434/hermes
Restart=always
RestartSec=10
MemoryMax=1024M
CPUQuota=100%
StandardOutput=journal
StandardError=journal
TimeoutStopSec=30

[Install]
WantedBy=default.target
```