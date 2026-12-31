#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""impact_valid_gate.py — 부품 변경 영향지도 + 검증 유효기간(재검사 최소화) 게이트 v1.0.0

목적
  바뀐 파일(changed_files)이 "물려 있는" 부품(앱·모듈·시험)만 retest_needed 로 뽑고,
  안 바뀌었고 현재 SHA-256 과 `verify.ok·rc=0` 영수증의 target_hashes 가 정확히 같은
  부품은 skip_valid(재검사 건너뛰기)로 판정한다.

재사용하는 기존 정본(전부 읽기 전용 · 무수정)
  · `state/library_catalog_v1.json`   — 부품 670개 이름표(판정 우주 universe)
  · `state/dependency_mesh.json`      — 파일 정본 경로·티켓/지도 연결(신원 확인)
  · `state/work_core_runs/run_*.json` — 검증 영수증(verify.ok is True & rc == 0 일 때만 채택)
  · `map5_real_gap_scanner.py`        — 엄격 SHA 결속 규칙과 _import_candidates / IDENT_RE 만 차용

엄격 결속 원칙 (map5_real_gap_scanner.py 와 동일한 규칙)
  · 영수증은 (정본 절대경로 → rel) + (지금 sha256)이 정확히 같을 때만 유효하다.
    - 경로가 같아도 sha 가 다르면 옛 영수증 → `invalidated_shas`(reason=sha_mismatch).
    - root 밖 경로는 절대 합산하지 않는다. 베이스명만 같은 다른 폴더 파일이면
      `same_name_blocked` 로만 세고 버린다(동명 파일 혼동 차단).
  · 동명(같은 stem) 부품이 2개 이상이면 import·문자열·시험 토큰 어느 쪽으로도
    이름만으로 결속하지 않는다(전부 `same_name_blocked`).

영향 그래프(어떤 간선을 "물림"으로 보는가)
  · dependency_mesh.json 의 `affected` 필드는 티켓·조사지도·레시피에 '함께 등장'한
    동시등장(co-occurrence) 목록이지 코드 의존이 아니다. 실측: queue_board.py 역참조
    직접 256/670 · 2홉 406/670 → 그대로 재검사로 쓰면 "정확히 추출"이 불가능하다.
    그래서 mesh 는 파일 신원(정본 경로·tickets)에만 쓰고, 동시등장 후보는
    `mesh_cooccur_not_retested` 로 따로 세어 참고로만 남긴다(재검사 대상 아님).
  · 실제 의존 간선(rev: 바뀐 대상 → 그것에 물린 쪽)은 소스에서 정적으로 뽑는다.
      1) import      — AST Import/ImportFrom 토큰(_import_candidates) → 유일 stem
      2) dynamic_ref — AST 문자열 상수가 "stem" / "stem.a.b" / "stem.py" / ".../stem.py"
      3) test_ref    — scripts/tests/test_*.py 안의 식별자 토큰 ∩ 유일 stem (시험 → 부품 간선)
  · changed → 1홉 → 2홉(기본 --hops 2) 로 전파(간선: import · dynamic_ref · test_ref).
    시험 파일(test_ref)도 같은 규칙으로 물리며 순환은 방문집합으로 안전.

판정(우주 = library_catalog_v1.json entries 670개)
  · retest_needed  = changed ∪ (1~2홉 물림)  — 파일 경로 목록(카탈로그 밖 changed·시험 포함)
  · skip_valid     = 우주 중 retest 아님 + 현재 SHA 와 영수증 SHA 가 정확히 맞음 → 건너뛰기 OK
  · skip_unverified= 우주 중 retest 아님 + 유효 영수증 없음 → 안 바꿨으니 재검사는 안 하되 증명 없음
  · invalidated_shas = 만료된 (파일, 영수증) 쌍 — reason:
      sha_mismatch(영수증 내 SHA 와 현재 다름) · dependency_changed(물린 파일의 유효 영수증)
    바뀐 파일 자신에 현재 SHA 와 맞는 영수증이 있으면 "변경 뒤 검증"이라 만료가 아니다(fresh_receipt=true).
  · estimated_skip_ratio = 건너뛴 수(670 - 재검사) / 670 — 추정이 아니라 그 실행의 실측 비율.

안전장치
  · 순수 Python stdlib · 네트워크 0 · delete 0 · 새 데몬/타이머/DB 0 · 정본 무수정
  · 1초 롤백: IMPACT_VALID_GATE_V1=0 → 아무것도 읽지/쓰지 않고 ROLLBACK_SAFE_STOP, rc=0
  · --out 을 줄 때만 flock + 임시파일 + os.replace 원자 덮어쓰기(정본 파일명은 거부)

CLI
  python3 impact_valid_gate.py --changed scripts/a.py [scripts/b.py ...] [--hops 2]
                               [--root ~/.hermes] [--out PATH]
  python3 -m py_compile impact_valid_gate.py
  격리 시험은 같은 폴더의 test_impact_valid_gate.py (실 정본 무수정 · 임시 root).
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
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Set, Tuple

VERSION = "1.0.0"
ENV_FLAG = "IMPACT_VALID_GATE_V1"
UNKNOWN_HOLD_ENV = "IMPACT_UNKNOWN_EDGE_HOLD_V1"
SPACE_VIEW_ENV = "SPACE_VIEW_V1"
SCHEMA = "impact_valid_gate.v1"
SPACE_VIEW_SCHEMA = "impact_valid_gate.space_view.v1"
DEFAULT_ROOT = "/home/fred9303/.hermes"
DEFAULT_HOPS = 2

# 이 게이트가 절대 --out 으로 덮지 않는 정본 파일명
PROTECTED_OUT_NAMES = {
    "library_catalog_v1.json",
    "dependency_mesh.json",
    "dependency_mesh_slim.json",
    "knowledge_mesh_cache.json",
    "queue.db",
    "research.db",
    "tickets_wal.db",
    "regression_cases.json",
    "regression_smoke_store.json",
    "map5_gaps_current.md",
    "parts_index.json",
    "parts_usage_scores.json",
}

# map5_real_gap_scanner.py 의 엄격 결속 규칙·토큰 추출만 차용(없으면 동일 구현으로 대체)
try:
    _HERE = str(Path(__file__).resolve().parent)
    if _HERE not in sys.path:
        sys.path.insert(0, _HERE)
    import map5_real_gap_scanner as _M5  # type: ignore

    IDENT_RE = _M5.IDENT_RE
    _import_candidates = _M5._import_candidates
    SCANNER_SOURCE = "map5_real_gap_scanner"
except Exception:  # pragma: no cover - 단독 실행 대비 동일 구현
    IDENT_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
    SCANNER_SOURCE = "fallback_inline"

    def _import_candidates(node: ast.AST) -> Set[str]:  # type: ignore[misc]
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


# "alarmed_bridge.evaluate_bridge_retirement" 처럼 점으로 이어진 식별자 경로만
DOTTED_RE = re.compile(r"^([A-Za-z_][A-Za-z0-9_]*)(?:\.[A-Za-z_][A-Za-z0-9_]*)+$")
# "shift_codex_day_router.py" 또는 ".../shift_codex_day_router.py"
FILEPATH_RE = re.compile(r"^(?:[^\s'\"]*/)?([A-Za-z_][A-Za-z0-9_]*)\.py$")


def _env_enabled() -> bool:
    return os.environ.get(ENV_FLAG, "1").strip().lower() not in ("0", "false", "off", "no", "")


def _unknown_hold_enabled() -> bool:
    """261228 보강: 파싱 실패·동명 모호 간선을 unknown_edges 로 모아 보수 보류(fail-closed). =0 1초 롤백."""
    return os.environ.get(UNKNOWN_HOLD_ENV, "1").strip().lower() not in ("0", "false", "off", "no", "")


def _space_view_enabled() -> bool:
    """261231-699: 공간축(의존성·잠금·저장소) 통합 읽기 전용 조회 스위치. =0 1초 롤백."""
    return os.environ.get(SPACE_VIEW_ENV, "1").strip().lower() not in ("0", "false", "off", "no", "")


def _now_iso() -> str:
    return dt.datetime.now().astimezone().replace(microsecond=0).isoformat()


def _load_json(path: Path) -> Any:
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def _is_file_safe(path: Path) -> bool:
    """stat 이 ENAMETOOLONG 같은 OSError 를 내도 크래시 대신 False (qa_meta_verifier 261228)."""
    try:
        return path.is_file()
    except OSError:
        return False


def _sha256_file(path: Path) -> Optional[str]:
    try:
        h = hashlib.sha256()
        with open(path, "rb") as fh:
            for chunk in iter(lambda: fh.read(1 << 20), b""):
                h.update(chunk)
        return h.hexdigest()
    except OSError:
        return None


def _atomic_write_json(path: Path, payload: Any) -> None:
    parent = path.parent
    parent.mkdir(parents=True, exist_ok=True)
    data = (json.dumps(payload, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    lock_path = parent / (".%s.lock" % path.name)
    with open(lock_path, "a+", encoding="utf-8") as lock_fh:
        fcntl.flock(lock_fh.fileno(), fcntl.LOCK_EX)
        tmp_path: Optional[str] = None
        try:
            with tempfile.NamedTemporaryFile(mode="wb", dir=str(parent), prefix=".%s.tmp." % path.name, delete=False) as tf:
                tmp_path = tf.name
                tf.write(data)
                tf.flush()
                os.fsync(tf.fileno())
            os.replace(tmp_path, str(path))
            tmp_path = None
        finally:
            fcntl.flock(lock_fh.fileno(), fcntl.LOCK_UN)
            if tmp_path is not None and os.path.exists(tmp_path):
                # 중단된 임시파일만 치운다(대상 데이터는 건드리지 않음)
                try:
                    os.replace(tmp_path, str(parent / (".%s.aborted" % path.name)))
                except OSError:
                    pass


def _out_path_allowed(out: Path, root: Path) -> bool:
    name = out.name
    if name in PROTECTED_OUT_NAMES:
        return False
    try:
        r = out.resolve()
        root_r = root.resolve()
        if str(r).startswith(str(root_r / "state" / "work_core_runs")):
            return False
    except OSError:
        pass
    if out.suffix != ".json":
        return False
    return True


def _norm_rel(root: Path, raw: str) -> Optional[str]:
    """절대경로 → root 기준 rel(posix). root 밖이면 None."""
    ap = os.path.normpath(str(raw))
    root_str = str(root.resolve())
    if ap == root_str:
        return None
    if ap.startswith(root_str + os.sep):
        return os.path.relpath(ap, root_str).replace(os.sep, "/")
    return None


def _collect_nodes(root: Path, catalog: Dict[str, Any]) -> Tuple[List[str], List[str], List[str]]:
    """노드 = 카탈로그 + scripts/*.py + scripts/zr_modules/*.py + scripts/tests/**/*.py."""
    scripts = root / "scripts"
    mods: Set[str] = set()
    tests: Set[str] = set()

    def _add(p: Path, bucket: Set[str]) -> None:
        rel = p.relative_to(root).as_posix()
        if "__pycache__" in rel or "/_archive/" in ("/" + rel):
            return
        bucket.add(rel)

    if scripts.is_dir():
        for p in sorted(scripts.glob("*.py")):
            _add(p, mods)
        zr = scripts / "zr_modules"
        if zr.is_dir():
            for p in sorted(zr.glob("*.py")):
                _add(p, mods)
        td = scripts / "tests"
        if td.is_dir():
            for p in sorted(td.rglob("*.py")):
                _add(p, tests)
    nodes = sorted(set(catalog) | mods | tests)
    return nodes, sorted(mods), sorted(tests)


def _resolve_changed(raw: str, root: Path, nodes: Set[str], by_basename: Dict[str, List[str]]) -> Tuple[Optional[str], Optional[str]]:
    """changed 입력 하나를 rel 로 해석. 실패 시 (None, 사유)."""
    s = str(raw).strip()
    if not s:
        return None, "empty"
    p = Path(s)
    if p.is_absolute():
        rel = _norm_rel(root, s)
        if rel is None:
            return None, "outside_root"
        return rel, None
    cand = s.replace("\\", "/")
    while cand.startswith("./"):
        cand = cand[2:]
    try:
        if (root / cand).is_file():
            return cand, None
    except OSError:
        return None, "missing"
    if cand in nodes:
        return cand, None
    base = os.path.basename(cand)
    rels = by_basename.get(base, [])
    if len(rels) == 1:
        return rels[0], None
    if len(rels) > 1:
        return None, "ambiguous_basename"
    if "/" not in cand:
        r = "scripts/" + cand
        try:
            r_is_file = (root / r).is_file()
        except OSError:
            return None, "missing"
        if r_is_file or r in nodes:
            return r, None
    return cand, "missing"


# ── 261230 수술2: AST 간선 토큰 파일별 (mtime_ns,size) 캐시 ─────────────────────
# _build_edges 가 매 호출마다 nodes 전부(≈1,016파일)를 read+ast.parse 하느라 9~32초 걸리던 병목.
# 파일별 후보 토큰(import·문자열 후보·test 식별자)만 캐시에 저장하고, 간선 결선(uniq/amb 판정)은
# 매번 기존 코드 그대로 수행한다 → 결과 동일, 바뀐 파일만 다시 파싱(평소 0.2초 안쪽).
# 롤백(1초): IMPACT_EDGE_TOKEN_CACHE_V1=0 → 종전처럼 매번 전부 파싱. 새 DB·데몬·타이머 0.
EDGE_CACHE_ENV = "IMPACT_EDGE_TOKEN_CACHE_V1"
EDGE_CACHE_VERSION = 1
_EDGE_CONST_CAND_RE = re.compile(r"^[\w./\-]+$", re.UNICODE)


def _edge_cache_on() -> bool:
    return os.environ.get(EDGE_CACHE_ENV, "1").strip().lower() not in ("0", "false", "off", "no", "")


def _edge_cache_path(root: Path) -> Path:
    return Path(os.environ.get("IMPACT_EDGE_TOKEN_CACHE_PATH")
                or str(root / "state" / "impact_edge_token_cache.json"))


def _edge_cache_load(path: Path) -> Dict[str, Any]:
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
        ent = doc.get("entries") if isinstance(doc, dict) else None
        if isinstance(ent, dict) and doc.get("version") == EDGE_CACHE_VERSION:
            return ent
    except Exception:
        pass
    return {}


def _edge_cache_save(path: Path, entries: Dict[str, Any], keep: Set[str]) -> None:
    try:
        pruned = {k: v for k, v in entries.items() if k in keep}
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(path.name + ".tmp.%d" % os.getpid())
        tmp.write_text(json.dumps({"version": EDGE_CACHE_VERSION, "entries": pruned},
                                  ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        os.replace(tmp, path)
    except OSError:
        pass


def _edge_tokens_from_src(src: str, is_test: bool) -> Tuple[List[Any], List[Any], List[str], int]:
    """파일 1개에서 간선 후보 토큰만 추출 — [(토큰, 등장횟수)] 꼴로 압축해 저장."""
    try:
        tree = ast.parse(src)
    except Exception:
        return [], [], [], 1
    imp_n: Dict[str, int] = {}
    dyn_n: Dict[str, int] = {}
    for node in ast.walk(tree):
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            for tok in _import_candidates(node):
                imp_n[tok] = imp_n.get(tok, 0) + 1
        elif isinstance(node, ast.Constant) and isinstance(node.value, str):
            v = node.value
            if not v or len(v) > 200 or not _EDGE_CONST_CAND_RE.match(v):
                continue
            dyn_n[v] = dyn_n.get(v, 0) + 1
    tst = sorted(set(IDENT_RE.findall(src))) if is_test else []
    return [[k, n] for k, n in imp_n.items()], [[k, n] for k, n in dyn_n.items()], tst, 0


def _build_edges(
    root: Path,
    nodes: List[str],
    uniq: Dict[str, str],
    amb: Dict[str, List[str]],
    blocked: Dict[str, Any],
    unknown: Optional[Dict[str, Any]] = None,
) -> Dict[str, List[Tuple[str, str, str]]]:
    """rev[target] = [(source_rel, kind, token_or_empty), ...], kind ∈ import/dynamic_ref/test_ref."""
    rev: Dict[str, List[Tuple[str, str, str]]] = collections.defaultdict(list)
    seen: Dict[Tuple[str, str, str, str], None] = {}
    parse_errors = 0

    def _add_edge(target: str, src_rel: str, kind: str, tok: str) -> None:
        if target == src_rel:
            return
        key = (target, src_rel, kind, tok)
        if key in seen:
            return
        seen[key] = None
        rev[target].append((src_rel, kind, tok))

    def _blocked(tok: str, where: str) -> None:
        blocked["same_name_blocked"] = int(blocked.get("same_name_blocked", 0)) + 1
        ex = blocked["same_name_examples"]
        if len(ex) < 12 and len(tok) < 80:
            ex.append("%s @ %s" % (tok, where))

    def _unknown_amb(tok: str, where: str, kind: str) -> None:
        if unknown is None:
            return
        unknown["ambiguous"][(where, tok)] = kind

    use_cache = _edge_cache_on()
    cpath = _edge_cache_path(root) if use_cache else None
    cent = _edge_cache_load(cpath) if cpath is not None else {}
    cdirty = False
    for rel in nodes:
        p = root / rel
        is_test = "/tests/" in ("/" + rel) and os.path.basename(rel).startswith("test_")
        imp_toks: List[Any] = []
        dyn_toks: List[Any] = []
        tst_toks: List[str] = []
        if cpath is not None:
            try:
                st = os.stat(p)
                st_key = [st.st_mtime_ns, st.st_size]
            except OSError:
                continue
            ent = cent.get(rel)
            if isinstance(ent, dict) and ent.get("v") == EDGE_CACHE_VERSION and ent.get("m") == st_key:
                imp_toks = ent.get("imp") or []
                dyn_toks = ent.get("dyn") or []
                tst_toks = ent.get("tst") or []
                if ent.get("pe"):
                    parse_errors += 1
                    if unknown is not None:
                        unknown["parse_error_sources"].append(rel)
                    continue
            else:
                try:
                    src = p.read_text(encoding="utf-8", errors="ignore")
                except OSError:
                    continue
                imp_toks, dyn_toks, tst_toks, pe = _edge_tokens_from_src(src, is_test)
                cent[rel] = {"v": EDGE_CACHE_VERSION, "m": st_key, "pe": int(pe),
                             "imp": imp_toks, "dyn": dyn_toks, "tst": tst_toks}
                cdirty = True
                if pe:
                    parse_errors += 1
                    if unknown is not None:
                        unknown["parse_error_sources"].append(rel)
                    continue
        else:
            try:
                src = p.read_text(encoding="utf-8", errors="ignore")
            except OSError:
                continue
            imp_toks, dyn_toks, tst_toks, pe = _edge_tokens_from_src(src, is_test)
            if pe:
                parse_errors += 1
                if unknown is not None:
                    unknown["parse_error_sources"].append(rel)
                continue
        for tok, n in imp_toks:
            if tok in amb:
                for _ in range(int(n)):
                    _blocked(tok, rel)
                    _unknown_amb(tok, rel, "ambiguous_import")
                continue
            tgt = uniq.get(tok)
            if tgt:
                _add_edge(tgt, rel, "import", tok)
        for v, n in dyn_toks:
            stem: Optional[str] = None
            if v in uniq or v in amb:
                stem = v
            else:
                m = DOTTED_RE.match(v)
                if m and (m.group(1) in uniq or m.group(1) in amb):
                    stem = m.group(1)
                else:
                    m2 = FILEPATH_RE.match(v)
                    if m2 and (m2.group(1) in uniq or m2.group(1) in amb):
                        stem = m2.group(1)
            if stem is None:
                continue
            if stem in amb:
                for _ in range(int(n)):
                    _blocked(stem, rel)
                    _unknown_amb(stem, rel, "ambiguous_dynamic_ref")
                continue
            _add_edge(uniq[stem], rel, "dynamic_ref", stem)
        if is_test:
            for tok in tst_toks:
                if tok in amb:
                    if not tok.startswith("__"):
                        _blocked(tok, rel)
                    _unknown_amb(tok, rel, "ambiguous_test_ref")
                    continue
                tgt = uniq.get(tok)
                if tgt:
                    _add_edge(tgt, rel, "test_ref", tok)

    if cpath is not None and cdirty:
        _edge_cache_save(cpath, cent, set(nodes))
    blocked["parse_errors"] = int(blocked.get("parse_errors", 0)) + parse_errors
    return rev


def _closure(
    changed: List[str],
    rev: Dict[str, List[Tuple[str, str, str]]],
    hops: int,
) -> Tuple[Dict[str, int], Dict[str, List[Dict[str, str]]]]:
    """changed → (1..hops)홉 전파(import·dynamic_ref·test_ref 모두 같은 간선). 순환은 방문집합으로 안전."""
    dist: Dict[str, int] = {c: 0 for c in changed}
    why: Dict[str, List[Dict[str, str]]] = {c: [{"kind": "changed", "via": ""}] for c in changed}
    frontier = sorted(set(changed))
    for depth in range(hops):
        nxt: List[str] = []
        for x in frontier:
            for src_rel, kind, tok in sorted(rev.get(x, [])):
                if src_rel in dist:
                    if dist[src_rel] == depth + 1:
                        entry = {"kind": kind, "via": x}
                        if entry not in why[src_rel]:
                            why[src_rel].append(entry)
                    continue
                dist[src_rel] = depth + 1
                why[src_rel] = [{"kind": kind, "via": x}]
                nxt.append(src_rel)
        frontier = sorted(set(nxt))
        if not frontier:
            break
    return dist, why


def _scan_receipts(
    root: Path,
    nodes: Set[str],
    current_sha: Dict[str, Optional[str]],
    by_basename: Dict[str, List[str]],
    blocked: Dict[str, Any],
) -> Tuple[Dict[str, Dict[str, Any]], List[Dict[str, Any]], Dict[str, int]]:
    """work_core_runs/run_*.json → (valid_bound, stale, stats). verify.ok is True & rc==0 만 채택."""
    valid: Dict[str, Dict[str, Any]] = {}
    stale: List[Dict[str, Any]] = []
    stale_seen: Set[Tuple[str, str, str]] = set()
    stats = {"runs_total": 0, "runs_adopted": 0, "runs_bad": 0, "bindings_ok": 0, "bindings_stale": 0}
    runs_dir = root / "state" / "work_core_runs"
    if not runs_dir.is_dir():
        return valid, stale, stats
    try:
        names = sorted(n for n in os.listdir(runs_dir) if n.startswith("run_") and n.endswith(".json"))
    except OSError:
        return valid, stale, stats
    root_str = str(root.resolve())
    for n in names:
        stats["runs_total"] += 1
        try:
            d = json.loads((runs_dir / n).read_text(encoding="utf-8", errors="ignore"))
        except Exception:
            stats["runs_bad"] += 1
            continue
        if not isinstance(d, dict):
            stats["runs_bad"] += 1
            continue
        verify = d.get("verify") if isinstance(d.get("verify"), dict) else {}
        rc = d.get("rc")
        ok = (verify.get("ok") is True) and isinstance(rc, int) and not isinstance(rc, bool) and rc == 0
        if not ok:
            continue
        stats["runs_adopted"] += 1
        th = verify.get("target_hashes")
        if not isinstance(th, dict):
            continue
        for ap, sha in th.items():
            nap = os.path.normpath(str(ap))
            rel: Optional[str] = None
            if nap.startswith(root_str + os.sep):
                rel = os.path.relpath(nap, root_str).replace(os.sep, "/")
            elif nap in nodes:
                rel = nap
            if rel is None:
                bn = os.path.basename(nap)
                if bn in by_basename:
                    blocked["same_name_blocked"] = int(blocked.get("same_name_blocked", 0)) + 1
                    ex = blocked["same_name_examples"]
                    if len(ex) < 12:
                        ex.append("receipt-path %s (root 밖 · 동명 %s)" % (nap, bn))
                continue
            if rel not in nodes:
                continue  # 우리 부품(모듈·시험)이 아닌 state 파일 등은 무시
            cur = current_sha.get(rel)
            if cur is None:
                continue
            if str(sha) == cur:
                stats["bindings_ok"] += 1
                valid[rel] = {"run": n, "ticket": d.get("ticket"), "sha": cur}
            else:
                stats["bindings_stale"] += 1
                key = (rel, str(sha), n)
                if key in stale_seen:
                    continue
                stale_seen.add(key)
                stale.append(
                    {
                        "file": rel,
                        "reason": "sha_mismatch",
                        "receipt_sha": str(sha),
                        "current_sha": cur,
                        "run": n,
                        "ticket": d.get("ticket"),
                    }
                )
    return valid, stale, stats


def _mesh_index(root: Path, mesh: Any, nodes: Set[str]) -> Dict[str, Dict[str, Any]]:
    """dependency_mesh.files → rel 별 레코드(신원·티켓 확인 + 동시등장 참고용)."""
    out: Dict[str, Dict[str, Any]] = {}
    if not isinstance(mesh, dict):
        return out
    for key, rec in (mesh.get("files") or {}).items():
        if not isinstance(rec, dict):
            continue
        ap = str(rec.get("path") or "")
        rel = _norm_rel(root, ap) if ap else None
        if rel and rel in nodes:
            out[rel] = rec
    return out


def run_gate(root: Path, changed_raw: List[str], hops: int = DEFAULT_HOPS) -> Dict[str, Any]:
    root = Path(root)
    state = root / "state"
    catalog_doc = _load_json(state / "library_catalog_v1.json")
    catalog = catalog_doc.get("entries") if isinstance(catalog_doc, dict) else {}
    if not isinstance(catalog, dict):
        catalog = {}
    mesh_doc: Any = {}
    mp = state / "dependency_mesh.json"
    if mp.is_file():
        try:
            mesh_doc = _load_json(mp)
        except Exception:
            mesh_doc = {}

    nodes, mods, tests = _collect_nodes(root, catalog)
    node_set: Set[str] = set(nodes)

    # 변경 파일 해석(동명 모호는 차단)
    changed: List[str] = []
    blocked_changed: List[Dict[str, str]] = []
    by_basename_all: Dict[str, List[str]] = collections.defaultdict(list)
    for r in nodes:
        by_basename_all[os.path.basename(r)].append(r)
    for raw in changed_raw:
        for one in str(raw).split(","):
            one = one.strip()
            if not one:
                continue
            rel, err = _resolve_changed(one, root, node_set, by_basename_all)
            if rel is None:
                blocked_changed.append({"input": one, "reason": err or "unresolved"})
                continue
            if rel not in node_set:
                nodes.append(rel)
                node_set.add(rel)
                by_basename_all[os.path.basename(rel)].append(rel)
            if rel not in changed:
                changed.append(rel)
    changed = sorted(changed)
    nodes = sorted(node_set)

    # stem 색인(동명 stem 은 전부 모호 → 이름 결속 금지)
    stems: Dict[str, List[str]] = collections.defaultdict(list)
    for r in nodes:
        stems[os.path.splitext(os.path.basename(r))[0]].append(r)
    amb: Dict[str, List[str]] = {s: v for s, v in stems.items() if len(v) > 1}
    uniq: Dict[str, str] = {s: v[0] for s, v in stems.items() if len(v) == 1}

    current_sha: Dict[str, Optional[str]] = {r: _sha256_file(root / r) for r in nodes}

    blocked: Dict[str, Any] = {"same_name_blocked": 0, "same_name_examples": [], "parse_errors": 0}
    hold_enabled = _unknown_hold_enabled()
    unknown: Optional[Dict[str, Any]] = (
        {"parse_error_sources": [], "ambiguous": {}} if hold_enabled else None
    )
    rev = _build_edges(root, nodes, uniq, amb, blocked, unknown=unknown)
    dist, why = _closure(changed, rev, max(0, int(hops)))
    hold_unknown: List[str] = []
    unknown_edges_out: List[Dict[str, Any]] = []
    if hold_enabled and unknown is not None:
        closure_now = set(dist)
        hold_set: Set[str] = set()
        parse_sources = sorted(set(unknown.get("parse_error_sources", [])))
        for rel_p in parse_sources:
            if rel_p in node_set:
                hold_set.add(rel_p)
        amb_map: Dict[Tuple[str, str], str] = unknown.get("ambiguous", {})
        for (src_rel, tok) in sorted(amb_map):
            cands = amb.get(tok) or []
            if any(c in closure_now for c in cands) and src_rel in node_set:
                hold_set.add(src_rel)
        for rel_h in sorted(hold_set):
            if rel_h not in why:
                why[rel_h] = []
            entry = {"kind": "unknown_edge_hold", "via": ""}
            if entry not in why[rel_h]:
                why[rel_h].append(entry)
            if rel_h not in dist:
                dist[rel_h] = int(hops) + 1
        hold_unknown = sorted(hold_set)
        for rel_p in parse_sources:
            unknown_edges_out.append({
                "kind": "parse_error",
                "source": rel_p,
                "token": "",
                "candidates": [],
                "candidate_count": 0,
                "triggered": True,
                "held": rel_p in hold_set,
            })
        for (src_rel, tok) in sorted(amb_map):
            kind = amb_map[(src_rel, tok)]
            cands = sorted(amb.get(tok) or [])
            triggered = any(c in closure_now for c in cands)
            unknown_edges_out.append({
                "kind": kind,
                "source": src_rel,
                "token": tok,
                "candidates": cands[:10],
                "candidate_count": len(cands),
                "triggered": bool(triggered),
                "held": src_rel in hold_set,
            })

    valid, stale, rstats = _scan_receipts(root, node_set, current_sha, by_basename_all, blocked)

    universe = sorted(catalog)
    closure = set(dist)
    retest_catalog = sorted(u for u in universe if u in closure)
    skip_valid = sorted(u for u in universe if u not in closure and u in valid)
    skip_unverified = sorted(u for u in universe if u not in closure and u not in valid)
    skip_total = len(skip_valid) + len(skip_unverified)
    total_u = len(universe)
    estimated_skip_ratio = round(skip_total / total_u, 4) if total_u else 0.0
    skip_valid_ratio = round(len(skip_valid) / total_u, 4) if total_u else 0.0

    # 만료 목록: (a) 이미 SHA 가 어긋난 영수증 (b) 이번 변경으로 무효가 된 유효 영수증(물린 쪽만)
    #   · 바뀐 파일 자신에 현재 SHA 와 맞는 영수증이 있으면 그건 "변경 뒤 검증"이라 만료가 아니다 → fresh_receipt
    invalidated: List[Dict[str, Any]] = list(stale)
    for rel in sorted(closure):
        if rel in valid and dist.get(rel, 0) > 0:
            invalidated.append(
                {
                    "file": rel,
                    "reason": "dependency_changed",
                    "receipt_sha": valid[rel]["sha"],
                    "current_sha": current_sha.get(rel),
                    "run": valid[rel]["run"],
                    "ticket": valid[rel]["ticket"],
                }
            )
    invalidated.sort(key=lambda x: (str(x.get("file")), str(x.get("reason")), str(x.get("run"))))

    mesh_by_rel = _mesh_index(root, mesh_doc, node_set)

    retest_detail: List[Dict[str, Any]] = []
    for rel in sorted(closure, key=lambda r: (dist[r], r)):
        reasons = sorted({w["kind"] for w in why.get(rel, [])})
        vias = sorted({w["via"] for w in why.get(rel, []) if w.get("via")})
        rec = mesh_by_rel.get(rel) or {}
        retest_detail.append(
            {
                "file": rel,
                "hop": dist[rel],
                "reasons": reasons,
                "via": vias[:10],
                "in_catalog": rel in catalog,
                "in_mesh": bool(rec),
                "is_test": ("/tests/" in ("/" + rel) and os.path.basename(rel).startswith("test_")),
                "fresh_receipt": rel in valid,
            }
        )

    changed_detail = []
    for rel in changed:
        rec = mesh_by_rel.get(rel) or {}
        changed_detail.append(
            {
                "file": rel,
                "sha256": current_sha.get(rel),
                "exists": _is_file_safe(root / rel),
                "in_catalog": rel in catalog,
                "in_mesh": bool(rec),
                "fresh_receipt": rel in valid,
            }
        )

    # dependency_mesh 동시등장(co-occurrence) 참고치 — 재검사 대상에는 넣지 않는다
    mesh_adj: Dict[str, Set[str]] = collections.defaultdict(set)
    for rel, rec in mesh_by_rel.items():
        for a in rec.get("affected") or []:
            tgt_rels = by_basename_all.get(str(a)) or []
            if len(tgt_rels) == 1 and tgt_rels[0] != rel:
                mesh_adj[rel].add(tgt_rels[0])
                mesh_adj[tgt_rels[0]].add(rel)
    co_first: Set[str] = set()
    for c in changed:
        co_first |= mesh_adj.get(c, set())
    co_second: Set[str] = set()
    for x in co_first:
        co_second |= mesh_adj.get(x, set())
    co_second -= co_first
    co_second -= set(changed)
    mesh_cooccur = {
        "note": "dependency_mesh.affected 는 동시등장(co-occurrence)이라 정밀 의존이 아님 — 재검사 대상에서 제외(참고용)",
        "direct_count": len(co_first),
        "direct_in_universe": len(co_first & set(universe)),
        "hop2_count": len(co_second),
        "hop2_in_universe": len(co_second & set(universe)),
        "sample": sorted(co_first)[:12],
    }

    counts = {
        "universe_catalog": total_u,
        "disk_modules": len(mods),
        "extra_modules_not_in_catalog": len([m for m in mods if m not in catalog]),
        "tests_scanned": len(tests),
        "nodes_scanned": len(nodes),
        "changed": len(changed),
        "changed_blocked": len(blocked_changed),
        "retest_total": len(closure),
        "retest_in_universe": len(retest_catalog),
        "retest_changed_outside_universe": len([c for c in changed if c not in catalog]),
        "retest_tests": len([r for r in closure if "/tests/" in ("/" + r) and os.path.basename(r).startswith("test_")]),
        "skip_valid": len(skip_valid),
        "skip_unverified": len(skip_unverified),
        "skip_total": skip_total,
        "skip_valid_ratio": skip_valid_ratio,
        "invalidated_shas": len(invalidated),
        "changed_with_fresh_receipt": len([c for c in changed if c in valid]),
        "same_name_blocked": int(blocked.get("same_name_blocked", 0)),
        "parse_errors": int(blocked.get("parse_errors", 0)),
        "runs_total": rstats["runs_total"],
        "runs_adopted": rstats["runs_adopted"],
        "runs_bad": rstats["runs_bad"],
        "receipt_bindings_ok": rstats["bindings_ok"],
        "receipt_bindings_stale": rstats["bindings_stale"],
    }
    if hold_enabled and unknown is not None:
        counts["hold_unknown"] = len(hold_unknown)
        counts["unknown_edges"] = len(unknown_edges_out)
        counts["unknown_ambiguous_refs"] = len(unknown.get("ambiguous", {}))
        counts["unknown_parse_error_sources"] = len(set(unknown.get("parse_error_sources", [])))

    result = {
        "schema": SCHEMA,
        "version": VERSION,
        "generated_at": _now_iso(),
        "flag": ENV_FLAG,
        "scanner_source": SCANNER_SOURCE,
        "root": str(root),
        "hops": int(hops),
        "changed": changed,
        "invalidated_shas": invalidated,
        "retest_needed": sorted(closure),
        "skip_valid": skip_valid,
        "estimated_skip_ratio": estimated_skip_ratio,
        "counts": counts,
        "changed_detail": changed_detail,
        "blocked_changed": blocked_changed,
        "retest_detail": retest_detail,
        "mesh_cooccur_not_retested": mesh_cooccur,
        "same_name_blocked_examples": list(blocked.get("same_name_examples") or []),
        "skip_unverified_sample": skip_unverified[:12],
    }
    if hold_enabled and unknown is not None:
        result["unknown_hold_flag"] = "%s=1" % UNKNOWN_HOLD_ENV
        result["unknown_edges"] = unknown_edges_out[:120]
        result["unknown_edges_total"] = len(unknown_edges_out)
        result["hold_unknown"] = hold_unknown
    return result


# ────────────────────── 261231-699: 공간축(의존성·잠금·저장소) 통합 조회 ──────────────────────

_NAS_PATH_RE = re.compile(r"/mnt/nas_10tb[^\s'\"`)}>\\]*")
_DRIVE_REF_RE = re.compile(
    r"(?:gdrive:[^\s'\"`)}>\\]*|https?://drive\.google\.com[^\s'\"`)}>\\]*|/mnt/gdrive[^\s'\"`)}>\\]*)"
)
_HERMES_PATH_RE = re.compile(r"(?:~|/home/fred9303)/\.hermes/[^\s'\"`)}>\\]*")


def _collect_storage_refs(target_path: Path) -> Dict[str, Any]:
    """대상 파일 본문에서 NAS·구글드라이브·Hermes 저장소 경로 참조를 읽기 전용으로 추출한다."""
    if not _is_file_safe(target_path):
        return {
            "readable": False,
            "nas_paths": [],
            "nas_count": 0,
            "drive_refs": [],
            "drive_count": 0,
            "hermes_paths": [],
            "hermes_count": 0,
            "total_refs": 0,
        }
    try:
        with open(target_path, encoding="utf-8", errors="replace") as fh:
            text = fh.read(2 * 1024 * 1024)
    except OSError:
        return {
            "readable": False,
            "nas_paths": [],
            "nas_count": 0,
            "drive_refs": [],
            "drive_count": 0,
            "hermes_paths": [],
            "hermes_count": 0,
            "total_refs": 0,
        }
    nas_paths = sorted(set(_NAS_PATH_RE.findall(text)))
    drive_refs = sorted(set(_DRIVE_REF_RE.findall(text)))
    hermes_paths = sorted(set(_HERMES_PATH_RE.findall(text)))
    return {
        "readable": True,
        "nas_paths": nas_paths[:50],
        "nas_count": len(nas_paths),
        "drive_refs": drive_refs[:50],
        "drive_count": len(drive_refs),
        "hermes_paths": hermes_paths[:50],
        "hermes_count": len(hermes_paths),
        "total_refs": len(nas_paths) + len(drive_refs) + len(hermes_paths),
    }


def _collect_lock_summary(root: Path, target_path: Path, current_sha: Optional[str]) -> Dict[str, Any]:
    """대상 파일의 파일시스템 권한·보호 기준선·core_lock 이력/점유를 읽기 전용으로 요약한다."""
    exists = _is_file_safe(target_path)
    file_mode: Optional[str] = None
    is_readonly = False
    if exists:
        try:
            st_mode = os.stat(target_path).st_mode & 0o777
            file_mode = oct(st_mode)
            is_readonly = (st_mode & 0o222) == 0
        except OSError:
            pass

    cand_keys: Set[str] = {str(target_path), os.path.normpath(str(target_path))}
    try:
        cand_keys.add(str(target_path.resolve()))
    except OSError:
        pass

    in_baseline = False
    baseline_sha: Optional[str] = None
    baseline_match: Optional[bool] = None
    bp = root / "protected_core_hashes.json"
    if _is_file_safe(bp):
        try:
            bdoc = _load_json(bp)
            if isinstance(bdoc, dict):
                for k in cand_keys:
                    if k in bdoc:
                        in_baseline = True
                        baseline_sha = str(bdoc[k])
                        baseline_match = (current_sha == baseline_sha) if current_sha else None
                        break
        except Exception:
            pass

    last_event: Optional[Dict[str, Any]] = None
    lp = root / "state" / "core_lock_log.jsonl"
    if _is_file_safe(lp):
        try:
            with open(lp, encoding="utf-8", errors="replace") as fh:
                for line in fh:
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        rec = json.loads(line)
                    except Exception:
                        continue
                    if isinstance(rec, dict) and str(rec.get("file") or "") in cand_keys:
                        last_event = {
                            "action": rec.get("action"),
                            "who": rec.get("who"),
                            "why": rec.get("why"),
                            "at": rec.get("at"),
                            "deadline": rec.get("deadline"),
                        }
        except OSError:
            pass
    currently_open = bool(last_event and last_event.get("action") == "unlock")

    reserved = False
    reservation: Optional[Dict[str, Any]] = None
    rp = root / "state" / "core_lock_reservations.json"
    if _is_file_safe(rp):
        try:
            rdoc = _load_json(rp)
            recs = rdoc.get("reservations") if isinstance(rdoc, dict) else None
            if isinstance(recs, dict):
                for k in cand_keys:
                    if k in recs and isinstance(recs[k], dict):
                        reserved = True
                        rr = recs[k]
                        reservation = {
                            "who": rr.get("who"),
                            "why": rr.get("why"),
                            "deadline": rr.get("deadline"),
                        }
                        break
        except Exception:
            pass

    return {
        "exists": exists,
        "file_mode": file_mode,
        "is_readonly": is_readonly,
        "in_protected_baseline": in_baseline,
        "baseline_sha256": baseline_sha,
        "current_sha256": current_sha,
        "baseline_match": baseline_match,
        "currently_open": currently_open,
        "last_event": last_event,
        "reserved": reserved,
        "reservation": reservation,
    }


def _collect_stale_summary(root: Path, rel: str, target_path: Path) -> Dict[str, Any]:
    """auto_asset_index.json 의 STALE 상태를 읽기 전용으로 조회한다(쓰기·덮어쓰기 0)."""
    if os.environ.get("STALE_PROPAGATE_V1", "1").strip().lower() in ("0", "false", "off", "no"):
        return {
            "stale": False,
            "status": "STALE_DISABLED",
            "label": None,
            "event_at": None,
            "observed_at": None,
            "sources": [],
            "is_changed_source": False,
            "index_found": False,
            "read_only": True,
        }
    idx_path = root / "data" / "auto_asset_index.json"
    if not _is_file_safe(idx_path):
        return {
            "stale": False,
            "status": "UNKNOWN",
            "label": None,
            "event_at": None,
            "observed_at": None,
            "sources": [],
            "is_changed_source": False,
            "index_found": False,
            "read_only": True,
        }
    try:
        doc = _load_json(idx_path)
    except Exception:
        doc = None
    if not isinstance(doc, dict):
        return {
            "stale": False,
            "status": "UNKNOWN",
            "label": None,
            "event_at": None,
            "observed_at": None,
            "sources": [],
            "is_changed_source": False,
            "index_found": False,
            "read_only": True,
        }
    base = target_path.name
    sp = doc.get("stale_propagate") if isinstance(doc.get("stale_propagate"), dict) else {}
    is_stale = False
    label = None
    ev_at = None
    obs_at = None
    sources: Set[str] = set()
    is_changed = False
    for cs in sp.get("changed_sources") or []:
        if not isinstance(cs, dict):
            continue
        cpath = str(cs.get("path") or "")
        cname = str(cs.get("name") or "")
        if rel in cpath or cname in (rel, base):
            is_changed = True
            ev_at = ev_at or cs.get("event_at")
            obs_at = obs_at or cs.get("observed_at")
    for dep in sp.get("stale_dependents") or []:
        if isinstance(dep, dict) and str(dep.get("path") or "") in (rel, base):
            is_stale = True
            label = label or dep.get("label")
            ev_at = ev_at or dep.get("event_at")
            obs_at = obs_at or dep.get("observed_at")
            sources.add(str(dep.get("reason") or "dependency_graph"))
    for sdoc in sp.get("stale_docs") or []:
        if isinstance(sdoc, dict) and str(sdoc.get("name") or "") in (rel, base):
            is_stale = True
            label = label or sdoc.get("label")
            ev_at = ev_at or sdoc.get("event_at")
            obs_at = obs_at or sdoc.get("observed_at")
            sources.add(str(sdoc.get("reason") or "stale_docs"))
    for it in doc.get("items") or []:
        if not isinstance(it, dict) or not it.get("stale"):
            continue
        ipath = str(it.get("path") or "")
        iname = str(it.get("name") or "")
        if rel in ipath or iname in (rel, base):
            is_stale = True
            label = label or it.get("stale_label")
            ev_at = ev_at or it.get("stale_event_at")
            obs_at = obs_at or it.get("stale_observed_at")
            for s in it.get("stale_sources") or []:
                sources.add(str(s))
    if is_stale:
        ev_at = ev_at or sp.get("event_at")
        obs_at = obs_at or sp.get("observed_at")
    return {
        "stale": is_stale,
        "status": "STALE" if is_stale else "FRESH",
        "label": label if is_stale else None,
        "event_at": ev_at,
        "observed_at": obs_at,
        "sources": sorted(sources),
        "is_changed_source": is_changed,
        "index_found": True,
        "read_only": True,
    }


def run_space_view(root: Path, target_raw: str, hops: int = DEFAULT_HOPS) -> Dict[str, Any]:
    """대상 파일 1개의 공간축(의존성·잠금·저장소 경로 참조)을 한 번에 반환하는 읽기 전용 창구."""
    if not _space_view_enabled():
        return {
            "schema": SPACE_VIEW_SCHEMA,
            "version": VERSION,
            "ok": True,
            "read_only": True,
            "status": "SPACE_VIEW_DISABLED",
            "flag": "%s=0" % SPACE_VIEW_ENV,
            "target": target_raw,
        }

    root = Path(root)
    gate_res = run_gate(root, [target_raw], hops=hops)
    changed_list = gate_res.get("changed") or []
    if not changed_list:
        return {
            "schema": SPACE_VIEW_SCHEMA,
            "version": VERSION,
            "generated_at": _now_iso(),
            "ok": False,
            "read_only": True,
            "flag": "%s=1" % SPACE_VIEW_ENV,
            "root": str(root),
            "target": target_raw,
            "error": "target_unresolved",
            "blocked_changed": gate_res.get("blocked_changed") or [],
        }

    rel = changed_list[0]
    target_path = root / rel
    changed_detail = (gate_res.get("changed_detail") or [{}])[0]
    current_sha = changed_detail.get("sha256")
    retest_needed = gate_res.get("retest_needed") or []
    dependents = [r for r in retest_needed if r != rel]

    mesh_summary: Dict[str, Any] = {
        "in_mesh": bool(changed_detail.get("in_mesh")),
        "kind": None,
        "score": None,
        "tickets_count": 0,
        "tickets_sample": [],
        "active_tickets": [],
        "affected_count": 0,
        "affected_sample": [],
    }
    mp = root / "state" / "dependency_mesh.json"
    if _is_file_safe(mp):
        try:
            mesh_doc = _load_json(mp)
            idx = _mesh_index(root, mesh_doc, {rel})
            rec = idx.get(rel) or {}
            if rec:
                tickets = list(rec.get("tickets") or [])
                affected = list(rec.get("affected") or [])
                mesh_summary = {
                    "in_mesh": True,
                    "kind": rec.get("kind"),
                    "score": rec.get("score"),
                    "tickets_count": len(tickets),
                    "tickets_sample": tickets[:10],
                    "active_tickets": list(rec.get("active_tickets") or [])[:10],
                    "affected_count": len(affected),
                    "affected_sample": affected[:12],
                }
        except Exception:
            pass

    return {
        "schema": SPACE_VIEW_SCHEMA,
        "version": VERSION,
        "generated_at": _now_iso(),
        "ok": True,
        "read_only": True,
        "flag": "%s=1" % SPACE_VIEW_ENV,
        "root": str(root),
        "target": rel,
        "target_abs": str(target_path),
        "hops": int(hops),
        "dependency": {
            "in_catalog": bool(changed_detail.get("in_catalog")),
            "retest_needed": retest_needed,
            "retest_count": len(retest_needed),
            "dependents": dependents,
            "dependents_count": len(dependents),
            "hold_unknown": gate_res.get("hold_unknown") or [],
            "mesh": mesh_summary,
        },
        "lock": _collect_lock_summary(root, target_path, current_sha),
        "storage": _collect_storage_refs(target_path),
        "stale": _collect_stale_summary(root, rel, target_path),
    }


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="부품 변경 영향지도 + 검증 유효기간(재검사 최소화) 게이트")
    parser.add_argument("files", nargs="*", help="바뀐 파일(경로 또는 유일 베이스명)")
    parser.add_argument("--changed", action="append", default=[], help="바뀐 파일(반복·쉼표 허용)")
    parser.add_argument("--root", default=DEFAULT_ROOT, help="hermes root (기본 ~/.hermes)")
    parser.add_argument("--hops", type=int, default=DEFAULT_HOPS, help="전파 홉 수(기본 2)")
    parser.add_argument("--out", default="", help="결과 JSON 원자 저장 경로(선택)")
    parser.add_argument("--print", dest="print_out", default="1", help="stdout 출력(기본 1)")
    parser.add_argument("--space-view", action="store_true", help="대상 파일 1개의 공간축(의존성·잠금·저장소) 통합 읽기 전용 조회 (끄기: SPACE_VIEW_V1=0)")
    parser.add_argument("--selftest", action="store_true", help="격리 임시 폴더 자기시험(모호 간선 보류·롤백·공간축)")
    args = parser.parse_args(argv)

    if args.selftest:
        ok, summary = run_selftest()
        print(json.dumps(summary, ensure_ascii=False, indent=2))
        return 0 if ok else 1

    if not _env_enabled():
        print(
            json.dumps(
                {"schema": SCHEMA, "version": VERSION, "status": "ROLLBACK_SAFE_STOP", "ok": True, "flag": "%s=0" % ENV_FLAG},
                ensure_ascii=False,
            )
        )
        return 0

    changed_raw: List[str] = list(args.files) + list(args.changed)
    if not any(str(x).strip() for x in changed_raw):
        parser.error("바뀐 파일(--changed 또는 위치 인자)이 필요합니다")

    root = Path(os.path.expanduser(args.root))
    out: Optional[Path] = None
    if args.out:
        out = Path(os.path.expanduser(args.out))
        if not _out_path_allowed(out, root):
            print(json.dumps({"ok": False, "error": "out path rejected (정본 또는 state/work_core_runs 덮기 금지 · .json 만)"}, ensure_ascii=False))
            return 2

    if args.space_view:
        targets = [one.strip() for raw in changed_raw for one in str(raw).split(",") if one.strip()]
        result = run_space_view(root, targets[0], hops=args.hops)
    else:
        result = run_gate(root, changed_raw, hops=args.hops)
    if out is not None:
        _atomic_write_json(out, result)
    if str(args.print_out).strip().lower() not in ("0", "false", "off", "no"):
        print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result.get("ok", True) else 1


# ────────────────────────────── 내장 셀프테스트 ──────────────────────────────

def run_selftest() -> Tuple[bool, Dict[str, Any]]:
    """격리 임시 root만 사용. 모호 간선 보류(fail-closed)와 =0 롤백을 확인한다."""
    cases: List[Dict[str, Any]] = []
    prev_hold = os.environ.get(UNKNOWN_HOLD_ENV)
    prev_flag = os.environ.get(ENV_FLAG)

    def _fixture(td: Path) -> Path:
        root = td / "hermes"
        for d in ("scripts/zr_modules", "state/work_core_runs"):
            (root / d).mkdir(parents=True, exist_ok=True)
        files = {
            "scripts/a.py": "VALUE = 1\n",
            "scripts/dup.py": "DUP = 1\n",
            "scripts/zr_modules/dup.py": "DUP = 2\n",
            "scripts/b.py": "import dup\n\ndef get():\n    return 1\n",
            "scripts/c.py": "from b import get\n",
            "scripts/broken.py": "def broken(:\n",
        }
        for rel, text in files.items():
            p = root / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(text, encoding="utf-8")
        catalog = {rel: {"name": os.path.basename(rel), "role": "satellite"} for rel in files}
        (root / "state" / "library_catalog_v1.json").write_text(
            json.dumps({"entries": catalog}, ensure_ascii=False), encoding="utf-8")
        (root / "state" / "dependency_mesh.json").write_text(
            json.dumps({"files": {}}, ensure_ascii=False), encoding="utf-8")
        return root

    def _with_env(hold: Optional[str], fn: Any) -> Any:
        try:
            if hold is None:
                os.environ.pop(UNKNOWN_HOLD_ENV, None)
            else:
                os.environ[UNKNOWN_HOLD_ENV] = hold
            os.environ[ENV_FLAG] = "1"
            return fn()
        finally:
            if prev_hold is None:
                os.environ.pop(UNKNOWN_HOLD_ENV, None)
            else:
                os.environ[UNKNOWN_HOLD_ENV] = prev_hold
            if prev_flag is None:
                os.environ.pop(ENV_FLAG, None)
            else:
                os.environ[ENV_FLAG] = prev_flag

    def t_ambiguous_edge_held() -> Tuple[bool, str]:
        def run() -> Any:
            with tempfile.TemporaryDirectory() as td:
                root = _fixture(Path(td))
                r = run_gate(root, ["scripts/dup.py"], hops=1)
                ue = r.get("unknown_edges") or []
                hit = [x for x in ue if x.get("source") == "scripts/b.py" and x.get("kind") == "ambiguous_import"]
                pe = [x for x in ue if x.get("kind") == "parse_error" and x.get("source") == "scripts/broken.py"]
                ok = (
                    "scripts/b.py" in (r.get("retest_needed") or [])
                    and "scripts/b.py" in (r.get("hold_unknown") or [])
                    and "scripts/broken.py" in (r.get("retest_needed") or [])
                    and "scripts/broken.py" in (r.get("hold_unknown") or [])
                    and bool(hit) and hit[0].get("triggered") is True and hit[0].get("held") is True
                    and hit[0].get("candidates") == ["scripts/dup.py", "scripts/zr_modules/dup.py"]
                    and bool(pe) and pe[0].get("held") is True
                )
                return ok, f"retest={r.get('retest_needed')} hold={r.get('hold_unknown')} ue={len(ue)}"
        return _with_env(None, run)

    def t_ambiguous_edge_not_triggered() -> Tuple[bool, str]:
        def run() -> Any:
            with tempfile.TemporaryDirectory() as td:
                root = _fixture(Path(td))
                r = run_gate(root, ["scripts/c.py"], hops=1)
                ue = r.get("unknown_edges") or []
                hit = [x for x in ue if x.get("source") == "scripts/b.py" and x.get("kind") == "ambiguous_import"]
                ok = (
                    "scripts/b.py" not in (r.get("retest_needed") or [])
                    and "scripts/broken.py" in (r.get("hold_unknown") or [])
                    and bool(hit) and hit[0].get("triggered") is False and hit[0].get("held") is False
                )
                return ok, f"hold={r.get('hold_unknown')} hit={hit[:1]}"
        return _with_env(None, run)

    def t_rollback_flag_off() -> Tuple[bool, str]:
        def run() -> Any:
            with tempfile.TemporaryDirectory() as td:
                root = _fixture(Path(td))
                r = run_gate(root, ["scripts/dup.py"], hops=1)
                ok = (
                    "unknown_edges" not in r and "hold_unknown" not in r
                    and "scripts/b.py" not in (r.get("retest_needed") or [])
                    and "scripts/broken.py" not in (r.get("retest_needed") or [])
                    and "scripts/dup.py" in (r.get("retest_needed") or [])
                )
                return ok, f"retest={r.get('retest_needed')} keys_absent={'unknown_edges' not in r}"
        return _with_env("0", run)

    def t_space_view_summary() -> Tuple[bool, str]:
        prev_sv = os.environ.get(SPACE_VIEW_ENV)
        try:
            os.environ.pop(SPACE_VIEW_ENV, None)
            with tempfile.TemporaryDirectory() as td:
                root = _fixture(Path(td))
                (root / "scripts" / "b.py").write_text(
                    'import dup\nNAS = "/mnt/nas_10tb/hermes/sample.md"\nDRV = "gdrive:hermes/bak"\nHER = "~/.hermes/state/x.json"\n\ndef get():\n    return 1\n',
                    encoding="utf-8",
                )
                b_sha = _sha256_file(root / "scripts" / "b.py")
                (root / "protected_core_hashes.json").write_text(
                    json.dumps({str(root / "scripts" / "b.py"): b_sha}, ensure_ascii=False),
                    encoding="utf-8",
                )
                r = run_space_view(root, "scripts/b.py", hops=1)
                ok = (
                    r.get("ok") is True
                    and r.get("read_only") is True
                    and (r.get("dependency") or {}).get("dependents_count", 0) >= 1
                    and (r.get("lock") or {}).get("in_protected_baseline") is True
                    and (r.get("lock") or {}).get("baseline_match") is True
                    and (r.get("storage") or {}).get("nas_count", 0) >= 1
                    and (r.get("storage") or {}).get("drive_count", 0) >= 1
                    and (r.get("storage") or {}).get("hermes_count", 0) >= 1
                )
                return ok, f"deps={(r.get('dependency') or {}).get('dependents_count')} lock={(r.get('lock') or {}).get('baseline_match')} stor={(r.get('storage') or {}).get('total_refs')}"
        finally:
            if prev_sv is None:
                os.environ.pop(SPACE_VIEW_ENV, None)
            else:
                os.environ[SPACE_VIEW_ENV] = prev_sv

    def t_space_view_flag_off() -> Tuple[bool, str]:
        prev_sv = os.environ.get(SPACE_VIEW_ENV)
        try:
            os.environ[SPACE_VIEW_ENV] = "0"
            with tempfile.TemporaryDirectory() as td:
                root = _fixture(Path(td))
                r = run_space_view(root, "scripts/b.py", hops=1)
                ok = r.get("ok") is True and r.get("status") == "SPACE_VIEW_DISABLED"
                return ok, f"status={r.get('status')}"
        finally:
            if prev_sv is None:
                os.environ.pop(SPACE_VIEW_ENV, None)
            else:
                os.environ[SPACE_VIEW_ENV] = prev_sv

    for name, fn in (
        ("pos_ambiguous_edge_held", t_ambiguous_edge_held),
        ("pos_ambiguous_edge_not_triggered", t_ambiguous_edge_not_triggered),
        ("neg_rollback_flag_off", t_rollback_flag_off),
        ("pos_space_view_summary", t_space_view_summary),
        ("neg_space_view_flag_off", t_space_view_flag_off),
    ):
        try:
            ok, detail = fn()
            cases.append({"case": name, "passed": bool(ok), "detail": str(detail)[:300]})
        except Exception as exc:  # noqa: BLE001
            cases.append({"case": name, "passed": False, "detail": "exception: %s" % exc})
    passed = sum(1 for c in cases if c["passed"])
    failed = len(cases) - passed
    summary = {
        "ok": failed == 0,
        "module": "impact_valid_gate.py",
        "flag": "%s=1" % UNKNOWN_HOLD_ENV,
        "total": len(cases),
        "passed": passed,
        "failed": failed,
        "cases": cases,
    }
    return failed == 0, summary


if __name__ == "__main__":
    raise SystemExit(main())
