#!/usr/bin/env python3
# probe_pg2.py — raw_messages 실물 확인 (읽기 전용)
import os, sys, json
from pathlib import Path

CFG = Path("/home/fred9303/.hermes/runtime/config")
print("CFG_EXISTS", CFG.exists(), sorted(p.name for p in CFG.glob("*.env"))[:10] if CFG.exists() else "")


def load_env(fp):
    env = {}
    with open(fp, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                env[k.strip()] = v.strip().strip("\"'")
    return env


fp = CFG / "db5434.env"
if not fp.exists():
    print("NO_ENV_FILE")
    raise SystemExit(0)
env = load_env(fp)
print("ENV_KEYS", sorted(env.keys()))

try:
    import psycopg2
except Exception as e:
    print("NO_PSYCOPG2", e)
    raise SystemExit(0)

try:
    conn = psycopg2.connect(host=env.get("DB_HOST", "127.0.0.1"), port=int(env.get("DB_PORT", 5432)),
                            dbname=env.get("DB_NAME"), user=env.get("DB_USER"),
                            password=env.get("DB_PASSWORD"), connect_timeout=5)
except Exception as e:
    print("CONN_ERR", type(e).__name__, str(e)[:200])
    raise SystemExit(0)

cur = conn.cursor()
cur.execute("select count(*), count(distinct channel_username), min(created_at), max(created_at) from raw_messages")
print("TOTAL", cur.fetchone())
cur.execute("select channel_username, count(*), max(created_at) from raw_messages group by 1 order by 2 desc limit 30")
for r in cur.fetchall():
    print("CH", r)
conn.close()
