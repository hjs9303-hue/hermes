#!/usr/bin/env python3
"""Meilisearch(:7700) 증분/전체 색인 동기화 (261216-224 확대·고속화).

대상 인덱스:
  - tickets: 백로그_큐 대기/보류/진행중/완료 하위 모든 .md (완료 1,000+건 포함)
  - nas_docs: 운전직 공부자료·산출물 공부자료·투자자료 .md
  - investigation: 조사지도(.hermes/governance/investigation) .md
파일 탐색은 fd 우선(미설치 시 os.walk 가지치기 폴백) + 앞 2KB 부분 읽기로 NAS I/O 최소화.
"""
from concurrent.futures import ThreadPoolExecutor
import json
import os
import pathlib
import re
import shutil
import subprocess
import urllib.request
from hermes_secrets import read as _hs_read  # 비밀 단일 입구

MEILI_URL = "http://127.0.0.1:7700"
HDR = {
    "Content-Type": "application/json",
    "Authorization": "Bearer " + _hs_read("shared_a7a71514"),
}
SKIP_PARTS = {"backups", "_티켓백업", "아카이브", "원본보관", "99_아카이브", "공부_PDF", "도해그림"}
FD_BIN = shutil.which("fd") or shutil.which("fdfind") or (
    "/home/fred9303/.local/bin/fd" if os.path.exists("/home/fred9303/.local/bin/fd") else None
)


def _find_md(root: pathlib.Path, max_depth: int = 3) -> list[pathlib.Path]:
    if not root.exists():
        return []
    if FD_BIN:
        cmd = [FD_BIN, "-t", "f", "-e", "md", "-d", str(max_depth)]
        for sk in SKIP_PARTS:
            cmd += ["-E", sk]
        cmd += ["-E", "*.bak*", ".", str(root)]
        try:
            r = subprocess.run(cmd, capture_output=True, text=True, timeout=15, check=False)
            if r.returncode == 0:
                return [pathlib.Path(line) for line in sorted(r.stdout.splitlines()) if line.strip()]
        except Exception:
            pass
    out = []
    base_depth = len(root.parts)
    for cur, dirs, files in os.walk(root):
        cp = pathlib.Path(cur)
        if len(cp.parts) - base_depth >= max_depth:
            dirs[:] = []
        else:
            dirs[:] = [d for d in dirs if d not in SKIP_PARTS]
        for fn in sorted(files):
            if fn.endswith(".md") and ".bak" not in fn:
                out.append(cp / fn)
    return out


def _read_head(p: pathlib.Path, max_chars: int = 2048) -> str:
    with open(p, "r", encoding="utf-8", errors="ignore") as fh:
        return fh.read(max_chars)


def _post_chunks(index_name: str, docs: list, chunk_size: int = 300) -> int:
    if not docs:
        return 0
    url = f"{MEILI_URL}/indexes/{index_name}/documents?primaryKey=key"
    sent = 0
    for i in range(0, len(docs), chunk_size):
        batch = docs[i : i + chunk_size]
        req = urllib.request.Request(
            url,
            data=json.dumps(batch, ensure_ascii=False).encode("utf-8"),
            headers=HDR,
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=20) as r:
            r.read()
        sent += len(batch)
    return sent


def _safe_key(prefix: str, stem: str, idx: int) -> str:
    clean = re.sub(r"[^A-Za-z0-9_-]", "_", stem)[:70]
    return f"{prefix}_{clean}_{idx}"


def sync_tickets() -> int:
    base = pathlib.Path("/home/fred9303/.hermes/local_queue/백로그_큐")
    items = []
    for folder in ("대기", "보류", "진행중", "완료"):
        for f in _find_md(base / folder, max_depth=3):
            items.append((folder, f))

    def _load(pair):
        folder, f = pair
        try:
            txt = _read_head(f, 1500)
        except Exception:
            return None
        m_t = re.search(r'(?m)^title:\s*"?([^"\n]+)"?', txt)
        m_id = re.search(r'(?m)^id:\s*"?([^"\s]+)"?', txt)
        return (
            f.stem,
            m_id.group(1) if m_id else f.stem[:16],
            folder,
            str(f.relative_to(base)),
            m_t.group(1) if m_t else f.stem,
            txt[:500],
        )

    docs = []
    with ThreadPoolExecutor(max_workers=12) as pool:
        for row in pool.map(_load, items):
            if not row:
                continue
            stem, tid, folder, rel, title, snip = row
            docs.append(
                {
                    "key": _safe_key("tk", stem, len(docs)),
                    "id": tid,
                    "folder": folder,
                    "path": rel,
                    "title": title,
                    "snippet": snip,
                }
            )
    return _post_chunks("tickets", docs)


def sync_nas_docs() -> int:
    nas_root = pathlib.Path("/mnt/nas_10tb/hermes")
    scan_dirs = [
        ("운전직", nas_root / "01_부산교통공사_운전직"),
        ("공부자료", nas_root / "04_에이전트_협업" / "02_산출물_공부자료"),
        ("투자", nas_root / "02_투자_자산"),
    ]
    nas_docs = []
    seen = set()
    for area, root in scan_dirs:
        for f in _find_md(root, max_depth=3):
            if len(nas_docs) >= 1000:
                break
            sf = str(f)
            if sf in seen:
                continue
            seen.add(sf)
            try:
                txt = _read_head(f, 1200)
                nas_docs.append(
                    {
                        "key": _safe_key("nas", f.stem, len(nas_docs)),
                        "area": area,
                        "title": f.stem,
                        "path": str(f.relative_to(nas_root)),
                        "snippet": txt[:600],
                    }
                )
            except Exception:
                pass
    return _post_chunks("nas_docs", nas_docs)


def sync_investigation() -> int:
    inv_roots = [
        ("조사지도", pathlib.Path("/home/fred9303/.hermes/governance/investigation"), False),
        ("공유조사지도", pathlib.Path("/mnt/nas_10tb/hermes/04_에이전트_협업/공유/조사지도"), True),
    ]
    inv_docs = []
    for area, inv_root, skip_index in inv_roots:
        for f in _find_md(inv_root, max_depth=3):
            if skip_index and f.name == "INDEX.md":
                continue
            try:
                txt = _read_head(f, 1200)
                m_h = re.search(r"(?m)^#\s+(.+)$", txt)
                inv_docs.append(
                    {
                        "key": _safe_key("inv", f.stem, len(inv_docs)),
                        "area": area,
                        "title": m_h.group(1).strip() if m_h else f.stem,
                        "path": str(f.relative_to(inv_root)),
                        "snippet": txt[:600],
                    }
                )
            except Exception:
                pass
    return _post_chunks("investigation", inv_docs)


def main() -> None:
    i_cnt = sync_investigation()
    n_cnt = sync_nas_docs()
    t_cnt = sync_tickets()
    c_cnt = 0
    try:
        from topic_cards_sync import sync_topic_cards
        c_cnt = sync_topic_cards()
    except Exception:
        c_cnt = 0
    print(f"MEILI_SYNCED tickets={t_cnt} nas_docs={n_cnt} investigation={i_cnt} topic_cards={c_cnt}")


if __name__ == "__main__":
    import sys as _nas_sys
    if "/home/fred9303/.hermes/scripts" not in _nas_sys.path:
        _nas_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import ensure_nas_mounted as _ensure_nas_mounted
    _ensure_nas_mounted("/mnt/nas_10tb")
    main()
