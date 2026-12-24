#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""redis_duckdb_sync.py — DuckDB 초고속 허브 → Redis 1ms 요약 브리지 (0토큰).

흐름
  1) state/n100_fast_hub.duckdb(읽기 전용)에서 7종목 최신가·큐 현황·3일 교번·복기 거울 건수를 읽는다.
  2) state/fast_hub_summary.json(같은 내용의 요약본)을 읽어 누락 필드를 보완하고 원천 시각을 남긴다.
  3) 핵심만 압축한 JSON을 Redis `hermes:hub:summary` 에 TTL 3600초로 SETEX 발행한다.
  4) 같은 소켓에서 SETEX/GET/TTL 왕복을 실측(ms)해 state/redis_hub_sync_last.json 에 기록한다.

읽는 것(읽기 전용): state/n100_fast_hub.duckdb, state/fast_hub_summary.json
쓰는 것          : Redis 키 hermes:hub:summary(TTL 3600s), state/redis_hub_sync_last.json
하지 않는 것      : 원천 DB·앱 파일 수정 0건, 외부 API 호출 0건, 새 데몬 0개.

롤백(1초): 환경변수 REDIS_DUCKDB_HUB_V1=0 이면 아무 것도 쓰지 않고 끝난다.

쓰는 법
  python3 scripts/redis_duckdb_sync.py            # 발행 + 왕복 실측(기본)
  python3 scripts/redis_duckdb_sync.py --dry-run  # 페이로드만 만들고 발행 안 함
  python3 scripts/redis_duckdb_sync.py --check    # Redis에 저장된 키 GET/TTL 실측만
  python3 scripts/redis_duckdb_sync.py --bench 50 # GET N회 왕복 분포(ms)
  python3 scripts/redis_duckdb_sync.py --json     # 결과 영수증 JSON만 출력
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import socket
import statistics
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

KST = timezone(timedelta(hours=9))
HOME = Path(os.environ.get("HOME", str(Path.home())))
HERMES = Path(os.environ.get("HERMES_HOME", str(HOME / ".hermes")))
STATE = HERMES / "state"
SUMMARY_PATH = STATE / "fast_hub_summary.json"
DUCKDB_PATH = STATE / "n100_fast_hub.duckdb"
RECEIPT_PATH = STATE / "redis_hub_sync_last.json"
REDIS_KEY = "hermes:hub:summary"
REDIS_TTL = 3600
REDIS_HOST = os.environ.get("HERMES_REDIS_HOST", "127.0.0.1")
REDIS_PORT = int(os.environ.get("HERMES_REDIS_PORT", "6379"))
FLAG_ENV = "REDIS_DUCKDB_HUB_V1"
ACTIVE_FOLDERS = ("대기", "진행중", "보류")


class FastRedis:
    """의존성 0 경량 RESP 클라이언트 — 로컬 소켓 1개를 재사용한다."""

    def __init__(self, host: str, port: int, timeout: float = 1.5):
        self._sock = socket.create_connection((host, port), timeout=timeout)
        self._sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        self._sock.settimeout(timeout)
        self._f = self._sock.makefile("rb")

    def close(self) -> None:
        try:
            self._f.close()
        finally:
            self._sock.close()

    def cmd(self, *args):
        out = [f"*{len(args)}\r\n".encode()]
        for a in args:
            b = a if isinstance(a, bytes) else str(a).encode("utf-8")
            out.append(f"${len(b)}\r\n".encode() + b + b"\r\n")
        self._sock.sendall(b"".join(out))
        return self._read()

    def _read(self):
        line = self._f.readline()
        if not line:
            raise ConnectionError("redis closed connection")
        prefix, rest = line[:1], line[1:-2]
        if prefix == b"+":
            return rest.decode("utf-8", "replace")
        if prefix == b"-":
            raise RuntimeError("redis error: " + rest.decode("utf-8", "replace"))
        if prefix == b":":
            return int(rest)
        if prefix == b"$":
            n = int(rest)
            if n < 0:
                return None
            data = self._f.read(n + 2)
            return data[:-2].decode("utf-8", "replace")
        if prefix == b"*":
            n = int(rest)
            return [self._read() for _ in range(max(n, 0))]
        raise ValueError(f"unknown RESP prefix {prefix!r}")


def _load_summary() -> dict:
    return json.loads(SUMMARY_PATH.read_text(encoding="utf-8"))


def _from_duckdb() -> tuple[dict, dict]:
    """DuckDB 읽기 전용 조회 → (payload parts, meta). 실패 시 ({}, {'ok': False, ...})."""
    t0 = time.perf_counter()
    try:
        import duckdb
    except Exception as e:  # pragma: no cover - 환경 문제
        return {}, {"ok": False, "error": f"import duckdb: {type(e).__name__}: {e}"}
    con = None
    try:
        con = duckdb.connect(str(DUCKDB_PATH), read_only=True)
        tables = [r[0] for r in con.execute("SHOW TABLES").fetchall()]
        table_rows = {t: int(con.execute(f'SELECT COUNT(*) FROM "{t}"').fetchone()[0]) for t in tables}
        meta_row = con.execute("SELECT schema, built_at, flag, source_count FROM hub_meta LIMIT 1").fetchone()
        prices = [
            {"symbol": r[0], "date": str(r[1]), "close": round(float(r[2]), 4), "pct_30d": round(float(r[3]), 2)}
            for r in con.execute(
                "SELECT symbol, last_date, last_close, pct_change_30d FROM prices_latest ORDER BY symbol"
            ).fetchall()
        ]
        folders = {
            str(k): int(n)
            for k, n in con.execute(
                "SELECT key, n FROM queue_breakdown WHERE dim = 'folder' ORDER BY n DESC"
            ).fetchall()
        }
        horizons = [
            {
                "horizon": str(r[0]),
                "done": int(r[1]),
                "pending": int(r[2]),
                "no_data": int(r[3]),
                "avg_return_pct": round(float(r[4] or 0), 2),
                "win_rate_pct": round(float(r[5] or 0), 2),
            }
            for r in con.execute(
                "SELECT horizon, done, pending, no_data, avg_return_pct, win_rate_pct "
                "FROM shadow_horizon ORDER BY horizon"
            ).fetchall()
        ]
        signals = [
            {"date": str(r[0]), "symbol": r[1], "name": r[2], "source": r[3], "signals": r[4]}
            for r in con.execute(
                "SELECT date, symbol, name, source, signals FROM shadow_signals ORDER BY date DESC, symbol"
            ).fetchall()
        ]
        days = [
            {"date": str(r[0]), "badge": r[1], "score": int(r[2]), "title": r[3]}
            for r in con.execute("SELECT date, badge, score, title FROM shift_days ORDER BY date").fetchall()
        ]
        lines = [r[0] for r in con.execute("SELECT text FROM shift_lines ORDER BY seq").fetchall()]
        parts = {
            "prices": prices,
            "queue": {"folders": folders},
            "shadow": {"signals": len(signals), "items": signals, "horizons": horizons},
            "shift": {"days": days, "lines": lines},
        }
        meta = {
            "ok": True,
            "bytes": DUCKDB_PATH.stat().st_size if DUCKDB_PATH.exists() else 0,
            "tables": len(tables),
            "table_rows": table_rows,
            "built_at": str(meta_row[1]) if meta_row else "",
            "schema": str(meta_row[0]) if meta_row else "",
            "ms": round((time.perf_counter() - t0) * 1000, 3),
        }
        return parts, meta
    except Exception as e:
        return {}, {"ok": False, "error": f"{type(e).__name__}: {e}", "ms": round((time.perf_counter() - t0) * 1000, 3)}
    finally:
        if con is not None:
            try:
                con.close()
            except Exception:
                pass


def build_payload(summary: dict, duck_parts: dict, duck_meta: dict) -> dict:
    """DuckDB 우선 + fast_hub_summary.json 보완으로 Redis 발행용 핵심 요약을 만든다."""
    hl = summary.get("highlights") or {}

    if duck_parts.get("prices"):
        prices = duck_parts["prices"]
    else:
        prices = [
            {
                "symbol": p.get("symbol"),
                "date": str(p.get("last_date") or ""),
                "close": round(float(p.get("last_close") or 0), 4),
                "pct_30d": round(float(p.get("pct_change_30d") or 0), 2),
            }
            for p in (hl.get("prices") or [])
        ]

    q = hl.get("queue") or {}
    if duck_parts.get("queue"):
        folders = duck_parts["queue"]["folders"]
    else:
        folders = {str(k): int(v) for k, v in (q.get("by_folder") or {}).items()}
    active = {k: int(folders.get(k, 0)) for k in ACTIVE_FOLDERS}
    queue = {
        "total": int(q.get("total") or sum(folders.values())),
        "folders": folders,
        "active": active,
        "active_total": sum(active.values()),
        "top_owners": [
            {"owner": o.get("owner", ""), "n": int(o.get("n") or 0)} for o in (q.get("top_owners") or [])[:5]
        ],
    }

    sh = hl.get("shift") or {}
    if duck_parts.get("shift"):
        shift = {
            "today": str(sh.get("today") or ""),
            "lines": duck_parts["shift"]["lines"],
            "days": duck_parts["shift"]["days"],
        }
    else:
        shift = {
            "today": str(sh.get("today") or ""),
            "lines": list(sh.get("lines") or []),
            "days": [
                {"date": str(s.get("date") or ""), "badge": s.get("badge"), "score": int(s.get("score") or 0)}
                for s in (sh.get("scores") or [])
            ],
        }

    shd = hl.get("shadow") or {}
    if duck_parts.get("shadow"):
        shadow = duck_parts["shadow"]
    else:
        shadow = {
            "signals": int(shd.get("signals") or 0),
            "items": [],
            "horizons": [
                {"horizon": h.get("horizon"), "done": int(h.get("done") or 0), "pending": int(h.get("pending") or 0)}
                for h in (shd.get("horizons") or [])
            ],
        }

    st = hl.get("study") or {}
    study = {
        "chapters": int(st.get("chapters") or 0),
        "notes": int(st.get("notes") or 0),
        "review_events": int(st.get("review_events") or 0),
    }

    return {
        "schema": "n100_redis_hub.v1",
        "key": REDIS_KEY,
        "published_at": datetime.now(KST).isoformat(timespec="seconds"),
        "source_generated_at": str(summary.get("generated_at") or ""),
        "prices": prices,
        "queue": queue,
        "shift": shift,
        "shadow": shadow,
        "study": study,
        "duckdb": {
            "ok": bool(duck_meta.get("ok")),
            "built_at": duck_meta.get("built_at", ""),
            "bytes": int(duck_meta.get("bytes") or 0),
            "tables": int(duck_meta.get("tables") or 0),
            "rows": duck_meta.get("table_rows") or {},
        },
    }


def publish(payload: dict, dry_run: bool = False) -> dict:
    body = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    raw = body.encode("utf-8")
    rec = {
        "key": REDIS_KEY,
        "ttl": REDIS_TTL,
        "bytes": len(raw),
        "sha256_12": hashlib.sha256(raw).hexdigest()[:12],
    }
    if dry_run:
        rec.update({"dry_run": True, "ok": True, "verify_match": None, "set_ms": 0.0, "get_ms": 0.0})
        return rec

    t = time.perf_counter()
    rd = FastRedis(REDIS_HOST, REDIS_PORT)
    rec["connect_ms"] = round((time.perf_counter() - t) * 1000, 3)
    try:
        t = time.perf_counter()
        resp = rd.cmd("SETEX", REDIS_KEY, REDIS_TTL, body)
        rec["set_ms"] = round((time.perf_counter() - t) * 1000, 3)
        rec["set_resp"] = resp

        t = time.perf_counter()
        got = rd.cmd("GET", REDIS_KEY)
        rec["get_ms"] = round((time.perf_counter() - t) * 1000, 3)

        t = time.perf_counter()
        ttl_now = rd.cmd("TTL", REDIS_KEY)
        rec["ttl_ms"] = round((time.perf_counter() - t) * 1000, 3)

        rec["ttl_after"] = int(ttl_now) if isinstance(ttl_now, int) else -1
        rec["stored_bytes"] = len(got.encode("utf-8")) if isinstance(got, str) else 0
        rec["verify_match"] = bool(isinstance(got, str) and got == body)
        rec["ok"] = bool(resp == "OK" and rec["verify_match"] and rec["ttl_after"] > 0)
    finally:
        rd.close()
    return rec


def check_saved() -> dict:
    t = time.perf_counter()
    rd = FastRedis(REDIS_HOST, REDIS_PORT)
    connect_ms = round((time.perf_counter() - t) * 1000, 3)
    try:
        t = time.perf_counter()
        got = rd.cmd("GET", REDIS_KEY)
        get_ms = round((time.perf_counter() - t) * 1000, 3)
        t = time.perf_counter()
        ttl_now = rd.cmd("TTL", REDIS_KEY)
        ttl_ms = round((time.perf_counter() - t) * 1000, 3)
    finally:
        rd.close()
    rec = {
        "key": REDIS_KEY,
        "exists": bool(got),
        "connect_ms": connect_ms,
        "get_ms": get_ms,
        "ttl_ms": ttl_ms,
        "ttl_after": int(ttl_now) if isinstance(ttl_now, int) else -1,
        "stored_bytes": len(got.encode("utf-8")) if isinstance(got, str) else 0,
        "sha256_12": hashlib.sha256(got.encode("utf-8")).hexdigest()[:12] if isinstance(got, str) else "",
        "ok": bool(got),
    }
    if got:
        try:
            d = json.loads(got)
            rec["digest"] = {
                "published_at": d.get("published_at"),
                "prices": len(d.get("prices") or []),
                "queue_total": (d.get("queue") or {}).get("total"),
                "queue_active_total": (d.get("queue") or {}).get("active_total"),
                "shadow_signals": (d.get("shadow") or {}).get("signals"),
                "shift_today": (d.get("shift") or {}).get("today"),
                "shift_lines": len((d.get("shift") or {}).get("lines") or []),
                "study_chapters": (d.get("study") or {}).get("chapters"),
            }
        except Exception as e:
            rec["digest_error"] = f"{type(e).__name__}: {e}"
    return rec


def bench(n: int) -> dict:
    rd = FastRedis(REDIS_HOST, REDIS_PORT)
    times: list[float] = []
    try:
        for _ in range(max(n, 1)):
            t = time.perf_counter()
            got = rd.cmd("GET", REDIS_KEY)
            times.append((time.perf_counter() - t) * 1000)
            if got is None:
                break
    finally:
        rd.close()
    times.sort()
    return {
        "n": len(times),
        "min_ms": round(times[0], 3) if times else None,
        "median_ms": round(statistics.median(times), 3) if times else None,
        "p95_ms": round(times[int(len(times) * 0.95) - 1], 3) if times else None,
        "max_ms": round(times[-1], 3) if times else None,
        "avg_ms": round(sum(times) / len(times), 3) if times else None,
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="DuckDB 허브 → Redis hermes:hub:summary 1ms 브리지")
    ap.add_argument("--dry-run", action="store_true", help="페이로드만 만들고 Redis에 쓰지 않음")
    ap.add_argument("--check", action="store_true", help="저장된 Redis 키 GET/TTL 실측만")
    ap.add_argument("--bench", type=int, default=0, metavar="N", help="GET N회 왕복 분포(ms)")
    ap.add_argument("--json", action="store_true", help="결과 영수증 JSON만 출력")
    args = ap.parse_args()

    t_all = time.perf_counter()

    if args.check or args.bench:
        out = {"ts": datetime.now(KST).isoformat(timespec="seconds"), "args": {"check": args.check, "bench": args.bench}}
        if args.check:
            out["check"] = check_saved()
        if args.bench:
            out["bench"] = bench(args.bench)
        out["ok"] = bool(out.get("check", {}).get("ok", True))
        if args.json:
            print(json.dumps(out, ensure_ascii=False, indent=1))
        else:
            c = out.get("check") or {}
            b = out.get("bench") or {}
            print(
                f"REDIS_HUB_CHECK exists={c.get('exists')} bytes={c.get('stored_bytes')} "
                f"get_ms={c.get('get_ms')} ttl={c.get('ttl_after')} "
                f"bench_median_ms={b.get('median_ms')}"
            )
        return 0 if out["ok"] else 1

    if os.getenv(FLAG_ENV, "1") == "0":
        print(f"{FLAG_ENV}=0 rollback — redis_duckdb_sync skipped")
        return 0

    if not SUMMARY_PATH.exists():
        print(f"missing summary: {SUMMARY_PATH}", file=sys.stderr)
        return 2

    t = time.perf_counter()
    summary = _load_summary()
    summary_ms = round((time.perf_counter() - t) * 1000, 3)

    duck_parts, duck_meta = _from_duckdb()
    payload = build_payload(summary, duck_parts, duck_meta)
    rec = publish(payload, dry_run=args.dry_run)
    rec["ts"] = datetime.now(KST).isoformat(timespec="seconds")
    rec["summary_ms"] = summary_ms
    rec["duckdb_ms"] = duck_meta.get("ms", 0.0)
    rec["duckdb_ok"] = bool(duck_meta.get("ok"))
    if not duck_meta.get("ok"):
        rec["duckdb_error"] = duck_meta.get("error", "")
    rec["sources"] = {
        "summary_generated_at": payload["source_generated_at"],
        "prices": len(payload["prices"]),
        "queue_total": payload["queue"]["total"],
        "queue_active_total": payload["queue"]["active_total"],
        "shift_today": payload["shift"]["today"],
        "shift_lines": len(payload["shift"]["lines"]),
        "shadow_signals": payload["shadow"]["signals"],
        "study_chapters": payload["study"]["chapters"],
    }
    rec["elapsed_ms"] = round((time.perf_counter() - t_all) * 1000, 3)

    if not args.dry_run:
        try:
            RECEIPT_PATH.write_text(json.dumps(rec, ensure_ascii=False, indent=1), encoding="utf-8")
        except Exception as e:
            rec["receipt_write_error"] = f"{type(e).__name__}: {e}"

    if args.json:
        print(json.dumps(rec, ensure_ascii=False, indent=1))
    else:
        print(
            f"REDIS_HUB_{'DRYRUN' if args.dry_run else ('OK' if rec.get('ok') else 'FAIL')} "
            f"key={rec['key']} bytes={rec['bytes']} ttl={rec.get('ttl_after', '-')} "
            f"set_ms={rec.get('set_ms')} get_ms={rec.get('get_ms')} "
            f"verify={'ok' if rec.get('verify_match') else '-'} "
            f"prices={rec['sources']['prices']} queue_active={rec['sources']['queue_active_total']} "
            f"shadow={rec['sources']['shadow_signals']} elapsed_ms={rec['elapsed_ms']}"
        )
    return 0 if rec.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
