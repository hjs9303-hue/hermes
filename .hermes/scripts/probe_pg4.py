#!/usr/bin/env python3
# probe_pg4.py — 4대 채널 메시지 표본 + 티커 추출 시험 (읽기 전용)
import sys
from pathlib import Path
CFG = Path("/home/fred9303/.hermes/runtime/config")
sys.path.insert(0, "/home/fred9303/.hermes/scripts/investment")
sys.path.insert(0, "/home/fred9303/.hermes")


def load_env(fp):
    env = {}
    for line in open(fp, encoding="utf-8"):
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            env[k.strip()] = v.strip().strip("\"'")
    return env


env = load_env(CFG / "db5434.env")
import psycopg2
conn = psycopg2.connect(host=env.get("DB_HOST", "127.0.0.1"), port=int(env.get("DB_PORT", 5432)),
                        dbname=env.get("DB_NAME"), user=env.get("DB_USER"),
                        password=env.get("DB_PASSWORD"), connect_timeout=5)
cur = conn.cursor()
CH = ["assets_x2", "Ten_level", "chavoonnam", "cobong_edu", "cobong_brother", "cobongbro7"]
for c in CH:
    cur.execute("select count(*), min(created_at), max(created_at) from raw_messages where channel_username=%s", (c,))
    print("STAT", c, cur.fetchone())

print("=== sample texts ===")
cur.execute("select channel_username, created_at, left(content,220) from raw_messages where channel_username='assets_x2' order by created_at desc limit 6")
for r in cur.fetchall():
    print("S", r[0], r[1], repr(r[2])[:240])

from chatexport_common_parser import extract_tickers
print("=== ticker extraction on PG rows ===")
for c in CH:
    cur.execute("select content from raw_messages where channel_username=%s and content is not null order by created_at desc limit 400", (c,))
    rows = cur.fetchall()
    cnt = {}
    hit = 0
    for (t,) in rows:
        ks = extract_tickers(t or "")
        if ks:
            hit += 1
            for k in ks:
                cnt[k] = cnt.get(k, 0) + 1
    top = sorted(cnt.items(), key=lambda kv: -kv[1])[:10]
    print("EXT", c, "rows", len(rows), "with_ticker", hit, "top", top)
conn.close()
