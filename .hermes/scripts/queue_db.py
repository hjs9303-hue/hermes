#!/usr/bin/env python3
"""queue_db.py — N100 로컬 queue.db(SQLite WAL) 정본 읽기 연결 (261219-269)

폴더(.md)가 아직 이동 동작의 정본이고, 이 DB는 조회 정본이다.
sync: 대기·진행중·보류·완료·제안함·취소 폴더를 1회 적재(전량 교체).
counts: status별 건수. list 조회(queue_board)가 이 DB를 먼저 읽는다.
"""
import argparse, json, os, re, sqlite3, sys, time
from pathlib import Path

HOME = Path.home()
DB_PATH = Path(os.environ.get("QUEUE_DB_PATH") or (HOME / ".hermes/state/queue.db"))  # 261219-270: 격리 시험용
DEFAULT_ROOT = Path("/mnt/nas_10tb/hermes/04_에이전트_협업/공유/백로그_큐")
FOLDERS = ["대기", "보류", "완료", "제안함", "취소"]

def connect(db=DB_PATH):
    conn = sqlite3.connect(db)
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA timeout=15;")
    return conn
    con = sqlite3.connect(str(db), timeout=10)
    con.execute("PRAGMA journal_mode=WAL")
    con.execute("PRAGMA synchronous=NORMAL")
    con.execute("""CREATE TABLE IF NOT EXISTS tickets(
        filename TEXT PRIMARY KEY, id TEXT, folder TEXT, status TEXT,
        owner TEXT, claimed_by TEXT, priority TEXT, title TEXT,
        stage TEXT, tier TEXT, lease_until TEXT, resume_after TEXT,
        updated_at REAL)""")
    con.execute("""CREATE TABLE IF NOT EXISTS events(
        seq INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL, kind TEXT,
        ticket_id TEXT, detail TEXT)""")
    con.execute("CREATE INDEX IF NOT EXISTS idx_tickets_status ON tickets(status)")
    con.execute("CREATE INDEX IF NOT EXISTS idx_tickets_id ON tickets(id)")
    return con

def parse_meta(p):
    meta = {}
    try:
        head = p.read_text(encoding="utf-8", errors="ignore")[:4000]
    except Exception:
        return meta
    if head.startswith("---"):
        end = head.find("\n---", 3)
        block = head[3:end] if end > 0 else head
        for line in block.splitlines():
            m = re.match(r'^([A-Za-z_][\w-]*)\s*:\s*"?([^"\n]*)"?\s*$', line)
            if m:
                meta[m.group(1)] = m.group(2).strip()
    return meta

def iter_tickets(root):
    for folder in FOLDERS:
        d = root / folder
        if d.is_dir():
            for p in sorted(d.rglob("*.md") if folder == "완료" else d.glob("*.md")):
                if ".bak" in p.name:
                    continue
                # 261220-1098: 완료/음악앱처럼 하위폴더로 옮긴 티켓도 거울에 남긴다.
                sub = p.parent.relative_to(d).as_posix()
                yield folder, folder, "" if sub == "." else sub, p
    act = root / "진행중"
    if act.is_dir():
        for sub in sorted(x for x in act.iterdir() if x.is_dir()):
            for p in sorted(sub.glob("*.md")):
                if ".bak" in p.name:
                    continue
                yield "진행중", "진행중", sub.name, p

def sync(root=DEFAULT_ROOT, db=DB_PATH):
    con = connect(db)
    rows = []
    for folder, status, holder, p in iter_tickets(Path(root)):
        m = parse_meta(p)
        try:
            mt = p.stat().st_mtime
        except Exception:
            mt = 0
        rows.append((f"{folder}/{holder+'/' if holder else ''}{p.name}",
                     m.get("id", ""), folder, status,
                     m.get("owner", ""), m.get("claimed_by", "") or (holder if folder == "진행중" else ""),
                     m.get("priority", "") or m.get("prio", ""),
                     m.get("title", ""), m.get("stage", ""), m.get("tier", ""),
                     m.get("lease_until", ""), m.get("resume_after", ""), mt))
    with con:
        con.execute("DELETE FROM tickets")
        con.executemany("INSERT OR REPLACE INTO tickets VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)", rows)
        con.execute("INSERT INTO events(ts,kind,ticket_id,detail) VALUES (?,?,?,?)",
                    (time.time(), "sync", "", f"{len(rows)}건 적재 root={root}"))
    con.close()
    return len(rows)

def mirror(rel_path, meta, folder="", holder="", db=DB_PATH):
    """261219-270: 상태 전이 1건을 queue.db tickets 에 즉시 반영한다(폴더 이동 정본과 함께).
    실패해도 예외를 올리지 않는다 — 폴더 이동이 정본이라 DB 미러 실패가 전이를 막으면 안 된다."""
    if not Path(db).exists():
        return False
    try:
        con = sqlite3.connect(str(db), timeout=5)
        try:
            with con:
                con.execute("DELETE FROM tickets WHERE filename = ?", (str(rel_path),))
                _tid = str(meta.get("id") or "").strip()
                if _tid:
                    # 261219-270: 폴더 이동 뒤 옛 경로 행이 남지 않게 같은 id 의 다른 경로 행을 지운다.
                    con.execute("DELETE FROM tickets WHERE id = ? AND filename != ?", (_tid, str(rel_path)))
                con.execute(
                    "INSERT OR REPLACE INTO tickets VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (str(rel_path), meta.get("id", ""), folder, folder,
                     meta.get("owner", ""), meta.get("claimed_by", "") or holder,
                     meta.get("priority", "") or meta.get("prio", ""),
                     meta.get("title", ""), meta.get("stage", ""), meta.get("tier", ""),
                     meta.get("lease_until", ""), meta.get("resume_after", ""),
                     time.time()))
                con.execute("INSERT INTO events(ts,kind,ticket_id,detail) VALUES (?,?,?,?)",
                            (time.time(), "transition", meta.get("id", ""),
                             f"{folder} {rel_path}"))
        finally:
            con.close()
        return True
    except Exception:
        return False


def folder_rows(root=DEFAULT_ROOT):
    """폴더 정본을 filename -> 비교용 행으로 읽는다 (261220-1098)."""
    rows = {}
    for folder, status, holder, p in iter_tickets(Path(root)):
        m = parse_meta(p)
        rel = f"{folder}/{holder + '/' if holder else ''}{p.name}"
        rows[rel] = {
            "filename": rel, "id": m.get("id", ""), "folder": folder,
            "status": status, "owner": m.get("owner", ""),
            "claimed_by": m.get("claimed_by", "") or (holder if folder == "진행중" else ""),
            "title": m.get("title", ""),
        }
    return rows

def db_rows(db=DB_PATH):
    if not Path(db).exists() or Path(db).stat().st_size == 0:
        raise FileNotFoundError(f"queue.db 없음: {db}")
    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True, timeout=5)
    con.row_factory = sqlite3.Row
    try:
        return {r["filename"]: dict(r) for r in con.execute(
            "SELECT filename,id,folder,status,owner,claimed_by,title FROM tickets")}
    finally:
        con.close()

def check(root=DEFAULT_ROOT, db=DB_PATH, limit=20):
    """폴더 정본과 queue.db 거울을 대조한다. 어긋남 목록과 건수를 돌려준다."""
    folder = folder_rows(root)
    mirror = db_rows(db)
    missing = sorted(set(folder) - set(mirror))   # 폴더에만 있음
    extra = sorted(set(mirror) - set(folder))     # 거울에만 남은 옛 행
    changed = []
    for rel in sorted(set(folder) & set(mirror)):
        diff = {k: [folder[rel].get(k, ""), mirror[rel].get(k, "")]
                for k in ("id", "folder", "status", "owner", "claimed_by", "title")
                if str(folder[rel].get(k, "")) != str(mirror[rel].get(k, ""))}
        if diff:
            changed.append({"filename": rel, "diff": diff})
    total = len(missing) + len(extra) + len(changed)
    return {
        "folder_count": len(folder), "db_count": len(mirror),
        "mismatch_count": total,
        "missing_in_db": missing[:limit], "missing_in_db_count": len(missing),
        "extra_in_db": extra[:limit], "extra_in_db_count": len(extra),
        "changed": changed[:limit], "changed_count": len(changed),
    }

def reconcile(root=DEFAULT_ROOT, db=DB_PATH):
    """어긋남이 있으면 폴더 정본으로 거울을 다시 맞추고 재대조한다."""
    before = check(root, db)
    if before["mismatch_count"]:
        sync(Path(root), Path(db))
    after = check(root, db)
    return {"before_mismatch": before["mismatch_count"], "after": after}


def counts(db=DB_PATH):
    if not Path(db).exists() or Path(db).stat().st_size == 0:
        return {}
    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True, timeout=5)
    try:
        return {s: n for s, n in con.execute(
            "SELECT status, count(*) FROM tickets GROUP BY status")}
    finally:
        con.close()

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["sync", "counts", "check"])
    ap.add_argument("--root", default=str(DEFAULT_ROOT))
    ap.add_argument("--db", default=str(DB_PATH))
    ap.add_argument("--apply", action="store_true",
                    help="check에서 어긋난 거울을 폴더 정본으로 재동기화")
    a = ap.parse_args()
    try:
        if a.cmd == "sync":
            n = sync(Path(a.root), Path(a.db))
            print(json.dumps({"synced": n, "counts": counts(Path(a.db))}, ensure_ascii=False))
            return 0
        if a.cmd == "check":
            if a.apply:
                result = reconcile(Path(a.root), Path(a.db))
                print(json.dumps(result, ensure_ascii=False))
                return 0 if result["after"]["mismatch_count"] == 0 else 1
            result = check(Path(a.root), Path(a.db))
            print(json.dumps(result, ensure_ascii=False))
            return 0 if result["mismatch_count"] == 0 else 1
        result = counts(Path(a.db))
        if not result:
            print(json.dumps({"error": f"queue.db 없음 또는 비어 있음: {a.db}"}, ensure_ascii=False))
            return 1
        print(json.dumps(result, ensure_ascii=False))
        return 0
    except Exception as exc:  # 실패를 성공으로 숨기지 않는다
        print(json.dumps({"error": f"{type(exc).__name__}: {exc}"}, ensure_ascii=False))
        return 1

if __name__ == "__main__":
    sys.exit(main())
