#!/usr/bin/env python3
"""0-token infrastructure guard scanner (#14 in state/scan_registry.json).
Covers: systemd failed units/timer cap, Docker restarting/unhealthy, backup freshness, NVMe disk %, .env perms."""
import json, os, pathlib, shutil, subprocess, sys, time, urllib.request

H = pathlib.Path.home() / ".hermes"

def _run(cmd, timeout=8):
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        return r.returncode, r.stdout.strip()
    except Exception:
        return -1, ""

def _check_bridge_18081(url: str = "http://127.0.0.1:18081/health", state_path: pathlib.Path | None = None, timeout: int = 3) -> dict:
    """3s-timeout health check for local 18081 bridge; alert on 2 consecutive failures without overwriting valid state with empty data."""
    sp = state_path or (H / "state/infra_guard_18081.json")
    prev_streak = 0
    if sp.exists():
        try:
            old = json.loads(sp.read_text(encoding="utf-8"))
            if isinstance(old, dict):
                prev_streak = int(old.get("fail_streak") or 0)
        except Exception:
            pass
    ok = False
    err = ""
    try:
        with urllib.request.urlopen(url, timeout=timeout) as resp:
            ok = (200 <= resp.status < 500)
            if not ok:
                err = f"http_{resp.status}"
    except Exception as e:
        err = type(e).__name__
    streak = 0 if ok else prev_streak + 1
    alert = (streak >= 2)
    payload = {"bridge_18081_ok": ok, "fail_streak": streak, "alert": alert, "err": err, "ts": int(time.time())}
    raw = json.dumps(payload, ensure_ascii=False)
    if raw and sp.parent.exists():
        tmp = sp.with_suffix(".tmp")
        tmp.write_text(raw + "\n", encoding="utf-8")
        os.replace(tmp, sp)
    return payload


def main() -> int:
    # 1) systemd failed units & active user timers
    _, sf_sys = _run(["systemctl", "--failed", "--no-legend", "--plain"])
    _, sf_usr = _run(["systemctl", "--user", "--failed", "--no-legend", "--plain"])
    failed_units = [ln.split()[0] for ln in (sf_sys + "\n" + sf_usr).splitlines() if ln.strip() and not ln.startswith("●")]
    _, ut = _run(["systemctl", "--user", "list-timers", "--no-legend", "--plain"])
    active_timers = len([ln for ln in ut.splitlines() if ln.strip()])

    # 2) Docker unhealthy / restarting containers
    docker_bad = []
    docker_up = 0
    if shutil.which("docker"):
        rc_d, dout = _run(["docker", "ps", "--format", "{{.Names}}|{{.Status}}"], timeout=10)
        if rc_d == 0:
            for ln in dout.splitlines():
                if "|" not in ln:
                    continue
                name, st = ln.split("|", 1)
                docker_up += 1
                stl = st.lower()
                if "unhealthy" in stl or "restarting" in stl:
                    docker_bad.append({"name": name, "status": st[:40]})

    # 3) Backup freshness (state/backup_restore_tests.json)
    bak_p = H / "data/backup_restore_tests.json"
    backup_age_hours = None
    backup_all_ok = None
    if bak_p.exists():
        try:
            backup_age_hours = round((time.time() - bak_p.stat().st_mtime) / 3600.0, 1)
            bd = json.loads(bak_p.read_text(encoding="utf-8"))
            if isinstance(bd, list) and bd:
                backup_all_ok = all(bool(t.get("ok")) for t in bd if isinstance(t, dict))
            elif isinstance(bd, dict):
                tests = (bd.get("history") or [])[-3:] or bd.get("tests") or bd.get("results") or bd.get("items") or []
                if isinstance(tests, list) and tests:
                    backup_all_ok = all(bool(t.get("ok")) for t in tests if isinstance(t, dict))
                elif "ok" in bd:
                    backup_all_ok = bool(bd["ok"])
                else:
                    vals = [v for v in bd.values() if isinstance(v, dict) and "ok" in v]
                    if vals:
                        backup_all_ok = all(bool(v.get("ok")) for v in vals)
        except Exception:
            backup_all_ok = False

    # 4) NVMe root disk usage %
    du = shutil.disk_usage(str(H))
    disk_used_pct = round(du.used * 100.0 / du.total, 1) if du.total else 0.0

    # 5) .env permission check (must be 0o600)
    env_p = H / ".env"
    env_mode = oct(env_p.stat().st_mode & 0o777) if env_p.exists() else "missing"

    # 6) 127.0.0.1:18081 health (3s timeout, 2-strike alert)
    b18081 = _check_bridge_18081()

    # 261231-786 체크2: 실패유닛/도커이상/백업실패/env권한/브리지경보 있어도
    # ok없음+rc0 거짓통과 금지. 롤백 INFRA_GUARD_HONEST_V1=0.
    hits = (len(failed_units) + len(docker_bad)
            + int(backup_all_ok is False)
            + int(env_mode != "0o600")
            + int(bool(b18081["alert"])))
    seen = (int(active_timers > 0) + int(docker_up > 0)
            + int(backup_age_hours is not None)
            + int(env_mode != "missing"))
    honest = os.getenv("INFRA_GUARD_HONEST_V1", "1") != "0"
    out = {
        "scanner": "infra-guard-scan",
        "ok": (hits == 0 and seen > 0) if honest else True,
        "status": ("NOT_SEEN" if seen == 0 else ("HITS" if hits else "OK")) if honest else "OK",
        "hits": hits,
        "seen": seen,
        "failed_units": failed_units,
        "active_user_timers": active_timers,
        "docker_up_count": docker_up,
        "docker_bad": docker_bad,
        "backup_report_age_h": backup_age_hours,
        "backup_all_ok": backup_all_ok,
        "nvme_used_pct": disk_used_pct,
        "env_mode": env_mode,
        "env_mode_ok": (env_mode == "0o600"),
        "bridge_18081_ok": b18081["bridge_18081_ok"],
        "bridge_18081_fail_streak": b18081["fail_streak"],
        "bridge_18081_alert": b18081["alert"],
    }
    print(json.dumps(out, ensure_ascii=False))
    if not honest:
        return 0
    return 2 if seen == 0 else (1 if hits else 0)

if __name__ == "__main__":
    sys.exit(main())


def _check_missing_systemd_exec_paths():
    import re as _re
    from pathlib import Path as _P
    sd = _P.home() / ".config/systemd/user"
    miss = []
    if not sd.exists():
        return miss
    for uf in list(sd.rglob("*.service")) + list(sd.rglob("*.conf")):
        if "archive_" in str(uf):
            continue
        try:
            txt = uf.read_text(encoding="utf-8", errors="ignore")
        except Exception:
            continue
        for ln in txt.splitlines():
            if ln.startswith(("ExecStart=", "ExecStartPre=")):
                for m in _re.findall(r"(/home/fred9303/[^\s'\";]+?\.(?:py|sh))", ln):
                    if not _P(m).exists():
                        miss.append(f"{uf.name}->{m}")
    return miss

# SSOT_CORE_LOAD_V1: real helper loaders for canonical core JSONs
def _load_ssot_core_targets():
    import json as _j, pathlib as _p
    st = _p.Path.home() / ".hermes" / "state"
    return {
        "security_core": _j.loads((st / "security_core.json").read_text(encoding="utf-8")),
        "backup_dr_core": _j.loads((st / "backup_dr_core.json").read_text(encoding="utf-8")),
        "app_core": _j.loads((st / "app_core.json").read_text(encoding="utf-8")),
    }
_SSOT_TARGETS = _load_ssot_core_targets()
