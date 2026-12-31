#!/usr/bin/env python3
"""Neon Hub Brief v1 — 4 Neon gems unified, read-only, 0-token snapshot (N100).

Combines (strictly read-only):
  1. scripts/neon_causal_axis/causal_report.py --format json   (time + causal axes)
  2. scripts/neon_ops5/*.py                                    (module presence + syntax/flag health)
  3. ~/tools/space_tidy_stage/**/space_axis_tidy.py --verify-map --json (clarity + extra_top_entries)
  4. ~/tools/yuju_cinema_stage (venv + deps + selftest receipt) + /dev/dri/renderD128 VAAPI status

Writes ONE compact JSON to ~/.hermes/state/neon_3axis_brief.json (atomic replace, secret-masked).
Rollback: NEON_HUB_BRIEF_V1=0 (or ENV=0) -> instant skip, zero disk writes, rc=0.
delete=0; never touches 0o444 core files, crontab (read-only `crontab -l`), queue.db, or media folders.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

SCHEMA_VERSION = "neon.hub_brief.v1"
ENV_FLAG = "NEON_HUB_BRIEF_V1"
KST = timezone(timedelta(hours=9))

HOME = Path.home()
HERMES = HOME / ".hermes"
SCRIPTS = HERMES / "scripts"
STATE_OUT = HERMES / "state" / "neon_3axis_brief.json"
CAUSAL_REPORT = SCRIPTS / "neon_causal_axis" / "causal_report.py"
OPS5_DIR = SCRIPTS / "neon_ops5"
SPACE_STAGE = HOME / "tools" / "space_tidy_stage"
YUJU_STAGE = HOME / "tools" / "yuju_cinema_stage"
YUJU_V1 = YUJU_STAGE / "yuju_cinema_v1"
YUJU_VENV = YUJU_STAGE / ".venv"
YUJU_RECEIPT = YUJU_STAGE / "selftest_receipt_261231.json"
VAAPI_DEVICE = Path("/dev/dri/renderD128")

OPS5_EXPECTED = (
    "gate_loop_quarantine.py",
    "pickle_weekly_3metrics.py",
    "rc_json_log_std.py",
    "shift_cal_dia_auditor.py",
    "twin_file_diet_rotator.py",
)
OPS5_FLAG_FALLBACK = {
    "gate_loop_quarantine.py": "NEON_OPS5_GATE_QUARANTINE_V1",
    "pickle_weekly_3metrics.py": "NEON_OPS5_WEEKLY_3METRICS_V1",
    "rc_json_log_std.py": "NEON_OPS5_RC_JSON_LOG_V1",
    "shift_cal_dia_auditor.py": "NEON_OPS5_SHIFT_AUDIT_V1",
    "twin_file_diet_rotator.py": "NEON_OPS5_TWIN_DIET_V1",
}
YUJU_REQUIRED_DEPS = ("opencv-python-headless", "numpy", "pillow", "scipy")

_FALLBACK_PATTERNS = (
    (re.compile(r"-----BEGIN [A-Z0-9 ]+PRIVATE KEY-----[\s\S]*?-----END [A-Z0-9 ]+PRIVATE KEY-----"), "[REDACTED_PRIVATE_KEY]"),
    (re.compile(r"(?i)(Bearer\s+)[A-Za-z0-9._\-~+/]+=*"), r"\1[REDACTED_BEARER]"),
    (re.compile(r"\bsk-[A-Za-z0-9_\-]{16,}\b"), "[REDACTED_SK_KEY]"),
    (re.compile(r"\bAIza[0-9A-Za-z_\-]{20,}\b"), "[REDACTED_GOOGLE_KEY]"),
    (re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{20,}\b"), "[REDACTED_GH_TOKEN]"),
    (re.compile(r"\bxox[baprs]-[A-Za-z0-9\-]{10,}\b"), "[REDACTED_SLACK_TOKEN]"),
    (re.compile(r"\b\d{8,11}:[A-Za-z0-9_\-]{30,}\b"), "[REDACTED_TG_TOKEN]"),
    (re.compile(r"(?i)(\b(?:api[_-]?key|secret|password|passwd|pwd|token|access[_-]?key|auth[_-]?token)\b\s*[:=]\s*['\"]?)([^\s'\",;}{]+)"), r"\1[REDACTED_SECRET]"),
)


def now_kst_iso() -> str:
    return datetime.now(KST).strftime("%Y-%m-%dT%H:%M:%S+09:00")


def mtime_kst(ts: float) -> str:
    return datetime.fromtimestamp(ts, KST).strftime("%Y-%m-%dT%H:%M:%S+09:00")


def is_enabled() -> bool:
    if os.environ.get("ENV", "").strip() == "0":
        return False
    return os.environ.get(ENV_FLAG, "1").strip().lower() not in ("0", "false", "off", "no")


def _mask_text(text: str) -> str:
    out = text
    for pat, rep in _FALLBACK_PATTERNS:
        out = pat.sub(rep, out)
    return out


def _mask_obj(obj: Any) -> Any:
    # Reuse the Neon causal-axis masker when present; fallback otherwise.
    try:
        if str(SCRIPTS) not in sys.path:
            sys.path.insert(0, str(SCRIPTS))
        from neon_causal_axis.common import mask_secrets_obj  # type: ignore

        return mask_secrets_obj(obj)
    except Exception:
        if isinstance(obj, str):
            return _mask_text(obj)
        if isinstance(obj, dict):
            return {k: _mask_obj(v) for k, v in obj.items()}
        if isinstance(obj, list):
            return [_mask_obj(v) for v in obj]
        return obj


def _run_json(cmd: List[str], timeout: float) -> Dict[str, Any]:
    t0 = time.perf_counter()
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, check=False)
    except Exception as exc:  # timeout / OSError
        return {"ok": False, "rc": None, "error": str(exc)[:200], "elapsed_ms": round((time.perf_counter() - t0) * 1000, 1)}
    dt_ms = round((time.perf_counter() - t0) * 1000, 1)
    raw = (proc.stdout or "").strip()
    try:
        data = json.loads(raw)
        if not isinstance(data, dict):
            raise ValueError("json root is not an object")
        return {"ok": proc.returncode == 0, "rc": proc.returncode, "data": data, "elapsed_ms": dt_ms}
    except Exception as exc:
        return {
            "ok": False,
            "rc": proc.returncode,
            "error": f"json_parse: {exc}; stderr={(proc.stderr or '')[:160]}",
            "elapsed_ms": dt_ms,
        }


def _causal_block() -> Dict[str, Any]:
    if not CAUSAL_REPORT.is_file():
        return {"ok": False, "error": f"missing {CAUSAL_REPORT}", "elapsed_ms": 0.0}
    return _run_json([sys.executable, str(CAUSAL_REPORT), "--format", "json"], timeout=10.0)


def _find_space_script() -> Optional[Path]:
    if not SPACE_STAGE.is_dir():
        return None
    hits = sorted(p for p in SPACE_STAGE.glob("**/space_axis_tidy.py") if p.is_file())
    return hits[0] if hits else None


def _space_block() -> Dict[str, Any]:
    script = _find_space_script()
    if script is None:
        return {"ok": False, "error": f"space_axis_tidy.py not found under {SPACE_STAGE}", "elapsed_ms": 0.0}
    res = _run_json([sys.executable, str(script), "--verify-map", "--json"], timeout=20.0)
    res["script"] = str(script)
    return res


def _ops5_block() -> Dict[str, Any]:
    t0 = time.perf_counter()
    modules: List[Dict[str, Any]] = []
    present_files = sorted(p.name for p in OPS5_DIR.glob("*.py") if p.is_file() and p.name != "__init__.py") if OPS5_DIR.is_dir() else []
    for name in present_files:
        path = OPS5_DIR / name
        entry: Dict[str, Any] = {"name": name, "present": True}
        try:
            st = path.stat()
            entry["size_bytes"] = st.st_size
            entry["mtime_kst"] = mtime_kst(st.st_mtime)
            text = path.read_text(encoding="utf-8", errors="replace")
            try:
                compile(text, str(path), "exec")
                entry["syntax_ok"] = True
            except SyntaxError:
                entry["syntax_ok"] = False
            m = re.search(r"ENV_FLAG\s*=\s*[\"']([A-Z0-9_]+)[\"']", text)
            flag = m.group(1) if m else OPS5_FLAG_FALLBACK.get(name, "")
            entry["flag"] = flag
            entry["enabled_now"] = bool(flag) and os.environ.get(flag, "0").strip().lower() in ("1", "true", "yes", "on")
        except OSError as exc:
            entry["syntax_ok"] = False
            entry["error"] = str(exc)[:120]
        modules.append(entry)
    present_names = {m["name"] for m in modules}
    missing = [n for n in OPS5_EXPECTED if n not in present_names]
    syntax_ok = sum(1 for m in modules if m.get("syntax_ok"))
    enabled_cnt = sum(1 for m in modules if m.get("enabled_now"))
    status = "OK" if (not missing and len(modules) >= len(OPS5_EXPECTED) and syntax_ok == len(modules)) else "WARN"
    return {
        "status": status,
        "dir": str(OPS5_DIR),
        "expected": len(OPS5_EXPECTED),
        "present": len(modules),
        "missing": missing,
        "syntax_ok": syntax_ok,
        "enabled_now": enabled_cnt,
        "read_only": True,
        "modules": modules,
        "elapsed_ms": round((time.perf_counter() - t0) * 1000, 1),
    }


def _crontab_counts() -> Dict[str, int]:
    tokens = {"neon_ops5": 0, "neon_causal_axis": 0, "neon_hub_brief": 0, "yuju_cinema": 0}
    try:
        proc = subprocess.run(["crontab", "-l"], capture_output=True, text=True, timeout=3, check=False)
    except Exception:
        return tokens
    if proc.returncode != 0:
        return tokens
    for line in proc.stdout.splitlines():
        for tok in tokens:
            if tok in line:
                tokens[tok] += 1
    return tokens


def _venv_deps(venv_dir: Path) -> Dict[str, str]:
    deps: Dict[str, str] = {}
    lib_dir = venv_dir / "lib"
    if not lib_dir.is_dir():
        return deps
    for site in sorted(lib_dir.glob("python*/site-packages")):
        for dist in site.glob("*.dist-info"):
            meta = dist / "METADATA"
            try:
                head = meta.read_text(encoding="utf-8", errors="replace")[:1024]
            except OSError:
                continue
            nm = re.search(r"^Name:\s*(.+)$", head, re.M)
            vr = re.search(r"^Version:\s*(.+)$", head, re.M)
            if nm:
                deps[nm.group(1).strip().lower()] = vr.group(1).strip() if vr else "?"
    return deps


def _yuju_block() -> Dict[str, Any]:
    t0 = time.perf_counter()
    cli = YUJU_V1 / "src" / "yuju_cinema" / "cli.py"
    venv_python = YUJU_VENV / "bin" / "python"
    venv_exists = venv_python.is_file()
    deps = _venv_deps(YUJU_VENV) if venv_exists else {}
    required = {name: deps.get(name) for name in YUJU_REQUIRED_DEPS}
    deps_ok = all(required.values()) and len(deps) > 0
    pyver = None
    for d in sorted((YUJU_VENV / "lib").glob("python*")) if (YUJU_VENV / "lib").is_dir() else []:
        pyver = d.name.replace("python", "")
    vaapi_exists = VAAPI_DEVICE.exists()
    vaapi_r = os.access(VAAPI_DEVICE, os.R_OK) if vaapi_exists else False
    vaapi_w = os.access(VAAPI_DEVICE, os.W_OK) if vaapi_exists else False
    vaapi_avail = bool(vaapi_exists and vaapi_r and vaapi_w)
    receipt = None
    selftest: Dict[str, Any] = {}
    vaapi_probe = None
    if YUJU_RECEIPT.is_file():
        try:
            receipt = json.loads(YUJU_RECEIPT.read_text(encoding="utf-8", errors="replace"))
            st = receipt.get("selftest") or {}
            measured = st.get("measured") or {}
            selftest = {
                "rc": receipt.get("rc"),
                "ran_at_kst": receipt.get("ran_at_kst"),
                "elapsed_sec": receipt.get("elapsed_sec"),
                "status": st.get("status"),
                "width": measured.get("width"),
                "height": measured.get("height"),
                "duration_sec": measured.get("duration_sec"),
                "has_audio": measured.get("has_audio"),
                "integrated_lufs": measured.get("integrated_lufs"),
                "ducking_db_delta": measured.get("ducking_db_delta"),
                "encoder_used": measured.get("encoder_used"),
                "rendered_segments": measured.get("rendered_segments"),
                "contact_jpg_present": bool(measured.get("contact_path")),
                "delete_zero_verified": (st.get("immutability") or {}).get("delete_zero_verified"),
                "skipped_count": st.get("skipped_count"),
            }
            vaapi_probe = receipt.get("vaapi_probe")
        except Exception:
            receipt = None
    selftest_ok = bool(selftest.get("rc") == 0 and selftest.get("status") == "ok" and selftest.get("contact_jpg_present"))
    stage_ok = bool(cli.is_file() and venv_exists and deps_ok)
    if stage_ok and selftest_ok:
        status = "READY_VERIFIED"
    elif stage_ok:
        status = "READY_UNVERIFIED"
    else:
        status = "PARTIAL_OR_MISSING"
    return {
        "status": status,
        "stage_dir": str(YUJU_V1),
        "cli_present": cli.is_file(),
        "venv_python": venv_exists,
        "venv_python_version": pyver,
        "deps": required,
        "deps_ok": deps_ok,
        "vaapi": {
            "device": str(VAAPI_DEVICE),
            "exists": vaapi_exists,
            "readable": vaapi_r,
            "writable": vaapi_w,
            "available": vaapi_avail,
            "ffmpeg_probe_rc": (vaapi_probe or {}).get("ffmpeg_test_rc"),
            "cause": (vaapi_probe or {}).get("cause"),
        },
        "encoder_plan": "h264_vaapi" if vaapi_avail else "libx264_cpu_fallback",
        "selftest": selftest if selftest else None,
        "elapsed_ms": round((time.perf_counter() - t0) * 1000, 1),
    }


def _atomic_write_json(path: Path, doc: Dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    data = json.dumps(_mask_obj(doc), ensure_ascii=False, separators=(",", ":")) + "\n"
    fd, tmp = tempfile.mkstemp(prefix=".neon_3axis_brief.", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(data)
            fh.flush()
            os.fsync(fh.fileno())
        os.chmod(tmp, 0o644)
        os.replace(tmp, path)
    except Exception:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def build_brief() -> Dict[str, Any]:
    t_start = time.perf_counter()
    cr = _causal_block()
    sp = _space_block()
    ops5 = _ops5_block()
    yuju = _yuju_block()
    crontab_refs = _crontab_counts()

    # --- axis extraction (never fabricate OK) ---
    axes_cr = (cr.get("data") or {}).get("axes") if cr.get("ok") else None
    if isinstance(axes_cr, dict):
        time_axis = axes_cr.get("time") or {"status": "UNKNOWN"}
        causal_axis = axes_cr.get("causal") or {"status": "UNKNOWN"}
    else:
        time_axis = {"status": "UNKNOWN", "error": cr.get("error") or (cr.get("data") or {}).get("status")}
        causal_axis = {"status": "UNKNOWN", "error": cr.get("error") or (cr.get("data") or {}).get("status")}

    if sp.get("ok") and isinstance(sp.get("data"), dict):
        sd = sp["data"]
        drift = sd.get("canon_drift_missing_in_12map") or []
        verify_ok = bool(sd.get("paths_canon_status") == "ok" and not drift)
        space_axis = {
            "status": "OK" if verify_ok else "WARN",
            "source": sp.get("script"),
            "verify_map_ok": verify_ok,
            "paths_canon_status": sd.get("paths_canon_status"),
            "clarity": sd.get("estimated_clarity_score"),
            "extra_top_entries": sd.get("extra_top_entries_count"),
            "top_level_total": sd.get("top_level_total"),
            "root_log_files": sd.get("root_log_files"),
            "canon_drift_missing_in_12map": drift,
            "checked_at_kst": sd.get("checked_at"),
        }
    else:
        space_axis = {
            "status": "UNKNOWN",
            "source": sp.get("script"),
            "verify_map_ok": None,
            "clarity": None,
            "extra_top_entries": None,
            "error": sp.get("error"),
        }

    alerts: List[Dict[str, str]] = []
    ts = str(time_axis.get("status") or "UNKNOWN")
    if ts == "UNKNOWN":
        alerts.append({"level": "warn", "key": "time_axis_unknown", "msg": "state/timer_hub_status.json snapshot missing (time axis UNKNOWN)"})
    elif ts == "ALERT":
        alerts.append({"level": "alert", "key": "time_axis_alert", "msg": f"timer hub consecutive_failures={time_axis.get('consecutive_failures')}"})
    cs = str(causal_axis.get("status") or "UNKNOWN")
    if cs == "ALERT_RECURRENT":
        alerts.append({"level": "alert", "key": "causal_recurrent", "msg": f"recurrent root causes={causal_axis.get('recurrent_count')}"})
    elif cs == "WARN_UNIMMUNIZED":
        alerts.append({"level": "warn", "key": "causal_unimmunized", "msg": f"unimmunized={causal_axis.get('unimmunized_count')}"})
    elif cs == "UNKNOWN":
        alerts.append({"level": "warn", "key": "causal_unknown", "msg": "causal report unavailable"})
    if space_axis.get("status") != "OK":
        alerts.append({"level": "warn", "key": "space_verify_map", "msg": f"space verify-map status={space_axis.get('status')} clarity={space_axis.get('clarity')}"})
    if ops5.get("status") != "OK":
        alerts.append({"level": "warn", "key": "ops5_health", "msg": f"ops5 present={ops5.get('present')}/{ops5.get('expected')} syntax_ok={ops5.get('syntax_ok')}"})
    if yuju.get("status") != "READY_VERIFIED":
        alerts.append({"level": "warn", "key": "yuju_cinema", "msg": f"yuju status={yuju.get('status')}"})

    levels = {a["level"] for a in alerts}
    overall = "ALERT" if "alert" in levels else ("WARN" if alerts else "OK")

    elapsed_ms = round((time.perf_counter() - t_start) * 1000, 1)
    doc: Dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "ok": True,
        "status": overall,
        "generated_at_kst": now_kst_iso(),
        "elapsed_ms": elapsed_ms,
        "token_cost": 0,
        "read_only_sources": True,
        "rollback_env": f"{ENV_FLAG}=0",
        "axes": {"time": time_axis, "space": space_axis, "causal": causal_axis},
        "ops5": ops5,
        "yuju_cinema": yuju,
        "wiring": {"crontab_refs": crontab_refs, "crontab_total_refs": sum(crontab_refs.values())},
        "timings_ms": {
            "causal_report": cr.get("elapsed_ms"),
            "space_verify_map": sp.get("elapsed_ms"),
            "ops5": ops5.get("elapsed_ms"),
            "yuju_cinema": yuju.get("elapsed_ms"),
            "total": elapsed_ms,
        },
        "alerts": alerts,
    }
    return doc


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Neon Hub Brief v1 — 4 gems unified 0-token snapshot")
    parser.add_argument("--out", type=Path, default=STATE_OUT, help="Output JSON path (default ~/.hermes/state/neon_3axis_brief.json)")
    parser.add_argument("--dry-run", action="store_true", help="Print JSON only, do not write the output file")
    args = parser.parse_args(argv)

    if not is_enabled():
        payload = {
            "schema_version": SCHEMA_VERSION,
            "ok": True,
            "status": "DISABLED_BY_ENV",
            "rollback": True,
            "component": "neon_hub_brief",
            "wrote": False,
            "token_cost": 0,
            "generated_at_kst": now_kst_iso(),
            "reason": f"{ENV_FLAG}=0 or ENV=0",
        }
        print(json.dumps(payload, ensure_ascii=False, separators=(",", ":")))
        return 0

    doc = build_brief()
    if not args.dry_run:
        _atomic_write_json(args.out, doc)
        # Print the masked document that was actually written (compact 1 line).
        print(json.dumps(_mask_obj(doc), ensure_ascii=False, separators=(",", ":")))
    else:
        print(json.dumps(_mask_obj(doc), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
