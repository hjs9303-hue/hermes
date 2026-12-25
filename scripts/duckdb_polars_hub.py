#!/usr/bin/env python3
"""⚡ N100 초고속 데이터 허브 — Polars 집계 → DuckDB 단일 허브 + summary JSON (0토큰).

흐름
  1) 핵심 원천(SQLite·JSON)을 읽어 **Polars** 로 한 번에 집계한다(그룹·정렬·최근 N일 지표).
  2) 집계 결과를 **DuckDB** `state/n100_fast_hub.duckdb` 한 파일로 적재한다(임시 파일 → 원자적 교체).
  3) 대시보드·브리핑이 바로 읽을 `state/fast_hub_summary.json` 을 만든다.

원천(읽기 전용)
  · data/prices.db                       (ohlc 8,604행 · 7종목)
  · state/queue.db                       (tickets 3,902 · events 39,848)
  · hot_cache/study_jiwoo.db             (textbook_chapters 78)
  · private/invest-library/study_jiwoo.db(notes 36)
  · services/.../dashboard/data/study_review.db (study_events·wrong·fsrs_cards)
  · state/invest_shadow_log.json         (투자 그림자 신호 기록)
  · state/shift_3day_brief.json          (교번 3일 브리프)
  · logs/llm-usage.jsonl                 (LLM 사용량 JSONL → Polars scan_ndjson 최근 14일 집계 · 261225-P1-TOOLS-ENGINE-WIRE)

실행
  python3 scripts/duckdb_polars_hub.py            # 1회 적재(실측치 출력)
  python3 scripts/duckdb_polars_hub.py --json     # JSON만 출력
  python3 scripts/duckdb_polars_hub.py --check    # 적재 파일·테이블 검산만

롤백(1초) : 환경변수 N100_FAST_HUB_V1=0 이면 아무 파일도 쓰지 않고 끝난다.
"""
from __future__ import annotations

import argparse
import datetime as _dt
import json
import os
import pathlib
import shutil
import sqlite3
import sys
import time

import duckdb
import polars as pl

HOME = pathlib.Path.home()
HERMES = HOME / ".hermes"
STATE = HERMES / "state"
DASH = HERMES / "services/runtime/dashboard"

SRC = {
    "prices": HERMES / "data/prices.db",
    "queue": STATE / "queue.db",
    "study_hot": HERMES / "hot_cache/study_jiwoo.db",
    "study_notes": HERMES / "private/invest-library/study_jiwoo.db",
    "study_review": DASH / "data/study_review.db",
    "shadow": STATE / "invest_shadow_log.json",
    "shift": STATE / "shift_3day_brief.json",
}
USAGE_JSONL = HERMES / "logs/llm-usage.jsonl"
OUT_DUCK = STATE / "n100_fast_hub.duckdb"
OUT_JSON = STATE / "fast_hub_summary.json"
TMP_SHARED = pathlib.Path("/dev/shm")
KST_OFFSET = 9 * 3600
SCHEMA = "n100_fast_hub.v1"


def _now_iso() -> str:
    return _dt.datetime.now().astimezone().isoformat(timespec="seconds")


def _enabled() -> bool:
    return os.getenv("N100_FAST_HUB_V1", "1") != "0"


def _sqlite_ro(path: pathlib.Path) -> sqlite3.Connection:
    con = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=3)
    con.execute("PRAGMA query_only=1")
    return con


def _table(path: pathlib.Path, sql: str) -> pl.DataFrame:
    """SQLite 읽기 전용 조회 → Polars DataFrame (작은 표는 이 방법이 가장 빠르다)."""
    if not path.exists():
        return pl.DataFrame()
    try:
        con = _sqlite_ro(path)
        try:
            cur = con.execute(sql)
            cols = [d[0] for d in cur.description]
            rows = cur.fetchall()
        finally:
            con.close()
    except Exception:
        return pl.DataFrame()
    if not rows:
        return pl.DataFrame(schema={c: pl.Utf8 for c in cols})
    return pl.DataFrame(rows, schema=cols, orient="row")


# ── 1) Polars 집계 ──────────────────────────────────────────────────────────
def agg_prices() -> tuple[pl.DataFrame, pl.DataFrame]:
    df = _table(SRC["prices"], "SELECT symbol, date, open, high, low, close, volume FROM ohlc")
    if df.is_empty():
        return pl.DataFrame(), pl.DataFrame()
    df = df.with_columns(
        pl.col("date").cast(pl.Utf8),
        pl.col("close").cast(pl.Float64),
        pl.col("volume").cast(pl.Float64),
    ).sort(["symbol", "date"])
    latest = (
        df.group_by("symbol", maintain_order=True)
        .agg(
            pl.col("date").last().alias("last_date"),
            pl.col("close").last().round(4).alias("last_close"),
            pl.col("close").tail(30).mean().round(4).alias("avg_close_30d"),
            pl.col("close").tail(30).min().round(4).alias("min_close_30d"),
            pl.col("close").tail(30).max().round(4).alias("max_close_30d"),
            pl.col("close").tail(30).first().alias("first_close_30d"),
            pl.col("volume").tail(30).mean().round(1).alias("avg_volume_30d"),
            pl.len().alias("rows"),
        )
        .with_columns(
            ((pl.col("last_close") - pl.col("first_close_30d")) / pl.col("first_close_30d") * 100)
            .round(2).alias("pct_change_30d")
        )
        .drop("first_close_30d")
        .sort("symbol")
    )
    tail = df.group_by("symbol", maintain_order=True).tail(5).sort(["symbol", "date"])
    return latest, tail


def agg_queue() -> dict[str, pl.DataFrame]:
    t = _table(SRC["queue"], "SELECT folder, status, owner, tier, priority, claimed_by FROM tickets")
    out: dict[str, pl.DataFrame] = {}
    if t.is_empty():
        return out
    t = t.with_columns([pl.col(c).fill_null("").cast(pl.Utf8) for c in t.columns])
    parts = []
    for dim in ("folder", "tier", "priority", "owner"):
        g = (
            t.group_by(dim).len().rename({"len": "n"})
            .with_columns(pl.lit(dim).alias("dim"))
            .select(["dim", pl.col(dim).alias("key"), "n"])
            .sort("n", descending=True)
        )
        parts.append(g)
    out["queue_breakdown"] = pl.concat(parts)
    ev = _table(SRC["queue"], "SELECT ts, kind FROM events")
    if not ev.is_empty():
        ev = ev.with_columns(
            pl.from_epoch((pl.col("ts").cast(pl.Float64) + KST_OFFSET).cast(pl.Int64), time_unit="s")
            .dt.date().cast(pl.Utf8).alias("day")
        )
        out["queue_events_daily"] = (
            ev.group_by("day", "kind").len().rename({"len": "n"}).sort("day", descending=True).head(30)
        )
    return out


def agg_study() -> dict[str, pl.DataFrame]:
    out: dict[str, pl.DataFrame] = {}
    ch = _table(SRC["study_hot"], "SELECT id, topic, source, title, read_done, updated_at FROM textbook_chapters")
    if not ch.is_empty():
        ch = ch.with_columns(
            pl.col("read_done").cast(pl.Float64, strict=False).fill_null(0).cast(pl.Int64).alias("read_done"),
            pl.col("topic").fill_null("").cast(pl.Utf8),
            pl.col("source").fill_null("").cast(pl.Utf8),
        )
        out["study_chapters"] = ch.select(["id", "topic", "source", "title", "read_done", "updated_at"])
        out["study_chapter_topics"] = (
            ch.group_by("topic").agg(pl.len().alias("chapters"), pl.col("read_done").sum().alias("read_done"))
            .sort("chapters", descending=True)
        )
    notes = _table(SRC["study_notes"], "SELECT id, kind, title, created_at FROM notes")
    if not notes.is_empty():
        notes = notes.with_columns(pl.col("kind").fill_null("").cast(pl.Utf8))
        out["study_notes"] = notes
        out["study_notes_by_kind"] = notes.group_by("kind").len().rename({"len": "n"}).sort("n", descending=True)
    ev = _table(SRC["study_review"], "SELECT ts, event_type, concept_key, is_correct FROM study_events")
    if not ev.is_empty():
        ev = ev.with_columns(
            pl.col("is_correct").cast(pl.Float64, strict=False),
            pl.col("event_type").fill_null("").cast(pl.Utf8),
        )
        out["study_review_events"] = (
            ev.group_by("event_type")
            .agg(pl.len().alias("n"), pl.col("is_correct").mean().round(3).alias("accuracy"))
            .sort("n", descending=True)
        )
    wrong = _table(SRC["study_review"], "SELECT subject, section, wrong_count, due_date FROM wrong")
    if not wrong.is_empty():
        out["study_wrong"] = wrong
    cards = _table(SRC["study_review"], "SELECT qid, due, reps, lapses FROM fsrs_cards")
    if not cards.is_empty():
        out["study_fsrs_cards"] = cards
    return out


def _load_json(path: pathlib.Path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None


def agg_shadow() -> dict[str, pl.DataFrame]:
    raw = _load_json(SRC["shadow"]) or {}
    out: dict[str, pl.DataFrame] = {}
    recs = raw.get("records") or []
    if recs:
        out["shadow_signals"] = pl.DataFrame(
            {
                "id": [str(r.get("id", "")) for r in recs],
                "date": [str(r.get("date", "")) for r in recs],
                "symbol": [str(r.get("symbol", "")) for r in recs],
                "name": [str(r.get("name", "")) for r in recs],
                "source": [str(r.get("source", "")) for r in recs],
                "entry_price": [float(r.get("entry_price") or 0) for r in recs],
                "signals": [",".join(r.get("signals") or []) for r in recs],
            }
        )
    summary = raw.get("summary") or {}
    rows = []
    for horizon, h in (summary.get("by_horizon") or {}).items():
        if not isinstance(h, dict):
            continue
        rows.append(
            {
                "horizon": str(horizon),
                "done": int(h.get("done") or 0),
                "pending": int(h.get("pending") or 0),
                "no_data": int(h.get("no_data") or 0),
                "avg_return_pct": float(h.get("avg_return_pct") or 0),
                "win_rate_pct": float(h.get("win_rate_pct") or 0),
            }
        )
    if rows:
        out["shadow_horizon"] = pl.DataFrame(rows)
    return out


def agg_llm_usage() -> dict[str, pl.DataFrame]:
    """llm-usage.jsonl(수만 행)을 Polars LazyFrame(scan_ndjson)으로 최근 14일 집계.
    261225-P1-TOOLS-ENGINE-WIRE: TOOLS_ENGINE_WIRE_V1=0 이면 빈 결과(기존 경로 1초 롤백).
    """
    out: dict[str, pl.DataFrame] = {}
    if os.getenv("TOOLS_ENGINE_WIRE_V1", "1") == "0" or not USAGE_JSONL.exists():
        return out
    try:
        lf = pl.scan_ndjson(str(USAGE_JSONL), ignore_errors=True)
        base = lf.select(
            pl.col("ts").cast(pl.Utf8).str.slice(0, 10).alias("day"),
            pl.col("model").cast(pl.Utf8).fill_null("").alias("model"),
            pl.col("provider").cast(pl.Utf8).fill_null("").alias("provider"),
            pl.col("in").cast(pl.Int64, strict=False).fill_null(0).alias("tok_in"),
            pl.col("out").cast(pl.Int64, strict=False).fill_null(0).alias("tok_out"),
            pl.col("cached").cast(pl.Int64, strict=False).fill_null(0).alias("tok_cached"),
        )
        cutoff = (_dt.datetime.now().astimezone() - _dt.timedelta(days=13)).strftime("%Y-%m-%d")
        lazy = base.filter(pl.col("day") >= cutoff)
        daily = (
            lazy.group_by("day")
            .agg(
                pl.len().alias("calls"),
                pl.col("tok_in").sum().alias("tok_in"),
                pl.col("tok_cached").sum().alias("tok_cached"),
                pl.col("tok_out").sum().alias("tok_out"),
            )
            .with_columns(
                pl.when(pl.col("tok_in") > 0)
                .then((pl.col("tok_cached") * 100.0 / pl.col("tok_in")).round(1))
                .otherwise(0.0)
                .alias("cached_rate")
            )
            .sort("day")
            .collect()
        )
        by_model = (
            lazy.group_by(["provider", "model"])
            .agg(
                pl.len().alias("calls"),
                pl.col("tok_in").sum().alias("tok_in"),
                pl.col("tok_out").sum().alias("tok_out"),
            )
            .sort("tok_in", descending=True)
            .head(15)
            .collect()
        )
        if not daily.is_empty():
            out["llm_usage_daily"] = daily
        if not by_model.is_empty():
            out["llm_usage_by_model"] = by_model
    except Exception:
        return {}
    return out


def agg_shift() -> dict[str, pl.DataFrame]:
    raw = _load_json(SRC["shift"]) or {}
    out: dict[str, pl.DataFrame] = {}
    days = raw.get("days") or []
    if days:
        out["shift_days"] = pl.DataFrame(
            {
                "date": [str(d.get("date", "")) for d in days],
                "dow": [str(d.get("dow", "")) for d in days],
                "rel": [str(d.get("rel", "")) for d in days],
                "type": [str(d.get("type", "")) for d in days],
                "badge": [str(d.get("badge", "")) for d in days],
                "mode": [str(d.get("mode", "")) for d in days],
                "score": [int(d.get("score") or 0) for d in days],
                "title": [str(d.get("title", "")) for d in days],
            }
        )
    lines = raw.get("lines") or []
    if lines:
        out["shift_lines"] = pl.DataFrame({"seq": list(range(1, len(lines) + 1)), "text": [str(x) for x in lines]})
    return out


# ── 2) DuckDB 적재 ──────────────────────────────────────────────────────────
def _load_frames(con: duckdb.DuckDBPyConnection, frames: dict[str, pl.DataFrame]) -> dict[str, int]:
    rows = {}
    for name, df in frames.items():
        if df is None or df.is_empty():
            rows[name] = 0
            continue
        pq = TMP_SHARED / f"_n100_hub_{os.getpid()}_{name}.parquet"
        try:
            df.write_parquet(str(pq), compression="uncompressed", statistics=False)
            con.execute(f'CREATE OR REPLACE TABLE "{name}" AS SELECT * FROM read_parquet(\'{pq}\')')
            rows[name] = int(df.height)
        finally:
            try:
                pq.unlink()
            except OSError:
                pass
    return rows


def build_hub() -> dict:
    t0 = time.perf_counter()
    phases: dict[str, float] = {}
    _last = [t0]

    def _tap(name: str) -> None:
        now = time.perf_counter()
        phases[name] = round((now - _last[0]) * 1000, 1)
        _last[0] = now

    if not _enabled():
        return {"ok": False, "skipped": "N100_FAST_HUB_V1=0", "elapsed_ms": 0}

    prices_latest, prices_tail = agg_prices()
    _tap("prices")
    frames: dict[str, pl.DataFrame] = {}
    if not prices_latest.is_empty():
        frames["prices_latest"] = prices_latest
        frames["prices_tail"] = prices_tail
    frames.update(agg_queue())
    _tap("queue")
    frames.update(agg_study())
    frames.update(agg_shadow())
    frames.update(agg_shift())
    _tap("study_json")
    frames.update(agg_llm_usage())
    _tap("llm_usage")

    tmp_db = TMP_SHARED / f".n100_fast_hub.tmp.{os.getpid()}.duckdb"
    if not TMP_SHARED.exists() or not os.access(TMP_SHARED, os.W_OK):
        tmp_db = STATE / f".n100_fast_hub.tmp.{os.getpid()}.duckdb"
    for leftover in (tmp_db, pathlib.Path(str(tmp_db) + ".wal")):
        try:
            leftover.unlink()
        except OSError:
            pass
    con = duckdb.connect(str(tmp_db))
    try:
        con.execute("SET threads TO 2")
        con.execute("SET preserve_insertion_order TO false")
        _tap("connect")
        table_rows = _load_frames(con, frames)
        _tap("load")
        con.execute(
            "CREATE OR REPLACE TABLE hub_meta AS SELECT "
            f"'{SCHEMA}' AS schema, '{_now_iso()}' AS built_at, "
            f"'N100_FAST_HUB_V1' AS flag, {len(SRC)} AS source_count"
        )
        con.execute("CHECKPOINT")
        _tap("checkpoint")
    finally:
        con.close()
    # /dev/shm(tmpfs)에서 만든 허브를 state 로 원자적 교체(원본은 완성 전까지 그대로)
    disk_tmp = STATE / f".n100_fast_hub.stage.{os.getpid()}.duckdb"
    shutil.copyfile(tmp_db, disk_tmp)
    os.replace(disk_tmp, OUT_DUCK)
    for stale in (tmp_db, pathlib.Path(str(tmp_db) + ".wal"),
                  OUT_DUCK.parent / (OUT_DUCK.name + ".wal")):
        try:
            stale.unlink()
        except OSError:
            pass
    _tap("close_replace")

    elapsed_ms = round((time.perf_counter() - t0) * 1000, 1)

    # 요약 JSON — 대시보드·브리핑이 파일 1개로 읽는다
    q = frames
    qb = q.get("queue_breakdown")
    by_folder, top_owners = {}, []
    if qb is not None and not qb.is_empty():
        fb = qb.filter(pl.col("dim") == "folder")
        by_folder = {r["key"]: int(r["n"]) for r in fb.to_dicts()}
        ob = qb.filter(pl.col("dim") == "owner").head(6)
        top_owners = [{"owner": r["key"], "n": int(r["n"])} for r in ob.to_dicts()]
    summary = {
        "schema": SCHEMA,
        "flag": "N100_FAST_HUB_V1",
        "generated_at": _now_iso(),
        "elapsed_ms": elapsed_ms,
        "duckdb": {"path": str(OUT_DUCK), "bytes": OUT_DUCK.stat().st_size, "tables": table_rows},
        "sources": {
            "prices_rows": int(q["prices_latest"]["rows"].sum()) if "prices_latest" in q else 0,
            "tickets": sum(by_folder.values()),
            "study_chapters": int(q["study_chapters"].height) if "study_chapters" in q else 0,
        },
        "highlights": {
            "prices": (
                [{"symbol": r["symbol"], "last_date": r["last_date"], "last_close": r["last_close"],
                  "pct_change_30d": r["pct_change_30d"]} for r in q["prices_latest"].to_dicts()]
                if "prices_latest" in q else []
            ),
            "queue": {
                "total": sum(by_folder.values()),
                "by_folder": by_folder,
                "active_folder": {k: by_folder.get(k, 0) for k in ("대기", "진행중", "보류")},
                "top_owners": top_owners,
            },
            "study": {
                "chapters": int(q["study_chapters"].height) if "study_chapters" in q else 0,
                "read_done": int(q["study_chapters"]["read_done"].sum()) if "study_chapters" in q else 0,
                "notes": int(q["study_notes"].height) if "study_notes" in q else 0,
                "review_events": int(q["study_review_events"]["n"].sum()) if "study_review_events" in q else 0,
                "wrong": int(q["study_wrong"].height) if "study_wrong" in q else 0,
                "fsrs_cards": int(q["study_fsrs_cards"].height) if "study_fsrs_cards" in q else 0,
            },
            "shadow": {
                "signals": int(q["shadow_signals"].height) if "shadow_signals" in q else 0,
                "horizons": (
                    [{"horizon": r["horizon"], "pending": r["pending"], "done": r["done"]}
                     for r in q["shadow_horizon"].to_dicts()]
                    if "shadow_horizon" in q else []
                ),
            },
            "llm_usage": {
                "days": int(q["llm_usage_daily"].height) if "llm_usage_daily" in q else 0,
                "today": (
                    q["llm_usage_daily"].to_dicts()[-1]
                    if "llm_usage_daily" in q and not q["llm_usage_daily"].is_empty() else {}
                ),
                "top_models": (
                    q["llm_usage_by_model"].head(5).to_dicts() if "llm_usage_by_model" in q else []
                ),
            },
            "shift": {
                "today": q["shift_days"]["date"][0] if "shift_days" in q else "",
                "lines": q["shift_lines"]["text"].to_list() if "shift_lines" in q else [],
                "scores": (
                    [{"date": r["date"], "badge": r["badge"], "score": r["score"]}
                     for r in q["shift_days"].to_dicts()]
                    if "shift_days" in q else []
                ),
            },
        },
    }
    tmp_json = OUT_JSON.with_name(OUT_JSON.name + f".tmp.{os.getpid()}")
    tmp_json.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp_json, OUT_JSON)
    _tap("summary_json")
    return {"ok": True, "elapsed_ms": elapsed_ms, "tables": table_rows,
            "duckdb_bytes": summary["duckdb"]["bytes"], "phases": phases}


def check_hub() -> dict:
    if not OUT_DUCK.exists():
        return {"ok": False, "error": "duckdb 없음"}
    con = duckdb.connect(str(OUT_DUCK), read_only=True)
    try:
        tabs = [r[0] for r in con.execute("SHOW TABLES").fetchall()]
        counts = {}
        for t in tabs:
            counts[t] = int(con.sql(f'SELECT count(*) FROM "{t}"').fetchall()[0][0])
    finally:
        con.close()
    summ = _load_json(OUT_JSON) or {}
    return {
        "ok": bool(tabs) and OUT_JSON.exists(),
        "tables": counts,
        "duckdb_bytes": OUT_DUCK.stat().st_size,
        "json_elapsed_ms": summ.get("elapsed_ms"),
        "json_bytes": OUT_JSON.stat().st_size if OUT_JSON.exists() else 0,
    }


def bench(n: int = 5) -> dict:
    runs = []
    phases_all = []
    for _ in range(max(1, n)):
        r = build_hub()
        runs.append(r.get("elapsed_ms", 0))
        phases_all.append(r.get("phases") or {})
    runs_sorted = sorted(runs)
    return {
        "runs_ms": runs,
        "min_ms": runs_sorted[0],
        "median_ms": runs_sorted[len(runs_sorted) // 2],
        "max_ms": runs_sorted[-1],
        "phases": phases_all,
        "loadavg": pathlib.Path("/proc/loadavg").read_text().split()[:3] if pathlib.Path("/proc/loadavg").exists() else [],
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--bench", type=int, default=0, metavar="N")
    args = ap.parse_args()
    if args.bench:
        print(json.dumps(bench(args.bench), ensure_ascii=False))
        return 0
    if args.check:
        print(json.dumps(check_hub(), ensure_ascii=False))
        return 0
    res = build_hub()
    if args.json:
        print(json.dumps(res, ensure_ascii=False))
    else:
        print(
            f"HUB_OK={res.get('ok')} elapsed_ms={res.get('elapsed_ms')} "
            f"tables={len(res.get('tables') or {})} duckdb={res.get('duckdb_bytes')}B"
        )
        for k, v in (res.get("tables") or {}).items():
            print(f"  · {k}: {v}")
    return 0 if res.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
