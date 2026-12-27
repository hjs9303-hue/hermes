#!/usr/bin/env python3
"""stale_rules_check.py — 261227-471 90일 미사용 검사 규칙 리포트 (읽기 전용 · 삭제 0).

기존 규칙 목록과 발동 기록을 읽기만 해서, 90일 이상 hits/uses 0 인 규칙 후보를
~/.hermes/state/stale_rules_report.json 1개에 적는다. 규칙 삭제·비활성화는 하지 않는다(1-in 1-out 정리용).
새 데몬·타이머 0.

읽는 원본(모두 읽기 전용):
  ~/.hermes/state/gate_rollout_state.json  policy_gate 롤아웃 — rules[*].hits / introduced_at / last_ts
  ~/.hermes/state/qa_rules_registry.json   zr_modules/qa_ratchet_guards — rules[*].uses / last_used / created_at

롤백: STALE_RULES_CHECK_V1=0 → 아무것도 안 쓰고 skipped(rc 0).
시험용: --state-dir DIR · --now EPOCH · --days N · --json · --no-write · --quiet
"""
from __future__ import annotations

import json
import os
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

SCHEMA = "stale_rules_report_v1"
DEFAULT_DAYS = 90.0
KST = timezone(timedelta(hours=9))


def _on() -> bool:
    v = os.environ.get("STALE_RULES_CHECK_V1", "1")
    return str(v).strip().lower() not in ("0", "false", "off", "no", "")


def _iso(epoch: float) -> str:
    return datetime.fromtimestamp(epoch, KST).isoformat(timespec="seconds")


def _parse_ts(val) -> float | None:
    if val is None or val == "":
        return None
    if isinstance(val, (int, float)):
        return float(val)
    s = str(val).strip()
    try:
        if s.endswith("Z"):
            s = s[:-1] + "+00:00"
        dt = datetime.fromisoformat(s)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=KST)
        return dt.timestamp()
    except Exception:  # noqa: BLE001
        return None


def _load_json(path: Path):
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh), None
    except FileNotFoundError:
        return None, "없음"
    except Exception as ex:  # noqa: BLE001
        return None, "%s: %s" % (type(ex).__name__, ex)


def default_state_dir() -> Path:
    return Path.home() / ".hermes" / "state"


def collect(state_dir: Path, days: float = DEFAULT_DAYS, now: float | None = None) -> dict:
    now_t = float(now) if now is not None else time.time()
    rows: list[dict] = []
    sources: dict[str, dict] = {}

    # ① policy_gate 롤아웃 상태 — 규칙별 hits/cycles/introduced_at
    p1 = state_dir / "gate_rollout_state.json"
    d1, err1 = _load_json(p1)
    rules1 = d1.get("rules") if isinstance(d1, dict) and isinstance(d1.get("rules"), dict) else {}
    sources[p1.name] = {"path": str(p1), "ok": err1 is None, "error": err1, "rules": len(rules1)}
    for rid, meta in sorted(rules1.items()):
        if not isinstance(meta, dict):
            continue
        ref = _parse_ts(meta.get("introduced_at")) or _parse_ts(meta.get("last_ts"))
        age = (now_t - ref) / 86400.0 if ref is not None else None
        rows.append({
            "rule_id": rid, "source": p1.name,
            "hits": int(meta.get("hits") or 0),
            "kind": str(meta.get("mode") or ""), "desc": "",
            "ref_ts": meta.get("introduced_at") or meta.get("last_ts"),
            "last_ts": meta.get("last_ts"),
            "cycles": int(meta.get("cycles") or 0),
            "age_days": None if age is None else round(age, 1),
        })

    # ② qa_ratchet_guards 규칙 레지스트리 — 규칙별 uses/last_used
    p2 = state_dir / "qa_rules_registry.json"
    d2, err2 = _load_json(p2)
    rules2 = d2.get("rules") if isinstance(d2, dict) and isinstance(d2.get("rules"), dict) else {}
    sources[p2.name] = {"path": str(p2), "ok": err2 is None, "error": err2, "rules": len(rules2)}
    for rid, meta in sorted(rules2.items()):
        if not isinstance(meta, dict):
            continue
        ref = _parse_ts(meta.get("last_used")) or _parse_ts(meta.get("created_at"))
        age = (now_t - ref) / 86400.0 if ref is not None else None
        rows.append({
            "rule_id": rid, "source": p2.name,
            "hits": int(meta.get("uses") or 0),
            "kind": str(meta.get("kind") or ""), "desc": str(meta.get("desc") or ""),
            "ref_ts": meta.get("created_at"),
            "last_ts": meta.get("last_used"),
            "cycles": None,
            "age_days": None if age is None else round(age, 1),
        })

    candidates = [r for r in rows
                  if r["hits"] == 0 and (r["age_days"] is None or r["age_days"] >= float(days))]
    candidates.sort(key=lambda c: (c["age_days"] is None, -(c["age_days"] or 99999), c["rule_id"]))
    return {
        "schema": SCHEMA,
        "generated_at": _iso(now_t),
        "generated_epoch": int(now_t),
        "days": float(days),
        "read_only": True,
        "deleted": 0,
        "flag": "STALE_RULES_CHECK_V1",
        "sources": sources,
        "total_rules": len(rows),
        "hit_zero_rules": sum(1 for r in rows if r["hits"] == 0),
        "candidate_count": len(candidates),
        "candidates": candidates,
        "top": candidates[:10],
    }


def main(argv=None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    as_json = "--json" in args
    quiet = "--quiet" in args
    no_write = "--no-write" in args

    def opt(name: str, default=None):
        if name in args:
            i = args.index(name)
            if i + 1 < len(args):
                return args[i + 1]
        for a in args:
            if a.startswith(name + "="):
                return a.split("=", 1)[1]
        return default

    if not _on():
        if as_json:
            print(json.dumps({"status": "skipped", "bypassed": "STALE_RULES_CHECK_V1=0"}, ensure_ascii=False))
        elif not quiet:
            print("STALE_RULES status=skipped bypassed=STALE_RULES_CHECK_V1=0")
        return 0

    sd = opt("--state-dir")
    state_dir = Path(sd) if sd else default_state_dir()
    try:
        days = float(opt("--days", DEFAULT_DAYS))
    except (TypeError, ValueError):
        days = DEFAULT_DAYS
    now_s = opt("--now")
    now = float(now_s) if now_s not in (None, "") else None

    rep = collect(state_dir, days=days, now=now)
    out_path = state_dir / "stale_rules_report.json"
    rep["report_path"] = str(out_path)

    if not no_write:
        try:
            out_path.parent.mkdir(parents=True, exist_ok=True)
            tmp = out_path.with_name(out_path.name + ".tmp")
            tmp.write_text(json.dumps(rep, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
            os.replace(tmp, out_path)
        except Exception as ex:  # noqa: BLE001
            if not quiet:
                print("STALE_RULES error=write_failed %s: %s" % (type(ex).__name__, ex))
            return 2

    if as_json:
        print(json.dumps(rep, ensure_ascii=False, indent=1))
        return 0
    if not quiet and rep["candidate_count"] > 0:
        tops = ", ".join("%s(%s일)" % (c["rule_id"], c["age_days"]) for c in rep["top"][:5])
        print("STALE_RULES candidate=%d days=%s hit0=%d/%d top=%s"
              % (rep["candidate_count"], int(days), rep["hit_zero_rules"], rep["total_rules"], tops))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
