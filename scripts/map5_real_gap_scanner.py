#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""map5_real_gap_scanner.py — 5지도 진짜 빈칸(5기준 · 분류≠검증) 0원 자동 탐지기 v1.1.0

목적
  `state/library_catalog_v1.json`의 670개 이름표(분류 완료)와 "검증 완료"를 구분해서,
  서가별 5기준으로 아직 검증되지 않은 진짜 빈칸을 매번 1장으로 다시 계산한다.

5기준 (파일이 속한 서가의 기준으로 판정)
  1) 01 조사지도      — 조사 근거 있음 + 최신(stale 아님)
  2) 02 코드지도      — 실제 호출자 있음 + 최신 SHA 영수증 있음
  3) 03 반례지도      — 성공/실패 회귀시험 있음
  4) 04 의존지도      — 연결 확인 + 순환 아님 + 롤백(*_V1=0) 확인
  5) 05 성과지도      — 실측 시간·토큰·CPU 절감(계측치) 있음

엄격 결속 원칙 (오탐 차단)
  · 영수증은 (rel_path + 지금 sha256)이 정확히 같을 때만 인정한다.
    - 경로가 같아도 sha가 다르면 옛 영수증 → 버린다(차단 건수로 기록).
    - 베이스명만 같은 다른 폴더 파일은 절대 합산하지 않는다(모호하면 버린다).
  · 해시가 없는 참조(조사지도 링크·시험 참조·사용 점수)는 유일한 경로로만 결속한다.
  · SHA 없는 옛 회귀 스모크(regression_smoke_store)는 검증으로 인정하지 않는다(실측만 기록).

안전장치
  · 순수 stdlib · 네트워크 0 · delete 0 · 새 데몬/타이머/DB 0
  · 산출물은 `state/map5_gaps_current.md` 딱 1장 — flock + 임시파일 + os.replace 원자 덮어쓰기(누적 0)
  · 1초 롤백: 환경변수 MAP5_GAP_SCANNER_V1=0 → 아무것도 쓰지 않고 rc=0

v1.1.0 (261230 MK-12 · MAP5_GAP_MATCH_V1, 기본 1 · =0 이면 v1.0.0 매칭 그대로)
  · 03 반례지도 교차 영수증 — 모듈 현재 SHA 영수증(어느 ok run) + 그 모듈 이름을 참조하는
    시험 파일(test_*.py)의 현재 SHA 영수증(다른 run 이어도 됨)이 둘 다 있으면 회귀시험 있음.
    (v1.0.0 은 같은 run 의 target_hashes 안에서만 짝을 지었다)
  · 02 코드지도 이름 호출자 — 다른 스크립트의 문자열 상수(subprocess·타이머 목록·경로식)가
    `foo.py` / `.../foo.py` 로 이 파일을 가리키면 호출자 있음으로 인정(docstring 제외·동명이면 버림).
  · 시험 파일 탐색을 scripts/tests/ 바로 아래 → scripts/ 하위 전체(_archive·backups 제외)로 확장.
  · 파일당 AST 1회 순회로 import·top-level import·이름 참조 문자열을 한 번에 뽑고,
    내용 sha 캐시(state/map5_ast_cache_v1.json)로 안 바뀐 파일은 다시 안 읽고 안 파싱.
  · verify_needed 10건 묶음 자동 추출(md §5 · summary.verify_needed_batch).
  · `--selftest` 추가(임시 폴더 픽스처 · 실 state 무수정).
  · 03_map.diff 병합 5곳(261230 슬롯3 수동 이식 · MAP5_GAP_MERGE_V1 기본 1 · =0 이면 병합 전 매칭):
    검증 생략(skipped)·비정상 rc run 제외, 양쪽 매칭 경로에서 시험 파일 SHA 결속 확인,
    다른 실행의 시험·모듈 짝은 검증 집계가 아니라 교차 후보(cross_run_candidates)로만 기록.
    롤백: MAP5_GAP_MERGE_V1=0 또는 MAP5_SAME_RUN_V1=0 → 같은 run 안 시험만 회귀 근거로 인정.

CLI
  python3 map5_real_gap_scanner.py [--root ~/.hermes] [--dry-run] [--top 10] [--selftest]
"""
from __future__ import annotations

import argparse
import ast
import collections
import datetime as dt
import fcntl
import hashlib
import json
import os
import re
import sys
import tempfile
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

VERSION = "1.1.0"
V1_LEGACY_VERSION = "1.0.0"
ENV_FLAG = "MAP5_GAP_SCANNER_V1"
TOPLEVEL_CYCLE_FLAG = "MAP5_TOPLEVEL_CYCLE_V1"
GAP_MATCH_FLAG = "MAP5_GAP_MATCH_V1"
GAP_MERGE_FLAG = "MAP5_GAP_MERGE_V1"
AUTOFILL_AUX_FLAG = "MAP5_AUTOFILL_AUX_V1"
AUTOFILL_SCHEMA = "MAP_EVIDENCE_AUTOFILL_V1"
SCHEMA = "MAP5_REAL_GAP_CURRENT_MD_V1"
DEFAULT_ROOT = "/home/fred9303/.hermes"
DEFAULT_RESEARCH_DIR = "/mnt/nas_10tb/hermes/04_에이전트_협업/공유/조사지도"
DEFAULT_STALE_DAYS = 14.0
OUT_BASENAME = "map5_gaps_current.md"

SHELVES: "collections.OrderedDict[str, str]" = collections.OrderedDict([
    ("01_research", "01 조사지도"),
    ("02_code", "02 코드지도"),
    ("03_counterexample", "03 반례지도"),
    ("04_dependency", "04 의존지도"),
    ("05_performance", "05 성과지도"),
])
SHELF_SHORT = {
    "01_research": "조사지도",
    "02_code": "코드지도",
    "03_counterexample": "반례지도",
    "04_dependency": "의존지도",
    "05_performance": "성과지도",
}

# 어떤 경우에도 이 스캐너가 덮어쓰지 않는 정본 파일명
PROTECTED_NAMES = {
    "library_catalog_v1.json",
    "library_map_5shelves.md",
    "parts_index.json",
    "parts_usage_scores.json",
    "dependency_mesh.json",
    "dependency_mesh_slim.json",
    "queue.db",
    "research.db",
    "tickets_wal.db",
    "regression_cases.json",
    "regression_smoke_store.json",
}
FORBIDDEN_PATH_TOKENS = ("/mnt/nas_10tb/인우", "nas_10tb/인우")

# 롤백 플래그: 소스 안에 문자열로 선언/조회되는 *_V1, *_V2 … 환경변수 이름
ROLLBACK_FLAG_RE = re.compile(r"""['"]([A-Z][A-Z0-9_]*_V\d+)['"]""")
IDENT_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")

ROLE_W = {
    "canonical": 30,
    "monolith": 25,
    "satellite": 15,
    "index_card": 5,
    "test": 5,
    "legacy": 0,
}
STATUS_W = {"live": 15, "unknown": 5, "orphan": 0, "legacy": 0}

CYCLE_BONUS = 50.0


def _env_enabled() -> bool:
    return os.environ.get(ENV_FLAG, "1").strip().lower() not in ("0", "false", "off", "no", "")


def _gap_match_enabled() -> bool:
    """MAP5_GAP_MATCH_V1 (기본 ON): 1 → 1.1.0 매칭(교차 영수증·이름 호출자·시험 재귀 탐색·병렬 파싱).

    '0'/'false'/'off'/'no'/빈값 = 1초 롤백 → v1.0.0 매칭 그대로(같은 run 짝짓기 · import 호출자만 · 직렬 파싱).
    """
    return os.environ.get(GAP_MATCH_FLAG, "1").strip().lower() not in ("0", "false", "off", "no", "")


def _gap_merge_enabled() -> bool:
    """MAP5_GAP_MERGE_V1 (기본 ON): 03_map.diff 병합 5곳(검증 생략·비정상 rc run 제외, 양쪽 경로 시험 SHA 결속,
    다른 실행 시험은 교차 후보로만 집계).

    '0'/'false'/'off'/'no'/빈값 = 1초 롤백 → 병합 전 매칭(같은 run 안 시험만 회귀 근거로 인정).
    MAP5_SAME_RUN_V1=0 도 같은 롤백(기존 호환).
    """
    return os.environ.get(GAP_MERGE_FLAG, "1").strip().lower() not in ("0", "false", "off", "no", "")


def _toplevel_cycle_enabled() -> bool:
    """MAP5_TOPLEVEL_CYCLE_V1 (기본 ON): 04 순환은 모듈 로드시점(top-level) import만 판정.

    '0'/'false'/'off'/'no'/빈값 = 1초 롤백 → 기존처럼 전체 import(함수 내부 지연 import 포함) 그래프로 순환 판정.
    """
    return os.environ.get(TOPLEVEL_CYCLE_FLAG, "1").strip().lower() not in ("0", "false", "off", "no", "")


def _autofill_aux_enabled() -> bool:
    """MAP5_AUTOFILL_AUX_V1 (기본 ON): auto_asset_index.json evidence_autofill 보조 근거 읽기.

    '0'/'false'/'off'/'no'/빈값 = 1초 롤백 → 보조 근거를 읽지 않음.
    """
    return os.environ.get(AUTOFILL_AUX_FLAG, "1").strip().lower() not in ("0", "false", "off", "no", "")


def _load_json(path: Path) -> Any:
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def _is_num(x: Any) -> bool:
    return isinstance(x, (int, float)) and not isinstance(x, bool)


def _stem(rel: str) -> str:
    return os.path.splitext(os.path.basename(rel))[0]


def _basename(rel: str) -> str:
    return os.path.basename(rel)


def _is_forbidden_path(path_like: Any) -> bool:
    s = str(path_like).replace("\\", "/")
    return any(tok in s for tok in FORBIDDEN_PATH_TOKENS)


def _safe_in_root(root_res: Path, p: Path) -> bool:
    """C2-MAP5 input symlink guard: regular file inside root_res (after realpath), not forbidden."""
    if _is_forbidden_path(p):
        return False
    real = os.path.realpath(str(p))
    if _is_forbidden_path(real):
        return False
    try:
        Path(real).relative_to(root_res)
    except (ValueError, OSError):
        return False
    return os.path.isfile(real)


def _build_indexes(entries: Dict[str, Any]) -> Tuple[Dict[str, str], Set[str], Dict[str, List[str]]]:
    """유일 stem → rel, 모호 stem 집합, basename → [rel...]"""
    stem_counts: "collections.Counter[str]" = collections.Counter(_stem(r) for r in entries)
    ambiguous_stems = {s for s, c in stem_counts.items() if c > 1}
    unique_by_stem = {s: r for s, r in ((_stem(r), r) for r in entries) if s not in ambiguous_stems}
    by_basename: Dict[str, List[str]] = collections.defaultdict(list)
    for r in entries:
        by_basename[_basename(r)].append(r)
    return unique_by_stem, ambiguous_stems, by_basename


def _compute_current(root: Path, entries: Dict[str, Any]) -> Tuple[Dict[str, Optional[str]], Dict[str, Optional[float]]]:
    shas: Dict[str, Optional[str]] = {}
    mtimes: Dict[str, Optional[float]] = {}
    root_res = root.resolve()
    for rel in entries:
        p = root / rel
        if not _safe_in_root(root_res, p):
            shas[rel] = None
            mtimes[rel] = None
            continue
        try:
            st = p.stat()
            with open(p, "rb") as fh:
                shas[rel] = hashlib.sha256(fh.read()).hexdigest()
            mtimes[rel] = st.st_mtime
        except OSError:
            shas[rel] = None
            mtimes[rel] = None
    return shas, mtimes


def _collect_disk_py(root: Path) -> List[str]:
    scripts = root / "scripts"
    root_res = root.resolve()
    out: List[str] = []
    if scripts.is_dir():
        for p in sorted(scripts.glob("*.py")):
            if _safe_in_root(root_res, p):
                out.append(p.relative_to(root).as_posix())
        zr = scripts / "zr_modules"
        if zr.is_dir():
            for p in sorted(zr.glob("*.py")):
                if _safe_in_root(root_res, p):
                    out.append(p.relative_to(root).as_posix())
    return out


def _import_candidates(node: ast.AST) -> Set[str]:
    cand: Set[str] = set()
    if isinstance(node, ast.Import):
        for a in node.names:
            parts = a.name.split(".")
            if parts:
                cand.add(parts[0])
                if len(parts) > 1:
                    cand.add(parts[-1])
    elif isinstance(node, ast.ImportFrom):
        if node.module:
            parts = node.module.split(".")
            if parts:
                cand.add(parts[0])
                cand.add(parts[-1])
        for a in node.names:
            if a.name and a.name != "*":
                cand.add(a.name)
    return cand


def _toplevel_import_nodes(tree: ast.AST) -> List[ast.AST]:
    """모듈 로드시점(top-level)에 실행되는 import 노드만 — 함수·람다 본문 안 지연 import는 제외."""
    out: List[ast.AST] = []
    stack: List[ast.AST] = list(getattr(tree, "body", None) or [])
    while stack:
        node = stack.pop()
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)):
            continue
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            out.append(node)
            continue
        stack.extend(ast.iter_child_nodes(node))
    return out


def _cycle_nodes(edges: Dict[str, Set[str]], nodes: List[str]) -> Set[str]:
    """Tarjan SCC — 순환에 속한 파일(크기>1 SCC) 집합."""
    sys.setrecursionlimit(max(5000, len(nodes) * 4 + 500))
    idx: Dict[str, int] = {}
    low: Dict[str, int] = {}
    on: Set[str] = set()
    stack: List[str] = []
    counter = [0]
    out: Set[str] = set()

    def strong(v: str) -> None:
        idx[v] = low[v] = counter[0]
        counter[0] += 1
        stack.append(v)
        on.add(v)
        for w in edges.get(v, ()):  # type: ignore[union-attr]
            if w not in idx:
                strong(w)
                if low[w] < low[v]:
                    low[v] = low[w]
            elif w in on and idx[w] < low[v]:
                low[v] = idx[w]
        if low[v] == idx[v]:
            comp: List[str] = []
            while True:
                w = stack.pop()
                on.discard(w)
                comp.append(w)
                if w == v:
                    break
            if len(comp) > 1:
                out.update(comp)

    for v in nodes:
        if v not in idx:
            strong(v)
    return out


def _build_import_graph(root: Path, disk_rels: List[str], unique_by_stem: Dict[str, str]) -> Tuple[Dict[str, Set[str]], Set[str], List[str]]:
    edges: Dict[str, Set[str]] = collections.defaultdict(set)
    top_edges: Dict[str, Set[str]] = collections.defaultdict(set)
    top_only = _toplevel_cycle_enabled()
    parse_errors: List[str] = []
    root_res = root.resolve()
    for rel in disk_rels:
        if not _safe_in_root(root_res, root / rel):
            parse_errors.append(rel)
            continue
        try:
            src = (root / rel).read_text(encoding="utf-8", errors="ignore")
            tree = ast.parse(src)
        except Exception:
            parse_errors.append(rel)
            continue
        # 02 코드지도 호출자(importers)는 기존처럼 전체 import(지연 포함) 기준 그대로.
        for node in ast.walk(tree):
            if isinstance(node, (ast.Import, ast.ImportFrom)):
                for tok in _import_candidates(node):
                    tgt = unique_by_stem.get(tok)
                    if tgt and tgt != rel:
                        edges[rel].add(tgt)
        # 04 의존지도 순환은 모듈 로드시점(top-level) import만 — 함수 내부 지연 import 제외.
        if top_only:
            for node in _toplevel_import_nodes(tree):
                for tok in _import_candidates(node):
                    tgt = unique_by_stem.get(tok)
                    if tgt and tgt != rel:
                        top_edges[rel].add(tgt)
    importers: Dict[str, Set[str]] = collections.defaultdict(set)
    for caller, targets in edges.items():
        for t in targets:
            importers[t].add(caller)
    cycles = _cycle_nodes(top_edges if top_only else edges, disk_rels)
    return importers, cycles, parse_errors


# ───────────────────────── MAP5_GAP_MATCH_V1 (v1.1.0) ─────────────────────────
TEST_SKIP_DIRS = {"_archive", "backups", "__pycache__", ".git"}
_DOCSTRING_HOLDERS = (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)
AST_CACHE_NAME = "map5_ast_cache_v1.json"
AST_CACHE_VERSION = 1


def _parse_source_meta(src: str) -> Optional[Tuple[List[str], List[str], List[str]]]:
    """소스 1개를 AST 1회 순회 → (전체 import 토큰, top-level import 토큰, 파일명 참조 basename) 또는 None(파싱실패).

    · 전체 import      = ast.walk 전체(함수 내부 지연 import 포함) — 02 호출자 판정용
    · top-level import = 모듈 로드시점 import 만(함수·람다 본문 제외) — 04 순환 판정용
    · 파일명 참조      = docstring 이 아닌 문자열 상수가 `foo.py` 또는 `.../foo.py` 로 끝날 때 — 02 이름 호출자용
    """
    try:
        tree = ast.parse(src)
    except Exception:
        return None
    top_imports: Set[str] = set()
    stack: List[ast.AST] = list(getattr(tree, "body", None) or [])
    while stack:
        node = stack.pop()
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)):
            continue
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            top_imports.update(_import_candidates(node))
            continue
        stack.extend(ast.iter_child_nodes(node))
    imports: Set[str] = set()
    doc_ids: Set[int] = set()
    consts: List[Tuple[int, str]] = []
    for node in ast.walk(tree):
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            imports.update(_import_candidates(node))
        elif isinstance(node, ast.Constant) and isinstance(node.value, str):
            if ".py" in node.value and len(node.value) <= 300:
                consts.append((id(node), node.value))
        if isinstance(node, _DOCSTRING_HOLDERS):
            body = getattr(node, "body", None) or []
            if (body and isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant)
                    and isinstance(body[0].value.value, str)):
                doc_ids.add(id(body[0].value))
    refs: Set[str] = set()
    for nid, raw in consts:
        if nid in doc_ids:
            continue
        v = raw.strip()
        if not v or len(v) > 240 or "\n" in v:
            continue
        vv = v.replace("\\", "/")
        bn = vv.rsplit("/", 1)[-1]
        if bn.endswith(".py") and (vv == bn or vv.endswith("/" + bn)):
            refs.add(bn)
    return (sorted(imports), sorted(top_imports), sorted(refs))


def _load_ast_cache(cache_path: Optional[Path]) -> Dict[str, Any]:
    if cache_path is None:
        return {}
    try:
        d = json.loads(cache_path.read_text(encoding="utf-8"))
        if isinstance(d, dict) and d.get("v") == AST_CACHE_VERSION and isinstance(d.get("files"), dict):
            return d["files"]
    except Exception:
        pass
    return {}


def _save_ast_cache(cache_path: Optional[Path], files: Dict[str, Any]) -> None:
    """내용 sha → AST 메타 캐시 1장 원자 저장(재사용 가능 · 지워도 다음 스캔이 다시 만든다)."""
    if cache_path is None:
        return
    try:
        cache_path.parent.mkdir(parents=True, exist_ok=True)
        tmp = cache_path.with_name(cache_path.name + ".tmp.%d" % os.getpid())
        tmp.write_text(json.dumps({"v": AST_CACHE_VERSION, "files": files}, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, cache_path)
    except OSError:
        pass


def _build_import_graph_v1(
    root: Path,
    disk_rels: List[str],
    unique_by_stem: Dict[str, str],
    ref_targets: Set[str],
    ast_cache_path: Optional[Path] = None,
    known_sha: Optional[Dict[str, Optional[str]]] = None,
) -> Tuple[Dict[str, Set[str]], Set[str], List[str], Dict[str, Set[str]]]:
    """v1.1: 파일당 AST 1회 순회(+내용 sha 캐시)로 전체 import·top-level import·이름 참조를 한 번에.

    반환: (importers, cycle_files, parse_errors, name_refs[basename] = {참조한 파일 rel}).
    엣지·순환 규칙은 v1.0.0 `_build_import_graph` 와 동일하다(토큰 → unique_by_stem 결속, 자기참조 제외).
    ast_cache_path 를 주면 내용 sha 로 AST 메타를 memo(안 바뀐 파일은 다시 안 읽고 안 파싱).
    """
    root_res = root.resolve()
    parse_errors: List[str] = []
    old_cache = _load_ast_cache(ast_cache_path)
    new_cache: Dict[str, Any] = {}
    metas: List[Tuple[str, Dict[str, Any]]] = []
    cache_dirty = False
    for rel in disk_rels:
        p = root / rel
        if not _safe_in_root(root_res, p):
            parse_errors.append(rel)
            continue
        sha = (known_sha or {}).get(rel)
        ent = old_cache.get(sha) if sha else None
        if not (isinstance(ent, dict) and isinstance(ent.get("i"), list)
                and isinstance(ent.get("t"), list) and isinstance(ent.get("r"), list)):
            try:
                b = p.read_bytes()
            except OSError:
                parse_errors.append(rel)
                continue
            sha = hashlib.sha256(b).hexdigest()
            ent = old_cache.get(sha)
            if not (isinstance(ent, dict) and isinstance(ent.get("i"), list)
                    and isinstance(ent.get("t"), list) and isinstance(ent.get("r"), list)):
                parsed = _parse_source_meta(b.decode("utf-8", errors="ignore"))
                if parsed is None:
                    parse_errors.append(rel)
                    continue
                ent = {"i": parsed[0], "t": parsed[1], "r": parsed[2]}
                cache_dirty = True
        new_cache[sha] = ent
        metas.append((rel, ent))
    if ast_cache_path is not None and (cache_dirty or len(new_cache) != len(old_cache)):
        _save_ast_cache(ast_cache_path, new_cache)
    edges: Dict[str, Set[str]] = collections.defaultdict(set)
    top_edges: Dict[str, Set[str]] = collections.defaultdict(set)
    name_refs: Dict[str, Set[str]] = collections.defaultdict(set)
    for rel, ent in metas:
        for tok in ent["i"]:
            tgt = unique_by_stem.get(tok)
            if tgt and tgt != rel:
                edges[rel].add(tgt)
        for tok in ent["t"]:
            tgt = unique_by_stem.get(tok)
            if tgt and tgt != rel:
                top_edges[rel].add(tgt)
        for bn in ent["r"]:
            if bn in ref_targets:
                name_refs[bn].add(rel)
    importers: Dict[str, Set[str]] = collections.defaultdict(set)
    for caller, targets in edges.items():
        for t in targets:
            importers[t].add(caller)
    cycles = _cycle_nodes(top_edges if _toplevel_cycle_enabled() else edges, disk_rels)
    return importers, cycles, parse_errors, name_refs


def _scan_mesh(root: Path, mesh: Any, entries: Dict[str, Any], by_basename: Dict[str, List[str]]) -> Dict[str, Any]:
    out: Dict[str, Any] = {
        "files_by_rel": {},
        "linked": set(),
        "map_links": collections.defaultdict(set),
        "ambiguous_map_refs": 0,
        "mesh_same_name": 0,
    }
    if not isinstance(mesh, dict):
        return out
    root_str = str(root.resolve())
    for _key, rec in (mesh.get("files") or {}).items():
        if not isinstance(rec, dict):
            continue
        ap = str(rec.get("path") or "")
        if not ap:
            continue
        nap = os.path.normpath(ap)
        if not nap.startswith(root_str + os.sep):
            continue
        rel = os.path.relpath(nap, root_str).replace(os.sep, "/")
        if rel in entries:
            out["files_by_rel"][rel] = rec
            if rec.get("tickets") or rec.get("maps"):
                out["linked"].add(rel)
        else:
            if _basename(nap) in by_basename:
                out["mesh_same_name"] += 1
    for mname, mm in (mesh.get("maps") or {}).items():
        if not isinstance(mm, dict):
            continue
        for b in (mm.get("files") or []):
            rels = by_basename.get(str(b)) or []
            if len(rels) == 1:
                out["map_links"][rels[0]].add(str(mname))
            elif len(rels) > 1:
                out["ambiguous_map_refs"] += 1
    return out


def _scan_usage(usage: Any, by_basename: Dict[str, List[str]]) -> Dict[str, int]:
    out: Dict[str, int] = {}
    if not isinstance(usage, dict):
        return out
    scores = usage.get("scores")
    if not isinstance(scores, dict):
        return out
    for k, v in scores.items():
        if not isinstance(v, dict):
            continue
        name = str(k).split(":")[-1]
        rels = by_basename.get(_basename(name)) or []
        if len(rels) != 1:
            continue  # 동명 파일이면 결속하지 않는다
        try:
            uses = int(v.get("uses") or 0)
        except (TypeError, ValueError):
            uses = 0
        if uses > 0:
            out[rels[0]] = uses
    return out


def _scan_runs(
    root: Path,
    entries: Dict[str, Any],
    current_sha: Dict[str, Optional[str]],
    ambiguous_stems: Set[str],
    by_basename: Dict[str, List[str]],
    match_v1: bool = False,
) -> Dict[str, Any]:
    res: Dict[str, Any] = {
        "total": 0,
        "ok": 0,
        "bad": 0,
        "sha_bound": {},
        "stale_blocks": 0,
        "stale_examples": [],
        "same_name_blocks": 0,
        "same_name_examples": [],
        "regr_bound": {},
        "perf_bound": {},
        "cross_run": 0,
    }
    strict_run = (os.getenv("MAP5_SAME_RUN_V1", "1") != "0") and _gap_merge_enabled()
    root_str = str(root.resolve())
    runs_dir = root / "state" / "work_core_runs"
    tests_dir = root / "scripts" / "tests"

    test_tokens: Dict[str, Set[str]] = {}         # realpath -> 토큰 (v1.0.0 호홈)
    test_tokens_by_rel: Dict[str, Set[str]] = {}  # v1.1: rel -> 토큰 (scripts 하위 재귀)
    test_rel_of_rt: Dict[str, str] = {}
    test_cur_sha: Dict[str, str] = {}
    if match_v1:
        scripts_dir = root / "scripts"
        if scripts_dir.is_dir():
            root_res = root.resolve()
            for p in sorted(scripts_dir.rglob("test_*.py")):
                relp = p.relative_to(root).as_posix()
                if any(part in TEST_SKIP_DIRS for part in relp.split("/")):
                    continue
                if not _safe_in_root(root_res, p):
                    continue
                try:
                    b = p.read_bytes()
                except OSError:
                    continue
                rt = os.path.realpath(str(p))
                toks = set(IDENT_RE.findall(b.decode("utf-8", errors="ignore")))
                test_tokens[rt] = toks
                test_tokens_by_rel[relp] = toks
                test_rel_of_rt[rt] = relp
                test_cur_sha[relp] = hashlib.sha256(b).hexdigest()
    elif tests_dir.is_dir():
        for p in sorted(tests_dir.glob("test_*.py")):
            try:
                s = p.read_text(encoding="utf-8", errors="ignore")
            except OSError:
                continue
            test_tokens[os.path.realpath(str(p))] = set(IDENT_RE.findall(s))

    if not runs_dir.is_dir():
        return res

    try:
        names = sorted(n for n in os.listdir(runs_dir) if n.startswith("run_") and n.endswith(".json"))
    except OSError:
        return res

    test_cur_receipt: Dict[str, Tuple[str, Any]] = {}  # v1.1: 시험 파일 rel -> (run, ticket)
    for n in names:
        res["total"] += 1
        try:
            d = json.loads((runs_dir / n).read_text(encoding="utf-8", errors="ignore"))
        except Exception:
            res["bad"] += 1
            continue
        if not isinstance(d, dict):
            res["bad"] += 1
            continue
        verify = d.get("verify") if isinstance(d.get("verify"), dict) else {}
        rc = d.get("rc")
        ok = (verify.get("ok") is True) and isinstance(rc, int) and not isinstance(rc, bool) and rc == 0
        if not ok or (strict_run and ((verify.get("skipped") is not None and verify["skipped"] is not False)
                or ("rc" in verify and (type(verify["rc"]) is not int or verify["rc"] != 0)))):
            continue
        res["ok"] += 1
        th = verify.get("target_hashes")
        if not isinstance(th, dict):
            continue
        bound_rels: List[str] = []
        test_hits: List[str] = []
        for ap, sha in th.items():
            nap = os.path.normpath(str(ap))
            rel: Optional[str] = None
            if nap.startswith(root_str + os.sep):
                rel = os.path.relpath(nap, root_str).replace(os.sep, "/")
            elif nap in entries:
                rel = nap
            if rel is not None and rel in entries:
                cur = current_sha.get(rel)
                if cur and str(sha) == cur:
                    bound_rels.append(rel)
                    res["sha_bound"][rel] = {"run": n, "ticket": d.get("ticket"), "sha": cur}
                elif cur and str(sha) != cur:
                    res["stale_blocks"] += 1
                    if len(res["stale_examples"]) < 8 and all(x[0] != rel for x in res["stale_examples"]):
                        res["stale_examples"].append((rel, str(sha)[:8], cur[:8]))
            else:
                if _basename(nap) in by_basename:
                    res["same_name_blocks"] += 1
                    if len(res["same_name_examples"]) < 8:
                        res["same_name_examples"].append((nap, _basename(nap)))
            base = os.path.basename(nap)
            if match_v1:
                if base.startswith("test_"):
                    rt = os.path.realpath(nap)
                    trel = test_rel_of_rt.get(rt)
                    if trel is None and nap.startswith(root_str + os.sep):
                        r2 = os.path.relpath(nap, root_str).replace(os.sep, "/")
                        if r2 in test_tokens_by_rel:
                            trel = r2
                    if trel is not None and (not strict_run or test_cur_sha.get(trel) == str(sha)):
                        test_hits.append(trel)
                        if test_cur_sha.get(trel) == str(sha):
                            test_cur_receipt[trel] = (n, d.get("ticket"))
            elif base.startswith("test_") and (os.sep + "tests" + os.sep) in nap:
                rt = os.path.realpath(nap)
                if rt in test_tokens:
                    try:
                        if not strict_run or hashlib.sha256(Path(rt).read_bytes()).hexdigest() == str(sha):
                            test_hits.append(rt)
                    except OSError:
                        continue

        # 03 반례지도: SHA결속 run 이 이 파일과 "이 모듈을 참조하는 시험 파일"을 함께 묶었을 때만
        if test_hits and bound_rels:
            for rel in bound_rels:
                st = _stem(rel)
                if st in ambiguous_stems:
                    continue
                if match_v1:
                    hit_ok = any(st in test_tokens_by_rel.get(h, ()) for h in test_hits)
                else:
                    hit_ok = any(st in test_tokens[rt] for rt in test_hits)
                if hit_ok:
                    res["regr_bound"][rel] = {
                        "run": n,
                        "ticket": d.get("ticket"),
                        "tests": sorted({os.path.basename(t) for t in test_hits})[:2],
                    }

        # 05 성과지도: measured=true 인 실측 수치만 (추정·null 금지)
        pf = d.get("perf") if isinstance(d.get("perf"), dict) else {}
        meas = pf.get("measured")
        tk = pf.get("tokens") if isinstance(pf.get("tokens"), dict) else {}
        perf_measured = False
        if isinstance(meas, dict):
            if meas.get("time") is True and _is_num(pf.get("time_ms")):
                perf_measured = True
            if meas.get("cpu") is True and (_is_num(pf.get("cpu_ms")) or _is_num(pf.get("child_cpu_ms"))):
                perf_measured = True
            if meas.get("tokens") is True and _is_num(tk.get("used")):
                perf_measured = True
        elif meas is True:
            if _is_num(pf.get("time_ms")) or _is_num(pf.get("cpu_ms")) or _is_num(tk.get("used")):
                perf_measured = True
        if perf_measured and bound_rels:
            for rel in bound_rels:
                res["perf_bound"][rel] = {"run": n, "ticket": d.get("ticket")}

    # v1.1 교차 영수증: 모듈 현재 SHA 영수증(어느 run) + 모듈 이름을 참조하는 시험 파일의 현재 SHA 영수증(어느 run)
    if match_v1 and test_cur_receipt:
        stem_ok = {_stem(r) for r in entries if _stem(r) not in ambiguous_stems}
        test_refs: Dict[str, List[str]] = collections.defaultdict(list)
        for trel, toks in test_tokens_by_rel.items():
            for tok in toks:
                if tok in stem_ok:
                    test_refs[tok].append(trel)
        for rel in list(res["sha_bound"].keys()):
            if rel in res["regr_bound"]:
                continue
            st = _stem(rel)
            if st in ambiguous_stems:
                continue
            cand = sorted(t for t in test_refs.get(st, ()) if t in test_cur_receipt)
            if not cand:
                continue
            run_n, run_t = test_cur_receipt[cand[0]]
            dest = res.setdefault("cross_run_candidates", {}) if strict_run else res["regr_bound"]
            dest[rel] = {
                "run": run_n,
                "ticket": run_t,
                "tests": [os.path.basename(t) for t in cand[:2]],
                "via": "cross_run",
            }
            res["cross_run"] += 1
    return res


def _scan_research(
    root: Path,
    entries: Dict[str, Any],
    map_links: Dict[str, Set[str]],
    research_dir: Path,
    stale_days: float,
    now: float,
    file_mtime: Dict[str, Optional[float]],
) -> Dict[str, Any]:
    fresh: Dict[str, str] = {}
    stale: Set[str] = set()
    no_ev: Set[str] = set()
    mt_cache: Dict[str, Optional[float]] = {}
    dir_ok = research_dir.is_dir()
    for rel in entries:
        maps = sorted(map_links.get(rel) or [])
        if not maps:
            no_ev.add(rel)
            continue
        best: Optional[Tuple[str, float]] = None
        for m in maps:
            if m not in mt_cache:
                try:
                    mt_cache[m] = (research_dir / m).stat().st_mtime
                except OSError:
                    mt_cache[m] = None
            mm = mt_cache[m]
            if mm is None:
                continue
            fm = file_mtime.get(rel)
            age_ok = (now - mm) <= stale_days * 86400.0
            after_file = (fm is None) or (mm >= fm - 1.0)
            if age_ok and after_file:
                if best is None or mm > best[1]:
                    best = (m, mm)
        if best:
            fresh[rel] = best[0]
        else:
            stale.add(rel)
    return {"fresh": fresh, "stale": stale, "no_evidence": no_ev, "dir_ok": dir_ok}


def _scan_rollback(root: Path, entries: Dict[str, Any]) -> Dict[str, str]:
    out: Dict[str, str] = {}
    for rel in entries:
        try:
            src = (root / rel).read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        m = ROLLBACK_FLAG_RE.search(src)
        if m:
            out[rel] = m.group(1)
    return out


def _scan_autofill(
    root: Path,
    entries: Dict[str, Any],
    current_sha: Dict[str, Optional[str]],
    asset_index_path: Optional[Path] = None,
) -> Dict[str, Any]:
    """data/auto_asset_index.json의 evidence_autofill을 보조 근거로 읽는다(검증 완료 승격 금지)."""
    res: Dict[str, Any] = {
        "enabled": True,
        "found": False,
        "index_filled_total": 0,
        "in_catalog": 0,
        "not_in_catalog": 0,
        "stale_sha_blocks": 0,
        "by_rel": {},
    }
    p = asset_index_path or (root / "data" / "auto_asset_index.json")
    if _is_forbidden_path(p) or (asset_index_path is None and not _safe_in_root(root.resolve(), p)):
        return res
    if not p.is_file():
        return res
    try:
        data = _load_json(p)
    except Exception:
        return res
    if not isinstance(data, dict):
        return res
    res["found"] = True
    af_sum = data.get("evidence_autofill") if isinstance(data.get("evidence_autofill"), dict) else {}
    if af_sum.get("status") == "disabled":
        res["enabled"] = False
        return res
    items = data.get("items")
    if not isinstance(items, list):
        return res

    for it in items:
        if not isinstance(it, dict):
            continue
        ev = it.get("evidence")
        if not isinstance(ev, dict) or ev.get("schema") != AUTOFILL_SCHEMA:
            continue
        maps = ev.get("maps")
        if not isinstance(maps, dict) or not maps:
            continue
        res["index_filled_total"] += 1
        raw_path = str(it.get("path") or "").strip().replace("\\", "/")
        if raw_path.startswith(".hermes/"):
            rel = raw_path[len(".hermes/"):]
        else:
            rel = raw_path.lstrip("./")
        if rel not in entries:
            res["not_in_catalog"] += 1
            continue
        cur = current_sha.get(rel)
        valid_maps: Dict[str, Dict[str, Any]] = {}
        for mk, rec in maps.items():
            if not isinstance(rec, dict):
                continue
            if rec.get("hash_match") is True and rec.get("sha256_prefix"):
                pref = str(rec["sha256_prefix"])
                if not cur or not cur.startswith(pref):
                    res["stale_sha_blocks"] += 1
                    continue
                valid_maps[str(mk)] = rec
            elif rec.get("path_match") is True:
                if not cur:
                    continue
                valid_maps[str(mk)] = rec
        if not valid_maps:
            continue
        res["in_catalog"] += 1
        sources = sorted({str(r.get("source") or "autofill") for r in valid_maps.values()})
        res["by_rel"][rel] = {
            "maps": valid_maps,
            "sources": sources,
        }
    return res


def _action_hint(reasons: List[str]) -> str:
    """빈칸 사유 → 다음에 할 검증 행동 1줄(verify_needed 10건 묶음용)."""
    rs = reasons or []
    out: List[str] = []
    if "파일 누락" in rs:
        out.append("파일 실재·카탈로그 경로 확인")
    if "순환" in rs:
        out.append("top-level import 순환 해소")
    if "호출자 불명" in rs:
        out.append("호출자 연결(import 또는 subprocess·타이머 등록)")
    if "최신 SHA 영수증 없음" in rs:
        out.append("재검증 run 1회로 현재 SHA 영수증")
    if "회귀시험 없음" in rs:
        out.append("scripts/tests/test_*.py 회귀시험 작성 후 verify")
    if "연결 미확인" in rs:
        out.append("dependency_mesh 같은 절대경로 연결")
    if "롤백 미확인" in rs:
        out.append("소스에 *_V1=0 롤백 플래그 추가")
    if "성과 미계측" in rs:
        out.append("measured=true 실측 시간·CPU·토큰 기록")
    if "근거 없음" in rs or "오래됨(stale)" in rs:
        out.append("조사지도 최신 근거 연결·갱신")
    if "서가 미분류" in rs:
        out.append("library_catalog map_shelf 분류")
    return " · ".join(out) or "원인 확인"


def _judge(
    entries: Dict[str, Any],
    current_sha: Dict[str, Optional[str]],
    importers: Dict[str, Set[str]],
    cycle_files: Set[str],
    usage: Dict[str, int],
    mesh: Dict[str, Any],
    research: Dict[str, Any],
    runs: Dict[str, Any],
    rollback: Dict[str, str],
    named_callers: Optional[Dict[str, str]] = None,
    autofill: Optional[Dict[str, Any]] = None,
) -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []
    for rel in sorted(entries):
        meta = entries[rel] if isinstance(entries[rel], dict) else {}
        shelf = str(meta.get("map_shelf") or "")
        reasons: List[str] = []
        verified = False
        if current_sha.get(rel) is None:
            reasons = ["파일 누락"]
        elif shelf == "01_research":
            if rel in research["fresh"]:
                verified = True
            elif rel in research["stale"]:
                reasons = ["오래됨(stale)"]
            else:
                reasons = ["근거 없음"]
        elif shelf == "02_code":
            has_caller = ((len(importers.get(rel) or ()) > 0) or (usage.get(rel, 0) > 0)
                          or (named_callers is not None and rel in named_callers))
            has_sha = rel in runs["sha_bound"]
            if has_caller and has_sha:
                verified = True
            else:
                if not has_caller:
                    reasons.append("호출자 불명")
                if not has_sha:
                    reasons.append("최신 SHA 영수증 없음")
        elif shelf == "03_counterexample":
            if rel in runs["regr_bound"]:
                verified = True
            else:
                reasons = ["회귀시험 없음"]
        elif shelf == "04_dependency":
            linked = rel in mesh["linked"]
            cyc = rel in cycle_files
            rb_flag = rel in rollback
            if linked and not cyc and rb_flag:
                verified = True
            else:
                if cyc:
                    reasons.append("순환")
                if not linked:
                    reasons.append("연결 미확인")
                if not rb_flag:
                    reasons.append("롤백 미확인")
        elif shelf == "05_performance":
            if rel in runs["perf_bound"]:
                verified = True
            else:
                reasons = ["성과 미계측"]
        else:
            reasons = ["서가 미분류"]

        rec = mesh["files_by_rel"].get(rel) or {}
        at = rec.get("active_tickets") if isinstance(rec.get("active_tickets"), list) else []
        rd = rec.get("recent_done") if isinstance(rec.get("recent_done"), list) else []
        uses = min(int(usage.get(rel, 0) or 0), 20)
        lines = int(meta.get("lines") or 0) if str(meta.get("lines") or "0").isdigit() else 0
        role = str(meta.get("role") or "")
        status = str(meta.get("status") or "")
        score = (
            uses * 5
            + min(len(at), 10) * 4
            + min(len(rd), 5) * 2
            + ROLE_W.get(role, 0)
            + STATUS_W.get(status, 0)
            + min(lines, 2000) / 100.0
        )
        if "순환" in reasons:
            score += CYCLE_BONUS
        af_rec = ((autofill or {}).get("by_rel") or {}).get(rel)
        aux_evidence: Optional[Dict[str, Any]] = None
        basis = f"사용 {uses} · 활성 {len(at)} · {lines:,}줄 · {status}·{role}"
        if af_rec:
            aux_maps = sorted(af_rec["maps"].keys())
            aux_sources = list(af_rec["sources"])
            map_labels = ",".join(SHELF_SHORT.get(m, m) for m in aux_maps)
            aux_label = f"보조:{','.join(aux_sources)}({map_labels})"
            aux_evidence = {
                "sources": aux_sources,
                "maps": aux_maps,
                "same_shelf": shelf in af_rec["maps"],
                "label": aux_label,
            }
            if not verified:
                basis += f" · {aux_label}"
        rows.append({
            "rel": rel,
            "shelf": shelf,
            "verified": verified,
            "reasons": reasons,
            "reason_str": "·".join(reasons) if reasons else "",
            "score": round(score, 1),
            "lines": lines,
            "basis": basis,
            "aux_evidence": aux_evidence,
        })
    return rows


def _build_md(ctx: Dict[str, Any]) -> str:
    now = ctx["now"]
    ts = dt.datetime.fromtimestamp(now).strftime("%Y-%m-%d %H:%M:%S KST")
    entries = ctx["entries"]
    rows = ctx["rows"]
    shelf_stats = ctx["shelf_stats"]
    total = len(rows)
    verified_total = sum(1 for r in rows if r["verified"])
    gap_total = total - verified_total
    top = ctx["top"]
    runs = ctx["runs"]
    research = ctx["research"]
    mesh = ctx["mesh"]
    legacy = ctx.get("legacy") or {}
    disk_total = ctx.get("disk_total", total)
    drift = ctx.get("drift", 0)
    stale_days = ctx["stale_days"]
    match_v1 = bool(ctx.get("match_v1"))
    named_n = int(ctx.get("named_callers", 0) or 0)
    cross_n = int(runs.get("cross_run", 0) or 0)
    verify_needed = ctx.get("verify_needed") or []
    autofill = ctx.get("autofill")
    aux_gap_rows = [r for r in rows if not r["verified"] and r.get("aux_evidence")]

    L: List[str] = []
    L.append("# 🗺️ 5지도 진짜 빈칸 현재판 — 「분류 670 ≠ 검증 완료」")
    L.append("")
    L.append(
        f"> 스캔 {ts} · 기준 `state/library_catalog_v1.json` **{total:,}개** · 디스크 파이썬 {disk_total:,}개(카탈로그 밖 신규 {drift}) · 0원 stdlib"
    )
    _ver_line = f"> 스캐너 `scripts/map5_real_gap_scanner.py` v{VERSION} · 롤백 `MAP5_GAP_SCANNER_V1=0` · 이 문서 1장만 매번 원자 덮어쓰기(누적 0)"
    if match_v1:
        _ver_line += f" · 매칭 `MAP5_GAP_MATCH_V1=1`(롤백 =0)"
    L.append(_ver_line)
    L.append(
        "> 결속 규칙: 모든 영수증은 **(rel_path + 지금 sha256)** 이 정확히 같을 때만 인정. 옛 SHA·같은 이름 다른 폴더·베이스명 단독 참조는 버린다."
    )
    L.append("")
    L.append(f"## 0. 한눈 실측 — 진짜 검증 완료 **{verified_total}** / 빈칸 **{gap_total}** ({total})")
    L.append("")
    if autofill and autofill.get("enabled") and autofill.get("found"):
        L.append("| 지도(기준) | 전체 | 검증 완료 | 빈칸 | 보조근거(빈칸중) | 빈칸 사유 (건수) |")
        L.append("| --- | ---: | ---: | ---: | ---: | --- |")
        for shelf, label in SHELVES.items():
            st = shelf_stats.get(shelf) or {"total": 0, "verified": 0, "gap": 0, "aux_gap": 0, "reasons": collections.Counter()}
            rs = " · ".join(f"{k} {v}" for k, v in st["reasons"].most_common()) or "—"
            L.append(f"| {label} | {st['total']:,} | {st['verified']:,} | {st['gap']:,} | {st.get('aux_gap', 0):,} | {rs} |")
        L.append(
            f"| **합계** | **{total:,}** | **{verified_total:,}** | **{gap_total:,}** | **{len(aux_gap_rows):,}** | "
            "빈칸 사유는 중복 집계 · 보조근거는 검증 완료와 별도 |"
        )
    else:
        L.append("| 지도(기준) | 전체 | 검증 완료 | 빈칸 | 빈칸 사유 (건수) |")
        L.append("| --- | ---: | ---: | ---: | --- |")
        for shelf, label in SHELVES.items():
            st = shelf_stats.get(shelf) or {"total": 0, "verified": 0, "gap": 0, "reasons": collections.Counter()}
            rs = " · ".join(f"{k} {v}" for k, v in st["reasons"].most_common()) or "—"
            L.append(f"| {label} | {st['total']:,} | {st['verified']:,} | {st['gap']:,} | {rs} |")
        L.append(f"| **합계** | **{total:,}** | **{verified_total:,}** | **{gap_total:,}** | 빈칸 사유는 중복 집계(한 파일에 여러 사유 가능) |")
    L.append("")
    L.append(f"## 1. 5기준 판정 규칙 (검증 완료 = 아래를 모두 충족, 기준일 {stale_days:g}일)")
    L.append("- **01 조사지도** — `dependency_mesh.maps`가 이 파일을 **유일한 이름**으로 연결 + 지도 파일이 기준일 이내 + 파일 수정시각보다 뒤에 쓰임. 아니면 근거 없음/오래됨(stale).")
    if match_v1:
        L.append("- **02 코드지도** — AST import 호출자≥1 **또는** 사용기록>0 **또는** 다른 스크립트의 문자열 상수(`foo.py`·`.../foo.py`·subprocess·타이머 목록)가 이 파일을 가리킴≥1 **+** `verify.ok & rc=0` 영수증의 `target_hashes[rel] == 현재 sha256` 인 최신 SHA 영수증.")
        L.append("- **03 반례지도** — `verify.ok & rc=0` 영수증이 이 파일 현재 SHA와 `test_*.py`(이 모듈 이름 참조)를 **함께** 묶었거나, 이 파일의 현재 SHA 영수증과 그 이름을 참조하는 시험 파일의 현재 SHA 영수증이 **둘 다** 있을 때(`scripts/` 하위 재귀 탐색, `_archive`·`backups` 제외).")
    else:
        L.append("- **02 코드지도** — 지금 AST import 호출자≥1(또는 사용기록>0) **+** `verify.ok & rc=0` 영수증의 `target_hashes[rel] == 현재 sha256` 인 최신 SHA 영수증.")
        L.append("- **03 반례지도** — `verify.ok & rc=0` 영수증이 이 파일 현재 SHA와 **함께** `scripts/tests/test_*.py`(이 모듈 참조)를 대상에 묶었을 때만.")
    L.append("- **04 의존지도** — `dependency_mesh.files`에 같은 절대경로로 연결 + 모듈 로드시점(top-level) import 순환 아님(함수 내부 지연 import 제외 · `MAP5_TOPLEVEL_CYCLE_V1=0`이면 전체 import 기준) + 소스에 `*_V1` 롤백 환경변수 문자열 존재, 셋 다.")
    L.append("- **05 성과지도** — `verify.ok & rc=0` SHA결속 영수증에 `measured=true` 실측 시간·CPU·토큰 수치가 있을 때만. 추정·null 불인정.")
    L.append("")
    L.append(f"## 2. 빈칸 우선순위 Top {len(top)} (지금 가장 먼저 채울 것)")
    L.append("")
    L.append("| # | 파일 | 지도 | 빈칸 사유 | 점수 | 근거 |")
    L.append("| ---: | --- | --- | --- | ---: | --- |")
    for i, r in enumerate(top, 1):
        L.append(f"| {i} | `{r['rel']}` | {SHELF_SHORT.get(r['shelf'], r['shelf'])} | {r['reason_str']} | {r['score']} | {r['basis']} |")
    L.append("")
    L.append("## 3. 이번 스캔이 버린 오탐 영수증 (엄격 결속 실측)")
    L.append(
        f"- 스캔한 `work_core_runs` run **{runs['total']}건** — verify.ok·rc=0 **{runs['ok']}건**만 채택(손상 JSON {runs['bad']}건 버림)"
    )
    ex = ""
    if runs["stale_examples"]:
        ex = " — 예: " + ", ".join(f"`{r}`(영수증 {o}…→현재 {c}…)" for r, o, c in runs["stale_examples"][:3])
    L.append(f"- **옛 SHA 영수증 차단 {runs['stale_blocks']}건** — 경로는 맞지만 현재 sha256과 불일치{ex}")
    L.append(
        f"- **동명 파일 혼동 차단 {runs['same_name_blocks']}건** — 같은 베이스명 다른 경로 영수증 · 모호한 베이스명 조사지도 참조 {mesh['ambiguous_map_refs']}건 · 메시 경로불일치 {mesh['mesh_same_name']}건"
    )
    if legacy:
        L.append(
            f"- **SHA 없는 옛 회귀 스모크 {legacy.get('items', 0)}건 불인정** — `regression_smoke_store.json` last_run {legacy.get('last_run')} (해시 결속 없음)"
        )
    L.append(
        f"- 조사지도 연결(전체 파일 기준): 최신 {len(research['fresh']):,}건 · 오래됨 {len(research['stale']):,}건 · 없음 {len(research['no_evidence']):,}건 · 조사지도 폴더 {'확인' if research['dir_ok'] else '미확인(NAS 접근 불가)'}"
    )
    if match_v1:
        _merge_on = _gap_merge_enabled() and (os.getenv("MAP5_SAME_RUN_V1", "1") != "0")
        _cross_lbl = "교차 후보(검증 집계 제외)" if _merge_on else "교차 영수증(모듈 SHA 영수증 + 시험 파일 SHA 영수증)"
        L.append(
            f"- **매칭 v1.1 추가 근거** — 문자열 이름 호출자 **{named_n}건**(docstring 제외·동명 버림) · {_cross_lbl} **{cross_n}건**"
        )
    if autofill and autofill.get("enabled") and autofill.get("found"):
        L.append(
            f"- **보조근거(evidence_autofill · 검증완료와 별도)** — `auto_asset_index.json` **{autofill['index_filled_total']}건** 중 "
            f"카탈로그 내 **{autofill['in_catalog']}건**(미등록 {autofill['not_in_catalog']}건 · SHA불일치 차단 {autofill['stale_sha_blocks']}건) · "
            f"빈칸 {gap_total}건 중 **{len(aux_gap_rows)}건**에 보조근거 별도 표기(가짜 완료 0건)"
        )
    L.append("")
    L.append("## 4. 실행 · 롤백")
    L.append("```bash")
    L.append("python3 ~/.hermes/scripts/map5_real_gap_scanner.py")
    L.append("```")
    L.append("- 롤백: `MAP5_GAP_SCANNER_V1=0` → 아무것도 쓰지 않고 rc=0 · `--dry-run` 이면 파일 쓰지 않고 요약만 출력")
    if match_v1:
        L.append("- 매칭 롤백: `MAP5_GAP_MATCH_V1=0` → v1.0.0 매칭 그대로(같은 run 짝짓기 · import 호출자만 · scripts/tests/ 바로 아래 시험만)")
        L.append("- 03_map 병합 롤백: `MAP5_GAP_MERGE_V1=0`(또는 `MAP5_SAME_RUN_V1=0`) → 같은 run 시험만 회귀 근거(다른 실행 시험은 검증 미집계)")
        L.append("- 자체시험: `python3 ~/.hermes/scripts/map5_real_gap_scanner.py --selftest` (임시 폴더만 사용 · 실 state 무수정)")
        L.append("- AST 캐시: `state/map5_ast_cache_v1.json` (내용 sha 키 · 재생성 가능·지워도 됨 · `--dry-run` 은 안 씀)")
    if autofill and autofill.get("enabled"):
        L.append("- 보조근거 롤백: `MAP5_AUTOFILL_AUX_V1=0` → `auto_asset_index.json` 보조근거 미사용")
    L.append("")
    if match_v1 and verify_needed:
        L.append(f"## 5. 다음 검증 10건 묶음 (verify_needed · {len(verify_needed)}건)")
        L.append("")
        L.append("| # | 파일 | 지도 | 빈칸 사유 | 다음 검증 행동 |")
        L.append("| ---: | --- | --- | --- | --- |")
        for i, v in enumerate(verify_needed, 1):
            L.append(f"| {i} | `{v['rel']}` | {SHELF_SHORT.get(v['shelf'], v['shelf'])} | {v['reason_str']} | {v['action']} |")
        L.append("")
    if autofill and autofill.get("enabled") and aux_gap_rows:
        aux_sorted = sorted(aux_gap_rows, key=lambda x: (-x["score"], -x["lines"], x["rel"]))
        L.append(f"## 6. 빈칸 중 보조근거 확인 항목 (evidence_autofill · {len(aux_sorted)}건 · 검증완료와 별도)")
        L.append("")
        L.append("| # | 파일 | 소속 지도 | 빈칸 사유 | 보조근거 |")
        L.append("| ---: | --- | --- | --- | --- |")
        for i, r in enumerate(aux_sorted, 1):
            L.append(
                f"| {i} | `{r['rel']}` | {SHELF_SHORT.get(r['shelf'], r['shelf'])} | "
                f"{r['reason_str']} | {r['aux_evidence']['label']} |"
            )
        L.append("")
    return "\n".join(L)


def run_scan(
    root: Path,
    research_dir: Path,
    *,
    stale_days: float = DEFAULT_STALE_DAYS,
    now: Optional[float] = None,
    top_n: int = 10,
    catalog_path: Optional[Path] = None,
    mesh_path: Optional[Path] = None,
    usage_path: Optional[Path] = None,
    ast_cache_path: Optional[Path] = None,
    asset_index_path: Optional[Path] = None,
) -> Dict[str, Any]:
    now_ts = float(now) if now is not None else time.time()
    if _is_forbidden_path(root) or _is_forbidden_path(root.resolve()):
        raise ValueError("forbidden root")
    state = root / "state"
    cat_path = catalog_path or (state / "library_catalog_v1.json")
    cat = _load_json(cat_path)
    if not isinstance(cat, dict) or not isinstance(cat.get("entries"), dict) or not cat["entries"]:
        raise ValueError(f"catalog entries missing: {cat_path}")
    entries: Dict[str, Any] = cat["entries"]
    mesh = _load_json(mesh_path or (state / "dependency_mesh.json")) if (mesh_path or (state / "dependency_mesh.json")).exists() else {}
    usage = _load_json(usage_path or (state / "parts_usage_scores.json")) if (usage_path or (state / "parts_usage_scores.json")).exists() else {}

    unique_by_stem, ambiguous_stems, by_basename = _build_indexes(entries)
    current_sha, file_mtime = _compute_current(root, entries)
    disk_rels = _collect_disk_py(root)
    match_v1 = _gap_match_enabled()
    named_callers: Optional[Dict[str, str]] = None
    if match_v1:
        ref_targets = {bn for bn, rels in by_basename.items() if len(rels) == 1 and bn.endswith(".py")}
        importers, cycle_files, parse_errors, name_refs = _build_import_graph_v1(
            root, disk_rels, unique_by_stem, ref_targets,
            ast_cache_path=ast_cache_path, known_sha=current_sha)
        named_callers = {}
        for bn, referrers in name_refs.items():
            rels = by_basename.get(bn) or []
            if len(rels) != 1:
                continue
            rel = rels[0]
            others = sorted(r for r in referrers if r != rel)
            if others:
                named_callers[rel] = others[0]
    else:
        importers, cycle_files, parse_errors = _build_import_graph(root, disk_rels, unique_by_stem)
    mesh_res = _scan_mesh(root, mesh, entries, by_basename)
    usage_res = _scan_usage(usage, by_basename)
    runs_res = _scan_runs(root, entries, current_sha, ambiguous_stems, by_basename, match_v1=match_v1)
    research_res = _scan_research(root, entries, mesh_res["map_links"], research_dir, stale_days, now_ts, file_mtime)
    rollback_res = _scan_rollback(root, entries)
    autofill_res = _scan_autofill(root, entries, current_sha, asset_index_path=asset_index_path) if _autofill_aux_enabled() else None

    rows = _judge(entries, current_sha, importers, cycle_files, usage_res, mesh_res, research_res, runs_res, rollback_res,
                  named_callers=named_callers if match_v1 else None, autofill=autofill_res)

    shelf_stats: Dict[str, Dict[str, Any]] = {
        s: {"total": 0, "verified": 0, "gap": 0, "aux_gap": 0, "reasons": collections.Counter()} for s in SHELVES
    }
    for r in rows:
        st = shelf_stats.get(r["shelf"])
        if st is None:
            continue
        st["total"] += 1
        if r["verified"]:
            st["verified"] += 1
        else:
            st["gap"] += 1
            if r.get("aux_evidence"):
                st["aux_gap"] += 1
            for rs in r["reasons"]:
                st["reasons"][rs] += 1

    gap_rows = [r for r in rows if not r["verified"]]
    gap_rows.sort(key=lambda x: (-x["score"], -x["lines"], x["rel"]))
    top = gap_rows[: max(0, int(top_n))]
    verify_needed: List[Dict[str, Any]] = []
    if match_v1:
        verify_needed = [
            {"n": i, "rel": r["rel"], "shelf": r["shelf"], "reason_str": r["reason_str"],
             "action": _action_hint(r["reasons"])}
            for i, r in enumerate(gap_rows[:10], 1)
        ]

    legacy: Dict[str, Any] = {}
    lp = state / "regression_smoke_store.json"
    if lp.exists():
        try:
            ld = _load_json(lp)
            if isinstance(ld, dict):
                lr = ld.get("last_result") if isinstance(ld.get("last_result"), dict) else {}
                legacy = {
                    "items": len(ld.get("items") or []),
                    "last_run": ld.get("last_run"),
                    "pass": lr.get("pass"),
                    "fail": lr.get("fail"),
                }
        except Exception:
            legacy = {}

    drift = len([r for r in disk_rels if r not in entries])
    ctx: Dict[str, Any] = {
        "now": now_ts,
        "entries": entries,
        "rows": rows,
        "shelf_stats": shelf_stats,
        "top": top,
        "runs": runs_res,
        "research": research_res,
        "mesh": mesh_res,
        "legacy": legacy,
        "disk_total": len(disk_rels),
        "drift": drift,
        "stale_days": stale_days,
        "v": VERSION,
        "schema": SCHEMA,
        "match_v1": match_v1,
        "named_callers": len(named_callers or {}) if match_v1 else 0,
        "verify_needed": verify_needed,
        "autofill": autofill_res,
    }
    md = _build_md(ctx)
    ctx["md"] = md
    ctx["evidence"] = {
        "sha_bound": set(runs_res["sha_bound"].keys()),
        "regr_bound": set(runs_res["regr_bound"].keys()),
        "perf_bound": set(runs_res["perf_bound"].keys()),
        "research_fresh": set(research_res["fresh"].keys()),
        "cycle_files": cycle_files,
        "rollback": set(rollback_res.keys()),
        "mesh_linked": mesh_res["linked"],
        "usage": usage_res,
        "importers": importers,
        "parse_errors": parse_errors,
        "ambiguous_stems": ambiguous_stems,
    }
    ctx["summary"] = {
        "ok": True,
        "schema": SCHEMA,
        "version": VERSION,
        "total": len(rows),
        "verified": sum(1 for r in rows if r["verified"]),
        "gap": len(gap_rows),
        "per_shelf": {
            s: {"total": st["total"], "verified": st["verified"], "gap": st["gap"]}
            for s, st in shelf_stats.items()
        },
        "stale_sha_blocks": runs_res["stale_blocks"],
        "same_name_blocks": runs_res["same_name_blocks"],
        "ambiguous_map_refs": mesh_res["ambiguous_map_refs"],
        "toplevel_cycle_v1": _toplevel_cycle_enabled(),
        "cycle_nodes": len(cycle_files),
        "disk_total": len(disk_rels),
        "drift": drift,
    }
    if match_v1:
        ctx["summary"].update({
            "gap_match_v1": True,
            "named_callers": len(named_callers or {}),
            "cross_run_tests": int(runs_res.get("cross_run", 0) or 0),
            "verify_needed_batch": verify_needed,
        })
    if autofill_res is not None:
        aux_gap_total = sum(1 for r in gap_rows if r.get("aux_evidence"))
        aux_verified_total = sum(1 for r in rows if r["verified"] and r.get("aux_evidence"))
        ctx["summary"]["autofill_aux"] = {
            "enabled": bool(autofill_res.get("enabled")),
            "found": bool(autofill_res.get("found")),
            "index_filled_total": autofill_res.get("index_filled_total", 0),
            "in_catalog": autofill_res.get("in_catalog", 0),
            "not_in_catalog": autofill_res.get("not_in_catalog", 0),
            "stale_sha_blocks": autofill_res.get("stale_sha_blocks", 0),
            "gap_with_aux": aux_gap_total,
            "verified_with_aux": aux_verified_total,
            "per_shelf_gap_aux": {s: st["aux_gap"] for s, st in shelf_stats.items()},
        }
    return ctx


def _validate_out(out_path: Path, root: Path) -> Path:
    if out_path.is_symlink():
        raise ValueError(f"refusing symlink output path: {out_path}")
    st_dir = (root / "state").resolve()
    op = out_path.resolve()
    try:
        op.relative_to(st_dir)
    except ValueError:
        raise ValueError(f"output must be inside <root>/state: {op}")
    if op.name in PROTECTED_NAMES:
        raise ValueError(f"refusing to overwrite protected file: {op.name}")
    if op.suffix.lower() != ".md":
        raise ValueError(f"output must be .md: {op}")
    if any(tok in str(op) for tok in FORBIDDEN_PATH_TOKENS):
        raise ValueError("forbidden path token")
    return op


def _atomic_write_text(target: Path, text: str) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    lock_path = target.with_name(target.name + ".lock")
    with open(lock_path, "a+", encoding="utf-8") as lf:
        fcntl.flock(lf.fileno(), fcntl.LOCK_EX)
        fd, tmp_name = tempfile.mkstemp(prefix=".map5_gaps_", suffix=".tmp", dir=str(target.parent))
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as tf:
                tf.write(text)
                tf.flush()
                os.fsync(tf.fileno())
            os.replace(tmp_name, target)
        finally:
            try:
                if os.path.exists(tmp_name):
                    os.unlink(tmp_name)
            finally:
                fcntl.flock(lf.fileno(), fcntl.LOCK_UN)


def _selftest() -> int:
    """임시 폴더 픽스처만 사용(실 state 무수정). rc 0 = PASS.

    검사 8항목(5묶음):
      1) MAP5_GAP_MATCH_V1=1: 이름 호출자(02) 는 검증 완료로 잡히고, 다른 실행의 시험(03)은 후보로만 남는다(03_map.diff).
      1b) MAP5_GAP_MERGE_V1=0: 03_map 병합만 롤백 → 다른 실행 시험(03)이 다시 검증으로 집계.
      2) MAP5_GAP_MATCH_V1=0: 같은 픽스처가 v1.0.0 매칭 → 둘 다 빈칸으로 돌아간다(1초 롤백).
      3) 통제군(호출자 없는 02 · 시험 없는 03)은 두 모드 모두 빈칸(오탐 0).
      4) 기존 summary 키(스키마) 보존.
      5) verify_needed 10건 묶음 자동 추출(빈칸만, 최대 10개, 행동 힌트 있음).
      6) MAP5_GAP_SCANNER_V1=0 → main 이 아무것도 쓰지 않고 disabled rc=0.
      7) --dry-run 은 파일을 쓰지 않는다.
      8) impact_valid_gate 용 _import_candidates · IDENT_RE 그대로 있다.
    """
    import contextlib
    import io
    import tempfile

    checks: List[str] = []
    legacy_keys = {"ok", "schema", "version", "total", "verified", "gap", "per_shelf",
                   "stale_sha_blocks", "same_name_blocks", "ambiguous_map_refs", "toplevel_cycle_v1",
                   "cycle_nodes", "disk_total", "drift"}

    def _sha(p: Path) -> str:
        return hashlib.sha256(p.read_bytes()).hexdigest()

    with tempfile.TemporaryDirectory(prefix="map5_selftest_") as td:
        base = Path(td)
        root = base / "root"
        for d in (root / "scripts" / "tests", root / "state" / "work_core_runs"):
            d.mkdir(parents=True, exist_ok=True)
        (root / "scripts" / "alpha.py").write_text("import os\nALPHA_V1 = '1'\n", encoding="utf-8")
        (root / "scripts" / "beta.py").write_text("X = 1\nBETA_V1 = '1'\n", encoding="utf-8")
        (root / "scripts" / "gamma.py").write_text("G = 1\n", encoding="utf-8")
        (root / "scripts" / "delta.py").write_text("D = 1\n", encoding="utf-8")
        (root / "scripts" / "caller.py").write_text(
            "SCR = __import__('pathlib').Path('.')\nCMD = ['python3', str(SCR / 'alpha.py'), '--quiet']\n", encoding="utf-8")
        (root / "scripts" / "tests" / "test_beta.py").write_text(
            "import beta\n\ndef test_beta():\n    assert beta.X == 1\n", encoding="utf-8")
        (root / "scripts" / "tests" / "test_bare.py").write_text(
            '"""문서: gamma.py 를 말하는 docstring 은 이름 호출자 가 아니다."""\nX = 1\n', encoding="utf-8")

        entries = {
            "scripts/alpha.py": {"name": "alpha.py", "map_shelf": "02_code", "role": "satellite", "lines": 5, "status": "live"},
            "scripts/beta.py": {"name": "beta.py", "map_shelf": "03_counterexample", "role": "satellite", "lines": 5, "status": "live"},
            "scripts/gamma.py": {"name": "gamma.py", "map_shelf": "02_code", "role": "satellite", "lines": 5, "status": "live"},
            "scripts/delta.py": {"name": "delta.py", "map_shelf": "03_counterexample", "role": "satellite", "lines": 5, "status": "live"},
        }
        (root / "state" / "library_catalog_v1.json").write_text(
            json.dumps({"entries": entries}, ensure_ascii=False), encoding="utf-8")
        sha_alpha = _sha(root / "scripts" / "alpha.py")
        sha_beta = _sha(root / "scripts" / "beta.py")
        sha_gamma = _sha(root / "scripts" / "gamma.py")
        sha_test = _sha(root / "scripts" / "tests" / "test_beta.py")
        run_a = {"ticket": "ST-A", "rc": 0, "verify": {"ok": True, "target_hashes": {
            str(root / "scripts" / "alpha.py"): sha_alpha,
            str(root / "scripts" / "beta.py"): sha_beta,
            str(root / "scripts" / "gamma.py"): sha_gamma,
        }}}
        run_b = {"ticket": "ST-B", "rc": 0, "verify": {"ok": True, "target_hashes": {
            str(root / "scripts" / "tests" / "test_beta.py"): sha_test,
        }}}
        (root / "state" / "work_core_runs" / "run_20261230_000001.json").write_text(json.dumps(run_a), encoding="utf-8")
        (root / "state" / "work_core_runs" / "run_20261230_000002.json").write_text(json.dumps(run_b), encoding="utf-8")

        research_dir = base / "no_research"
        (root / "data").mkdir(parents=True, exist_ok=True)
        (root / "data" / "auto_asset_index.json").write_text(json.dumps({
            "evidence_autofill": {"status": "ok"},
            "items": [
                {"path": ".hermes/scripts/gamma.py", "evidence": {
                    "schema": AUTOFILL_SCHEMA,
                    "maps": {"04_dependency": {"source": "kg.hive_deps", "hash_match": True, "sha256_prefix": sha_gamma[:20]}}}},
                {"path": ".hermes/scripts/delta.py", "evidence": {
                    "schema": AUTOFILL_SCHEMA,
                    "maps": {"04_dependency": {"source": "kg.hive_deps", "hash_match": True, "sha256_prefix": "0" * 20}}}},
                {"path": ".hermes/scripts/not_in_cat.py", "evidence": {
                    "schema": AUTOFILL_SCHEMA,
                    "maps": {"04_dependency": {"source": "kg.hive_deps", "hash_match": True, "sha256_prefix": "a" * 20}}}},
            ],
        }, ensure_ascii=False), encoding="utf-8")
        old_match = os.environ.get(GAP_MATCH_FLAG)
        old_merge = os.environ.get(GAP_MERGE_FLAG)
        old_scan = os.environ.get(ENV_FLAG)
        old_aux = os.environ.get(AUTOFILL_AUX_FLAG)
        old_out = os.environ.get("MAP5_SELFTEST_NO_TOUCH")
        try:
            # 1) v1 ON
            os.environ[GAP_MATCH_FLAG] = "1"
            os.environ.pop(GAP_MERGE_FLAG, None)
            cache_p = root / "state" / AST_CACHE_NAME
            ctx1 = run_scan(root, research_dir, now=1767000000.0, top_n=10, ast_cache_path=cache_p)
            s1 = ctx1["summary"]
            r1 = {r["rel"]: r for r in ctx1["rows"]}
            assert r1["scripts/alpha.py"]["verified"] is True, "v1 이름 호출자 alpha 미검증"
            assert r1["scripts/beta.py"]["verified"] is False, "v1 교차 후보 beta 가 검증 집계됨"
            assert "scripts/beta.py" in (ctx1["runs"].get("cross_run_candidates") or {}), "v1 교차 후보 beta 기록 누락"
            assert r1["scripts/gamma.py"]["verified"] is False, "통제군 gamma 오탐"
            assert r1["scripts/delta.py"]["verified"] is False, "통제군 delta 오탐"
            assert s1["verified"] == 1 and s1["gap"] == 3, f"v1 카운트 {s1['verified']}/{s1['gap']}"
            assert r1["scripts/gamma.py"].get("aux_evidence") is not None, "보조근거 gamma 누락"
            assert r1["scripts/delta.py"].get("aux_evidence") is None, "옛 SHA 보조근거 delta 차단 실패"
            af1 = s1.get("autofill_aux") or {}
            assert af1.get("gap_with_aux") == 1 and af1.get("not_in_catalog") == 1 and af1.get("stale_sha_blocks") == 1, f"autofill_aux {af1}"
            assert "## 6. 빈칸 중 보조근거 확인 항목" in ctx1["md"], "md §6 보조근거 누락"
            checks.append("v1_match+autofill_aux")
            # 1b) 03_map 병합 롤백(MAP5_GAP_MERGE_V1=0): 같은 픽스처가 병합 전 매칭으로 돌아간다
            os.environ[GAP_MERGE_FLAG] = "0"
            try:
                ctx_m0 = run_scan(root, research_dir, now=1767000000.0, top_n=10)
                s_m0 = ctx_m0["summary"]
                r_m0 = {r["rel"]: r for r in ctx_m0["rows"]}
                assert r_m0["scripts/beta.py"]["verified"] is True, "03_map 롤백인데 beta 미검증"
                assert s_m0["verified"] == 2 and s_m0["gap"] == 2, f"03_map 롤백 카운트 {s_m0['verified']}/{s_m0['gap']}"
                assert "scripts/beta.py" not in (ctx_m0["runs"].get("cross_run_candidates") or {}), "03_map 롤백인데 교차 후보 기록"
            finally:
                os.environ.pop(GAP_MERGE_FLAG, None)
            checks.append("merge_v0_rollback")
            # 4) 스키마 보존 + 5) verify_needed 10건 묶음 + AST 캐시
            assert legacy_keys <= set(s1.keys()), "summary 기존 키 누락"
            assert s1.get("gap_match_v1") is True
            batch = s1.get("verify_needed_batch") or []
            assert 0 < len(batch) <= 10 and all(b.get("action") for b in batch), "verify_needed 묶음 누락"
            assert "## 5. 다음 검증" in ctx1["md"], "md §5 누락"
            assert cache_p.is_file(), "AST 캐시 미기록"
            ctx1b = run_scan(root, research_dir, now=1767000000.0, top_n=10, ast_cache_path=cache_p)
            assert ctx1b["summary"]["verified"] == 1 and {r["rel"]: r["verified"] for r in ctx1b["rows"]} == \
                {r["rel"]: r["verified"] for r in ctx1["rows"]}, "캐시 재사용 결과 불일치"
            checks.append("schema+batch+cache")
            # 2) v0 롤백
            os.environ[GAP_MATCH_FLAG] = "0"
            ctx0 = run_scan(root, research_dir, now=1767000000.0, top_n=10)
            s0 = ctx0["summary"]
            r0 = {r["rel"]: r for r in ctx0["rows"]}
            assert r0["scripts/alpha.py"]["verified"] is False, "v0 롤백인데 alpha 검증"
            assert r0["scripts/beta.py"]["verified"] is False, "v0 롤백인데 beta 검증"
            assert s0["verified"] == 0 and s0["gap"] == 4, f"v0 카운트 {s0['verified']}/{s0['gap']}"
            assert "gap_match_v1" not in s0 and "## 5. 다음 검증" not in ctx0["md"], "v0 출력 불일치"
            assert legacy_keys <= set(s0.keys()), "v0 summary 키 누락"
            checks.append("v0_rollback")
            # 6) 스캐너 자체 롤백 + 7) dry-run 무쓰기
            os.environ[GAP_MATCH_FLAG] = "1"
            os.environ[ENV_FLAG] = "0"
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = main(["--root", str(root), "--dry-run"])
            assert rc == 0 and json.loads(buf.getvalue().strip().splitlines()[-1]).get("disabled") is True
            os.environ[ENV_FLAG] = "1"
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = main(["--root", str(root), "--dry-run"])
            assert rc == 0 and not (root / "state" / OUT_BASENAME).exists(), "--dry-run 이 파일을 썼다"
            out_line = json.loads(buf.getvalue().strip().splitlines()[-1])
            assert out_line.get("dry_run") is True and out_line.get("verified") == 1
            checks.append("scanner_rollback+dryrun")
            # 8) 공유 유틸(impact_valid_gate 의존) 존재
            assert "foo" in _import_candidates(ast.parse("import foo").body[0])
            assert "beta" in set(IDENT_RE.findall("import beta as b"))
            checks.append("shared_utils")
            os.environ[AUTOFILL_AUX_FLAG] = "0"
            ctx_a0 = run_scan(root, research_dir, now=1767000000.0, top_n=10)
            assert "autofill_aux" not in ctx_a0["summary"], "보조근거 롤백인데 autofill_aux 존재"
            os.environ.pop(AUTOFILL_AUX_FLAG, None)
            checks.append("autofill_v0_rollback")
        finally:
            for k, v in ((GAP_MATCH_FLAG, old_match), (ENV_FLAG, old_scan), (GAP_MERGE_FLAG, old_merge), (AUTOFILL_AUX_FLAG, old_aux), ("MAP5_SELFTEST_NO_TOUCH", old_out)):
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = v

    print(json.dumps({"ok": True, "selftest": "PASS", "checks": len(checks), "passed": checks,
                      "env": [ENV_FLAG, GAP_MATCH_FLAG, GAP_MERGE_FLAG, TOPLEVEL_CYCLE_FLAG]}, ensure_ascii=False))
    return 0


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="5지도 진짜 빈칸(5기준·분류≠검증) 0원 자동 탐지기")
    ap.add_argument("--root", type=Path, default=Path(DEFAULT_ROOT))
    ap.add_argument("--research-dir", type=Path, default=None)
    ap.add_argument("--stale-days", type=float, default=DEFAULT_STALE_DAYS)
    ap.add_argument("--top", type=int, default=10)
    ap.add_argument("--now", type=float, default=None)
    ap.add_argument("--out", type=Path, default=None)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--selftest", action="store_true")
    args = ap.parse_args(argv)

    if args.selftest:
        try:
            return _selftest()
        except AssertionError as e:
            print(json.dumps({"ok": False, "selftest": "FAIL", "error": str(e)}, ensure_ascii=False))
            return 1

    if not _env_enabled():
        print(json.dumps({"ok": True, "disabled": True, "env": f"{ENV_FLAG}=0", "rc": 0}, ensure_ascii=False))
        return 0

    root: Path = args.root
    if not root.is_dir():
        print(json.dumps({"ok": False, "error": f"--root not a directory: {root}"}, ensure_ascii=False))
        return 2
    roots = str(root)
    if any(tok in roots for tok in FORBIDDEN_PATH_TOKENS):
        print(json.dumps({"ok": False, "error": "forbidden root"}, ensure_ascii=False))
        return 2

    research_dir = args.research_dir or Path(DEFAULT_RESEARCH_DIR)
    out_path = args.out or (root / "state" / OUT_BASENAME)
    try:
        out_real = _validate_out(out_path, root)
    except ValueError as e:
        print(json.dumps({"ok": False, "error": str(e)}, ensure_ascii=False))
        return 2

    try:
        cache_path = None
        if _gap_match_enabled() and not args.dry_run:
            cache_path = root / "state" / AST_CACHE_NAME
        ctx = run_scan(root, research_dir, stale_days=args.stale_days, now=args.now, top_n=args.top,
                       ast_cache_path=cache_path)
    except Exception as e:
        print(json.dumps({"ok": False, "error": f"scan failed: {e}"}, ensure_ascii=False))
        return 2

    summary = dict(ctx["summary"])
    if args.dry_run:
        summary["dry_run"] = True
        summary["out"] = None
        print(json.dumps(summary, ensure_ascii=False))
        return 0

    _atomic_write_text(out_real, ctx["md"])
    summary["out"] = str(out_real)
    summary["lines"] = ctx["md"].count("\n") + (0 if ctx["md"].endswith("\n") else 1)
    print(json.dumps(summary, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
