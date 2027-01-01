#!/usr/bin/env python3
"""Unified 0-token web route & API JSON schema scanner (shared standard: skills/api-route-scan/SKILL.md).
Usage:
  python3 ~/.hermes/scripts/api_route_scan.py
  python3 ~/.hermes/scripts/api_route_scan.py --json
"""
import collections
import json
import os
import sys
import time
import urllib.error
import urllib.request

BASE = "http://127.0.0.1:8082"
ROUTES = (
    "/", "/watch", "/study", "/shift", "/invest",
    "/study.html", "/shift.html", "/invest.html", "/music.html",
)
JSON_ENDPOINTS = (
    "/api/system-health",
    "/api/home/snapshot",
    "/data/latest.json",
    "/data/invest_daily_guide.json",
)


def run_scan() -> dict:
    t0 = time.monotonic()
    hits = collections.defaultdict(list)
    route_status = {}

    for rt in ROUTES:
        url = f"{BASE}{rt}"
        try:
            req = urllib.request.Request(url, method="GET")
            with urllib.request.urlopen(req, timeout=4) as resp:
                code = resp.status
                route_status[rt] = code
                if code in (401, 404) or code >= 500:
                    hits["route_404_or_401"].append(f"{rt}:{code}")
        except urllib.error.HTTPError as e:
            route_status[rt] = e.code
            if e.code in (401, 404) or e.code >= 500:
                hits["route_404_or_401"].append(f"{rt}:{e.code}")
        except Exception as e:
            route_status[rt] = f"err:{str(e)[:40]}"
            hits["route_404_or_401"].append(f"{rt}:conn_err")

    for ep in JSON_ENDPOINTS:
        url = f"{BASE}{ep}"
        try:
            req = urllib.request.Request(url, method="GET")
            with urllib.request.urlopen(req, timeout=4) as resp:
                raw = resp.read().decode("utf-8", errors="ignore")
                parsed = json.loads(raw)
                if not isinstance(parsed, (dict, list)):
                    hits["api_json_schema_error"].append(f"{ep}:not_dict_or_list")
        except urllib.error.HTTPError as e:
            hits["api_json_schema_error"].append(f"{ep}:http_{e.code}")
        except json.JSONDecodeError:
            hits["api_json_schema_error"].append(f"{ep}:invalid_json")
        except Exception as e:
            hits["api_json_schema_error"].append(f"{ep}:{str(e)[:40]}")

    keys = ("route_404_or_401", "api_json_schema_error")
    elapsed_ms = int((time.monotonic() - t0) * 1000)
    return {
        # 261231-786 체크2: 적발 있으면 ok=False (롤백 BUG_SCAN_HONEST_V1=0)
        "ok": os.getenv("BUG_SCAN_HONEST_V1", "1") == "0" or sum(len(hits[k]) for k in keys) == 0,
        "elapsed_ms": elapsed_ms,
        "route_status": route_status,
        "counts": {k: len(hits[k]) for k in keys},
        "samples": {k: hits[k][:10] for k in keys},
    }


def main() -> int:
    as_json = "--json" in sys.argv[1:]
    res = run_scan()
    if as_json:
        print(json.dumps(res, ensure_ascii=False))
    else:
        print(f"API_ROUTE_SCAN ok={res['ok']} elapsed={res['elapsed_ms']}ms")
        for k, v in res["counts"].items():
            print(f"  [{k}] {v}")
    return 0 if res["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
