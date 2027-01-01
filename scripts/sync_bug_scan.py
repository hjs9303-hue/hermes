#!/usr/bin/env python3
"""Unified 0-token sync & integrity scanner (shared standard: skills/sync-bug-scan/SKILL.md).
Usage:
  python3 ~/.hermes/scripts/sync_bug_scan.py
  python3 ~/.hermes/scripts/sync_bug_scan.py --json
"""
import collections
import hashlib
import json
import os
import pathlib
import sys
import time
from datetime import datetime


def _resolve_hermes_home() -> pathlib.Path:
    env_h = os.environ.get("HERMES_HOME")
    if env_h and pathlib.Path(env_h).exists():
        return pathlib.Path(env_h)
    home = pathlib.Path.home()
    if (home / ".hermes/state").exists():
        return home / ".hermes"
    fb = pathlib.Path("/home/fred9303/.hermes")
    return fb if fb.exists() else home / ".hermes"


H = _resolve_hermes_home()
NAS_ROOT = pathlib.Path("/mnt/nas_10tb/hermes/04_에이전트_협업")


def _parse_iso_age_h(ts_str: str, now: float) -> float | None:
    if not ts_str:
        return None
    try:
        dt = datetime.fromisoformat(ts_str)
        return (now - dt.timestamp()) / 3600.0
    except Exception:
        return None


def _check_core_contract(hits: dict) -> None:
    core_p = H / "CORE.md"
    pc_p = H / "state/paths_contract.json"
    if core_p.exists() and pc_p.exists():
        actual_sha = hashlib.sha256(core_p.read_bytes()).hexdigest()
        try:
            pc = json.loads(pc_p.read_text(encoding="utf-8", errors="ignore"))
            full_sha = pc.get("integrity", {}).get("core_md_sha256", "")
            short_sha = pc.get("core_md_sha256", "")
            if full_sha and full_sha != actual_sha:
                hits["core_contract_sha_drift"].append(f"integrity.core_md_sha256:{full_sha[:12]}!={actual_sha[:12]}")
            if short_sha and not actual_sha.startswith(short_sha):
                hits["core_contract_sha_drift"].append(f"core_md_sha256:{short_sha}!={actual_sha[:12]}")
        except Exception as e:
            hits["core_contract_sha_drift"].append(f"parse_err:{str(e)[:40]}")


def _check_4tb_backup(hits: dict, now: float) -> None:
    """Check CORE-049 4TB backup modules (core, immich, shared) status & recency."""
    mod_p = H / "state/backup_modules_status.json"
    if mod_p.exists():
        try:
            data = json.loads(mod_p.read_text(encoding="utf-8", errors="ignore"))
            mods = data.get("modules") if isinstance(data, dict) else {}
            if not isinstance(mods, dict):
                mods = {}
            max_age_h = {"core": 36.0, "shared": 36.0, "immich": 192.0}
            for bname, limit_h in max_age_h.items():
                rec = mods.get(bname)
                if not isinstance(rec, dict):
                    hits["backup_4tb_timeout_or_missing"].append(f"{bname}:module_missing")
                    continue
                if rec.get("status") != "ok" or int(rec.get("last_rc", 1)) != 0:
                    hits["backup_4tb_timeout_or_missing"].append(
                        f"{bname}:status={rec.get('status')},rc={rec.get('last_rc')}"
                    )
                    continue
                age_h = _parse_iso_age_h(rec.get("last_success_at") or rec.get("last_run_at") or "", now)
                if age_h is not None and age_h > limit_h:
                    hits["backup_4tb_timeout_or_missing"].append(f"{bname}:stale_{age_h:.1f}h")
            return
        except Exception as e:
            hits["backup_4tb_timeout_or_missing"].append(f"modules_parse_err:{str(e)[:40]}")
            return

    log_dir = H / "logs"
    for bname in ("core", "immich", "shared"):
        matched = (
            list(log_dir.glob(f"*{bname}*backup*.log")) + list(log_dir.glob(f"restic_backup_{bname}.log"))
            if log_dir.exists()
            else []
        )
        if not matched:
            hits["backup_4tb_timeout_or_missing"].append(f"{bname}:log_missing")
            continue
        for lp in matched[:2]:
            try:
                tail = lp.read_text(encoding="utf-8", errors="ignore")[-2000:]
                if any(w in tail.upper() for w in ("TIMEOUT", "ABORT", "SKIP", "FAILED")):
                    hits["backup_4tb_timeout_or_missing"].append(f"{bname}:{lp.name}")
            except OSError:
                pass


def _check_gemini_box(hits: dict) -> None:
    for box in (H / "제미나이함", NAS_ROOT / "제미나이함"):
        if box.exists() and box.is_dir():
            for p in sorted(box.glob("*.md")):
                try:
                    if p.stat().st_size <= 3:
                        hits["gemini_box_empty_doc"].append(f"{box.name}/{p.name}:{p.stat().st_size}B")
                except OSError:
                    pass


def _check_goodnotes_study(hits: dict, now: float) -> None:
    """Check GoodNotes PDF <-> study app summary counts and study data divergence."""
    summary_p = H / "services/runtime/dashboard/static/study_modules/data/study_goodnotes_summary.json"
    if not summary_p.exists():
        hits["goodnotes_study_unsynced"].append("goodnotes_summary_missing")
    else:
        try:
            d = json.loads(summary_p.read_text(encoding="utf-8", errors="ignore"))
            st = d.get("stats") if isinstance(d, dict) else {}
            total = int(st.get("total_remote_pdfs", 0))
            extracted = int(st.get("extracted_count", 0))
            blocked = int(st.get("blocked_count", 0))
            nonmatch = int(st.get("nonmatch_count", 0))
            expected = max(0, total - blocked - nonmatch)
            if total == 0 or extracted < expected:
                hits["goodnotes_study_unsynced"].append(f"goodnotes:extracted={extracted}/{expected}")
            age_h = (now - summary_p.stat().st_mtime) / 3600.0
            if age_h > 72.0:
                hits["goodnotes_study_unsynced"].append(f"goodnotes:stale_{age_h:.1f}h")
        except Exception as e:
            hits["goodnotes_study_unsynced"].append(f"goodnotes_parse:{type(e).__name__}")

    div_p = H / "state/study_data_divergence.json"
    if div_p.exists():
        try:
            dv = json.loads(div_p.read_text(encoding="utf-8", errors="ignore"))
            diverged = dv.get("diverged") or []
            if diverged:
                names = ",".join(str(x.get("file", "?")) for x in diverged[:3] if isinstance(x, dict))
                hits["goodnotes_study_unsynced"].append(f"study_diverged:{len(diverged)}({names})")
        except Exception:
            pass


def _check_invest_collector_sync(hits: dict, now: float) -> None:
    """Track collector (cafe/youtube/news) <-> invest app sync gaps."""
    fresh_p = H / "logs/collector_freshness.json"
    if fresh_p.exists():
        try:
            cf = json.loads(fresh_p.read_text(encoding="utf-8", errors="ignore"))
            for chk in cf.get("checks") or []:
                if not isinstance(chk, dict):
                    continue
                k = str(chk.get("key", ""))
                if chk.get("ok") is False and any(t in k for t in ("invest", "news", "rss", "youtube", "cafe", "idea")):
                    hits["invest_collector_sync_gap"].append(f"collector:{k}")
        except Exception as e:
            hits["invest_collector_sync_gap"].append(f"freshness_parse:{type(e).__name__}")

    for name in ("invest_brief3.json", "invest_entry_board.json"):
        p = H / "state" / name
        if not p.exists():
            hits["invest_collector_sync_gap"].append(f"missing:{name}")
            continue
        try:
            age_h = (now - p.stat().st_mtime) / 3600.0
            if age_h > 24.0:
                hits["invest_collector_sync_gap"].append(f"stale:{name}:{age_h:.1f}h")
        except OSError:
            pass


def run_scan() -> dict:
    t0 = time.monotonic()
    hits = collections.defaultdict(list)
    now = time.time()

    _check_core_contract(hits)
    _check_4tb_backup(hits, now)
    _check_gemini_box(hits)
    _check_goodnotes_study(hits, now)
    _check_invest_collector_sync(hits, now)

    keys = (
        "core_contract_sha_drift",
        "backup_4tb_timeout_or_missing",
        "gemini_box_empty_doc",
        "goodnotes_study_unsynced",
        "invest_collector_sync_gap",
    )
    elapsed_ms = int((time.monotonic() - t0) * 1000)
    return {
        # 261231-786 체크2: 적발 있으면 ok=False (롤백 BUG_SCAN_HONEST_V1=0)
        "ok": os.getenv("BUG_SCAN_HONEST_V1", "1") == "0" or sum(len(hits[k]) for k in keys) == 0,
        "elapsed_ms": elapsed_ms,
        "counts": {k: len(hits[k]) for k in keys},
        "samples": {k: hits[k][:10] for k in keys},
    }


def main() -> int:
    as_json = "--json" in sys.argv[1:]
    res = run_scan()
    if as_json:
        print(json.dumps(res, ensure_ascii=False))
    else:
        print(f"SYNC_BUG_SCAN ok={res['ok']} elapsed={res['elapsed_ms']}ms")
        for k, v in res["counts"].items():
            print(f"  [{k}] {v}")
    return 0 if res["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
