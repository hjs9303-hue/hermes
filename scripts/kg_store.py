#!/usr/bin/env python3
"""0원 경량 SQLite 지식그래프(kg.db) 저장·초기적재·1-hop 조회 모듈.

티켓 261223-CORE-024:
- Neo4j 금지 · SQLite WAL 모드 단일 파일(~/.hermes/data/kg.db)
- 테이블: nodes(id, kind, title, updated_at), edges(src, rel, dst, weight, evidence)
- kg_1hop_brief(kg_path, ticket_node_id, max_chars=600) 제공 (KG_INJECT_V1=0 즉시 롤백)
"""
from __future__ import annotations

import argparse
import ast
import json
import os
import re
import sqlite3
import sys
import time
from pathlib import Path

_RAW_HOME = Path.home()
if not (_RAW_HOME / ".hermes" / "registry").is_dir():
    HOME = Path(os.environ.get("HERMES_BASE_HOME", "/home/fred9303"))
else:
    HOME = _RAW_HOME
HERMES_DIR = HOME / ".hermes"
DEFAULT_KG_PATH = HERMES_DIR / "data" / "kg.db"
QUEUE_DB_CANDIDATES = [
    HERMES_DIR / "state" / "queue.db",
    HERMES_DIR / "local_queue" / "백로그_큐" / "queue.db",
    Path("/mnt/nas_10tb/hermes/04_에이전트_협업/공유/백로그_큐/queue.db"),
]
SKILLS_DIR = HERMES_DIR / "skills"
SCRIPTS_DIR = HERMES_DIR / "scripts"
STRUCT_DIR = HERMES_DIR / "data" / "최신_작업현황_구조"
SURVEY_DIR = Path("/mnt/nas_10tb/hermes/04_에이전트_협업/공유/조사지도")
TEAMS_FILE = HERMES_DIR / "registry" / "teams.json"
QUEUE_ROOT_CANDIDATES = [
    HERMES_DIR / "local_queue" / "백로그_큐",
    Path("/mnt/nas_10tb/hermes/04_에이전트_협업/공유/백로그_큐"),
]

PROJECT_CORE_SKILLS = {
    "INVEST": ["invest-readonly-guard", "verify-before-done"],
    "STUDY": ["study-jinri-pure", "app-html-safe-patch"],
    "SHIFT": ["shift-commute-0error", "app-html-safe-patch"],
    "MUSIC": ["music-media-qa", "app-html-safe-patch"],
    "CORE": ["core-queue-ops", "archive-with-refcheck", "core-verify-gate"],
}

SCHEMA_SQL = """
PRAGMA journal_mode=WAL;
CREATE TABLE IF NOT EXISTS nodes (
  id TEXT PRIMARY KEY,
  kind TEXT NOT NULL,
  title TEXT,
  updated_at TEXT
);
CREATE TABLE IF NOT EXISTS edges (
  src TEXT NOT NULL,
  rel TEXT NOT NULL,
  dst TEXT NOT NULL,
  weight REAL DEFAULT 1.0,
  evidence TEXT,
  PRIMARY KEY (src, rel, dst)
);
CREATE INDEX IF NOT EXISTS idx_edges_src ON edges(src);
CREATE INDEX IF NOT EXISTS idx_edges_dst ON edges(dst);
"""


def _now_iso() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S+09:00")


def ensure_schema(kg_path: str | Path = DEFAULT_KG_PATH) -> sqlite3.Connection:
    """kg.db WAL 모드 및 nodes/edges 스키마를 보장하고 연결을 반환한다."""
    p = Path(os.path.expanduser(str(kg_path)))
    p.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(str(p), timeout=2.0)
    con.executescript(SCHEMA_SQL)
    con.commit()
    return con


def kg_1hop_brief(kg_path: str | Path, ticket_node_id: str, max_chars: int = 600) -> str:
    """1-hop 이웃 최대 12줄, 600자 캡 브리핑을 반환한다.

    - KG_INJECT_V1=0 이면 즉시 빈 문자열 반환(롤백).
    - kg.db 부재 또는 잠금 시 'kg_status=miss' 1줄 태그 반환.
    """
    if os.getenv("KG_INJECT_V1", "1") == "0":
        return ""
    p = Path(os.path.expanduser(str(kg_path)))
    if not p.exists():
        return "kg_status=miss"
    try:
        con = sqlite3.connect(f"file:{p}?mode=ro", uri=True, timeout=0.5)
    except sqlite3.Error:
        return "kg_status=miss"
    try:
        rows = con.execute(
            "SELECT e.rel, COALESCE(n.id, e.dst), COALESCE(n.title, '') "
            "FROM edges e LEFT JOIN nodes n ON n.id = e.dst "
            "WHERE e.src = ? ORDER BY e.weight DESC LIMIT 12",
            (ticket_node_id,),
        ).fetchall()
    except sqlite3.Error:
        return "kg_status=miss"
    finally:
        con.close()
    if not rows:
        return ""
    lines = [f"- {rel}: {nid or ''} {title}".strip() for rel, nid, title in rows]
    return ("\n".join(lines))[:max_chars]


def upsert_node(con: sqlite3.Connection, nid: str, kind: str, title: str = "", updated_at: str = "") -> None:
    con.execute(
        "INSERT INTO nodes(id, kind, title, updated_at) VALUES (?, ?, ?, ?) "
        "ON CONFLICT(id) DO UPDATE SET kind=excluded.kind, "
        "title=CASE WHEN excluded.title != '' THEN excluded.title ELSE nodes.title END, "
        "updated_at=excluded.updated_at",
        (nid, kind, (title or "")[:200], updated_at or _now_iso()),
    )


def upsert_edge(con: sqlite3.Connection, src: str, rel: str, dst: str,
                weight: float = 1.0, evidence: str = "") -> None:
    con.execute(
        "INSERT INTO edges(src, rel, dst, weight, evidence) VALUES (?, ?, ?, ?, ?) "
        "ON CONFLICT(src, rel, dst) DO UPDATE SET "
        "weight=MAX(edges.weight, excluded.weight), "
        "evidence=CASE WHEN excluded.evidence != '' THEN excluded.evidence ELSE edges.evidence END",
        (src, rel, dst, float(weight), (evidence or "")[:240]),
    )


def _load_workers(con: sqlite3.Connection, ts: str) -> int:
    if not TEAMS_FILE.exists():
        return 0
    try:
        data = json.loads(TEAMS_FILE.read_text(encoding="utf-8"))
    except Exception:
        return 0
    cnt = 0
    roles = data.get("roles") or {}
    for team_name, members in (data.get("teams") or {}).items():
        for m in members or []:
            nid = f"worker:{m}"
            title = f"{team_name} · {roles.get(m, '')}".strip(" ·")
            upsert_node(con, nid, "worker", title, ts)
            cnt += 1
    return cnt


def _load_skills(con: sqlite3.Connection, ts: str) -> int:
    if not SKILLS_DIR.is_dir():
        return 0
    cnt = 0
    for entry in sorted(SKILLS_DIR.iterdir()):
        if not entry.is_dir() or entry.name.startswith((".", "_")):
            continue
        skill_md = entry / "SKILL.md"
        title = entry.name
        if skill_md.exists():
            try:
                for ln in skill_md.read_text(encoding="utf-8", errors="ignore").splitlines()[:15]:
                    s = ln.strip().lstrip("#").strip()
                    if s and not s.startswith("---"):
                        title = s[:120]
                        break
            except OSError:
                pass
        upsert_node(con, f"skill:{entry.name}", "skill", title, ts)
        cnt += 1
    return cnt


def _load_scripts(con: sqlite3.Connection, ts: str) -> tuple[int, int]:
    if not SCRIPTS_DIR.is_dir():
        return 0, 0
    files = sorted(f for f in os.listdir(SCRIPTS_DIR) if f.endswith(".py"))
    stems = {os.path.splitext(f)[0] for f in files}
    ncnt = 0
    ecnt = 0
    for f in files:
        fpath = SCRIPTS_DIR / f
        upsert_node(con, f"file:{f}", "file", str(fpath), ts)
        ncnt += 1
        try:
            src = fpath.read_text(encoding="utf-8", errors="replace")
            tree = ast.parse(src)
        except Exception:
            continue
        stem_self = os.path.splitext(f)[0]
        seen_deps = set()
        for node in ast.walk(tree):
            mods = []
            if isinstance(node, ast.Import):
                mods = [a.name.split(".")[0] for a in node.names]
            elif isinstance(node, ast.ImportFrom) and node.module:
                mods = [node.module.split(".")[0]]
            for top in mods:
                if top in stems and top != stem_self and top not in seen_deps:
                    seen_deps.add(top)
                    upsert_edge(con, f"file:{f}", "touches", f"file:{top}.py", 1.2, "ast_import")
                    ecnt += 1
    return ncnt, ecnt


def _load_docs(con: sqlite3.Connection, ts: str) -> tuple[int, int]:
    ncnt = 0
    ecnt = 0
    for ddir, prefix in ((SURVEY_DIR, "survey"), (STRUCT_DIR, "struct")):
        if not ddir.is_dir():
            continue
        for md in sorted(ddir.glob("*.md")):
            if ".bak" in md.name or md.name.startswith("."):
                continue
            title = md.stem
            text = ""
            try:
                text = md.read_text(encoding="utf-8", errors="ignore")[:3000]
                for ln in text.splitlines()[:10]:
                    s = ln.strip().lstrip("#").strip()
                    if s and not s.startswith("---"):
                        title = s[:120]
                        break
            except OSError:
                pass
            did = f"doc:{prefix}/{md.name}"
            upsert_node(con, did, "doc", title, ts)
            ncnt += 1
            for py_ref in sorted(set(re.findall(r"\b([A-Za-z0-9_]+\.py)\b", text)))[:10]:
                upsert_edge(con, did, "cites", f"file:{py_ref}", 1.0, str(md))
                ecnt += 1
            for tid in sorted(set(re.findall(r"\b(26\d{4}-[A-Z0-9-]+)\b", text)))[:8]:
                upsert_edge(con, did, "cites", f"ticket:{tid}", 0.9, str(md))
                ecnt += 1
    return ncnt, ecnt


def _parse_frontmatter(path: Path) -> dict[str, str]:
    meta: dict[str, str] = {}
    try:
        txt = path.read_text(encoding="utf-8", errors="ignore")[:2500]
    except OSError:
        return meta
    if not txt.startswith("---"):
        return meta
    parts = txt.split("---", 2)
    if len(parts) < 3:
        return meta
    for ln in parts[1].splitlines():
        if ":" not in ln:
            continue
        k, v = ln.split(":", 1)
        meta[k.strip()] = v.strip().strip('"').strip("'")
    return meta


def _load_tickets(con: sqlite3.Connection, ts: str) -> tuple[int, int]:
    ncnt = 0
    ecnt = 0
    qdb = next((p for p in QUEUE_DB_CANDIDATES if p.exists()), None)
    seen_tids: set[str] = set()
    if qdb is not None:
        try:
            qcon = sqlite3.connect(f"file:{qdb}?mode=ro", uri=True, timeout=1.0)
            rows = qcon.execute(
                "SELECT id, folder, status, owner, claimed_by, title FROM tickets "
                "WHERE id IS NOT NULL AND id != ''"
            ).fetchall()
            qcon.close()
            for tid, folder, status, owner, claimed_by, title in rows:
                tid_s = str(tid).strip()
                if not tid_s:
                    continue
                seen_tids.add(tid_s)
                tnode = f"ticket:{tid_s}"
                upsert_node(con, tnode, "ticket", f"[{folder or status}] {title or tid_s}", ts)
                ncnt += 1
                who = (claimed_by or owner or "").strip()
                if who and who not in ("any", "미지정"):
                    upsert_edge(con, tnode, "belongs_to", f"worker:{who}", 1.5, f"queue.db:{folder}")
                    ecnt += 1
                for prefix, skills in PROJECT_CORE_SKILLS.items():
                    if f"-{prefix}-" in tid_s.upper() or tid_s.upper().startswith(prefix):
                        for sk in skills:
                            upsert_edge(con, tnode, "requires", f"skill:{sk}", 1.3, f"prefix:{prefix}")
                            ecnt += 1
        except sqlite3.Error:
            pass

    qroot = next((p for p in QUEUE_ROOT_CANDIDATES if p.is_dir()), None)
    if qroot is not None:
        for lane in ("대기", "진행중"):
            ldir = qroot / lane
            if not ldir.is_dir():
                continue
            for md in ldir.rglob("*.md"):
                if ".bak" in md.name or md.name.startswith("."):
                    continue
                meta = _parse_frontmatter(md)
                tid_s = str(meta.get("id") or "").strip()
                if not tid_s:
                    continue
                tnode = f"ticket:{tid_s}"
                if tid_s not in seen_tids:
                    upsert_node(con, tnode, "ticket", f"[{lane}] {meta.get('title') or md.stem}", ts)
                    ncnt += 1
                    seen_tids.add(tid_s)
                for fkey in ("target_file", "files"):
                    raw_f = meta.get(fkey, "")
                    for tok in re.split(r"[,;\s]+", raw_f):
                        tok = tok.strip().strip("`")
                        if tok and tok not in ("없음", "none", "None", "-") and "/" in tok or tok.endswith(".py"):
                            bname = os.path.basename(tok)
                            if bname:
                                upsert_edge(con, tnode, "touches", f"file:{bname}", 2.0, tok)
                                ecnt += 1
    return ncnt, ecnt


def sync_initial(kg_path: str | Path = DEFAULT_KG_PATH) -> dict[str, int]:
    """기존 티켓/스킬/파일/자료 노드를 kg.db 에 멱등 적재한다."""
    con = ensure_schema(kg_path)
    ts = _now_iso()
    try:
        w_n = _load_workers(con, ts)
        s_n = _load_skills(con, ts)
        f_n, f_e = _load_scripts(con, ts)
        d_n, d_e = _load_docs(con, ts)
        t_n, t_e = _load_tickets(con, ts)
        con.commit()
        total_nodes = con.execute("SELECT count(*) FROM nodes").fetchone()[0]
        total_edges = con.execute("SELECT count(*) FROM edges").fetchone()[0]
        return {
            "workers": w_n, "skills": s_n, "files": f_n, "docs": d_n, "tickets": t_n,
            "edges_upserted": f_e + d_e + t_e,
            "total_nodes": total_nodes, "total_edges": total_edges,
        }
    finally:
        con.close()


def main() -> int:
    ap = argparse.ArgumentParser(description="경량 SQLite 지식그래프(kg.db) 관리")
    ap.add_argument("cmd", nargs="?", default="stats", choices=["init", "sync", "stats", "brief"])
    ap.add_argument("--kg", default=str(DEFAULT_KG_PATH))
    ap.add_argument("--node", default="")
    ap.add_argument("--max-chars", type=int, default=600)
    args = ap.parse_args()

    if args.cmd == "init":
        con = ensure_schema(args.kg)
        mode = con.execute("PRAGMA journal_mode").fetchone()[0]
        con.close()
        print(json.dumps({"ok": True, "kg": args.kg, "journal_mode": mode}, ensure_ascii=False))
        return 0
    if args.cmd == "sync":
        res = sync_initial(args.kg)
        print(json.dumps({"ok": True, "kg": args.kg, **res}, ensure_ascii=False))
        return 0
    if args.cmd == "brief":
        print(kg_1hop_brief(args.kg, args.node, max_chars=args.max_chars))
        return 0
    con = ensure_schema(args.kg)
    nc = con.execute("SELECT kind, count(*) FROM nodes GROUP BY kind").fetchall()
    ec = con.execute("SELECT rel, count(*) FROM edges GROUP BY rel").fetchall()
    mode = con.execute("PRAGMA journal_mode").fetchone()[0]
    con.close()
    print(json.dumps({"kg": args.kg, "journal_mode": mode, "nodes": dict(nc), "edges": dict(ec)}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    import sys as _nas_sys
    if "/home/fred9303/.hermes/scripts" not in _nas_sys.path:
        _nas_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import ensure_nas_mounted as _ensure_nas_mounted
    _ensure_nas_mounted("/mnt/nas_10tb")
    sys.exit(main())
