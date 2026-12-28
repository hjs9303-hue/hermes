#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""map5_real_gap_scanner.py — 5지도 진짜 빈칸(5기준 · 분류≠검증) 0원 자동 탐지기 v1.0.0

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

CLI
  python3 map5_real_gap_scanner.py [--root ~/.hermes] [--dry-run] [--top 10]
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

VERSION = "1.0.0"
ENV_FLAG = "MAP5_GAP_SCANNER_V1"
TOPLEVEL_CYCLE_FLAG = "MAP5_TOPLEVEL_CYCLE_V1"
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


def _toplevel_cycle_enabled() -> bool:
    """MAP5_TOPLEVEL_CYCLE_V1 (기본 ON): 04 순환은 모듈 로드시점(top-level) import만 판정.

    '0'/'false'/'off'/'no'/빈값 = 1초 롤백 → 기존처럼 전체 import(함수 내부 지연 import 포함) 그래프로 순환 판정.
    """
    return os.environ.get(TOPLEVEL_CYCLE_FLAG, "1").strip().lower() not in ("0", "false", "off", "no", "")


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
    }
    root_str = str(root.resolve())
    runs_dir = root / "state" / "work_core_runs"
    tests_dir = root / "scripts" / "tests"

    test_tokens: Dict[str, Set[str]] = {}
    if tests_dir.is_dir():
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
        if not ok:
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
            if base.startswith("test_") and (os.sep + "tests" + os.sep) in nap:
                rt = os.path.realpath(nap)
                if rt in test_tokens:
                    test_hits.append(rt)

        # 03 반례지도: SHA결속 run 이 이 파일과 "이 모듈을 참조하는 시험 파일"을 함께 묶었을 때만
        if test_hits and bound_rels:
            for rel in bound_rels:
                st = _stem(rel)
                if st in ambiguous_stems:
                    continue
                if any(st in test_tokens[rt] for rt in test_hits):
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
            has_caller = (len(importers.get(rel) or ()) > 0) or (usage.get(rel, 0) > 0)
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
        rows.append({
            "rel": rel,
            "shelf": shelf,
            "verified": verified,
            "reasons": reasons,
            "reason_str": "·".join(reasons) if reasons else "",
            "score": round(score, 1),
            "lines": lines,
            "basis": f"사용 {uses} · 활성 {len(at)} · {lines:,}줄 · {status}·{role}",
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

    L: List[str] = []
    L.append("# 🗺️ 5지도 진짜 빈칸 현재판 — 「분류 670 ≠ 검증 완료」")
    L.append("")
    L.append(
        f"> 스캔 {ts} · 기준 `state/library_catalog_v1.json` **{total:,}개** · 디스크 파이썬 {disk_total:,}개(카탈로그 밖 신규 {drift}) · 0원 stdlib"
    )
    L.append(
        f"> 스캐너 `scripts/map5_real_gap_scanner.py` v{VERSION} · 롤백 `MAP5_GAP_SCANNER_V1=0` · 이 문서 1장만 매번 원자 덮어쓰기(누적 0)"
    )
    L.append(
        "> 결속 규칙: 모든 영수증은 **(rel_path + 지금 sha256)** 이 정확히 같을 때만 인정. 옛 SHA·같은 이름 다른 폴더·베이스명 단독 참조는 버린다."
    )
    L.append("")
    L.append(f"## 0. 한눈 실측 — 진짜 검증 완료 **{verified_total}** / 빈칸 **{gap_total}** ({total})")
    L.append("")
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
    L.append("")
    L.append("## 4. 실행 · 롤백")
    L.append("```bash")
    L.append("python3 ~/.hermes/scripts/map5_real_gap_scanner.py")
    L.append("```")
    L.append("- 롤백: `MAP5_GAP_SCANNER_V1=0` → 아무것도 쓰지 않고 rc=0 · `--dry-run` 이면 파일 쓰지 않고 요약만 출력")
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
    importers, cycle_files, parse_errors = _build_import_graph(root, disk_rels, unique_by_stem)
    mesh_res = _scan_mesh(root, mesh, entries, by_basename)
    usage_res = _scan_usage(usage, by_basename)
    runs_res = _scan_runs(root, entries, current_sha, ambiguous_stems, by_basename)
    research_res = _scan_research(root, entries, mesh_res["map_links"], research_dir, stale_days, now_ts, file_mtime)
    rollback_res = _scan_rollback(root, entries)

    rows = _judge(entries, current_sha, importers, cycle_files, usage_res, mesh_res, research_res, runs_res, rollback_res)

    shelf_stats: Dict[str, Dict[str, Any]] = {
        s: {"total": 0, "verified": 0, "gap": 0, "reasons": collections.Counter()} for s in SHELVES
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
            for rs in r["reasons"]:
                st["reasons"][rs] += 1

    gap_rows = [r for r in rows if not r["verified"]]
    gap_rows.sort(key=lambda x: (-x["score"], -x["lines"], x["rel"]))
    top = gap_rows[: max(0, int(top_n))]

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


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="5지도 진짜 빈칸(5기준·분류≠검증) 0원 자동 탐지기")
    ap.add_argument("--root", type=Path, default=Path(DEFAULT_ROOT))
    ap.add_argument("--research-dir", type=Path, default=None)
    ap.add_argument("--stale-days", type=float, default=DEFAULT_STALE_DAYS)
    ap.add_argument("--top", type=int, default=10)
    ap.add_argument("--now", type=float, default=None)
    ap.add_argument("--out", type=Path, default=None)
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args(argv)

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
        ctx = run_scan(root, research_dir, stale_days=args.stale_days, now=args.now, top_n=args.top)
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
