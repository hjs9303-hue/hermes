# News Pipeline Runtime Map (session-derived)

## Actual running topology

```
watcher service : hermes-watcher.service
  cmd           : /home/fred9303/bot/venv/bin/python /opt/stacks/investment-os/watcher/main.py
  status        : active running
  process       : PID 146009
  channels      : 36 numeric Telegram channels
  session file  : /opt/stacks/investment-os/session/anon.session
  secrets       : /opt/stacks/investment-os/watcher/.secrets
  jsonl backup  : /opt/stacks/investment-os/watcher_data/messages.jsonl

bridge 1       : /opt/stacks/investment-os/bridge_raw_messages_to_news.py
                  raw_messages → raw_news
bridge 2       : /opt/stacks/investment-os/bridge_raw_news_to_queue.py
                  raw_news(is_processed=FALSE) → news_queue(PENDING)

consumer svc   : hermes-news-consumer.service
  cmd           : bash /home/fred9303/bot/run_news_consumer.sh
  entry         : bot/libs/core/news_consumer_v2.py
  status        : active running after `systemctl --user daemon-reload`
  LLM           : NVIDIA first, OpenRouter fallback; missing keys → RuntimeError at startup
```

## Database locations

- Watcher DB: `postgresql://hermes:***@localhost:5434/hermes`
  - Container: `compassionate_fermat` port `5434`
  - Path inside container: `/var/lib/postgresql/data`
- Bot/Bridge DB: same URL as watcher; both point to identical container DB.

## Observed counts (2026-08-05)

- raw_messages: 1,747
- raw_news: 1,452
- raw_news is_processed=FALSE: 1,452
- news_queue PENDING: 1,255

## Pitfalls observed this session

- `hermes-news-consumer.service` can show `not-found` even when the unit file exists at `~/.config/systemd/user/`. Fix: `daemon-reload`, then `enable --now`.
- `bridge_raw_messages_to_news.py`/`bridge_raw_news_to_queue.py` do not auto-run; they must be invoked by cron or manually.
- Watcher DB access from host `127.0.0.1:5434` requires the Docker container user/password; direct `psycopg2` connection via `execute_code` failed because env file redaction hides the password.
