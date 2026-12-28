#!/usr/bin/env python3
"""Minimal JSON trusted-scope gate for CODEPACK auto-intake (pure stdlib)."""
import fcntl
import hashlib
import json
import os
import sys
import tempfile
from pathlib import Path
from typing import Any, Dict


DEFAULT_REGISTRY = Path.home() / ".hermes/state/trusted_scope_registry.json"
DEFAULT_LOCK = Path.home() / ".hermes/state/trusted_scope_registry.lock"
ALLOWED_AUTO_RISK = {"low"}




def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()




def atomic_write_json(path: Path, payload: Dict[str, Any], lock_path: Path = DEFAULT_LOCK) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    with lock_path.open("a+") as lf:
        fcntl.flock(lf.fileno(), fcntl.LOCK_EX)
        try:
            fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=path.name + ".", suffix=".tmp")
            try:
                with os.fdopen(fd, "w", encoding="utf-8") as tf:
                    json.dump(payload, tf, ensure_ascii=False, indent=2, sort_keys=True)
                    tf.flush()
                    os.fsync(tf.fileno())
                os.replace(tmp, path)
            except Exception:
                if os.path.exists(tmp):
                    os.unlink(tmp)
                raise
        finally:
            fcntl.flock(lf.fileno(), fcntl.LOCK_UN)




def evaluate_scope(
    target_relpath: str,
    candidate_sha: str,
    live_path: Path,
    registry_path: Path = DEFAULT_REGISTRY,
) -> Dict[str, Any]:
    if os.environ.get("TRUSTED_SCOPE_REGISTRY_V1", "1") == "0":
        return {"decision": "WAIT", "reason": "flag_off_rollback", "target": target_relpath}
    if not registry_path.exists():
        return {"decision": "WAIT", "reason": "trusted_scope_missing", "target": target_relpath}


    # 261228 복합1: 레지스트리 파일이 깨졌거나 읽기 실패면 예외로 죽지 않고 WAIT(안전 정지)로 떨어진다.
    try:
        reg = json.loads(registry_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"decision": "WAIT", "reason": "registry_unreadable", "target": target_relpath}
    if not isinstance(reg, dict):
        return {"decision": "WAIT", "reason": "registry_unreadable", "target": target_relpath}
    entry = (reg.get("scopes") or {}).get(target_relpath)
    if not entry or not isinstance(entry, dict):
        return {"decision": "WAIT", "reason": "scope_not_registered", "target": target_relpath}


    risk = str(entry.get("risk_class", "high"))
    if risk not in ALLOWED_AUTO_RISK:
        return {"decision": "WAIT", "reason": f"manual_approval_required({risk})", "target": target_relpath}
    if not entry.get("rollback_env") or not entry.get("verify_cmd"):
        return {"decision": "WAIT", "reason": "contract_incomplete", "target": target_relpath}
    if not live_path.exists():
        return {"decision": "WAIT", "reason": "live_file_missing", "target": target_relpath}


    live_sha = sha256_file(live_path)
    expected_base = str(entry.get("base_sha", ""))
    if not expected_base or live_sha != expected_base:
        return {
            "decision": "WAIT",
            "reason": "base_sha_mismatch",
            "expected_base": expected_base[:12],
            "actual_live": live_sha[:12],
        }
    if not candidate_sha or len(candidate_sha) < 16:
        return {"decision": "WAIT", "reason": "candidate_sha_missing", "target": target_relpath}
    return {
        "decision": "GO",
        "reason": "scope_verified_low_risk",
        "target": target_relpath,
        "base_sha": live_sha,
        "candidate_sha": candidate_sha,
        "rollback_env": entry["rollback_env"],
        "verify_cmd": entry["verify_cmd"],
    }




def _selftest() -> int:
    with tempfile.TemporaryDirectory() as td:
        td_p = Path(td)
        live = td_p / "demo.py"
        live.write_text("print('ok')\n", encoding="utf-8")
        base_sha = sha256_file(live)
        reg = td_p / "reg.json"
        atomic_write_json(
            reg,
            {
                "version": 1,
                "scopes": {
                    "scripts/demo.py": {
                        "base_sha": base_sha,
                        "risk_class": "low",
                        "rollback_env": "DEMO_V1=0",
                        "verify_cmd": "python3 -m py_compile demo.py",
                    },
                    "scripts/core.py": {
                        "base_sha": base_sha,
                        "risk_class": "core",
                        "rollback_env": "CORE_V1=0",
                        "verify_cmd": "python3 -m py_compile core.py",
                    },
                },
            },
            td_p / "reg.lock",
        )
        assert evaluate_scope("scripts/demo.py", "a" * 64, live, reg)["decision"] == "GO"
        assert evaluate_scope("scripts/core.py", "a" * 64, live, reg)["decision"] == "WAIT"
        assert evaluate_scope("scripts/unknown.py", "a" * 64, live, reg)["reason"] == "scope_not_registered"
        broken = td_p / "broken.json"
        broken.write_text("{not json", encoding="utf-8")
        assert evaluate_scope("scripts/demo.py", "a" * 64, live, broken)["reason"] == "registry_unreadable"
        assert evaluate_scope("scripts/demo.py", "a" * 64, live, td_p / "nope.json")["reason"] == "trusted_scope_missing"
        os.environ["TRUSTED_SCOPE_REGISTRY_V1"] = "0"
        assert evaluate_scope("scripts/demo.py", "a" * 64, live, reg)["reason"] == "flag_off_rollback"
        os.environ.pop("TRUSTED_SCOPE_REGISTRY_V1", None)
    print("SELFTEST_OK trusted_scope_gate")
    return 0




if __name__ == "__main__":
    if "--selftest" in sys.argv:
        raise SystemExit(_selftest())
    raise SystemExit("Usage: trusted_scope_gate.py --selftest")
