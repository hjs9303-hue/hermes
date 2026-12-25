#!/usr/bin/env python3
"""Lightweight read-only queue.db query helper (replaces dead_nas_glob_board)."""
import os
import pathlib
import sqlite3
import sys

def _default_db() -> pathlib.Path:
    env_db = os.environ.get("QUEUE_DB_PATH")
    if env_db:
        return pathlib.Path(env_db)
    home = pathlib.Path.home()
    if (home / ".hermes/local_queue").exists() and (home / ".hermes/state/queue.db").exists():
        return home / ".hermes/state/queue.db"
    fb = pathlib.Path("/home/fred9303/.hermes/state/queue.db")
    return fb if fb.exists() else home / ".hermes/state/queue.db"


def _default_root() -> pathlib.Path:
    home = pathlib.Path.home()
    p = home / ".hermes/local_queue/백로그_큐"
    if p.exists():
        return p
    return pathlib.Path("/home/fred9303/.hermes/local_queue/백로그_큐")


def counts_all(db_path: pathlib.Path | None = None) -> dict[str, int]:
    db = db_path or _default_db()
    if not db.exists() or db.stat().st_size == 0:
        return {}
    try:
        con = sqlite3.connect(f"file:{db}?mode=ro", uri=True, timeout=5)
        try:
            return {str(s): int(n) for s, n in con.execute("SELECT status, count(*) FROM tickets GROUP BY status")}
        finally:
            con.close()
    except Exception as e:
        print(f"[qdb_query] counts_all warn: {e}", file=sys.stderr)
        return {}


def count_status(status: str, root: pathlib.Path | None = None, db_path: pathlib.Path | None = None) -> int:
    c = counts_all(db_path)
    if c:
        return int(c.get(status, 0))
    r = pathlib.Path(root) if root else _default_root()
    sub = r / status
    if not sub.is_dir():
        return 0
    if status == "진행중":
        total = 0
        with os.scandir(sub) as it:
            for entry in it:
                if entry.is_file() and entry.name.endswith(".md") and ".bak" not in entry.name:
                    total += 1
                elif entry.is_dir() and not entry.name.startswith("."):
                    with os.scandir(entry.path) as sub_it:
                        total += sum(1 for f in sub_it if f.is_file() and f.name.endswith(".md") and ".bak" not in f.name)
        return total
    with os.scandir(sub) as it:
        return sum(1 for f in it if f.is_file() and f.name.endswith(".md") and ".bak" not in f.name and not f.name.startswith("."))


def list_paths(root: pathlib.Path | str | None = None, status: str = "대기", db_path: pathlib.Path | None = None) -> list[pathlib.Path]:
    r = pathlib.Path(root) if root else _default_root()
    db = db_path or _default_db()
    if db.exists() and db.stat().st_size > 0:
        try:
            con = sqlite3.connect(f"file:{db}?mode=ro", uri=True, timeout=5)
            try:
                rows = [r[0] for r in con.execute("SELECT filename FROM tickets WHERE status=? ORDER BY filename", (status,))]
            finally:
                con.close()
            out = []
            for rel in rows:
                p = r / rel
                if ".bak" not in p.name and not p.name.startswith(".") and p.is_file():
                    out.append(p)
            return out
        except Exception as e:
            print(f"[qdb_query] list_paths warn ({status}): {e}", file=sys.stderr)
    sub = r / status
    if not sub.is_dir():
        return []
    out = []
    if status == "진행중":
        for dirpath, _, filenames in os.walk(sub):
            for fn in sorted(filenames):
                if fn.endswith(".md") and ".bak" not in fn and not fn.startswith("."):
                    out.append(pathlib.Path(dirpath) / fn)
        return sorted(out)
    with os.scandir(sub) as it:
        for entry in it:
            if entry.is_file() and entry.name.endswith(".md") and ".bak" not in entry.name and not entry.name.startswith("."):
                out.append(pathlib.Path(entry.path))
    return sorted(out)
