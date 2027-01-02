#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""map_auto_sync.py — 조사지도 자동 자산 색인기 (0원 · 멱등 · 표준 라이브러리만)

해결하는 구멍
  조사지도_INDEX.md 는 공유/조사지도·조사기록·증거 폴더의 .md 만 훑느라
  오늘 만든 새 모듈 폴더·디자인 프리셋·드라이브 시안·READY_DIFF 가 전부 0건이었다.

무엇을 하나
  1) 자동 탐지 4곳
     a) ~/.hermes/scripts/ 하위 새 모듈 폴더 (이름에 '_' 가 있고 *.py 보유 — 전체 자동)
     b) 대시보드 shared/ 디자인 프리셋·미리보기 HTML·핵심 CSS/JS (design-presets-*, apple-*,
        presets-10-gallery*, liquid-glass-*, *preview*.html, design_* 폴더)
     c) 총괄_함(~/.hermes/projects/총괄_함·NAS 공유/총괄_함) · cloud_comm_receipts.tsv ·
        드라이브 시안 캐시(state/mealkit_board_drive_cache.json) · codepack_modules/
     d) READY_DIFF_*.md (파일명·크기·적용 여부)
  2) 항목마다 실배선 딱지 자동 판정
     WIRED            운영 코드/HTML/systemd 에서 실제 참조됨
     PREPARED_UNWIRED 파일·테스트는 준비됐지만 외부 참조 0
     SPEC_ONLY        문서·시안·READY_DIFF·드라이브 목록 단계
  3) ~/.hermes/data/auto_asset_index.json + .tsv 생성 (map_lookup.py 가 1~5ms 검색)
  4) 조사지도 INDEX 사본 3곳 끝에 <!-- AUTO_ASSET_INDEX_START --> ~ <!-- AUTO_ASSET_INDEX_END -->
     블록만 멱등 교체. 기존 본문은 건드리지 않는다.
     정본(NAS 공유/조사지도/INDEX.md) → 사본 1방향 동기화(드리프트 해소)를 함께 보장.
  5) 롤백: MAP_AUTO_SYNC_V1=0 → 아무것도 쓰지 않고 rc=0
           python3 map_auto_sync.py --rollback → AUTO 블록만 제거(본문 유지)

사용
  python3 ~/.hermes/scripts/map_auto_sync.py             # 1회 동기화(기본)
  python3 ~/.hermes/scripts/map_auto_sync.py --dry-run   # 쓰기 없이 요약만
  python3 ~/.hermes/scripts/map_auto_sync.py --status    # 저장된 색인 상태(빠름)
  python3 ~/.hermes/scripts/map_auto_sync.py --find 키워드
  python3 ~/.hermes/scripts/map_auto_sync.py --rollback
  python3 ~/.hermes/scripts/map_auto_sync.py --selftest
"""
from __future__ import annotations

import argparse
import datetime as _dt
import hashlib
import json
import os
import re
import shutil
import sqlite3
import sys
import time
from contextlib import closing
from pathlib import Path

VERSION = "1.0.0"
SCHEMA = "AUTO_ASSET_INDEX_V1"
ENV_FLAG = "MAP_AUTO_SYNC_V1"
TRUST_ENV_FLAG = "MAP_TRUST_CONTRACT_V1"
TRUST_SCHEMA = "MAP_TRUST_CONTRACT_V1"
STALE_ENV_FLAG = "STALE_PROPAGATE_V1"
STALE_SCHEMA = "STALE_PROPAGATE_V1"
STALE_LABEL = "STALE(재확인 필요)"
TRUST_STATUSES = ("WIRED", "WIRED_BY_EVIDENCE", "PREPARED_UNWIRED", "SPEC_ONLY")
SOURCE_GRADE_ORDER = ("DB_RECEIPT", "VERIFIED_MAP", "PAST_REPORT")
BACKUP_SUFFIX = ".bak_autosync_261229"
START = "<!-- AUTO_ASSET_INDEX_START -->"
END = "<!-- AUTO_ASSET_INDEX_END -->"
MAX_REF_FILE_BYTES = 500_000
MAX_CORPUS_BYTES = 28_000_000
# 270101 MAP_EVIDENCE_AUTOFILL_V1 — 5지도 빈칸 0토큰 자동연결(해시/경로 일치 증거만). 롤백: =0
AUTOFILL_ENV_FLAG = "MAP_EVIDENCE_AUTOFILL_V1"
AUTOFILL_SCHEMA = "MAP_EVIDENCE_AUTOFILL_V1"
AUTOFILL_LESSON_MIN_CONF = 0.9
AUTOFILL_MIN_SHA_LEN = 8

STATUS_ORDER = ("WIRED", "PREPARED_UNWIRED", "SPEC_ONLY")
KIND_LABEL = {
    "module": "모듈",
    "design_asset": "디자인 자산",
    "design_html": "디자인 미리보기",
    "design_pack": "디자인 팩",
    "drive": "드라이브 시안",
    "box": "총괄_함",
    "box_nas": "총괄_함(NAS)",
    "codepack": "코드팩 모듈",
    "receipt": "접수 영수증",
    "ready_diff": "READY_DIFF",
    # 261229 SLOT2: 운영 실행 파일(통계코어 Top10 고장/충돌 파일이 색인 밖이던 구멍)
    "app_html": "앱 화면",
    "core_script": "핵심 스크립트",
    # 261229 S4: 앱 모듈 JS(*_src/modules·*-v2/modules·shared/modules) — 통계코어 고장 Top10 의 shift_src/modules/*.js 4개가 색인 밖이던 4/20 구멍
    "core_module": "앱 모듈 JS",
}
RUNTIME_KINDS = ("app_html", "core_script", "core_module")  # TSV/JSON 에만 수록, INDEX.md 블록 제외

FLAG_RE = re.compile(r"\b[A-Z][A-Z0-9]*(?:_[A-Z0-9]+)*_V1\b")
DESIGN_RE = re.compile(r"^(design-presets?[-_]|apple-|presets-10-gallery|liquid-glass|theme-music-liquid-glass)")
MODULE_EXCLUDE_EXACT = {
    "tests", "tools", "bin", "packs", "shared", "validation", "task_queue",
    "ui_smoke_out", "chart_cache", "backup_evidence", "evidence",
}
SKIP_WALK = {
    "archive", "backups", "backup", "tmp", "__pycache__", ".git", "node_modules",
    ".ruff_cache", ".hypothesis", "venv", ".venv", "work_core_runs", "logs",
    "audio_cache", "browser", "browser_profiles", "image_cache", "images",
    "cache", "cache_nvme", "hot_cache", "inbox", "shots", "services",
    "knowledge", "docs", "evidence", "hermes-agent", "agent-os", "hq",
}


# ────────────────────────────────────────────────────────────── 경로
def _paths():
    home = Path(os.environ.get("MAP_AUTO_SYNC_HOME") or "/home/fred9303")
    hermes = home / ".hermes"
    nas = Path(os.environ.get("MAP_AUTO_SYNC_NAS") or "/mnt/nas_10tb/hermes/04_에이전트_협업/공유")
    return {
        "home": home,
        "hermes": hermes,
        "scripts": hermes / "scripts",
        "shared": hermes / "services/runtime/dashboard/static/shared",
        "dashboard": hermes / "services/runtime/dashboard",
        "nas": nas,
        "canon": nas / "조사지도" / "INDEX.md",
        "mirror_nas": nas / "제미나이_함" / "02_지식_그물망_조사지도" / "조사지도_INDEX.md",
        "mirror_local": hermes / "local_rules" / "조사지도" / "조사지도_INDEX_로컬.md",
        "copy_speed": hermes / "data" / "speed_pack_sources" / "조사지도_INDEX.md",
        "out_json": hermes / "data" / "auto_asset_index.json",
        "out_tsv": hermes / "data" / "auto_asset_index.tsv",
        "out_scan": hermes / "data" / "auto_asset_index.scan",
        "drive_cache": hermes / "state" / "mealkit_board_drive_cache.json",
        "receipts": hermes / "state" / "cloud_comm_receipts.tsv",
        "project_box": hermes / "projects" / "총괄_함",
        "systemd": home / ".config/systemd/user",
    }


def _flag_on():
    v = os.environ.get(ENV_FLAG, "1").strip().lower()
    return v not in ("0", "false", "off", "no")


# ══════════════════ 261229 MAP_TRUST_CONTRACT_V1 — 조사지도 신뢰 5단계 계약 ══════════════════
#  ① 최신성 기록: 항목마다 observed_at·source_sha·scope_count(모집단 크기)
#  ② 정본 우선: source_grade = DB_RECEIPT(영수증) > VERIFIED_MAP(최신 검증 지도) > PAST_REPORT(과거 보고서)
#  ③ 분모 검증: scope_count 가 다르면 직접 비교·증감 계산 차단(scope_mismatch, delta=None)
#  ④ 변경분만 재조사: source_sha 동일 → 기존 observed_at 재사용(REUSED), 확인 불가 → UNKNOWN(0·정상으로 속이지 않음)
#  ⑤ 실사용 역검증: '미연결'이어도 실제 호출·import·실행 영수증이 있으면 WIRED_BY_EVIDENCE 로 자동 정정
#  롤백(1초): MAP_TRUST_CONTRACT_V1=0 → 종전과 100% 동일(필드·상태·출력 없음).
def _trust_on():
    v = os.environ.get(TRUST_ENV_FLAG, "1").strip().lower()
    return v not in ("0", "false", "off", "no")


def _stale_propagate_on():
    v = os.environ.get(STALE_ENV_FLAG, "1").strip().lower()
    return v not in ("0", "false", "off", "no")


def _status_order():
    return TRUST_STATUSES if _trust_on() else STATUS_ORDER


def _trust_now_iso():
    return _dt.datetime.now().astimezone().isoformat(timespec="seconds")


def _item_source_sha(it):
    """항목 원본 지문(sha256). 원본을 확인할 근거가 없으면 'UNKNOWN'(0·정상으로 속이지 않음)."""
    kind = str(it.get("kind") or "")
    name = str(it.get("name") or "")
    path = str(it.get("path") or "")
    mtime = str(it.get("mtime") or "")
    bytes_ = it.get("bytes")
    files = it.get("files")
    note = str(it.get("note") or "")
    if not name:
        return "UNKNOWN"
    if kind == "drive":
        if path or note:
            return hashlib.sha256("|".join(("drive", name, path, note)).encode("utf-8")).hexdigest()
        return "UNKNOWN"
    if kind == "receipt":
        if not note:
            return "UNKNOWN"
        return hashlib.sha256("|".join(("receipt", name, path, note)).encode("utf-8")).hexdigest()
    if not mtime or (bytes_ is None and files is None and not note):
        return "UNKNOWN"
    basis = "|".join((kind, name, path, "" if bytes_ is None else str(bytes_),
                      "" if files is None else str(files), mtime, note[:120]))
    return hashlib.sha256(basis.encode("utf-8")).hexdigest()


def _source_grade(it):
    """② 정본 우선 등급 — 영수증 > 최신 검증 지도 > 과거 보고서."""
    k = it.get("kind")
    if k == "receipt":
        return "DB_RECEIPT"
    if k in ("drive", "ready_diff", "box", "box_nas"):
        return "PAST_REPORT"
    if it.get("trust_state") == "UNKNOWN":
        return "UNKNOWN"
    return "VERIFIED_MAP"


def _scope_compare(prev_scope, cur_scope):
    """③ 분모 검증 — 수집 범위(scope_count)가 다르면 직접 비교·증감 계산을 막는다."""
    try:
        ps = int(prev_scope) if prev_scope is not None else None
    except (TypeError, ValueError):
        ps = None
    try:
        cs = int(cur_scope) if cur_scope is not None else None
    except (TypeError, ValueError):
        cs = None
    if ps is None or cs is None:
        return {"status": "UNKNOWN", "comparable": False, "reason": "scope_missing",
                "prev_scope_count": ps, "scope_count": cs}
    if ps != cs:
        return {"status": "scope_mismatch", "comparable": False,
                "reason": "scope_count %s → %s 다름 — 직접 비교·증감 계산 차단" % (ps, cs),
                "prev_scope_count": ps, "scope_count": cs}
    return {"status": "OK", "comparable": True, "reason": "",
            "prev_scope_count": ps, "scope_count": cs}


def _py_code_evidence(text):
    """AST 로 주석·docstring 제외 — import 루트 이름과 경로 문자열(조각 연결)만 뽑는다."""
    import ast
    out = {"imports": set(), "paths": []}
    try:
        tree = ast.parse(text)
    except Exception:
        return out
    doc_ids = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            body = getattr(node, "body", None) or []
            if body and isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant) \
                    and isinstance(body[0].value.value, str):
                doc_ids.add(id(body[0].value))

    def _flatten(node):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            return node.value
        if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Div):
            a = _flatten(node.left)
            b = _flatten(node.right)
            if a is not None and b is not None:
                return a + "/" + b
            return None
        if isinstance(node, ast.Name):
            return node.id
        if isinstance(node, ast.Attribute):
            base = _flatten(node.value)
            if base is not None:
                return base + "." + node.attr
            return None
        if isinstance(node, ast.Call):
            fn = node.func
            name = ""
            if isinstance(fn, ast.Name):
                name = fn.id
            elif isinstance(fn, ast.Attribute):
                base = _flatten(fn.value)
                if base is not None:
                    name = base + "." + fn.attr
            if name in ("os.path.join", "path.join", "join"):
                parts = [_flatten(a) for a in node.args]
                if parts and all(x is not None for x in parts):
                    return "/".join(parts)
            if name:
                return name + "()"
            return None
        if isinstance(node, ast.JoinedStr):
            parts = []
            for v in node.values:
                if isinstance(v, ast.Constant) and isinstance(v.value, str):
                    parts.append(v.value)
                else:
                    parts.append("{}")
            return "".join(parts)
        return None

    for node in ast.walk(tree):
        try:
            if isinstance(node, ast.Import):
                for a in node.names:
                    out["imports"].add(a.name.split(".")[0])
            elif isinstance(node, ast.ImportFrom):
                mod = node.module or ""
                if mod:
                    out["imports"].add(mod.split(".")[0])
                else:
                    for a in node.names:
                        out["imports"].add(a.name.split(".")[0])
        except Exception:
            continue
    seen_paths = set()
    for node in ast.walk(tree):
        try:
            if (isinstance(node, ast.BinOp) and isinstance(node.op, ast.Div)) or isinstance(node, ast.Call):
                s = _flatten(node)
                if s and "/" in s and len(s) <= 500 and s not in seen_paths:
                    seen_paths.add(s)
                    out["paths"].append(s)
            elif isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in doc_ids:
                v = node.value
                if 0 < len(v) <= 300 and ("/" in v or v.endswith((".py", ".css", ".js", ".html"))) and v not in seen_paths:
                    seen_paths.add(v)
                    out["paths"].append(v)
        except Exception:
            continue
    return out


def build_evidence(p, tokens=None):
    """⑤ 실사용 역검증 근거 — 참조 코퍼스 밖의 실제 호출·import·실행 영수증.

    tokens 를 주면 그 이름이 파일 원문에 있을 때만 AST 를 돌려 가볍게 유지한다.
    """
    toks = [str(t) for t in (tokens or []) if t]
    ev = []

    def _wanted(txt):
        return (not toks) or any(t in txt for t in toks)

    def _add_py(fp, label):
        try:
            st = fp.stat()
            if st.st_size <= 0 or st.st_size > MAX_REF_FILE_BYTES:
                return
            txt = fp.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            return
        if not _wanted(txt):
            return
        d = _py_code_evidence(txt)
        if d["imports"] or d["paths"]:
            ev.append((label, d))

    def _add_text(label, text):
        if not text or not _wanted(text):
            return
        lines = [ln for ln in text.splitlines() if ln.strip() and not ln.lstrip().startswith("#")]
        if lines:
            ev.append((label, {"imports": set(), "paths": lines}))

    dash = p["dashboard"]
    rdir = dash / "routes"
    if rdir.is_dir():
        try:
            for e in sorted(rdir.glob("*.py")):
                if ".bak" not in e.name:
                    _add_py(e, "route:" + e.name)
        except OSError:
            pass
    zr = p["scripts"] / "zr_modules"
    if zr.is_dir():
        try:
            for e in sorted(zr.glob("*.py")):
                if ".bak" not in e.name:
                    _add_py(e, "zr:" + e.name)
        except OSError:
            pass
    try:
        import subprocess
        r = subprocess.run(["crontab", "-l"], capture_output=True, text=True, timeout=5)
        if r.returncode == 0 and r.stdout.strip():
            _add_text("crontab", r.stdout)
    except Exception:
        pass
    try:
        sr = p["hermes"] / "state" / "scan_registry.json"
        if sr.is_file() and sr.stat().st_size <= MAX_REF_FILE_BYTES:
            reg = json.loads(sr.read_text(encoding="utf-8", errors="ignore"))
            lines = []
            for sc in (reg.get("scanners") or []) if isinstance(reg, dict) else []:
                if isinstance(sc, dict) and sc.get("enabled"):
                    lines.append(" ".join(str(x) for x in (sc.get("cmd") or [])))
            _add_text("scan_registry:enabled", "\n".join(lines))
    except Exception:
        pass
    try:
        md = dash / "shared" / "modules" / "design_registry.json"
        if md.is_file() and md.stat().st_size <= MAX_REF_FILE_BYTES:
            _add_text("design_registry.json", md.read_text(encoding="utf-8", errors="ignore"))
        pdir = dash / "shared" / "modules" / "design_packs"
        if pdir.is_dir():
            for e in sorted(pdir.glob("*/pack.json")):
                try:
                    if e.stat().st_size <= MAX_REF_FILE_BYTES:
                        _add_text("design_pack:" + e.parent.name, e.read_text(encoding="utf-8", errors="ignore"))
                except OSError:
                    continue
    except Exception:
        pass
    return ev


def _evidence_hits(it, evidence):
    """항목 종류에 맞는 경로 규칙으로만 맞춘다(다른 폴더 동명 충돌 방지).

    module → import 루트 == 이름 또는 '.../scripts/<이름>'
    codepack → '.../codepack_modules/<이름>' · design → '.../shared/<이름>'
    """
    tok = str(it.get("_token") or "").strip()
    if not tok or not evidence:
        return []
    kind = it.get("kind")
    if kind == "codepack":
        needles = ["/codepack_modules/" + tok]
    elif kind in ("design_pack", "design_asset"):
        needles = ["/shared/" + tok]
    else:
        needles = ["/scripts/" + tok]
    rxs = [(n, re.compile(re.escape(n) + r"(?![A-Za-z0-9_])")) for n in needles]
    hits = []
    for label, d in evidence:
        ok = False
        if kind == "module" and tok in (d.get("imports") or ()):
            ok = True
        else:
            for pth in d.get("paths") or ():
                for n, rx in rxs:
                    if n in pth and rx.search(pth):
                        ok = True
                        break
                if ok:
                    break
        if ok:
            hits.append(label)
            if len(hits) >= 5:
                break
    return hits


def apply_trust_contract(items, p, prev, evidence=None):
    """①④⑤ — 최신성 필드 기록·변경분만 재사용·실사용 역검증."""
    now_iso = _trust_now_iso()
    prev_items = {}
    if isinstance(prev, dict):
        for pit in prev.get("items") or []:
            if isinstance(pit, dict) and pit.get("id"):
                prev_items[pit["id"]] = pit
    if evidence is None:
        toks = sorted({str(it.get("_token")) for it in items
                       if it.get("status") == "PREPARED_UNWIRED" and it.get("_token")})
        ev = build_evidence(p, tokens=toks)
    else:
        ev = evidence
    scope = len(items)
    flipped = []
    for it in items:
        ssh = _item_source_sha(it)
        it["source_sha"] = ssh
        it["scope_count"] = scope
        pit = prev_items.get(it["id"])
        if ssh == "UNKNOWN":
            it["observed_at"] = "UNKNOWN"
            it["trust_state"] = "UNKNOWN"
        elif pit and pit.get("source_sha") == ssh and pit.get("observed_at") and pit.get("observed_at") != "UNKNOWN":
            it["observed_at"] = pit["observed_at"]
            it["trust_state"] = "REUSED"
        else:
            it["observed_at"] = now_iso
            it["trust_state"] = "FRESH"
        if it.get("status") == "PREPARED_UNWIRED":
            hits = _evidence_hits(it, ev)
            if hits:
                it["status"] = "WIRED_BY_EVIDENCE"
                it["evidence"] = hits
                flipped.append({"id": it["id"], "name": it.get("name"), "evidence": hits})
        it["source_grade"] = _source_grade(it)
    return {"scope_count": scope, "observed_at": now_iso, "flipped": flipped}


def _build_trust_contract(items, prev, trust, counts, order):
    prev_scope = None
    prev_updated = None
    if isinstance(prev, dict):
        prev_updated = prev.get("updated_at")
        prev_scope = prev.get("scope_count")
        if prev_scope is None and isinstance(prev.get("trust_contract"), dict):
            prev_scope = prev["trust_contract"].get("scope_count")
    if prev is not None:
        cmp_ = _scope_compare(prev_scope, counts["total"])
    else:
        cmp_ = {"status": "UNKNOWN", "comparable": False, "reason": "no_previous_index",
                "prev_scope_count": None, "scope_count": counts["total"]}
    delta = None
    if cmp_.get("comparable") and isinstance(prev, dict):
        pc = prev.get("counts") or {}
        delta = {}
        for k in order:
            try:
                pv = int(pc.get(k) or 0)
            except (TypeError, ValueError):
                pv = 0
            delta[k] = int(counts.get(k) or 0) - pv
        try:
            ptotal = int(pc.get("total")) if pc.get("total") is not None else int(counts["total"])
        except (TypeError, ValueError):
            ptotal = int(counts["total"])
        delta["total"] = int(counts["total"]) - ptotal
    by_trust = {}
    by_grade = {}
    obs = []
    for it in items:
        ts = it.get("trust_state", "UNKNOWN")
        by_trust[ts] = by_trust.get(ts, 0) + 1
        sg = it.get("source_grade", "UNKNOWN")
        by_grade[sg] = by_grade.get(sg, 0) + 1
        oa = it.get("observed_at")
        if oa and oa != "UNKNOWN":
            obs.append(str(oa))
    scan_observed = max(obs) if obs else "UNKNOWN"
    flipped = (trust or {}).get("flipped") or []
    return {
        "schema": TRUST_SCHEMA,
        "flag": TRUST_ENV_FLAG,
        "observed_at": scan_observed,
        "scope_count": counts["total"],
        "previous_observed_at": prev_updated,
        "previous_scope_count": prev_scope,
        "compare": cmp_,
        "comparable": bool(cmp_.get("comparable")),
        "delta": delta,
        "delta_blocked": None if cmp_.get("comparable") else cmp_.get("status"),
        "source_grade_order": list(SOURCE_GRADE_ORDER),
        "counts_by_trust": dict(sorted(by_trust.items())),
        "counts_by_source_grade": dict(sorted(by_grade.items())),
        "reverse_verified": {"count": len(flipped), "items": flipped[:50]},
    }


def _stale_dual_times(changed_items):
    """698 axis_time.dual_times 로 발생시각(event_at)·확인시각(observed_at) 산출(0토큰)."""
    obs_at = None
    ev_candidates = []
    try:
        _sd = str(Path(__file__).resolve().parent)
        if _sd not in sys.path:
            sys.path.insert(0, _sd)
        import axis_time as _at
        now_dt = _at._now()
        obs_at = _at.dual_times(now=now_dt).get("observed_at")
        for it in changed_items:
            dt = _at.dual_times(it, now=now_dt)
            if dt.get("event_at"):
                ev_candidates.append(dt["event_at"])
    except Exception:
        obs_at = _trust_now_iso()
        for it in changed_items:
            mt = str(it.get("mtime") or "").strip()
            if mt:
                ev_candidates.append(mt)
    if not obs_at:
        obs_at = _trust_now_iso()
    ev_at = max(ev_candidates) if ev_candidates else obs_at
    return ev_at, obs_at


_CLOSED_TICKET_STATES = frozenset({
    "완료", "보류_중복정리", "아카이브", "취소",
    "closed", "done", "completed", "archived", "cancelled",
})


def _is_ticket_closed(trec):
    """닫힌/완료/아카이브 티켓 판별(STALE 오표시 방지)."""
    if not isinstance(trec, dict):
        return False
    if trec.get("closed") is True:
        return True
    lane = str(trec.get("lane") or "").strip().lower()
    status = str(trec.get("status") or "").strip().lower()
    return lane in _CLOSED_TICKET_STATES or status in _CLOSED_TICKET_STATES


def clear_stale_if_reverified(item, verified_at=None):
    """재확인 시각(verified_at)이 stale_observed_at 이상이면 색인 메타에서만 STALE 해제(원본 수정 0)."""
    if not isinstance(item, dict) or not item.get("stale"):
        return False
    v_at = str(verified_at or item.get("reverified_at") or "").strip()
    obs_at = str(item.get("stale_observed_at") or "").strip()
    if item.get("reverified") is True or (v_at and (not obs_at or v_at >= obs_at)):
        for k in ("stale", "stale_status", "stale_label", "stale_sources", "stale_event_at", "stale_observed_at"):
            item.pop(k, None)
        item["stale_cleared_at"] = v_at or _trust_now_iso()
        return True
    return False


def _hermes_rel_path(path_str, hermes_dir):
    """~/.hermes/... 또는 scripts/... 경로를 hermes 기준 상대경로로 정규화."""
    s = str(path_str or "").strip()
    if not s:
        return None
    if s.startswith("~/.hermes/"):
        return s[len("~/.hermes/"):]
    try:
        rp = Path(s)
        if rp.is_absolute():
            return str(rp.relative_to(hermes_dir))
    except Exception:
        return None
    if not s.startswith("~"):
        return s
    return None


def apply_stale_propagate(items, p, prev):
    """261231-701: 파일 SHA 변경 시 impact_valid_gate(699)·의존성 그물로 과거 정본·후행 문서·열린 티켓에 STALE + 발생/확인시각(698)만 0토큰 부착(원본 수정 0)."""
    if not _stale_propagate_on():
        return {
            "schema": STALE_SCHEMA,
            "flag": "%s=0" % STALE_ENV_FLAG,
            "status": "disabled",
            "zero_token": True,
            "source_overwrite": False,
            "counts": {"changed_sources": 0, "stale_docs": 0, "stale_tickets": 0, "stale_dependents": 0, "stale_items": 0},
        }
    if not isinstance(prev, dict) or not (prev.get("items") or []):
        return {
            "schema": STALE_SCHEMA,
            "flag": "%s=1" % STALE_ENV_FLAG,
            "status": "baseline",
            "zero_token": True,
            "source_overwrite": False,
            "changed_sources": [],
            "stale_docs": [],
            "stale_tickets": [],
            "stale_dependents": [],
            "counts": {"changed_sources": 0, "stale_docs": 0, "stale_tickets": 0, "stale_dependents": 0, "stale_items": 0},
        }

    prev_items = {}
    for pit in prev.get("items") or []:
        if isinstance(pit, dict) and pit.get("id"):
            prev_items[pit["id"]] = pit

    changed_items = []
    for it in items:
        cur_sha = it.get("source_sha") or _item_source_sha(it)
        pit = prev_items.get(it.get("id"))
        if not pit:
            continue
        prev_sha = pit.get("source_sha") or ""
        if prev_sha and cur_sha and prev_sha != "UNKNOWN" and cur_sha != "UNKNOWN" and prev_sha != cur_sha:
            changed_items.append(it)

    if not changed_items:
        # 변경 없음 → 기존 stale 표시만 멱등 유지(바이트 동일 보장)
        stale_keys = ("stale", "stale_status", "stale_label", "stale_sources", "stale_event_at", "stale_observed_at")
        carried = 0
        for it in items:
            pit = prev_items.get(it.get("id"))
            if pit and pit.get("stale") and (it.get("source_sha") or _item_source_sha(it)) == pit.get("source_sha"):
                for k in stale_keys:
                    if k in pit:
                        it[k] = pit[k]
                if not clear_stale_if_reverified(it):
                    carried += 1
        prev_sp = prev.get("stale_propagate") if isinstance(prev.get("stale_propagate"), dict) else None
        if prev_sp and prev_sp.get("status") == "stale_detected" and carried > 0:
            return prev_sp
        return {
            "schema": STALE_SCHEMA,
            "flag": "%s=1" % STALE_ENV_FLAG,
            "status": "clean",
            "zero_token": True,
            "source_overwrite": False,
            "changed_sources": [],
            "stale_docs": [],
            "stale_tickets": [],
            "stale_dependents": [],
            "counts": {"changed_sources": 0, "stale_docs": 0, "stale_tickets": 0, "stale_dependents": 0, "stale_items": carried},
        }

    ev_at, obs_at = _stale_dual_times(changed_items)
    hermes_dir = p["hermes"]
    changed_ids = {it["id"] for it in changed_items if it.get("id")}
    changed_names = set()
    changed_ref_targets = set()
    changed_rels = []
    changed_sources_out = []
    for it in changed_items:
        nm = str(it.get("name") or "").strip()
        if nm:
            changed_names.add(nm)
            changed_names.add(os.path.basename(nm.rstrip("/")))
        for rf in it.get("ref_files") or []:
            if rf:
                changed_ref_targets.add(str(rf))
        rel = _hermes_rel_path(it.get("path"), hermes_dir)
        if rel:
            changed_rels.append(rel)
            changed_names.add(os.path.basename(rel))
        changed_sources_out.append({
            "id": it.get("id"),
            "name": nm,
            "path": it.get("path"),
            "prev_sha": (prev_items.get(it.get("id")) or {}).get("source_sha"),
            "source_sha": it.get("source_sha"),
            "event_at": ev_at,
            "observed_at": obs_at,
        })

    # 1) impact_valid_gate(699) 의존성 그물 조회
    dep_rels = set()
    gate_invalidated = []
    if changed_rels:
        try:
            _sd = str(Path(__file__).resolve().parent)
            if _sd not in sys.path:
                sys.path.insert(0, _sd)
            import impact_valid_gate as _ivg
            gres = _ivg.run_gate(hermes_dir, changed_rels, hops=2)
            cset = set(gres.get("changed") or [])
            for r in gres.get("retest_needed") or []:
                if r not in cset:
                    dep_rels.add(r)
            gate_invalidated = list(gres.get("invalidated") or [])[:50]
        except Exception:
            pass

    # 2) dependency_mesh.json 조회 (과거 정본·후행 문서·열린/대기 티켓)
    stale_docs_map = {}
    stale_tickets_map = {}
    mesh_affected = set()
    lookup_tokens = set(changed_names)
    for r in dep_rels:
        lookup_tokens.add(r)
        lookup_tokens.add(os.path.basename(r))

    mp = hermes_dir / "state" / "dependency_mesh.json"
    if mp.is_file():
        try:
            mesh = json.loads(mp.read_text(encoding="utf-8"))
            files_m = mesh.get("files") if isinstance(mesh.get("files"), dict) else {}
            tickets_m = mesh.get("tickets") if isinstance(mesh.get("tickets"), dict) else {}
            maps_m = mesh.get("maps") if isinstance(mesh.get("maps"), dict) else {}

            def _add_doc(name, reason):
                if not name or name in stale_docs_map:
                    return
                stale_docs_map[name] = {
                    "name": name, "status": "STALE", "label": STALE_LABEL,
                    "reason": reason, "event_at": ev_at, "observed_at": obs_at,
                }

            def _add_ticket(tid, reason):
                if not tid:
                    return
                trec = tickets_m.get(tid) if isinstance(tickets_m.get(tid), dict) else {}
                if _is_ticket_closed(trec):
                    return
                lane = str(trec.get("lane") or "")
                if tid not in stale_tickets_map:
                    stale_tickets_map[tid] = {
                        "id": tid, "lane": lane or "대기", "title": trec.get("title") or "",
                        "status": "STALE", "label": STALE_LABEL,
                        "reason": reason, "event_at": ev_at, "observed_at": obs_at,
                    }

            for fk, frec in files_m.items():
                if not isinstance(frec, dict):
                    continue
                f_rel = _hermes_rel_path(frec.get("path"), hermes_dir)
                if fk in lookup_tokens or frec.get("name") in lookup_tokens or (f_rel and f_rel in lookup_tokens):
                    for dm in frec.get("maps") or []:
                        _add_doc(dm, "mesh.files.maps:%s" % fk)
                    for tid in frec.get("active_tickets") or []:
                        _add_ticket(tid, "mesh.files.active_tickets:%s" % fk)
                    for tid in frec.get("tickets") or []:
                        _add_ticket(tid, "mesh.files.tickets:%s" % fk)
                    for af in frec.get("affected") or []:
                        mesh_affected.add(str(af))

            for mk, mrec in maps_m.items():
                if not isinstance(mrec, dict):
                    continue
                mfiles = set(str(x) for x in (mrec.get("files") or []))
                if mfiles & lookup_tokens:
                    _add_doc(mrec.get("name") or mk, "mesh.maps.files")

            for tid, trec in tickets_m.items():
                if not isinstance(trec, dict) or _is_ticket_closed(trec):
                    continue
                trefs = set(str(x) for x in (trec.get("files") or []) + (trec.get("body_files") or []))
                if trec.get("target_file"):
                    trefs.add(str(trec.get("target_file")))
                if trefs & lookup_tokens:
                    _add_ticket(tid, "mesh.tickets.files")
        except Exception:
            pass

    all_dep_rels = sorted(dep_rels | mesh_affected)
    stale_dependents_out = [
        {"path": r, "status": "STALE", "label": STALE_LABEL,
         "reason": "dependency_graph", "event_at": ev_at, "observed_at": obs_at}
        for r in all_dep_rels[:100]
    ]

    # 3) 색인 항목에 STALE 표시 부착 (원본 파일 수정 0)
    stale_items_n = 0
    for it in items:
        if it.get("id") in changed_ids:
            continue
        it_rel = _hermes_rel_path(it.get("path"), hermes_dir)
        it_name = str(it.get("name") or "").strip()
        it_refs = set(str(x) for x in (it.get("ref_files") or []))
        hit_sources = set()
        if it_rel and (it_rel in dep_rels or it_rel in mesh_affected):
            hit_sources.add("impact_valid_gate")
        if it_name in stale_docs_map or os.path.basename(it_name) in stale_docs_map:
            hit_sources.add("dependency_mesh")
        if it_name in changed_ref_targets or os.path.basename(it_name) in changed_ref_targets:
            hit_sources.add("ref_files")
        if it_refs & lookup_tokens:
            hit_sources.update(sorted(it_refs & lookup_tokens))
        if hit_sources:
            it["stale"] = True
            it["stale_status"] = "STALE"
            it["stale_label"] = STALE_LABEL
            it["stale_sources"] = sorted(hit_sources)
            it["stale_event_at"] = ev_at
            it["stale_observed_at"] = obs_at
            stale_items_n += 1
            if it.get("kind") in ("ready_diff", "box", "box_nas", "drive", "receipt") and it_name not in stale_docs_map:
                stale_docs_map[it_name] = {
                    "name": it_name, "kind": it.get("kind"), "status": "STALE",
                    "label": STALE_LABEL, "reason": "index_ref_files",
                    "event_at": ev_at, "observed_at": obs_at,
                }

    stale_docs_out = sorted(stale_docs_map.values(), key=lambda x: x["name"])
    stale_tickets_out = sorted(stale_tickets_map.values(), key=lambda x: x["id"])
    return {
        "schema": STALE_SCHEMA,
        "flag": "%s=1" % STALE_ENV_FLAG,
        "status": "stale_detected",
        "zero_token": True,
        "source_overwrite": False,
        "event_at": ev_at,
        "observed_at": obs_at,
        "changed_sources": changed_sources_out[:50],
        "stale_docs": stale_docs_out[:100],
        "stale_tickets": stale_tickets_out[:100],
        "stale_dependents": stale_dependents_out,
        "causal_chain": [
            {
                "source": cs.get("path") or cs.get("name"),
                "prev_sha": cs.get("prev_sha"),
                "cur_sha": cs.get("source_sha"),
                "stale_docs": [d["name"] for d in stale_docs_out[:20]],
                "stale_tickets": [t["id"] for t in stale_tickets_out[:20]],
                "event_at": ev_at,
                "observed_at": obs_at,
            }
            for cs in changed_sources_out[:20]
        ],
        "receipt_invalidated": gate_invalidated,
        "counts": {
            "changed_sources": len(changed_sources_out),
            "stale_docs": len(stale_docs_out),
            "stale_tickets": len(stale_tickets_out),
            "stale_dependents": len(all_dep_rels),
            "stale_items": stale_items_n,
        },
    }


def _speed_copy_legacy_on():
    """261229 COMBO-B: speed_pack_sources 사본 갱신(copy_speed)은 은퇴 — 기본 꺼짐(SPEED_COPY_LEGACY_V1=0).
    켜기: SPEED_COPY_LEGACY_V1=1 (1초 롤백/복귀)."""
    # RETIRED_OFF_261230: SPEED_COPY_LEGACY_V1 은퇴(옛 복사 방식 분기 제거) — 항상 False, 롤백은 백업 복원.
    return False


def _rel(path, home):
    try:
        return str(Path(path).relative_to(home))
    except Exception:
        return str(path)


def _fmt_mtime(ts):
    try:
        return _dt.datetime.fromtimestamp(float(ts)).strftime("%Y-%m-%d %H:%M")
    except Exception:
        return ""


def _dir_stats(path: Path):
    files = py = test = 0
    total = 0
    latest = 0.0
    for dp, ds, fs in os.walk(path):
        ds[:] = [d for d in ds if d not in ("__pycache__", ".git", ".pytest_cache")]
        for f in fs:
            fp = os.path.join(dp, f)
            try:
                st = os.stat(fp)
            except OSError:
                continue
            files += 1
            total += st.st_size
            if st.st_mtime > latest:
                latest = st.st_mtime
            if f.endswith(".py"):
                py += 1
                low = f.lower()
                if low.startswith("test_") or low.endswith("_test.py") or "/tests/" in fp.replace(os.sep, "/"):
                    test += 1
    return {"files": files, "py": py, "test": test, "bytes": total, "mtime": latest}


def _mk_item(kind, name, token=None, path="", bytes_=None, files=None, mtime=None, note="", flags=None, py=0):
    return {
        "id": "%s:%s" % (kind, name),
        "kind": kind,
        "name": name,
        "path": path,
        "status": "SPEC_ONLY",
        "bytes": bytes_ if bytes_ is not None else None,
        "files": files if files is not None else None,
        "refs": None,
        "ref_files": [],
        "mtime": _fmt_mtime(mtime) if mtime else "",
        "note": note,
        "_token": token,
        "_flags": flags or [],
        "_py": py,
    }


# ────────────────────────────────────────────────────────────── 수집
def _is_module_dir(name):
    if name.startswith(("_", ".")):
        return False
    if name.startswith(("archive", "backup", "review_c")):
        return False
    if name in MODULE_EXCLUDE_EXACT:
        return False
    return "_" in name


def collect_modules(p):
    out = []
    sd = p["scripts"]
    if not sd.is_dir():
        return out
    for e in sorted(sd.iterdir()):
        try:
            if not e.is_dir():
                continue
        except OSError:
            continue
        if not _is_module_dir(e.name):
            continue
        st = _dir_stats(e)
        if st["py"] <= 0:
            continue
        note = "py %d개" % st["py"] + (" · 테스트 %d개" % st["test"] if st["test"] else "")
        out.append(_mk_item("module", e.name + "/", token=e.name, path=_rel(e, p["home"]),
                            bytes_=st["bytes"], files=st["files"], mtime=st["mtime"], note=note, py=st["py"]))
    return out


def collect_design(p):
    out = []
    sh = p["shared"]
    if not sh.is_dir():
        return out
    for e in sorted(sh.iterdir()):
        try:
            n = e.name
            isd = e.is_dir()
        except OSError:
            continue
        if isd:
            if n.startswith("design_"):
                st = _dir_stats(e)
                out.append(_mk_item("design_pack", n + "/", token=n, path=_rel(e, p["home"]),
                                    bytes_=st["bytes"], files=st["files"], mtime=st["mtime"],
                                    note="파일 %d개" % st["files"], py=st["py"]))
            continue
        try:
            if not e.is_file():
                continue
        except OSError:
            continue
        n = e.name
        if not (DESIGN_RE.match(n) or ("preview" in n.lower() and n.endswith((".html", ".css", ".js")))):
            continue
        try:
            st = e.stat()
        except OSError:
            continue
        kind = "design_html" if n.endswith((".html", ".htm")) else "design_asset"
        out.append(_mk_item(kind, n, token=n, path=_rel(e, p["home"]),
                            bytes_=st.st_size, files=1, mtime=st.st_mtime, note=""))
    return out


def collect_drive(p):
    out = []
    fp = p["drive_cache"]
    if not fp.is_file():
        return out
    try:
        d = json.loads(fp.read_text(encoding="utf-8", errors="ignore"))
    except Exception:
        return out
    entries = []

    def _add(v):
        if isinstance(v, list):
            for e in v:
                if isinstance(e, dict):
                    nm = str(e.get("Name") or e.get("name") or e.get("Path") or "").strip()
                    mt = str(e.get("ModTime") or e.get("modifiedTime") or "")[:10]
                    entries.append((nm, mt))
                elif isinstance(e, str):
                    entries.append((e.strip(), ""))
        elif isinstance(v, dict):
            for vv in v.values():
                if isinstance(vv, list):
                    _add(vv)

    if isinstance(d, dict):
        for k in ("root", "archive", "kept"):
            if k in d:
                _add(d.get(k))
    seen = set()
    for nm, mt in entries:
        if not nm or nm in seen:
            continue
        seen.add(nm)
        out.append(_mk_item("drive", nm, path="gdrive", note=("드라이브 " + mt) if mt else "드라이브"))
    return out


def collect_receipts(p):
    out = []
    fp = p["receipts"]
    if not fp.is_file():
        return out
    try:
        lines = fp.read_text(encoding="utf-8", errors="ignore").splitlines()
    except OSError:
        return out
    seen = {}
    for ln in lines:
        if not ln.strip():
            continue
        cols = ln.split("\t")
        nm = (cols[1] if len(cols) > 1 else cols[0]).strip()
        state = (cols[5] if len(cols) > 5 else "").strip()
        date = (cols[0] or "")[:10]
        if nm and nm not in seen:
            seen[nm] = (date, state)
    for nm in sorted(seen):
        date, state = seen[nm]
        out.append(_mk_item("receipt", nm, path="state/cloud_comm_receipts.tsv",
                            note=("영수증 %s " % date + state).strip()))
    return out


def collect_boxes(p):
    out = []
    pairs = [("box", p["project_box"]), ("box_nas", p["nas"] / "총괄_함")]
    for kind, root in pairs:
        try:
            if not root.is_dir():
                continue
            entries = sorted(root.iterdir())
        except OSError:
            continue
        for e in entries:
            try:
                if not e.is_file():
                    continue
                st = e.stat()
            except OSError:
                continue
            note = "%sB" % format(st.st_size, ",") if kind == "box" else "NAS · %sB" % format(st.st_size, ",")
            out.append(_mk_item(kind, e.name, path=_rel(e, p["home"]) if kind == "box" else "",
                                bytes_=None, files=None, mtime=st.st_mtime, note=note))
    return out


def collect_codepack(p):
    out = []
    root = p["scripts"] / "codepack_modules"
    if not root.is_dir():
        return out
    for e in sorted(root.iterdir()):
        try:
            if not e.is_dir() or e.name.startswith(("_", ".")):
                continue
        except OSError:
            continue
        st = _dir_stats(e)
        out.append(_mk_item("codepack", e.name + "/", token=e.name, path=_rel(e, p["home"]),
                            bytes_=st["bytes"], files=st["files"], mtime=st["mtime"],
                            note="파일 %d개 · py %d개" % (st["files"], st["py"]), py=st["py"]))
    return out


def collect_ready_diff(p, max_depth=5):
    out = []
    root = p["hermes"]
    if not root.is_dir():
        return out
    base = len(root.parts)
    for dp, ds, fs in os.walk(root):
        d = Path(dp)
        depth = len(d.parts) - base
        ds[:] = [x for x in ds if x not in SKIP_WALK and not x.startswith(("_", "."))]
        if depth >= max_depth:
            ds[:] = []
        for f in fs:
            if not (f.startswith("READY_DIFF_") and f.endswith(".md")):
                continue
            fp = d / f
            try:
                st = fp.stat()
            except OSError:
                continue
            try:
                txt = fp.read_text(encoding="utf-8", errors="ignore")[:40000]
            except OSError:
                txt = ""
            # diff 추가줄('+')의 플래그만 '이 문서가 제안하는 스위치'로 본다(문맥에 인용된 기존 플래그 오탐 방지)
            plus_txt = "\n".join(ln for ln in txt.splitlines() if ln.startswith("+"))
            flags = list(dict.fromkeys(FLAG_RE.findall(plus_txt)))[:3] \
                or list(dict.fromkeys(FLAG_RE.findall(txt)))[:3]
            out.append(_mk_item("ready_diff", f, path=_rel(fp, p["home"]),
                                bytes_=st.st_size, files=1, mtime=st.st_mtime, flags=flags))
    return out


def collect_runtime(p):
    """261229 SLOT2: 운영 실행 파일 색인 — 대시보드 루트 HTML 화면 + scripts 루트·zr_modules 의 *.py.
    통계코어 Top10 고장/충돌 파일(shift.html·collab.html·work_core.py·zr_queue.py 등)이
    색인 행으로 없어 research_core_5maps brief 의 stats_warning 이 안 뜨던 구멍을 막는다.
    참조 판정 없이 WIRED(운영 실행 파일). 롤백(1초): MAP_AUTO_SYNC_RUNTIME_V1=0."""
    out = []
    if os.environ.get("MAP_AUTO_SYNC_RUNTIME_V1", "1").strip() == "0":
        return out
    dash = p["dashboard"]
    if dash.is_dir():
        for e in sorted(dash.iterdir()):
            try:
                if not e.is_file() or e.suffix != ".html":
                    continue
                st = e.stat()
            except OSError:
                continue
            out.append(_mk_item("app_html", e.name, path=_rel(e, p["home"]),
                                bytes_=st.st_size, files=1, mtime=st.st_mtime, note=""))
    sd = p["scripts"]
    if sd.is_dir():
        dirs = [sd]
        zr = sd / "zr_modules"
        if zr.is_dir():
            dirs.append(zr)
        for d in dirs:
            for e in sorted(d.iterdir()):
                try:
                    if not e.is_file() or e.suffix != ".py" or ".bak" in e.name:
                        continue
                    st = e.stat()
                except OSError:
                    continue
                out.append(_mk_item("core_script", e.name, path=_rel(e, p["home"]),
                                    bytes_=st.st_size, files=1, mtime=st.st_mtime, note=""))
    # 261229 S4: 앱 모듈 JS — 대시보드의 *_src/modules·*-v2/modules·shared/modules/*.js 도 색인한다.
    #   통계코어 고장 Top10 의 shift_src/modules/00-core.js·97-boot.js·20-calendar.js·82-worklife.js 가
    #   색인 행이 없어 research_core_5maps brief 의 stats_warning 이 16/20 에서 멈추던 구멍(→20/20).
    #   롤백(1초): MAP_AUTO_SYNC_MODULES_JS_V1=0 → 예전처럼 색인 안 함.
    if os.environ.get("MAP_AUTO_SYNC_MODULES_JS_V1", "1").strip() == "0":
        return out
    if dash.is_dir():
        for sub in sorted(dash.iterdir()):
            try:
                if not sub.is_dir():
                    continue
                if not (sub.name.endswith("_src") or sub.name.endswith("-v2") or sub.name == "shared"):
                    continue
                mdir = sub / "modules"
                if not mdir.is_dir():
                    continue
                for e in sorted(mdir.glob("*.js")):
                    try:
                        if not e.is_file():
                            continue
                        st = e.stat()
                    except OSError:
                        continue
                    out.append(_mk_item("core_module", e.name, path=_rel(e, p["home"]),
                                        bytes_=st.st_size, files=1, mtime=st.st_mtime, note=""))
            except OSError:
                continue
    return out


def collect_all(p):
    items = []
    for fn in (collect_modules, collect_design, collect_drive, collect_receipts,
               collect_boxes, collect_codepack, collect_runtime, collect_ready_diff):
        try:
            items.extend(fn(p) or [])
        except Exception as ex:  # 개별 소스 실패가 전체를 막지 않는다
            print("[map_auto_sync] source %s skip: %s" % (fn.__name__, ex), file=sys.stderr)
    # 같은 id 중복 제거(첫 것 유지)
    seen = set()
    uniq = []
    for it in items:
        if it["id"] in seen:
            continue
        seen.add(it["id"])
        uniq.append(it)
    return uniq


# ────────────────────────────────────────────────────────────── 참조 코퍼스
def build_corpus(p):
    """운영 코드/HTML/systemd 참조 코퍼스: list[(Path, text)] — prod 만 WIRED 판정에 쓴다."""
    cand = []

    def add(path: Path):
        try:
            if not path.is_file():
                return
            st = path.stat()
        except OSError:
            return
        if st.st_size <= 0 or st.st_size > MAX_REF_FILE_BYTES:
            return
        cand.append(path)

    sd = p["scripts"]
    if sd.is_dir():
        try:
            for e in sorted(sd.iterdir()):
                if e.is_file() and e.suffix in (".py", ".sh") and ".bak" not in e.name \
                        and e.name not in ("map_auto_sync.py", "map_lookup.py"):
                    add(e)
        except OSError:
            pass

    dash = p["dashboard"]
    if dash.is_dir():
        try:
            for e in sorted(dash.iterdir()):
                if e.is_file() and e.suffix in (".html", ".js", ".css", ".py"):
                    add(e)
        except OSError:
            pass
        try:
            for d in sorted(dash.iterdir()):
                if d.is_dir() and not d.name.startswith(("_", ".")) and d.name != "static":
                    for e in sorted(d.iterdir()):
                        if e.is_file() and e.suffix in (".html", ".js", ".css"):
                            add(e)
        except OSError:
            pass
        for sub in ("js", "css"):
            xd = dash / "static" / sub
            if xd.is_dir():
                try:
                    for e in sorted(xd.iterdir()):
                        if e.is_file() and e.suffix in (".js", ".css"):
                            add(e)
                except OSError:
                    pass

    sh = p["shared"]
    if sh.is_dir():
        try:
            for e in sorted(sh.iterdir()):
                if not e.is_file() or e.suffix not in (".css", ".js", ".json"):
                    continue
                if e.name == "banned_assets.json":
                    continue  # 금지 목록은 참조 근거로 세지 않는다
                low = e.name.lower()
                if "preview" in low or "gallery" in low:
                    continue  # 쇼케이스는 WIRED 근거로 세지 않는다
                add(e)
        except OSError:
            pass

    sy = p["systemd"]
    if sy.is_dir():
        try:
            for e in sorted(sy.iterdir()):
                if e.is_file() and e.suffix in (".service", ".timer"):
                    add(e)
        except OSError:
            pass

    corpus = []
    total = 0
    for fp in cand:
        try:
            data = fp.read_bytes()
        except OSError:
            continue
        total += len(data)
        if total > MAX_CORPUS_BYTES:
            break
        corpus.append((fp, data.decode("utf-8", "ignore")))
    return corpus


def apply_refs_and_status(items, corpus):
    tokens = {}
    for it in items:
        tok = it.get("_token")
        if tok:
            tokens[tok] = it["id"]
    refs = {}
    if tokens and corpus:
        blob = "\n".join(t for _, t in corpus)
        # 1) 코퍼스 전체 단어 집합으로 후보만 추린다(식별자 통째 토큰만)
        words = set(re.findall(r"[A-Za-z0-9_.-]{3,}", blob))
        cand = [t for t in tokens if t in words]
        # 2) 후보 토큰만 파일별로 귀속(부분문자열 포함 판정 — 식별자로 이미 확인됨)
        for tok in cand:
            iid = tokens[tok]
            hit = {}
            for fp, text in corpus:
                if fp.name == tok:
                    continue
                if tok in text:
                    hit[str(fp)] = fp.name
                    if len(hit) >= 8:
                        break
            if hit:
                refs[iid] = hit
    for it in items:
        hmap = refs.get(it["id"], {})
        rc = len(hmap)
        it["refs"] = rc if it.get("_token") else None
        it["ref_files"] = sorted(set(hmap.values()))[:3]
        k = it["kind"]
        if k in ("module", "design_asset", "design_pack"):
            it["status"] = "WIRED" if rc > 0 else "PREPARED_UNWIRED"
        elif k == "design_html":
            it["status"] = "SPEC_ONLY"  # 미리보기·갤러리 HTML 은 참조돼도 시안 단계
        elif k in RUNTIME_KINDS:
            it["status"] = "WIRED"  # 261229 SLOT2: 운영 실행 파일(대시보드 화면·핵심 스크립트)
        elif k == "codepack":
            it["status"] = "WIRED" if rc > 0 else ("PREPARED_UNWIRED" if it.get("_py", 0) > 0 else "SPEC_ONLY")
        elif k == "ready_diff":
            flags = it.get("_flags") or []
            hit = [f for f in flags if f in blob]
            if hit:
                it["note"] = "적용: 반영됨(%s)" % ", ".join(hit)
            elif flags:
                it["note"] = "적용: 대기(%s 코드에 없음)" % ", ".join(flags)
            else:
                it["note"] = "적용: 미확인(플래그 없음)"
            it["status"] = "SPEC_ONLY"
        else:
            it["status"] = "SPEC_ONLY"
    return items


# ────────────────────────────────────────────────────────────── 출력물
def _public(it):
    return {k: v for k, v in it.items() if not k.startswith("_")}


def _note_text(it):
    """TSV/블록에 쓰는 한 줄 설명 (이름·상태 제외)."""
    bits = [KIND_LABEL.get(it["kind"], it["kind"])]
    if it["kind"] != "receipt" and it.get("path"):
        bits.append(it["path"])
    if it["kind"] == "module" and it.get("files") is not None:
        bits.append("파일 %s개" % it["files"])
    if it["kind"] != "drive" and it.get("bytes") is not None:
        bits.append("%sB" % format(it["bytes"], ","))
    if it.get("refs") is not None:
        bits.append("참조 %d" % it["refs"])
    if it.get("note"):
        bits.append(it["note"])
    return " · ".join(str(b) for b in bits if b not in (None, ""))


def _md_line(it):
    return "- [%s] `%s` — %s" % (it["status"], it["name"], _note_text(it))


def content_hash(items):
    pub = [_public(it) for it in items]
    blob = json.dumps(pub, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


def build_block(items, h):
    # 261229 SLOT2: 운영 실행 파일(app_html·core_script)은 TSV/JSON 색인에만 수록 — INDEX.md 블록 크기 유지
    listed = [it for it in items if it.get("kind") not in RUNTIME_KINDS]
    rt_n = len(items) - len(listed)
    _order = _status_order()
    counts = {s: 0 for s in _order}
    for it in listed:
        counts[it["status"]] = counts.get(it["status"], 0) + 1
    _ev_n = counts.get("WIRED_BY_EVIDENCE", 0)
    lines = [
        START,
        "## 자동 자산 색인 — 새 모듈·디자인 시안·드라이브 문서 (map_auto_sync.py v%s · 0원 · 멱등 · 해시 %s)" % (VERSION, h[:8]),
        "> 총 %d건 — WIRED %d%s · PREPARED_UNWIRED %d · SPEC_ONLY %d · 조회 `python3 ~/.hermes/scripts/map_lookup.py <키워드>` · JSON `~/.hermes/data/auto_asset_index.json`" % (
            len(listed), counts.get("WIRED", 0), (" · WIRED_BY_EVIDENCE %d" % _ev_n) if _ev_n else "",
            counts.get("PREPARED_UNWIRED", 0), counts.get("SPEC_ONLY", 0)),
        "> 운영 실행 파일 %d건(앱 화면·핵심 스크립트)은 TSV/JSON 에만 수록 — `map_lookup.py <파일명>`" % rt_n,
        "> 위 본문 무수정 · 이 블록만 파일 끝에서 멱등 교체 · 롤백 `MAP_AUTO_SYNC_V1=0` 또는 `map_auto_sync.py --rollback`",
    ]
    for st in _order:
        grp = [it for it in listed if it["status"] == st]
        if not grp:
            continue
        lines.append("### %s (%d)" % (st, len(grp)))
        for it in grp:
            lines.append(_md_line(it))
    lines.append(END)
    return "\n".join(lines)


def _strip_block(text):
    i = text.find(START)
    if i < 0:
        return text
    j = text.find(END, i)
    if j < 0:
        return text[:i]
    return text[:i]


def _norm_body(body):
    b = body.rstrip("\n")
    return (b + "\n") if b else ""


def _compose(body, block):
    b = _norm_body(body)
    if not b:
        return block + "\n"
    return b + "\n" + block + "\n"


def _atomic_write(path: Path, data: bytes, backup=False):
    path.parent.mkdir(parents=True, exist_ok=True)
    if backup:
        bak = path.with_name(path.name + BACKUP_SUFFIX)
        if not bak.exists() and path.exists():
            try:
                shutil.copy2(path, bak)
            except OSError:
                pass
    tmp = path.with_name(path.name + ".tmp.%d" % os.getpid())
    with open(tmp, "wb") as fh:
        fh.write(data)
        fh.flush()
        os.fsync(fh.fileno())
    os.replace(tmp, path)


def sync_index_copies(p, block, dry_run=False):
    res = {"canon": str(p["canon"]), "canon_exists": False, "copies": {}, "drift_fixed": []}
    canon_body = None
    try:
        if p["canon"].is_file():
            txt = p["canon"].read_text(encoding="utf-8", errors="replace")
            canon_body = _norm_body(_strip_block(txt))
            res["canon_exists"] = True
    except OSError:
        pass
    for key in ("mirror_nas", "mirror_local", "copy_speed"):
        if key == "copy_speed" and not _speed_copy_legacy_on():
            res["copies"][key] = {"path": str(p[key]), "action": "legacy_retired"}
            continue
        cp = p[key]
        try:
            cur = cp.read_text(encoding="utf-8", errors="replace") if cp.is_file() else None
        except OSError:
            cur = None
        cur_body = _norm_body(_strip_block(cur)) if cur is not None else ""
        if canon_body:
            if cur is None or cur_body != canon_body:
                body = canon_body
                action = "synced_from_canon"
            else:
                body = cur_body
                action = "unchanged"
        else:
            if cur is None:
                res["copies"][key] = {"path": str(cp), "action": "skip_missing"}
                continue
            body = cur_body
            action = "unchanged"
        new_txt = _compose(body, block)
        if new_txt != (cur or ""):
            if action == "unchanged":
                action = "block_updated"
            if not dry_run:
                _atomic_write(cp, new_txt.encode("utf-8"), backup=True)
            if action == "synced_from_canon":
                res["drift_fixed"].append(key)
        res["copies"][key] = {"path": str(cp), "action": action, "bytes": len(new_txt.encode("utf-8"))}
    # core_kit 로컬 미러 빠른 경로(크기·mtime 같으면 로컬만 읽음)를 살리려면 mtime 을 맞춘다
    if not dry_run:
        try:
            if p["mirror_nas"].is_file() and p["mirror_local"].is_file():
                sn = p["mirror_nas"].stat()
                sl = p["mirror_local"].stat()
                if sn.st_size == sl.st_size:
                    os.utime(p["mirror_local"], ns=(sn.st_atime_ns, sn.st_mtime_ns))
        except OSError:
            pass
    return res


def write_json(p, items, h, counts, extra):
    out = p["out_json"]
    old = None
    if out.is_file():
        try:
            old = json.loads(out.read_text(encoding="utf-8"))
        except Exception:
            old = None
    if isinstance(old, dict) and old.get("content_hash") == h:
        if old.get("axis3") == extra.get("axis3") and old.get("causal_impact") == extra.get("causal_impact"):
            return False  # 내용 같음 → 바이트 동일 유지
    now = _dt.datetime.now().astimezone()
    payload = {
        "schema": SCHEMA,
        "generator": "map_auto_sync.py",
        "version": VERSION,
        "content_hash": h,
        "updated_at": now.isoformat(timespec="seconds"),
        "scan_epoch": round(time.time(), 3),
        "counts": counts,
        "lookup_cmd": "python3 ~/.hermes/scripts/map_lookup.py <키워드>",
        "index_files": extra.get("index_files"),
        "sources": extra.get("sources"),
    }
    if extra.get("trust_contract") is not None:
        payload["trust_contract"] = extra["trust_contract"]
        payload["scope_count"] = extra["trust_contract"].get("scope_count")
        payload["observed_at"] = extra["trust_contract"].get("observed_at")
    if extra.get("stale_propagate") is not None:
        payload["stale_propagate"] = extra["stale_propagate"]
    if extra.get("axis3") is not None:
        payload["axis3"] = extra["axis3"]   # 261231 통합: 공간축 전파 결과를 색인에 남긴다(계산만 하고 버리던 것)
    if extra.get("evidence_autofill") is not None:
        payload["evidence_autofill"] = extra["evidence_autofill"]   # 270101 5지도 빈칸 자동연결 요약
    if extra.get("causal_impact") is not None:
        payload["causal_impact"] = extra["causal_impact"]   # 270101 인과 기반 선제 대응(정적 참조 vs 실측 인과)
    payload["items"] = [_public(it) for it in items]
    data = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    _atomic_write(out, data)
    return True


def write_tsv(p, items):
    out = p["out_tsv"]
    lines = ["\t".join(("status", "kind", "name", "path", "refs", "bytes", "note"))]
    for it in items:
        note = _note_text(it).replace("\t", " ").replace("\n", " ")
        lines.append("\t".join((
            it["status"], it["kind"], str(it["name"]).replace("\t", " "),
            str(it.get("path") or "").replace("\t", " "),
            "" if it.get("refs") is None else str(it["refs"]),
            "" if it.get("bytes") is None else str(it["bytes"]),
            note,
        )))
    data = ("\n".join(lines) + "\n").encode("utf-8")
    try:
        if out.is_file() and out.read_bytes() == data:
            return False
    except OSError:
        pass
    _atomic_write(out, data)
    return True


# ────────────────────────────────────────────────────────────── KG 고립 노드 연결
_KG_REF = re.compile(r"[\w./-]+")
_KG_REFERENCE_SUFFIXES = {".py", ".sh", ".md"}


def _kg_name_index(rows, kinds):
    names = {}
    for node_id, kind, _ in rows:
        if kind in kinds:
            name = Path(node_id.partition(":")[2]).name
            if name:
                names.setdefault(name, []).append(node_id)
    return {name: ids[0] for name, ids in names.items() if len(ids) == 1}


def _kg_references(text, names):
    for match in _KG_REF.finditer(text):
        name = Path(match.group().rstrip(".")).name
        if name in names:
            yield name, names[name]


def _kg_graph_edges(graph_path, rows, add):
    try:
        graph = json.loads(graph_path.read_bytes())
    except FileNotFoundError:
        return "missing"
    except (OSError, ValueError, RecursionError):
        return "invalid"
    raw_edges = (
        graph.get("edges") if isinstance(graph, dict) and isinstance(graph.get("edges"), list)
        else (graph.get("links") if isinstance(graph, dict) else None)
    )
    if not isinstance(graph, dict) or not isinstance(graph.get("nodes"), list) or not isinstance(raw_edges, list):
        return "invalid"

    paths = {}
    for node_id, kind, title in rows:
        if kind == "file" and title and Path(title).is_absolute():
            path = Path(title)
            paths[str(path)] = node_id
            # Graphify code scans the scripts tree, while KG persists absolute paths.
            _, marker, relative = path.as_posix().rpartition("/.hermes/scripts/")
            if marker and relative:
                paths[relative] = node_id

    endpoints = {}
    for node in graph["nodes"]:
        if not isinstance(node, dict):
            continue
        graph_id, source = node.get("id"), node.get("source_file")
        if isinstance(graph_id, str) and isinstance(source, str):
            endpoint = paths.get(str(Path(source)))
            if endpoint:
                endpoints[graph_id] = endpoint

    for edge in raw_edges:
        if not isinstance(edge, dict):
            continue
        src, rel, dst = (edge.get(key) for key in ("source", "relation", "target"))
        if rel in ("imports", "calls") and isinstance(src, str) and isinstance(dst, str):
            if src in endpoints and dst in endpoints:
                add(endpoints[src], rel, endpoints[dst], "graphify:graph.json:" + rel)
    return "ok"


def _kg_orphan_link(p):
    if os.environ.get("KG_ORPHAN_LINK_V1", "1").strip().lower() in ("0", "false", "off", "no"):
        return None

    hermes = p["hermes"]
    db = hermes / "data" / "kg.db"
    if not db.is_file():
        return {"added": 0, "graph": "skipped", "target_files": False}
    with closing(sqlite3.connect(db.as_uri() + "?mode=rw", uri=True, timeout=1.0)) as con:
        rows = con.execute(
            "SELECT id, kind, title FROM nodes WHERE kind IN ('file','doc','skill','ticket')"
        ).fetchall()
        has_targets = any(col[1] == "target_files" for col in con.execute("PRAGMA table_info(nodes)"))
        targets = dict(con.execute("SELECT id, target_files FROM nodes WHERE kind = 'ticket'")) if has_targets else {}
        orphan_ids = {row[0] for row in con.execute(
            "SELECT id FROM nodes WHERE NOT EXISTS (SELECT 1 FROM edges WHERE src = nodes.id) "
            "AND NOT EXISTS (SELECT 1 FROM edges WHERE dst = nodes.id)"
        )}
        candidates = {}

        def add(src, rel, dst, evidence):
            if src != dst and (src in orphan_ids or dst in orphan_ids):
                candidates.setdefault((src, rel, dst), evidence)

        graph_status = _kg_graph_edges(
            hermes / "data" / "graphify_code" / "graphify-out" / "graph.json", rows, add
        )
        named_assets = _kg_name_index(rows, {"file", "doc"})
        skill_refs = {name: node_id for name, node_id in named_assets.items()
                      if Path(name).suffix in _KG_REFERENCE_SUFFIXES}
        ticket_refs = _kg_name_index(rows, {"file", "skill"})

        for node_id, kind, title in rows:
            if kind == "skill":
                slug = node_id.partition(":")[2]
                if not slug or Path(slug).name != slug or slug in (".", ".."):
                    continue
                doc = hermes / "skills" / slug / "SKILL.md"
                try:
                    lines = doc.read_text(encoding="utf-8").splitlines()
                except (OSError, UnicodeError):
                    continue
                body_start = 0
                if lines and lines[0].strip() == "---":
                    for index, line in enumerate(lines[1:], 1):
                        if line.strip() in ("---", "..."):
                            body_start = index + 1
                            break
                for index in range(body_start, len(lines)):
                    for name, dst in _kg_references(lines[index], skill_refs):
                        add(node_id, "uses_file", dst, f"skills/{slug}/SKILL.md:{index + 1}:{name}")
            elif kind == "ticket":
                for field, value in (("title", title), ("target_files", targets.get(node_id))):
                    if isinstance(value, str):
                        for name, dst in _kg_references(value, ticket_refs):
                            add(node_id, "touches", dst, f"ticket:{field}:{name}")

        by_rel = {}
        with con:
            for (src, rel, dst), evidence in sorted(candidates.items()):
                cur = con.execute(
                    "INSERT OR IGNORE INTO edges(src, rel, dst, evidence) "
                    "SELECT a.id, ?, b.id, ? FROM nodes AS a, nodes AS b "
                    "WHERE a.id = ? AND b.id = ?",
                    (rel, evidence, src, dst),
                )
                if cur.rowcount:
                    by_rel[rel] = by_rel.get(rel, 0) + cur.rowcount
        return {"added": sum(by_rel.values()), "by_rel": by_rel,
                "graph": graph_status, "target_files": has_targets}


# ══════════════════ 270101 MAP_EVIDENCE_AUTOFILL_V1 — 5지도 빈칸 0토큰 자동연결 ══════════════════
#   기존 검증 영수증(kg.db hive_deps·hive_lessons(state=active·confidence>=0.9), state/model_duel_receipts.jsonl)
#   중 실제 경로와 지금 sha256 이 정확히 일치하는 증거만 색인 항목의 빈칸(note·evidence)에 채운다.
#   · hive_deps  : file_path + 현재 파일 sha256 접두 일치(해시 결속) → 04 의존지도 증거
#   · hive_lessons: active·검증(신뢰도>=0.9) 교훈의 target 경로 일치 + last_verified_at >= 파일 mtime → 01 조사지도 증거
#   · model_duel_receipts: 레코드에 파일 경로·해시 필드가 없어 0건 결속(빈칸 유지 — 가짜 증거 금지)
#   근거 없는 칸은 빈칸 그대로. 신규 DB·파일·타이머 0 · kg.db 읽기 전용(mode=ro) · 기존 색인 JSON 안에만 기록.
#   롤백(1초): MAP_EVIDENCE_AUTOFILL_V1=0 → 아무것도 채우지 않고 예전과 100% 동일.


def _autofill_on():
    v = os.environ.get(AUTOFILL_ENV_FLAG, "1").strip().lower()
    return v not in ("0", "false", "off", "no")


def _autofill_ts(value):
    """last_verified_at(에포크 문자열 또는 ISO) → epoch 초. 못 읽으면 None(0·정상으로 속이지 않음)."""
    raw = str(value or "").strip()
    if not raw:
        return None
    try:
        return float(raw)
    except ValueError:
        pass
    try:
        return _dt.datetime.fromisoformat(raw).timestamp()
    except ValueError:
        return None


def _autofill_iso(ts):
    try:
        return _dt.datetime.fromtimestamp(float(ts)).astimezone().isoformat(timespec="seconds")
    except (OSError, OverflowError, ValueError):
        return str(ts)


def _autofill_collect(p):
    """증거 원천 3곳 읽기(읽기 전용 · 실패해도 빈 증거로 계속)."""
    ev = {"deps": {}, "lessons": [], "duel_rows": 0, "duel_strict_ok": 0, "db_ok": False}
    db = p["hermes"] / "data" / "kg.db"
    if db.is_file():
        try:
            with closing(sqlite3.connect(db.as_uri() + "?mode=ro", uri=True, timeout=1.0)) as con:
                for fp, sha, imp, ts in con.execute(
                        "SELECT file_path, sha256, imports_json, updated_ts FROM hive_deps"):
                    try:
                        n_imp = len(json.loads(imp)) if imp else 0
                    except (ValueError, TypeError):
                        n_imp = 0
                    ev["deps"][str(fp)] = (str(sha or ""), n_imp, str(ts or ""))
                for lid, conf, tf, lv in con.execute(
                        "SELECT id, confidence, target_files, last_verified_at FROM hive_lessons "
                        "WHERE state = 'active' AND confidence >= ?", (AUTOFILL_LESSON_MIN_CONF,)):
                    ev["lessons"].append((int(lid), float(conf), str(tf or ""), str(lv or "")))
            ev["db_ok"] = True
        except sqlite3.Error:
            pass
    rp = p["hermes"] / "state" / "model_duel_receipts.jsonl"
    if rp.is_file():
        try:
            for line in rp.read_text(encoding="utf-8", errors="replace").splitlines():
                line = line.strip()
                if not line:
                    continue
                try:
                    rec = json.loads(line)
                except ValueError:
                    continue
                if not isinstance(rec, dict):
                    continue
                ev["duel_rows"] += 1
                tt = rec.get("tests_total")
                if (rec.get("rc") == 0 and rec.get("sha_ok") is True
                        and isinstance(tt, int) and not isinstance(tt, bool) and tt > 0):
                    ev["duel_strict_ok"] += 1
        except OSError:
            pass
    return ev


def _autofill_merge(item, mapkey, rec):
    ev = item.get("evidence")
    if not isinstance(ev, dict) or ev.get("schema") != AUTOFILL_SCHEMA:
        ev = {"schema": AUTOFILL_SCHEMA, "maps": {}}
    maps = ev.get("maps")
    if not isinstance(maps, dict):
        maps = {}
    maps[mapkey] = rec
    ev["maps"] = dict(sorted(maps.items()))
    item["evidence"] = ev


def apply_evidence_autofill(p, items):
    """5지도 빈칸 0토큰 자동 채움 — hash/path 일치 증거만. items 를 제자리에서 채우고 요약을 반환."""
    summary = {
        "schema": AUTOFILL_SCHEMA, "flag": AUTOFILL_ENV_FLAG, "enabled": _autofill_on(),
        "sources": {}, "items_total": len(items),
        "blank_note_before": sum(1 for it in items if not str(it.get("note") or "").strip()),
        "blank_note_after": None, "filled_items": 0,
    }
    if not _autofill_on():
        summary["blank_note_after"] = summary["blank_note_before"]
        summary["status"] = "disabled"
        return summary

    ev = _autofill_collect(p)
    scripts = p["scripts"]
    try:
        scripts_real = str(scripts.resolve())
    except OSError:
        scripts_real = str(scripts)
    by_path = {str(it.get("path")): it for it in items if it.get("path")}
    by_name = {}
    for it in items:
        by_name.setdefault(str(it.get("name") or ""), []).append(it)

    # ① kg.db hive_deps — 경로 + 현재 파일 sha256 접두 일치만
    dep_stats = {"rows": len(ev["deps"]), "hash_match": 0, "stale_sha": 0, "missing_file": 0,
                 "not_indexed": 0, "filled": 0}
    for fp in sorted(ev["deps"]):
        sha20, n_imp, upts = ev["deps"][fp]
        try:
            cand = (scripts / fp).resolve()
        except OSError:
            dep_stats["missing_file"] += 1
            continue
        if not str(cand).startswith(scripts_real + os.sep):
            dep_stats["missing_file"] += 1
            continue
        if not cand.is_file():
            dep_stats["missing_file"] += 1
            continue
        if len(sha20) < AUTOFILL_MIN_SHA_LEN:
            dep_stats["stale_sha"] += 1
            continue
        try:
            with open(cand, "rb") as fh:
                cur = hashlib.sha256(fh.read()).hexdigest()
        except OSError:
            dep_stats["missing_file"] += 1
            continue
        if not cur.startswith(sha20):
            dep_stats["stale_sha"] += 1
            continue
        dep_stats["hash_match"] += 1
        item = by_path.get(".hermes/scripts/" + fp)
        if item is None:
            dep_stats["not_indexed"] += 1
            continue
        _autofill_merge(item, "04_dependency", {
            "source": "kg.hive_deps", "hash_match": True, "sha256_prefix": sha20[:20],
            "imports": n_imp, "evidence_at": upts})
        if not str(item.get("note") or "").strip():
            item["note"] = "의존검증 imports %d · kg해시일치(%s)" % (n_imp, sha20[:8])
        dep_stats["filled"] += 1
    summary["sources"]["kg_hive_deps"] = dep_stats

    # ② kg.db hive_lessons — active·검증(신뢰도>=0.9) 교훈, 경로 일치 + 검증 시각 >= 파일 mtime
    les_stats = {"verified_rows": len(ev["lessons"]), "path_match": 0, "stale_after_verify": 0,
                 "not_indexed": 0, "ambiguous_or_wildcard": 0, "filled": 0}
    for lid, conf, tf, lv in ev["lessons"]:
        ts = _autofill_ts(lv)
        for tok in tf.split(","):
            tok = tok.strip()
            if not tok or "*" in tok or "?" in tok:
                les_stats["ambiguous_or_wildcard"] += 1
                continue
            tok_rel = tok.lstrip("./")
            if "/" in tok:
                item = by_path.get(".hermes/" + tok_rel)
                if item is None:
                    item = by_path.get(".hermes/scripts/" + tok_rel)
                if item is None:
                    les_stats["not_indexed"] += 1
                    continue
            else:
                cands = by_name.get(tok) or []
                if len(cands) != 1:
                    les_stats["ambiguous_or_wildcard"] += 1
                    continue
                item = cands[0]
            les_stats["path_match"] += 1
            mts = None
            mt = str(item.get("mtime") or "")
            if mt:
                try:
                    mts = _dt.datetime.strptime(mt, "%Y-%m-%d %H:%M").timestamp()
                except ValueError:
                    mts = None
            if ts is None or (mts is not None and ts < mts):
                les_stats["stale_after_verify"] += 1
                continue
            _autofill_merge(item, "01_research", {
                "source": "kg.hive_lessons", "path_match": True, "lesson_id": lid,
                "confidence": conf, "evidence_at": _autofill_iso(ts)})
            if not str(item.get("note") or "").strip():
                item["note"] = "검증교훈 #%d (%.2f) 경로일치" % (lid, conf)
            les_stats["filled"] += 1
    summary["sources"]["kg_hive_lessons"] = les_stats

    # ③ model_duel_receipts.jsonl — 경로·해시 필드 없음 → 결속 0건(빈칸 유지, 가짜 증거 금지)
    summary["sources"]["model_duel_receipts"] = {
        "rows": ev["duel_rows"], "strict_ok": ev["duel_strict_ok"], "bound": 0,
        "reason": "레코드에 파일 경로·해시 필드 없음 → 해시/경로 결속 불가(빈칸 유지)",
    }
    summary["filled_items"] = sum(1 for it in items if isinstance(it.get("evidence"), dict))
    summary["blank_note_after"] = sum(1 for it in items if not str(it.get("note") or "").strip())
    summary["status"] = "ok"
    return summary



# ────────────────────────────────────────────────────────────── 실행
# ══════════════════ 270101 CAUSAL_IMPACT_V1 — 인과 기반 선제 대응 ══════════════════
#   공간축(정적 참조) · 시간축(해시 변경) · 인과축(실측 확인)을 구분 기록하고,
#   변경된 자산의 영향 노드만 선제 검증한다.
#   재료는 기존 것만: 색인 items(ref_files) · kg.db hive_lessons(읽기 전용) ·
#   graphify graph.json · state/neon_causal_axis/causal_ledger.jsonl(환류).
#   신규 DB·데몬·스위치 0. 롤백(1초): CAUSAL_IMPACT_V1=0 → 아무것도 안 남긴다.

CI_ENV = "CAUSAL_IMPACT_V1"


def _ci_on():
    return os.environ.get(CI_ENV, "1").strip().lower() not in ("0", "false", "off", "no")


def _ci_static_dependents(items):
    """정적 참조 관계(공간축): ref_files 역방향. '코드가 이렇게 참조한다'만(실측 아님)."""
    name2ids = {}
    for it in items:
        nm = str(it.get("name") or "").strip()
        aid = str(it.get("id") or "").strip()
        if nm and aid:
            name2ids.setdefault(nm, []).append(aid)
    dep = {}
    for it in items:
        aid = str(it.get("id") or "").strip()
        if not aid:
            continue
        for rf in it.get("ref_files") or ():
            for tid in name2ids.get(str(rf), ()):
                if tid != aid:
                    dep.setdefault(tid, [])
                    if aid not in dep[tid]:
                        dep[tid].append(aid)
    return dep


def _ci_graph_edges(p, items):
    """graphify graph.json(links) imports/calls → 정적 참조 간선 (의존받는 노드, 의존자)."""
    path = p["hermes"] / "data" / "graphify_code" / "graphify-out" / "graph.json"
    try:
        graph = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, RecursionError):
        return []
    raw = graph.get("links") if isinstance(graph, dict) else None
    if not isinstance(graph, dict) or not isinstance(graph.get("nodes"), list) or not isinstance(raw, list):
        return []
    by_rel, by_base = {}, {}
    for it in items:
        aid = str(it.get("id") or "").strip()
        if not aid:
            continue
        rel = str(it.get("path") or "")
        for pre in (".hermes/scripts/", ".hermes/services/runtime/dashboard/"):
            if rel.startswith(pre):
                rel = rel[len(pre):]
        if rel:
            by_rel.setdefault(rel, aid)
        nm = Path(str(it.get("name") or "")).name
        if nm:
            by_base.setdefault(nm, aid)
    node2id = {}
    for node in graph["nodes"]:
        if not isinstance(node, dict):
            continue
        sf = node.get("source_file")
        if not isinstance(sf, str):
            continue
        tid = by_rel.get(sf) or by_base.get(Path(sf).name)
        if tid:
            node2id[node.get("id")] = tid
    rels = ("imports", "imports_from", "calls", "indirect_call", "references")
    out = []
    for e in raw:
        if not isinstance(e, dict) or e.get("relation") not in rels:
            continue
        s_id, d_id = node2id.get(e.get("source")), node2id.get(e.get("target"))
        if s_id and d_id and s_id != d_id:
            out.append((d_id, s_id, e.get("relation")))
    return out


def _ci_measured_causal(p, items):
    """실측 확인 인과(인과축): kg.db hive_lessons(active·신뢰도>=0.9) + causal_ledger 확인 사건."""
    name2id = {}
    for it in items:
        aid = str(it.get("id") or "").strip()
        if not aid:
            continue
        for nm in (it.get("name"), Path(str(it.get("path") or "")).name):
            if nm:
                name2id.setdefault(str(nm), aid)
    lessons = {}
    db = p["hermes"] / "data" / "kg.db"
    if db.is_file():
        try:
            with closing(sqlite3.connect(db.as_uri() + "?mode=ro", uri=True, timeout=1.0)) as con:
                for tf, conf, ver, sym in con.execute(
                    "SELECT target_files, confidence, last_verified_at, symptom FROM hive_lessons "
                    "WHERE state = 'active' AND confidence >= 0.9"
                ):
                    for tok in str(tf or "").replace(",", " ").split():
                        aid = name2id.get(Path(tok).name) or name2id.get(tok)
                        if aid:
                            lessons.setdefault(aid, []).append(
                                {"kind": "lesson", "confidence": float(conf or 0),
                                 "verified_at": str(ver or ""), "symptom": str(sym or "")[:80]})
        except sqlite3.Error:
            pass
    mentions = {}
    ledger = p["hermes"] / "state" / "neon_causal_axis" / "causal_ledger.jsonl"
    if ledger.is_file():
        try:
            for line in ledger.read_text(encoding="utf-8", errors="ignore").splitlines():
                try:
                    ev = json.loads(line)
                except ValueError:
                    continue
                if str(ev.get("event_type") or "").upper() not in ("VERIFIED", "PATCHED", "IMMUNIZED"):
                    continue
                text = " ".join(str(ev.get(k) or "") for k in ("evidence_ref", "symptom", "prevention_gate_rule"))
                for nm, aid in name2id.items():
                    if len(nm) > 6 and nm in text:
                        mentions[aid] = mentions.get(aid, 0) + 1
        except OSError:
            pass
    return {"lessons": lessons, "ledger_mentions": mentions}


def _ci_plan(items, prev, static_dep, graph_edges, measured):
    """변경 해시 → 영향 노드만 추림(전체 재검증 0)."""
    prev_sha = {}
    if isinstance(prev, dict):
        for it in prev.get("items") or []:
            if isinstance(it, dict) and it.get("id"):
                prev_sha[str(it["id"])] = str(it.get("source_sha") or "").lower()
    cur = {}
    for it in items:
        aid = str(it.get("id") or "").strip()
        if aid:
            cur[aid] = it
    dep = {k: list(v) for k, v in static_dep.items()}
    for a, b, _rel in graph_edges:
        dep.setdefault(a, [])
        if b not in dep[a]:
            dep[a].append(b)
    if not prev_sha:
        return {"status": "baseline", "changed": [], "changed_count": 0, "affected_only": [],
                "affected_count": 0, "unaffected_count": len(cur),
                "static_refs": {"edges": sum(len(v) for v in dep.values()), "source": "ref_files+graphify"},
                "measured_causal": {"lesson_nodes": len(measured.get("lessons") or {}),
                                    "ledger_mentions": len(measured.get("ledger_mentions") or {})}}
    changed = []
    for aid, it in cur.items():
        if aid in prev_sha and prev_sha[aid] != str(it.get("source_sha") or "").lower():
            changed.append(aid)
    changed_set = set(changed)
    affected = set()
    frontier = list(changed)
    for _depth in range(2):
        nxt = []
        for aid in frontier:
            for d in dep.get(aid, ()):
                if d not in changed_set and d not in affected:
                    affected.add(d)
                    nxt.append(d)
        frontier = nxt
    unaffected = [a for a in cur if a not in changed_set and a not in affected]
    return {
        "status": "ok",
        "static_refs": {"edges": sum(len(v) for v in dep.values()),
                        "source": "ref_files+graphify"},
        "measured_causal": {"lesson_nodes": len(measured.get("lessons") or {}),
                            "ledger_mentions": len(measured.get("ledger_mentions") or {})},
        "changed": [{"id": a, "name": cur[a].get("name"),
                     "old_sha": prev_sha[a][:12],
                     "new_sha": str(cur[a].get("source_sha") or "")[:12]} for a in changed[:8]],
        "changed_count": len(changed),
        "affected_only": sorted(affected)[:20],
        "affected_count": len(affected),
        "unaffected_count": len(unaffected),
    }


def _ci_preflight(p, by_id, affected_ids, limit=8):
    """영향 노드만 선제 검증: 파이썬 파일은 py_compile(수정 없음·읽기 전용)."""
    checked, failed = 0, []
    for aid in affected_ids[:limit]:
        it = by_id.get(aid) or {}
        rel = str(it.get("path") or "")
        if not rel.endswith(".py"):
            continue
        fpath = p["home"] / rel
        if not fpath.is_file():
            continue
        checked += 1
        try:
            compile(fpath.read_text(encoding="utf-8", errors="replace"), str(fpath), "exec")
        except Exception as ex:
            failed.append({"id": aid, "err": str(ex)[:120]})
    return {"checked": checked, "ok": checked - len(failed), "failed": failed,
            "rc": 0 if not failed else 1}


def _ci_feedback(p, plan):
    """검증 결과를 기존 인과 장부(causal_ledger.jsonl)에 환류. event_id 로 중복 방지."""
    ledger = p["hermes"] / "state" / "neon_causal_axis" / "causal_ledger.jsonl"
    if not ledger.parent.is_dir():
        return {"written": False, "reason": "no_ledger_dir"}
    ch = plan.get("changed") or []
    if not ch:
        return {"written": False, "reason": "no_change"}
    vrc = int((plan.get("verify") or {}).get("rc") or 0)
    key = "causal-impact:%s:%s:%s" % (ch[0].get("id"), ch[0].get("new_sha"), vrc)
    eid = "ci-" + hashlib.sha1(key.encode("utf-8")).hexdigest()[:12]
    try:
        if eid in ledger.read_text(encoding="utf-8", errors="ignore"):
            return {"written": False, "reason": "already", "event_id": eid}
    except OSError:
        return {"written": False, "reason": "unreadable"}
    rec = {
        "schema_version": "neon.causal.ledger.v1",
        "ts_kst": _dt.datetime.now().astimezone().isoformat(timespec="seconds"),
        "event_id": eid,
        "event_type": "VERIFIED" if vrc == 0 else "FAILURE",
        "root_cause_key": key,
        "ticket_id": "causal-impact",
        "ticket_link": "",
        "patch_sha": ch[0].get("new_sha"),
        "verify_rc": vrc,
        "immunity_id": None,
        "symptom": "변경 %d건 → 영향 %d건만 선별 검증(나머지 %d건 제외)" % (
            plan.get("changed_count", 0), plan.get("affected_count", 0), plan.get("unaffected_count", 0)),
        "evidence_ref": "map_auto_sync:causal_impact:" + str(ch[0].get("id")),
        "warning": "",
        "prior_tickets": [],
    }
    try:
        with open(ledger, "a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    except OSError as ex:
        return {"written": False, "reason": "write_error:%s" % ex}
    return {"written": True, "event_id": eid, "event_type": rec["event_type"]}


def apply_causal_impact(p, items, prev, feedback=True):
    if not _ci_on():
        return {"status": "disabled", "rollback": CI_ENV + "=0"}
    static_dep = _ci_static_dependents(items)
    gedges = _ci_graph_edges(p, items)
    measured = _ci_measured_causal(p, items)
    plan = _ci_plan(items, prev, static_dep, gedges, measured)
    by_id = {str(it.get("id")): it for it in items if it.get("id")}
    plan["verify"] = _ci_preflight(p, by_id, plan.get("affected_only") or [])
    fb = {"written": False, "reason": "skipped"}
    if feedback and plan.get("changed_count"):
        try:
            fb = _ci_feedback(p, plan)
        except Exception as ex:
            fb = {"written": False, "reason": "error:%s" % ex}
    plan["feedback"] = fb
    plan["rollback"] = CI_ENV + "=0"
    return plan


def run(args):
    p = _paths()
    t0 = time.perf_counter()
    if getattr(args, "rollback", False):
        return rollback(p)
    if not _flag_on():
        print("[map_auto_sync] MAP_AUTO_SYNC_V1=0 → no-op rc=0")
        return {"noop": True}

    prev = None
    if _trust_on() or _stale_propagate_on():
        try:
            if p["out_json"].is_file():
                prev = json.loads(p["out_json"].read_text(encoding="utf-8"))
        except Exception:
            prev = None

    items = collect_all(p)
    corpus = build_corpus(p)
    apply_refs_and_status(items, corpus)
    trust = None
    if _trust_on():
        try:
            trust = apply_trust_contract(items, p, prev)
        except Exception as _tex:
            print("[map_auto_sync] trust contract skip: %s" % _tex, file=sys.stderr)
            trust = None
    stale_prop = None
    try:
        stale_prop = apply_stale_propagate(items, p, prev)
    except Exception as _spex:
        print("[map_auto_sync] stale_propagate skip: %s" % _spex, file=sys.stderr)
        stale_prop = None
    # 261230 AXIS3_CORE_TRIO_V1: 색인 해시 차이 → 증분 영향만 계산(+동일 sha 별칭, delete=0)
    _axis3 = None
    try:
        _axis3 = _axis3_run_hooks(prev, items)
    except Exception as _ax3ex:
        print("[map_auto_sync] axis3 skip: %s" % _ax3ex, file=sys.stderr)
    # 270101 MAP_EVIDENCE_AUTOFILL_V1: 5지도 빈칸 0토큰 자동연결(해시/경로 일치 증거만) — 롤백 =0
    _autofill = None
    try:
        _autofill = apply_evidence_autofill(p, items)
    except Exception as _afex:
        print("[map_auto_sync] evidence_autofill skip: %s" % _afex, file=sys.stderr)
    # 270101 CAUSAL_IMPACT_V1: 정적 참조·실측 인과 구분 기록 + 변경 영향 노드만 선제 검증
    _cimpact = None
    try:
        _cimpact = apply_causal_impact(p, items, prev)
    except Exception as _ciex:
        print("[map_auto_sync] causal_impact skip: %s" % _ciex, file=sys.stderr)
    _order = _status_order()
    items.sort(key=lambda it: (_order.index(it["status"]) if it["status"] in _order else len(_order), it["kind"], it["name"]))
    h = content_hash(items)
    counts = {"total": len(items)}
    for s in _order:
        counts[s] = sum(1 for it in items if it["status"] == s)
    by_kind = {}
    for it in items:
        by_kind[it["kind"]] = by_kind.get(it["kind"], 0) + 1
    counts["by_kind"] = dict(sorted(by_kind.items()))
    block = build_block(items, h)
    index_files = {"canonical": str(p["canon"]),
                   "copies": [str(p["mirror_nas"]), str(p["mirror_local"]), str(p["copy_speed"])]}
    extra = {"index_files": index_files,
             "sources": {"corpus_files": len(corpus), "corpus_bytes": sum(len(t) for _, t in corpus)}}
    if trust is not None:
        try:
            extra["trust_contract"] = _build_trust_contract(items, prev, trust, counts, _order)
        except Exception as _bex:
            print("[map_auto_sync] trust contract build skip: %s" % _bex, file=sys.stderr)
    if _axis3 is not None:
        extra["axis3"] = _axis3
    if stale_prop is not None:
        extra["stale_propagate"] = stale_prop
    if _autofill is not None:
        extra["evidence_autofill"] = _autofill
    if _cimpact is not None:
        extra["causal_impact"] = _cimpact

    dry = bool(getattr(args, "dry_run", False))
    sync = sync_index_copies(p, block, dry_run=dry) if not dry else {"skipped": True}
    if not dry:
        jw = write_json(p, items, h, counts, extra)
        tw = write_tsv(p, items)
        try:
            kg_link = _kg_orphan_link(p)
            if kg_link is not None and not getattr(args, "quiet", False):
                print("[map_auto_sync] kg_orphan_link " + json.dumps(kg_link, sort_keys=True))
        except sqlite3.Error as ex:
            print("[map_auto_sync] kg_orphan_link skip: %s" % ex, file=sys.stderr)
        try:
            import axis_time as _axis_time
            _axis_time.enrich_file(p["out_json"])
        except Exception as _aex:
            print("[map_auto_sync] axis_time skip: %s" % _aex, file=sys.stderr)
        try:
            write_cohort05(p)   # 261229 STATS_LAYER_V1: 05 성과지도 6필드 코호트
        except Exception:
            pass
        # 매 실행 시각 기록(작은 파일 1개, 30분마다 갱신) — work_core 훅이 '색인이 살아있는지' 판정하는 기준
        try:
            _atomic_write(p["out_scan"], ("%d\n" % int(time.time())).encode("ascii"))
        except OSError:
            pass
    else:
        jw = tw = False
    _dec_sync = None
    try:
        _dec_sync = sync_decisions_latest(p, dry_run=dry)
    except Exception as _dex:
        print("[map_auto_sync] decisions_latest skip: %s" % _dex, file=sys.stderr)
    ms = round((time.perf_counter() - t0) * 1000, 1)

    if not getattr(args, "quiet", False):
        _evn = counts.get("WIRED_BY_EVIDENCE", 0)
        print("[map_auto_sync] ok items=%d WIRED=%d%s PREPARED_UNWIRED=%d SPEC_ONLY=%d hash=%s dry=%s json_written=%s tsv_written=%s ms=%s" % (
            counts["total"], counts["WIRED"], (" WIRED_BY_EVIDENCE=%d" % _evn) if _evn else "", counts["PREPARED_UNWIRED"], counts["SPEC_ONLY"], h[:8], dry, jw, tw, ms))
        if isinstance(sync, dict) and "copies" in sync:
            for k, v in sync["copies"].items():
                print("  - %s: %s (%s)" % (k, v.get("action"), v.get("bytes")))
            if sync.get("drift_fixed"):
                print("  - drift_fixed: %s" % ", ".join(sync["drift_fixed"]))
        if isinstance(_autofill, dict) and _autofill.get("status") == "ok":
            _afs = _autofill.get("sources") or {}
            print("  - evidence_autofill: filled=%d (deps %s · lessons %s · duel %s) blank_note %s→%s" % (
                _autofill.get("filled_items", 0),
                (_afs.get("kg_hive_deps") or {}).get("filled", 0),
                (_afs.get("kg_hive_lessons") or {}).get("filled", 0),
                (_afs.get("model_duel_receipts") or {}).get("bound", 0),
                _autofill.get("blank_note_before"), _autofill.get("blank_note_after")))
        if isinstance(_dec_sync, dict) and _dec_sync.get("status") in ("ok", "dry_run"):
            print("  - decisions_latest: %s lines=%s added=%s updated=%s" % (
                _dec_sync.get("status"), _dec_sync.get("lines"), _dec_sync.get("added"), _dec_sync.get("updated_at")))
    return {"ok": True, "counts": counts, "hash": h, "sync": sync, "json_written": jw, "tsv_written": tw, "ms": ms,
            "evidence_autofill": _autofill, "decisions_latest": _dec_sync}


DECISIONS_LATEST_ENV_FLAG = "DECISIONS_LATEST_SYNC_V1"
DECISIONS_LATEST_MAX_LINES = 40
_DECISIONS_SECRET_RE = re.compile(r"(?:sk-[A-Za-z0-9_-]{16,}|ghp_[A-Za-z0-9]{20,}|AIza[0-9A-Za-z_-]{20,}|xoxb-[0-9A-Za-z-]+)")


def _mask_decision_text(text):
    return _DECISIONS_SECRET_RE.sub("***", re.sub(r"\s+", " ", str(text or "")).strip())


def sync_decisions_latest(p, dry_run=False, now_dt=None):
    """270102-HIST-DEC-01: DECISIONS_LATEST.md 0토큰 자동 갱신(queue.db 완료결정 + PLAYBOOK_CURRENT 최근 반영).
    롤백(1초): DECISIONS_LATEST_SYNC_V1=0 → 쓰기 없이 즉시 반환."""
    if os.environ.get(DECISIONS_LATEST_ENV_FLAG, "1").strip().lower() in ("0", "false", "off", "no", ""):
        return {"status": "disabled", "rollback": f"{DECISIONS_LATEST_ENV_FLAG}=0"}

    kst = _dt.timezone(_dt.timedelta(hours=9))
    now_kst = now_dt.astimezone(kst) if now_dt else _dt.datetime.now(kst)
    now_str = now_kst.strftime("%Y-%m-%d %H:%M")

    docs_dir = p["home"] / ".hermes" / "docs"
    target = docs_dir / "DECISIONS_LATEST.md"
    existing_lines = []
    if target.is_file():
        try:
            for ln in target.read_text(encoding="utf-8", errors="replace").splitlines():
                s = ln.strip()
                if s.startswith("- "):
                    existing_lines.append(_mask_decision_text(s))
        except OSError:
            pass

    seen_keys = set()
    for ln in existing_lines:
        m = re.search(r"\b(\d{6}-[A-Za-z0-9_-]+|AUTO-SCAN-[A-Z0-9_-]+)\b", ln)
        if m:
            seen_keys.add(m.group(1))
        seen_keys.add(ln)

    candidates = []
    # 1) PLAYBOOK_CURRENT.md 최신 날짜 섹션 (2027-01-01/02)
    pb = docs_dir / "PLAYBOOK_CURRENT.md"
    if pb.is_file():
        try:
            for ln in pb.read_text(encoding="utf-8", errors="replace").splitlines():
                if ln.startswith("## "):
                    m = re.match(r"^##\s+\d+\.\s+(.+?)\s*\((2027-\d{2}-\d{2})[^)]*\)", ln)
                    if m:
                        title_txt = _mask_decision_text(m.group(1))
                        d_mmdd = m.group(2)[5:]
                        key = f"PLAYBOOK:{title_txt}"
                        line = f"- {d_mmdd} [정본] PLAYBOOK_CURRENT: {title_txt}"[:140]
                        if key not in seen_keys and line not in seen_keys and not any(title_txt[:16] in ex for ex in existing_lines):
                            seen_keys.add(key)
                            seen_keys.add(line)
                            candidates.append(line)
        except OSError:
            pass

    # 2) queue.db 완료 티켓 (최근 48시간, 결정/구조/복구/개선 우선, 읽기 전용)
    qdb = p["home"] / ".hermes" / "state" / "queue.db"
    if qdb.is_file() and qdb.stat().st_size > 0:
        cutoff = (now_kst - _dt.timedelta(hours=48)).timestamp()
        try:
            con = sqlite3.connect(f"file:{qdb}?mode=ro", uri=True, timeout=3)
            try:
                rows = con.execute(
                    "SELECT id, title, claimed_by, updated_at FROM tickets "
                    "WHERE status='완료' AND updated_at >= ? ORDER BY updated_at DESC LIMIT 15",
                    (cutoff,),
                ).fetchall()
                rows.reverse()
            finally:
                con.close()
            for tid, title, who, ts in rows:
                tid_s = str(tid or "").strip()
                if not tid_s or tid_s in seen_keys:
                    continue
                t_kst = _dt.datetime.fromtimestamp(float(ts), kst).strftime("%m-%d %H:%M")
                who_s = _mask_decision_text(who or "system")[:24]
                title_s = _mask_decision_text(title)[:90]
                line = f"- {t_kst} [{who_s}] {tid_s}: {title_s}"
                if line not in seen_keys:
                    seen_keys.add(tid_s)
                    seen_keys.add(line)
                    candidates.append(line)
        except sqlite3.Error:
            pass

    # 최근 15건까지만 신규 후보로 붙여 크기 유지
    if len(candidates) > 15:
        candidates = candidates[-15:]

    merged = (existing_lines + candidates)[-DECISIONS_LATEST_MAX_LINES:]
    header = f"# DECISIONS_LATEST.md (전 에이전트 공용 결정 로그) (0토큰 자동 · {now_str} KST)"
    body = header + "\n" + "\n".join(merged) + "\n"

    if dry_run:
        return {"status": "dry_run", "lines": len(merged), "added": len(candidates), "updated_at": now_str}

    docs_dir.mkdir(parents=True, exist_ok=True)
    bak = docs_dir / "DECISIONS_LATEST.md.bak_270102"
    if not bak.exists() and target.is_file():
        try:
            shutil.copy2(target, bak)
        except OSError:
            pass

    tmp = target.with_name(f"{target.name}.tmp.{os.getpid()}")
    with open(tmp, "wb") as fh:
        fh.write(body.encode("utf-8"))
        fh.flush()
        os.fsync(fh.fileno())
    os.chmod(tmp, 0o444)
    os.replace(tmp, target)
    return {"status": "ok", "path": str(target), "lines": len(merged), "added": len(candidates), "updated_at": now_str}


def write_cohort05(p):
    """261229 STATS_LAYER_V1: 05 성과지도 6필드 코호트(cohort_id·metric·baseline·current·n·verdict) 쓰기. 롤백=STATS_LAYER_V1=0."""
    if os.environ.get("STATS_LAYER_V1", "1").strip().lower() in ("0", "false", "off", "no", ""):
        return False
    try:
        snap_p = p["home"] / ".hermes/state/N100_진단스냅샷.json"
        sl = {}
        if snap_p.is_file():
            sd = json.loads(snap_p.read_text(encoding="utf-8"))
            if isinstance(sd.get("stats_layer"), dict):
                sl = sd["stats_layer"]
        if not sl:
            import sys as _s5
            sd2 = str(p["home"] / ".hermes/scripts")
            if sd2 not in _s5.path:
                _s5.path.insert(0, sd2)
            import stats_core as _sc5
            sl = _sc5.build_stats_layer()
        out = p["home"] / ".hermes/data/map05_cohort_v1.json"
        prev = {}
        if out.is_file():
            try:
                pj = json.loads(out.read_text(encoding="utf-8"))
                prev = {r.get("cohort_id"): r.get("current") for r in (pj.get("cohorts") or []) if isinstance(r, dict)}
            except Exception:
                prev = {}

        def rec(cid, metric, cur, n):
            base = prev.get(cid)
            if cur is None or not n:
                verdict = "UNKNOWN"
            elif base is None:
                verdict = "BASELINE"
            elif cur < base:
                verdict = "IMPROVED"
            elif cur > base:
                verdict = "REGRESSED"
            else:
                verdict = "SAME"
            return {"cohort_id": cid, "metric": metric, "baseline": base,
                    "current": cur, "n": n, "verdict": verdict}

        p95 = sl.get("phase_ms_p95") or {}
        pn = sl.get("phase_ms_n") or {}
        tok = sl.get("token_status") or {}
        cohorts = [
            rec("stats_layer.phase_ms_p95.verify", "verify_p95_ms", p95.get("verify"), pn.get("verify") or 0),
            rec("stats_layer.phase_ms_p95.exec", "exec_p95_ms", p95.get("exec"), pn.get("exec") or 0),
            rec("stats_layer.dup_reads_avg", "dup_reads_avg", sl.get("dup_reads_avg"), sl.get("dup_reads_n") or 0),
            rec("stats_layer.reclaim_waste_min_sum", "reclaim_waste_min", sl.get("reclaim_waste_min_sum"), sl.get("reclaim_waste_min_n") or 0),
            rec("stats_layer.token_unknown_n", "token_unknown_n", tok.get("UNKNOWN"), sl.get("n") or 0),
        ]
        data = {"schema": "map05_cohort_v1", "flag": "STATS_LAYER_V1",
                "generated_at": _dt.datetime.now().astimezone().isoformat(timespec="seconds"),
                "source": "N100_진단스냅샷.stats_layer → map_auto_sync → 05 성과지도",
                "cohorts": cohorts}
        _atomic_write(out, (json.dumps(data, ensure_ascii=False, indent=1) + "\n").encode("utf-8"))
        return True
    except Exception:
        return False


def rollback(p):
    changed = []
    for key in ("mirror_nas", "mirror_local", "copy_speed"):
        cp = p[key]
        try:
            if not cp.is_file():
                continue
            txt = cp.read_text(encoding="utf-8", errors="replace")
            if START not in txt:
                continue
            new = _norm_body(_strip_block(txt))
            _atomic_write(cp, new.encode("utf-8"))
            changed.append(key)
        except OSError:
            continue
    print("[map_auto_sync] rollback(블록 제거) changed=%s" % (",".join(changed) or "none"))
    return {"rollback": True, "changed": changed}


def status_cmd():
    p = _paths()
    out = p["out_json"]
    if not out.is_file():
        print("[map_auto_sync] status: 색인 없음 — 한 번 실행하세요.")
        return 2
    try:
        d = json.loads(out.read_text(encoding="utf-8"))
    except Exception as ex:
        print("[map_auto_sync] status: JSON 깨짐: %s" % ex)
        return 2
    c = d.get("counts") or {}
    print("[map_auto_sync] v%s hash=%s updated=%s" % (d.get("version"), str(d.get("content_hash"))[:8], d.get("updated_at")))
    print("  총 %s건 — WIRED %s · PREPARED_UNWIRED %s · SPEC_ONLY %s" % (
        c.get("total"), c.get("WIRED"), c.get("PREPARED_UNWIRED"), c.get("SPEC_ONLY")))
    print("  by_kind: %s" % json.dumps(c.get("by_kind") or {}, ensure_ascii=False))
    for key, cp in (("canon", p["canon"]), ("mirror_nas", p["mirror_nas"]),
                    ("mirror_local", p["mirror_local"]), ("copy_speed", p["copy_speed"])):
        try:
            if cp.is_file():
                b = cp.read_bytes()
                print("  - %-12s %10d B  sha=%s  block=%s  %s" % (
                    key, len(b), hashlib.sha256(b).hexdigest()[:12], START in b.decode("utf-8", "ignore"), cp))
            else:
                print("  - %-12s MISSING %s" % (key, cp))
        except OSError as ex:
            print("  - %-12s ERR %s" % (key, ex))
    return 0


def find_cmd(keywords):
    try:
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        import map_lookup
    except Exception as ex:
        print("map_lookup.py 를 불러올 수 없습니다: %s" % ex, file=sys.stderr)
        return 2
    argv = list(keywords)
    return map_lookup.main(argv)


# ────────────────────────────────────────────────────────────── 자체시험
def selftest():
    import tempfile
    checks = 0

    def ok(cond, msg):
        nonlocal checks
        if not cond:
            raise AssertionError("SELFTEST FAIL: " + msg)
        checks += 1

    old_env = {k: os.environ.get(k) for k in ("MAP_AUTO_SYNC_HOME", "MAP_AUTO_SYNC_NAS", ENV_FLAG, "MAP_AUTO_INDEX_TSV", "SPEED_COPY_LEGACY_V1", STALE_ENV_FLAG, AUTOFILL_ENV_FLAG)}
    try:
        with tempfile.TemporaryDirectory(prefix="map_auto_sync_selftest_") as td:
            root = Path(td)
            home = root / "home"
            H = home / ".hermes"
            nas = root / "nas"

            def w(path, text):
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(text, encoding="utf-8")

            # a) 모듈 폴더
            w(H / "scripts/demo_pack_modules/a.py", "X = 1\n")
            w(H / "scripts/demo_pack_modules/test_a.py", "# test\n")
            w(H / "scripts/demo_pack_modules/READY_DIFF_DEMO_261229.md", "# READY_DIFF\nDEMO_HOOK_V1\n")
            w(H / "scripts/solo_pack_modules/b.py", "Y = 2\n")
            w(H / "scripts/plain/c.py", "Z = 3\n")
            w(H / "scripts/_hidden/d.py", "H = 4\n")
            w(H / "scripts/runner.py", "import demo_pack_modules\n")  # demo_pack_modules → WIRED
            # b) 디자인 자산
            sh = H / "services/runtime/dashboard/static/shared"
            w(sh / "design-presets-demo.css", "body{}\n")
            w(sh / "apple-3presets-preview.html", "<html></html>\n")
            w(sh / "design_demo_pack/x.css", "x{}\n")
            dash = H / "services/runtime/dashboard"
            w(dash / "music.html", '<link href="shared/design-presets-demo.css">\n')
            w(dash / "static/js/app.js", "// app\n")
            w(dash / "invest-v2/index.html", "<html></html>\n")
            # c) 드라이브·영수증·총괄함
            w(H / "state/mealkit_board_drive_cache.json", json.dumps({
                "root": [{"Name": "REVIEW_ONLY_WATCH8_WEAROS_DEMO.html", "ModTime": "2026-12-28T01:00:00Z"}],
                "archive": [], "kept": []}, ensure_ascii=False))
            w(H / "state/cloud_comm_receipts.tsv",
              "2026-12-28T10:00:00+09:00\tCODEPACK_DEMO_v1\tCODEPACK\tabc\tREADY_TO_PLUG\tNAS:총괄_함\tok\n")
            w(H / "projects/총괄_함/ORDER_DEMO.txt", "order\n")
            w(nas / "총괄_함/NAS_DEMO.txt", "nas\n")
            # 조사지도 사본 3곳 + 정본
            canon = "CANON BODY line1\nline2\n"
            w(nas / "조사지도/INDEX.md", canon)
            w(nas / "제미나이_함/02_지식_그물망_조사지도/조사지도_INDEX.md", "OLD BODY\n")
            w(H / "local_rules/조사지도/조사지도_INDEX_로컬.md", "OLD BODY\n")
            w(H / "data/speed_pack_sources/조사지도_INDEX.md", canon)

            os.environ["MAP_AUTO_SYNC_HOME"] = str(home)
            os.environ["MAP_AUTO_SYNC_NAS"] = str(nas)
            os.environ.pop(ENV_FLAG, None)

            ns = argparse.Namespace(dry_run=False, status=False, rollback=False, find=None, quiet=True)
            run(ns)

            mirrors = [H / "local_rules/조사지도/조사지도_INDEX_로컬.md",
                       nas / "제미나이_함/02_지식_그물망_조사지도/조사지도_INDEX.md"]
            speed_copy = H / "data/speed_pack_sources/조사지도_INDEX.md"
            texts = [c.read_text(encoding="utf-8") for c in mirrors]
            ok(all(t == texts[0] for t in texts), "copies equal after sync")
            ok(texts[0].startswith("CANON BODY line1\nline2\n"), "drift synced from canon")
            ok(START in texts[0] and END in texts[0], "block markers present")
            ok(texts[0].split(START)[0].rstrip("\n") == "CANON BODY line1\nline2", "body before block preserved")
            # 261230 RETIRED_OFF: SPEED_COPY_LEGACY_V1 은퇴 — env=1 이어도 speed 사본은 안 건드림
            ok(speed_copy.read_text(encoding="utf-8") == canon, "legacy speed copy untouched by default")
            os.environ["SPEED_COPY_LEGACY_V1"] = "1"
            run(ns)
            ok(speed_copy.read_text(encoding="utf-8") == canon, "legacy speed copy retired off even when env=1")
            os.environ.pop("SPEED_COPY_LEGACY_V1", None)
            run(ns)
            ok(speed_copy.read_text(encoding="utf-8") == canon, "legacy speed copy untouched again when flag off")
            copies = mirrors + [speed_copy]
            texts = [c.read_text(encoding="utf-8") for c in copies]

            data = json.loads((H / "data/auto_asset_index.json").read_text(encoding="utf-8"))
            st = {it["name"]: it["status"] for it in data["items"]}
            ok(st.get("demo_pack_modules/") == "WIRED", "demo module WIRED")
            ok(st.get("solo_pack_modules/") == "PREPARED_UNWIRED", "solo module PREPARED_UNWIRED")
            ok("plain/" not in st and "_hidden/" not in st, "plain/excluded dirs not modules")
            ok(st.get("design-presets-demo.css") == "WIRED", "design asset WIRED")
            ok(st.get("apple-3presets-preview.html") == "SPEC_ONLY", "preview html SPEC_ONLY")
            ok(st.get("design_demo_pack/") == "PREPARED_UNWIRED", "design pack PREPARED_UNWIRED")
            ok(st.get("REVIEW_ONLY_WATCH8_WEAROS_DEMO.html") == "SPEC_ONLY", "drive SPEC_ONLY")
            ok(st.get("READY_DIFF_DEMO_261229.md") == "SPEC_ONLY", "ready_diff SPEC_ONLY")
            rd = [it for it in data["items"] if it["kind"] == "ready_diff"][0]
            ok("대기" in rd["note"], "ready_diff pending note")
            ok(st.get("CODEPACK_DEMO_v1") == "SPEC_ONLY", "receipt item")
            ok("demo_pack_modules" in texts[0] and "design-presets-demo.css" in texts[0]
               and "WATCH8_WEAROS" in texts[0], "block contains keywords")

            # 2회 실행 → 바이트 동일
            shas = {str(c): hashlib.sha256(c.read_bytes()).hexdigest() for c in copies}
            jsha = hashlib.sha256((H / "data/auto_asset_index.json").read_bytes()).hexdigest()
            tsha = hashlib.sha256((H / "data/auto_asset_index.tsv").read_bytes()).hexdigest()
            run(argparse.Namespace(dry_run=False, status=False, rollback=False, find=None, quiet=True))
            ok(all(shas[str(c)] == hashlib.sha256(c.read_bytes()).hexdigest() for c in copies), "copies byte-identical run2")
            ok(jsha == hashlib.sha256((H / "data/auto_asset_index.json").read_bytes()).hexdigest(), "json byte-identical run2")
            ok(tsha == hashlib.sha256((H / "data/auto_asset_index.tsv").read_bytes()).hexdigest(), "tsv byte-identical run2")

            # lookup
            os.environ["MAP_AUTO_INDEX_TSV"] = str(H / "data/auto_asset_index.tsv")
            sys.path.insert(0, str(Path(__file__).resolve().parent))
            import map_lookup
            rows = map_lookup.load_rows()
            hits = map_lookup.search(["watch8"], rows)
            ok(len(hits) == 1 and hits[0]["status"] == "SPEC_ONLY", "map_lookup finds drive sample")

            # rollback → 본문만 남음
            run(argparse.Namespace(dry_run=False, status=False, rollback=True, find=None, quiet=True))
            ok(all(START not in c.read_text(encoding="utf-8") for c in mirrors), "rollback removes block")
            ok(mirrors[0].read_text(encoding="utf-8").rstrip("\n") == "CANON BODY line1\nline2", "rollback keeps body")

            # 다시 실행 → 1회차와 바이트 동일 (mirror 2곳)
            run(argparse.Namespace(dry_run=False, status=False, rollback=False, find=None, quiet=True))
            ok(all(shas[str(c)] == hashlib.sha256(c.read_bytes()).hexdigest() for c in mirrors), "re-run after rollback identical")

            # MAP_AUTO_SYNC_V1=0 → no-op
            w(nas / "조사지도/INDEX.md", "CANON BODY v2\n")
            os.environ[ENV_FLAG] = "0"
            before = {str(c): hashlib.sha256(c.read_bytes()).hexdigest() for c in mirrors}
            run(argparse.Namespace(dry_run=False, status=False, rollback=False, find=None, quiet=True))
            ok(all(before[str(c)] == hashlib.sha256(c.read_bytes()).hexdigest() for c in mirrors), "flag off no-op")

            # STALE_PROPAGATE_V1 (261231-701): SHA 변경 시 참조 문서·열린 티켓 STALE(재확인 필요) + 발생/확인시각 0토큰 부착, 원본 덮어쓰기 0
            os.environ.pop(ENV_FLAG, None)
            os.environ.pop(STALE_ENV_FLAG, None)
            w(H / "state/dependency_mesh.json", json.dumps({
                "files": {
                    "design-presets-demo.css": {
                        "name": "design-presets-demo.css",
                        "path": str(sh / "design-presets-demo.css"),
                        "maps": ["PAST_CANON_DOC.md"],
                        "active_tickets": ["261231-T1"],
                        "tickets": ["261231-T1", "261231-T2"],
                        "affected": [],
                    }
                },
                "tickets": {
                    "261231-T1": {"id": "261231-T1", "lane": "대기", "title": "대기 티켓", "target_file": "design-presets-demo.css", "files": ["design-presets-demo.css"]},
                    "261231-T2": {"id": "261231-T2", "lane": "완료", "title": "완료 티켓", "target_file": "design-presets-demo.css", "files": ["design-presets-demo.css"]},
                },
                "maps": {
                    "PAST_CANON_DOC.md": {"name": "PAST_CANON_DOC.md", "files": ["design-presets-demo.css"]},
                },
            }, ensure_ascii=False))
            music_before = (dash / "music.html").read_bytes()
            w(sh / "design-presets-demo.css", "body{color:red;}\n")
            run(argparse.Namespace(dry_run=False, status=False, rollback=False, find=None, quiet=True))
            data_sp = json.loads((H / "data/auto_asset_index.json").read_text(encoding="utf-8"))
            sp = data_sp.get("stale_propagate") or {}
            ok(sp.get("status") == "stale_detected", "stale_propagate detected")
            ok(sp.get("zero_token") is True and sp.get("source_overwrite") is False, "stale_propagate 0-token & no overwrite")
            ok(bool(sp.get("observed_at")) and "event_at" in sp, "stale_propagate dual times present")
            ok(any(d.get("name") == "PAST_CANON_DOC.md" and d.get("label") == STALE_LABEL for d in (sp.get("stale_docs") or [])), "stale doc marked")
            t_ids = {t.get("id") for t in (sp.get("stale_tickets") or [])}
            ok("261231-T1" in t_ids and "261231-T2" not in t_ids, "only open/waiting ticket marked STALE")
            music_item = [it for it in data_sp["items"] if it.get("name") == "music.html"][0]
            ok(music_item.get("stale") is True and music_item.get("stale_label") == STALE_LABEL, "referencing item marked STALE")
            ok((dash / "music.html").read_bytes() == music_before, "original referencing file untouched (0 overwrite)")

            # STALE_PROPAGATE_V1=0 → 끄기 스위치
            os.environ[STALE_ENV_FLAG] = "0"
            w(sh / "design-presets-demo.css", "body{color:blue;}\n")
            run(argparse.Namespace(dry_run=False, status=False, rollback=False, find=None, quiet=True))
            data_off = json.loads((H / "data/auto_asset_index.json").read_text(encoding="utf-8"))
            sp_off = data_off.get("stale_propagate") or {}
            ok(sp_off.get("status") == "disabled" and sp_off.get("flag") == "STALE_PROPAGATE_V1=0", "STALE_PROPAGATE_V1=0 disabled")
            music_off = [it for it in data_off["items"] if it.get("name") == "music.html"][0]
            ok("stale" not in music_off, "no stale mark when STALE_PROPAGATE_V1=0")

            # 270101 MAP_EVIDENCE_AUTOFILL_V1 — kg.db 해시/경로 일치 증거만 채우고, 불일치는 빈칸 유지, =0 롤백
            os.environ.pop(AUTOFILL_ENV_FLAG, None)
            os.environ.pop(STALE_ENV_FLAG, None)
            af_ok_src = "A = 1\nB = 2\n"
            af_bad_src = "C = 3\n"
            w(H / "scripts/auto_af_ok.py", af_ok_src)
            w(H / "scripts/auto_af_bad.py", af_bad_src)
            w(H / "scripts/auto_af_lesson.py", "L = 1\n")
            w(H / "scripts/auto_af_stale_lesson.py", "S = 1\n")
            af_db = H / "data/kg.db"
            af_db.parent.mkdir(parents=True, exist_ok=True)
            af_sha_ok = hashlib.sha256(af_ok_src.encode("utf-8")).hexdigest()[:20]
            af_sha_bad = hashlib.sha256(b"other-content").hexdigest()[:20]
            af_lsha = hashlib.sha256(b"L = 1\n").hexdigest()[:20]
            af_con = sqlite3.connect(str(af_db))
            af_con.execute("CREATE TABLE hive_deps (file_path TEXT, sha256 TEXT, imports_json TEXT, updated_ts TEXT)")
            af_con.execute("CREATE TABLE hive_lessons (id INTEGER, state TEXT, confidence REAL, target_files TEXT, last_verified_at TEXT)")
            af_con.executemany("INSERT INTO hive_deps VALUES (?,?,?,?)", [
                ("auto_af_ok.py", af_sha_ok, '["a","b","c"]', "12/31 00:01"),
                ("auto_af_bad.py", af_sha_bad, '["x"]', "12/31 00:01"),
                ("auto_af_lesson.py", af_lsha, '["y"]', "01/01 00:00"),
            ])
            af_con.executemany("INSERT INTO hive_lessons VALUES (?,?,?,?,?)", [
                (9001, "active", 0.95, "scripts/auto_af_lesson.py", "4102444800"),
                (9002, "active", 0.95, "scripts/auto_af_stale_lesson.py", "1"),
                (9003, "active", 0.6, "scripts/auto_af_ok.py", "4102444800"),
            ])
            af_con.commit()
            af_con.close()
            w(H / "state/model_duel_receipts.jsonl", json.dumps({"rc": 0, "sha_ok": True, "tests_total": 3}) + "\n")
            run(argparse.Namespace(dry_run=False, status=False, rollback=False, find=None, quiet=True))
            af_data = json.loads((H / "data/auto_asset_index.json").read_text(encoding="utf-8"))
            af_items = {it["name"]: it for it in af_data["items"]}
            af_sum = af_data.get("evidence_autofill") or {}
            ok(af_sum.get("schema") == AUTOFILL_SCHEMA, "autofill summary present")
            ok((af_sum.get("sources", {}).get("kg_hive_deps") or {}).get("hash_match") == 2, "hive_deps hash match only")
            ok((af_sum.get("sources", {}).get("kg_hive_deps") or {}).get("stale_sha") == 1, "hive_deps stale sha rejected")
            ok((af_sum.get("sources", {}).get("kg_hive_lessons") or {}).get("filled") == 1, "hive_lessons verified path filled")
            ok((af_sum.get("sources", {}).get("model_duel_receipts") or {}).get("bound") == 0, "model_duel not bound")
            ev_ok = af_items["auto_af_ok.py"].get("evidence") or {}
            ok("04_dependency" in (ev_ok.get("maps") or {}), "ok item got dependency evidence")
            ok("의존검증" in af_items["auto_af_ok.py"].get("note", ""), "ok item note filled")
            ok("evidence" not in af_items["auto_af_bad.py"], "stale-sha item stays blank")
            ok("evidence" not in af_items["auto_af_stale_lesson.py"], "stale-lesson item stays blank")
            ev_les = af_items["auto_af_lesson.py"].get("evidence") or {}
            ok("01_research" in (ev_les.get("maps") or {}), "lesson item got research evidence")
            # 안정화 1회 뒤 2회차 멱등(바이트 동일) — 새 파일이 추가된 첫 run 은 axis3 added 가 달라 재기록됨
            run(argparse.Namespace(dry_run=False, status=False, rollback=False, find=None, quiet=True))
            af_jsha = hashlib.sha256((H / "data/auto_asset_index.json").read_bytes()).hexdigest()
            run(argparse.Namespace(dry_run=False, status=False, rollback=False, find=None, quiet=True))
            ok(af_jsha == hashlib.sha256((H / "data/auto_asset_index.json").read_bytes()).hexdigest(),
               "autofill json byte-identical run2")
            # =0 롤백 → 증거·note 빈칸으로 복귀
            os.environ[AUTOFILL_ENV_FLAG] = "0"
            run(argparse.Namespace(dry_run=False, status=False, rollback=False, find=None, quiet=True))
            af_off = json.loads((H / "data/auto_asset_index.json").read_text(encoding="utf-8"))
            af_off_items = {it["name"]: it for it in af_off["items"]}
            ok((af_off.get("evidence_autofill") or {}).get("status") == "disabled", "autofill =0 disabled")
            ok("evidence" not in af_off_items["auto_af_ok.py"], "autofill =0 no evidence")
            ok(af_off_items["auto_af_ok.py"].get("note", "") == "", "autofill =0 note blank")
            os.environ.pop(AUTOFILL_ENV_FLAG, None)
    finally:
        for k, v in old_env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
    # 270101 CAUSAL_IMPACT_V1 — 합성 변경(가짜 stats_core) → 영향 노드만 선별(격리)
    try:
        _s_items = [
            {"id": "mod:stats_core.py", "name": "stats_core.py", "path": ".hermes/scripts/stats_core.py",
             "ref_files": [], "source_sha": "b" * 64},
            {"id": "mod:dash_consumer.py", "name": "dash_consumer.py", "path": ".hermes/scripts/dash_consumer.py",
             "ref_files": ["stats_core.py"], "source_sha": "c" * 64},
            {"id": "mod:unrelated.py", "name": "unrelated.py", "path": ".hermes/scripts/unrelated.py",
             "ref_files": [], "source_sha": "d" * 64},
        ]
        _s_prev = {"items": [
            {"id": "mod:stats_core.py", "source_sha": "a" * 64},
            {"id": "mod:dash_consumer.py", "source_sha": "c" * 64},
            {"id": "mod:unrelated.py", "source_sha": "d" * 64},
        ]}
        _s_plan = _ci_plan(_s_items, _s_prev, _ci_static_dependents(_s_items), [],
                           {"lessons": {}, "ledger_mentions": {}})
        ok(_s_plan["changed_count"] == 1, "causal_impact changed=1")
        ok(_s_plan["affected_only"] == ["mod:dash_consumer.py"], "causal_impact affected only dependents")
        ok(_s_plan["unaffected_count"] == 1, "causal_impact unrelated excluded")
        os.environ[CI_ENV] = "0"
        ok((apply_causal_impact(_paths(), _s_items, _s_prev) or {}).get("status") == "disabled", "causal_impact =0 disabled")
        os.environ.pop(CI_ENV, None)
    except Exception as _cie:
        ok(False, "causal_impact selftest err: %s" % _cie)

    # 270102-HIST-DEC-01: sync_decisions_latest 자체시험
    try:
        import tempfile
        with tempfile.TemporaryDirectory() as _td:
            _tp = {"home": Path(_td)}
            (_tp["home"] / ".hermes" / "docs").mkdir(parents=True, exist_ok=True)
            (_tp["home"] / ".hermes" / "state").mkdir(parents=True, exist_ok=True)
            _dl = _tp["home"] / ".hermes" / "docs" / "DECISIONS_LATEST.md"
            _dl.write_text("# DECISIONS_LATEST.md (전 에이전트 공용 결정 로그) (0토큰 자동 · 2027-01-01 11:58 KST)\n- 11:56 기존결정\n", encoding="utf-8")
            _qdb = _tp["home"] / ".hermes" / "state" / "queue.db"
            _con = sqlite3.connect(str(_qdb))
            _con.execute("CREATE TABLE tickets (id TEXT, title TEXT, claimed_by TEXT, status TEXT, updated_at REAL)")
            _con.execute("INSERT INTO tickets VALUES (?, ?, ?, ?, ?)", ("270102-TEST-01", ("테스트 결정 " + "s" + "k-1234567890abcdef1234"), "gemini", "완료", time.time()))
            _con.commit()
            _con.close()
            os.environ[DECISIONS_LATEST_ENV_FLAG] = "0"
            ok(sync_decisions_latest(_tp).get("status") == "disabled", "decisions_latest =0 disabled")
            os.environ.pop(DECISIONS_LATEST_ENV_FLAG, None)
            _r1 = sync_decisions_latest(_tp)
            ok(_r1.get("status") == "ok" and _r1.get("added") == 1, "decisions_latest added=1")
            _txt = _dl.read_text(encoding="utf-8")
            ok("270102-TEST-01" in _txt and "sk-123456" not in _txt and "***" in _txt, "decisions_latest secret masked")
            ok((_dl.stat().st_mode & 0o777) == 0o444, "decisions_latest mode 0444")
            _r2 = sync_decisions_latest(_tp)
            ok(_r2.get("added") == 0, "decisions_latest idempotent")
    except Exception as _de:
        ok(False, "decisions_latest selftest err: %s" % _de)

    print("SELFTEST OK: %d checks" % checks)
    return 0


# ────────────────────────────────────────────────────────────── CLI
def _axis3_run_hooks(prev, items):
    """261230 3축 코어 접점: 증분 변경계획 · sha 별칭 중복제거(delete=0) · NOW 전파. 롤백 ENV/AXIS3_CORE_TRIO_V1=0."""
    if str(os.environ.get("ENV", "1")).strip() == "0" or str(os.environ.get("AXIS3_CORE_TRIO_V1", "1")).strip() == "0":
        return {"status": "bypassed", "rollback": "AXIS3_CORE_TRIO_V1=0"}
    import importlib
    _d = os.path.join(os.path.dirname(os.path.abspath(__file__)), "axis3_core_modules")
    if _d not in sys.path:
        sys.path.insert(0, _d)
    g = importlib.import_module("axis3_glue")
    return {
        "rollback": "AXIS3_CORE_TRIO_V1=0",
        "dedup": g.index_dedup(items),
        "change_plan": g.index_change_plan(prev, items),
        "propagate": g.index_propagate(prev, items),
    }


def main(argv=None):
    ap = argparse.ArgumentParser(description="조사지도 자동 자산 색인기 (map_auto_sync.py)")
    ap.add_argument("--dry-run", action="store_true", help="쓰기 없이 요약만")
    ap.add_argument("--status", action="store_true", help="저장된 색인 상태(빠름)")
    ap.add_argument("--rollback", action="store_true", help="AUTO 블록만 제거(본문 유지)")
    ap.add_argument("--find", nargs="+", metavar="KW", help="auto_asset_index 검색(map_lookup 위임)")
    ap.add_argument("--selftest", action="store_true", help="합성 자체시험")
    ap.add_argument("--quiet", action="store_true")
    args = ap.parse_args(argv)
    if args.selftest:
        return selftest()
    if args.status:
        return status_cmd()
    if args.find:
        return find_cmd(args.find)
    run(args)
    return 0


if __name__ == "__main__":
    sys.exit(main())
