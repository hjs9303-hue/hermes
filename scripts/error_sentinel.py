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

# ════════════════════════════════════════════════════════════════════════════
# 261227-LASTSHOT-4-MOD3: 서브모듈 재내보내기 (error_sentinel_modules/)
#   · 호출처·시그니처·전역 이름 100% 동일 — 이 파일은 진입점(Facade)이다
#   · 롤백: ~/.hermes/backups/lastshot_4_mod3_261227/ 원본 복원
# ════════════════════════════════════════════════════════════════════════════
from error_sentinel_modules.common import (
    HERMES_HOME, ERRORS_LOG, STATE_FILE, REPORT_FILE, TELEGRAM_ALERT_SCRIPT,
    RECURRING_THRESHOLD, ALERT_COOLDOWN_SEC, UNIT_ALERT_COOLDOWN_SEC, ALERT_HISTORY_FILE,
    JOURNAL_DIGEST_SCRIPT, JOURNAL_DIGEST_STATE, JOURNAL_ACTIONS_STATE,
    JOURNAL_DIGEST_MAX_AGE_SEC, JOURNAL_ALERT_DEDUP_SEC,
    STABLE_PATTERNS, NON_ACTIONABLE_PATTERNS,
    TRACE_CHRONIC_ENABLED, ERROR_TO_GATE_LOOP_V1, TRACE_STATE_FILE,
    GATE_ROLLOUT_POLICY_FILE, GATE_ROLLOUT_STATE_FILE, UI_DYNAMIC_GATE_FILE, N100_BIBLE_FILE,
    TRACE_LOG_PATHS, TRACE_WINDOW_S, TRACE_PROMOTE_COUNT, QUEUE_DIR, QUEUE_OPEN_DIRS,
)
from error_sentinel_modules.unit_heal import (
    refresh_runtime_manifest, attempt_auto_heal_unit, check_and_heal_failed_units,
    _should_skip_auto_heal, check_storage_anomalies, check_and_heal_cron_failures,
    _parse_crontab_jobs, _is_cron_log_stale, _estimate_max_age, _extract_job_name,
    _record_heal_audit, check_and_heal_telegram_conflicts, _tg_core,
    _get_webhook_info, _delete_webhook,
)
from error_sentinel_modules.log_scan import (
    normalize_error_line, scan_error_log, send_alert, load_alert_history,
    save_alert_history, should_alert, all_units_in_cooldown,
    collect_journal_digest, journal_new_action_patterns, _journal_selftest,
)
from error_sentinel_modules.trace_chronic import (
    _tb_read_block, _tb_extract_events, _tb_event_sig, _tb_header_ts,
    _find_trace_ticket, _atomic_write_json, _ensure_gate_policy, _register_ui_dynamic_gate,
    _append_pgvector_prescription, _link_chronic_to_gate_loop, _write_trace_ticket,
    chronic_traceback_digest,
)
from error_sentinel_modules.p0_guard import backup_p0_guard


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
