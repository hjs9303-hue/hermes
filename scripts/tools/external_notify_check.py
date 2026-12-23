#!/usr/bin/env python3
"""Check Slack/Notion env key PRESENCE only (never prints secret values, never sends)."""
import json, pathlib, sys

env_p = pathlib.Path.home() / ".hermes/.env"
names = set()
if env_p.exists():
    for ln in env_p.read_text(encoding="utf-8", errors="ignore").splitlines():
        if "=" in ln and not ln.strip().startswith("#"):
            names.add(ln.split("=", 1)[0].strip())
out = {
    "slack_bot_token_present": "SLACK_BOT_TOKEN" in names,
    "notion_api_key_present": ("NOTION_API_KEY" in names or "NOTION_TOKEN" in names),
}
print(json.dumps(out))
sys.exit(0)
