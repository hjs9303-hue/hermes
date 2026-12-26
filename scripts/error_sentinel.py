#!/usr/bin/env python3
"""
error_sentinel.py - Proactive Recurring Error Detector & Alerting Sentinel.

Features:
1. Inspects systemd user failed units (`systemctl --user list-units --failed`).
2. Scans ~/.hermes/logs/errors.log for new error entries using offset checkpointing.
3. Groups and counts recurring error patterns (normalizes timestamps, session IDs, threads).
4. Emits structured report to ~/.hermes/runtime/reports/error_sentinel_latest.json.
5. If recurring errors (>= 3 occurrences) or failed units exist:
   Dispatches alert via send_telegram_alert.py if configured.
6. 261225-P1-IMMUNITY-3PARTS: ~/.hermes/state/journal_error_digest.json (journalctl 오류 0토큰 수거,
   scripts/immunity/journal_error_digest.py)을 보고·알림에 결속한다. 2시간 넘게 낡았으면 서브프로세스로
   갱신한다. 새 패턴 지문은 24시간에 한 번만 알린다. JOURNAL_SENTINEL_HOOK_V1=0 1초 롤백.
"""

import hashlib
import json
import os
import re
import subprocess
import sys
import time
from collections import Counter
from pathlib import Path

HERMES_HOME = Path(os.environ.get("HERMES_HOME", Path.home() / ".hermes"))
ERRORS_LOG = HERMES_HOME / "logs" / "errors.log"
STATE_FILE = HERMES_HOME / "runtime" / "state" / "error_sentinel_state.json"
REPORT_FILE = HERMES_HOME / "runtime" / "reports" / "error_sentinel_latest.json"
TELEGRAM_ALERT_SCRIPT = HERMES_HOME / "scripts" / "send_telegram_alert.py"

RECURRING_THRESHOLD = 3
ALERT_COOLDOWN_SEC = 600  # 10분 동일 알림 쿨다운
# 동일 failed unit이 heal되지 않고 반복 감지될 때 알람 간격을 넓힌다.
# sentinel 30분 주기 × 10분 쿨다운 = 매번 알람 폭주 방지용.
UNIT_ALERT_COOLDOWN_SEC = 7200  # 2시간: 같은 unit의 unhealed 알람 간격
ALERT_HISTORY_FILE = HERMES_HOME / "runtime" / "state" / "error_sentinel_alerts.json"
# 261225-P1-IMMUNITY-3PARTS: journalctl 오류 0토큰 수거 결속
JOURNAL_DIGEST_SCRIPT = HERMES_HOME / "scripts" / "immunity" / "journal_error_digest.py"
JOURNAL_DIGEST_STATE = HERMES_HOME / "state" / "journal_error_digest.json"
JOURNAL_ACTIONS_STATE = HERMES_HOME / "state" / "journal_error_actions.json"
JOURNAL_DIGEST_MAX_AGE_SEC = 2 * 3600
JOURNAL_ALERT_DEDUP_SEC = 24 * 3600


def refresh_runtime_manifest() -> dict:
    """Refresh existing read-only topology evidence on the sentinel's schedule.

    The manifest is consumed by the control-plane projection.  It is evidence,
    not recovery state: a refresh failure must never hide sentinel findings or
    trigger a service mutation.
    """
    try:
        from scripts.runtime_manifest import build_manifest, write_manifest
        path = write_manifest(build_manifest())
        return {"status": "updated", "path": str(path)}
    except Exception as exc:
        return {"status": "unavailable", "detail": str(exc)[:240]}


def attempt_auto_heal_unit(unit: str, env: dict) -> bool:
    """Attempt to reset-failed and restart a failed systemd unit."""
    try:
        subprocess.run(["systemctl", "--user", "reset-failed", unit], env=env, capture_output=True, timeout=10)
        subprocess.run(["systemctl", "--user", "restart", unit], env=env, capture_output=True, timeout=25)
        time.sleep(1)
        res = subprocess.run(["systemctl", "--user", "is-active", unit], capture_output=True, text=True, env=env, timeout=60)
        return res.stdout.strip() == "active"
    except Exception:
        return False


def check_and_heal_failed_units() -> tuple[list[str], list[str]]:
    """Check failed systemd units and attempt auto-heal.
    
    Returns (unhealed_units, healed_units).
    """
    uid = os.getuid()
    env = os.environ.copy()
    env.setdefault("XDG_RUNTIME_DIR", f"/run/user/{uid}")
    env.setdefault("DBUS_SESSION_BUS_ADDRESS", f"unix:path=/run/user/{uid}/bus")

    try:
        res = subprocess.run(
            ["systemctl", "--user", "list-units", "--failed", "--no-legend"],
            capture_output=True, text=True, timeout=10, env=env
        )
        failed_units = []
        for line in res.stdout.splitlines():
            line = line.strip()
            if not line:
                continue
            parts = line.split()
            if len(parts) >= 1:
                unit_name = parts[1] if parts[0] == "●" else parts[0]
                failed_units.append(unit_name)

        if not failed_units:
            return [], []

        # Attempt auto-heal for each failed unit
        healed = []
        unhealed = []
        
        for unit in failed_units:
            # Skip certain units that shouldn't be auto-restarted
            if _should_skip_auto_heal(unit):
                unhealed.append(unit)
                continue
                
            if attempt_auto_heal_unit(unit, env):
                healed.append(unit)
                _record_heal_audit(unit, "success")
            else:
                unhealed.append(unit)
                _record_heal_audit(unit, "failed")

        return unhealed, healed
    except Exception as exc:
        return [f"systemctl_check_failed: {exc}"], []


def _should_skip_auto_heal(unit: str) -> bool:
    """Units that should NOT be auto-healed (require manual intervention)."""
    skip_patterns = [
        "hermes-gateway.service",      # 7개 봇 공용 - 신중하게 재시작 필요
        "hermes-postgres.service",     # DB 컨테이너 - 데이터 무결성 우선
        "hermes-llm-proxy.service",    # 프록시 - 연결 중인 요청 영향
    ]
    # 261221 branchC: timer oneshot auto-heal repeats failure+alerts, exclude
    import os as _os
    if unit.endswith(".service") and _os.path.exists(
            _os.path.expanduser(f"~/.config/systemd/user/{unit[:-8]}.timer")):
        return True
    return any(pattern in unit for pattern in skip_patterns)


# [DEDUP R5 2026-12-23] old shadowed _record_heal_audit (active def is L343):
# def _record_heal_audit(unit: str, result: str) -> None:
#     """Record auto-heal attempt to audit log."""
#     try:
#         import datetime
#         audit_entry = {
#             "timestamp": datetime.datetime.now(datetime.timezone.utc).isoformat(),
#             "event_type": "auto_heal",
#             "unit": unit,
#             "result": result,
#             "source": "error_sentinel"
#         }
#         audit_dir = HERMES_HOME / "runtime" / "audit"
#         audit_dir.mkdir(parents=True, exist_ok=True)
#         audit_file = audit_dir / "auto_heal_log.jsonl"
#         with open(audit_file, "a", encoding="utf-8") as f:
#             f.write(json.dumps(audit_entry, ensure_ascii=False) + "\n")
#     except Exception:
#         pass  # Audit logging failure shouldn't break sentinel


def check_storage_anomalies() -> list[str]:
    """Check NAS mount status and root disk space."""
    anomalies = []
    # 1. NAS mount check
    nas_path = Path("/mnt/nas_10tb")
    if not (nas_path.exists() and os.path.ismount(nas_path)):
        anomalies.append("10TB NAS 마운트 해제됨 (/mnt/nas_10tb)")

    # 2. Root disk space check (> 85%)
    try:
        import shutil
        du = shutil.disk_usage("/")
        pct = (du.used / du.total) * 100
        if pct > 85.0:
            anomalies.append(f"로컬 SSD 용량 부족 ({pct:.1f}% 사용 중, 여유 {round(du.free / (1024**3), 1)}GB)")
    except Exception as exc:
        anomalies.append(f"디스크 용량 확인 실패: {exc}")

    # 3. NAS 용량은 5분 점검(nas_check)이 단독으로 맡는다.
    #    여기서 또 재면 같은 경고가 두 길로 나간다(2026-12-14 하나로 이음).
    #    이쪽은 마운트 해제와 서버 용량만 본다.

    return anomalies


def check_and_heal_cron_failures(env: dict) -> tuple[list[str], list[str]]:
    """Check failed systemd timers and stale cron job logs, attempt auto-heal.
    
    Returns (unhealed_items, healed_items).
    """
    healed = []
    unhealed = []
    
    try:
        # 1. Check failed systemd timer units
        res = subprocess.run(
            ["systemctl", "--user", "list-units", "--type=timer", "--failed", "--no-legend"],
            capture_output=True, text=True, timeout=10, env=env
        )
        failed_timers = []
        for line in res.stdout.splitlines():
            line = line.strip()
            if not line:
                continue
            parts = line.split()
            if len(parts) >= 1:
                unit_name = parts[1] if parts[0] == "●" else parts[0]
                # Convert timer to service name (e.g., foo.timer -> foo.service)
                if unit_name.endswith(".timer"):
                    service_name = unit_name.replace(".timer", ".service")
                    failed_timers.append(service_name)
                else:
                    failed_timers.append(unit_name)
        
        for service in failed_timers:
            if _should_skip_auto_heal(service):
                unhealed.append(f"timer:{service}")
                continue
            if attempt_auto_heal_unit(service, env):
                healed.append(f"timer:{service}")
                _record_heal_audit(service, "success", source="timer")
            else:
                unhealed.append(f"timer:{service}")
                _record_heal_audit(service, "failed", source="timer")
        
        # 2. Check cron job log staleness (crontab entries)
        cron_jobs = _parse_crontab_jobs()
        for job in cron_jobs:
            if job.get("log_path") and Path(job["log_path"]).exists():
                is_stale = _is_cron_log_stale(job.get("schedule", ""), job["log_path"], job.get("max_age_seconds", 3600 * 6))
                if is_stale:
                    # Try to re-run the cron command
                    cmd = job.get("command")
                    if cmd:
                        try:
                            # 2026-12-13 muse2: 종료 코드를 봐야 한다. 안 보면 실패도 '고쳐짐'으로 적힌다.
                            _res = subprocess.run(cmd, shell=True, capture_output=True, timeout=120, env=env, cwd="/home/fred9303")
                            if _res.returncode == 0:
                                healed.append(f"cron:{job['name']}")
                                _record_heal_audit(job['name'], "success", source="cron")
                            else:
                                print(f"cron re-run failed rc={_res.returncode}: {job['name']}")
                                unhealed.append(f"cron:{job['name']}")
                                _record_heal_audit(job['name'], "failed", source="cron")
                        except Exception:
                            unhealed.append(f"cron:{job['name']}")
                            _record_heal_audit(job['name'], "failed", source="cron")
                    else:
                        unhealed.append(f"cron:{job['name']}")
        
    except Exception as exc:
        unhealed.append(f"cron_check_failed: {exc}")
    
    return unhealed, healed


def _parse_crontab_jobs() -> list[dict]:
    """Parse user crontab for jobs with log paths."""
    jobs = []
    try:
        res = subprocess.run(["crontab", "-l"], capture_output=True, text=True, timeout=5)
        if res.returncode != 0:
            return jobs
        
        for line in res.stdout.splitlines():
            line = line.strip()
            if not line or line.startswith("#") or line.startswith("XDG"):
                continue
            # Parse: schedule ... command >> log_path 2>&1
            # Find log path after >>
            if ">>" in line:
                parts = line.split(">>")
                if len(parts) >= 2:
                    log_part = parts[1].strip().split()[0]
                    log_path = log_part
                    # Extract command before >>
                    cmd_part = parts[0].strip()
                    # Find schedule (first 5 fields) and command
                    fields = cmd_part.split()
                    if len(fields) >= 6:
                        schedule = " ".join(fields[:5])
                        command = " ".join(fields[5:])
                        # Estimate max age based on schedule
                        max_age = _estimate_max_age(schedule)
                        # Extract job name from command
                        job_name = _extract_job_name(command)
                        jobs.append({
                            "name": job_name,
                            "schedule": schedule,
                            "command": command,
                            "log_path": log_path,
                            "max_age_seconds": max_age
                        })
    except Exception:
        pass
    return jobs


def _is_cron_log_stale(schedule: str, log_path: str, fallback_max_age: int = 3600 * 25) -> bool:
    """Check if a cron job's log is stale based on its schedule.
    
    Uses croniter to find the most recent expected execution time.
    If the log was last modified before the previous scheduled run
    (with a 2-hour grace period buffer), the job missed its execution.
    """
    try:
        log_file = Path(log_path)
        if not log_file.exists():
            return False
        log_mtime = log_file.stat().st_mtime
        
        try:
            import croniter
            import datetime
            now = datetime.datetime.now()
            cron = croniter.croniter(schedule, now)
            prev_expected = cron.get_prev(datetime.datetime)
            log_dt = datetime.datetime.fromtimestamp(log_mtime)
            # 2 hour buffer for run execution delay
            grace_period = datetime.timedelta(seconds=7200)
            return log_dt < (prev_expected - grace_period)
        except Exception:
            # Fallback to simple max_age if croniter fails or is missing
            age_seconds = time.time() - log_mtime
            return age_seconds > fallback_max_age
    except Exception:
        return False


def _estimate_max_age(schedule: str) -> int:
    """Estimate maximum expected age in seconds based on cron schedule."""
    # Simple heuristic: if schedule has */N or specific minutes, use 2x interval
    if "*/" in schedule:
        # e.g., */30 * * * *
        try:
            interval_min = int(schedule.split("*/")[1].split()[0])
            return interval_min * 60 * 3  # 3x interval as buffer
        except Exception:
            return 3600
    # Daily or specific time - use 25 hours
    return 25 * 3600


def _extract_job_name(command: str) -> str:
    """Extract a readable job name from command."""
    if "python3" in command:
        script = command.split("python3")[-1].strip().split()[0]
        return Path(script).stem
    if "bash" in command:
        script = command.split("bash")[-1].strip().split()[0]
        return Path(script).stem
    return command[:50]


def _record_heal_audit(unit: str, result: str, source: str = "systemd") -> None:
    """Record auto-heal attempt to audit log."""
    try:
        import datetime
        audit_entry = {
            "timestamp": datetime.datetime.now(datetime.timezone.utc).isoformat(),
            "event_type": "auto_heal",
            "unit": unit,
            "result": result,
            "source": f"error_sentinel_{source}"
        }
        audit_dir = HERMES_HOME / "runtime" / "audit"
        audit_dir.mkdir(parents=True, exist_ok=True)
        audit_file = audit_dir / "auto_heal_log.jsonl"
        with open(audit_file, "a", encoding="utf-8") as f:
            f.write(json.dumps(audit_entry, ensure_ascii=False) + "\n")
    except Exception as _io_exc:
        print(f"[io_warn] {_io_exc}", file=sys.stderr)


def check_and_heal_telegram_conflicts(env: dict) -> tuple[list[str], list[str]]:
    """Detect and resolve Telegram 409 conflicts for all bot tokens.
    
    Returns (unhealed_conflicts, healed_conflicts).
    """
    healed = []
    unhealed = []
    
    try:
        import urllib.request
        import urllib.parse
        
        # Find all bot .env files to get tokens
        bot_envs = list(HERMES_HOME.glob("profiles/*/.env"))
        bot_envs += list(HERMES_HOME.glob("profiles/*/config/.env"))
        
        seen_tokens = {}
        
        for env_file in bot_envs:
            try:
                token = None
                with open(env_file, "r") as f:
                    for line in f:
                        line = line.strip()
                        if line.startswith("TELEGRAM_BOT_TOKEN="):
                            token = line.split("=", 1)[1].strip()
                            break
                if not token:
                    continue
                    
                # Track which bot profiles use this token
                bot_name = env_file.parent.name
                if token not in seen_tokens:
                    seen_tokens[token] = []
                seen_tokens[token].append(bot_name)
                
                # Check webhook status for this token
                webhook_info = _get_webhook_info(token)
                if webhook_info and webhook_info.get("url"):
                    # Webhook exists - delete it to allow polling
                    if _delete_webhook(token):
                        healed.append(f"webhook_deleted:{bot_name}")
                        _record_heal_audit(f"webhook:{bot_name}", "success", source="telegram_409")
                    else:
                        unhealed.append(f"webhook_delete_failed:{bot_name}")
                        _record_heal_audit(f"webhook:{bot_name}", "failed", source="telegram_409")
                        
            except Exception as exc:
                unhealed.append(f"check_failed:{env_file}: {exc}")
        
        # Check for duplicate processes per token
        for token, bot_names in seen_tokens.items():
            if len(bot_names) > 1:
                # Multiple bots using same token - this is expected for gateway workers
                # but for independent bots, it's a conflict
                pass  # Gateway manages this, skip for now
                
    except Exception as exc:
        unhealed.append(f"telegram_conflict_check_failed: {exc}")
    
    return unhealed, healed


def _get_webhook_info(token: str) -> dict | None:
    """Get webhook info for a bot token."""
    try:
        import urllib.request
        import json
        url = f"https://api.telegram.org/bot{token}/getWebhookInfo"
        req = urllib.request.Request(url)
        with urllib.request.urlopen(req, timeout=10) as resp:
            data = json.loads(resp.read().decode())
            if data.get("ok"):
                return data.get("result", {})
    except Exception as _io_exc:
        print(f"[io_warn] {_io_exc}", file=sys.stderr)
    return None


def _delete_webhook(token: str) -> bool:
    """Delete webhook for a bot token."""
    try:
        import urllib.request
        import json
        url = f"https://api.telegram.org/bot{token}/deleteWebhook"
        req = urllib.request.Request(url, method="POST")
        with urllib.request.urlopen(req, timeout=10) as resp:
            data = json.loads(resp.read().decode())
            return data.get("ok", False)
    except Exception:
        return False


def normalize_error_line(line: str) -> str:
    """Normalize dynamic values from error lines to group identical patterns."""
    # Strip timestamp: 2026-09-13 08:31:11,123
    cleaned = re.sub(r"^\d{4}-\d{2}-\d{2}\s+\d{2}:\d{2}:\d{2}[,\.]\d{3}\s+", "", line)
    # Strip session IDs: [20260913_083111_dc7eb880] or [cron_...]
    cleaned = re.sub(r"\[(?:cron_|\d{8}_)[^\]]+\]\s*", "", cleaned)
    # Strip thread IDs: thread=hermes-gateway_0:138523550144192
    cleaned = re.sub(r"thread=[^\s]+", "thread=<tid>", cleaned)
    # Strip memory addresses: 0x7f9a...
    cleaned = re.sub(r"0x[0-9a-fA-F]+", "0x<addr>", cleaned)
    # Strip ephemeral port numbers: 127.0.0.1:\d+
    cleaned = re.sub(r"127\.0\.0\.1:\d+", "127.0.0.1:<port>", cleaned)
    # Strip elapsed seconds in tool errors: (0.74s)
    cleaned = re.sub(r"\(\d+\.\d+s\)", "(<sec>)", cleaned)
    # Strip variable numbers of tokens / numbers
    cleaned = re.sub(r"\b\d{4,}\b", "<N>", cleaned)
    return cleaned.strip()


def scan_error_log() -> tuple[Counter, int]:
    """Scan newly appended lines in errors.log since last checkpoint."""
    if not ERRORS_LOG.exists():
        return Counter(), 0

    # If current log is empty (rotated), scan the rotated .1 file instead.
    # Idempotent: scan the rotated file once per (size, mtime) signature, so a
    # midnight rotation does not re-report the same lines on every run.
    if ERRORS_LOG.stat().st_size == 0 and (HERMES_HOME / "logs" / "errors.log.1").exists():
        rotated = HERMES_HOME / "logs" / "errors.log.1"
        sig_file = HERMES_HOME / "runtime" / "state" / "error_sentinel_rotated_sig.json"
        try:
            rst = rotated.stat()
            rsig = f"{rst.st_size}:{int(rst.st_mtime)}"
        except OSError:
            rsig = ""
        prev_sig = ""
        try:
            if sig_file.exists():
                prev_sig = json.loads(sig_file.read_text()).get("sig", "")
        except Exception:
            prev_sig = ""
        if rsig and rsig == prev_sig:
            return Counter(), 0
        patterns = Counter()
        line_count = 0
        with open(rotated, "r", encoding="utf-8", errors="replace") as f:
            for line in f:
                line_count += 1
                if "WARNING" in line or "ERROR" in line or "Traceback" in line:
                    norm = normalize_error_line(line)
                    if norm:
                        patterns[norm] += 1
        try:
            sig_file.parent.mkdir(parents=True, exist_ok=True)
            sig_file.write_text(json.dumps({"sig": rsig, "at": time.time()}))
        except Exception:
            pass
        STATE_FILE.write_text(json.dumps({
            "offset": 0,
            "last_checked_at": time.time(),
            "lines_scanned": line_count
        }, indent=2))
        return patterns, line_count

    STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
    last_offset = 0
    if STATE_FILE.exists():
        try:
            state = json.loads(STATE_FILE.read_text())
            last_offset = state.get("offset", 0)
        except Exception:
            last_offset = 0

    current_size = ERRORS_LOG.stat().st_size
    if current_size < last_offset:
        # File rotated or truncated
        last_offset = 0

    patterns = Counter()
    line_count = 0

    with open(ERRORS_LOG, "r", encoding="utf-8", errors="replace") as f:
        f.seek(last_offset)
        for line in f:
            line_count += 1
            if "WARNING" in line or "ERROR" in line or "Traceback" in line:
                norm = normalize_error_line(line)
                if norm:
                    patterns[norm] += 1
        new_offset = f.tell()

    # Save new offset
    STATE_FILE.write_text(json.dumps({
        "offset": new_offset,
        "last_checked_at": time.time(),
        "lines_scanned": line_count
    }, indent=2))

    return patterns, line_count


def send_alert(message: str) -> bool:
    """Send alert via send_telegram_alert.py if available."""
    if not TELEGRAM_ALERT_SCRIPT.exists():
        return False
    try:
        result = subprocess.run(
            [sys.executable, str(TELEGRAM_ALERT_SCRIPT), message],
            capture_output=True, text=True, timeout=15
        )
        return result.returncode == 0
    except Exception:
        return False


def load_alert_history() -> dict:
    if ALERT_HISTORY_FILE.exists():
        try:
            return json.loads(ALERT_HISTORY_FILE.read_text())
        except Exception:
            pass
    return {}

def save_alert_history(hist: dict) -> None:
    ALERT_HISTORY_FILE.parent.mkdir(parents=True, exist_ok=True)
    ALERT_HISTORY_FILE.write_text(json.dumps(hist, indent=2))

def should_alert(pattern_key: str, count: int) -> bool:
    """쿨타임 내 동일 패턴은 알림 억제"""
    hist = load_alert_history()
    last = hist.get(pattern_key, 0)
    if time.time() - last < ALERT_COOLDOWN_SEC:
        return False
    hist[pattern_key] = time.time()
    save_alert_history(hist)
    return True


def all_units_in_cooldown(units: list[str]) -> bool:
    """모든 failed unit이 개별 unit 쿨다운 중이면 True 반환.

    서비스 조합이 바뀌어도 개별 unit 기준으로 알람 폭주를 억제한다.
    한 unit이라도 쿨다운 밖이면 False → 알람 발송 허용.
    """
    if not units:
        return False
    hist = load_alert_history()
    now = time.time()
    all_cooled = True
    for unit in units:
        key = f"unit:{unit}"
        last = hist.get(key, 0)
        if now - last >= UNIT_ALERT_COOLDOWN_SEC:
            all_cooled = False
            hist[key] = now
    if not all_cooled:
        save_alert_history(hist)
    return all_cooled

# Known stable/expected patterns that don't need alerting
STABLE_PATTERNS = [
    "stable prompt compacted",
]

# A fallback entry that already failed in the same model turn is diagnostic
# noise, not an independent outage. Keep it in the report, but do not let it
# amplify a service-failure alert.
NON_ACTIONABLE_PATTERNS = [
    "Fallback skip: chain entry ",
]


# =====================================================================
# 261225-P1-CHRONIC-5PACK-FIX: 반복 Traceback 지문 중복 제거 (trace_hash + chronic_key)
#   - errors.log / gateway.log 의 Traceback 체인(원인 -> 결과)을 한 사건으로 묶는다.
#   - trace_hash = sha1(예외타입 + 상위 3프레임)[:12]  (타임스탬프·라인번호·PID·0x주소 제거)
#   - chronic_key = sha1("hermes-log|" + 예외타입 + "|" + trace_hash)[:12]
#   - 24시간 안에 3회 이상이면 대표 샘플 1건만 담은 P1 티켓을 딱 1건 만든다.
#     이미 같은 chronic_key 티켓이 열려 있으면 새로 만들지 않고 count/last_seen 만 갱신.
#   - TRACE_CHRONIC_ENABLED=0 으로 1초 롤백.
# =====================================================================
TRACE_CHRONIC_ENABLED = os.environ.get("TRACE_CHRONIC_ENABLED", "1") != "0"
ERROR_TO_GATE_LOOP_V1 = os.environ.get("ERROR_TO_GATE_LOOP_V1", "1") != "0"
TRACE_STATE_FILE = HERMES_HOME / "state" / "traceback_chronic.json"
GATE_ROLLOUT_POLICY_FILE = HERMES_HOME / "state" / "gate_rollout_policy.json"
GATE_ROLLOUT_STATE_FILE = HERMES_HOME / "state" / "gate_rollout_state.json"
UI_DYNAMIC_GATE_FILE = HERMES_HOME / "policy_gate" / "ui_dynamic_gate.json"
N100_BIBLE_FILE = HERMES_HOME / "docs" / "N100_BIBLE.md"
TRACE_LOG_PATHS = [HERMES_HOME / "logs" / "errors.log", HERMES_HOME / "logs" / "gateway.log"]
TRACE_WINDOW_S = 24 * 3600
TRACE_PROMOTE_COUNT = 3
QUEUE_DIR = HERMES_HOME / "local_queue" / "백로그_큐"
QUEUE_OPEN_DIRS = [QUEUE_DIR / "대기", QUEUE_DIR / "진행중", QUEUE_DIR / "보류"]


def _tb_read_block(lines, start):
    j = start + 1
    while j < len(lines):
        l = lines[j]
        if l.strip() and not l[0].isspace() and not l.startswith(("Traceback", "The above exception", "During handling")):
            j += 1
            break
        j += 1
    return lines[start:j], j


def _tb_extract_events(text):
    lines = text.splitlines()
    events = []
    i = 0
    while i < len(lines):
        if lines[i].startswith("Traceback (most recent call last)"):
            hdr = ""
            k = i - 1
            while k >= 0 and not lines[k].strip():
                k -= 1
            if k >= 0 and re.match(r"\d{4}-\d{2}-\d{2} ", lines[k]):
                hdr = lines[k]
            block, j = _tb_read_block(lines, i)
            chain = [block]
            while True:
                k2 = j
                while k2 < len(lines) and not lines[k2].strip():
                    k2 += 1
                if k2 < len(lines) and (lines[k2].startswith("The above exception") or lines[k2].startswith("During handling")):
                    k2 += 1
                    while k2 < len(lines) and not lines[k2].strip():
                        k2 += 1
                    if k2 < len(lines) and lines[k2].startswith("Traceback (most recent call last)"):
                        b2, j2 = _tb_read_block(lines, k2)
                        chain.append(b2)
                        j = j2
                        continue
                break
            events.append({"header": hdr, "chain": chain})
            i = j
        else:
            i += 1
    return events


def _tb_event_sig(block_lines):
    frames = []
    for l in block_lines:
        if l.strip().startswith("File "):
            m = re.search(r'File "([^"]+)", line \d+, in (.+)$', l.strip())
            if m:
                frames.append("%s:%s" % (os.path.basename(m.group(1)), m.group(2).strip()))
    exc_line = ""
    for l in reversed(block_lines):
        s = l.strip()
        if l and not l[0].isspace() and not s.startswith(("Traceback", "The above exception", "During handling")):
            exc_line = s
            break
    exc_type = re.split(r"[:(]", exc_line)[0].strip() if exc_line else "UnknownError"
    msg = exc_line.split(":", 1)[1].strip() if ":" in exc_line else ""
    msg_n = re.sub(r"0x[0-9a-fA-F]+", "0x<addr>", msg)
    msg_n = re.sub(r"\b\d+\b", "N", msg_n)[:160]
    top3 = frames[:3]
    trace_hash = hashlib.sha1((exc_type + "|" + "|".join(top3)).encode("utf-8")).hexdigest()[:12]
    return trace_hash, exc_type, top3, msg_n


def _tb_header_ts(hdr):
    m = re.match(r"(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2})", hdr or "")
    if not m:
        return None
    try:
        return time.mktime(time.strptime(m.group(1), "%Y-%m-%d %H:%M:%S"))
    except Exception:
        return None


def _find_trace_ticket(chronic_key):
    """열린 큐(대기/진행중/보류)와 최근 72시간 완료분에서 같은 chronic_key 티켓을 찾는다."""
    needle = "chronic_key: \"%s\"" % chronic_key
    candidates = []
    for base in QUEUE_OPEN_DIRS:
        if base.is_dir():
            try:
                candidates.extend(base.rglob("*.md"))
            except OSError:
                pass
    done = QUEUE_DIR / "완료"
    if done.is_dir():
        cutoff = time.time() - 72 * 3600
        try:
            for p in done.rglob("*.md"):
                try:
                    if p.stat().st_mtime >= cutoff:
                        candidates.append(p)
                except OSError:
                    pass
        except OSError:
            pass
    for p in candidates:
        try:
            if p.stat().st_size > 200000:
                continue
            txt = p.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        if needle in txt or ("chronic_key: %s" % chronic_key) in txt:
            return p
    return None


def _atomic_write_json(path: Path, data) -> bool:
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(path.name + ".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp, path)
        return True
    except OSError:
        return False


def _ensure_gate_policy(chronic_key: str | None = None,
                        policy_path: Path | None = None,
                        state_path: Path | None = None) -> dict:
    """state/gate_rollout_policy.json(observe_only 2사이클) 및 gate_rollout_state.json 후보 규칙 보장."""
    pol_p = policy_path or GATE_ROLLOUT_POLICY_FILE
    st_p = state_path or GATE_ROLLOUT_STATE_FILE
    now_s = time.strftime("%Y-%m-%dT%H:%M:%S+09:00")
    try:
        pol = json.loads(pol_p.read_text(encoding="utf-8"))
        if not isinstance(pol, dict):
            pol = {}
    except Exception:
        pol = {}
    changed = False
    defaults = {
        "default_mode": "observe_only",
        "min_clean_cycles_before_hard_fail": 2,
        "allow_cross_ticket_block": False,
        "demote_pass_rate_floor": 0.2,
        "rollout_history_window": 20,
        "demote_min_samples": 10,
    }
    for k, v in defaults.items():
        if k not in pol:
            pol[k] = v
            changed = True
    if not isinstance(pol.get("observe_only"), dict):
        pol["observe_only"] = {"cycles": int(pol.get("min_clean_cycles_before_hard_fail") or 2), "status": "pending"}
        changed = True
    if changed or not pol_p.exists():
        pol["updated_at"] = now_s
        _atomic_write_json(pol_p, pol)

    rule_id = f"SENTINEL-{chronic_key}" if chronic_key else None
    rule_added = False
    if rule_id:
        try:
            st = json.loads(st_p.read_text(encoding="utf-8"))
            if not isinstance(st, dict):
                st = {}
        except Exception:
            st = {}
        rules = st.setdefault("rules", {})
        if rule_id not in rules:
            rules[rule_id] = {
                "mode": str(pol.get("default_mode") or "observe_only"),
                "legacy": False,
                "clean_cycles": 0,
                "cycles": 0,
                "hits": 0,
                "history": [],
                "introduced_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
                "source": "error_sentinel",
                "chronic_key": chronic_key,
            }
            st["updated_at"] = time.strftime("%Y-%m-%dT%H:%M:%S%z")
            _atomic_write_json(st_p, st)
            rule_added = True
    return {"ok": True, "policy_updated": changed, "rule_id": rule_id, "rule_added": rule_added}


def _register_ui_dynamic_gate(chronic_key: str | None = None,
                              rec: dict | None = None,
                              gate_path: Path | None = None) -> dict:
    """policy_gate/ui_dynamic_gate.json 에 chronic_key observe_only 후보 규칙을 중복 없이 등록."""
    gp = gate_path or UI_DYNAMIC_GATE_FILE
    try:
        items = json.loads(gp.read_text(encoding="utf-8"))
        if not isinstance(items, list):
            items = []
    except Exception:
        items = []
    rule_id = f"SENTINEL-{chronic_key}" if chronic_key else "SENTINEL-AUTO"
    for it in items:
        if isinstance(it, dict) and (
            it.get("id") == rule_id or (chronic_key and it.get("chronic_key") == chronic_key)
        ):
            return {"ok": True, "registered": False, "rule_id": rule_id, "reason": "exists"}
    r = rec if isinstance(rec, dict) else {}
    exc_type = str(r.get("exc_type") or "UnknownError")
    frames = r.get("frames") if isinstance(r.get("frames"), list) else []
    entry = {
        "id": rule_id,
        "chronic_key": chronic_key or "",
        "type": "observe_only",
        "min_clean_cycles": 2,
        "condition": "chronic_key_detected",
        "exc_type": exc_type,
        "frames": [str(f) for f in frames[:3]],
        "action": "monitor",
        "created_at": time.strftime("%Y-%m-%dT%H:%M:%S+09:00"),
    }
    items.append(entry)
    wrote = _atomic_write_json(gp, items)
    return {"ok": wrote, "registered": wrote, "rule_id": rule_id}


def _append_pgvector_prescription(chronic_key: str,
                                  rec: dict | None = None,
                                  count: int = 0,
                                  bible_path: Path | None = None,
                                  enable_pgvector: bool = True) -> dict:
    """해결된/감지된 chronic_key 원인과 처방전을 N100_BIBLE.md 및 pgvector 색인에 반영한다."""
    r = rec if isinstance(rec, dict) else {}
    exc_type = str(r.get("exc_type") or "Error")
    frames = r.get("frames") if isinstance(r.get("frames"), list) else []
    msg = str(r.get("msg") or "").replace("\n", " ")[:160]
    bp = bible_path or N100_BIBLE_FILE
    bible_updated = False
    try:
        txt = bp.read_text(encoding="utf-8") if bp.exists() else ""
        if chronic_key not in txt:
            hdr = "## 11. error_sentinel 자동 처방전 색인"
            stamp = time.strftime("%Y-%m-%d %H:%M")
            line = (
                f"- `{chronic_key}` ({exc_type}, {count}회, {stamp}): "
                f"스택 `{', '.join(str(f) for f in frames[:2]) or '-'}` · "
                f"게이트 `SENTINEL-{chronic_key}` (observe_only 2사이클 → hard_fail 승격)"
            )
            if hdr not in txt:
                addition = f"\n\n{hdr}\n\n{line}\n"
            else:
                addition = f"\n{line}\n"
            bp.parent.mkdir(parents=True, exist_ok=True)
            bp.write_text(txt.rstrip() + addition, encoding="utf-8")
            bible_updated = True
    except OSError:
        bible_updated = False

    pg_ok = False
    if enable_pgvector:
        title = f"반복 오류 처방전 [{chronic_key}] {exc_type}"
        content = (
            f"chronic_key: {chronic_key}\n"
            f"exc_type: {exc_type}\n"
            f"count_24h: {count}\n"
            f"frames: {', '.join(str(f) for f in frames[:3])}\n"
            f"message: {msg}\n"
            f"gate_rule: SENTINEL-{chronic_key} (observe_only 2사이클 -> hard_fail)"
        )
        meta = {
            "chronic_key": chronic_key,
            "exc_type": exc_type,
            "rule_id": f"SENTINEL-{chronic_key}",
            "mode": "observe_only",
            "count": int(count or 0),
        }
        try:
            scripts_dir = str(HERMES_HOME / "scripts")
            if scripts_dir not in sys.path:
                sys.path.insert(0, scripts_dir)
            import pgvector_hybrid_search as _pg  # type: ignore
            conn = _pg.db_connect()
            try:
                _pg.upsert_document(
                    conn,
                    doc_id=f"sentinel-prescription:{chronic_key}",
                    source="error_sentinel_prescription",
                    ref_id=chronic_key,
                    title=title,
                    content=content,
                    meta=meta,
                )
                pg_ok = True
            finally:
                conn.close()
        except Exception:
            venv_py = HERMES_HOME / "venv" / "bin" / "python"
            if venv_py.exists():
                payload = json.dumps({
                    "doc_id": f"sentinel-prescription:{chronic_key}",
                    "source": "error_sentinel_prescription",
                    "ref_id": chronic_key,
                    "title": title,
                    "content": content,
                    "meta": meta,
                }, ensure_ascii=False)
                code = (
                    "import json, sys; sys.path.insert(0, sys.argv[1]); "
                    "import pgvector_hybrid_search as p; d = json.loads(sys.argv[2]); "
                    "c = p.db_connect(); "
                    "p.upsert_document(c, doc_id=d['doc_id'], source=d['source'], "
                    "ref_id=d['ref_id'], title=d['title'], content=d['content'], meta=d['meta']); "
                    "c.close()"
                )
                try:
                    res = subprocess.run(
                        [str(venv_py), "-c", code, str(HERMES_HOME / "scripts"), payload],
                        capture_output=True, text=True, timeout=15,
                    )
                    pg_ok = (res.returncode == 0)
                except Exception:
                    pg_ok = False
    return {"ok": bible_updated or pg_ok, "bible_updated": bible_updated, "pgvector_ok": pg_ok}


def _link_chronic_to_gate_loop(chronic_key: str, rec: dict | None = None, count: int = 0) -> dict:
    """chronic_key 감지 시 observe_only 게이트 후보 등록 + N100_BIBLE/pgvector 처방 반영 폐루프."""
    if not ERROR_TO_GATE_LOOP_V1:
        return {"enabled": False}
    pol_res = _ensure_gate_policy(chronic_key=chronic_key)
    dyn_res = _register_ui_dynamic_gate(chronic_key=chronic_key, rec=rec)
    rx_res = _append_pgvector_prescription(chronic_key, rec=rec, count=count)
    return {"enabled": True, "policy": pol_res, "dynamic_gate": dyn_res, "prescription": rx_res}


def _write_trace_ticket(chronic_key, trace_hash, rec, count):
    day = time.strftime("%y%m%d")
    tid = "%s-P1-TRACE-%s" % (day, chronic_key)
    wait = QUEUE_DIR / "대기"
    wait.mkdir(parents=True, exist_ok=True)
    path = wait / (tid + ".md")
    if path.exists():
        return path
    iso = time.strftime("%Y-%m-%dT%H:%M:%S+09:00")
    exc_type = rec.get("exc_type") or "Error"
    frames = rec.get("frames") or []
    msg = (rec.get("msg") or "").replace("\n", " ")[:200]
    first_seen = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(rec.get("first_seen") or time.time()))
    last_seen = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(rec.get("last_seen") or time.time()))
    body = [
        "---",
        'id: "%s"' % tid,
        'title: "반복 Traceback 자동 승격: %s (%d회/24h) [%s]"' % (exc_type, count, chronic_key),
        'status: "대기"',
        'priority: 1',
        "prio: 2",
        'priority_raw: "P1"',
        'owner: "any"',
        'ready: "true"',
        'size: "작음"',
        'created: "%s"' % iso,
        'source: "error-sentinel"',
        'chronic_key: "%s"' % chronic_key,
        'trace_hash: "%s"' % trace_hash,
        "---",
        "",
        "# 반복 Traceback 자동 승격 (%s)" % exc_type,
        "",
        "- chronic_key: `%s` · trace_hash: `%s`" % (chronic_key, trace_hash),
        "- 24시간 내 발생: %d회 · 최초 %s · 최종 %s" % (count, first_seen, last_seen),
        "- 대표 메시지: %s" % msg,
        "",
        "## 대표 스택 (상위 3프레임)",
    ]
    for f in frames:
        body.append("- `%s`" % f)
    body.extend([
        "",
        "## 할 일",
        "1. 원인 코드를 근본 수리하고 같은 trace_hash 가 다시 쌓이지 않는지 확인한다.",
        "2. 같은 chronic_key 티켓이 이미 열려 있으면 새로 만들지 않고 이 티켓의 count/last_seen 에 합산한다.",
        "3. 수리 후 errors.log · gateway.log 에서 해당 trace_hash 24시간 0건을 확인한다.",
        "",
        "## 완료 기록 양식",
        "- 원인: / 과정: / 결과: / 검증(방법·증거 자리): / 교훈·실패 모양:",
        "",
    ])
    path.write_text("\n".join(body), encoding="utf-8")
    return path


def chronic_traceback_digest():
    """errors.log·gateway.log 의 반복 Traceback 을 trace_hash+chronic_key 로 묶어 P1 단일 티켓으로 승격."""
    if not TRACE_CHRONIC_ENABLED:
        return {"enabled": False}
    try:
        state = json.loads(TRACE_STATE_FILE.read_text(encoding="utf-8"))
        if not isinstance(state, dict):
            state = {}
    except Exception:
        state = {}
    seen = state.get("seen") if isinstance(state.get("seen"), dict) else {}
    offsets = state.get("offsets") if isinstance(state.get("offsets"), dict) else {}
    tickets = state.get("tickets") if isinstance(state.get("tickets"), dict) else {}
    now = time.time()
    new_events = 0
    for lp in TRACE_LOG_PATHS:
        if not lp.exists():
            continue
        try:
            size = lp.stat().st_size
            off = int((offsets.get(lp.name) or {}).get("offset") or 0)
            if size < off:
                off = 0
            with open(lp, "r", encoding="utf-8", errors="replace") as f:
                f.seek(off)
                chunk = f.read()
                new_off = f.tell()
        except OSError:
            continue
        offsets[lp.name] = {"offset": new_off}
        for ev in _tb_extract_events(chunk):
            th, exc_type, top3, msg = _tb_event_sig(ev["chain"][-1])
            ts = _tb_header_ts(ev["header"]) or now
            if ts < now - TRACE_WINDOW_S:
                continue
            rec = seen.get(th) if isinstance(seen.get(th), dict) else {}
            times = [t for t in (rec.get("times") or []) if isinstance(t, (int, float)) and now - t < TRACE_WINDOW_S]
            times.append(ts)
            rec.update({
                "exc_type": exc_type, "frames": top3, "msg": msg,
                "first_seen": min([t for t in [rec.get("first_seen"), ts] if isinstance(t, (int, float))] or [ts]),
                "last_seen": max([t for t in [rec.get("last_seen"), ts] if isinstance(t, (int, float))] or [ts]),
                "times": times[-500:],
            })
            seen[th] = rec
            new_events += 1
    promotions = []
    open_count = 0
    for th, rec in list(seen.items()):
        times = [t for t in (rec.get("times") or []) if isinstance(t, (int, float)) and now - t < TRACE_WINDOW_S]
        rec["times"] = times
        cnt = len(times)
        if cnt < TRACE_PROMOTE_COUNT:
            continue
        exc_type = rec.get("exc_type") or "Error"
        ck = hashlib.sha1(("hermes-log|%s|%s" % (exc_type, th)).encode("utf-8")).hexdigest()[:12]
        tk = tickets.get(ck) if isinstance(tickets.get(ck), dict) else None
        tpath = None
        if tk and tk.get("path"):
            p = Path(tk["path"])
            if p.exists():
                tpath = p
        if tpath is None:
            tpath = _find_trace_ticket(ck)
        if tpath is None:
            tpath = _write_trace_ticket(ck, th, rec, cnt)
            promotions.append({"chronic_key": ck, "trace_hash": th, "count": cnt, "ticket": tpath.name})
            tickets[ck] = {"ticket_id": tpath.stem, "path": str(tpath), "trace_hash": th,
                           "count": cnt, "created": now}
        else:
            tickets[ck] = {"ticket_id": tpath.stem, "path": str(tpath), "trace_hash": th,
                           "count": cnt, "created": (tk or {}).get("created", now),
                           "gate_linked": bool((tk or {}).get("gate_linked"))}
        if ERROR_TO_GATE_LOOP_V1 and not tickets[ck].get("gate_linked"):
            try:
                link_res = _link_chronic_to_gate_loop(ck, rec=rec, count=cnt)
                tickets[ck]["gate_linked"] = bool(
                    link_res.get("policy", {}).get("ok") and link_res.get("dynamic_gate", {}).get("ok")
                )
            except Exception as _gle:
                tickets[ck]["gate_link_error"] = type(_gle).__name__
        tickets[ck]["last_seen"] = rec.get("last_seen") or now
        open_count += 1
    state = {"seen": seen, "offsets": offsets, "tickets": tickets, "updated_at": now}
    try:
        TRACE_STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
        tmp = TRACE_STATE_FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps(state, ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(tmp, TRACE_STATE_FILE)
    except OSError:
        pass
    return {"enabled": True, "new_events": new_events, "active_trace_hashes": open_count,
            "promoted": promotions}



def collect_journal_digest() -> dict:
    """journalctl 오류 0토큰 수거(digest)를 sentinel 보고에 결속한다(LLM 0회).

    - digest 가 없거나 2시간 넘게 낡았으면 script 를 서브프로세스로 1회 갱신한다.
    - 어떤 실패도 sentinel 본체를 죽이지 않는다(상태만 남김).
    """
    if os.environ.get("JOURNAL_SENTINEL_HOOK_V1") == "0":
        return {"enabled": False}
    out = {"enabled": True, "ok": False}
    try:
        st = JOURNAL_DIGEST_STATE
        age = (time.time() - st.stat().st_mtime) if st.exists() else None
        refreshed = False
        if (age is None or age > JOURNAL_DIGEST_MAX_AGE_SEC) and JOURNAL_DIGEST_SCRIPT.exists():
            try:
                r = subprocess.run([sys.executable, str(JOURNAL_DIGEST_SCRIPT), "--json", "--top", "5"],
                                   capture_output=True, text=True, timeout=150)
                refreshed = (r.returncode == 0)
            except Exception:
                refreshed = False
        if not st.exists():
            out["error"] = "digest_missing"
            return out
        d = json.loads(st.read_text(encoding="utf-8"))
        if not isinstance(d, dict) or d.get("ok") is False:
            out["error"] = str((d or {}).get("error") or "digest_error")[:200]
            return out
        pats = d.get("patterns") if isinstance(d.get("patterns"), list) else []
        out.update({
            "ok": True, "refreshed": refreshed,
            "generated_at": d.get("generated_at"), "window": d.get("window"),
            "whitelist_total": d.get("whitelist_total", 0),
            "by_signature": d.get("whitelist_by_signature") or {},
            "transient_total": d.get("transient_total", 0),
            "transient_by_kind": d.get("transient_by_kind") or {},
            "unique_patterns": d.get("unique_patterns", 0),
            "top": [{"hash": p.get("hash"), "signature": p.get("signature"), "count": p.get("count"),
                     "last_seen": p.get("last_seen"), "masked": (p.get("masked") or "")[:160]}
                    for p in pats[:5] if isinstance(p, dict)],
        })
    except Exception as exc:
        out["error"] = f"{type(exc).__name__}: {str(exc)[:160]}"
    return out


def journal_new_action_patterns(max_age_sec: float = JOURNAL_ALERT_DEDUP_SEC) -> list[dict]:
    """journal_error_actions.json 의 최근 24h 조치 후보 중 아직 알리지 않은 지문만 돌려준다."""
    import datetime as _dt
    try:
        if not JOURNAL_ACTIONS_STATE.exists():
            return []
        data = json.loads(JOURNAL_ACTIONS_STATE.read_text(encoding="utf-8"))
        actions = data.get("actions") if isinstance(data, dict) else []
        if not isinstance(actions, list):
            return []
        hist = load_alert_history()
        now = time.time()
        fresh = []
        dirty = False
        for a in actions:
            if not isinstance(a, dict):
                continue
            fp = str(a.get("fingerprint") or "")
            if not fp:
                continue
            try:
                created = _dt.datetime.fromisoformat(str(a.get("created_at"))).timestamp()
            except Exception:
                continue
            if now - created > max_age_sec:
                continue
            key = "journal:" + fp
            if now - float(hist.get(key, 0) or 0) < JOURNAL_ALERT_DEDUP_SEC:
                continue
            hist[key] = now
            dirty = True
            fresh.append(a)
        if dirty:
            save_alert_history(hist)
        return fresh
    except Exception:
        return []


def _journal_selftest() -> int:
    """journal 결속 자가검증: 임시 폴더에서 digest 소비 · 새 패턴 24h 중복 알림 차단 확인."""
    import tempfile
    global JOURNAL_DIGEST_STATE, JOURNAL_ACTIONS_STATE, ALERT_HISTORY_FILE
    old = (JOURNAL_DIGEST_STATE, JOURNAL_ACTIONS_STATE, ALERT_HISTORY_FILE)
    ok = True
    with tempfile.TemporaryDirectory(prefix="sentinel_journal_") as td:
        tdp = Path(td)
        JOURNAL_DIGEST_STATE = tdp / "journal_error_digest.json"
        JOURNAL_ACTIONS_STATE = tdp / "journal_error_actions.json"
        ALERT_HISTORY_FILE = tdp / "alerts.json"
        try:
            JOURNAL_DIGEST_STATE.write_text(json.dumps({
                "ok": True, "generated_at": "2026-12-25T20:00:00", "window": "24 hours ago",
                "whitelist_total": 3, "whitelist_by_signature": {"Traceback": 3},
                "transient_total": 2, "transient_by_kind": {"429": 2},
                "unique_patterns": 1,
                "patterns": [{"hash": "abc123", "signature": "Traceback", "count": 3,
                              "masked": "Traceback (most recent call last):"}],
            }), encoding="utf-8")
            JOURNAL_ACTIONS_STATE.write_text(json.dumps({"actions": [
                {"fingerprint": "abc123", "signature": "Traceback", "count": 3,
                 "created_at": time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime())}
            ]}), encoding="utf-8")
            d = collect_journal_digest()
            a1 = journal_new_action_patterns()
            a2 = journal_new_action_patterns()
            checks = [
                ("digest_read", d.get("ok") is True and d.get("whitelist_total") == 3 and len(d.get("top") or []) == 1),
                ("new_pattern_once", len(a1) == 1),
                ("dedup_24h", len(a2) == 0),
            ]
        except Exception as exc:
            checks = [("exception:" + type(exc).__name__, False)]
        finally:
            JOURNAL_DIGEST_STATE, JOURNAL_ACTIONS_STATE, ALERT_HISTORY_FILE = old
    for n, c in checks:
        print(("PASS " if c else "FAIL ") + n)
        ok = ok and c
    print("SENTINEL_JOURNAL_SELFTEST_" + ("OK" if ok else "FAIL"))
    return 0 if ok else 1



# ---- 261226-P1-BAK-BACKUP-GUARD: 복원시험 실패·24h 백업 지연 → P0 티켓 (15분 점검) ----
def backup_p0_guard():
    """backup_restore_tests.json 최신 결과 + backup_protection_map.json 을 보고 P0 티켓을 낸다.

    backup_restore_test.py 가 분기(1·4·7·10월)에만 돌기 때문에 그 사이 실패가 묻히지 않도록
    15분 error_sentinel 이 대신 본다. 티켓 발행은 backup_restore_test.py 의 file_p0_ticket 재사용.
    """
    try:
        import importlib.util
        spec = importlib.util.spec_from_file_location(
            "backup_restore_test_mod", os.path.join(str(HERMES_HOME), "scripts", "backup_restore_test.py"))
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
    except Exception as _e:  # noqa: BLE001
        return {"error": type(_e).__name__}
    rec_path = os.path.join(str(HERMES_HOME), "data", "backup_restore_tests.json")
    latest = {}
    try:
        with open(rec_path, encoding="utf-8") as f:
            data = json.load(f)
        for it in data.get("history", []):
            u = it.get("unit")
            if u not in latest or (it.get("at") or "") > (latest[u].get("at") or ""):
                latest[u] = it
    except Exception:  # noqa: BLE001
        data = {}
    out = {"failed": [], "stale": [], "tickets": []}
    for u, it in sorted(latest.items()):
        if not it.get("ok"):
            out["failed"].append(u)
            out["tickets"].append(mod.file_p0_ticket(
                "restore-fail:" + str(u),
                "[P0] 백업 복원시험 실패: %s" % u,
                "backup_restore_test.py 최신 복원 시험이 실패했습니다.\n- 유닛: %s\n- 기록: %s\n## 할 일\n1) 실패 원인을 확인하고 복원 가능 상태로 고친다.\n2) 다시 시험해 통과를 확인한다."
                % (u, rec_path)))
    for s in mod.backup_stale_units(24):
        out["stale"].append(s.get("unit"))
        out["tickets"].append(mod.file_p0_ticket(
            "stale:" + str(s.get("unit")),
            "[P0] 백업 24시간 지연: %s" % s.get("unit"),
            "백업 보호 지도에서 마지막 성공이 24시간을 넘긴 유닛입니다.\n- 유닛: %s · 마지막 성공: %s · 경과: %s시간\n## 할 일\n1) 해당 백업 유닛이 도는지 확인하고 한 번 돌린다.\n2) 성공 기록을 확인한다."
            % (s.get("unit"), s.get("last_success"), s.get("age_h"))))
    out["moved"], out["left"] = [len(x) for x in mod.quarantine_scripts_bak()]
    return out


def main() -> int:
    print(f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] Running Hermes Error Sentinel...")

    uid = os.getuid()
    env = os.environ.copy()
    env.setdefault("XDG_RUNTIME_DIR", f"/run/user/{uid}")
    env.setdefault("DBUS_SESSION_BUS_ADDRESS", f"unix:path=/run/user/{uid}/bus")

    # 1. Systemd checks & Auto-heal
    unhealed_units, healed_units = check_and_heal_failed_units()

    # 2. Cron/Timer checks & Auto-heal
    cron_unhealed, cron_healed = check_and_heal_cron_failures(env)

    # 3. Telegram 409 conflict checks & Auto-heal
    telegram_unhealed, telegram_healed = check_and_heal_telegram_conflicts(env)

    # Combine results
    all_healed = healed_units + cron_healed + telegram_healed
    all_unhealed = unhealed_units + cron_unhealed + telegram_unhealed

    # 4. Storage & NAS checks
    storage_anomalies = check_storage_anomalies()

    # 5. Log patterns
    patterns, lines_scanned = scan_error_log()
    try:
        traceback_digest = chronic_traceback_digest()
    except Exception as _tbe:
        traceback_digest = {"enabled": True, "error": type(_tbe).__name__}

    # 5a. 백업 복원시험 실패·24h 지연 → P0 티켓 (261226-P1-BAK-BACKUP-GUARD)
    try:
        backup_p0 = backup_p0_guard()
    except Exception as _bge:  # noqa: BLE001
        backup_p0 = {'error': type(_bge).__name__}

    # 5b. journalctl 오류 0토큰 수거(면역 digest) 결속
    journal_digest = collect_journal_digest()
    journal_new = journal_new_action_patterns() if journal_digest.get("ok") else []

    # The existing sentinel cron is the observation owner.  Refresh the
    # read-only manifest here rather than introducing a second dashboard timer.
    manifest_refresh = refresh_runtime_manifest()

    recurring_issues = [
        {"pattern": pat, "count": count}
        for pat, count in patterns.most_common()
        if count >= RECURRING_THRESHOLD
    ]

    # Filter known stable patterns
    recurring_issues = [
        item for item in recurring_issues
        if not any(sp in item["pattern"] for sp in STABLE_PATTERNS)
    ]
    informational_issues = [
        item for item in recurring_issues
        if any(sp in item["pattern"] for sp in NON_ACTIONABLE_PATTERNS)
    ]
    actionable_issues = [
        item for item in recurring_issues
        if item not in informational_issues
    ]

    # Save report
    REPORT_FILE.parent.mkdir(parents=True, exist_ok=True)
    report = {
        "timestamp": time.time(),
        "lines_scanned": lines_scanned,
        "failed_unhealed_units": all_unhealed,
        "auto_healed_units": all_healed,
        "storage_anomalies": storage_anomalies,
        "recurring_errors": actionable_issues,
        "informational_errors": informational_issues,
        "total_distinct_patterns": len(patterns),
        "runtime_manifest": manifest_refresh,
        "traceback_chronic": traceback_digest,
        "journal_digest": journal_digest,
        "backup_p0_guard": backup_p0,
        "journal_new_patterns": [
            {"hash": a.get("fingerprint"), "signature": a.get("signature"),
             "count": a.get("count"), "masked": str(a.get("masked") or "")[:160]}
            for a in journal_new
        ],
    }
    REPORT_FILE.write_text(json.dumps(report, indent=2, ensure_ascii=False))

    has_issue = bool(all_unhealed or actionable_issues or all_healed or storage_anomalies or journal_new)

    if all_healed:
        print(f"🔄 AUTO-HEALED UNITS: {', '.join(all_healed)}")
    if all_unhealed:
        print(f"🚨 UNHEALED FAILED UNITS: {', '.join(all_unhealed)}")
    if storage_anomalies:
        print(f"💾 STORAGE ANOMALIES: {', '.join(storage_anomalies)}")
    if actionable_issues:
        print(f"⚠️  RECURRING ERRORS DETECTED (>= {RECURRING_THRESHOLD} times):")
        for item in actionable_issues[:5]:
            print(f"   [{item['count']}x] {item['pattern'][:120]}")
    if journal_digest.get("enabled"):
        if journal_digest.get("ok"):
            _jsig = ", ".join("%s=%s" % kv for kv in (journal_digest.get("by_signature") or {}).items()) or "none"
            print(f"🧾 JOURNAL DIGEST: whitelist={journal_digest.get('whitelist_total')} ({_jsig}) "
                  f"transient={journal_digest.get('transient_total')} patterns={journal_digest.get('unique_patterns')} "
                  f"new={len(journal_new)}")
        else:
            print(f"🧾 JOURNAL DIGEST unavailable: {journal_digest.get('error')}")

    if not has_issue:
        print(f"✅ Healthy: 0 failed units, 0 storage issues, 0 recurring error bursts (scanned {lines_scanned} new lines).")
        return 0

    # Dispatch Alert
    alert_lines = []
    if all_healed and not all_unhealed and not actionable_issues and not storage_anomalies:
        alert_lines.append("🔄 <b>[Hermes 자가 치유 완료]</b>")
        alert_lines.append(f"• 일시 실패했던 서비스 자동 복구: <code>{', '.join(all_healed)}</code>")
    else:
        alert_lines.append("🚨 <b>[Hermes Sentinel 이상 감지]</b>")
        if storage_anomalies:
            alert_lines.append("• <b>스토리지/NAS 이상:</b>")
            for sa in storage_anomalies:
                alert_lines.append(f"  - ⚠️ {sa}")
        if all_unhealed:
            alert_lines.append(f"• <b>복구 불가 실패 서비스:</b> <code>{', '.join(all_unhealed)}</code>")
        if all_healed:
            alert_lines.append(f"• <b>자동 복구 성공 서비스:</b> <code>{', '.join(all_healed)}</code>")
        if actionable_issues:
            alert_lines.append("• <b>다발 오류 패턴:</b>")
            for item in actionable_issues[:3]:
                snip = item['pattern'].replace('\n', ' ')[:100]
                alert_lines.append(f"  - ({item['count']}회) {snip}")
        if journal_new:
            alert_lines.append("• <b>journal 새 오류 패턴(24h 최초):</b>")
            for a in journal_new[:3]:
                jsnip = str(a.get('masked') or '').replace(chr(10), ' ')[:100]
                alert_lines.append(f"  - ({a.get('signature')} x{a.get('count')}) {jsnip}")

    alert_lines.append("\n상세: <code>runtime/reports/error_sentinel_latest.json</code>")
    alert_msg = "\n".join(alert_lines)

    # Send alert only if not in cooldown for top recurring pattern
    alert_dimensions = []
    if all_unhealed:
        alert_dimensions.append("failed:" + ",".join(sorted(all_unhealed)))
    if storage_anomalies:
        alert_dimensions.extend("storage:" + item for item in sorted(storage_anomalies))
    if actionable_issues:
        alert_dimensions.extend("error:" + item["pattern"][:120] for item in actionable_issues[:3])
    if journal_new:
        alert_dimensions.extend("journal:" + str(a.get("fingerprint")) for a in journal_new[:3])
    alert_key = "|".join(alert_dimensions)
    if alert_key and not should_alert(alert_key, 1):
        print(f"Alert suppressed (cooldown): {alert_key[:160]}")
        return 0
    # Unit-level dedup: 동일 failed unit의 반복 알람을 2시간 간격으로 억제.
    # composite key가 변해도(다른 unit이 동시 실패/복구) 개별 unit 기준으로 폭주 방지.
    if all_unhealed and not actionable_issues and not storage_anomalies:
        if all_units_in_cooldown(all_unhealed):
            print(f"Alert suppressed (unit cooldown): {','.join(all_unhealed)}")
            return 0

    sent = send_alert(alert_msg)
    print(f"Alert dispatched: {sent}")
    return 1


if __name__ == "__main__":
    if "--selftest" in sys.argv:
        sys.exit(_journal_selftest())
    sys.exit(main())
