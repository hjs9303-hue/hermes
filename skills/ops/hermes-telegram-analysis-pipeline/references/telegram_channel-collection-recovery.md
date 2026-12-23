# Telegram channel/news collection recovery

Session finding: user asked to recover "텔레그램 채널감시/뉴스수집". The useful artifacts are mostly outbound or monitoring; the missing piece is usually inbound ingestion from channels.

## Hermes Telegram surface map

| Path | Actual role |
|------|------------|
| `bot/telegram_dispatcher.py` | Outbound DB queue → Telegram. Enforces outbound-only mode. |
| `bot/admin_bot.py` | Telethon client that polls parsed `telegram_messages` rows and forwards alerts. |
| `bot/hermes_observatory.py` | Hermes 런타임 event/audit/snapshot logger, not Telegram channel reader. |
| `bot/monitor_and_alert.sh` | Shell watchdog: worker/dispatcher heartbeat, critical errors, queue backlog. |
| `bot/hermes_health_monitor.py` | Python DB health checks: news gap, queue backlog, consumer fail rate. |
| `bot/telegram_vision_adapter.md` | Contract for turning chart images into structured analysis inputs. |

## Failure modes

| Symptom | Likely missing piece |
|--------|----------------------|
| DB rows exist, no Telegram delivery | dispatcher token/lock/channel_id/`notify_on` 정책 |
| DB empty, channels are posting | inbound collector/watcher is missing |
| Dispatcher logs `HERMES_DISPATCHER_INBOUND=on` error | wrong script used as listener |
| `bot token already in use` in `gateway.log` | duplicate dispatcher or lock stale |
| `telegram_pinger.sh` says OK but no message received | pinger checks service 상태 only; test with real send |

## Recovery rules

- Do not repurpose `telegram_dispatcher.py` as an inbound listener.
- Channel-post collection usually requires Telethon admin read or `channel_post` handler wiring, not `pyTelegramBotAPI` getUpdates alone.
- Before claiming "fixed", verify with actual send/receive, not service 상태.
- Treat `channel_id=0` and invalid chat IDs as hard-fail, skip-and-mark-FAILED.
