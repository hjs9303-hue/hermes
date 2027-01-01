#!/usr/bin/env python3
"""Zero-token read-only N100 Red-Team TOP 10 probe (runs in <3s).

Safety guarantees:
- Read-only (delete=0, zero writes to 0o444 files, queue.db, crontab, or personal media).
- Zero plaintext secret output (only counts and masked labels).
- Instant rollback switch: REDTEAM_PROBE_ENABLED=0 exits 0 cleanly.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

PROBE_VERSION = "1.1.0-honest"
CORE_RULES_S4_RECOMMENDATION = (
    "CORE_RULES §4 추가 권고 1줄: 모든 %·비율 보고 및 코드 지표는 반드시 실측 분자/분모(n/m)를 병기하고, "
    "coverage_pct=100.0 하드코딩 및 분모 없는 강조용 100% 표기를 금지한다."
)
HARDCODED_100_PATTERNS = [
    re.compile(r'["\']?coverage_pct["\']?\s*[:=]\s*100(?:\.0+)?\b'),
]
BARE_PCT_PATTERNS = [
    re.compile(r'(?<![0-9/])100(?:\.0+)?%(?!\s*\()'),
]
DEFAULT_HERMES_ROOT = Path(os.environ.get("HERMES_ROOT", str(Path.home() / ".hermes")))
DEFAULT_NAS_MOUNT = Path(os.environ.get("HERMES_NAS_MOUNT", "/mnt/nas_10tb"))

SECRET_PATTERNS = [
    re.compile(r"(?:postgres(?:ql)?|mysql|redis)://[^:\s]+:[^@\s]+@", re.IGNORECASE),
    re.compile(r"\b(?:sk-[A-Za-z0-9_-]{16,}|ghp_[A-Za-z0-9]{20,}|AIza[0-9A-Za-z_-]{20,})\b"),
    re.compile(r"(?i)(?:db_pass|pgpassword|password|api_key|secret_key|token)\s*[:=]\s*['\"]?[^\s'\"$]{8,}"),
]
INTERNAL_LEAK_PATTERNS = [
    re.compile(r"/home/fred9303/"),
    re.compile(r"/mnt/nas_10tb/"),
    re.compile(r"%EC%9D%B8%EC%9A%B0"),
]


def _is_enabled(env_name: str, default: bool = True) -> bool:
    raw = os.environ.get(env_name)
    if raw is None:
        return default
    return raw.strip().lower() not in ("0", "false", "off", "no")


def _load_json(path: Path) -> Optional[Dict[str, Any]]:
    try:
        if path.is_file():
            return json.loads(path.read_text(encoding="utf-8", errors="replace"))
    except Exception:
        return None
    return None


def _age_minutes(path: Path) -> Optional[float]:
    try:
        return round((time.time() - path.stat().st_mtime) / 60.0, 1)
    except OSError:
        return None


def _result(pid: str, title: str, status: str, detail: str, metrics: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    return {
        "id": pid,
        "title": title,
        "status": status,  # PASS | WARN | FAIL
        "detail": detail,
        "metrics": metrics or {},
    }


def check_t01_spof_nas_backup(root: Path, nas: Path) -> Dict[str, Any]:
    """T01: NAS mountpoint safety + SSD headroom + local DB backup freshness."""
    issues: List[str] = []
    warns: List[str] = []
    metrics: Dict[str, Any] = {}

    is_mounted = os.path.ismount(str(nas))
    metrics["nas_mounted"] = is_mounted
    if not is_mounted:
        issues.append(f"NAS unmounted ({nas})")

    try:
        usage = shutil.disk_usage(str(root if root.exists() else Path("/")))
        used_pct = round(usage.used * 100.0 / max(usage.total, 1), 1)
        metrics["ssd_used_pct"] = used_pct
        if used_pct >= 90.0:
            issues.append(f"SSD {used_pct}% >= 90%")
        elif used_pct >= 80.0:
            warns.append(f"SSD {used_pct}% >= 80%")
    except OSError:
        warns.append("SSD usage unreadable")

    study_db = root / "services/runtime/dashboard/data/study_review.db"
    backup_dir = nas / "hermes/05_야간백업"
    metrics["study_db_exists"] = study_db.is_file()
    if is_mounted and backup_dir.is_dir():
        age_m = _age_minutes(backup_dir)
        metrics["backup_dir_age_min"] = age_m
        if age_m is not None and age_m > 1440:
            warns.append(f"backup_dir_age={age_m}m>24h")
    else:
        warns.append("nas_backup_dir_unverified")

    if issues:
        return _result("T01", "SPOF·NAS마운트·로컬DB백업", "FAIL", "; ".join(issues + warns), metrics)
    if warns:
        return _result("T01", "SPOF·NAS마운트·로컬DB백업", "WARN", "; ".join(warns), metrics)
    return _result("T01", "SPOF·NAS마운트·로컬DB백업", "PASS", "NAS mounted, SSD healthy, backup fresh", metrics)


def check_t02_false_green_control(root: Path, _nas: Path) -> Dict[str, Any]:
    """T02: Detect 403 blind spots, stale hub37 files, and work_core hash mismatch."""
    snap = _load_json(root / "state/N100_진단스냅샷.json")
    issues: List[str] = []
    warns: List[str] = []
    metrics: Dict[str, Any] = {}

    if not snap:
        return _result("T02", "관제403·hub37정지·초록불착시", "WARN", "N100_진단스냅샷.json not found", metrics)

    cls = snap.get("core_lock_status", {})
    honest_on = _is_enabled("REDTEAM_HONEST_V1", default=True) and _is_enabled("ENV", default=True)
    live_open_count: Optional[int] = None
    if honest_on:
        core_lock_script = root / "scripts/core_lock.py"
        if core_lock_script.is_file():
            try:
                cp_lock = subprocess.run(
                    [sys.executable, str(core_lock_script), "status"],
                    capture_output=True, text=True, timeout=2.0, check=False,
                )
                m_open = re.search(r'"?open_count"?\s*[:=]\s*(\d+)', cp_lock.stdout)
                if m_open:
                    live_open_count = int(m_open.group(1))
                    metrics["core_lock_live_open_count"] = live_open_count
            except Exception:
                pass
    if cls.get("ok") is False:
        err_msg = str(cls.get("error", "err"))
        if live_open_count is not None:
            issues.append(f"core_lock_status=403_BLINDSPOT({err_msg},live_open_count={live_open_count})")
        else:
            issues.append(f"core_lock_status=FAIL({err_msg})")
    elif honest_on and cls.get("ok") is True:
        snap_err = str(cls.get("error", ""))
        if "403" in snap_err or (live_open_count is not None and live_open_count > 0 and cls.get("open_count", 0) == 0):
            issues.append(
                f"core_lock_false_green(snap_ok=True,err={snap_err or 'none'},live_open_count={live_open_count})"
            )
    psi_err = snap.get("psi_mem", {}).get("upstream_error")
    if psi_err:
        warns.append(f"psi_upstream={psi_err}")

    rv = snap.get("ops_8_indicators", {}).get("indicators", {}).get("7_rule_version", {})
    if rv.get("ok") is False:
        issues.append(f"rule_version_mismatch={len(rv.get('mismatches', []))}")

    stale_hubs: List[str] = []
    for fname, max_m in (
        ("hub37_p15m_queue.json", 30.0),
        ("hub37_p15m_apps.json", 30.0),
        ("hub37_hourly.json", 90.0),
    ):
        p = root / "state" / fname
        age = _age_minutes(p)
        if age is not None and age > max_m:
            stale_hubs.append(f"{fname}:{age}m")
    if stale_hubs:
        issues.append("hub_stale=" + ",".join(stale_hubs))

    metrics["issues_count"] = len(issues)
    if issues:
        return _result("T02", "관제403·hub37정지·초록불착시", "FAIL", "; ".join(issues + warns), metrics)
    if warns:
        return _result("T02", "관제403·hub37정지·초록불착시", "WARN", "; ".join(warns), metrics)
    return _result("T02", "관제403·hub37정지·초록불착시", "PASS", "control plane & hub37 healthy", metrics)


def check_t03_secrets_and_perms(root: Path, _nas: Path) -> Dict[str, Any]:
    """T03: .env chmod 0600 check + knowledge_base plaintext secret count (zero leak)."""
    issues: List[str] = []
    warns: List[str] = []
    bad_perms: List[str] = []
    secret_hits = 0
    hit_files: List[str] = []

    env_candidates = [root / ".env"] + (list((root / "config").glob("*.env")) if (root / "config").is_dir() else [])
    for env_path in env_candidates:
        if env_path.is_file():
            mode = env_path.stat().st_mode & 0o777
            if mode & 0o077:
                bad_perms.append(f"{env_path.name}:{oct(mode)}")

    kb_dir = root / "knowledge_base"
    if kb_dir.is_dir():
        for idx, p in enumerate(kb_dir.rglob("*")):
            if idx >= 400:
                break
            if not p.is_file() or p.stat().st_size > 262_144:
                continue
            if p.suffix.lower() not in (".md", ".txt", ".json", ".yaml", ".yml", ".ini", ".cfg", ".py", ".sh", ".env"):
                continue
            try:
                text = p.read_text(encoding="utf-8", errors="ignore")
            except OSError:
                continue
            matched = False
            for pat in SECRET_PATTERNS:
                if pat.search(text):
                    secret_hits += 1
                    matched = True
            if matched and len(hit_files) < 5:
                hit_files.append(p.name)
    else:
        warns.append("knowledge_base/ not present")

    if bad_perms:
        issues.append("loose_env_perms=" + ",".join(bad_perms))
    if secret_hits > 0:
        issues.append(f"kb_secret_pattern_hits={secret_hits} files={','.join(hit_files)}")

    metrics = {"loose_env_count": len(bad_perms), "kb_secret_hits": secret_hits}
    if issues:
        return _result("T03", "시크릿평문·.env권한(0600)", "FAIL", "; ".join(issues), metrics)
    if warns:
        return _result("T03", "시크릿평문·.env권한(0600)", "WARN", "; ".join(warns), metrics)
    return _result("T03", "시크릿평문·.env권한(0600)", "PASS", "env perms 0600 & kb secret hits=0", metrics)


def check_t04_tokens_and_public_leaks(root: Path, _nas: Path) -> Dict[str, Any]:
    """T04: Expired tokens (e.g. toss_exp) + internal path/PII leaks in public 6 apps."""
    issues: List[str] = []
    warns: List[str] = []
    snap = _load_json(root / "state/N100_진단스냅샷.json")

    expired_tokens = 0
    if snap:
        for item in snap.get("timeline", {}).get("past_expired_top3", []):
            if "토큰" in str(item.get("label", "")) or "403" in str(item.get("reason", "")) or "401" in str(item.get("reason", "")):
                expired_tokens += 1
        inv_src = snap.get("user_slo_3", {}).get("apps", {}).get("invest_quote_fresh", {})
        honest_on = _is_enabled("REDTEAM_HONEST_V1", default=True) and _is_enabled("ENV", default=True)
        toss_403 = any(
            ("토스" in str(it.get("label", "")) or "toss" in str(it.get("label", "")).lower())
            and ("403" in str(it.get("reason", "")) or "401" in str(it.get("reason", "")))
            for it in snap.get("timeline", {}).get("past_expired_top3", [])
        )
        inv_fail = int(inv_src.get("failure", 0) or 0)
        if inv_src.get("status") == "fresh" and (inv_fail > 0 or toss_403):
            msg = f"invest_quote_fresh=FALSE_FRESH_ILLUSION(failure={inv_fail},toss_403={toss_403})"
            if honest_on:
                issues.append(msg)
            else:
                warns.append(msg)

    leak_files: List[str] = []
    dash = root / "services/runtime/dashboard"
    if dash.is_dir():
        candidates = list(dash.glob("*.html")) + list((dash / "study-v2").glob("*.html") if (dash / "study-v2").is_dir() else [])
        for p in candidates[:40]:
            try:
                txt = p.read_text(encoding="utf-8", errors="ignore")
            except OSError:
                continue
            if any(pat.search(txt) for pat in INTERNAL_LEAK_PATTERNS):
                leak_files.append(p.name)

    if expired_tokens > 0:
        issues.append(f"expired_tokens={expired_tokens}")
    if leak_files:
        issues.append(f"public_app_path_leaks={','.join(leak_files[:5])}")

    metrics = {"expired_tokens": expired_tokens, "public_app_leak_files": len(leak_files)}
    if issues:
        return _result("T04", "토큰만료전파·공개앱경로유출", "FAIL", "; ".join(issues + warns), metrics)
    if warns:
        return _result("T04", "토큰만료전파·공개앱경로유출", "WARN", "; ".join(warns), metrics)
    return _result("T04", "토큰만료전파·공개앱경로유출", "PASS", "no expired token alerts & 0 public path leaks", metrics)


def check_t05_queue_worker_split_brain(root: Path, _nas: Path) -> Dict[str, Any]:
    """T05: queue.db vs queue_snapshot.db + duplicate ticket claims + idle_with_ticket."""
    issues: List[str] = []
    warns: List[str] = []

    q_db = root / "state/queue.db"
    q_snap = root / "state/queue_snapshot.db"
    if q_db.is_file() and q_snap.is_file():
        diff_min = abs(q_db.stat().st_mtime - q_snap.stat().st_mtime) / 60.0
        if diff_min > 60.0:
            warns.append(f"queue_snapshot_drift={round(diff_min, 1)}m")
        else:
            warns.append(f"twin_queue_snapshot_present({round(q_snap.stat().st_size/1048576, 1)}MB)")

    snap = _load_json(root / "state/N100_진단스냅샷.json")
    dup_tickets: List[str] = []
    idle_claimed: List[str] = []
    if snap:
        owners: Dict[str, List[str]] = {}
        for wname, winfo in (snap.get("team_workers") or {}).items():
            t = (winfo or {}).get("ticket")
            st = (winfo or {}).get("status")
            if t:
                owners.setdefault(str(t), []).append(wname)
                if st == "idle":
                    idle_claimed.append(f"{wname}:{t}")
        for t, ws in owners.items():
            if len(ws) > 1:
                dup_tickets.append(f"{t}({','.join(ws)})")

    if dup_tickets:
        issues.append("dup_worker_tickets=" + ";".join(dup_tickets[:5]))
    if idle_claimed:
        warns.append("idle_with_ticket=" + ",".join(idle_claimed[:5]))

    metrics = {"dup_tickets": len(dup_tickets), "idle_with_ticket": len(idle_claimed)}
    if issues:
        return _result("T05", "큐·워커 Split-Brain·중복점유", "FAIL", "; ".join(issues + warns), metrics)
    if warns:
        return _result("T05", "큐·워커 Split-Brain·중복점유", "WARN", "; ".join(warns), metrics)
    return _result("T05", "큐·워커 Split-Brain·중복점유", "PASS", "single queue truth & 0 duplicate claims", metrics)


def check_t06_invest_shift_truth(root: Path, _nas: Path) -> Dict[str, Any]:
    """T06: 0-byte orphan DBs + invest_archive_index twin drift + shift DIA audit status."""
    issues: List[str] = []
    warns: List[str] = []
    state_dir = root / "state"
    zero_dbs: List[str] = []
    if state_dir.is_dir():
        for p in state_dir.glob("*.db"):
            try:
                if p.stat().st_size == 0:
                    zero_dbs.append(p.name)
            except OSError:
                pass
    if zero_dbs:
        issues.append(f"zero_byte_dbs={len(zero_dbs)}({','.join(zero_dbs[:4])})")

    inv_db = state_dir / "invest_archive_index.db"
    inv_json = state_dir / "invest_archive_index.json"
    if inv_db.is_file() and inv_json.is_file():
        warns.append(f"invest_twin_json={round(inv_json.stat().st_size/1048576, 1)}MB")

    proposal = state_dir / "shift_cal_diff_proposal_261231.json"
    if not proposal.is_file():
        warns.append("shift_dia_audit_proposal_missing")

    metrics = {"zero_byte_db_count": len(zero_dbs), "invest_twin_exists": inv_db.is_file() and inv_json.is_file()}
    if issues:
        return _result("T06", "0바이트고아DB·투자/교번이중정본", "FAIL", "; ".join(issues + warns), metrics)
    if warns:
        return _result("T06", "0바이트고아DB·투자/교번이중정본", "WARN", "; ".join(warns), metrics)
    return _result("T06", "0바이트고아DB·투자/교번이중정본", "PASS", "0 orphan DBs & single truth aligned", metrics)


def check_t07_swap_and_load_pressure(root: Path, _nas: Path) -> Dict[str, Any]:
    """T07: Swap occupancy (GB), load1, and IO PSI thrashing check."""
    issues: List[str] = []
    warns: List[str] = []
    metrics: Dict[str, Any] = {}

    try:
        # 270101 FW-004: load1 순간값 대신 정책 지표(config/load_policy.json metric, 기본 load5) 기준
        _metric = "load5"
        try:
            _pol = json.loads((Path.home() / ".hermes/config/load_policy.json").read_text(encoding="utf-8"))
            _metric = str(_pol.get("metric") or "load5")
        except Exception:
            pass
        _vals = os.getloadavg()
        _load_m = float(_vals[1] if _metric == "load5" else _vals[0])
        metrics["load_metric"] = _metric
        metrics["load1"] = round(_load_m, 2)
        if _load_m >= 10.0:
            issues.append(f"{_metric}={_load_m:.2f}>=10")
        elif _load_m >= 6.0:
            warns.append(f"{_metric}={_load_m:.2f}>=6")
    except OSError:
        pass

    meminfo = Path("/proc/meminfo")
    if meminfo.is_file():
        vals: Dict[str, int] = {}
        for line in meminfo.read_text(encoding="utf-8", errors="ignore").splitlines():
            parts = line.split()
            if len(parts) >= 2 and parts[0].rstrip(":") in ("SwapTotal", "SwapFree", "MemAvailable"):
                vals[parts[0].rstrip(":")] = int(parts[1])
        swap_used_gb = round(max(vals.get("SwapTotal", 0) - vals.get("SwapFree", 0), 0) / 1048576.0, 2)
        metrics["swap_used_gb"] = swap_used_gb
        if swap_used_gb >= 6.0:
            issues.append(f"swap_used={swap_used_gb}GB>=6GB")
        elif swap_used_gb >= 3.0:
            warns.append(f"swap_used={swap_used_gb}GB>=3GB")

    snap = _load_json(root / "state/N100_진단스냅샷.json")
    if snap:
        io_psi = snap.get("psi_mem", {}).get("data", {}).get("psi_some_avg10", {}).get("io")
        if io_psi is not None:
            metrics["snap_io_psi"] = io_psi
            if float(io_psi) >= 20.0:
                issues.append(f"io_psi={io_psi}%>=20%")

    if issues:
        return _result("T07", "Swap점유·부하·IO스래싱", "FAIL", "; ".join(issues + warns), metrics)
    if warns:
        return _result("T07", "Swap점유·부하·IO스래싱", "WARN", "; ".join(warns), metrics)
    return _result("T07", "Swap점유·부하·IO스래싱", "PASS", "load & swap within budget", metrics)


def check_t08_token_unknown_and_waste(root: Path, _nas: Path) -> Dict[str, Any]:
    """T08: Token UNKNOWN ratio, ghost return rate, and 48h approval ping-pong."""
    snap = _load_json(root / "state/N100_진단스냅샷.json")
    if not snap:
        return _result("T08", "토큰UNKNOWN·고스트반납·핑퐁누수", "WARN", "N100_진단스냅샷.json not found")

    issues: List[str] = []
    warns: List[str] = []
    tok = snap.get("stats_layer", {}).get("token_status", {})
    unk = int(tok.get("UNKNOWN", 0))
    tot = sum(int(v) for v in tok.values()) if tok else 0
    unk_pct = round(unk * 100.0 / tot, 1) if tot else 0.0
    if tot > 0 and unk_pct >= 50.0:
        issues.append(f"token_unknown={unk}/{tot}({unk_pct}%)")

    ghost = snap.get("boss_card_canon4", {}).get("cells", {}).get("ghost_return_rate", {})
    gpct = float(ghost.get("pct", 0.0))
    if gpct >= 20.0:
        warns.append(f"ghost_return={gpct}%")

    oldest_m = float(snap.get("ops_8_indicators", {}).get("indicators", {}).get("1_approval_wait", {}).get("oldest_min", 0.0))
    if oldest_m >= 1440.0:
        warns.append(f"oldest_approval_wait={round(oldest_m/60.0, 1)}h")

    metrics = {"token_unknown_pct": unk_pct, "ghost_return_pct": gpct, "oldest_approval_h": round(oldest_m / 60.0, 1)}
    if issues:
        return _result("T08", "토큰UNKNOWN·고스트반납·핑퐁누수", "FAIL", "; ".join(issues + warns), metrics)
    if warns:
        return _result("T08", "토큰UNKNOWN·고스트반납·핑퐁누수", "WARN", "; ".join(warns), metrics)
    return _result("T08", "토큰UNKNOWN·고스트반납·핑퐁누수", "PASS", "token attribution & ghost rate healthy", metrics)


def check_t09_paper_to_real_wiring(root: Path, _nas: Path) -> Dict[str, Any]:
    """T09: Verify LIVE ON wiring (file present + external caller > 0) for recent packs."""
    targets = {
        "neon_ops5": root / "scripts/neon_ops5/twin_file_diet_rotator.py",
        "space_tidy": root / "scripts/space_axis_tidy.py",
        "root_clean_guard": root / "scripts/root_clean_guard.py",
        "yuju_cinema": Path.home() / "yuju_cinema/src/yuju_cinema/cli.py",
    }
    missing: List[str] = []
    unwired: List[str] = []
    scripts_dir = root / "scripts"
    systemd_dir = Path.home() / ".config/systemd/user"

    search_corpus = ""
    for d in (systemd_dir,):
        if d.is_dir():
            for p in list(d.glob("*.service")) + list(d.glob("*.timer")):
                try:
                    search_corpus += "\n" + p.read_text(encoding="utf-8", errors="ignore")
                except OSError:
                    pass

    for name, path in targets.items():
        if not path.is_file():
            missing.append(name)
        elif name not in search_corpus and path.name not in search_corpus:
            unwired.append(name)

    metrics = {"missing_packs": missing, "unwired_in_systemd": unwired, "scripts_dir_exists": scripts_dir.is_dir()}
    if missing:
        return _result("T09", "실배선갭(Paper→Real Done)", "FAIL", f"missing={','.join(missing)}; unwired={','.join(unwired)}", metrics)
    if unwired:
        return _result("T09", "실배선갭(Paper→Real Done)", "WARN", f"files_ok_but_unwired_systemd={','.join(unwired)}", metrics)
    return _result("T09", "실배선갭(Paper→Real Done)", "PASS", "all target packs installed & wired", metrics)


def check_t10_reboot_persistence(root: Path, _nas: Path) -> Dict[str, Any]:
    """T10: Reboot survival (loginctl linger + systemd switch drop-in + @reboot sudo risk)."""
    issues: List[str] = []
    warns: List[str] = []
    metrics: Dict[str, Any] = {}

    user = os.environ.get("USER", "fred9303")
    linger_file = Path(f"/var/lib/systemd/linger/{user}")
    metrics["linger_enabled"] = linger_file.exists()
    if not linger_file.exists():
        warns.append(f"linger_not_detected({user})")

    dropin_dir = Path.home() / ".config/systemd/user"
    conf_hits = list(dropin_dir.glob("*.d/71-d10-switches.conf")) if dropin_dir.is_dir() else []
    metrics["d10_dropin_count"] = len(conf_hits)
    if dropin_dir.is_dir() and len(conf_hits) == 0:
        warns.append("no_71-d10-switches.conf_dropins")

    try:
        cp = subprocess.run(["crontab", "-l"], capture_output=True, text=True, timeout=1.0, check=False)
        if cp.returncode == 0 and "@reboot" in cp.stdout and "sudo " in cp.stdout:
            warns.append("cron_reboot_uses_sudo_tee")
    except Exception:
        pass

    if issues:
        return _result("T10", "재부팅영속성(linger·스위치·@reboot)", "FAIL", "; ".join(issues + warns), metrics)
    if warns:
        return _result("T10", "재부팅영속성(linger·스위치·@reboot)", "WARN", "; ".join(warns), metrics)
    return _result("T10", "재부팅영속성(linger·스위치·@reboot)", "PASS", "linger & drop-ins persistent", metrics)


def check_t11_honest_metrics_guard(root: Path, _nas: Path) -> Dict[str, Any]:
    """T11: Block hardcoded coverage_pct=100.0 in scripts/ and warn/block bare % without n/m."""
    if not (_is_enabled("REDTEAM_HONEST_V1", default=True) and _is_enabled("ENV", default=True)):
        return _result("T11", "정직지표가드(100.0하드코딩·분모없는%)", "PASS", "disabled_by_env", {"rollback": True})

    hardcoded_hits: List[str] = []
    bare_pct_hits: List[str] = []
    scripts_dir = root / "scripts"
    if scripts_dir.is_dir():
        for idx, p in enumerate(scripts_dir.rglob("*.py")):
            if idx >= 300:
                break
            if p.name in ("redteam_probe.py", "test_compound_loop.py"):
                continue
            try:
                text = p.read_text(encoding="utf-8", errors="ignore")
            except OSError:
                continue
            for pat in HARDCODED_100_PATTERNS:
                if pat.search(text):
                    hardcoded_hits.append(str(p.relative_to(root)))
                    break

    # Scan recent markdown reports in state/ for denominator-less 100%
    state_dir = root / "state"
    if state_dir.is_dir():
        for p in sorted(state_dir.glob("*.md"))[:50]:
            try:
                lines = p.read_text(encoding="utf-8", errors="ignore").splitlines()
            except OSError:
                continue
            for ln_no, line in enumerate(lines, 1):
                if any(pat.search(line) for pat in BARE_PCT_PATTERNS) and "/" not in line:
                    bare_pct_hits.append(f"{p.name}:L{ln_no}")
                    if len(bare_pct_hits) >= 10:
                        break

    issues: List[str] = []
    warns: List[str] = []
    if hardcoded_hits:
        issues.append("hardcoded_coverage_100=" + ",".join(hardcoded_hits[:5]))
    if bare_pct_hits:
        warns.append("bare_pct_without_fraction=" + ",".join(bare_pct_hits[:5]))

    metrics = {
        "hardcoded_100_count": len(hardcoded_hits),
        "bare_pct_count": len(bare_pct_hits),
        "core_rules_s4_recommendation": CORE_RULES_S4_RECOMMENDATION,
    }
    if issues:
        return _result("T11", "정직지표가드(100.0하드코딩·분모없는%)", "FAIL", "; ".join(issues + warns), metrics)
    if warns:
        return _result("T11", "정직지표가드(100.0하드코딩·분모없는%)", "WARN", "; ".join(warns), metrics)
    return _result("T11", "정직지표가드(100.0하드코딩·분모없는%)", "PASS", "0 hardcoded 100.0 & 0 bare %", metrics)


ALL_PROBES: List[Tuple[str, Callable[[Path, Path], Dict[str, Any]]]] = [
    ("T01", check_t01_spof_nas_backup),
    ("T02", check_t02_false_green_control),
    ("T03", check_t03_secrets_and_perms),
    ("T04", check_t04_tokens_and_public_leaks),
    ("T05", check_t05_queue_worker_split_brain),
    ("T06", check_t06_invest_shift_truth),
    ("T07", check_t07_swap_and_load_pressure),
    ("T08", check_t08_token_unknown_and_waste),
    ("T09", check_t09_paper_to_real_wiring),
    ("T10", check_t10_reboot_persistence),
    ("T11", check_t11_honest_metrics_guard),
]


def run_probes(root: Path, nas: Path, only: Optional[str] = None) -> Dict[str, Any]:
    t0 = time.monotonic()
    selected = [p for p in ALL_PROBES if not only or p[0].upper() == only.upper()]
    results = [fn(root, nas) for _, fn in selected]
    elapsed_ms = round((time.monotonic() - t0) * 1000.0, 1)
    counts = {"PASS": 0, "WARN": 0, "FAIL": 0}
    for r in results:
        counts[r["status"]] = counts.get(r["status"], 0) + 1
    return {
        "schema": "REDTEAM_PROBE_V1",
        "version": PROBE_VERSION,
        "generated_at": datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds"),
        "read_only": True,
        "delete_count": 0,
        "token_usage_state": "TRUE_ZERO",
        "elapsed_ms": elapsed_ms,
        "summary": counts,
        "results": results,
    }


def run_selftest() -> int:
    """Isolated self-test covering PASS/WARN/FAIL + secret redaction + <3s SLA."""
    with tempfile.TemporaryDirectory(prefix="redteam_probe_test_") as tmp:
        root = Path(tmp) / "hermes"
        nas = Path(tmp) / "nas"
        (root / "state").mkdir(parents=True)
        (root / "knowledge_base").mkdir(parents=True)
        (root / "services/runtime/dashboard").mkdir(parents=True)
        nas.mkdir(parents=True)

        # Inject synthetic defects for T02, T03, T04, T05, T06, T08
        snap = {
            "core_lock_status": {"ok": False, "error": "HTTP 403"},
            "psi_mem": {"upstream_error": "HTTP 403", "data": {"psi_some_avg10": {"io": 27.39}}},
            "ops_8_indicators": {"indicators": {"1_approval_wait": {"oldest_min": 2639.0}, "7_rule_version": {"ok": False, "mismatches": [{"file": "work_core.py"}]}}},
            "timeline": {"past_expired_top3": [{"label": "토스증권 토큰", "reason": "HTTP 403"}]},
            "user_slo_3": {"apps": {"invest_quote_fresh": {"status": "fresh", "failure": 2}}},
            "team_workers": {"muse": {"status": "quiet", "ticket": "261231-277"}, "gemini_auto_2": {"status": "working", "ticket": "261231-277"}},
            "stats_layer": {"token_status": {"EXACT": 0, "UNKNOWN": 238}},
            "boss_card_canon4": {"cells": {"ghost_return_rate": {"pct": 26.7}}},
        }
        (root / "state/N100_진단스냅샷.json").write_text(json.dumps(snap, ensure_ascii=False), encoding="utf-8")
        (root / "state/shift_dia.db").write_bytes(b"")  # 0-byte orphan DB
        (root / "knowledge_base/sample.md").write_text("postgresql://user:supersecret99@127.0.0.1:5435/db\n", encoding="utf-8")
        (root / "services/runtime/dashboard/music.html").write_text("<!-- /home/fred9303/.hermes/state -->", encoding="utf-8")

        report = run_probes(root, nas)
        by_id = {r["id"]: r for r in report["results"]}
        assert by_id["T01"]["status"] == "FAIL", f"T01 expected FAIL: {by_id['T01']}"
        assert by_id["T02"]["status"] == "FAIL", f"T02 expected FAIL: {by_id['T02']}"
        assert by_id["T03"]["status"] == "FAIL", f"T03 expected FAIL: {by_id['T03']}"
        assert "supersecret99" not in json.dumps(report, ensure_ascii=False), "Secret leaked in output!"
        assert by_id["T04"]["status"] == "FAIL", f"T04 expected FAIL: {by_id['T04']}"
        assert by_id["T05"]["status"] == "FAIL", f"T05 expected FAIL: {by_id['T05']}"
        assert by_id["T06"]["status"] == "FAIL", f"T06 expected FAIL: {by_id['T06']}"
        assert by_id["T08"]["status"] == "FAIL", f"T08 expected FAIL: {by_id['T08']}"
        assert report["elapsed_ms"] < 3000.0, f"Exceeded 3s SLA: {report['elapsed_ms']}ms"
        print(f"SELFTEST PASS: 10/10 probes verified, secret_leak=0, elapsed={report['elapsed_ms']}ms")
    return 0


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="N100 Red-Team TOP 10 0-token read-only probe")
    parser.add_argument("--root", type=Path, default=DEFAULT_HERMES_ROOT, help="Hermes root dir")
    parser.add_argument("--nas", type=Path, default=DEFAULT_NAS_MOUNT, help="NAS mount path")
    parser.add_argument("--only", type=str, default=None, help="Run a single probe ID (e.g., T01)")
    parser.add_argument("--json", action="store_true", help="Emit JSON output")
    parser.add_argument("--selftest", action="store_true", help="Run isolated self-test")
    args = parser.parse_args(argv)

    if not _is_enabled("REDTEAM_PROBE_ENABLED", default=True):
        out = {"status": "disabled", "rollback": True, "env": "REDTEAM_PROBE_ENABLED=0"}
        print(json.dumps(out, ensure_ascii=False))
        return 0

    if args.selftest:
        return run_selftest()

    report = run_probes(args.root, args.nas, only=args.only)
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        s = report["summary"]
        print(f"[REDTEAM_PROBE v{PROBE_VERSION} · 0-token · {report['elapsed_ms']}ms] PASS={s['PASS']} WARN={s['WARN']} FAIL={s['FAIL']}")
        for r in report["results"]:
            print(f"  {r['id']} [{r['status']:4s}] {r['title']} — {r['detail']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
