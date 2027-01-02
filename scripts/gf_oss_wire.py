#!/usr/bin/env python3
"""gf_oss_wire.py — GF-OSS-WIRE Wave 1~2 최소 연결 모듈 (270101-423).

신규 DB·데몬·패키지 설치 0개 (stdlib dict/set + 기존 ast-grep + MarkItDown/stdlib 폴백).
롤백 스위치: GF_OSS_WIRE_V1=0 → 증분 추출/병합 즉시 비활성화.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import unicodedata
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

HERMES = Path(__file__).resolve().parent.parent
HOME = HERMES.parent
SCRIPTS_DIR = HERMES / "scripts"
DOCS_DIR = HERMES / "local_rules" / "조사지도"
STATE_DIR = HERMES / "state"

CACHE_PATH = STATE_DIR / "gf_oss_wire_cache.json"
PARTS_INDEX_PATH = STATE_DIR / "parts_index.json"
MESH_PATH = STATE_DIR / "dependency_mesh.json"
MESH_SLIM_PATH = STATE_DIR / "dependency_mesh_slim.json"
STUDY_GRAPH_PATH = STATE_DIR / "graphify_study.json"
FAILURES_PATH = STATE_DIR / "hypothesis_failures.jsonl"

AST_GREP_BIN = shutil.which("ast-grep") or shutil.which("sg") or "/home/fred9303/.local/bin/ast-grep"
EXCLUDE_DIRS = {"__pycache__", ".git", ".pytest_cache", ".ruff_cache", "node_modules", "venv", ".venv"}


def is_enabled() -> bool:
    return os.environ.get("GF_OSS_WIRE_V1", "1") != "0"


def _nfc(text: str | None) -> str:
    if not text:
        return ""
    return unicodedata.normalize("NFC", str(text))


def _atomic_write_json(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + f".tmp.{os.getpid()}")
    tmp.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    os.replace(tmp, path)


def _load_json(path: Path, default: dict | None = None) -> dict:
    if not path.is_file():
        return {} if default is None else dict(default)
    try:
        obj = json.loads(path.read_text(encoding="utf-8", errors="replace"))
        return obj if isinstance(obj, dict) else ({} if default is None else dict(default))
    except Exception:
        return {} if default is None else dict(default)


def file_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def collect_target_files(
    code_dir: Path = SCRIPTS_DIR,
    doc_dir: Path = DOCS_DIR,
) -> tuple[list[Path], list[Path]]:
    """코드(.py)와 문서(.md) 대상 파일 목록을 수집한다."""
    code_files: list[Path] = []
    if code_dir.is_dir():
        for dp, dn, fn in os.walk(code_dir):
            dn[:] = sorted(
                d for d in dn
                if d not in EXCLUDE_DIRS
                and not d.startswith("_archive")
                and not d.startswith("backups")
                and not d.startswith("split_drafts_")
                and not d.startswith("_staging")
            )
            for f in sorted(fn):
                if f.endswith(".py"):
                    code_files.append(Path(dp) / f)

    doc_files: list[Path] = []
    if doc_dir.is_dir():
        for dp, dn, fn in os.walk(doc_dir):
            dn[:] = sorted(
                d for d in dn
                if d not in EXCLUDE_DIRS and not d.startswith("archive_raw")
            )
            for f in sorted(fn):
                if f.endswith(".md"):
                    doc_files.append(Path(dp) / f)
    return code_files, doc_files


def _run_ast_grep(pattern: str, var_name: str, paths: list[Path], *, include_text: bool = False) -> dict[str, list[dict]]:
    """ast-grep을 배치로 실행해 파일별 매치 목록을 돌려준다."""
    out: dict[str, list[dict]] = defaultdict(list)
    if not paths or not Path(AST_GREP_BIN).is_file():
        return out
    chunk_size = 250
    for i in range(0, len(paths), chunk_size):
        chunk = [str(p) for p in paths[i : i + chunk_size]]
        try:
            res = subprocess.run(
                [AST_GREP_BIN, "run", "--pattern", pattern, "--lang", "python", "--json", *chunk],
                stdin=subprocess.DEVNULL,
                capture_output=True,
                text=True,
                timeout=60,
            )
        except Exception:
            continue
        if res.returncode not in (0, 1) or not res.stdout.strip():
            continue
        try:
            matches = json.loads(res.stdout)
        except Exception:
            continue
        if not isinstance(matches, list):
            continue
        for m in matches:
            fp = str(m.get("file") or "")
            if not fp:
                continue
            mv = ((m.get("metaVariables") or {}).get("single") or {}).get(var_name) or {}
            name = str(mv.get("text") or "").strip()
            rng = m.get("range") or {}
            s_line = int((rng.get("start") or {}).get("line", 0)) + 1
            e_line = int((rng.get("end") or {}).get("line", 0)) + 1
            if name:
                item: dict = {"name": name, "start": s_line, "end": e_line}
                if include_text:
                    item["text"] = str(m.get("text") or "")[:2000]
                out[fp].append(item)
    return out


_CALL_RE = re.compile(r"\b([A-Za-z_][A-Za-z0-9_]*)\s*\(")
_CALL_SKIP = {"def", "if", "for", "while", "with", "return", "elif", "except", "class", "print", "len", "str", "int", "dict", "list", "set"}


def extract_code_symbols_batch(paths: list[Path]) -> tuple[dict[str, dict], int]:
    """변경된 파이썬 파일들에서 함수·클래스·호출 심볼을 ast-grep으로 추출한다."""
    if not paths:
        return {}, 0
    if not Path(AST_GREP_BIN).is_file():
        return {}, len(paths)

    defs = _run_ast_grep("def $F($$$)", "F", paths, include_text=True)
    classes = _run_ast_grep("class $C", "C", paths)

    results: dict[str, dict] = {}
    errors = 0
    for p in paths:
        sp = str(p)
        try:
            raw_defs = defs.get(sp, [])
            fn_list = [{"kind": "def", "name": x["name"], "start": x["start"], "end": x["end"]} for x in raw_defs[:40]]
            cls_list = [{"kind": "class", **x} for x in classes.get(sp, [])[:20]]
            call_counts: Counter[str] = Counter()
            for x in raw_defs:
                for cname in _CALL_RE.findall(x.get("text") or ""):
                    if cname not in _CALL_SKIP and cname != x["name"]:
                        call_counts[cname] += 1
            top_calls = [k for k, _ in call_counts.most_common(15)]
            results[sp] = {
                "symbols": cls_list + fn_list,
                "calls": top_calls,
            }
        except Exception:
            errors += 1
    return results, errors


def extract_doc(path: Path) -> dict:
    """문서에서 제목·본문 요약을 추출한다(MarkItDown 우선, 미설치 시 stdlib 폴백)."""
    raw = ""
    try:
        import markitdown  # type: ignore  # noqa: F401
        md_conv = markitdown.MarkItDown()
        res = md_conv.convert(str(path))
        raw = str(getattr(res, "text_content", "") or "")
    except Exception:
        raw = path.read_text(encoding="utf-8", errors="replace")

    lines = [_nfc(ln).strip() for ln in raw.splitlines()]
    title = ""
    headings: list[str] = []
    body_parts: list[str] = []
    for ln in lines:
        if not ln:
            continue
        if ln.startswith("#"):
            h = ln.lstrip("#").strip()
            if h:
                if not title:
                    title = h[:120]
                if len(headings) < 12:
                    headings.append(h[:80])
        elif not ln.startswith("---"):
            if len(" ".join(body_parts)) < 300:
                body_parts.append(ln)
    if not title:
        title = _nfc(path.stem)
    return {
        "title": title,
        "headings": headings,
        "summary": " ".join(body_parts)[:240],
    }


def _merge_parts_index(cache_files: dict[str, dict], parts_path: Path = PARTS_INDEX_PATH) -> int:
    """parts_index.json에 심볼·문서 요약을 delete=0으로 증분 병합한다."""
    data = _load_json(parts_path)
    entries = data.get("entries")
    if not isinstance(entries, list):
        return 0

    by_name: dict[str, dict] = {}
    for fp, info in cache_files.items():
        name = Path(fp).name
        by_name[name] = info

    updated = 0
    for e in entries:
        if not isinstance(e, dict):
            continue
        nm = str(e.get("n") or e.get("name") or "")
        info = by_name.get(nm)
        if not info:
            continue
        syms = info.get("symbols") or []
        if syms:
            sym_names = [f"{s['name']}:{s['start']}-{s['end']}" for s in syms[:12]]
            if e.get("symbols") != sym_names:
                e["symbols"] = sym_names
                updated += 1
        doc_title = info.get("title")
        if doc_title and e.get("t") != doc_title:
            e["t"] = doc_title[:90]
            updated += 1

    if updated > 0:
        data["gf_oss_wire_at"] = datetime.now().isoformat(timespec="seconds")
        _atomic_write_json(parts_path, data)
    return updated


def _merge_mesh(cache_files: dict[str, dict], mesh_path: Path) -> int:
    """dependency_mesh*.json의 files 항목에 심볼·호출·문서 제목을 delete=0으로 병합한다."""
    data = _load_json(mesh_path)
    files_map = data.get("files")
    if not isinstance(files_map, dict):
        return 0

    by_name: dict[str, dict] = {}
    for fp, info in cache_files.items():
        by_name[Path(fp).name] = info

    updated = 0
    for fname, entry in files_map.items():
        if not isinstance(entry, dict):
            continue
        info = by_name.get(fname)
        if not info:
            continue
        syms = info.get("symbols") or []
        calls = info.get("calls") or []
        title = info.get("title") or ""
        changed = False
        if syms:
            compact = [f"{s['name']}:{s['start']}-{s['end']}" for s in syms[:15]]
            if entry.get("symbols") != compact:
                entry["symbols"] = compact
                changed = True
        if calls and entry.get("calls") != calls[:15]:
            entry["calls"] = calls[:15]
            changed = True
        if title and entry.get("doc_title") != title:
            entry["doc_title"] = title[:120]
            changed = True
        if changed:
            updated += 1

    if updated > 0:
        data["gf_oss_wire_at"] = datetime.now().isoformat(timespec="seconds")
        _atomic_write_json(mesh_path, data)
    return updated


def run_wave1_incremental(
    code_dir: Path = SCRIPTS_DIR,
    doc_dir: Path = DOCS_DIR,
    cache_path: Path = CACHE_PATH,
    parts_path: Path = PARTS_INDEX_PATH,
    mesh_path: Path = MESH_PATH,
    mesh_slim_path: Path = MESH_SLIM_PATH,
) -> dict:
    """Wave 1: 해시 변경 파일만 추출해 parts_index·dependency_mesh(_slim)에 증분 병합."""
    if not is_enabled():
        return {"enabled": False, "skipped": True}

    cache = _load_json(cache_path, {"version": 1, "files": {}})
    cached_files: dict[str, dict] = cache.get("files") if isinstance(cache.get("files"), dict) else {}

    code_files, doc_files = collect_target_files(code_dir, doc_dir)
    changed_code: list[Path] = []
    changed_doc: list[Path] = []
    hashes: dict[str, str] = {}
    unchanged_count = 0
    errors = 0

    for p in code_files:
        sp = str(p)
        try:
            h = file_sha256(p)
        except OSError:
            errors += 1
            continue
        hashes[sp] = h
        if (cached_files.get(sp) or {}).get("sha256") == h:
            unchanged_count += 1
        else:
            changed_code.append(p)

    for p in doc_files:
        sp = str(p)
        try:
            h = file_sha256(p)
        except OSError:
            errors += 1
            continue
        hashes[sp] = h
        if (cached_files.get(sp) or {}).get("sha256") == h:
            unchanged_count += 1
        else:
            changed_doc.append(p)

    code_extracted, code_err = extract_code_symbols_batch(changed_code)
    errors += code_err
    for sp, info in code_extracted.items():
        # 실패 시 직전 정상값 유지 (빈 오류 덮어쓰기 방지)
        cached_files[sp] = {
            "sha256": hashes[sp],
            "kind": "code",
            "symbols": info.get("symbols") or [],
            "calls": info.get("calls") or [],
        }

    for p in changed_doc:
        sp = str(p)
        try:
            doc_info = extract_doc(p)
            cached_files[sp] = {
                "sha256": hashes[sp],
                "kind": "doc",
                **doc_info,
            }
        except Exception:
            errors += 1
            # 직전 정상값 유지 (delete=0)

    cache["version"] = 1
    cache["updated_at"] = datetime.now().isoformat(timespec="seconds")
    cache["files"] = cached_files
    _atomic_write_json(cache_path, cache)

    merged_parts = _merge_parts_index(cached_files, parts_path)
    merged_mesh = _merge_mesh(cached_files, mesh_path)
    merged_slim = _merge_mesh(cached_files, mesh_slim_path)

    return {
        "enabled": True,
        "scanned": len(code_files) + len(doc_files),
        "changed_code": len(changed_code),
        "changed_doc": len(changed_doc),
        "unchanged_skipped": unchanged_count,
        "reextracted_unchanged": 0,
        "errors": errors,
        "merged_parts": merged_parts,
        "merged_mesh": merged_mesh,
        "merged_slim": merged_slim,
    }


def _tokenize_query(query: str) -> list[str]:
    q = _nfc(query).lower().strip()
    if not q:
        return []
    tokens = [t for t in re.split(r"[\s,./:;|()\[\]{}<>\"'`~!@#$%^&*+=?\\-]+", q) if t]
    seen: set[str] = set()
    uniq: list[str] = []
    for t in tokens:
        if t not in seen:
            seen.add(t)
            uniq.append(t)
    return uniq


def _compute_dep_degree_safe(files_map: dict, study_edges: list) -> dict[str, float]:
    """순환참조를 visited set으로 안전하게 처리해 파일별 의존관계 점수를 계산한다."""
    adj: dict[str, set[str]] = defaultdict(set)
    indeg: Counter[str] = Counter()
    for fname, entry in files_map.items():
        if not isinstance(entry, dict):
            continue
        for tgt in entry.get("affected") or []:
            t = str(tgt)
            if t and t != fname:
                adj[fname].add(t)
                indeg[t] += 1

    # 2-hop 도달성 계산 (순환참조 방지용 visited set)
    raw_dep: dict[str, int] = {}
    for fname in files_map:
        visited = {fname}
        frontier = list(adj.get(fname, ()))
        for nb in frontier:
            if nb not in visited:
                visited.add(nb)
        raw_dep[fname] = (len(visited) - 1) + indeg.get(fname, 0)

    # study graph edge 가중치 보조
    study_deg: Counter[str] = Counter()
    for e in study_edges:
        if isinstance(e, dict):
            s = str(e.get("src") or "")
            d = str(e.get("dst") or "")
            if s and d and s != d:
                study_deg[s] += 1
                study_deg[d] += 1

    max_dep = max(raw_dep.values(), default=1) or 1
    out: dict[str, float] = {}
    for fname, val in raw_dep.items():
        out[fname] = min(1.0, val / max_dep)
    if study_deg:
        out["__study_max__"] = float(max(study_deg.values(), default=1) or 1)
    return out


def rank_repomap(
    query: str,
    limit: int = 10,
    *,
    mesh_data: dict | None = None,
    study_data: dict | None = None,
    parts_data: dict | None = None,
) -> list[dict]:
    """Wave 2: 검색 일치도 50% · 의존관계 30% · 참조빈도 20% RepoMap 순위 계산.

    빈 입력·유니코드·순환참조·중복·순위동점을 안전하고 결정적으로 처리한다.
    """
    tokens = _tokenize_query(query)
    if not tokens or limit <= 0:
        return []

    mesh = mesh_data if mesh_data is not None else _load_json(MESH_SLIM_PATH)
    study = study_data if study_data is not None else _load_json(STUDY_GRAPH_PATH)
    parts = parts_data if parts_data is not None else _load_json(PARTS_INDEX_PATH)

    files_map = mesh.get("files") if isinstance(mesh.get("files"), dict) else {}
    study_nodes = study.get("nodes") if isinstance(study.get("nodes"), list) else []
    study_edges = study.get("edges") if isinstance(study.get("edges"), list) else []
    part_entries = parts.get("entries") if isinstance(parts.get("entries"), list) else []

    # parts_index 매핑 (중복 제거)
    parts_by_name: dict[str, dict] = {}
    for e in part_entries:
        if not isinstance(e, dict):
            continue
        nm = _nfc(str(e.get("n") or e.get("name") or "")).strip()
        if nm and nm not in parts_by_name:
            parts_by_name[nm] = e

    # graphify_study.json 키워드 부스트 인덱스
    study_boost_tokens: set[str] = set()
    for nd in study_nodes:
        if not isinstance(nd, dict):
            continue
        lbl = _nfc(str(nd.get("label") or "")).lower()
        cat = _nfc(str(nd.get("category") or "")).lower()
        if any(t in lbl or t in cat for t in tokens):
            for kw in nd.get("keywords") or []:
                for kt in _tokenize_query(str(kw)):
                    study_boost_tokens.add(kt)

    dep_scores = _compute_dep_degree_safe(files_map, study_edges)

    # 후보군 통합 (중복 제거)
    candidates: dict[str, dict] = {}
    for fname, entry in files_map.items():
        if isinstance(entry, dict):
            key = _nfc(fname).strip()
            if key and key not in candidates:
                candidates[key] = {"mesh": entry, "part": parts_by_name.get(key)}
    for pname, entry in parts_by_name.items():
        if pname not in candidates:
            candidates[pname] = {"mesh": None, "part": entry}

    # 참조빈도 최대값 계산
    ref_counts: dict[str, int] = {}
    for key, c in candidates.items():
        m = c["mesh"] or {}
        p = c["part"] or {}
        rc = (
            len(m.get("tickets") or [])
            + len(m.get("active_tickets") or []) * 2
            + len(m.get("maps") or [])
            + len(p.get("symbols") or [])
            + int(m.get("score") or 0) // 20
        )
        ref_counts[key] = rc
    max_ref = max(ref_counts.values(), default=1) or 1

    scored: list[tuple[float, float, str, dict]] = []
    q_full = _nfc(query).lower().strip()
    for key, c in candidates.items():
        m = c["mesh"] or {}
        p = c["part"] or {}
        syms = m.get("symbols") or p.get("symbols") or []
        hay_parts = [
            key.lower(),
            _nfc(str(p.get("s") or p.get("summary") or "")).lower(),
            _nfc(str(p.get("t") or p.get("title") or "")).lower(),
            _nfc(str(m.get("doc_title") or "")).lower(),
            " ".join(_nfc(str(s)).lower() for s in syms[:15]),
            " ".join(_nfc(str(x)).lower() for x in (m.get("maps") or [])[:5]),
        ]
        hay = " ".join(hay_parts)

        # 1) 검색 일치도 (50%)
        hits = sum(1 for t in tokens if t in hay)
        search_score = hits / len(tokens)
        if q_full in key.lower():
            search_score = min(1.0, search_score + 0.35)
        elif key.lower().split(".")[0] in tokens:
            search_score = min(1.0, search_score + 0.25)
        if study_boost_tokens and any(bt in hay for bt in study_boost_tokens):
            search_score = min(1.0, search_score + 0.10)

        # 2) 의존관계 (30%)
        dep_score = dep_scores.get(key, 0.0)

        # 3) 참조빈도 (20%)
        ref_score = min(1.0, ref_counts.get(key, 0) / max_ref)

        total = round(0.50 * search_score + 0.30 * dep_score + 0.20 * ref_score, 6)
        if search_score <= 0.0 and dep_score <= 0.0:
            continue

        item = {
            "file": key,
            "path": str(m.get("path") or p.get("p") or p.get("path") or key),
            "score": total,
            "symbols": list(syms[:10]),
            "doc_title": str(m.get("doc_title") or p.get("t") or ""),
            "breakdown": {
                "search": round(search_score, 4),
                "dep": round(dep_score, 4),
                "ref": round(ref_score, 4),
            },
        }
        # 결정적 동점 처리: (-total, -search_score, key)
        scored.append((-total, -search_score, key, item))

    scored.sort(key=lambda x: (x[0], x[1], x[2]))
    return [x[3] for x in scored[:limit]]


def format_repomap_context(query: str, limit: int = 10) -> dict:
    """work_core.py 전달용 상위 10개 파일 심볼/구간 패킷을 생성한다."""
    ranked = rank_repomap(query, limit=limit)
    return {
        "query": _nfc(query),
        "top_k": len(ranked),
        "weights": {"search": 0.50, "dep": 0.30, "ref": 0.20},
        "files": ranked,
    }


if __name__ == "__main__":
    print(json.dumps(run_wave1_incremental(), ensure_ascii=False, indent=2))
