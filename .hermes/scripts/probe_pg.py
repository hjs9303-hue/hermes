#!/usr/bin/env python3
# probe_pg.py — 뉴스 원장 raw_messages 실물 확인 (읽기 전용)
import sys, json, os
sys.path.insert(0, "/home/fred9303/.hermes")
sys.path.insert(0, "/home/fred9303/.hermes/scripts")
sys.path.insert(0, "/home/fred9303/.hermes/scripts/investment")

# server.py 정본 헬퍼 찾기
cands = [
    "/home/fred9303/.hermes/scripts/server.py",
    "/home/fred9303/.hermes/services/runtime/dashboard/server.py",
]
import importlib.util
S = None
for c in cands:
    if os.path.exists(c):
        try:
            spec = importlib.util.spec_from_file_location("srv_probe", c)
            m = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(m)
            if hasattr(m, "_get_pg_connection"):
                S = m
                print("HELPER_FROM", c)
                break
        except Exception as e:
            print("load fail", c, type(e).__name__, str(e)[:120])

if S is None:
    print("NO_HELPER")
    raise SystemExit(0)

try:
    conn = S._get_pg_connection("db5434.env")
except Exception as e:
    print("CONN_ERR", type(e).__name__, str(e)[:200])
    raise SystemExit(0)
if conn is None:
    print("CONN_NONE")
    raise SystemExit(0)

cur = conn.cursor()
cur.execute("select count(*), count(distinct channel_username), min(created_at), max(created_at) from raw_messages")
print("TOTAL", cur.fetchone())
cur.execute("select channel_username, count(*), max(created_at) from raw_messages group by 1 order by 2 desc limit 25")
for r in cur.fetchall():
    print("CH", r)
conn.close()
