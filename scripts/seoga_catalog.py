#!/usr/bin/env python3
"""서가 카탈로그 (domain 하드 분리: invest / novel / comic) — 261223-LIB-4TB-NOVEL-COMIC

- SQLite WAL, 테이블 catalog(domain, path, ...), PRIMARY KEY(domain, path)
- 증분: 같은 path 의 mtime·size 가 그대로면 건너뛴다.
- 도메인 소스:
    novel <- /mnt/nas_4tb/지우/텍본
    comic <- /mnt/nas_4tb/토렌트 다운로드/만화나 소설
- /mnt/nas_10tb/인우 , flag 경로는 절대 건드리지 않는다(가드).
"""
import argparse, json, os, sqlite3, time

DEFAULT_DB = os.path.expanduser("~/.hermes/data/seoga_catalog.db")
SOURCES = {
    "novel": "/mnt/nas_4tb/지우/텍본",
    "comic": "/mnt/nas_4tb/토렌트 다운로드/만화나 소설",
}
FORBIDDEN = ("인우", "/flag", "flag/")


def guard(path: str) -> None:
    p = path.replace("\\", "/")
    if "/인우" in p or "인우/" in p or "/flag" in p.lower():
        raise SystemExit("FORBIDDEN_PATH: " + path)


def connect(db: str) -> sqlite3.Connection:
    conn = sqlite3.connect(db, timeout=30)
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA synchronous=NORMAL")
    conn.execute("""
        CREATE TABLE IF NOT EXISTS catalog (
            domain TEXT NOT NULL,
            path   TEXT NOT NULL,
            name   TEXT NOT NULL,
            ext    TEXT,
            size   INTEGER,
            mtime  REAL,
            book   TEXT,
            added_at REAL,
            PRIMARY KEY (domain, path)
        )""")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_catalog_domain ON catalog(domain)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_catalog_book ON catalog(domain, book)")
    return conn


def scan(root: str):
    for dp, dn, fn in os.walk(root):
        dn[:] = [d for d in dn if not d.startswith(".")]
        for f in fn:
            if f.startswith(".") or f.lower() in ("thumbs.db", "desktop.ini"):
                continue
            yield os.path.join(dp, f)


def ingest(conn: sqlite3.Connection, domain: str, root: str, limit: int = 0):
    guard(root)
    if not os.path.isdir(root):
        return {"domain": domain, "root": root, "error": "missing_root"}
    cur = conn.cursor()
    existing = {p: (m, s) for p, m, s in
                cur.execute("SELECT path, mtime, size FROM catalog WHERE domain=?", (domain,))}
    new = upd = same = 0
    now = time.time()
    rows = []
    for path in scan(root):
        try:
            st = os.stat(path)
        except OSError:
            continue
        rel = os.path.relpath(path, root)
        book = rel.split(os.sep)[0] if os.sep in rel else ""
        name = os.path.basename(path)
        ext = os.path.splitext(name)[1].lower().lstrip(".")
        old = existing.get(path)
        if old and old[0] == st.st_mtime and old[1] == st.st_size:
            same += 1
            continue
        rows.append((domain, path, name, ext, st.st_size, st.st_mtime, book, now))
        if old:
            upd += 1
        else:
            new += 1
        if limit and len(rows) >= limit:
            break
    cur.executemany(
        "INSERT INTO catalog(domain,path,name,ext,size,mtime,book,added_at) VALUES(?,?,?,?,?,?,?,?) "
        "ON CONFLICT(domain,path) DO UPDATE SET name=excluded.name, ext=excluded.ext, "
        "size=excluded.size, mtime=excluded.mtime, book=excluded.book, added_at=excluded.added_at", rows)
    conn.commit()
    return {"domain": domain, "root": root, "scanned": len(existing) + new, "new": new,
            "updated": upd, "unchanged": same}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default=DEFAULT_DB)
    ap.add_argument("--domain", choices=sorted(SOURCES) + ["all"], default="all")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()
    conn = connect(a.db)
    out = []
    for dom in ([a.domain] if a.domain != "all" else list(SOURCES)):
        out.append(ingest(conn, dom, SOURCES[dom]))
    summary = {"db": a.db, "journal_mode": conn.execute("PRAGMA journal_mode").fetchone()[0],
               "runs": out,
               "counts": dict(conn.execute("SELECT domain, COUNT(*) FROM catalog GROUP BY domain").fetchall())}
    print(json.dumps(summary, ensure_ascii=False))


if __name__ == "__main__":
    main()
