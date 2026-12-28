#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""roi_and_maintenance_audit.py — 복리 ROI · 정상 기준선 · 유지비 심사 (0원 · 읽기 전용)

기가팩토리 50선 흡수 3종(2026-12-28):
  #6  복리 투자수익률  -> top_value_parts      (실제 사용 횟수 + 검증 빈칸 여부)
  #23 정상 기준선      -> baseline_snapshot     (autonomy_7day_scorecard 실측 숫자)
  #49 유지비 없는 부품 심사 -> zero_use_candidates (미사용·미검증 후보 + 고사용 빈칸 부품)

입력(읽기만 함 · 절대 수정/삭제/쓰기 없음):
  <root>/state/library_catalog_v1.json
  <root>/state/parts_usage_scores.json
  <root>/state/autonomy_7day_scorecard.json
  <root>/state/map5_gaps_current.md

원칙:
  - 순수 Python stdlib, 네트워크 0, 파일 쓰기 0 (state/ 포함 어디에도 쓰지 않는다).
  - 파일이 없거나 깨져도 rc=0 으로 계속: 해당 섹션 available=false + warnings 기록.
  - 예시·추정 숫자 금지: 모든 숫자는 입력 파일에 실제로 적힌 값만 옮긴다. 비율은 원래
    숫자에서 정확히 나눈 값만(반올림 자리 명시).
  - 검증 통과 여부는 map5_gaps_current.md 에 개별 명시된 상위 빈칸 목록만 'known_gap'으로
    확정한다. 목록에 없는 파일을 '검증 통과'라고 추정하지 않는다(집계만 존재).

롤백: ROI_MAINT_AUDIT_V1=0 -> 아무것도 읽지 않고 비활성 JSON 출력 후 rc=0.

사용:
  python3 roi_and_maintenance_audit.py [--root ~/.hermes] [--top 10] [--top-zero 20] [--compact]
"""
from __future__ import annotations

import argparse
import datetime
import hashlib
import json
import os
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

VERSION = "1.0.0"
SCHEMA = "roi_maintenance_audit.v1"
ENV_FLAG = "ROI_MAINT_AUDIT_V1"
DEFAULT_ROOT = Path.home() / ".hermes"
DEFAULT_TOP = 10
DEFAULT_TOP_ZERO = 20

SHELF_LABEL_TO_KEY = {
    "01 조사지도": "01_research",
    "02 코드지도": "02_code",
    "03 반례지도": "03_counterexample",
    "04 의존지도": "04_dependency",
    "05 성과지도": "05_performance",
}
SHELF_KEYS = tuple(SHELF_LABEL_TO_KEY.values())


# --------------------------------------------------------------------------
# 공용 유틸
# --------------------------------------------------------------------------
def _now_iso() -> str:
    return datetime.datetime.now().astimezone().isoformat(timespec="seconds")


def _disabled() -> bool:
    return str(os.environ.get(ENV_FLAG, "")).strip() == "0"


def _sha256_bytes(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def _read_text(path: Path) -> Tuple[Optional[str], Dict[str, Any]]:
    meta: Dict[str, Any] = {"path": str(path), "exists": False, "bytes": 0, "sha256": None, "error": None}
    try:
        if not path.exists() or not path.is_file():
            meta["error"] = "missing"
            return None, meta
        raw = path.read_bytes()
        meta["exists"] = True
        meta["bytes"] = len(raw)
        meta["sha256"] = _sha256_bytes(raw)
        return raw.decode("utf-8", errors="replace"), meta
    except Exception as e:  # pragma: no cover - 방어
        meta["error"] = f"read_error: {e}"
        return None, meta


def _load_json(path: Path) -> Tuple[Optional[Any], Dict[str, Any]]:
    text, meta = _read_text(path)
    if text is None:
        return None, meta
    try:
        obj = json.loads(text)
        meta["json_ok"] = True
        return obj, meta
    except Exception as e:
        meta["json_ok"] = False
        meta["error"] = f"json_error: {e}"
        return None, meta


def _dig(obj: Any, *keys: Any, default: Any = None) -> Any:
    cur = obj
    for k in keys:
        try:
            if isinstance(cur, dict):
                if k not in cur:
                    return default
                cur = cur[k]
            elif isinstance(cur, list):
                cur = cur[int(k)]
            else:
                return default
        except Exception:
            return default
    return cur if cur is not None else default


def _num(x: Any) -> Optional[float]:
    if isinstance(x, bool):
        return None
    if isinstance(x, (int, float)):
        return float(x)
    return None


def _int(x: Any) -> Optional[int]:
    if isinstance(x, bool):
        return None
    if isinstance(x, int):
        return x
    if isinstance(x, float) and x.is_integer():
        return int(x)
    return None


def _pct(num: Optional[int], den: Optional[int], ndigits: int = 1) -> Optional[float]:
    if num is None or den is None or den == 0:
        return None
    return round(100.0 * num / den, ndigits)


# --------------------------------------------------------------------------
# 1) map5_gaps_current.md 파서
# --------------------------------------------------------------------------
_RE_SCAN = re.compile(r"스캔\s+(\d{4}-\d{2}-\d{2}\s+\d{2}:\d{2}:\d{2})\s*KST")
_RE_HEAD = re.compile(r"검증 완료\s*\*\*(\d+)\*\*\s*/\s*빈칸\s*\*\*(\d+)\*\*\s*\((\d+)\)")
_RE_BASE = re.compile(
    r"library_catalog_v1\.json`\s*\*\*(\d+)개\*\*.*?디스크 파이썬\s*(\d+)개(?:\(카탈로그 밖 신규\s*(\d+)\))?"
)
_RE_SCANNER = re.compile(r"스캐너\s*`([^`]+)`\s*v([0-9][0-9A-Za-z._-]*)")
_RE_ROLLBACK = re.compile(r"롤백\s*`([A-Z0-9_]+)=0`")
_RE_GAP_ROW = re.compile(
    r"^\|\s*(\d+)\s*\|\s*`([^`]+)`\s*\|\s*([^|]+?)\s*\|\s*([^|]+?)\s*\|\s*([0-9]+(?:\.[0-9]+)?)\s*\|\s*([^|]+?)\s*\|\s*$"
)


def parse_map5_md(text: Optional[str]) -> Dict[str, Any]:
    """map5_gaps_current.md 를 읽어 집계·상위 빈칸 목록을 뽑는다. 없는 값은 None(추정 금지)."""
    out: Dict[str, Any] = {
        "available": False,
        "snapshot_at": None,
        "total": None,
        "verified": None,
        "gap": None,
        "verified_pct": None,
        "catalog_baseline": None,
        "disk_python": None,
        "drift_outside_catalog": None,
        "scanner": None,
        "rollback_env": None,
        "shelf_rows": {},
        "top_gaps": [],
        "top_gaps_by_path": {},
        "rejected_receipts": {
            "scanned_runs": None,
            "adopted_runs": None,
            "corrupt_json": None,
            "old_sha_blocked": None,
            "same_name_blocked": None,
            "legacy_no_sha_smoke": None,
            "research_latest": None,
            "research_stale": None,
            "research_none": None,
        },
        "parse_warnings": [],
    }
    if text is None:
        out["parse_warnings"].append("map5_gaps_current.md 없음")
        return out
    out["available"] = True

    m = _RE_SCAN.search(text)
    if m:
        out["snapshot_at"] = m.group(1)
    m = _RE_HEAD.search(text)
    if m:
        out["verified"] = int(m.group(1))
        out["gap"] = int(m.group(2))
        out["total"] = int(m.group(3))
    m = _RE_BASE.search(text)
    if m:
        out["catalog_baseline"] = int(m.group(1))
        out["disk_python"] = int(m.group(2))
        if m.group(3) is not None:
            out["drift_outside_catalog"] = int(m.group(3))
    m = _RE_SCANNER.search(text)
    if m:
        out["scanner"] = {"path": m.group(1), "version": m.group(2)}
    m = _RE_ROLLBACK.search(text)
    if m:
        out["rollback_env"] = f"{m.group(1)}=0"

    # 0) 서가별 표
    for line in text.splitlines():
        s = line.strip()
        if not s.startswith("|"):
            continue
        cells = [c.strip() for c in s.strip("|").split("|")]
        if len(cells) < 4:
            continue
        label = cells[0]
        if label in SHELF_LABEL_TO_KEY:
            tot_s = re.sub(r"[^0-9]", "", cells[1])
            ver_s = re.sub(r"[^0-9]", "", cells[2])
            gap_s = re.sub(r"[^0-9]", "", cells[3])
            tot = int(tot_s) if tot_s else None
            ver = int(ver_s) if ver_s else None
            gap = int(gap_s) if gap_s else None
            reasons_raw = cells[4] if len(cells) > 4 else ""
            reasons: Dict[str, int] = {}
            for part in reasons_raw.split("·"):
                part = part.strip()
                mm = re.match(r"^(.*?)\s+(\d+)\s*$", part)
                if mm:
                    reasons[mm.group(1).strip()] = int(mm.group(2))
            out["shelf_rows"][SHELF_LABEL_TO_KEY[label]] = {
                "label": label,
                "total": tot,
                "verified": ver,
                "gap": gap,
                "verified_pct": _pct(ver, tot),
                "reason_counts": reasons,
            }
        elif label.startswith("**합계**") or label == "합계":
            if out["total"] is None:
                t_s = re.sub(r"[^0-9]", "", cells[1])
                v_s = re.sub(r"[^0-9]", "", cells[2])
                g_s = re.sub(r"[^0-9]", "", cells[3])
                out["total"] = int(t_s) if t_s else None
                out["verified"] = int(v_s) if v_s else None
                out["gap"] = int(g_s) if g_s else None

    # 2) 빈칸 우선순위 표 (## 2. ~ ## 3. 사이)
    sec_start = text.find("## 2.")
    sec_end = text.find("## 3.")
    section = text[sec_start:sec_end] if sec_start != -1 else text
    for line in section.splitlines():
        m = _RE_GAP_ROW.match(line.strip())
        if not m:
            continue
        rank = int(m.group(1))
        path = m.group(2).strip()
        row = {
            "rank": rank,
            "path": path,
            "shelf_label": m.group(3).strip(),
            "reason": m.group(4).strip(),
            "score": float(m.group(5)),
            "evidence": m.group(6).strip(),
        }
        out["top_gaps"].append(row)
        out["top_gaps_by_path"][path] = row

    # 3) 버린 오탐 영수증 숫자
    rr = out["rejected_receipts"]
    m = re.search(r"run\s*\*\*(\d+)건\*\*\s*[—-]\s*verify\.ok·rc=0\s*\*\*(\d+)건\*\*만 채택", text)
    if m:
        rr["scanned_runs"] = int(m.group(1))
        rr["adopted_runs"] = int(m.group(2))
    m = re.search(r"손상\s*JSON\s*(\d+)건", text)
    if m:
        rr["corrupt_json"] = int(m.group(1))
    m = re.search(r"옛 SHA 영수증 차단\s*(\d+)건", text)
    if m:
        rr["old_sha_blocked"] = int(m.group(1))
    m = re.search(r"동명 파일 혼동 차단\s*(\d+)건", text)
    if m:
        rr["same_name_blocked"] = int(m.group(1))
    m = re.search(r"SHA 없는 옛 회귀 스모크\s*(\d+)건 불인정", text)
    if m:
        rr["legacy_no_sha_smoke"] = int(m.group(1))
    m = re.search(r"조사지도 연결\(전체 파일 기준\):\s*최신\s*(\d+)건\s*·\s*오래됨\s*(\d+)건\s*·\s*없음\s*(\d+)건", text)
    if m:
        rr["research_latest"] = int(m.group(1))
        rr["research_stale"] = int(m.group(2))
        rr["research_none"] = int(m.group(3))

    if out["total"] is None:
        out["parse_warnings"].append("총계(검증 완료/빈칸/전체)를 문서에서 찾지 못함")
    if not out["top_gaps"]:
        out["parse_warnings"].append("상위 빈칸 표를 문서에서 찾지 못함")
    out["verified_pct"] = _pct(out["verified"], out["total"])
    return out


# --------------------------------------------------------------------------
# 2) 카탈로그·사용기록 인덱스
# --------------------------------------------------------------------------
def build_catalog_index(catalog: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    idx: Dict[str, Any] = {
        "available": False,
        "generated_at": None,
        "entries": {},
        "by_basename": {},
        "total": 0,
        "summary": {},
    }
    if not isinstance(catalog, dict) or not isinstance(catalog.get("entries"), dict):
        return idx
    entries = catalog["entries"]
    idx["available"] = True
    idx["generated_at"] = catalog.get("generated_at") or catalog.get("snapshot_at")
    idx["entries"] = entries
    by_base: Dict[str, List[str]] = defaultdict(list)
    for path in entries:
        by_base[os.path.basename(path)].append(path)
    idx["by_basename"] = dict(by_base)
    idx["total"] = len(entries)

    summary = catalog.get("summary") if isinstance(catalog.get("summary"), dict) else {}
    # 파일에 적힌 summary 우선. 없으면 entries 로 센 값(추정 아님·실제 셈).
    zone = summary.get("zone_counts") if isinstance(summary.get("zone_counts"), dict) else None
    shelf = summary.get("shelf_counts") if isinstance(summary.get("shelf_counts"), dict) else None
    role = summary.get("role_counts") if isinstance(summary.get("role_counts"), dict) else None
    status = summary.get("status_counts") if isinstance(summary.get("status_counts"), dict) else None
    if zone is None:
        zone = dict(Counter(e.get("domain", "unknown") for e in entries.values()))
    if shelf is None:
        shelf = dict(Counter(e.get("map_shelf", "unknown") for e in entries.values()))
    if role is None:
        role = dict(Counter(e.get("role", "unknown") for e in entries.values()))
    if status is None:
        status = dict(Counter(e.get("status", "unknown") for e in entries.values()))
    over300 = summary.get("over_300_lines")
    if not isinstance(over300, int):
        over300 = sum(1 for e in entries.values() if _int(e.get("lines")) is not None and e["lines"] > 300)
    idx["summary"] = {
        "total_files": summary.get("total_files") if isinstance(summary.get("total_files"), int) else len(entries),
        "classified": summary.get("classified") if isinstance(summary.get("classified"), int) else len(entries),
        "unknown_domain": summary.get("unknown_domain"),
        "zone_counts": zone,
        "shelf_counts": shelf,
        "role_counts": role,
        "status_counts": status,
        "over_300_lines": over300,
        "over_100kb": summary.get("over_100kb"),
    }
    return idx


def build_usage_index(usage: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    idx: Dict[str, Any] = {
        "available": False,
        "updated": None,
        "scores": {},
        "entries": 0,
        "total_uses": 0,
        "by_kind": {},
        "last_use": None,
    }
    if not isinstance(usage, dict) or not isinstance(usage.get("scores"), dict):
        return idx
    scores = usage["scores"]
    idx["available"] = True
    idx["updated"] = usage.get("updated")
    idx["scores"] = scores
    idx["entries"] = len(scores)
    total = 0
    by_kind: Dict[str, Dict[str, int]] = {}
    last_use = None
    for key, rec in scores.items():
        if not isinstance(rec, dict):
            continue
        uses = _int(rec.get("uses")) or 0
        total += uses
        kind = key.split(":", 1)[0] if ":" in key else "unknown"
        kd = by_kind.setdefault(kind, {"entries": 0, "uses": 0})
        kd["entries"] += 1
        kd["uses"] += uses
        last = rec.get("last")
        if isinstance(last, str) and (last_use is None or last > last_use):
            last_use = last
    idx["total_uses"] = total
    idx["by_kind"] = dict(sorted(by_kind.items()))
    idx["last_use"] = last_use
    return idx


def match_script_usage(usage_idx: Dict[str, Any], cat_idx: Dict[str, Any]) -> Dict[str, Any]:
    """parts_usage_scores 의 script:* 기록을 카탈로그의 유일한 동명 파일에만 결속한다.
    같은 이름이 여러 경로에 있으면(모호) 결속하지 않는다."""
    usage_by_path: Dict[str, Dict[str, Any]] = {}
    unmatched: List[Dict[str, Any]] = []
    ambiguous: List[Dict[str, Any]] = []
    if not usage_idx.get("available"):
        return {"by_path": {}, "unmatched": [], "ambiguous": []}
    by_base = cat_idx.get("by_basename") or {}
    for key, rec in usage_idx["scores"].items():
        if not key.startswith("script:"):
            continue
        name = key.split(":", 1)[1]
        cands = by_base.get(name, []) if cat_idx.get("available") else []
        if len(cands) == 1:
            usage_by_path[cands[0]] = {"part_key": key, **rec}
        elif len(cands) > 1:
            ambiguous.append({"part_key": key, "candidates": list(cands)})
        else:
            unmatched.append({"part_key": key, "uses": _int(rec.get("uses")) or 0})
    return {"by_path": usage_by_path, "unmatched": unmatched, "ambiguous": ambiguous}


def _verification_info(path: Optional[str], cat_entry: Optional[Dict[str, Any]], map5: Dict[str, Any]) -> Dict[str, Any]:
    info: Dict[str, Any] = {
        "state": "unknown",
        "known_gap": False,
        "gap_reason": None,
        "gap_rank": None,
        "gap_score": None,
        "shelf_verified": None,
        "note": "",
    }
    shelf = cat_entry.get("map_shelf") if isinstance(cat_entry, dict) else None
    if shelf and shelf in (map5.get("shelf_rows") or {}):
        sr = map5["shelf_rows"][shelf]
        info["shelf_verified"] = {
            "shelf": shelf,
            "verified": sr.get("verified"),
            "total": sr.get("total"),
            "verified_pct": sr.get("verified_pct"),
        }
    if not map5.get("available"):
        info["note"] = "map5_gaps_current.md 없음 — 개별 검증 상태 확인 불가"
        return info
    if path and path in (map5.get("top_gaps_by_path") or {}):
        row = map5["top_gaps_by_path"][path]
        info.update(
            {
                "state": "known_gap",
                "known_gap": True,
                "gap_reason": row.get("reason"),
                "gap_rank": row.get("rank"),
                "gap_score": row.get("score"),
                "note": "map5_gaps_current.md 상위 빈칸 목록에 개별 명시됨(검증 빈칸)",
            }
        )
    elif path:
        info["state"] = "not_named_in_top_gaps"
        info["note"] = (
            "map5_gaps_current.md 는 상위 빈칸만 개별 명시(전체 집계만 존재) — "
            "이 부품의 개별 검증 통과 여부는 문서로 확인 불가. '통과'로 추정하지 않음."
        )
    else:
        info["state"] = "not_in_catalog"
        info["note"] = "카탈로그(파이썬 670) 밖 부품 키 — map5 빈칸 목록 대상 아님"
    return info


# --------------------------------------------------------------------------
# 3) 산출 ① top_value_parts
# --------------------------------------------------------------------------
def build_top_value_parts(
    usage_idx: Dict[str, Any],
    cat_idx: Dict[str, Any],
    match_info: Dict[str, Any],
    map5: Dict[str, Any],
    top: int = DEFAULT_TOP,
) -> Dict[str, Any]:
    out: Dict[str, Any] = {
        "definition": (
            "parts_usage_scores.json 의 실제 사용 횟수(uses) 내림차순 상위 부품. "
            "동률이면 검증 빈칸(known_gap) 아닌 부품 → 티켓 수 많은 순 → part_key 이름 순."
        ),
        "available": bool(usage_idx.get("available")),
        "counts": {
            "usage_entries": usage_idx.get("entries", 0),
            "usage_total_uses": usage_idx.get("total_uses", 0),
            "script_keys": 0,
            "script_matched_to_catalog": 0,
            "script_unmatched_to_catalog": 0,
            "script_ambiguous": 0,
            "top_n": top,
            "shown": 0,
            "known_gap_in_shown": 0,
        },
        "notes": [
            "검증 통과 여부는 map5_gaps_current.md 에 개별 명시된 상위 빈칸만 known_gap 으로 확정한다.",
            "상위 빈칸 목록에 없는 부품은 개별 검증 여부를 확인할 수 없어 not_named_in_top_gaps 로 정직 표기한다(통과 추정 금지).",
            "script:* 키만 카탈로그의 유일한 동명 파일에 결속한다. 쉘 스크립트·skill/app/manual/part/core 키는 카탈로그 밖이라 catalog=null.",
        ],
        "parts": [],
    }
    if not usage_idx.get("available"):
        out["notes"].append("parts_usage_scores.json 없음/깨짐 — ROI 랭킹 계산 불가")
        return out

    usage_by_path = match_info.get("by_path") or {}
    script_keys = sum(1 for k in usage_idx["scores"] if k.startswith("script:"))
    out["counts"]["script_keys"] = script_keys
    out["counts"]["script_matched_to_catalog"] = len(usage_by_path)
    out["counts"]["script_unmatched_to_catalog"] = len(match_info.get("unmatched") or [])
    out["counts"]["script_ambiguous"] = len(match_info.get("ambiguous") or [])

    records: List[Dict[str, Any]] = []
    for key, rec in usage_idx["scores"].items():
        if not isinstance(rec, dict):
            continue
        kind, _, name = key.partition(":")
        uses = _int(rec.get("uses")) or 0
        tickets = rec.get("tickets") if isinstance(rec.get("tickets"), list) else []
        matched_path = None
        entry = None
        if key.startswith("script:"):
            cands = (cat_idx.get("by_basename") or {}).get(name, []) if cat_idx.get("available") else []
            if len(cands) == 1:
                matched_path = cands[0]
                entry = (cat_idx.get("entries") or {}).get(matched_path)
        catalog_obj = None
        if entry is not None:
            catalog_obj = {
                "rel_path": matched_path,
                "domain": entry.get("domain"),
                "map_shelf": entry.get("map_shelf"),
                "role": entry.get("role"),
                "status": entry.get("status"),
                "lines": entry.get("lines"),
                "size_kb": entry.get("size_kb"),
            }
        verification = _verification_info(matched_path, entry, map5)
        records.append(
            {
                "part_key": key,
                "kind": kind or "unknown",
                "name": name,
                "uses": uses,
                "ticket_count": len(tickets),
                "last": rec.get("last"),
                "catalog": catalog_obj,
                "verification": verification,
            }
        )

    records.sort(
        key=lambda r: (
            -r["uses"],
            1 if r["verification"].get("known_gap") else 0,
            -r["ticket_count"],
            r["part_key"],
        )
    )
    shown = []
    for i, r in enumerate(records[: max(0, top)], start=1):
        r2 = dict(r)
        r2["rank"] = i
        shown.append(r2)
    out["parts"] = shown
    out["counts"]["shown"] = len(shown)
    out["counts"]["known_gap_in_shown"] = sum(1 for r in shown if r["verification"].get("known_gap"))
    return out


# --------------------------------------------------------------------------
# 4) 산출 ② zero_use_candidates
# --------------------------------------------------------------------------
def build_zero_use_candidates(
    cat_idx: Dict[str, Any],
    usage_idx: Dict[str, Any],
    match_info: Dict[str, Any],
    map5: Dict[str, Any],
    top: int = DEFAULT_TOP_ZERO,
) -> Dict[str, Any]:
    out: Dict[str, Any] = {
        "definition": (
            "library_catalog_v1.json 부품 중 parts_usage_scores.json 에 사용기록이 0(키 없음)인 부품. "
            "그중 ① map5 상위 빈칸에 개별 명시된 known_gap(A) ② catalog status orphan/legacy(B) "
            "③ status live·300줄 이상 대형(C) 순으로 정직하게 후보 표시."
        ),
        "available": False,
        "execution_frequency_available": False,
        "execution_frequency_note": (
            "4개 입력 파일에는 부품별 실행 빈도·CPU/사용률 수치가 없다. "
            "따라서 '자주 실행되는데' 여부는 판정하지 않았고, parts_usage_scores 의 사용기록(uses)과 "
            "카탈로그 상태·줄수만 실측 근거로 표시한다."
        ),
        "caveats": [
            "parts_usage_scores.json 은 티켓 기반 부품 사용 기록이다. uses=0 이 실제 미실행을 뜻하지 않는다(타이머·import 실행은 기록 밖일 수 있음).",
            "catalog status=live 는 dependency_mesh 티켓/최근완료 또는 역import≥1 근거가 있다는 뜻 → zero-use 라도 '죽은 부품'으로 단정하지 않는다.",
            "known_gap 판정은 map5_gaps_current.md 상위 빈칸 목록에 개별 명시된 경우만 확정한다.",
            "줄수(lines)는 유지비 대리 지표(코드 면적)일 뿐 금액·시간 추정치가 아니다.",
        ],
        "summary": {
            "catalog_total": cat_idx.get("total", 0),
            "usage_matched_catalog": 0,
            "zero_use_total": 0,
            "zero_use_by_status": {},
            "zero_use_known_gap_total": 0,
            "zero_use_dead_status_total": 0,
            "zero_use_live_total": 0,
            "zero_use_live_monolith_total": 0,
            "tier_counts": {"A_zero_use_known_gap": 0, "B_zero_use_dead_status": 0, "C_zero_use_live_big": 0},
            "shown": 0,
            "high_use_known_gap_total": 0,
        },
        "candidates": [],
        "high_use_known_gap": [],
        "warnings": [],
    }
    if not cat_idx.get("available"):
        out["warnings"].append("library_catalog_v1.json 없음/깨짐 — 미사용 후보 계산 불가")
        return out
    if not usage_idx.get("available"):
        out["warnings"].append("parts_usage_scores.json 없음/깨짐 — 사용 0 여부를 판별할 수 없어 후보 계산 불가")
        return out
    out["available"] = True

    entries = cat_idx["entries"]
    usage_by_path = match_info.get("by_path") or {}
    out["summary"]["usage_matched_catalog"] = len(usage_by_path)

    zero_paths = [p for p in entries if p not in usage_by_path]
    status_counter = Counter((entries[p] or {}).get("status", "unknown") for p in zero_paths)
    out["summary"]["zero_use_total"] = len(zero_paths)
    out["summary"]["zero_use_by_status"] = dict(sorted(status_counter.items()))

    gap_map = map5.get("top_gaps_by_path") or {}
    tier_a: List[Dict[str, Any]] = []
    tier_b: List[Dict[str, Any]] = []
    tier_c: List[Dict[str, Any]] = []

    for p in zero_paths:
        e = entries[p] or {}
        status = e.get("status", "unknown")
        lines = _int(e.get("lines")) or 0
        role = e.get("role")
        in_gap = p in gap_map if map5.get("available") else False
        if in_gap:
            g = gap_map[p]
            tier = "A_zero_use_known_gap"
            row = {
                "rel_path": p,
                "tier": tier,
                "name": e.get("name") or os.path.basename(p),
                "uses": 0,
                "domain": e.get("domain"),
                "map_shelf": e.get("map_shelf"),
                "role": role,
                "status": status,
                "lines": lines,
                "size_kb": e.get("size_kb"),
                "known_gap": True,
                "gap_reason": g.get("reason"),
                "gap_rank": g.get("rank"),
                "gap_score": g.get("score"),
                "reason_tags": [
                    "zero_usage_record",
                    f"map5_known_gap:{g.get('reason')}",
                    f"catalog_status:{status}",
                    f"role:{role}",
                ],
                "verification": _verification_info(p, e, map5),
            }
            tier_a.append(row)
            continue
        if status in ("orphan", "legacy"):
            row = {
                "rel_path": p,
                "tier": "B_zero_use_dead_status",
                "name": e.get("name") or os.path.basename(p),
                "uses": 0,
                "domain": e.get("domain"),
                "map_shelf": e.get("map_shelf"),
                "role": role,
                "status": status,
                "lines": lines,
                "size_kb": e.get("size_kb"),
                "known_gap": False,
                "gap_reason": None,
                "gap_rank": None,
                "gap_score": None,
                "reason_tags": ["zero_usage_record", f"catalog_status:{status}", f"role:{role}"],
                "verification": _verification_info(p, e, map5),
            }
            tier_b.append(row)
            continue
        if status == "live" and lines >= 300:
            row = {
                "rel_path": p,
                "tier": "C_zero_use_live_big",
                "name": e.get("name") or os.path.basename(p),
                "uses": 0,
                "domain": e.get("domain"),
                "map_shelf": e.get("map_shelf"),
                "role": role,
                "status": status,
                "lines": lines,
                "size_kb": e.get("size_kb"),
                "known_gap": False,
                "gap_reason": None,
                "gap_rank": None,
                "gap_score": None,
                "reason_tags": [
                    "zero_usage_record",
                    f"catalog_status:{status}",
                    f"role:{role}",
                    "big_ge_300_lines",
                    "live_means_import_or_ticket_evidence_possible",
                ],
                "verification": _verification_info(p, e, map5),
            }
            tier_c.append(row)
            continue

    tier_a.sort(key=lambda r: (-(r.get("gap_score") or 0.0), -r["lines"], r["rel_path"]))
    tier_b.sort(key=lambda r: (-r["lines"], r["rel_path"]))
    tier_c.sort(key=lambda r: (-r["lines"], r["rel_path"]))

    out["summary"]["zero_use_known_gap_total"] = len(tier_a)
    out["summary"]["zero_use_dead_status_total"] = len(tier_b)
    out["summary"]["zero_use_live_total"] = status_counter.get("live", 0)
    out["summary"]["zero_use_live_monolith_total"] = sum(
        1 for p in zero_paths if (entries[p] or {}).get("status") == "live" and (entries[p] or {}).get("role") == "monolith"
    )
    out["summary"]["tier_counts"] = {
        "A_zero_use_known_gap": len(tier_a),
        "B_zero_use_dead_status": len(tier_b),
        "C_zero_use_live_big": len(tier_c),
    }
    merged = tier_a + tier_b + tier_c
    out["candidates"] = merged[: max(0, top)]
    out["summary"]["shown"] = len(out["candidates"])

    # 49번의 다른 얼굴: 사용은 많은데 map5 상위 빈칸(검증 0)으로 명시된 부품
    high: List[Dict[str, Any]] = []
    if map5.get("available"):
        for p, u in usage_by_path.items():
            if p not in gap_map:
                continue
            e = entries.get(p) or {}
            g = gap_map[p]
            high.append(
                {
                    "rel_path": p,
                    "part_key": u.get("part_key"),
                    "uses": _int(u.get("uses")) or 0,
                    "ticket_count": len(u.get("tickets") or []),
                    "last": u.get("last"),
                    "domain": e.get("domain"),
                    "map_shelf": e.get("map_shelf"),
                    "role": e.get("role"),
                    "status": e.get("status"),
                    "lines": e.get("lines"),
                    "gap_reason": g.get("reason"),
                    "gap_rank": g.get("rank"),
                    "gap_score": g.get("score"),
                    "verification": _verification_info(p, e, map5),
                }
            )
        high.sort(key=lambda r: (-r["uses"], r["rel_path"]))
    out["high_use_known_gap"] = high
    out["summary"]["high_use_known_gap_total"] = len(high)
    return out


# --------------------------------------------------------------------------
# 5) 산출 ③ baseline_snapshot
# --------------------------------------------------------------------------
def _criteria_items(sc: Dict[str, Any]) -> List[Dict[str, Any]]:
    pc = sc.get("pass_criteria") if isinstance(sc.get("pass_criteria"), dict) else {}
    crit = pc.get("criteria") if isinstance(pc.get("criteria"), list) else []
    items = []
    for c in crit:
        if not isinstance(c, dict):
            continue
        items.append(
            {
                "key": c.get("key"),
                "label": c.get("label"),
                "current": c.get("current"),
                "target": c.get("target"),
                "target_value": c.get("target_value"),
                "op": c.get("op"),
                "unit": c.get("unit"),
                "pass": c.get("pass"),
                "line": c.get("line"),
            }
        )
    return items


def build_baseline_snapshot(
    scorecard: Optional[Dict[str, Any]],
    cat_idx: Dict[str, Any],
    usage_idx: Dict[str, Any],
    map5: Dict[str, Any],
    sources: Dict[str, Any],
    warnings: List[str],
) -> Dict[str, Any]:
    snap: Dict[str, Any] = {
        "definition": "autonomy_7day_scorecard.json 현재 실측 숫자 + 카탈로그·사용기록·5지도 현재 실측 기준선(추정·예시 0).",
        "captured_at": _now_iso(),
        "sources": sources,
        "warnings": list(warnings),
        "scorecard": {"available": False},
        "catalog": {"available": bool(cat_idx.get("available"))},
        "usage": {"available": bool(usage_idx.get("available"))},
        "map5": {"available": bool(map5.get("available"))},
        "baseline_digest": {},
        "healthy_now": [],
        "watch_now": [],
    }

    # --- scorecard ---
    if isinstance(scorecard, dict):
        metrics = scorecard.get("metrics") if isinstance(scorecard.get("metrics"), dict) else {}
        cons = metrics.get("consistency") if isinstance(metrics.get("consistency"), dict) else {}
        comp = metrics.get("compounding") if isinstance(metrics.get("compounding"), dict) else {}
        am = metrics.get("autonomy_maintenance") if isinstance(metrics.get("autonomy_maintenance"), dict) else {}
        st = metrics.get("stage_times") if isinstance(metrics.get("stage_times"), dict) else {}
        pc = scorecard.get("pass_criteria") if isinstance(scorecard.get("pass_criteria"), dict) else {}
        items = _criteria_items(scorecard)

        measured: Dict[str, Any] = {
            "consistency": {
                "runs": cons.get("runs"),
                "strict_pass": cons.get("strict_pass"),
                "strict_pass_pct": cons.get("strict_pass_pct"),
                "verify_ok": cons.get("verify_ok"),
                "skipped": cons.get("skipped"),
                "failed": cons.get("failed"),
                "tickets_24h": cons.get("tickets_24h"),
                "reclaim_extra_24h": cons.get("reclaim_extra_24h"),
                "reclaim_tickets_24h": cons.get("reclaim_tickets_24h"),
                "bounce_24h": cons.get("bounce_24h"),
                "reclaim_bounce_24h": cons.get("reclaim_bounce_24h"),
                "ownership_move_24h": cons.get("ownership_move_24h"),
                "reclaim_extra_real_24h": cons.get("reclaim_extra_real_24h"),
                "reclaim_bounce_real_24h": cons.get("reclaim_bounce_real_24h"),
                "outcomes": cons.get("outcomes") if isinstance(cons.get("outcomes"), dict) else {},
                "fail_reasons": cons.get("fail_reasons") if isinstance(cons.get("fail_reasons"), list) else [],
                "top_reclaim": cons.get("top_reclaim") if isinstance(cons.get("top_reclaim"), list) else [],
            },
            "compounding": {
                "done_24h": comp.get("done_24h"),
                "parts_usage_available": comp.get("parts_usage_available"),
                "lessons_available": comp.get("lessons_available"),
                "parts_usage_24h": comp.get("parts_usage_24h"),
                "parts_usage_total": comp.get("parts_usage_total"),
                "parts_usage_ok_24h": comp.get("parts_usage_ok_24h"),
                "parts_usage_verified_24h": comp.get("parts_usage_verified_24h"),
                "lessons_registered": comp.get("lessons_registered"),
                "lessons_success": comp.get("lessons_success"),
                "lessons_failure": comp.get("lessons_failure"),
                "lessons_better_way": comp.get("lessons_better_way"),
                "candidates_registered": comp.get("candidates_registered"),
                "parts_usage_ok_pct_24h": _pct(_int(comp.get("parts_usage_ok_24h")), _int(comp.get("parts_usage_24h"))),
                "parts_usage_verified_pct_24h": _pct(
                    _int(comp.get("parts_usage_verified_24h")), _int(comp.get("parts_usage_24h"))
                ),
                "lessons_success_pct": _pct(_int(comp.get("lessons_success")), _int(comp.get("lessons_registered"))),
            },
            "autonomy_maintenance": {
                "load1": am.get("load1"),
                "load5": am.get("load5"),
                "load15": am.get("load15"),
                "day_n": am.get("day_n"),
                "days_total": am.get("days_total"),
                "days_left": am.get("days_left"),
                "window_complete": am.get("window_complete"),
                "ops_overall": _dig(am, "ops_state", "overall"),
                "ops_alerts_total": _dig(am, "ops_state", "alerts_total"),
                "ops_warn": _dig(am, "ops_state", "warn"),
                "ops_critical": _dig(am, "ops_state", "critical"),
                "ops_alert_keys": _dig(am, "ops_state", "alert_keys"),
                "hidden_daemons_count": _dig(am, "hidden_daemons", "count"),
                "hidden_other_orphans": _dig(am, "hidden_daemons", "other_orphans"),
                "board_lock_available": _dig(am, "board_lock", "available"),
                "board_lock_events_24h": _dig(am, "board_lock", "events_24h"),
                "board_lock_busy_24h": _dig(am, "board_lock", "busy_24h"),
                "board_lock_waited_24h": _dig(am, "board_lock", "waited_24h"),
                "board_lock_stale_takeover_24h": _dig(am, "board_lock", "stale_takeover_24h"),
                "board_lock_wait_ms_median": _dig(am, "board_lock", "wait_ms", "median"),
                "board_lock_wait_ms_p95": _dig(am, "board_lock", "wait_ms", "p95"),
                "board_lock_wait_ms_max": _dig(am, "board_lock", "wait_ms_max"),
                "board_lock_exists": _dig(am, "board_lock", "lock_exists"),
                "board_lock_holder_pid_alive": _dig(am, "board_lock", "holder_pid_alive"),
            },
            "stage_times": {
                "e2e_available": st.get("e2e_available"),
                "e2e_records_24h": st.get("e2e_records_24h"),
                "e2e_total_ms_median": _dig(st, "e2e_total_ms", "median"),
                "e2e_total_ms_p95": _dig(st, "e2e_total_ms", "p95"),
                "stage_medians_ms": {
                    k: _dig(st, "e2e_stages_ms", k, "median")
                    for k in ("intake", "prep", "exec", "verify", "close")
                },
                "queue_lead_time_s_median": _dig(st, "queue_lead_time_s", "median"),
                "queue_lead_time_s_p95": _dig(st, "queue_lead_time_s", "p95"),
            },
        }
        snap["scorecard"] = {
            "available": True,
            "schema": scorecard.get("schema"),
            "name": scorecard.get("name"),
            "enabled": scorecard.get("enabled"),
            "verdict": scorecard.get("verdict"),
            "measurable_sections": scorecard.get("measurable_sections"),
            "generated_at": scorecard.get("generated_at"),
            "window": scorecard.get("window"),
            "one_line": scorecard.get("one_line"),
            "pass_criteria": {
                "total": pc.get("total"),
                "pass_count": pc.get("pass_count"),
                "unmeasured": pc.get("unmeasured"),
                "all_pass": pc.get("all_pass"),
                "summary": pc.get("summary"),
                "items": items,
            },
            "measured": measured,
            "daily_history": scorecard.get("daily_history") if isinstance(scorecard.get("daily_history"), list) else [],
        }

        # 양호 지표(합격 기준 통과 = 객관적 '양호')
        for it in items:
            target = {
                "key": it["key"],
                "label": it["label"],
                "current": it["current"],
                "target": it["target"],
                "unit": it["unit"],
                "source": "scorecard.pass_criteria",
                "line": it["line"],
            }
            if it.get("pass") is True:
                snap["healthy_now"].append(target)
            elif it.get("pass") is False:
                snap["watch_now"].append(target)

        # 0건/완료로 명확히 양호한 실측(합격 기준과 별개 보조 지표)
        zero_checks = [
            ("hidden_daemons", "숨은 고아 프로세스", measured["autonomy_maintenance"]["hidden_daemons_count"], "metrics.autonomy_maintenance.hidden_daemons.count"),
            ("ops_critical", "ops 치명 경고", measured["autonomy_maintenance"]["ops_critical"], "metrics.autonomy_maintenance.ops_state.critical"),
            ("stale_lock_takeover", "board.lock 강제탈취", measured["autonomy_maintenance"]["board_lock_stale_takeover_24h"], "metrics.autonomy_maintenance.board_lock.stale_takeover_24h"),
            ("skipped_runs", "건너뛴 실행", measured["consistency"]["skipped"], "metrics.consistency.skipped"),
            ("catalog_unknown_domain", "카탈로그 미분류", cat_idx.get("summary", {}).get("unknown_domain") if cat_idx.get("available") else None, "library_catalog_v1.summary.unknown_domain"),
        ]
        for key, label, val, src in zero_checks:
            if val is None:
                continue
            if val == 0:
                snap["healthy_now"].append(
                    {"key": key, "label": label, "current": val, "target": "0", "unit": "건", "source": src}
                )
            else:
                snap["watch_now"].append(
                    {"key": key, "label": label, "current": val, "target": "0", "unit": "건", "source": src}
                )
        if snap["scorecard"].get("verdict") == "ok":
            snap["healthy_now"].append(
                {
                    "key": "scorecard_verdict",
                    "label": "성적표 판정",
                    "current": "ok",
                    "target": "ok",
                    "source": "scorecard.verdict",
                }
            )

    # --- catalog ---
    if cat_idx.get("available"):
        sm = cat_idx["summary"]
        snap["catalog"] = {
            "available": True,
            "generated_at": cat_idx.get("generated_at"),
            "total_files": sm.get("total_files"),
            "classified": sm.get("classified"),
            "unknown_domain": sm.get("unknown_domain"),
            "zone_counts": sm.get("zone_counts"),
            "shelf_counts": sm.get("shelf_counts"),
            "role_counts": sm.get("role_counts"),
            "status_counts": sm.get("status_counts"),
            "over_300_lines": sm.get("over_300_lines"),
            "over_100kb": sm.get("over_100kb"),
        }
        if sm.get("unknown_domain") == 0 and sm.get("classified") == sm.get("total_files"):
            snap["healthy_now"].append(
                {
                    "key": "catalog_classified",
                    "label": "카탈로그 분류 완료",
                    "current": f"{sm.get('classified')}/{sm.get('total_files')}",
                    "target": "전량",
                    "source": "library_catalog_v1.summary",
                }
            )

    # --- usage ---
    if usage_idx.get("available"):
        snap["usage"] = {
            "available": True,
            "updated": usage_idx.get("updated"),
            "entries": usage_idx.get("entries"),
            "total_uses": usage_idx.get("total_uses"),
            "by_kind": usage_idx.get("by_kind"),
            "last_use": usage_idx.get("last_use"),
        }

    # --- map5 ---
    if map5.get("available"):
        snap["map5"] = {
            "available": True,
            "snapshot_at": map5.get("snapshot_at"),
            "total": map5.get("total"),
            "verified": map5.get("verified"),
            "gap": map5.get("gap"),
            "verified_pct": map5.get("verified_pct"),
            "catalog_baseline": map5.get("catalog_baseline"),
            "disk_python": map5.get("disk_python"),
            "drift_outside_catalog": map5.get("drift_outside_catalog"),
            "scanner": map5.get("scanner"),
            "rollback_env": map5.get("rollback_env"),
            "shelf_rows": map5.get("shelf_rows"),
            "top_gaps_count": len(map5.get("top_gaps") or []),
            "rejected_receipts": map5.get("rejected_receipts"),
        }
        snap["watch_now"].append(
            {
                "label": "5지도 검증 완료율",
                "current": f"{map5.get('verified')}/{map5.get('total')}",
                "target": "빈칸 0",
                "unit": "%",
                "source": "map5_gaps_current.md",
                "pct": map5.get("verified_pct"),
            }
        )
        snap["watch_now"][-1]["key"] = "map5_verified_pct"

    # --- 한눈 다이제스트 (모두 원문 실측값) ---
    if snap["scorecard"].get("available"):
        m = snap["scorecard"]["measured"]
        sc_items = {it["key"]: it for it in items}
        snap["baseline_digest"] = {
            "scorecard_generated_at": snap["scorecard"].get("generated_at"),
            "strict_pass_pct": m["consistency"]["strict_pass_pct"],
            "strict_pass": m["consistency"]["strict_pass"],
            "runs": m["consistency"]["runs"],
            "ops_alerts": sc_items.get("ops_alerts", {}).get("current"),
            "ops_warn": m["autonomy_maintenance"]["ops_warn"],
            "orphans": sc_items.get("orphans", {}).get("current"),
            "load1": m["autonomy_maintenance"]["load1"],
            "lock_max_s": sc_items.get("lock_max_s", {}).get("current"),
            "done_24h": m["compounding"]["done_24h"],
            "parts_usage_24h": m["compounding"]["parts_usage_24h"],
            "parts_usage_ok_24h": m["compounding"]["parts_usage_ok_24h"],
            "parts_usage_verified_24h": m["compounding"]["parts_usage_verified_24h"],
            "lessons_registered": m["compounding"]["lessons_registered"],
            "lessons_success": m["compounding"]["lessons_success"],
            "pass_count": snap["scorecard"]["pass_criteria"].get("pass_count"),
            "pass_total": snap["scorecard"]["pass_criteria"].get("total"),
            "map5_verified": map5.get("verified"),
            "map5_gap": map5.get("gap"),
            "map5_total": map5.get("total"),
            "catalog_total": cat_idx.get("total") if cat_idx.get("available") else None,
            "usage_entries": usage_idx.get("entries") if usage_idx.get("available") else None,
            "usage_total_uses": usage_idx.get("total_uses") if usage_idx.get("available") else None,
        }
    return snap


# --------------------------------------------------------------------------
# 6) 전체 조립
# --------------------------------------------------------------------------
def run_audit(
    root: Path,
    top: int = DEFAULT_TOP,
    top_zero: int = DEFAULT_TOP_ZERO,
    overrides: Optional[Dict[str, Path]] = None,
) -> Dict[str, Any]:
    overrides = overrides or {}
    state = root / "state"
    paths = {
        "library_catalog_v1.json": overrides.get("catalog") or (state / "library_catalog_v1.json"),
        "parts_usage_scores.json": overrides.get("usage") or (state / "parts_usage_scores.json"),
        "autonomy_7day_scorecard.json": overrides.get("scorecard") or (state / "autonomy_7day_scorecard.json"),
        "map5_gaps_current.md": overrides.get("map5") or (state / "map5_gaps_current.md"),
    }
    warnings: List[str] = []
    sources: Dict[str, Any] = {}

    catalog_obj, catalog_meta = _load_json(paths["library_catalog_v1.json"])
    usage_obj, usage_meta = _load_json(paths["parts_usage_scores.json"])
    score_obj, score_meta = _load_json(paths["autonomy_7day_scorecard.json"])
    map5_text, map5_meta = _read_text(paths["map5_gaps_current.md"])

    for name, meta in (
        ("library_catalog_v1.json", catalog_meta),
        ("parts_usage_scores.json", usage_meta),
        ("autonomy_7day_scorecard.json", score_meta),
        ("map5_gaps_current.md", map5_meta),
    ):
        sources[name] = {
            "path": meta.get("path"),
            "exists": bool(meta.get("exists")),
            "bytes": meta.get("bytes"),
            "sha256": meta.get("sha256"),
            "error": meta.get("error"),
        }
        if meta.get("error"):
            warnings.append(f"{name}: {meta.get('error')}")

    if catalog_obj is not None and not isinstance(catalog_obj, dict):
        warnings.append("library_catalog_v1.json: 최상위가 객체가 아님")
        catalog_obj = None
    if usage_obj is not None and not isinstance(usage_obj, dict):
        warnings.append("parts_usage_scores.json: 최상위가 객체가 아님")
        usage_obj = None
    if score_obj is not None and not isinstance(score_obj, dict):
        warnings.append("autonomy_7day_scorecard.json: 최상위가 객체가 아님")
        score_obj = None

    if catalog_obj is None and catalog_meta.get("exists"):
        warnings.append("library_catalog_v1.json: 읽지 못해 카탈로그 섹션 비움")
    if usage_obj is None and usage_meta.get("exists"):
        warnings.append("parts_usage_scores.json: 읽지 못해 사용기록 섹션 비움")
    if score_obj is None and score_meta.get("exists"):
        warnings.append("autonomy_7day_scorecard.json: 읽지 못해 기준선 성적표 비움")

    cat_idx = build_catalog_index(catalog_obj)
    usage_idx = build_usage_index(usage_obj)
    match_info = match_script_usage(usage_idx, cat_idx)
    map5 = parse_map5_md(map5_text)
    if map5_text is not None:
        for w in map5.get("parse_warnings") or []:
            warnings.append(f"map5_gaps_current.md: {w}")

    sources["library_catalog_v1.json"]["generated_at"] = cat_idx.get("generated_at")
    sources["parts_usage_scores.json"]["updated"] = usage_idx.get("updated")
    sources["autonomy_7day_scorecard.json"]["generated_at"] = (score_obj or {}).get("generated_at") if isinstance(score_obj, dict) else None
    sources["map5_gaps_current.md"]["snapshot_at"] = map5.get("snapshot_at")

    top_value_parts = build_top_value_parts(usage_idx, cat_idx, match_info, map5, top=top)
    zero_use_candidates = build_zero_use_candidates(cat_idx, usage_idx, match_info, map5, top=top_zero)
    baseline_snapshot = build_baseline_snapshot(score_obj, cat_idx, usage_idx, map5, sources, warnings)

    return {
        "ok": True,
        "schema": SCHEMA,
        "tool": "roi_and_maintenance_audit.py",
        "version": VERSION,
        "rollback_env": f"{ENV_FLAG}=0",
        "read_only": True,
        "generated_at": _now_iso(),
        "root": str(root),
        "warnings": warnings,
        "top_value_parts": top_value_parts,
        "zero_use_candidates": zero_use_candidates,
        "baseline_snapshot": baseline_snapshot,
    }


def _build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description="복리 ROI · 정상 기준선 · 유지비 심사 (읽기 전용)")
    ap.add_argument("--root", type=Path, default=DEFAULT_ROOT, help="hermes 루트 (기본 ~/.hermes)")
    ap.add_argument("--top", type=int, default=DEFAULT_TOP, help="top_value_parts 상위 N (기본 10)")
    ap.add_argument("--top-zero", type=int, default=DEFAULT_TOP_ZERO, help="zero_use_candidates 표시 N (기본 20)")
    ap.add_argument("--catalog", type=Path, default=None, help="library_catalog_v1.json 경로 재지정")
    ap.add_argument("--usage", type=Path, default=None, help="parts_usage_scores.json 경로 재지정")
    ap.add_argument("--scorecard", type=Path, default=None, help="autonomy_7day_scorecard.json 경로 재지정")
    ap.add_argument("--map5", type=Path, default=None, help="map5_gaps_current.md 경로 재지정")
    ap.add_argument("--compact", action="store_true", help="한 줄 JSON 출력")
    return ap


def main(argv: Optional[List[str]] = None) -> int:
    if _disabled():
        print(
            json.dumps(
                {
                    "ok": True,
                    "disabled": True,
                    "env": f"{ENV_FLAG}=0",
                    "rollback_applied": True,
                    "rc": 0,
                    "note": "ROI_MAINT_AUDIT_V1=0 — 아무 파일도 읽지 않고 비활성 종료",
                },
                ensure_ascii=False,
            )
        )
        return 0
    args = _build_parser().parse_args(argv)
    try:
        result = run_audit(
            root=args.root,
            top=max(0, args.top),
            top_zero=max(0, args.top_zero),
            overrides={
                "catalog": args.catalog,
                "usage": args.usage,
                "scorecard": args.scorecard,
                "map5": args.map5,
            },
        )
    except Exception as e:  # pragma: no cover - 최후 방어
        print(json.dumps({"ok": False, "error": f"audit_failed: {e}"}, ensure_ascii=False))
        return 1
    if args.compact:
        print(json.dumps(result, ensure_ascii=False, separators=(",", ":")))
    else:
        print(json.dumps(result, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
