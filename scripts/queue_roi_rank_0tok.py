#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""queue_roi_rank_0tok.py — 0토큰 비용효과 대기열 정렬 (읽기 전용).

목적
  N100 가족 공용 작업장의 `대기` 티켓을 비용 대비 효과 순으로 정렬하는 0토큰 도구.
  새 서버·새 DB 없이 기존 `~/.hermes/scripts/roi_calculator.py` 를 수정하지 않고
  import 해 `compute_roi` 를 재사용한다.

점수 규칙 (PLAYBOOK §13 가중치, 합 100)
  실사용 개선 25 · 다른 작업 병목 해소 25 · 토큰·시간 절감 20 ·
  긴급도·장애 영향 15 · 기존 부품 재사용 10 · 장기 자산 축적 5

measured / unmeasured 구분 (왜곡 금지)
  * measured   : 실제 비용·효과 측정치가 있는 티켓
                 (roi_calculator findings 매칭, 티켓의 명시 metrics, 또는 아래 실측 어댑터).
                 6개 항목 가중합(0~100). 측정치가 없는 항목은 0이 아닌 중립 0.5(50점).
  * 실측 어댑터(270102): `logs/llm-usage.jsonl` 의 티켓 귀속 실측 사용량
                 (usage_state=MEASURED 또는 token_usage_state=EXACT 행만)과
                 `state/queue.db` events 의 진행중 진입·대기 반송 이력, 티켓 frontmatter
                 의존(depends_on/prereq/blocked_by)만 읽어 measured 지표를 산출한다.
                 없는 값은 지어내지 않고 중립(0.5)/미집계를 그대로 유지한다.
                 - 토큰·시간 절감: 실측 반송으로 이미 소모된 작업자 시간(분)과 실측 소비 토큰의
                   포화 곡선 x/(x+반값) 중 큰 값(반값: 120분 · 100만 토큰).
                 - 병목 해소: 다른 미완료 티켓이 이 티켓을 depends_on/prereq/blocked_by 로
                   참조한 건수 n/(n+1). 참조 0건은 근거 없음 → 중립 유지.
                 - 긴급도: 기존처럼 티켓 priority 로 보완(P0 1.0·P1 0.75·P2 0.4).
  * unmeasured : 측정치가 없는 티켓. 0점이나 저가치로 왜곡하지 않고
                 중립 기준점 50.0 으로 두며, 동점은 기존 대기열 순서를 그대로 유지한다.
                 집계 출력에 미집계 비율(unmeasured_ratio)을 함께 표시한다.

안전장치
  * QUEUE_ROI_0TOK=0  → 정렬 없이 기존 순서 그대로 반환 (1초 롤백).
  * 계산 실패(예외)   → 기존 순서 그대로 폴백 (sorted=false, fallback=true).
  * DB 는 sqlite mode=ro URI 로만 열며 쓰기(INSERT/UPDATE/DDL)를 하지 않는다.
  * 동점은 stable sort 로 기존 순서를 보존한다.

사용법
  python3 queue_roi_rank_0tok.py                  # 텍스트 출력(전체)
  python3 queue_roi_rank_0tok.py --top 5          # 상위 5건만 표시
  python3 queue_roi_rank_0tok.py --json           # JSON 출력
  python3 queue_roi_rank_0tok.py --self-test      # 격리 가상 대기열 자체 시험
  QUEUE_ROI_0TOK=0 python3 queue_roi_rank_0tok.py # 롤백 확인
"""

import argparse
import importlib
import json
import os
import re
import sqlite3
import sys
import tempfile
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote

TOOL_NAME = "queue_roi_rank_0tok"
TOOL_VERSION = "1.0"
HERMES = Path.home() / ".hermes"
ENV_SWITCH = "QUEUE_ROI_0TOK"
DEFAULT_DB_CANDIDATES = ("data/queue.db", "state/queue.db", "queue.db")

# PLAYBOOK §13 우선순위 가중치 (합 100)
WEIGHTS = {
    "real_use": 25.0,    # 실사용 개선
    "bottleneck": 25.0,  # 다른 작업 병목 해소
    "savings": 20.0,     # 토큰·시간 절감
    "urgency": 15.0,     # 긴급도·장애 영향
    "reuse": 10.0,       # 기존 부품 재사용
    "asset": 5.0,        # 장기 자산 축적
}
WEIGHT_KO = {
    "real_use": "실사용 개선",
    "bottleneck": "병목 해소",
    "savings": "토큰·시간 절감",
    "urgency": "긴급도·장애 영향",
    "reuse": "기존 부품 재사용",
    "asset": "장기 자산 축적",
}
METRIC_ALIASES = {
    "실사용": "real_use", "실사용 개선": "real_use", "real_use": "real_use",
    "병목": "bottleneck", "병목 해소": "bottleneck", "bottleneck": "bottleneck",
    "절감": "savings", "토큰·시간 절감": "savings", "savings": "savings",
    "긴급": "urgency", "긴급도": "urgency", "긴급도·장애 영향": "urgency", "urgency": "urgency",
    "재사용": "reuse", "부품 재사용": "reuse", "기존 부품 재사용": "reuse", "reuse": "reuse",
    "자산": "asset", "자산 축적": "asset", "장기 자산 축적": "asset", "asset": "asset",
}

NEUTRAL_COMPONENT = 0.5   # 측정치 없는 항목의 중립값 (0으로 왜곡하지 않음)
NEUTRAL_SCORE = 50.0      # unmeasured 티켓의 중립 기준점 (가중치 합 100 * 0.5)
ROI_FULL = 0.5            # roi_calculator roi 0.5 이상을 1.0(만점)으로 정규화

# 실측 어댑터(270102): 로그·이벤트의 실제 숫자만 measured 로 반영한다.
ADAPTER_NAME = "queue_llm_usage_adapter"
ADAPTER_VERSION = "1.0"
REWORK_HALF_MIN = 120.0   # 반송으로 낭비된 작업자 시간 120분일 때 절감 여지 0.5
TOKEN_HALF = 1_000_000.0  # 실측 소비 토큰 100만일 때 절감 여지 0.5
DEPENDENT_HALF = 1.0      # 이 티켓에 걸린 후속 의존 1건일 때 병목 해소 0.5
_TICKET_ID_SPLIT = re.compile(r"[,\s|:;\[\]()\"']+")
REAL_USE_CATEGORIES = {"브리핑", "요약"}

# roi_calculator import 자체가 불가능할 때만 쓰는 최소 호환 거울값(원본 상수와 동일).
_FALLBACK_DEV = {"브리핑": 180, "요약": 120, "유지보수": 60, "정비": 90, "API": 30, "프롬프트": 20, "승인대기": 0}
_FALLBACK_MAINT = {"브리핑": 10, "요약": 10, "유지보수": 5, "정비": 5, "API": 5, "프롬프트": 2, "승인대기": 0}
_FALLBACK_AUTO_SAVE = {"브리핑": 15, "요약": 20, "유지보수": 3, "정비": 2, "API": 1, "프롬프트": 2, "승인대기": 0}
_FALLBACK_FAIL_COST = {"환경설정": 5, "API": 10, "프롬프트": 5, "사용자승인대기": 5, "default": 3}


# ─────────────────────────── roi_calculator 재사용 ───────────────────────────

def load_roi_calculator():
    """기존 roi_calculator.py 를 수정 없이 import 해 반환. 실패 시 None."""
    try:
        for p in (str(HERMES), str(HERMES / "scripts")):
            if p not in sys.path:
                sys.path.insert(0, p)
        mod = sys.modules.get("roi_calculator")
        if mod is None:
            mod = importlib.import_module("roi_calculator")
        return mod if hasattr(mod, "compute_roi") else None
    except Exception:
        return None


def discover_findings(roi_mod=None):
    """harvest_findings.json(실제 경로) → 없으면 roi_calculator.load_findings() 순."""
    profile = os.environ.get("HERMES_PROFILE", "jiwoo_hermes_bot")
    real_path = HERMES / "profiles" / profile / "runtime" / "harvest_findings.json"
    findings = []
    if real_path.exists():
        try:
            data = json.loads(real_path.read_text(encoding="utf-8", errors="ignore"))
            f = data.get("findings", []) if isinstance(data, dict) else []
            if isinstance(f, list):
                findings = [x for x in f if isinstance(x, dict)]
        except Exception:
            findings = []
    if not findings and roi_mod is not None and hasattr(roi_mod, "load_findings"):
        try:
            f = roi_mod.load_findings() or []
            if isinstance(f, list):
                findings = [x for x in f if isinstance(x, dict)]
        except Exception:
            pass
    return findings


def _fallback_fail_category(reason):
    if not reason:
        return "default"
    r = str(reason).lower()
    for k in ("환경설정", "config", "env", "setting"):
        if k in r:
            return "환경설정"
    for k in ("api", "openai", "anthropic", "llm", "모델"):
        if k in r:
            return "API"
    for k in ("프롬프트", "prompt", "출력"):
        if k in r:
            return "프롬프트"
    for k in ("승인", "사용자", "confirm", "approval"):
        if k in r:
            return "사용자승인대기"
    return "default"


def _compat_compute_roi(finding):
    """roi_calculator 를 import 할 수 없을 때만 쓰는 동일 공식 어댑터."""
    category = finding.get("category", "기타")
    dev_min = _FALLBACK_DEV.get(category, 60)
    maint_week = _FALLBACK_MAINT.get(category, 5)
    success = bool(finding.get("success", False))
    denominator = dev_min + (maint_week * 4)
    if success:
        save_per_run = _FALLBACK_AUTO_SAVE.get(category, 5)
        weekly_save = save_per_run * 7
        roi = weekly_save / denominator if denominator > 0 else 0
    else:
        fail_cat = _fallback_fail_category(finding.get("fail_reason", ""))
        fail_cost = _FALLBACK_FAIL_COST.get(fail_cat, _FALLBACK_FAIL_COST["default"])
        weekly_cost = fail_cost * 7
        roi = -weekly_cost / denominator if denominator > 0 else 0
    return {"roi": round(roi, 3), "category": category, "success": success, "fail_reason": fail_cat if not success else ""}


def _roi_for_finding(finding, roi_mod):
    """기존 roi_calculator.compute_roi 우선 호출. 실패(예외)는 숨기지 않고 전파한다."""
    if roi_mod is not None and hasattr(roi_mod, "compute_roi"):
        out = roi_mod.compute_roi([dict(finding)])
        row = out[0]
        return (
            float(row.get("roi", 0.0)),
            row.get("category", "기타"),
            bool(row.get("success", False)),
            "roi_calculator.compute_roi",
        )
    row = _compat_compute_roi(finding)
    return float(row["roi"]), row["category"], bool(row["success"]), "compat_adapter_roi"


# ─────────────────── 실측 데이터 어댑터 (queue.db + llm-usage.jsonl) ───────────────────

def load_llm_usage_by_ticket(ticket_ids, path=None):
    """logs/llm-usage.jsonl 의 티켓 귀속 실측 사용량만 집계한다.

    실측 조건: usage_state == MEASURED 또는 token_usage_state == EXACT 인 행만.
    (측정 불가·미상 행은 버린다. 없는 값을 지어내지 않는다.)
    반환: ({ticket_id: {calls, tokens, ok, err}}, meta)
    """
    p = Path(path) if path else (HERMES / "logs" / "llm-usage.jsonl")
    meta = {"path": str(p), "exists": p.exists(), "lines": 0, "matched_rows": 0, "error": None}
    out = {}
    if not p.exists():
        return out, meta
    ids = {str(x) for x in (ticket_ids or []) if x}
    try:
        with p.open("r", encoding="utf-8", errors="ignore") as fh:
            for line in fh:
                meta["lines"] += 1
                line = line.strip()
                if not line:
                    continue
                try:
                    row = json.loads(line)
                except Exception:
                    continue
                if not isinstance(row, dict):
                    continue
                tid = row.get("ticket_id") or row.get("ticket")
                if not tid or str(tid) not in ids:
                    continue
                measured = (
                    str(row.get("usage_state") or "").strip().upper() == "MEASURED"
                    or str(row.get("token_usage_state") or "").strip().upper() == "EXACT"
                )
                if not measured:
                    continue
                agg = out.setdefault(str(tid), {"calls": 0, "tokens": 0, "ok": 0, "err": 0})
                agg["calls"] += 1
                in_tok = row.get("in", row.get("input_tokens", 0)) or 0
                out_tok = row.get("out", row.get("output_tokens", 0)) or 0
                try:
                    agg["tokens"] += int(in_tok) + int(out_tok)
                except Exception:
                    pass
                if row.get("ok") is True:
                    agg["ok"] += 1
                elif row.get("ok") is False:
                    agg["err"] += 1
                meta["matched_rows"] += 1
    except Exception as exc:
        meta["error"] = f"{type(exc).__name__}: {exc}"[:200]
    return out, meta


def load_queue_activity(db_path, ticket_ids):
    """state/queue.db events 에서 티켓별 진행중 진입(attempts)·대기 반송(returns)·낭비 시간을 집계."""
    meta = {"available": False, "events_rows": 0, "error": None}
    out = {}
    ids = [str(x) for x in (ticket_ids or []) if x]
    if not ids:
        return out, meta
    con = None
    try:
        con = _connect_ro(db_path)
        if "events" not in _table_names(con):
            meta["error"] = "events 테이블 없음"
            return out, meta
        cols = {r[1] for r in con.execute("PRAGMA table_info(events)")}
        if not {"ticket_id", "detail", "ts"} <= cols:
            meta["error"] = "events 스키마 불일치"
            return out, meta
        placeholders = ",".join("?" for _ in ids)
        rows = con.execute(
            f"SELECT ticket_id, ts, detail FROM events WHERE ticket_id IN ({placeholders}) ORDER BY seq",
            ids,
        ).fetchall()
        meta["available"] = True
        meta["events_rows"] = len(rows)
    except Exception as exc:
        meta["error"] = f"{type(exc).__name__}: {exc}"[:200]
        return out, meta
    finally:
        if con is not None:
            con.close()

    seq_by_tid = {}
    for tid, ts, detail in rows:
        text = str(detail or "").strip()
        st = text.split()[0] if text else ""
        try:
            fts = float(ts or 0.0)
        except Exception:
            fts = 0.0
        seq_by_tid.setdefault(str(tid), []).append((fts, st))

    for tid, seq in seq_by_tid.items():
        attempts = returns = 0
        rework_sec = 0.0
        prev = None
        enter_ts = None
        for ts, st in seq:
            if st == "진행중" and prev != "진행중":
                attempts += 1
                enter_ts = ts
            elif st == "대기" and prev == "진행중":
                returns += 1
                if enter_ts is not None and ts >= enter_ts:
                    rework_sec += ts - enter_ts
                enter_ts = None
            prev = st
        out[tid] = {
            "events": len(seq),
            "attempts": attempts,
            "returns": returns,
            "rework_min": round(rework_sec / 60.0, 1),
        }
    return out, meta


def load_dependents(ticket_ids, db_path, ticket_root=None):
    """미완료 티켓 frontmatter 의 depends_on/prereq/blocked_by 를 읽어 이 티켓을 참조하는 쪽을 센다."""
    root = Path(ticket_root) if ticket_root else (HERMES / "local_queue" / "백로그_큐")
    targets = {str(x) for x in (ticket_ids or []) if x}
    meta = {"available": False, "root": str(root), "scanned": 0, "parsed": 0, "missing": 0, "error": None}
    deps = {t: set() for t in targets}
    if not targets:
        return {k: [] for k in targets}, meta
    if not root.exists():
        meta["error"] = "티켓 폴더 없음"
        return {k: [] for k in targets}, meta
    con = None
    try:
        con = _connect_ro(db_path)
        if "tickets" not in _table_names(con):
            meta["error"] = "tickets 테이블 없음"
            return {k: [] for k in targets}, meta
        rows = con.execute(
            "SELECT id, filename FROM tickets WHERE status NOT IN ('완료','취소')"
        ).fetchall()
        meta["available"] = True
    except Exception as exc:
        meta["error"] = f"{type(exc).__name__}: {exc}"[:200]
        return {k: [] for k in targets}, meta
    finally:
        if con is not None:
            con.close()

    for src_id, fn in rows:
        meta["scanned"] += 1
        fn_s = str(fn or "")
        p = root / fn_s if fn_s else None
        if p is None or not p.exists():
            cands = list(root.glob("*/*" + Path(fn_s).name)) if fn_s else []
            p = cands[0] if cands else None
        if p is None or not p.exists():
            meta["missing"] += 1
            continue
        try:
            text = p.read_text(encoding="utf-8", errors="ignore")
        except Exception:
            meta["missing"] += 1
            continue
        m = re.match(r"^---\n(.*?)\n---", text, re.S)
        if not m:
            meta["missing"] += 1
            continue
        meta["parsed"] += 1
        src = str(src_id or "")
        for line in m.group(1).splitlines():
            if not line.startswith(("depends_on:", "prereq:", "blocked_by:")):
                continue
            val = line.split(":", 1)[1] if ":" in line else ""
            for tok in _TICKET_ID_SPLIT.split(val):
                if tok in targets and src and tok != src:
                    deps[tok].add(src)
    return {k: sorted(v) for k, v in deps.items()}, meta


def build_measured_adapter(db_path, tickets, *, llm_usage_path=None, ticket_root=None):
    """티켓 목록에 대해 실측 어댑터 지표를 만든다. 실측 근거가 없는 티켓은 아무 값도 넣지 않는다."""
    ids = [str(t.get("id") or "") for t in (tickets or []) if isinstance(t, dict) and t.get("id")]
    ctx = {"name": ADAPTER_NAME, "version": ADAPTER_VERSION, "metrics": {}, "evidence": {}, "sources": {}}
    if not ids:
        return ctx
    usage, usage_meta = load_llm_usage_by_ticket(ids, llm_usage_path)
    activity, act_meta = load_queue_activity(db_path, ids)
    dependents, dep_meta = load_dependents(ids, db_path, ticket_root)
    ctx["sources"] = {"llm_usage": usage_meta, "queue_events": act_meta, "dependents": dep_meta}

    for tid in ids:
        metrics = {}
        ev = {}
        act = activity.get(tid)
        if act and int(act.get("attempts") or 0) >= 1:
            rework = float(act.get("rework_min") or 0.0)
            metrics["savings"] = rework / (rework + REWORK_HALF_MIN)
            ev["attempts"] = act["attempts"]
            ev["returns"] = act["returns"]
            ev["rework_min"] = act["rework_min"]
        u = usage.get(tid)
        if u and int(u.get("calls") or 0) >= 1:
            tokens = float(u.get("tokens") or 0)
            token_part = tokens / (tokens + TOKEN_HALF)
            metrics["savings"] = max(metrics.get("savings", 0.0), token_part)
            ev["llm_calls"] = u["calls"]
            ev["llm_tokens"] = u["tokens"]
            ev["llm_ok"] = u.get("ok", 0)
            ev["llm_err"] = u.get("err", 0)
        dep_ids = dependents.get(tid) or []
        if dep_ids:
            n = len(dep_ids)
            metrics["bottleneck"] = n / (n + DEPENDENT_HALF)
            ev["dependents"] = n
            ev["dependent_ids"] = dep_ids[:5]
        if metrics:
            ctx["metrics"][tid] = {k: round(float(v), 4) for k, v in metrics.items()}
            ctx["evidence"][tid] = ev
    return ctx


# ───────────────────────────── 항목 점수 계산 ─────────────────────────────

def _to_unit(value):
    """0..1 또는 0..100 값을 0..1 로 정규화. 숫자가 아니면 None."""
    if value is None or isinstance(value, bool):
        return None
    try:
        v = float(value)
    except Exception:
        return None
    if v != v:  # NaN
        return None
    if v > 1.0:
        v = v / 100.0
    return max(0.0, min(1.0, v))


def _urgency_from_priority(priority):
    p = str(priority or "").strip().upper()
    if not p:
        return None
    if p.startswith("P"):
        p = p[1:]
    table = {"0": 1.0, "1": 0.75, "2": 0.4, "3": 0.2, "4": 0.1, "5": 0.1, "9": 0.1}
    return table.get(p)


def _finding_match(ticket, findings):
    tid = str(ticket.get("id") or "").strip()
    title = str(ticket.get("title") or "").strip()
    for f in findings or []:
        if not isinstance(f, dict):
            continue
        task = str(f.get("task") or "").strip()
        if not task:
            continue
        if tid and (task == tid or task.startswith(tid + " ") or task.startswith(tid + "_") or task.startswith(tid + ":")):
            return f
        if title and task == title:
            return f
        if tid and len(tid) >= 6 and tid in task:
            return f
    return None


def measure_ticket(ticket, findings=None, roi_mod=None, adapter_metrics=None, adapter_evidence=None):
    """티켓 1건의 measured/unmeasured 상태와 6항목 가중 점수를 계산한다."""
    metrics = {}
    raw = ticket.get("metrics")
    if isinstance(raw, dict):
        for k, v in raw.items():
            key = METRIC_ALIASES.get(str(k).strip(), str(k).strip())
            if key in WEIGHTS:
                uv = _to_unit(v)
                if uv is not None:
                    metrics[key] = uv

    # 실측 어댑터 값(queue 이벤트·llm-usage 로그)은 티켓 명시 metrics 다음 우선순위로 합친다.
    adapter_keys = []
    if isinstance(adapter_metrics, dict):
        for k, v in adapter_metrics.items():
            key = METRIC_ALIASES.get(str(k).strip(), str(k).strip())
            if key in WEIGHTS and key not in metrics:
                uv = _to_unit(v)
                if uv is not None:
                    metrics[key] = uv
                    adapter_keys.append(key)
    adapter_keys.sort()

    finding = ticket.get("roi_finding")
    if not isinstance(finding, dict) or not finding:
        finding = _finding_match(ticket, findings)

    derived = {}
    sources = []
    roi_val = None
    if isinstance(finding, dict) and finding:
        roi_val, category, success, src = _roi_for_finding(finding, roi_mod)
        sources.append(src)
        if success:
            derived["savings"] = _to_unit(max(0.0, roi_val) / ROI_FULL)
            derived["real_use"] = 1.0 if category in REAL_USE_CATEGORIES else 0.75
        else:
            derived["savings"] = 0.0
            derived["real_use"] = 0.1
    if adapter_keys:
        sources.append("measured_adapter(" + ",".join(adapter_keys) + ")")
    if any(k for k in metrics if k not in adapter_keys):
        sources.append("explicit_metrics")

    measured = bool(derived or metrics)
    if not measured:
        comps = {k: {"weight": w, "value": None, "state": "unmeasured"} for k, w in WEIGHTS.items()}
        return {
            "measured": False,
            "status": "unmeasured",
            "score": NEUTRAL_SCORE,
            "components": comps,
            "source": "",
            "roi": None,
            "evidence": {},
            "score_basis": "neutral_unmeasured_baseline",
        }

    # measured 티켓도 측정치가 없는 항목은 0이 아닌 중립 0.5. 긴급도는 우선순위 메타로 보완.
    if "urgency" not in metrics and "urgency" not in derived:
        u = _urgency_from_priority(ticket.get("priority"))
        if u is not None:
            derived["urgency"] = u

    comps = {}
    total = 0.0
    for k, w in WEIGHTS.items():
        if k in metrics:
            val, state = metrics[k], "measured"
        elif k in derived:
            val, state = derived[k], "measured"
        else:
            val, state = NEUTRAL_COMPONENT, "neutral"
        comps[k] = {"weight": w, "value": round(val, 4), "state": state}
        total += w * val

    return {
        "measured": True,
        "status": "measured",
        "score": round(total, 3),
        "components": comps,
        "source": "+".join(sources),
        "roi": roi_val,
        "evidence": dict(adapter_evidence) if isinstance(adapter_evidence, dict) else {},
        "score_basis": "weighted_sum",
    }


def _public_item(ticket, original_idx, rank, measurement=None, status_override=None):
    t = ticket if isinstance(ticket, dict) else {"id": "", "title": str(ticket)}
    base = {
        "rank": rank,
        "original_rank": original_idx + 1,
        "id": str(t.get("id") or ""),
        "title": str(t.get("title") or ""),
        "priority": str(t.get("priority") or ""),
        "stage": str(t.get("stage") or ""),
        "tier": str(t.get("tier") or ""),
    }
    if measurement is None:
        base.update({
            "measured": None,
            "status": status_override or "rollback",
            "score": None,
            "moved": False,
            "source": "",
            "roi": None,
            "score_basis": "",
            "components": {},
            "evidence": {},
        })
    else:
        base.update({
            "measured": bool(measurement["measured"]),
            "status": status_override or measurement["status"],
            "score": measurement["score"],
            "moved": rank != original_idx + 1,
            "source": measurement.get("source", ""),
            "roi": measurement.get("roi"),
            "score_basis": measurement.get("score_basis", ""),
            "components": measurement.get("components", {}),
            "evidence": measurement.get("evidence", {}),
        })
    return base


def rank_queue(tickets, *, findings=None, roi_mod="auto", env=None, adapter=None):
    """대기열 티켓 목록을 비용효과 순으로 안정 정렬해 반환.

    - env QUEUE_ROI_0TOK=0 → 정렬 없이 기존 순서 그대로.
    - 계산 중 예외 → 기존 순서 그대로 폴백(fallback=true).
    - 동점(같은 score)은 기존 순서 유지(stable sort).
    - unmeasured 티켓은 50.0 중립 기준점 → 서로 동점 → 기존 순서 유지.
    """
    env = os.environ if env is None else env
    items = list(tickets or [])
    n = len(items)
    meta = {
        "tool": TOOL_NAME,
        "version": TOOL_VERSION,
        "weights": dict(WEIGHTS),
        "weights_ko": dict(WEIGHT_KO),
        "total": n,
    }

    switch = str(env.get(ENV_SWITCH, "1")).strip().lower()
    if switch == "0":
        out_items = [_public_item(t, i, i + 1, None, "rollback") for i, t in enumerate(items)]
        return {
            **meta,
            "rollback": True,
            "sorted": False,
            "fallback": False,
            "fallback_reason": "",
            "measured": None,
            "unmeasured": None,
            "unmeasured_ratio": None,
            "tie_groups": None,
            "moved": 0,
            "roi_calculator_available": False,
            "findings": 0,
            "items": out_items,
        }

    try:
        if roi_mod == "auto":
            roi_mod = load_roi_calculator()
        if findings is None:
            findings = discover_findings(roi_mod)

        adapter_metrics = {}
        adapter_evidence = {}
        if isinstance(adapter, dict):
            adapter_metrics = adapter.get("metrics") or {}
            adapter_evidence = adapter.get("evidence") or {}

        measured_list = []
        for t in items:
            if not isinstance(t, dict):
                raise TypeError("ticket 은 dict 여야 합니다")
            tid = str(t.get("id") or "")
            measured_list.append(measure_ticket(
                t, findings=findings, roi_mod=roi_mod,
                adapter_metrics=adapter_metrics.get(tid),
                adapter_evidence=adapter_evidence.get(tid),
            ))

        order = sorted(range(n), key=lambda i: (-measured_list[i]["score"], i))

        out_items = []
        for pos, i in enumerate(order, start=1):
            out_items.append(_public_item(items[i], i, pos, measured_list[i]))

        scores = [measured_list[i]["score"] for i in order]
        tie_groups = sum(1 for c in Counter(scores).values() if c > 1)
        m_cnt = sum(1 for m in measured_list if m["measured"])
        u_cnt = n - m_cnt
        moved = sum(1 for it in out_items if it["moved"])
        return {
            **meta,
            "rollback": False,
            "sorted": True,
            "fallback": False,
            "fallback_reason": "",
            "measured": m_cnt,
            "unmeasured": u_cnt,
            "unmeasured_ratio": round(u_cnt / n, 4) if n else 0.0,
            "tie_groups": tie_groups,
            "moved": moved,
            "roi_calculator_available": bool(roi_mod is not None),
            "findings": len(findings or []),
            "adapter_metrics_tickets": len(adapter_metrics) if isinstance(adapter, dict) else 0,
            "items": out_items,
        }
    except Exception as exc:
        reason = f"{type(exc).__name__}: {exc}"[:240]
        out_items = [_public_item(t, i, i + 1, None, "fallback") for i, t in enumerate(items)]
        return {
            **meta,
            "rollback": False,
            "sorted": False,
            "fallback": True,
            "fallback_reason": reason,
            "measured": None,
            "unmeasured": None,
            "unmeasured_ratio": None,
            "tie_groups": None,
            "moved": 0,
            "roi_calculator_available": bool(roi_mod is not None),
            "findings": len(findings or []) if isinstance(findings, list) else 0,
            "items": out_items,
        }


# ───────────────────────────── 읽기 전용 DB ─────────────────────────────

def _connect_ro(path):
    uri = "file:" + quote(str(Path(path)), safe="/") + "?mode=ro"
    return sqlite3.connect(uri, uri=True, timeout=3)


def _table_names(con):
    return {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type IN ('table','view')")}


def _ticket_columns(con):
    return [r[1] for r in con.execute("PRAGMA table_info(tickets)")]


def _count_pending(path):
    try:
        con = _connect_ro(path)
        try:
            if "tickets" not in _table_names(con):
                return None
            if "status" not in set(_ticket_columns(con)):
                return None
            return con.execute("SELECT COUNT(*) FROM tickets WHERE status='대기'").fetchone()[0]
        finally:
            con.close()
    except Exception:
        return None


def resolve_queue_db(explicit=None):
    """data/queue.db 또는 state/queue.db 중 대기 티켓이 있는 실제 DB 선택."""
    if explicit:
        return Path(explicit).expanduser()
    candidates = [HERMES / rel for rel in DEFAULT_DB_CANDIDATES]
    with_table = []
    for p in candidates:
        try:
            if not p.exists() or p.stat().st_size == 0:
                continue
        except OSError:
            continue
        cnt = _count_pending(p)
        if cnt is None:
            continue
        if cnt > 0:
            return p
        with_table.append(p)
    if with_table:
        return with_table[0]
    for p in candidates:
        if p.exists():
            return p
    return HERMES / "state" / "queue.db"


def _parse_dt(value, default_tz):
    s = str(value or "").strip()
    if not s:
        return None
    try:
        dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
    except Exception:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=default_tz)
    return dt


def load_pending_tickets(db_path, now=None):
    """status='대기' 티켓을 읽기 전용으로 읽어 실행 가능한 것만 추린다."""
    path = Path(db_path)
    con = _connect_ro(path)
    try:
        if "tickets" not in _table_names(con):
            raise ValueError(f"tickets 테이블이 없습니다: {path}")
        cols = set(_ticket_columns(con))
        if "id" not in cols or "status" not in cols:
            raise ValueError(f"tickets 스키마 불일치(id/status 없음): {path}")

        def col(name):
            return f"COALESCE({name}, '') AS {name}" if name in cols else f"'' AS {name}"

        updated_expr = "COALESCE(updated_at, 0) AS updated_at" if "updated_at" in cols else "0 AS updated_at"
        select = ", ".join([
            col("id"), col("title"), col("priority"), col("stage"), col("tier"),
            col("folder"), col("owner"), col("claimed_by"), col("resume_after"),
            updated_expr, col("status"),
        ])
        order = " ORDER BY updated_at DESC, id ASC" if "updated_at" in cols else " ORDER BY id ASC"
        rows = con.execute(f"SELECT {select} FROM tickets WHERE status = '대기'{order}").fetchall()
        names = ["id", "title", "priority", "stage", "tier", "folder", "owner",
                 "claimed_by", "resume_after", "updated_at", "status"]
        pending = [dict(zip(names, r)) for r in rows]
    finally:
        con.close()

    now_dt = now or datetime.now().astimezone()
    if now_dt.tzinfo is None:
        now_dt = now_dt.astimezone()
    executable, not_due, claimed = [], [], []
    for t in pending:
        if str(t.get("claimed_by") or "").strip():
            claimed.append(t)
            continue
        ra = _parse_dt(t.get("resume_after"), now_dt.tzinfo)
        if ra is not None and ra > now_dt:
            not_due.append(t)
            continue
        executable.append(t)

    return {
        "db": str(path),
        "pending_total": len(pending),
        "executable": executable,
        "skipped_claimed": len(claimed),
        "skipped_not_due": len(not_due),
        "not_due_ids": [str(t.get("id") or "") for t in not_due][:20],
    }


# ───────────────────────────── 출력 ─────────────────────────────

def render_text(res, top=0):
    lines = []
    if res.get("rollback"):
        mode = "롤백(QUEUE_ROI_0TOK=0, 정렬 안 함)"
    elif res.get("fallback"):
        mode = "폴백(계산 실패 → 기존 순서)"
    else:
        mode = "정렬"
    lines.append(f"[0토큰 비용효과 대기열 정렬] 모드={mode}")
    lines.append(f"  DB: {res.get('source_db', '-')} (읽기 전용)")
    q = res.get("queue") or {}
    if q:
        lines.append(
            f"  대기 {q.get('pending_total', '?')}건 → 실행가능 {q.get('executable', '?')}건 "
            f"(점유 제외 {q.get('skipped_claimed', 0)} · 시간 미도래 제외 {q.get('skipped_not_due', 0)})"
        )
    if res.get("fallback"):
        lines.append(f"  계산 실패 사유: {res.get('fallback_reason', '')}")
    if res.get("rollback"):
        lines.append("  QUEUE_ROI_0TOK=0 → 정렬 없이 기존 순서 그대로 반환했습니다.")
    else:
        m = res.get("measured")
        u = res.get("unmeasured")
        ratio = res.get("unmeasured_ratio") or 0.0
        lines.append(
            f"  집계: measured {m}건 · unmeasured {u}건 (미집계 비율 {ratio * 100:.1f}%) · "
            f"동점 묶음 {res.get('tie_groups')} · 순위 이동 {res.get('moved')}건"
        )
        lines.append(
            f"  roi_calculator={'사용(compute_roi)' if res.get('roi_calculator_available') else '미사용(호환 어댑터)'}"
            f" · findings {res.get('findings', 0)}건"
        )
        ad = res.get("adapter")
        if isinstance(ad, dict):
            src = ad.get("sources") or {}
            u = src.get("llm_usage") or {}
            evm = src.get("queue_events") or {}
            dp = src.get("dependents") or {}
            lines.append(
                f"  실측 어댑터: 지표 산출 {ad.get('metrics_tickets', 0)}건 · "
                f"llm-usage 일치 {u.get('matched_rows', 0)}행(파일 {'있음' if u.get('exists') else '없음'}) · "
                f"queue 이벤트 {evm.get('events_rows', 0)}행 · 의존 스캔 {dp.get('parsed', 0)}/{dp.get('scanned', 0)}건"
            )
            if ad.get("error"):
                lines.append(f"  실측 어댑터 오류: {ad.get('error')}")
    lines.append("  가중치: " + " · ".join(f"{WEIGHT_KO[k]} {int(WEIGHTS[k])}" for k in WEIGHTS))
    lines.append("")
    items = res.get("items") or []
    show = items[:top] if top and top > 0 else items
    lines.append("순위 | 점수 | 상태 | 원순위 | 우선순위 | 티켓ID | 제목")
    for it in show:
        score = "-" if it.get("score") is None else f"{it['score']:.1f}"
        title = str(it.get("title") or "")
        if len(title) > 76:
            title = title[:75] + "…"
        lines.append(
            f"{it.get('rank')} | {score} | {it.get('status')} | {it.get('original_rank')} | "
            f"{it.get('priority') or '-'} | {it.get('id')} | {title}"
        )
        if it.get("measured"):
            sub = " · ".join(
                f"{WEIGHT_KO[k]} {c['value']:.2f}" + ("(중립)" if c.get("state") == "neutral" else "")
                for k, c in (it.get("components") or {}).items()
            )
            lines.append(f"    └ {sub}")
            ev = it.get("evidence") or {}
            if ev:
                parts = []
                if ev.get("attempts") is not None:
                    parts.append(
                        f"시도 {ev.get('attempts')}회·반송 {ev.get('returns', 0)}회·소모 {ev.get('rework_min', 0)}분"
                    )
                if ev.get("llm_calls"):
                    parts.append(f"LLM 실측 {ev.get('llm_calls')}콜·{ev.get('llm_tokens', 0)}토큰")
                if ev.get("dependents"):
                    parts.append(f"후속 의존 {ev.get('dependents')}건")
                if parts:
                    lines.append("    └ 실측 근거: " + " · ".join(parts))
    if top and top < len(items):
        lines.append(f"  … 상위 {top}건 표시 / 전체 {len(items)}건")
    lines.append("")
    lines.append("※ unmeasured = 비용/효과 측정치 없음 → 0점이 아닌 중립 50점으로 두고 기존 순서를 유지합니다.")
    return "\n".join(lines)


# ───────────────────────────── 자체 시험 ─────────────────────────────

def run_self_test():
    results = []

    def check(name, cond, detail=""):
        ok_ = bool(cond)
        results.append((name, ok_))
        print(f"[{'PASS' if ok_ else 'FAIL'}] {name}" + (f" — {detail}" if detail else ""))

    roi_mod = load_roi_calculator()
    check("01_roi_calculator_import", roi_mod is not None and hasattr(roi_mod, "compute_roi"),
          "compute_roi 재사용 가능" if roi_mod is not None else "roi_calculator import 실패")

    # 1) measured 순위 정렬 (+ roi_calculator.compute_roi 경로 실제 사용)
    tickets = [
        {"id": "T1", "title": "low metrics", "priority": "P2",
         "metrics": {k: 0.2 for k in WEIGHTS}},
        {"id": "T2", "title": "roi finding 브리핑", "priority": "P1",
         "roi_finding": {"task": "T2", "category": "브리핑", "success": True, "time_min": 10}},
        {"id": "T3", "title": "high metrics", "priority": "P2",
         "metrics": {k: 0.9 for k in WEIGHTS}},
    ]
    r1 = rank_queue(tickets, findings=[], roi_mod=roi_mod, env={})
    ids1 = [it["id"] for it in r1["items"]]
    scores1 = {it["id"]: it["score"] for it in r1["items"]}
    cond1 = (
        ids1 == ["T3", "T2", "T1"]
        and r1["sorted"] and not r1["fallback"] and r1["measured"] == 3 and r1["unmeasured"] == 0
        and r1["items"][1]["source"] == "roi_calculator.compute_roi"
        and abs(scores1["T3"] - 90.0) < 0.01
        and 75.0 < scores1["T2"] < 76.0
        and abs(scores1["T1"] - 20.0) < 0.01
    )
    check("02_measure_rank_order", cond1,
          f"순서={ids1} 점수={{T3:{scores1.get('T3')}, T2:{scores1.get('T2')}, T1:{scores1.get('T1')}}}")

    # 2) 동점은 기존 순서 유지 (stable sort)
    tickets = [
        {"id": "X", "title": "low", "priority": "", "metrics": {"real_use": 0.2}},
        {"id": "Y", "title": "tie-first", "priority": "", "metrics": {"real_use": 0.6}},
        {"id": "Z", "title": "tie-second", "priority": "", "metrics": {"real_use": 0.6}},
    ]
    r2 = rank_queue(tickets, findings=[], roi_mod=roi_mod, env={})
    ids2 = [it["id"] for it in r2["items"]]
    cond2 = (
        ids2 == ["Y", "Z", "X"]
        and r2["items"][0]["score"] == r2["items"][1]["score"]
        and r2["tie_groups"] == 1
        and r2["items"][1]["original_rank"] == 3
        and r2["items"][2]["original_rank"] == 1
    )
    check("03_tie_preserve_order", cond2, f"순서={ids2} 동점묶음={r2['tie_groups']}")

    # 3) unmeasured 중립 기준점(0점 왜곡 금지) + 미집계 비율 + 상대 순서 유지
    tickets = [
        {"id": "U1", "title": "no data 1", "priority": "P1"},
        {"id": "M_low", "title": "measured low", "priority": "P2", "metrics": {k: 0.2 for k in WEIGHTS}},
        {"id": "U2", "title": "no data 2", "priority": "P2"},
        {"id": "M_high", "title": "measured high", "priority": "P1", "metrics": {k: 0.9 for k in WEIGHTS}},
        {"id": "U3", "title": "no data 3", "priority": "P0"},
    ]
    r3 = rank_queue(tickets, findings=[], roi_mod=roi_mod, env={})
    ids3 = [it["id"] for it in r3["items"]]
    un = [it for it in r3["items"] if not it["measured"]]
    cond3 = (
        ids3 == ["M_high", "U1", "U2", "U3", "M_low"]
        and len(un) == 3
        and all(it["status"] == "unmeasured" for it in un)
        and all(it["score"] == NEUTRAL_SCORE for it in un)
        and [it["id"] for it in un] == ["U1", "U2", "U3"]
        and all(c["value"] is None and c["state"] == "unmeasured"
                for it in un for c in it["components"].values())
        and r3["measured"] == 2 and r3["unmeasured"] == 3
        and abs(r3["unmeasured_ratio"] - 0.6) < 1e-9
    )
    check("04_unmeasured_neutral_and_ratio", cond3,
          f"순서={ids3} 미집계비율={r3['unmeasured_ratio']} unmeasured점수={[it['score'] for it in un]}")

    # 4) 계산 실패 시 기존 순서 그대로 폴백
    tickets = [
        {"id": "A", "title": "ok", "priority": "P1", "metrics": {k: 0.5 for k in WEIGHTS}},
        {"id": "B", "title": "bad finding", "priority": "P1",
         "roi_finding": {"task": "B", "category": ["unhashable"], "success": True}},
        {"id": "C", "title": "ok2", "priority": "P2"},
    ]
    r4 = rank_queue(tickets, findings=[], roi_mod=roi_mod, env={})
    ids4 = [it["id"] for it in r4["items"]]
    cond4 = (
        r4["fallback"] is True and r4["sorted"] is False and not r4["rollback"]
        and ids4 == ["A", "B", "C"]
        and all(it["status"] == "fallback" and it["score"] is None for it in r4["items"])
        and bool(r4["fallback_reason"])
    )
    check("05_error_fallback_original_order", cond4,
          f"순서={ids4} 사유={r4.get('fallback_reason', '')[:60]}")

    # 5) QUEUE_ROI_0TOK=0 롤백
    tickets = [
        {"id": "B", "title": "high", "priority": "P1", "metrics": {k: 1.0 for k in WEIGHTS}},
        {"id": "A", "title": "low", "priority": "P2", "metrics": {k: 0.1 for k in WEIGHTS}},
    ]
    r5 = rank_queue(tickets, findings=[], roi_mod=roi_mod, env={ENV_SWITCH: "0"})
    ids5 = [it["id"] for it in r5["items"]]
    cond5 = (
        r5["rollback"] is True and r5["sorted"] is False
        and ids5 == ["B", "A"]
        and all(it["score"] is None and it["status"] == "rollback" for it in r5["items"])
    )
    check("06_rollback_env_0", cond5, f"순서={ids5} rollback={r5['rollback']}")

    # 6) 실측 어댑터: 임시 queue.db·llm-usage·티켓 md 로 추출·연결을 격리 검증
    with tempfile.TemporaryDirectory() as td_s:
        td = Path(td_s)
        dbp = td / "queue.db"
        con = sqlite3.connect(dbp)
        con.execute("CREATE TABLE tickets (id TEXT, filename TEXT, status TEXT)")
        con.executemany("INSERT INTO tickets VALUES (?,?,?)", [
            ("A", "대기/A.md", "대기"),
            ("B", "대기/B.md", "대기"),
            ("C", "대기/C.md", "대기"),
            ("D", "대기/D.md", "대기"),
        ])
        con.execute("CREATE TABLE events (seq INTEGER PRIMARY KEY, ts REAL, kind TEXT, ticket_id TEXT, detail TEXT, generation TEXT)")
        con.executemany("INSERT INTO events (ts, kind, ticket_id, detail) VALUES (?,?,?,?)", [
            (100.0, "transition", "A", "대기 대기/A.md"),
            (160.0, "transition", "A", "진행중 진행중/A.md"),
            (1360.0, "transition", "A", "대기 대기/A.md"),
            (2000.0, "transition", "B", "대기 대기/B.md"),
        ])
        con.commit()
        con.close()
        root = td / "백로그_큐"
        (root / "대기").mkdir(parents=True)
        (root / "대기/A.md").write_text("---\nid: A\n---\n", encoding="utf-8")
        (root / "대기/B.md").write_text("---\nid: B\n---\n", encoding="utf-8")
        (root / "대기/C.md").write_text("---\nid: C\ndepends_on: A\n---\n", encoding="utf-8")
        (root / "대기/D.md").write_text("---\nid: D\nprereq: \"pending:A|depends_on:A\"\n---\n", encoding="utf-8")
        usage_p = td / "llm-usage.jsonl"
        usage_p.write_text("\n".join([
            json.dumps({"ticket_id": "A", "usage_state": "MEASURED", "in": 100, "out": 50}),
            json.dumps({"ticket_id": "A", "usage_state": "MEASURED", "in": 50, "out": 50}),
            json.dumps({"ticket_id": "B", "usage_state": "UNKNOWN", "in": 999, "out": 999}),
            json.dumps({"ticket_id": "X", "usage_state": "MEASURED", "in": 1, "out": 1}),
        ]) + "\n", encoding="utf-8")

        act, act_meta = load_queue_activity(dbp, ["A", "B"])
        usage, usage_meta = load_llm_usage_by_ticket(["A", "B"], usage_p)
        deps, dep_meta = load_dependents(["A", "B"], dbp, root)
        ctx = build_measured_adapter(dbp, [{"id": "A"}, {"id": "B"}], llm_usage_path=usage_p, ticket_root=root)
        exp_sav = round(max(20.0 / (20.0 + REWORK_HALF_MIN), 250.0 / (250.0 + TOKEN_HALF)), 4)
        exp_bot = round(2.0 / (2.0 + DEPENDENT_HALF), 4)
        cond_extract = (
            act.get("A") and act["A"]["attempts"] == 1 and act["A"]["returns"] == 1
            and act["A"]["rework_min"] == 20.0 and act_meta.get("available")
            and "B" not in usage and usage.get("A", {}).get("calls") == 2
            and usage["A"]["tokens"] == 250 and usage_meta.get("matched_rows") == 2
            and deps.get("A") == ["C", "D"] and deps.get("B") == [] and dep_meta.get("parsed") == 4
            and ctx["metrics"].get("A", {}).get("savings") == exp_sav
            and ctx["metrics"]["A"].get("bottleneck") == exp_bot
            and "B" not in ctx["metrics"]
        )
        check("08_adapter_extract_real_inputs", cond_extract,
              f"A지표={ctx['metrics'].get('A')} 의존={deps.get('A')} usage행={usage_meta.get('matched_rows')}")

        tickets_ap = [
            {"id": "A", "title": "measured by adapter", "priority": "P0"},
            {"id": "B", "title": "no evidence", "priority": "P1"},
        ]
        r8 = rank_queue(tickets_ap, findings=[], roi_mod=roi_mod, env={}, adapter=ctx)
        it_a = r8["items"][0]
        exp_score = round(25.0 * 0.5 + 25.0 * exp_bot + 20.0 * exp_sav + 15.0 * 1.0 + 10.0 * 0.5 + 5.0 * 0.5, 3)
        cond8 = (
            [i["id"] for i in r8["items"]] == ["A", "B"]
            and it_a["measured"] is True and it_a["status"] == "measured"
            and "measured_adapter" in (it_a.get("source") or "")
            and it_a.get("evidence", {}).get("attempts") == 1
            and abs(it_a["score"] - exp_score) < 0.05
            and r8["items"][1]["measured"] is False
            and r8["items"][1]["score"] == NEUTRAL_SCORE
            and r8["measured"] == 1 and r8["unmeasured"] == 1
            and abs(r8["unmeasured_ratio"] - 0.5) < 1e-9
            and r8.get("adapter_metrics_tickets") == 1
        )
        check("09_adapter_measured_unmeasured_boundary", cond8,
              f"순서={[i['id'] for i in r8['items']]} A점수={it_a['score']} 기대={exp_score} B상태={r8['items'][1]['status']}")

        r9 = rank_queue(tickets_ap, findings=[], roi_mod=roi_mod, env={ENV_SWITCH: "0"}, adapter=ctx)
        cond9 = (
            r9["rollback"] is True and r9["sorted"] is False
            and [i["id"] for i in r9["items"]] == ["A", "B"]
            and all(i["score"] is None and i["evidence"] == {} for i in r9["items"])
        )
        check("10_adapter_rollback_env_0", cond9, f"순서={[i['id'] for i in r9['items']]} rollback={r9['rollback']}")

    # 7) 측정치 항목 없는 measured 티켓은 중립 0.5(0 아님)로 채움 확인
    tickets = [{"id": "P", "title": "partial", "priority": "P0", "metrics": {"savings": 1.0}}]
    r6 = rank_queue(tickets, findings=[], roi_mod=roi_mod, env={})
    comps = r6["items"][0]["components"]
    expected = 20.0 * 1.0 + 15.0 * 1.0 + 65.0 * 0.5  # savings 20 + urgency(P0) 15 + 나머지 65*0.5
    cond6 = (
        r6["items"][0]["measured"] is True
        and abs(r6["items"][0]["score"] - expected) < 0.01
        and all(comps[k]["value"] == 0.5 and comps[k]["state"] == "neutral"
                for k in ("real_use", "bottleneck", "reuse", "asset"))
    )
    check("07_missing_component_neutral_not_zero", cond6,
          f"점수={r6['items'][0]['score']} 기대={expected}")

    passed = sum(1 for _, ok_ in results if ok_)
    total = len(results)
    print(f"SELF-TEST: {passed}/{total} PASS")
    return 0 if passed == total else 1


# ───────────────────────────── CLI ─────────────────────────────

def main(argv=None):
    ap = argparse.ArgumentParser(description="0토큰 비용효과 대기열 정렬 (읽기 전용)")
    ap.add_argument("--self-test", action="store_true", help="가상 대기열로 격리 자체 시험")
    ap.add_argument("--json", action="store_true", help="JSON 으로 출력")
    ap.add_argument("--queue-db", default="", help="queue.db 경로 지정(기본: 자동 탐색)")
    ap.add_argument("--top", type=int, default=0, help="텍스트 출력 상위 N건만 표시")
    ap.add_argument("--now", default="", help="시간 판정 기준 ISO 시각(시험용)")
    args = ap.parse_args(argv)

    if args.self_test:
        return run_self_test()

    now = None
    if args.now:
        try:
            now = datetime.fromisoformat(args.now)
        except Exception as exc:
            print(f"--now 해석 실패: {exc}", file=sys.stderr)
            return 2

    try:
        db = resolve_queue_db(args.queue_db or None)
        loaded = load_pending_tickets(db, now=now)
    except Exception as exc:
        err = {"error": f"{type(exc).__name__}: {exc}", "db": args.queue_db or ""}
        if args.json:
            print(json.dumps(err, ensure_ascii=False, indent=2))
        else:
            print(f"대기열 읽기 실패: {err['error']}", file=sys.stderr)
        return 1

    switch_state = str(os.environ.get(ENV_SWITCH, "1")).strip().lower()
    adapter_ctx = None
    if switch_state != "0":
        try:
            adapter_ctx = build_measured_adapter(db, loaded["executable"])
        except Exception as exc:
            adapter_ctx = {
                "name": ADAPTER_NAME, "version": ADAPTER_VERSION,
                "metrics": {}, "evidence": {}, "sources": {},
                "error": f"{type(exc).__name__}: {exc}"[:200],
            }

    res = rank_queue(loaded["executable"], findings=None, roi_mod="auto", env=os.environ, adapter=adapter_ctx)
    if adapter_ctx is not None:
        res["adapter"] = {
            "name": adapter_ctx.get("name"),
            "version": adapter_ctx.get("version"),
            "metrics_tickets": len(adapter_ctx.get("metrics") or {}),
            "sources": adapter_ctx.get("sources") or {},
            "error": adapter_ctx.get("error"),
        }
    res["source_db"] = loaded["db"]
    res["queue"] = {
        "pending_total": loaded["pending_total"],
        "executable": len(loaded["executable"]),
        "skipped_claimed": loaded["skipped_claimed"],
        "skipped_not_due": loaded["skipped_not_due"],
        "not_due_ids": loaded["not_due_ids"],
    }
    res["generated_at"] = datetime.now().astimezone().isoformat(timespec="seconds")
    res["read_only"] = True

    if args.json:
        print(json.dumps(res, ensure_ascii=False, indent=2))
    else:
        print(render_text(res, top=args.top))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
