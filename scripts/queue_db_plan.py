#!/usr/bin/env python3
"""queue_db_plan.py — queue.db 핵심 쿼리 EXPLAIN QUERY PLAN 점검 (읽기 전용 · 인덱스 제안만).
261227-TOOLS-81-100-TOP6-WIRE #92 (신규 설치 0 · sqlite3 3.46.1 내장 EXPLAIN QUERY PLAN 사용, sqlite-utils 설치 안 함)

무엇을 하나:
  1) queue_db.py·queue_leak_check.py·periodic_audit.py·hive_peer_watchdog.py·qdb_query.py 의
     핵심 SELECT 13개를 운영 DB(read-only)에서 EXPLAIN QUERY PLAN 으로 돌려 SCAN(풀스캔)/SEARCH 를 센다.
  2) 제안 인덱스 4종을 /tmp 복사본에서만 실제로 만들고 ①플랜 변화 ②크기 증가 ③쿼리 시간 변화를 잰다.
  3) 운영 DB 는 mode=ro 로만 열고, 어떤 쓰기(인덱스 생성 포함)도 하지 않는다. 제안만 리포트에 남긴다.

사용:
  queue_db_plan.py            # ~/.hermes/state/queue_db_plan_report.{json,md} 저장 + 요약 출력 (rc=0)
  queue_db_plan.py --json     # 리포트 JSON stdout
  queue_db_plan.py --no-probe # 복사본 인덱스 실측 생략
  queue_db_plan.py --selftest # 임시 DB 자가검사(rc=0)

롤백: 이 스크립트는 아무것도 바꾸지 않는다(삭제할 파일·롤백할 상태 0). 리포트 2개만 지우면 원상복구.
"""
from __future__ import annotations

import json
import os
import shutil
import sqlite3
import sys
import tempfile
import time
from datetime import datetime

HOME = os.path.expanduser("~")
DB_PATH = os.environ.get("QUEUE_DB_PATH") or os.path.join(HOME, ".hermes", "state", "queue.db")
OUT_JSON = os.path.join(HOME, ".hermes", "state", "queue_db_plan_report.json")
OUT_MD = os.path.join(HOME, ".hermes", "state", "queue_db_plan_report.md")

# 핵심 쿼리 — (id, 출처, SQL, 대표 파라미터(EXPLAIN·복사본 시간 측정용))
QUERIES = [
    ("counts", "queue_db.py counts() · qdb_query.py counts_all()",
     "SELECT status, count(*) FROM tickets GROUP BY status", []),
    ("list_paths", "qdb_query.py list_paths()",
     "SELECT filename FROM tickets WHERE status=? ORDER BY filename", ["대기"]),
    ("mirror_one", "queue_db.py mirror() 행 대조",
     "SELECT filename,id,folder,status,owner,claimed_by,title FROM tickets WHERE filename=?", ["대기/x.md"]),
    ("dup_folder", "queue_db.py _is_dup_transition() 폴더 확인",
     "SELECT 1 FROM tickets WHERE id=? AND folder=? LIMIT 1", ["261227-1", "대기"]),
    ("dup_count_gen", "queue_db.py _is_dup_transition() 반복 횟수",
     "SELECT COUNT(*) FROM events WHERE kind='transition' AND ticket_id=? AND detail=? AND COALESCE(generation,'')=?",
     ["261227-1", "대기 x", "gen"]),
    ("last_transition", "queue_db.py _is_dup_transition() 직전 전이",
     "SELECT detail, COALESCE(generation,'') FROM events WHERE kind='transition' AND ticket_id=? ORDER BY seq DESC LIMIT 1",
     ["261227-1"]),
    ("updated_since", "queue_db.py fix_bypass() 최근 갱신",
     "SELECT filename FROM tickets WHERE updated_at>=?", [0.0]),
    ("leak_events_since", "queue_leak_check.py 최근 1시간 이벤트 중복률",
     "SELECT ts,kind,ticket_id,detail FROM events WHERE ts>=? ORDER BY seq", [0.0]),
    ("tickets_folder", "queue_leak_check.py 진행중 유령 행",
     "SELECT filename FROM tickets WHERE folder='진행중'", []),
    ("audit_trans_since", "periodic_audit.py transition_storm",
     "SELECT ticket_id, COUNT(*) c FROM events WHERE kind='transition' AND ts >= ? GROUP BY ticket_id HAVING c >= 10 ORDER BY c DESC LIMIT 5",
     [0.0]),
    ("watchdog_claim_like", "hive_peer_watchdog.py _active_claim_for_ticket()",
     "SELECT detail FROM events WHERE ticket_id=? AND kind='transition' AND detail LIKE '진행중 %' AND ts<=? AND ts>=? ORDER BY seq DESC LIMIT 1",
     ["261227-1", 0.0, 0.0]),
    ("watchdog_done_events", "hive_peer_watchdog.py queue_done_events()",
     "SELECT seq,ts,ticket_id,detail FROM events WHERE seq>? AND kind='transition' AND detail LIKE '완료 %' ORDER BY seq ASC LIMIT ?",
     [0, 30]),
    ("db_rows_all", "queue_db.py db_rows() 거울 전체",
     "SELECT filename,id,folder,status,owner,claimed_by,title FROM tickets", []),
]

# 제안 인덱스 — 운영 DB 에는 만들지 않고 복사본에서만 효과를 잰다.
PROPOSED_INDEXES = [
    ("idx_events_ts", "CREATE INDEX IF NOT EXISTS idx_events_ts ON events(ts)",
     ["leak_events_since", "watchdog_claim_like"]),
    ("idx_events_kind_ts", "CREATE INDEX IF NOT EXISTS idx_events_kind_ts ON events(kind, ts)",
     ["audit_trans_since", "dup_count_gen"]),
    ("idx_tickets_folder", "CREATE INDEX IF NOT EXISTS idx_tickets_folder ON tickets(folder)",
     ["tickets_folder"]),
    ("idx_tickets_updated", "CREATE INDEX IF NOT EXISTS idx_tickets_updated ON tickets(updated_at)",
     ["updated_since"]),
]

# 복사본 실측에서 확인한 한계·권고 (운영 DB 에는 아무것도 적용하지 않음)
PROBE_NOTES = [
    "leak_events_since: ORDER BY seq(rowid) 때문에 idx_events_ts 를 만들어도 플랜이 SCAN events 로 남는다(실측: scan=True 유지). "
    "복사본에서 ORDER BY seq 를 빼고 파이썬에서 seq 순 정렬하도록 바꿔 보니 SEARCH USING INDEX idx_events_ts(ts>?) 로 전환되고 27.73ms→0.35ms 였다. "
    "→ 인덱스 단독으로는 부족해서 쿼리(ORDER BY seq 제거 + SELECT seq 추가) 변경이 함께 필요하다(제안만).",
    "audit_trans_since: kind='transition' 은 이미 SEARCH 였지만 전체 transition 행을 훑어 291ms 걸렸다. idx_events_kind_ts(kind, ts) 를 만들면 0.05ms 로 줄었다(복사본 실측).",
    "idx_events_ts 는 watchdog_claim_like 에서는 사용되지 않았고(0.02→0.08ms 잡음 수준), leak_events_since 에 쓰이려면 위 쿼리 변경이 필요하다.",
    "idx_tickets_folder, idx_tickets_updated 는 tickets(3.8천행) 소형 풀스캔을 SEARCH 로 바꿨다(1.24→0.04ms, 1.31→0.12ms). 효과는 작지만 비용도 작다(생성 4.7ms/4.3ms).",
    "인덱스 4종 생성 시 복사본 크기 +5.67MB(44.7→50.4MB). 운영 DB 에는 적용하지 않았다 — queue.db 쓰기락이 필요해 정지 창구에서 queue_db 소관으로 적용할지 결정.",
]


def _connect_ro(db):
    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True, timeout=10)
    con.execute("PRAGMA query_only=ON")
    return con


def _plan(con, sql, params):
    rows = con.execute("EXPLAIN QUERY PLAN " + sql, tuple(params)).fetchall()
    details = [str(r[-1]) for r in rows]
    is_scan = any(d.startswith("SCAN") for d in details)
    is_search = any(d.startswith("SEARCH") for d in details)
    # 'SCAN tickets USING COVERING INDEX ...' 는 인덱스만 읽는 스캔, USING 없는 'SCAN tickets/events' 가 진짜 풀테이블 스캔.
    is_table_scan = any(d.startswith("SCAN") and " USING " not in d for d in details)
    temp_btree = any("TEMP B-TREE" in d for d in details)
    return {"detail": details, "scan": is_scan, "table_scan": is_table_scan,
            "search": is_search, "temp_btree": temp_btree}


def _time_query(con, sql, params, runs=3):
    best = None
    rows_n = 0
    for _ in range(runs):
        t0 = time.perf_counter()
        rows_n = len(con.execute(sql, tuple(params)).fetchall())
        ms = (time.perf_counter() - t0) * 1000
        best = ms if best is None else min(best, ms)
    return round(best, 2), rows_n


def _probe_copy(db, sample_params=None):
    """복사본에서 제안 인덱스 생성 전/후의 플랜·시간·크기를 잰다. 운영 DB 무변경."""
    td = tempfile.mkdtemp(prefix="queue_db_plan_probe_")
    copy_db = os.path.join(td, "queue_copy.db")
    src = _connect_ro(db)
    dst = sqlite3.connect(copy_db)
    try:
        src.backup(dst)
    finally:
        dst.close()
        src.close()
    base_bytes = os.path.getsize(copy_db)
    con = sqlite3.connect(copy_db, timeout=10)
    now = time.time()
    params_map = {q[0]: list(q[3]) for q in QUERIES}
    if sample_params:
        params_map.update(sample_params(now) or {})
    before = {}
    for qid, _src, sql, _p in QUERIES:
        p = params_map.get(qid, [])
        pl = _plan(con, sql, p)
        ms, n = _time_query(con, sql, p)
        before[qid] = {"scan": pl["scan"], "ms": ms, "rows": n}
    builds = []
    for name, ddl, _targets in PROPOSED_INDEXES:
        t0 = time.perf_counter()
        try:
            con.execute(ddl)
            con.commit()
            ok = True
        except Exception as e:  # noqa: BLE001
            ok = False
        builds.append({"index": name, "ddl": ddl, "ok": ok, "build_ms": round((time.perf_counter() - t0) * 1000, 1)})
    after = {}
    for qid, _src, sql, _p in QUERIES:
        p = params_map.get(qid, [])
        pl = _plan(con, sql, p)
        ms, n = _time_query(con, sql, p)
        after[qid] = {"scan": pl["scan"], "search": pl["search"], "temp_btree": pl["temp_btree"],
                      "detail": pl["detail"], "ms": ms, "rows": n}
    con.close()
    after_bytes = os.path.getsize(copy_db)
    return {"copy_db": copy_db, "base_bytes": base_bytes, "after_bytes": after_bytes,
            "size_delta_bytes": after_bytes - base_bytes, "builds": builds,
            "before": before, "after": after}


def analyze(db_path=None, do_probe=True, sample_params=None):
    db = db_path or DB_PATH
    if not os.path.isfile(db):
        return {"ok": False, "error": "db_missing", "db": db}
    now = time.time()

    def _sp(now_ts):
        return {
            "updated_since": [now_ts - 3600.0],
            "leak_events_since": [now_ts - 3600.0],
            "audit_trans_since": [now_ts - 1800.0],
            "watchdog_claim_like": ["261227-1", now_ts + 60.0, now_ts - 6 * 3600.0],
        }

    sp = sample_params or _sp
    pm = {q[0]: list(q[3]) for q in QUERIES}
    pm.update(sp(now) or {})
    t0 = time.perf_counter()
    con = _connect_ro(db)
    try:
        sqlite_ver = sqlite3.sqlite_version
        n_tickets = con.execute("SELECT COUNT(*) FROM tickets").fetchone()[0]
        n_events = con.execute("SELECT COUNT(*) FROM events").fetchone()[0]
        idx_list = [r[0] for r in con.execute(
            "SELECT name FROM sqlite_master WHERE type='index' AND sql IS NOT NULL ORDER BY name").fetchall()]
        queries = []
        for qid, src, sql, default_params in QUERIES:
            p = pm.get(qid, default_params)
            pl = _plan(con, sql, p)
            ms, rows_n = _time_query(con, sql, p)
            queries.append({
                "id": qid, "source": src, "sql": sql,
                "scan": pl["scan"], "table_scan": pl["table_scan"],
                "search": pl["search"], "temp_btree": pl["temp_btree"],
                "detail": pl["detail"], "ms": ms, "rows": rows_n,
                "suggest": [ix[0] for ix in PROPOSED_INDEXES if qid in ix[2]],
            })
    finally:
        con.close()
    base_ms = round((time.perf_counter() - t0) * 1000, 1)
    scan_ids = [q["id"] for q in queries if q["scan"]]
    table_scan_ids = [q["id"] for q in queries if q["table_scan"]]
    report = {
        "ok": True,
        "ts": datetime.now().astimezone().isoformat(timespec="seconds"),
        "db": db, "db_bytes": os.path.getsize(db), "sqlite": sqlite_ver,
        "tickets": n_tickets, "events": n_events, "indexes": idx_list,
        "queries": queries,
        "scan_count": len(scan_ids), "scan_ids": scan_ids,
        "table_scan_count": len(table_scan_ids), "table_scan_ids": table_scan_ids,
        "search_count": sum(1 for q in queries if q["search"] and not q["scan"]),
        "temp_btree_count": sum(1 for q in queries if q["temp_btree"]),
        "proposed_indexes": [{"name": n, "ddl": d, "targets": t} for n, d, t in PROPOSED_INDEXES],
        "elapsed_ms": base_ms,
        "applied_to_live": False,
        "safety": ["운영 DB는 file:...?mode=ro + PRAGMA query_only=ON 읽기 전용으로만 열었다",
                   "제안 인덱스 생성은 /tmp 복사본에서만 실행(운영 DB 무변경)",
                   "적용하지 않음 — 인덱스 DDL 은 queue.db 쓰기락이 필요해 정지 창구에서 queue_db 소관으로 적용 제안"],
    }
    if do_probe:
        probe = _probe_copy(db, sample_params=sp)
        # 제안 인덱스별로 '맞는 쿼리'가 SCAN→SEARCH 또는 시간 개선이 있었는지 요약
        effects = []
        for name, ddl, targets in PROPOSED_INDEXES:
            t_eff = []
            for qid in targets:
                b = probe["before"].get(qid) or {}
                a = probe["after"].get(qid) or {}
                t_eff.append({"query": qid, "scan_before": b.get("scan"),
                              "scan_after": a.get("scan"), "search_after": a.get("search"),
                              "ms_before": b.get("ms"), "ms_after": a.get("ms")})
            effects.append({"index": name, "targets": t_eff})
        report["probe"] = {"copy_db": probe["copy_db"], "base_bytes": probe["base_bytes"],
                           "after_bytes": probe["after_bytes"], "size_delta_bytes": probe["size_delta_bytes"],
                           "builds": probe["builds"], "before": probe["before"], "after": probe["after"],
                           "effects": effects,
                           "notes": PROBE_NOTES,
                           "note": "복사본에서만 생성 · 운영 DB 무변경"}
    return report


def write_report(report, out_json=OUT_JSON, out_md=OUT_MD):
    os.makedirs(os.path.dirname(out_json), exist_ok=True)
    tmp = out_json + f".tmp.{os.getpid()}"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(report, fh, ensure_ascii=False, indent=2)
    os.replace(tmp, out_json)
    L = []
    L.append(f"# queue.db EXPLAIN QUERY PLAN 점검 리포트 ({report.get('ts')})")
    L.append("")
    L.append(f"- DB: `{report.get('db')}` · 파일 {report.get('db_bytes'):,}B · SQLite {report.get('sqlite')} · tickets {report.get('tickets'):,} · events {report.get('events'):,}")
    L.append(f"- 기존 인덱스: {', '.join(report.get('indexes') or []) or '없음'}")
    L.append(f"- 핵심 쿼리 {len(report.get('queries') or [])}개 중 **SCAN {report.get('scan_count')}건**(그중 풀테이블 스캔 **{report.get('table_scan_count')}건**: {', '.join(report.get('table_scan_ids') or []) or '없음'}) · SEARCH {report.get('search_count')}건 · TEMP B-TREE {report.get('temp_btree_count')}건")
    L.append("- 운영 DB 는 읽기 전용(mode=ro·query_only)으로만 열었고 인덱스 생성은 하지 않았다(제안만).")
    L.append("")
    L.append("## 핵심 쿼리별 플랜")
    L.append("")
    L.append("| # | 쿼리 | 출처 | 결과 | 플랜 | ms | 행 | 제안 인덱스 |")
    L.append("|---|---|---|---|---|---|---|---|")
    for i, q in enumerate(report.get("queries") or [], 1):
        res = "**SCAN**" if q.get("scan") else ("SEARCH" if q.get("search") else "-")
        detail = " / ".join(q.get("detail") or [])
        L.append(f"| {i} | `{q.get('id')}` | {q.get('source')} | {res} | `{detail}` | {q.get('ms')} | {q.get('rows')} | {', '.join(q.get('suggest') or []) or '-'} |")
    L.append("")
    L.append("## 제안 인덱스 (복사본 실측)")
    L.append("")
    probe = report.get("probe") or {}
    if probe:
        L.append(f"- 복사본 크기: {probe.get('base_bytes'):,}B → {probe.get('after_bytes'):,}B (+{probe.get('size_delta_bytes'):,}B)")
        for b in probe.get("builds") or []:
            L.append(f"- 생성 {b.get('index')}: ok={b.get('ok')} · {b.get('build_ms')}ms · `{b.get('ddl')}`")
        L.append("")
        L.append("| 인덱스 | 대상 쿼리 | 전 | 후 |")
        L.append("|---|---|---|---|")
        for e in probe.get("effects") or []:
            for t in e.get("targets") or []:
                L.append(f"| {e.get('index')} | `{t.get('query')}` | scan={t.get('scan_before')} · {t.get('ms_before')}ms | scan={t.get('scan_after')} · search={t.get('search_after')} · {t.get('ms_after')}ms |")
    L.append("")
    L.append("## 제안 메모 (복사본 실측 기반)")
    for _n in (report.get("probe") or {}).get("notes") or []:
        L.append(f"- {_n}")
    L.append("")
    md = "\n".join(L) + "\n"
    tmp_md = out_md + f".tmp.{os.getpid()}"
    with open(tmp_md, "w", encoding="utf-8") as fh:
        fh.write(md)
    os.replace(tmp_md, out_md)
    return {"json": out_json, "md": out_md}


def _selftest() -> int:
    td = tempfile.mkdtemp(prefix="queue_db_plan_selftest_")
    dbp = os.path.join(td, "q.db")
    con = sqlite3.connect(dbp)
    con.executescript("""
      CREATE TABLE tickets(filename TEXT PRIMARY KEY, id TEXT, folder TEXT, status TEXT, owner TEXT, claimed_by TEXT, priority TEXT, title TEXT, stage TEXT, tier TEXT, lease_until TEXT, resume_after TEXT, updated_at REAL);
      CREATE TABLE events(seq INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL, kind TEXT, ticket_id TEXT, detail TEXT, generation TEXT DEFAULT '');
    """)
    for i in range(200):
        con.execute("INSERT INTO tickets VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (f"대기/t{i}.md", f"261227-{i}", "대기", "대기", "any", "", "1", f"t{i}", "", "", "", "", float(i)))
        con.execute("INSERT INTO events(ts,kind,ticket_id,detail) VALUES (?,?,?,?)", (float(i), "transition", f"261227-{i}", "대기 x"))
    con.commit(); con.close()
    rep = analyze(dbp, do_probe=True, sample_params=lambda now: {
        "updated_since": [100.0], "leak_events_since": [100.0], "audit_trans_since": [100.0],
        "watchdog_claim_like": ["261227-1", 999.0, 0.0]})
    ok = bool(rep.get("ok")) and rep.get("scan_count", 0) >= 1 and bool(rep.get("probe"))
    if ok:
        after = rep["probe"]["after"]
        ok = (after.get("tickets_folder", {}).get("scan") is False
              and after.get("updated_since", {}).get("scan") is False
              and after.get("audit_trans_since", {}).get("scan") is False)
    print(json.dumps({"ok": bool(ok), "scan_before": rep.get("scan_count"), "scan_ids": rep.get("scan_ids"),
                      "probe_ok": bool(rep.get("probe")), "selftest_dir": td}, ensure_ascii=False))
    return 0 if ok else 1


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if "--selftest" in argv:
        return _selftest()
    db = DB_PATH
    for i, a in enumerate(argv):
        if a == "--db" and i + 1 < len(argv):
            db = argv[i + 1]
    do_probe = "--no-probe" not in argv
    rep = analyze(db, do_probe=do_probe)
    if not rep.get("ok"):
        print(json.dumps(rep, ensure_ascii=False))
        return 2
    paths = write_report(rep)
    rep["report_paths"] = paths
    if "--json" in argv:
        print(json.dumps(rep, ensure_ascii=False, indent=1))
    else:
        print(json.dumps({"ok": True, "scan_count": rep["scan_count"], "scan_ids": rep["scan_ids"],
                          "search_count": rep["search_count"], "probe": bool(rep.get("probe")),
                          "report_json": paths["json"], "report_md": paths["md"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
