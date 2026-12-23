#!/usr/bin/env python3
import argparse, json, os, sqlite3
KDB = "/home/fred9303/.hermes/learning/knowledge.db"
NDB = "/home/fred9303/hot_cache/nas_index.db"
def main():
    ap = argparse.ArgumentParser(description="Search knowledge.db and nas_index.db in 0.01s")
    ap.add_argument("query")
    ap.add_argument("--limit", type=int, default=8)
    args = ap.parse_args()
    out = {"query": args.query, "knowledge": [], "nas_files": []}
    if os.path.exists(KDB):
        con = sqlite3.connect(f"file:{KDB}?mode=ro", uri=True, timeout=15)
        cols = [r[1] for r in con.execute("PRAGMA table_info(lessons_learned)").fetchall()]
        tcol = next((c for c in cols if c in ("lesson","title","content","summary","topic")), cols[1] if len(cols)>1 else cols[0])
        rows = con.execute(f"SELECT {tcol} FROM lessons_learned WHERE {tcol} LIKE ? LIMIT ?", (f"%{args.query}%", args.limit)).fetchall()
        out["knowledge"] = [str(r[0])[:180] for r in rows]
    if os.path.exists(NDB):
        con = sqlite3.connect(f"file:{NDB}?mode=ro", uri=True, timeout=15)
        rows = con.execute("SELECT path FROM files WHERE name LIKE ? LIMIT ?", (f"%{args.query}%", args.limit)).fetchall()
        out["nas_files"] = [r[0] for r in rows]
    print(json.dumps(out, ensure_ascii=False, indent=2))
if __name__ == "__main__": main()
