#!/usr/bin/env python3
"""ticket_state_sync.py — Mirror backlog queue into SQLite WAL (+ zero-token ghost/status heal)."""
import os, re, sqlite3, time
from pathlib import Path

Q = Path("/home/fred9303/.hermes/local_queue/백로그_큐")
DB = Path.home() / ".hermes/state/tickets_wal.db"
REAP_LOG = Path(os.environ.get("TICKET_SYNC_REAP_LOG", str(Path.home() / ".hermes/state/wal_ghost_reaped.json")))
DB.parent.mkdir(parents=True, exist_ok=True)


def parse_fm(txt):
    m = re.match(r"^---\s*\n(.*?)\n---", txt, re.S)
    d = {}
    if m:
        for ln in m.group(1).splitlines():
            if ":" in ln:
                k, v = ln.split(":", 1)
                d[k.strip()] = v.strip().strip("\"'")
    return d


def _atomic_write(p: Path, txt: str):
    tmp = p.with_suffix(".md.tmp")
    tmp.write_text(txt, encoding="utf-8")
    os.replace(tmp, p)
    __import__("queue_transition").mirror_path(p)  # 270 관문
def sync():
    con = sqlite3.connect(DB, timeout=15)
    con.execute("PRAGMA journal_mode=WAL")
    con.execute("""CREATE TABLE IF NOT EXISTS tickets(
        filename TEXT PRIMARY KEY, id TEXT, folder TEXT, status TEXT,
        owner TEXT, claimed_by TEXT, lease_until TEXT, resume_after TEXT, updated_at REAL)""")
    con.execute("DELETE FROM tickets")
    rows = []
    path_map = {}
    for sub in ("대기", "진행중", "보류", "제안함"):
        d = Q / sub
        if not d.is_dir():
            continue
        for p in d.rglob("*.md"):
            if p.name.startswith(".") or ".bak" in p.name:
                continue
            try:
                fm = parse_fm(p.read_text(encoding="utf-8", errors="replace") if os.getenv("TSYNC_FULL_FM_V1", "1") != "0" else p.read_text(encoding="utf-8", errors="replace")[:1500])
            except Exception:
                fm = {}
            try:
                mtime = p.stat().st_mtime
            except FileNotFoundError:
                # 티켓이 rglob 이후 이동/삭제됨(큐 보드가 rename) — 건너뛴다
                continue
            path_map[(sub, p.name)] = p
            rows.append((p.name, fm.get("id", p.stem), sub, fm.get("status", ""),
                         fm.get("owner", ""), fm.get("claimed_by", ""),
                         fm.get("lease_until", ""), fm.get("resume_after", ""), mtime))
    con.executemany("INSERT OR REPLACE INTO tickets VALUES(?,?,?,?,?,?,?,?,?)", rows)
    con.commit()

    ghost = con.execute("SELECT filename, id, claimed_by FROM tickets WHERE folder='대기' AND claimed_by!=''").fetchall()
    reaped = []
    for gfn, gid, gwho in ghost:
        gp = path_map.get(("대기", gfn))
        if not gp or not gp.is_file():
            continue
        gt = gp.read_text(encoding="utf-8", errors="replace")
        gt2 = re.sub(r'^claimed_by\s*:.*$', 'claimed_by: ""', gt, count=1, flags=re.M)
        gt2 = re.sub(r'^claimed_at\s*:.*$', 'claimed_at: ""', gt2, count=1, flags=re.M)
        gt2 = re.sub(r'^lease_until\s*:.*$', 'lease_until: ""', gt2, count=1, flags=re.M)
        if gt2 != gt:
            _atomic_write(gp, gt2)
            con.execute("UPDATE tickets SET claimed_by='', lease_until='' WHERE filename=?", (gfn,))
            reaped.append((gid, gwho))

    mismatch_rows = [r for r in con.execute("SELECT filename, id, folder, status FROM tickets WHERE status!='' AND status!=folder").fetchall()
                     if not (r[2] == "제안함" and r[3] in ("제안", "제안함"))]
    fixed_status = []
    for mfn, mid, mfolder, mstatus in mismatch_rows:
        if mfolder not in ("대기", "진행중", "보류"):
            continue
        mp = path_map.get((mfolder, mfn))
        if not mp or not mp.is_file():
            continue
        mt = mp.read_text(encoding="utf-8", errors="replace")
        mt2 = re.sub(r'^status\s*:.*$', f'status: "{mfolder}"', mt, count=1, flags=re.M)
        if mt2 != mt:
            _atomic_write(mp, mt2)
            con.execute("UPDATE tickets SET status=? WHERE filename=?", (mfolder, mfn))
            fixed_status.append((mid, f"{mstatus}->{mfolder}"))

    con.commit()
    counts = dict(con.execute("SELECT folder, COUNT(*) FROM tickets GROUP BY folder").fetchall())
    ghost_after = con.execute("SELECT id FROM tickets WHERE folder='대기' AND claimed_by!=''").fetchall()
    mismatch_after = [r for r in con.execute("SELECT id, folder, status FROM tickets WHERE status!='' AND status!=folder").fetchall()
                      if not (r[1] == "제안함" and r[2] in ("제안", "제안함"))]
    con.close()
    print(f"SQLITE_WAL_OK total={len(rows)} counts={counts}")
    print(f"ANOMALY ghost_in_wait={len(ghost_after)} status_mismatch={len(mismatch_after)}")
    if reaped:
        print("REAPED_GHOSTS:", reaped)
        try:
            import json as _j, datetime as _dt
            _prev = []
            if REAP_LOG.is_file():
                _prev = _j.loads(REAP_LOG.read_text(encoding="utf-8"))
                if not isinstance(_prev, list):
                    _prev = []
            _now = _dt.datetime.now().astimezone().isoformat(timespec="seconds")
            _prev.append({"at": _now, "reaped": [{"id": g, "who": w} for g, w in reaped], "count": len(reaped)})
            REAP_LOG.write_text(_j.dumps(_prev[-200:], ensure_ascii=False, indent=1), encoding="utf-8")
        except Exception as _e:
            print("REAP_LOG_ERR", _e)
    if fixed_status:
        print("FIXED_STATUS:", fixed_status)


def _pg_index_periodic():
    """ticket_pg_index.build 를 30분에 한 번만 실행 (261217-DB18)."""
    import subprocess, sys
    marker = Path.home() / ".hermes/state/ticket_pg_index_last.txt"
    try:
        last = float(marker.read_text().strip()) if marker.is_file() else 0.0
    except Exception:
        last = 0.0
    if time.time() - last < 1800:
        return
    marker.parent.mkdir(parents=True, exist_ok=True)
    marker.write_text(str(time.time()))
    try:
        r = subprocess.run([sys.executable, str(Path(__file__).with_name("ticket_pg_index.py")), "build"],
                           capture_output=True, text=True, timeout=120)
        if r.returncode == 0:
            print("PG_INDEX_OK", (r.stdout or "").strip()[:200])
        else:
            print("PG_INDEX_ERR", (r.stderr or "")[-200:])
    except Exception as e:
        print("PG_INDEX_ERR", e)


if __name__ == "__main__":
    import sys as _sys
    _args = _sys.argv[1:]
    _usage = "사용법: ticket_state_sync.py  (무인자만 큐 상태 동기화 실행)"
    if _args in (["-h"], ["--help"]):
        print(_usage); _sys.exit(0)
    if _args:
        print(_usage, file=_sys.stderr); _sys.exit(2)
    t0 = time.time()
    sync()
    print(f"ELAPSED_MS={int((time.time()-t0)*1000)}")
    _pg_index_periodic()
