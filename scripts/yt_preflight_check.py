#!/usr/bin/env python3
"""yt_preflight_check.py — 캡처/백필 전 무혼선 계약 프리플라이트 (설계 §2-3).

검증: 00_INDEX 스키마, 채널 SSOT sha256, yt_manifest.db WAL 무결성,
Redis 서킷브레이커, bgutil :4416. 실패 시 rc!=0 + 조치 코드.
롤백: YT_PIPE_V2=0 또는 YT_HANDOFF_CONTRACT_V2=0 이면 경고만 출력하고 rc=0.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sqlite3
import time
import urllib.request
from pathlib import Path

LOCAL_ROOT = Path(os.getenv("YT_LOCAL_ROOT", str(Path.home() / ".hermes/data/youtube_archive")))
MANIFEST_DB = Path(os.getenv("YT_MANIFEST_DB", str(Path.home() / ".hermes/state/yt_manifest.db")))
BGUTIL_URL = os.getenv("YT_BGUTIL_URL", "http://127.0.0.1:4416")


def env_enabled() -> bool:
    return os.getenv("YT_PIPE_V2", "1") != "0" and os.getenv("YT_HANDOFF_CONTRACT_V2", "1") != "0"


def sha256_file(p: Path) -> str | None:
    if not p.exists():
        return None
    h = hashlib.sha256()
    with p.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def run_checks() -> list[dict]:
    checks = []
    index_path = LOCAL_ROOT / "00_INDEX.json"
    index = None
    if not index_path.exists():
        checks.append({"name": "index_schema", "ok": False,
                       "action": "RUN_yt_gen_handoff_docs.py"})
    else:
        try:
            index = json.loads(index_path.read_text(encoding="utf-8"))
            ok = index.get("schema_version") == "yt_index/v2"
            checks.append({"name": "index_schema", "ok": ok,
                           "detail": index.get("schema_version"),
                           "action": None if ok else "REGENERATE_INDEX_V2"})
        except json.JSONDecodeError:
            checks.append({"name": "index_schema", "ok": False, "action": "INDEX_JSON_BROKEN_REGENERATE"})

    if index:
        cp = index.get("canonical_paths", {})
        ssot = Path(cp.get("channels_ssot", ""))
        expected = cp.get("channels_ssot_sha256")
        actual = sha256_file(ssot)
        ok = bool(expected) and actual == expected
        checks.append({"name": "channels_ssot_sha256", "ok": ok,
                       "action": None if ok else "SSOT_DRIFT_REGENERATE_OR_REVIEW_CHANNELS"})
        sentinel = Path(cp.get("nas_sentinel", ""))
        checks.append({"name": "nas_sentinel", "ok": sentinel.exists(),
                       "action": None if sentinel.exists() else "NAS_SENTINEL_MISSING_CHECK_MOUNT"})

    if not MANIFEST_DB.exists():
        checks.append({"name": "manifest_db", "ok": False, "action": "RUN_yt_gen_handoff_docs.py"})
    else:
        try:
            conn = sqlite3.connect(f"file:{MANIFEST_DB}?mode=ro", uri=True, timeout=5)
            try:
                quick = conn.execute("PRAGMA quick_check;").fetchone()[0]
                tables = {r[0] for r in conn.execute(
                    "SELECT name FROM sqlite_master WHERE type='table'")}
            finally:
                conn.close()
            ok = quick == "ok" and {"videos", "channel_aliases"} <= tables
            checks.append({"name": "manifest_db", "ok": ok, "detail": quick,
                           "action": None if ok else "MANIFEST_DB_REPAIR_OR_REINIT"})
        except sqlite3.Error as exc:
            checks.append({"name": "manifest_db", "ok": False, "detail": str(exc)[:120],
                           "action": "MANIFEST_DB_REPAIR_OR_REINIT"})

    try:
        import redis

        r = redis.Redis(host="127.0.0.1", port=6379, decode_responses=True,
                        socket_connect_timeout=2, socket_timeout=2)
        cool_until = int(r.get("yt:cb:cool_until") or 0)
        remaining = cool_until - int(time.time())
        checks.append({"name": "redis_circuit", "ok": remaining <= 0,
                       "detail": f"remaining={max(0, remaining)}s",
                       "action": None if remaining <= 0 else "WAIT_CIRCUIT_COOLDOWN"})
    except Exception as exc:
        checks.append({"name": "redis_circuit", "ok": False, "detail": str(exc)[:120],
                       "action": "CHECK_REDIS_6379"})

    try:
        with urllib.request.urlopen(BGUTIL_URL.rstrip("/") + "/ping", timeout=2) as resp:
            ok = resp.status < 500
    except Exception:
        ok = False
    checks.append({"name": "bgutil_pot", "ok": ok,
                   "action": None if ok else "CHECK_BGUTIL_4416"})
    return checks


def main() -> int:
    ap = argparse.ArgumentParser(description="유튜브 파이프라인 프리플라이트 계약 검사")
    ap.add_argument("--role", default="worker", choices=["worker", "coordinator", "support"])
    args = ap.parse_args()
    checks = run_checks()
    all_ok = all(c["ok"] for c in checks)
    out = {"role": args.role, "enabled": env_enabled(), "ok": all_ok, "checks": checks}
    print(json.dumps(out, ensure_ascii=False))
    if all_ok:
        return 0
    if not env_enabled():
        print("WARN: YT_HANDOFF_CONTRACT_V2=0 — 경고만 출력하고 통과 처리")
        return 0
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
