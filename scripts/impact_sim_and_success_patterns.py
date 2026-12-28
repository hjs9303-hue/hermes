#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""impact_sim_and_success_patterns.py — 24+39번: 변경 영향 시뮬레이터 + 성공 조건 자동 추출기 (0원 · 읽기 전용)

24번 — 대규모 변경 영향 시뮬레이터 (dry-run)
  파일/규칙을 크게 바꾸기 전에 "어느 파일·타이머·검사기·티켓이 흔들리나?"를 실행 없이
  미리 시뮬레이션한다.
  · simulate_change(targets, root=None, hops=2)
      -> 대상마다: 보호파일 여부(tier·사유·경보), 호출자(1홉 직접 / 2홉 전파),
         타이머·검사기·시험 분류, 연관 티켓/조사지도(dependency_mesh), 재검사 대상 수,
         권장 위험도(HIGH/MEDIUM/LOW · 점수 · 사유), 롤백 필요 여부, 검수 단수.
      -> 기존 `impact_valid_gate.py`(엄격 SHA 결속·AST 의존 간선·_closure·_scan_receipts)와
         `dependency_mesh.json`(신원·티켓·동시등장 참고)을 그대로 재사용한다.
  · 보호파일 기준선(읽기 전용): `protected_core_hashes.json`(core_lock 기준선),
      `state/hub_guard_baseline.json`(허브 잠금), 디스크 읽기 전용 모드(쓰기 비트 0).

39번 — 성공 조건 자동 추출기
  과거 `state/work_core_runs/run_*.json` 영수증에서 "어떤 조건/조합이 성공률이 높았나?"를
  0원으로 추출한다.
  · extract_success_patterns(receipts, top=5, min_support=3)
      -> 성공(verify.ok is True) vs 실패(verify.ok is False) 비교.
      -> 성공률 높은 조건 Top 5(계열 중복 제거 · 표본 수·성공률·기준선 대비 lift·빼면 얼마인지)
         + 그 조건들의 교집합 best_combo(조합) + 실패 잦은 원인/경고 패턴 Top 5.

안전:
  · 순수 Python stdlib · 네트워크 0 · LLM 0 · delete=0 · 새 데몬/타이머/DB 0
  · 읽기 전용: 정본 파일을 하나도 쓰지 않는다. --out 을 준 경우에만 원자 저장(정본·state/work_core_runs 거부).
  · 1초 롤백: IMPACT_SIM_SUCCESS_V1=0 → 아무것도 읽지 않고 ROLLBACK_SAFE_STOP JSON, rc=0

CLI:
  python3 impact_sim_and_success_patterns.py simulate queue_board.py free_preflight.py [--hops 2] [--out FILE]
  python3 impact_sim_and_success_patterns.py patterns [--runs-dir DIR] [--top 5] [--min-support 3] [--out FILE]
  python3 impact_sim_and_success_patterns.py all queue_board.py free_preflight.py [--out FILE]
  python3 impact_sim_and_success_patterns.py status
  python3 impact_sim_and_success_patterns.py --meta
  IMPACT_SIM_SUCCESS_V1=0 python3 impact_sim_and_success_patterns.py simulate queue_board.py   # 롤백: skipped JSON, rc=0
"""
from __future__ import annotations

import argparse
import collections
import datetime as dt
import importlib.util
import json
import math
import os
import re
import sys
import tempfile
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

VERSION = "1.0.0"
MODULE_NAME = "impact_sim_and_success_patterns.py"
SCHEMA_SIM = "impact_sim.v1"
SCHEMA_PAT = "success_patterns.v1"
ROLLBACK_ENV = "IMPACT_SIM_SUCCESS_V1"
DEFAULT_ROOT = "/home/fred9303/.hermes"
DEFAULT_HOPS = 2

# 이 스크립트가 --out 으로 절대 덮지 않는 정본 파일명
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
    "protected_core_hashes.json",
    "hub_guard_baseline.json",
    "core_lock_reservations.json",
    "waste_guard_3rules.txt",
}

# 이름으로 분류하는 파일 버킷(참고용 — 재검사 대상은 impact_valid_gate 와 동일한 closure)
TEST_PATH_RE = re.compile(r"(^|/)tests?/test_[^/]*\.py$", re.I)
TIMER_NAME_RE = re.compile(r"(timer|cron|schedul|nightly|hourly|daily_|watcher|watchdog|hub_core038)", re.I)
GATE_NAME_RE = re.compile(r"(gate|check|verify|guard|scan|audit|lint|ratchet|preflight|sentinel)", re.I)

# ───────────────────────── 공통 유틸 ─────────────────────────


def _env_enabled() -> bool:
    return os.environ.get(ROLLBACK_ENV, "1").strip().lower() not in ("0", "false", "off", "no", "")


def _now_iso() -> str:
    return dt.datetime.now().astimezone().replace(microsecond=0).isoformat()


def _load_json(path: Path) -> Any:
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def _safe_load_json(path: Path, default: Any = None) -> Any:
    try:
        return _load_json(path)
    except Exception:
        return default


def _sha256_file(path: Path) -> Optional[str]:
    try:
        import hashlib

        h = hashlib.sha256()
        with open(path, "rb") as fh:
            for chunk in iter(lambda: fh.read(1 << 20), b""):
                h.update(chunk)
        return h.hexdigest()
    except OSError:
        return None


def _norm_rel(root: Path, raw: str) -> Optional[str]:
    """절대경로 → root 기준 rel(posix). root 밖이면 None."""
    ap = os.path.normpath(str(raw))
    root_str = str(root.resolve())
    if ap == root_str:
        return None
    if ap.startswith(root_str + os.sep):
        return os.path.relpath(ap, root_str).replace(os.sep, "/")
    return None


def _atomic_write_json(path: Path, payload: Any) -> None:
    parent = path.parent
    parent.mkdir(parents=True, exist_ok=True)
    data = (json.dumps(payload, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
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
        if tmp_path is not None and os.path.exists(tmp_path):
            try:
                os.replace(tmp_path, str(parent / (".%s.aborted" % path.name)))
            except OSError:
                pass


def _out_path_allowed(out: Path, root: Path) -> Tuple[bool, str]:
    name = out.name
    if name in PROTECTED_OUT_NAMES:
        return False, "정본 파일명은 덮을 수 없음"
    if out.suffix != ".json":
        return False, ".json 만 허용"
    try:
        r = out.resolve()
        root_r = root.resolve()
        if str(r).startswith(str(root_r / "state" / "work_core_runs")):
            return False, "state/work_core_runs 안에는 쓰지 않음"
        if str(r) == str(root_r / "protected_core_hashes.json"):
            return False, "보호 기준선에는 쓰지 않음"
    except OSError:
        pass
    return True, ""


# ───────────────────────── impact_valid_gate 재사용 로더 ─────────────────────────


def _load_ivg(root: Path) -> Tuple[Optional[Any], str, str]:
    """기존 impact_valid_gate.py 를 읽어 모듈로 재사용한다(수정 0).

    탐색 순서: root/scripts/impact_valid_gate.py → 이 스크립트 옆 → sys.path.
    반환: (module|None, 경로, 비고)
    """
    candidates: List[Path] = [root / "scripts" / "impact_valid_gate.py"]
    try:
        candidates.append(Path(__file__).resolve().parent / "impact_valid_gate.py")
    except Exception:
        pass
    for p in candidates:
        try:
            if not p.is_file():
                continue
            spec = importlib.util.spec_from_file_location("impact_valid_gate_reuse", str(p))
            if spec is None or spec.loader is None:
                continue
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)  # type: ignore[union-attr]
            if all(hasattr(mod, a) for a in ("_collect_nodes", "_resolve_changed", "_build_edges", "_closure", "_scan_receipts")):
                return mod, str(p), "reuse_internal_engine"
        except Exception:
            continue
    return None, "", "impact_valid_gate_unavailable"


# ───────────────────────── 보호파일 기준선 ─────────────────────────


def _protected_index(root: Path) -> Dict[str, Dict[str, Any]]:
    """보호파일 기준선(읽기 전용) → {rel: {sources: [...]}}.

    · protected_core_hashes.json  — core_lock 기준선 (절대경로 → sha256)
    · state/hub_guard_baseline.json — 공용 허브 잠금 (files{} → path)
    """
    idx: Dict[str, Dict[str, Any]] = {}

    def _add(rel: Optional[str], source: str, extra: Optional[Dict[str, Any]] = None) -> None:
        if not rel:
            return
        rec = idx.setdefault(rel, {"sources": [], "baseline_sha": None})
        if source not in rec["sources"]:
            rec["sources"].append(source)
        if extra:
            rec.update({k: v for k, v in extra.items() if v is not None})

    p = root / "protected_core_hashes.json"
    doc = _safe_load_json(p, None)
    if isinstance(doc, dict):
        for ap, sha in doc.items():
            if isinstance(sha, str):
                _add(_norm_rel(root, str(ap)), "protected_core_hashes", {"baseline_sha": sha})

    hp = root / "state" / "hub_guard_baseline.json"
    hdoc = _safe_load_json(hp, None)
    if isinstance(hdoc, dict):
        files = hdoc.get("files")
        if isinstance(files, dict):
            for _k, rec in files.items():
                if isinstance(rec, dict):
                    ap = rec.get("path") or rec.get("abs_path") or ""
                    _add(_norm_rel(root, str(ap)) if ap else None, "hub_guard_baseline", {"baseline_sha": rec.get("sha256")})
    return idx


def _protected_state(root: Path, rel: str, pidx: Dict[str, Dict[str, Any]]) -> Dict[str, Any]:
    sources: List[str] = []
    baseline_sha: Optional[str] = None
    rec = pidx.get(rel)
    if rec:
        sources.extend(rec.get("sources") or [])
        baseline_sha = rec.get("baseline_sha")
    try:
        st = os.stat(root / rel)
        mode = st.st_mode & 0o777
        if (st.st_mode & 0o222) == 0:
            sources.append("readonly_%o" % mode)
    except OSError:
        pass

    if "protected_core_hashes" in sources:
        tier = "CORE_LOCK"
    elif "hub_guard_baseline" in sources:
        tier = "HUB_GUARD"
    elif any(s.startswith("readonly_") for s in sources):
        tier = "READONLY_LOCK"
    else:
        tier = "NONE"
    is_protected = tier != "NONE"
    alert = ""
    if is_protected:
        alert = (
            "보호파일 — core_lock.py unlock(사유·시간 기록) 절차 없이 직접 수정 금지. "
            "수정 시: 잠금 해제 → 백업/해시 기록 → 수정 → 격리시험 → relock(core_lock 기준선 갱신)"
        )
    return {
        "is_protected": is_protected,
        "tier": tier,
        "sources": sorted(set(sources)),
        "baseline_sha": baseline_sha,
        "alert": alert,
    }


# ───────────────────────── 24번: 변경 영향 시뮬레이터 ─────────────────────────


def _grade_risk(
    retest_in_universe: int,
    universe: int,
    direct_callers: int,
    is_protected: bool,
    tests_affected: int,
    gates_affected: int,
    timers_affected: int,
    protected_in_scope: List[str],
) -> Dict[str, Any]:
    score = 0
    reasons: List[str] = []
    ratio = (retest_in_universe / universe) if universe else 0.0
    if is_protected:
        score += 55
        reasons.append("보호파일 수정(잠금 444/기준선)")
    if ratio >= 0.25:
        score += 30
        reasons.append("재검사 비율 %.1f%%(≥25%%)" % (ratio * 100))
    elif ratio >= 0.05:
        score += 18
        reasons.append("재검사 비율 %.1f%%(≥5%%)" % (ratio * 100))
    elif ratio >= 0.01:
        score += 8
        reasons.append("재검사 비율 %.1f%%(≥1%%)" % (ratio * 100))
    elif retest_in_universe > 0:
        score += 3
    if retest_in_universe >= 100:
        score += 12
        reasons.append("카탈로그 재검사 %d개(≥100)" % retest_in_universe)
    elif retest_in_universe >= 25:
        score += 6
        reasons.append("카탈로그 재검사 %d개(≥25)" % retest_in_universe)
    if direct_callers >= 100:
        score += 10
        reasons.append("직접 호출자 %d개(≥100)" % direct_callers)
    elif direct_callers >= 20:
        score += 5
        reasons.append("직접 호출자 %d개(≥20)" % direct_callers)
    elif direct_callers >= 5:
        score += 2
    if tests_affected >= 5:
        score += 5
        reasons.append("시험 %d개 물림(≥5)" % tests_affected)
    if gates_affected >= 3:
        score += 3
        reasons.append("검사기 %d개 물림(≥3)" % gates_affected)
    elif gates_affected >= 1:
        score += 1
    if timers_affected >= 1:
        score += 2
        reasons.append("타이머 %d개 물림" % timers_affected)
    if protected_in_scope:
        score += 10
        reasons.append("영향권에 다른 보호파일 %d개(%s)" % (len(protected_in_scope), ", ".join(protected_in_scope[:3])))

    if score >= 55:
        level = "HIGH"
    elif score >= 20:
        level = "MEDIUM"
    else:
        level = "LOW"

    review_tier = {
        "HIGH": "3단 — core_lock 해제/백업 → 격리시험 → 원복 해시 기록 후 재검증",
        "MEDIUM": "2단 — 격리시험 + py_compile/gitleaks + 물린 시험 재실행",
        "LOW": "1단 — py_compile + gitleaks(변경 파일만)",
    }[level]
    rollback_needed = level == "HIGH"
    rollback_advice = {
        "HIGH": "필수: 수정 전 원본 백업 + 해시 기록, 실패 시 즉시 원복(core_lock relock 절차 포함)",
        "MEDIUM": "권장: 백업 사본 1개(또는 git diff) 확보 후 진행",
        "LOW": "불필요: 변경 파일 SHA 1줄 기록이면 충분",
    }[level]
    return {
        "level": level,
        "score": score,
        "reasons": reasons,
        "review_tier": review_tier,
        "rollback_needed": rollback_needed,
        "rollback_advice": rollback_advice,
    }


def _bucket_of(rel: str) -> str:
    if TEST_PATH_RE.search(rel) or ("/tests/" in ("/" + rel) and os.path.basename(rel).startswith("test_")):
        return "test"
    base = os.path.basename(rel).lower()
    if TIMER_NAME_RE.search(base):
        return "timer"
    if GATE_NAME_RE.search(base):
        return "gate"
    return "other"


def _empty_target_result(rel: str, raw: str) -> Dict[str, Any]:
    return {
        "input": raw,
        "file": rel,
        "exists": False,
        "sha256": None,
        "protected": {"is_protected": False, "tier": "NONE", "sources": [], "baseline_sha": None, "alert": ""},
        "in_catalog": False,
        "in_mesh": False,
        "mesh": {"tickets_total": 0, "active_tickets": [], "active_count": 0, "maps_count": 0, "recipes_count": 0,
                 "cooccur_direct": 0, "cooccur_sample": []},
        "impact": {
            "retest_total": 0, "retest_in_universe": 0, "universe": 0, "retest_ratio": 0.0,
            "callers_direct": 0, "callers_direct_sample": [], "callers_hop2": 0,
            "tests_affected": 0, "tests_sample": [],
            "gates_affected": 0, "gates_sample": [], "timers_affected": 0, "timers_sample": [], "other_affected": 0,
            "by_reason": {"import": 0, "dynamic_ref": 0, "test_ref": 0},
            "protected_in_scope": [],
            "receipts": {"self_valid_receipt": False, "dependent_valid_receipts": 0, "total_valid_receipts_affected": 0},
        },
        "risk": _grade_risk(0, 0, 0, False, 0, 0, 0, []),
    }


def simulate_change(targets: Any, root: Optional[Any] = None, hops: int = DEFAULT_HOPS) -> Dict[str, Any]:
    """변경 전 영향 시뮬레이션(dry-run · 읽기 전용).

    targets: 파일 경로/이름 문자열 목록(또는 쉼표 포함 문자열 하나).
    """
    base = {
        "schema": SCHEMA_SIM,
        "version": VERSION,
        "flag": ROLLBACK_ENV,
        "generated_at": _now_iso(),
        "hops": int(hops),
    }
    if not _env_enabled():
        base.update({"status": "ROLLBACK_SAFE_STOP", "ok": True, "skipped": True, "read_files": 0})
        return base

    root_path = Path(os.path.expanduser(str(root if root else DEFAULT_ROOT)))

    # 입력 정규화
    raw_list: List[str] = []
    if targets is None:
        raw_list = []
    elif isinstance(targets, str):
        raw_list = [x.strip() for x in targets.split(",") if x.strip()]
    else:
        for t in targets:
            if t is None:
                continue
            for one in str(t).split(","):
                one = one.strip()
                if one:
                    raw_list.append(one)

    base["root"] = str(root_path)
    if not raw_list:
        base.update({"status": "EMPTY_TARGETS", "ok": True, "targets": [], "blocked": [],
                     "summary": {"targets_requested": 0, "targets_resolved": 0, "highest_risk": "NONE",
                                 "rollback_needed": False, "union_retest": 0, "protected_targets": [], "warnings": []}})
        return base

    state = root_path / "state"
    catalog_doc = _safe_load_json(state / "library_catalog_v1.json", {})
    catalog = catalog_doc.get("entries") if isinstance(catalog_doc, dict) else {}
    if not isinstance(catalog, dict):
        catalog = {}
    mesh_doc = _safe_load_json(state / "dependency_mesh.json", {})
    if not isinstance(mesh_doc, dict):
        mesh_doc = {}

    ivg, ivg_path, ivg_src = _load_ivg(root_path)
    base["source"] = {
        "impact_valid_gate": {"loaded": ivg is not None, "path": ivg_path, "mode": ivg_src,
                              "version": getattr(ivg, "VERSION", None) if ivg is not None else None},
        "catalog_entries": len(catalog),
        "mesh_generated_at": mesh_doc.get("generated_at"),
        "ivg_scanner_source": getattr(ivg, "SCANNER_SOURCE", None) if ivg is not None else None,
    }
    if ivg is None:
        base.update({"status": "IMPACT_VALID_GATE_UNAVAILABLE", "ok": False, "targets": [], "blocked": [],
                     "error": "impact_valid_gate.py 를 찾지 못했습니다(재사용 불가)"})
        return base

    nodes, _mods, _tests = ivg._collect_nodes(root_path, catalog)
    node_set = set(nodes)

    # 변경 대상 해석(동명 모호는 차단 — impact_valid_gate 와 같은 규칙)
    by_basename_all: Dict[str, List[str]] = collections.defaultdict(list)
    for r in nodes:
        by_basename_all[os.path.basename(r)].append(r)

    resolved: List[Tuple[str, str]] = []
    blocked: List[Dict[str, str]] = []
    seen_targets: Dict[str, str] = {}
    for one in raw_list:
        rel, err = ivg._resolve_changed(one, root_path, node_set, by_basename_all)
        if rel is None:
            blocked.append({"input": one, "reason": err or "unresolved"})
            continue
        if err == "missing" and not (root_path / rel).is_file():
            blocked.append({"input": one, "reason": "missing"})
            continue
        if rel not in node_set:
            node_set.add(rel)
            nodes.append(rel)
            by_basename_all[os.path.basename(rel)].append(rel)
        if rel not in seen_targets:
            seen_targets[rel] = one
            resolved.append((rel, one))

    nodes = sorted(node_set)
    if not resolved:
        base.update({"status": "NO_RESOLVED_TARGETS", "ok": False, "targets": [], "blocked": blocked,
                     "summary": {"targets_requested": len(raw_list), "targets_resolved": 0, "highest_risk": "NONE",
                                 "rollback_needed": False, "union_retest": 0, "protected_targets": [], "warnings": []}})
        return base

    # stem 색인(동명 stem 은 이름 결속 금지)
    stems: Dict[str, List[str]] = collections.defaultdict(list)
    for r in nodes:
        stems[os.path.splitext(os.path.basename(r))[0]].append(r)
    amb: Dict[str, List[str]] = {s: v for s, v in stems.items() if len(v) > 1}
    uniq: Dict[str, str] = {s: v[0] for s, v in stems.items() if len(v) == 1}

    current_sha: Dict[str, Optional[str]] = {r: _sha256_file(root_path / r) for r in nodes}
    edge_blocked: Dict[str, Any] = {"same_name_blocked": 0, "same_name_examples": [], "parse_errors": 0}
    rev = ivg._build_edges(root_path, nodes, uniq, amb, edge_blocked)
    valid, stale, _rstats = ivg._scan_receipts(root_path, node_set, current_sha, by_basename_all, edge_blocked)
    mesh_by_rel = ivg._mesh_index(root_path, mesh_doc, node_set) if hasattr(ivg, "_mesh_index") else {}

    pidx = _protected_index(root_path)
    protected_rels = set(pidx)
    for r in nodes:
        try:
            st = os.stat(root_path / r)
            if (st.st_mode & 0o222) == 0:
                protected_rels.add(r)
        except OSError:
            pass

    # dependency_mesh 동시등장(참고용 — 재검사 대상 아님)
    mesh_adj: Dict[str, set] = collections.defaultdict(set)
    for rel, rec in mesh_by_rel.items():
        for a in (rec.get("affected") or []):
            tgt = by_basename_all.get(str(a)) or []
            if len(tgt) == 1 and tgt[0] != rel:
                mesh_adj[rel].add(tgt[0])
                mesh_adj[tgt[0]].add(rel)

    universe = sorted(catalog)
    universe_set = set(universe)
    results: List[Dict[str, Any]] = []
    union_closure: set = set()
    warnings: List[str] = []
    highest = "LOW"
    order = {"LOW": 1, "MEDIUM": 2, "HIGH": 3, "NONE": 0}

    for rel, raw in resolved:
        dist, why = ivg._closure([rel], rev, max(0, int(hops)))
        closure = set(dist)
        union_closure |= closure
        in_univ = sorted(closure & universe_set)
        ratio = round(len(in_univ) / len(universe), 4) if universe else 0.0

        direct = [x for x in closure if dist.get(x) == 1]
        hop2 = [x for x in closure if dist.get(x, 0) >= 2]
        by_reason = collections.Counter()
        for x in closure:
            if dist.get(x, 0) == 0:
                continue
            for w in why.get(x, []):
                k = w.get("kind")
                if k and k != "changed":
                    by_reason[k] += 1
        direct_detail = []
        for x in sorted(direct):
            reasons = sorted({w["kind"] for w in why.get(x, []) if w.get("kind") and w["kind"] != "changed"})
            direct_detail.append({"file": x, "reasons": reasons})
        direct_detail.sort(key=lambda d: (d["file"]))
        direct_detail = direct_detail[:12]

        buckets: Dict[str, List[str]] = {"test": [], "gate": [], "timer": [], "other": []}
        for x in sorted(closure):
            if x == rel:
                continue
            buckets[_bucket_of(x)].append(x)
        prot_in_scope = sorted((closure - {rel}) & protected_rels)

        # mesh 신원·티켓 정보
        mrec = mesh_by_rel.get(rel) or {}
        mesh_tickets = mrec.get("tickets") if isinstance(mrec.get("tickets"), list) else []
        active = mrec.get("active_tickets") if isinstance(mrec.get("active_tickets"), list) else []
        maps = mrec.get("maps") if isinstance(mrec.get("maps"), list) else []
        recipes = mrec.get("recipes") if isinstance(mrec.get("recipes"), list) else []
        cooccur = sorted(mesh_adj.get(rel, set()))

        # 영수증 영향 추정(현재 SHA 로 유효한 영수증 중 이번 변경으로 무효가 되는 것)
        dep_valid = sorted(x for x in closure if dist.get(x, 0) > 0 and x in valid)
        self_valid = rel in valid

        prot = _protected_state(root_path, rel, pidx)
        risk = _grade_risk(
            retest_in_universe=len(in_univ),
            universe=len(universe),
            direct_callers=len(direct),
            is_protected=bool(prot["is_protected"]),
            tests_affected=len(buckets["test"]),
            gates_affected=len(buckets["gate"]),
            timers_affected=len(buckets["timer"]),
            protected_in_scope=prot_in_scope,
        )
        if prot["is_protected"]:
            warnings.append("⚠️ %s 보호파일(%s) — %s" % (rel, prot["tier"], " · ".join(prot["sources"])))
        if order[risk["level"]] > order.get(highest, 0):
            highest = risk["level"]

        results.append({
            "input": raw,
            "file": rel,
            "exists": (root_path / rel).is_file(),
            "sha256": current_sha.get(rel),
            "protected": prot,
            "in_catalog": rel in catalog,
            "in_mesh": bool(mrec),
            "mesh": {
                "tickets_total": len(mesh_tickets),
                "tickets_sample": mesh_tickets[:8],
                "active_count": len(active),
                "active_tickets": active[:10],
                "maps_count": len(maps),
                "maps_sample": maps[:5],
                "recipes_count": len(recipes),
                "cooccur_direct": len(cooccur),
                "cooccur_sample": cooccur[:10],
            },
            "impact": {
                "retest_total": len(closure),
                "retest_in_universe": len(in_univ),
                "universe": len(universe),
                "retest_ratio": ratio,
                "callers_direct": len(direct),
                "callers_direct_sample": direct_detail,
                "callers_hop2": len(hop2),
                "tests_affected": len(buckets["test"]),
                "tests_sample": buckets["test"][:10],
                "gates_affected": len(buckets["gate"]),
                "gates_sample": buckets["gate"][:15],
                "timers_affected": len(buckets["timer"]),
                "timers_sample": buckets["timer"][:15],
                "other_affected": len(buckets["other"]),
                "by_reason": dict(by_reason),
                "protected_in_scope": prot_in_scope[:10],
                "receipts": {
                    "self_valid_receipt": bool(self_valid),
                    "dependent_valid_receipts": len(dep_valid),
                    "total_valid_receipts_affected": len(dep_valid) + (1 if self_valid else 0),
                    "dependent_sample": dep_valid[:8],
                },
            },
            "risk": risk,
        })

    summary = {
        "targets_requested": len(raw_list),
        "targets_resolved": len(results),
        "highest_risk": highest if results else "NONE",
        "rollback_needed": any(t["risk"]["rollback_needed"] for t in results),
        "union_retest": len(union_closure),
        "union_retest_in_universe": len(union_closure & universe_set),
        "protected_targets": [t["file"] for t in results if t["protected"]["is_protected"]],
        "warnings": warnings,
        "blocked": len(blocked),
    }
    base.update({"status": "OK", "ok": True, "targets": results, "blocked": blocked, "summary": summary})
    return base


# ───────────────────────── 39번: 성공 조건 자동 추출기 ─────────────────────────

# (key, 사람이 읽는 조건, 계열)
SUCCESS_FEATURES: List[Tuple[str, str, str]] = [
    ("mode_enforce", "검증 모드 ENFORCE(하드 게이트)", "검증 모드"),
    ("mode_warn", "검증 모드 WARN(경고만)", "검증 모드"),
    ("route_enabled", "얇은 검증 라우터 사용(route.enabled+routed)", "검증 경로"),
    ("qa_ratchet_set", "qa_ratchet_ast_fast+secret_scan_incremental_cache 포함", "검증 경로"),
    ("warn_check_pass", "경고성 검사(warn) 통과 동반", "검증 경로"),
    ("python_only", "카테고리 python 전용", "변경 유형"),
    ("ui_gate_included", "UI 검사(ui_dynamic_gate) 포함", "변경 유형"),
    ("targets_3plus", "변경 대상 3개 이상(묶음 검증)", "변경 유형"),
    ("targets_1", "변경 대상 1개", "변경 유형"),
    ("slot_worker", "slot(pickle) 워커 실행", "작업 주체"),
    ("work_core_worker", "work_core 직접 실행", "작업 주체"),
    ("keyring_worker", "keyring 워커 실행", "작업 주체"),
    ("ticket_slot", "티켓명에 SLOT 포함", "작업 주체"),
    ("artifact_path", "산출물(artifact) 경로 기록", "기록 완결성"),
    ("resume_fresh", "resume 판정 FRESH", "기록 완결성"),
    ("perf_recorded", "perf 기록 있음", "기록 완결성"),
    ("v11_recorded", "v11_consumption 기록 있음", "기록 완결성"),
    ("immunity_checked", "면역검사(immunity) 수행", "기록 완결성"),
    ("bundle", "bundle 묶음 있음", "기록 완결성"),
    ("pipeline_full", "query+intake+exec 파이프라인", "기록 완결성"),
    ("e2e_recorded", "e2e 기록 있음", "기록 완결성"),
    ("morning", "06-12시 실행", "시간대"),
    ("afternoon", "12-18시 실행", "시간대"),
    ("evening", "18-24시 실행", "시간대"),
    ("night", "00-06시 실행", "시간대"),
    ("no_checks", "검사 0건(verify.reason만)", "검증 모드"),
]

_TS_RE = re.compile(r"(?:run_)?(\d{8})_(\d{6})")


def _hour_from_name(name: str) -> Optional[int]:
    m = _TS_RE.search(os.path.basename(str(name or "")))
    if not m:
        return None
    try:
        return int(m.group(2)[:2])
    except Exception:
        return None


def _date_from_name(name: str) -> Optional[str]:
    m = _TS_RE.search(os.path.basename(str(name or "")))
    if not m:
        return None
    return "%s-%s-%s" % (m.group(1)[:4], m.group(1)[4:6], m.group(1)[6:8])


def _receipt_features(r: Dict[str, Any], name: str) -> Dict[str, bool]:
    verify = r.get("verify") if isinstance(r.get("verify"), dict) else {}
    checks = verify.get("checks") if isinstance(verify.get("checks"), list) else []
    tools = set()
    warn_pass = False
    for c in checks:
        if isinstance(c, dict):
            tools.add(str(c.get("tool") or ""))
            if c.get("warn") is True and c.get("ok") is not False:
                warn_pass = True
    route = verify.get("route") if isinstance(verify.get("route"), dict) else {}
    cats = route.get("categories") if isinstance(route.get("categories"), list) else []
    th = verify.get("target_hashes") if isinstance(verify.get("target_hashes"), dict) else {}
    res = verify.get("resume") if isinstance(verify.get("resume"), dict) else (r.get("resume") if isinstance(r.get("resume"), dict) else {})
    hour = _hour_from_name(name)
    ticket = str(r.get("ticket") or "")
    worker = str(r.get("worker") or "")
    return {
        "mode_enforce": verify.get("mode") == "ENFORCE",
        "mode_warn": verify.get("mode") == "WARN",
        "route_enabled": route.get("enabled") is True and route.get("routed") is True,
        "qa_ratchet_set": ("qa_ratchet_ast_fast" in tools and "secret_scan_incremental_cache" in tools),
        "warn_check_pass": warn_pass,
        "python_only": bool(cats) and list(cats) == ["python"],
        "ui_gate_included": "ui_dynamic_gate" in tools,
        "targets_3plus": len(th) >= 3,
        "targets_1": len(th) == 1,
        "slot_worker": worker.startswith("pickle"),
        "work_core_worker": worker == "work_core",
        "keyring_worker": worker.startswith("keyring"),
        "ticket_slot": "SLOT" in ticket,
        "artifact_path": bool(r.get("artifact_path")),
        "resume_fresh": res.get("verdict") == "FRESH",
        "perf_recorded": "perf" in r,
        "v11_recorded": "v11_consumption" in r,
        "immunity_checked": isinstance(r.get("immunity_checked_count"), int) and r.get("immunity_checked_count") > 0,
        "bundle": "bundle" in r,
        "pipeline_full": ("query" in r and "intake" in r and "exec" in r),
        "e2e_recorded": "e2e" in r,
        "morning": (hour is not None and 6 <= hour < 12),
        "afternoon": (hour is not None and 12 <= hour < 18),
        "evening": (hour is not None and 18 <= hour < 24),
        "night": (hour is not None and 0 <= hour < 6),
        "no_checks": len(checks) == 0,
    }


def _failure_signals(r: Dict[str, Any]) -> List[str]:
    """실패 영수증 1건에서 실패 원인/경고 패턴 라벨을 뽑는다(중복 없이)."""
    verify = r.get("verify") if isinstance(r.get("verify"), dict) else {}
    checks = verify.get("checks") if isinstance(verify.get("checks"), list) else []
    sigs: List[str] = []

    def _add(s: str) -> None:
        if s not in sigs:
            sigs.append(s)

    for c in checks:
        if not isinstance(c, dict) or c.get("ok") is not False:
            continue
        t = str(c.get("tool") or "")
        reason = str(c.get("reason") or "")
        if t == "ui_dynamic_gate":
            _add("ui_dynamic_gate 하드블록(rc!=0)")
        elif t == "done_check_gate":
            if reason == "empty_artifact_path":
                _add("done_check_gate: empty_artifact_path(산출물 경로 비었음)")
            elif reason == "artifact_missing_or_empty":
                _add("산출물 없음/빈 파일(artifact_check·done_check_gate)")
            else:
                _add("done_check_gate: %s" % (reason or "실패"))
        elif t == "artifact_check":
            _add("산출물 없음/빈 파일(artifact_check·done_check_gate)")
        elif t == "gitleaks":
            _add("gitleaks: 비밀(secret) 누수 탐지")
        elif t == "py_compile":
            _add("py_compile 문법 오류")
        else:
            _add("%s 실패" % t)
    if not sigs:
        rsn = str(verify.get("reason") or "")
        if rsn == "missing_verify_target":
            _add("missing_verify_target: 검사 대상 없음(검사 0건)")
        elif rsn:
            _add("verify.reason: %s" % rsn)
        else:
            _add("기타(원인 미기록)")
    return sigs


def _load_receipts_dir(runs_dir: Path) -> Tuple[List[Tuple[str, Dict[str, Any]]], Dict[str, int]]:
    stats = {"files": 0, "bad_json": 0}
    items: List[Tuple[str, Dict[str, Any]]] = []
    if not runs_dir.is_dir():
        return items, stats
    try:
        names = sorted(n for n in os.listdir(runs_dir) if n.startswith("run_") and n.endswith(".json"))
    except OSError:
        return items, stats
    for n in names:
        stats["files"] += 1
        try:
            d = json.loads((runs_dir / n).read_text(encoding="utf-8", errors="ignore"))
        except Exception:
            stats["bad_json"] += 1
            continue
        if isinstance(d, dict):
            items.append((n, d))
        else:
            stats["bad_json"] += 1
    return items, stats


def extract_success_patterns(
    receipts: Any,
    top: int = 5,
    min_support: int = 3,
) -> Dict[str, Any]:
    """성공(verify.ok True) vs 실패(verify.ok False) 영수증 비교 → 성공 조건 Top N + 실패 원인 Top N.

    receipts: list[dict] · list[(name, dict)] · 경로(str/Path, 폴더 또는 파일) · dict 1건.
    """
    base: Dict[str, Any] = {
        "schema": SCHEMA_PAT,
        "version": VERSION,
        "flag": ROLLBACK_ENV,
        "generated_at": _now_iso(),
        "definition": {
            "success": "verify.ok is True",
            "failure": "verify.ok is False",
            "strict_success": "verify.ok is True and rc == 0 (impact_valid_gate 채택 기준)",
        },
    }
    if not _env_enabled():
        base.update({"status": "ROLLBACK_SAFE_STOP", "ok": True, "skipped": True, "read_files": 0})
        return base

    # 입력 정규화 → [(name, receipt_dict)]
    items: List[Tuple[str, Dict[str, Any]]] = []
    input_stats: Dict[str, int] = {"files": 0, "bad_json": 0}
    if receipts is None:
        pass
    elif isinstance(receipts, dict):
        items.append((str(receipts.get("_file") or receipts.get("file") or ""), receipts))
    elif isinstance(receipts, (str, Path)):
        p = Path(os.path.expanduser(str(receipts)))
        if p.is_dir():
            items, input_stats = _load_receipts_dir(p)
        elif p.is_file():
            input_stats["files"] += 1
            try:
                d = _load_json(p)
                if isinstance(d, list):
                    for i, x in enumerate(d):
                        if isinstance(x, dict):
                            items.append((str(x.get("_file") or "%s#%d" % (p.name, i)), x))
                elif isinstance(d, dict):
                    items.append((p.name, d))
            except Exception:
                input_stats["bad_json"] += 1
    else:
        for x in receipts:
            if x is None:
                continue
            if isinstance(x, dict):
                items.append((str(x.get("_file") or x.get("file") or ""), x))
            elif isinstance(x, (tuple, list)) and len(x) == 2 and isinstance(x[1], dict):
                items.append((str(x[0]), x[1]))
            elif isinstance(x, (str, Path)):
                p = Path(os.path.expanduser(str(x)))
                if p.is_file():
                    input_stats["files"] += 1
                    try:
                        d = _load_json(p)
                        if isinstance(d, dict):
                            items.append((p.name, d))
                    except Exception:
                        input_stats["bad_json"] += 1

    total = len(items)
    if total == 0:
        base.update({
            "status": "EMPTY_INPUT", "ok": True,
            "counts": {"total": 0, "success": 0, "failure": 0, "unclassified": 0, "strict_success_rc0": 0,
                       "success_rate": 0.0, "baseline_rate": 0.0},
            "top_conditions": [], "best_combo": None, "failure_warnings": [], "candidates_top10": [],
            "input_stats": input_stats,
            "notes": ["영수증이 0건이라 추출할 패턴이 없습니다."],
        })
        return base

    success_set: set = set()
    failure_set: set = set()
    unclassified = 0
    strict_success = 0
    dates: List[str] = []
    for i, (name, r) in enumerate(items):
        d = _date_from_name(name)
        if d:
            dates.append(d)
        verify = r.get("verify") if isinstance(r.get("verify"), dict) else None
        ok = verify.get("ok") if verify is not None else None
        if ok is True:
            success_set.add(i)
            rc = r.get("rc")
            if isinstance(rc, int) and not isinstance(rc, bool) and rc == 0:
                strict_success += 1
        elif ok is False:
            failure_set.add(i)
        else:
            unclassified += 1

    S = len(success_set)
    F = len(failure_set)
    classified = S + F
    base_rate = (S / classified) if classified else 0.0

    # 조건별 통계
    feat_sets: Dict[str, set] = {k: set() for k, _l, _f in SUCCESS_FEATURES}
    for i, (name, r) in enumerate(items):
        f = _receipt_features(r, name)
        for k in feat_sets:
            if f.get(k):
                feat_sets[k].add(i)

    candidates: List[Dict[str, Any]] = []
    for key, label, family in SUCCESS_FEATURES:
        A = feat_sets[key]
        n = len(A)
        if n < max(1, int(min_support)):
            continue
        sw = len(A & success_set)
        rate = sw / n if n else 0.0
        rest_n = total - n
        rest_s = S - sw
        rate_wo = (rest_s / rest_n) if rest_n > 0 else 0.0
        lift_pp = (rate - base_rate) * 100.0
        score = lift_pp * math.log2(n + 1) if lift_pp > 0 else lift_pp
        if lift_pp <= 0:
            continue
        example = ""
        for i in sorted(A & success_set):
            tk = str(items[i][1].get("ticket") or "")
            if tk:
                example = tk
                break
        candidates.append({
            "key": key,
            "condition": label,
            "family": family,
            "n": n,
            "successes": sw,
            "success_rate": round(rate, 4),
            "lift_pp": round(lift_pp, 1),
            "without": {"n": rest_n, "successes": rest_s, "success_rate": round(rate_wo, 4)},
            "score": round(score, 1),
            "example_ticket": example,
            "_set": A,
        })
    candidates.sort(key=lambda c: (-c["score"], -c["n"], c["condition"]))

    # 계열 중복을 피해 계열별 대표 1개씩 Top N
    chosen: List[Dict[str, Any]] = []
    used_families: set = set()
    for c in candidates:
        if c["family"] in used_families:
            continue
        chosen.append(c)
        used_families.add(c["family"])
        if len(chosen) >= max(1, int(top)):
            break

    top_conditions = []
    for rank, c in enumerate(chosen, 1):
        row = {k: v for k, v in c.items() if k != "_set"}
        row["rank"] = rank
        top_conditions.append(row)

    # Top 3 조건의 교집합 = best_combo
    best_combo: Optional[Dict[str, Any]] = None
    if len(chosen) >= 2:
        inter = set(chosen[0]["_set"])
        for c in chosen[1:3]:
            inter &= c["_set"]
        cn = len(inter)
        if cn >= max(1, int(min_support)):
            cs = len(inter & success_set)
            best_combo = {
                "conditions": [c["condition"] for c in chosen[:3]],
                "n": cn,
                "successes": cs,
                "success_rate": round(cs / cn, 4) if cn else 0.0,
                "lift_pp": round(((cs / cn) - base_rate) * 100.0, 1) if cn else 0.0,
            }

    candidates_top10 = []
    for c in candidates[:10]:
        row = {k: v for k, v in c.items() if k != "_set"}
        candidates_top10.append(row)

    # 실패 원인/경고 패턴
    fail_counts: collections.Counter = collections.Counter()
    fail_examples: Dict[str, List[str]] = collections.defaultdict(list)
    for i in sorted(failure_set):
        name, r = items[i]
        for sig in _failure_signals(r):
            fail_counts[sig] += 1
            tk = str(r.get("ticket") or "")
            if tk and tk not in fail_examples[sig] and len(fail_examples[sig]) < 3:
                fail_examples[sig].append(tk)
    failure_warnings = []
    for rank, (sig, cnt) in enumerate(sorted(fail_counts.items(), key=lambda kv: (-kv[1], kv[0]))[: max(1, int(top))], 1):
        failure_warnings.append({
            "rank": rank,
            "pattern": sig,
            "count": cnt,
            "share_of_failures": round(cnt / F, 4) if F else 0.0,
            "example_tickets": fail_examples.get(sig, []),
        })

    base.update({
        "status": "OK",
        "ok": True,
        "input_stats": input_stats,
        "window": {
            "first_date": min(dates) if dates else None,
            "last_date": max(dates) if dates else None,
        },
        "counts": {
            "total": total,
            "success": S,
            "failure": F,
            "unclassified": unclassified,
            "strict_success_rc0": strict_success,
            "success_rate": round(base_rate, 4),
            "baseline_rate": round(base_rate, 4),
        },
        "top_conditions": top_conditions,
        "best_combo": best_combo,
        "failure_warnings": failure_warnings,
        "candidates_top10": candidates_top10,
        "notes": [
            "성공률은 상관 통계입니다(인과 아님). 같은 계열 조건이 같은 영수증 집합을 가리키는 경우가 많아 계열별 대표 1개만 골랐습니다.",
            "min_support=%d 미만 표본 조건은 제외했습니다." % int(min_support),
        ],
    })
    return base


# ───────────────────────── CLI ─────────────────────────


def _rollback_payload(cmd: str) -> Dict[str, Any]:
    return {
        "schema": SCHEMA_SIM,
        "version": VERSION,
        "status": "ROLLBACK_SAFE_STOP",
        "ok": True,
        "skipped": True,
        "read_files": 0,
        "flag": "%s=0" % ROLLBACK_ENV,
        "command": cmd,
        "generated_at": _now_iso(),
    }


def _meta() -> Dict[str, Any]:
    return {
        "module": MODULE_NAME,
        "version": VERSION,
        "schemas": [SCHEMA_SIM, SCHEMA_PAT],
        "rollback_env": ROLLBACK_ENV,
        "default_root": DEFAULT_ROOT,
        "default_hops": DEFAULT_HOPS,
        "stdlib_only": True,
        "network": 0,
        "writes": "only --out (atomic json); otherwise read-only",
        "reuses": ["impact_valid_gate.py", "state/dependency_mesh.json", "state/library_catalog_v1.json",
                   "state/work_core_runs/run_*.json", "protected_core_hashes.json", "state/hub_guard_baseline.json"],
    }


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="24+39번: 변경 영향 시뮬레이터 + 성공 조건 자동 추출기 (읽기 전용)")
    ap.add_argument("cmd", nargs="?", default="status",
                    choices=["simulate", "patterns", "all", "status", "meta"])
    ap.add_argument("targets", nargs="*", help="simulate/all: 바뀔 파일(경로 또는 유일 베이스명)")
    ap.add_argument("--root", default=os.environ.get("HERMES_ROOT", DEFAULT_ROOT))
    ap.add_argument("--hops", type=int, default=DEFAULT_HOPS)
    ap.add_argument("--runs-dir", default="")
    ap.add_argument("--top", type=int, default=5)
    ap.add_argument("--min-support", type=int, default=3)
    ap.add_argument("--out", default="", help="결과 JSON 원자 저장(선택)")
    ap.add_argument("--print", dest="do_print", default="1")
    ap.add_argument("--meta", action="store_true")
    args = ap.parse_args(argv)

    if args.meta or args.cmd == "meta":
        print(json.dumps(_meta(), ensure_ascii=False, indent=2))
        return 0

    if args.cmd == "status":
        print(json.dumps({
            "module": MODULE_NAME, "version": VERSION, "enabled": _env_enabled(),
            "rollback_env": ROLLBACK_ENV, "root": os.path.expanduser(args.root),
            "generated_at": _now_iso(),
        }, ensure_ascii=False, indent=2))
        return 0

    if not _env_enabled():
        print(json.dumps(_rollback_payload(args.cmd), ensure_ascii=False, indent=2))
        return 0

    root = Path(os.path.expanduser(args.root))
    out: Optional[Path] = None
    if args.out:
        out = Path(os.path.expanduser(args.out))
        ok_out, why = _out_path_allowed(out, root)
        if not ok_out:
            print(json.dumps({"ok": False, "error": "out path rejected: %s" % why}, ensure_ascii=False))
            return 2

    runs_dir = Path(os.path.expanduser(args.runs_dir)) if args.runs_dir else (root / "state" / "work_core_runs")

    if args.cmd == "simulate":
        result: Any = simulate_change(args.targets, root=root, hops=args.hops)
    elif args.cmd == "patterns":
        result = extract_success_patterns(runs_dir, top=args.top, min_support=args.min_support)
    else:  # all
        sim = simulate_change(args.targets, root=root, hops=args.hops)
        pat = extract_success_patterns(runs_dir, top=args.top, min_support=args.min_support)
        result = {"schema": "impact_sim_success_all.v1", "version": VERSION, "generated_at": _now_iso(),
                  "simulate": sim, "patterns": pat}

    if out is not None:
        _atomic_write_json(out, result)
    if str(args.do_print).strip().lower() not in ("0", "false", "off", "no"):
        print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
