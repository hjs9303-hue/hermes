#!/usr/bin/env python3
"""경량 툴 출력/로그 압축 검색기 (mksglu/context-mode 패턴 0토큰 흡수 + W1-CTX 증분/락/부하가드)."""
import argparse
import fcntl
import hashlib
import os
import sqlite3
import sys
from pathlib import Path

DB_PATH = Path.home() / ".hermes/state/ctx_fts5.db"
LOCK_PATH = Path("/tmp/ctx_fts5.lock")
MAX_BYTES = 2 * 1024 * 1024  # 2MB 상한


def _load1():
    try:
        import load_gate
        return float(load_gate.check(persist=False).get("load1") or 0.0)  # 261227 load_gate 정본
    except Exception:
        return 0.0


def get_conn():
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(DB_PATH), timeout=10)
    conn.execute(
        "CREATE VIRTUAL TABLE IF NOT EXISTS chunks USING fts5(source, line_no UNINDEXED, text, tokenize='unicode61')"
    )
    conn.execute(
        "CREATE TABLE IF NOT EXISTS file_meta (source TEXT PRIMARY KEY, mtime REAL, size INTEGER, sha1 TEXT)"
    )
    return conn


def _clip_large(content: str) -> str:
    raw_b = content.encode("utf-8", errors="ignore")
    if len(raw_b) <= MAX_BYTES:
        return content
    lines = content.splitlines()
    head = "\n".join(lines[:100])
    tail = "\n".join(lines[-200:])
    return f"{head}\n\n... [clipped {len(raw_b)}B > 2MB] ...\n\n{tail}"


def index_text(source: str, content: str, mtime: float = 0.0, size: int = 0):
    if os.environ.get("CTX_COMPRESS_V1", "1") == "0":
        return 0, 0
    clipped = _clip_large(content)
    sha1 = hashlib.sha1(clipped.encode("utf-8", errors="ignore")).hexdigest()
    with open(LOCK_PATH, "w") as lf:
        fcntl.flock(lf, fcntl.LOCK_EX)
        conn = get_conn()
        row = conn.execute("SELECT mtime, size, sha1 FROM file_meta WHERE source = ?", (source,)).fetchone()
        if row and row[2] == sha1 and (mtime == 0.0 or (row[0] == mtime and row[1] == size)):
            conn.close()
            return 0, 0
        conn.execute("DELETE FROM chunks WHERE source = ?", (source,))
        lines = clipped.splitlines()
        batch = []
        for i in range(0, len(lines), 12):
            chunk = "\n".join(lines[i : i + 12]).strip()
            if chunk:
                batch.append((source, i + 1, chunk))
        if batch:
            conn.executemany("INSERT INTO chunks (source, line_no, text) VALUES (?, ?, ?)", batch)
        conn.execute(
            "INSERT OR REPLACE INTO file_meta (source, mtime, size, sha1) VALUES (?, ?, ?, ?)",
            (source, mtime, size or len(clipped), sha1),
        )
        conn.commit()
        conn.close()
    return len(lines), len(batch)


def index_file(path_str: str):
    if _load1() >= 8.0:  # 261224 GATEFIX: load5 + policy load5_max
        return 0, 0
    p = Path(path_str)
    if not p.is_file():
        return 0, 0
    st = p.stat()
    content = p.read_text(encoding="utf-8", errors="ignore")
    return index_text(str(p), content, mtime=st.st_mtime, size=st.st_size)


def search_text(query: str, source: str = "", limit: int = 5, max_chars: int = 1800):
    conn = get_conn()
    terms = [t for t in query.replace('"', " ").split() if t]
    if not terms:
        return []
    fts_q = " OR ".join(f'"{t}"' for t in terms)
    if source:
        rows = conn.execute(
            "SELECT source, line_no, text FROM chunks WHERE source = ? AND chunks MATCH ? ORDER BY rank LIMIT ?",
            (source, fts_q, limit),
        ).fetchall()
    else:
        rows = conn.execute(
            "SELECT source, line_no, text FROM chunks WHERE chunks MATCH ? ORDER BY rank LIMIT ?",
            (fts_q, limit),
        ).fetchall()
    conn.close()
    out = []
    used = 0
    for src, ln, txt in rows:
        block = f"[{src}:L{ln}]\n{txt}"
        if used + len(block) > max_chars and out:
            break
        out.append(block)
        used += len(block)
    return out


# ---------- 261225-TOKEN-QUALITY-3X: rtk식 명령 출력 압축 필터 ----------
# 긴 ls/git status/pytest/JSON 로그에서 AI에 넘길 핵심 10%(실패·경고·전후 숫자)만 남긴다.
SQUEEZE_RE = __import__("re").compile(
    r"FAIL|ERROR|ERR\b|WARN|Traceback|Exception|fatal|denied|timeout|passed|failed|"
    r"\b\d+\s*(?:passed|failed|skipped|errors?|warnings?)\b|->|→|\bsummary\b|\bTOTAL\b|^\s*\{.*\}\s*$",
    __import__("re").IGNORECASE,
)


def squeeze_text(text: str, max_lines: int = 40):
    """핵심 줄만 남긴다. 반환: (압축문, 통계dict)."""
    lines = text.splitlines()
    total_chars = len(text)
    if len(lines) <= max_lines and total_chars <= 4000:
        return text, {"lines_in": len(lines), "lines_out": len(lines), "chars_in": total_chars,
                      "chars_out": total_chars, "ratio": 0.0}
    picked = []
    for i, ln in enumerate(lines):
        if SQUEEZE_RE.search(ln):
            picked.append(ln)
    # 머리 3줄 + 꼬리 3줄은 맥락용으로 보존
    head = lines[:3]
    tail = lines[-3:]
    seen = set()
    out = []
    for ln in head + picked + tail:
        if ln not in seen:
            seen.add(ln)
            out.append(ln)
    if len(out) > max_lines:
        out = out[: max_lines - 1] + ["... [squeeze: %d줄 생략]" % (len(out) - max_lines)]
    squeezed = "\n".join(out)
    chars_out = len(squeezed)
    return squeezed, {"lines_in": len(lines), "lines_out": len(out), "chars_in": total_chars,
                      "chars_out": chars_out,
                      "ratio": round(100.0 * (1 - chars_out / max(total_chars, 1)), 1)}


def squeeze_selftest():
    sample = "\n".join(["line %d: normal ok" % i for i in range(1, 200)]
                       + ["FAIL test_x", "Traceback (most recent call last)", "3 passed, 1 failed"])
    out, st = squeeze_text(sample)
    assert "FAIL test_x" in out and st["ratio"] > 40, st
    print("CTX_SQUEEZE_SELFTEST_OK ratio=%.1f%% lines %d->%d" % (st["ratio"], st["lines_in"], st["lines_out"]))


def selftest():
    sample = "\n".join(
        [f"line {i}: normal log ok" for i in range(1, 50)]
        + ["line 50: CRITICAL SSL handshake timeout on musewave", "line 51: retry 4 succeeded"]
    )
    n_lines, n_chunks = index_text("__selftest__", sample)
    n2, _ = index_text("__selftest__", sample)  # sha1 hit -> skip (0, 0)
    hits = search_text("SSL timeout", source="__selftest__")
    assert hits and "CRITICAL SSL handshake timeout" in hits[0]
    assert n2 == 0
    print(f"CTX_W1_SELFTEST_OK (first={n_lines}/{n_chunks}, dedup_skip={n2}, hits={len(hits)})")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--selftest", action="store_true")
    ap.add_argument("--index", help="source key to index from stdin or --file")
    ap.add_argument("--file", help="file path to index")
    ap.add_argument("--query", help="search query")
    ap.add_argument("--source", default="")
    ap.add_argument("--limit", type=int, default=5)
    ap.add_argument("--squeeze", action="store_true", help="stdin 출력을 핵심 10퍼센트로 압축")
    ap.add_argument("--squeeze-max", type=int, default=40)
    ap.add_argument("--squeeze-selftest", action="store_true")
    args = ap.parse_args()
    if args.squeeze_selftest:
        squeeze_selftest()
    elif args.squeeze:
        raw = sys.stdin.read()
        out, st = squeeze_text(raw, args.squeeze_max)
        print(out)
        print("CTX_SQUEEZE lines %d->%d chars %d->%d (%.1f%% 절감)" % (
            st["lines_in"], st["lines_out"], st["chars_in"], st["chars_out"], st["ratio"]), file=sys.stderr)
    elif args.selftest:
        selftest()
    elif args.index:
        if args.file:
            nl, nc = index_file(args.file)
        else:
            nl, nc = index_text(args.index, sys.stdin.read())
        print(f"INDEXED {args.index}: lines={nl} chunks={nc}")
    elif args.query:
        for b in search_text(args.query, source=args.source, limit=args.limit):
            print(b)
            print("---")
    else:
        ap.print_help()
