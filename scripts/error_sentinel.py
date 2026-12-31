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
    COLLECTION_ISSUES, note_collection_issue, drain_collection_issues,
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
    error_fingerprint, fingerprint_clusters, fingerprint_enabled, error_alert_dimensions,
    _fingerprint_selftest,
)
from error_sentinel_modules.trace_chronic import (
    _tb_read_block, _tb_extract_events, _tb_event_sig, _tb_header_ts,
    _find_trace_ticket, _atomic_write_json, _ensure_gate_policy, _register_ui_dynamic_gate,
    _append_pgvector_prescription, _link_chronic_to_gate_loop, _write_trace_ticket,
    chronic_traceback_digest, gate_loop_promote_cycle,
)
from error_sentinel_modules.p0_guard import backup_p0_guard

# 261228-P1-SENTINEL-UNKNOWN-STATE: 수집 실패·예외·결측을 Healthy로 표시하지 않는다.
# 상태 5종: healthy(정상 실행) / failed(실패) / unknown(미확인) / unverified(검증 불가) / resource_wait(자원대기)
# 종료 코드: 0=healthy, 1=failed, 2=unknown|unverified|resource_wait (timer_hub norm 이 rc=2 를 따로 보존)
# 롤백: SENTINEL_UNKNOWN_STATE_V1=0 (옛 이름 SENTINEL_UNKNOWN_GATE_V1=0 도 인식) 이면
#       미확인·검증불가·자원대기가 Healthy/rc=0 을 막지 않는다(상태 기록은 유지).
_SENTINEL_STATUS_KO = {"healthy": "정상 실행", "failed": "실패", "unverified": "검증 불가",
                       "resource_wait": "자원대기", "unknown": "미확인", "disabled": "꺼짐"}
_SENTINEL_STATUS_TAG = {"unknown": "UNKNOWN", "unverified": "UNVERIFIED",
                        "resource_wait": "RESOURCE_WAIT"}
_UNKNOWN_BLOCK_STATUSES = ("unknown", "unverified", "resource_wait")


def _unknown_state_enabled() -> bool:
    """1초 롤백 스위치. SENTINEL_UNKNOWN_STATE_V1=0 (옛 SENTINEL_UNKNOWN_GATE_V1=0 도 인식)."""
    for key in ("SENTINEL_UNKNOWN_STATE_V1", "SENTINEL_UNKNOWN_GATE_V1"):
        val = os.environ.get(key)
        if val is not None:
            return val != "0"
    return True


def _is_resource_wait(detail) -> bool:
    d = str(detail or "").lower()
    return any(k in d for k in ("timeout", "timed out", "resource", "lock", "busy", "429", "rate limit"))


def classify_sentinel_status(*, all_unhealed, all_healed, storage_anomalies,
                             actionable_issues, journal_new, journal_digest,
                             backup_p0, traceback_digest, manifest_refresh,
                             errors_log_exists=True, now=None,
                             collection_issues=None) -> dict:
    checks = {}
    def put(name, status, detail=""):
        checks[name] = {"status": status, "detail": str(detail or "")[:200]}
    _no_result = []
    def _lst(name, val):
        if isinstance(val, (list, tuple)):
            return list(val)
        _no_result.append(name)
        return []
    all_unhealed = _lst("units", all_unhealed)
    all_healed = _lst("units_healed", all_healed)
    storage_anomalies = _lst("storage", storage_anomalies)
    actionable_issues = _lst("recurring_errors", actionable_issues)
    journal_new = _lst("journal_new", journal_new)
    put("units", "failed" if (all_unhealed or all_healed) else "healthy",
        ",".join(map(str, all_unhealed + all_healed)))
    put("storage", "failed" if storage_anomalies else "healthy", ",".join(map(str, storage_anomalies)))
    put("recurring_errors", "failed" if actionable_issues else "healthy",
        str(len(actionable_issues)))
    put("errors_log", "healthy" if errors_log_exists else "unknown",
        "" if errors_log_exists else "errors_log_missing")
    jd = journal_digest if isinstance(journal_digest, dict) else {}
    if "enabled" not in jd:
        put("journal_digest", "unknown", "journal_digest_no_result")
    elif not jd.get("enabled"):
        put("journal_digest", "disabled")
    elif jd.get("ok") is not True or jd.get("error"):
        err = jd.get("error") or "journal_digest_unavailable"
        put("journal_digest", "resource_wait" if _is_resource_wait(err) else "unknown", err)
    elif journal_new:
        put("journal_digest", "failed", "new_patterns=%d" % len(journal_new))
    else:
        stale = False
        try:
            import datetime as _dt
            gen = _dt.datetime.fromisoformat(str(jd.get("generated_at"))).timestamp()
            stale = ((now or time.time()) - gen) > JOURNAL_DIGEST_MAX_AGE_SEC
        except Exception:
            stale = True
        put("journal_digest", "unknown" if stale else "healthy",
            "journal_digest_stale" if stale else "")
    bp = backup_p0 if isinstance(backup_p0, dict) else {}
    if bp.get("failed") or bp.get("stale"):
        put("backup_restore", "failed",
            "failed=%s stale=%s" % (bp.get("failed"), bp.get("stale")))
    elif bp.get("error") or bp.get("record_error"):
        err = bp.get("error") or bp.get("record_error")
        put("backup_restore", "resource_wait" if _is_resource_wait(err) else "unknown", err)
    elif not isinstance(bp.get("failed"), list) or not isinstance(bp.get("stale"), list):
        put("backup_restore", "unknown", "backup_guard_missing_fields")
    else:
        put("backup_restore", "healthy")
    td = traceback_digest if isinstance(traceback_digest, dict) else {}
    _gp = td.get("gate_promote") if isinstance(td.get("gate_promote"), dict) else {}
    _gle = td.get("gate_link_errors")
    if "enabled" not in td:
        put("traceback_chronic", "unknown", "traceback_no_result")
    elif td.get("error") or _gp.get("error") or _gle:
        err = td.get("error") or _gp.get("error") or ("gate_link_failed:%s" % _gle)
        put("traceback_chronic",
            "resource_wait" if _is_resource_wait(err) else "unknown", err)
    elif td.get("enabled") is False:
        put("traceback_chronic", "disabled")
    else:
        put("traceback_chronic", "healthy")
    mf = manifest_refresh if isinstance(manifest_refresh, dict) else {}
    if mf.get("status") == "updated" and not mf.get("error"):
        put("runtime_manifest", "healthy")
    else:
        err = mf.get("detail") or mf.get("error")
        if not err:
            err = ("manifest_no_result" if not mf.get("status")
                   else "manifest_unknown_status:%s" % mf.get("status"))
        put("runtime_manifest", "resource_wait" if _is_resource_wait(err) else "unknown", err)
    ci = [str(x) for x in (collection_issues or []) if str(x)]
    ci += ["%s: no_result" % n for n in _no_result]
    if ci:
        put("collection", "unverified", "; ".join(ci))
    by = {s: [n for n, c in checks.items() if c["status"] == s]
          for s in ("failed", "unknown", "unverified", "resource_wait")}
    overall = ("failed" if by["failed"] else "unknown" if by["unknown"]
               else "unverified" if by["unverified"]
               else "resource_wait" if by["resource_wait"] else "healthy")
    return {"status": overall, "status_ko": _SENTINEL_STATUS_KO[overall],
            "checks": checks, "failed_checks": by["failed"],
            "unknown_checks": by["unknown"], "unverified_checks": by["unverified"],
            "resource_wait_checks": by["resource_wait"], "collection_issues": ci}


def _sentinel_status_selftest() -> int:
    import datetime as _dt
    now = 1_800_000_000.0
    fresh = _dt.datetime.fromtimestamp(now).isoformat()
    base = dict(all_unhealed=[], all_healed=[], storage_anomalies=[], actionable_issues=[],
                journal_new=[], journal_digest={"enabled": True, "ok": True, "generated_at": fresh},
                backup_p0={"failed": [], "stale": []}, traceback_digest={"enabled": True},
                manifest_refresh={"status": "updated"}, errors_log_exists=True, now=now,
                collection_issues=[])
    cases = [
        ("healthy", {}),
        ("unknown", {"backup_p0": {"error": "FileNotFoundError"}}),
        ("unknown", {"backup_p0": {"failed": [], "stale": [], "record_error": "restore_record_empty"}}),
        ("failed", {"backup_p0": {"failed": ["u1"], "stale": []}}),
        ("failed", {"backup_p0": {"failed": [], "stale": ["u1"]}}),
        ("unknown", {"journal_digest": {"enabled": True, "ok": False, "error": "digest_missing"}}),
        ("resource_wait", {"journal_digest": {"enabled": True, "ok": False, "error": "TimeoutExpired"}}),
        ("unknown", {"journal_digest": {"enabled": True, "ok": True,
                    "generated_at": _dt.datetime.fromtimestamp(now - 99999).isoformat()}}),
        ("unknown", {"traceback_digest": {"enabled": True, "error": "OSError"}}),
        ("unknown", {"manifest_refresh": {"status": "unavailable", "detail": "boom"}}),
        ("unknown", {"errors_log_exists": False}),
        ("failed", {"all_unhealed": ["x.service"]}),
        ("unverified", {"collection_issues": ["units: systemctl_rc=1"]}),
        ("unverified", {"collection_issues": ["cron_crontab: TimeoutExpired"]}),
        ("failed", {"collection_issues": ["units: systemctl_rc=1"], "all_unhealed": ["x.service"]}),
        ("unknown", {"journal_digest": {}}),
        ("unknown", {"traceback_digest": {}}),
        ("resource_wait", {"traceback_digest": {"enabled": True,
                    "gate_promote": {"enabled": True, "error": "TimeoutExpired"}}}),
        ("unknown", {"manifest_refresh": {}}),
        ("unknown", {"manifest_refresh": {"status": "weird"}}),
        ("unknown", {"backup_p0": {"tickets": []}}),
        ("unknown", {"journal_digest": {"enabled": True, "ok": True,
                    "generated_at": fresh, "error": "collector_rc=3"}}),
    ]
    ok = True
    for want, over in cases:
        got = classify_sentinel_status(**{**base, **over})["status"]
        print("status_case want=%s got=%s %s" % (want, got, "OK" if got == want else "FAIL"))
        ok = ok and got == want
    print("SENTINEL_STATUS_SELFTEST_" + ("OK" if ok else "FAIL") + " %d/%d" % (len(cases), len(cases)))
    return 0 if ok else 1


def main() -> int:
    print(f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] Running Hermes Error Sentinel...")
    drain_collection_issues()  # 261228: 같은 프로세스 재실행 대비 수집함 초기화

    uid = os.getuid()
    env = os.environ.copy()
    env.setdefault("XDG_RUNTIME_DIR", f"/run/user/{uid}")
    env.setdefault("DBUS_SESSION_BUS_ADDRESS", f"unix:path=/run/user/{uid}/bus")

    # 261228 codepack3: 수집기 자체 사망(예외·결과없음)을 빈 결과 정상과 구분한다
    def _collect(name, fn, fallback):
        try:
            return fn()
        except Exception as _ce:
            note_collection_issue(name, type(_ce).__name__)
            return fallback
    def _pair(name, val):
        if isinstance(val, (list, tuple)) and len(val) == 2:
            return list(val[0] or []), list(val[1] or [])
        note_collection_issue(name, "no_result")
        return [], []
    unhealed_units, healed_units = _pair("units_collector",
        _collect("units_collector", check_and_heal_failed_units, ([], [])))
    cron_unhealed, cron_healed = _pair("cron_collector",
        _collect("cron_collector", lambda: check_and_heal_cron_failures(env), ([], [])))
    telegram_unhealed, telegram_healed = _pair("telegram_collector",
        _collect("telegram_collector", lambda: check_and_heal_telegram_conflicts(env), ([], [])))

    # Combine results
    all_healed = healed_units + cron_healed + telegram_healed
    all_unhealed = unhealed_units + cron_unhealed + telegram_unhealed

    # 4. Storage & NAS checks
    storage_anomalies = _collect("storage_collector", check_storage_anomalies, [])
    if not isinstance(storage_anomalies, list):
        note_collection_issue("storage_collector", "no_result")
        storage_anomalies = []

    # 5. Log patterns
    try:
        patterns, lines_scanned = scan_error_log()
    except Exception as _sle:  # 261228: 로그 읽기 실패도 UNVERIFIED 로 남긴다
        note_collection_issue("errors_log_scan", type(_sle).__name__)
        patterns, lines_scanned = Counter(), 0
    try:
        traceback_digest = chronic_traceback_digest()
    except Exception as _tbe:
        traceback_digest = {"enabled": True, "error": type(_tbe).__name__}
    if not isinstance(traceback_digest, dict):
        traceback_digest = {"enabled": True, "error": "traceback_no_result"}

    # 5a. 백업 복원시험 실패·24h 지연 → P0 티켓 (261226-P1-BAK-BACKUP-GUARD)
    try:
        backup_p0 = backup_p0_guard()
    except Exception as _bge:  # noqa: BLE001
        backup_p0 = {'error': type(_bge).__name__}
    if not isinstance(backup_p0, dict):
        backup_p0 = {'error': 'backup_guard_no_result'}

    # 5b. journalctl 오류 0토큰 수거(면역 digest) 결속
    journal_digest = _collect("journal_collector", collect_journal_digest,
                              {"enabled": True, "ok": False, "error": "collector_exception"})
    if not isinstance(journal_digest, dict):
        journal_digest = {"enabled": True, "ok": False, "error": "journal_digest_no_result"}
    journal_new = (_collect("journal_actions_collector", journal_new_action_patterns, [])
                   if journal_digest.get("ok") else [])
    if not isinstance(journal_new, list):
        note_collection_issue("journal_actions_collector", "no_result")
        journal_new = []

    # The existing sentinel cron is the observation owner.  Refresh the
    # read-only manifest here rather than introducing a second dashboard timer.
    manifest_refresh = _collect("manifest_collector", refresh_runtime_manifest,
                                {"status": "unavailable", "detail": "collector_exception"})
    collection_issues = drain_collection_issues()  # 261228: 수집·검증 실패 사유(있으면 UNVERIFIED)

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

    # 261227-456: 같은 원인 오류 지문 클러스터링 (ERROR_FINGERPRINT_V1=0 롤백)
    #   같은 지문(숫자·경로·ID만 다른 같은 원인)의 패턴을 한 클러스터로 묶어
    #   알림·리포트를 클러스터 단위(1지문 1항목)로 낸다.
    fp_clusters = []
    if fingerprint_enabled():
        _fp_src = Counter({item["pattern"]: item["count"] for item in actionable_issues})
        for _pat, _cnt in patterns.items():
            if _pat in _fp_src:
                continue
            if any(sp in _pat for sp in STABLE_PATTERNS):
                continue
            if any(sp in _pat for sp in NON_ACTIONABLE_PATTERNS):
                continue
            _fp_src[_pat] = _cnt
        fp_clusters = [c for c in fingerprint_clusters(_fp_src)
                       if c["count"] >= RECURRING_THRESHOLD]
        actionable_issues = [
            {"pattern": c["sample"][:200], "count": c["count"],
             "fingerprint": c["fingerprint"], "pattern_count": c["pattern_count"],
             "patterns": c["patterns"]}
            for c in fp_clusters
        ]

    sentinel_status = classify_sentinel_status(
        all_unhealed=all_unhealed, all_healed=all_healed,
        storage_anomalies=storage_anomalies, actionable_issues=actionable_issues,
        journal_new=journal_new, journal_digest=journal_digest, backup_p0=backup_p0,
        traceback_digest=traceback_digest, manifest_refresh=manifest_refresh,
        errors_log_exists=ERRORS_LOG.exists(), collection_issues=collection_issues)

    # Save report
    REPORT_FILE.parent.mkdir(parents=True, exist_ok=True)
    report = {
        "timestamp": time.time(),
        "status": sentinel_status["status"],
        "status_ko": sentinel_status["status_ko"],
        "check_status": sentinel_status,
        "collection_issues": collection_issues,
        "lines_scanned": lines_scanned,
        "failed_unhealed_units": all_unhealed,
        "auto_healed_units": all_healed,
        "storage_anomalies": storage_anomalies,
        "recurring_errors": actionable_issues,
        "error_fingerprint_clusters": fp_clusters[:20],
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

    has_issue = sentinel_status["status"] == "failed"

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
        if sentinel_status["status"] in _UNKNOWN_BLOCK_STATUSES and _unknown_state_enabled():
            bad = (sentinel_status["unknown_checks"] + sentinel_status["unverified_checks"]
                   + sentinel_status["resource_wait_checks"])
            bad_txt = ", ".join(
                "%s(%s)" % (n, sentinel_status["checks"][n]["detail"])
                if sentinel_status["checks"].get(n, {}).get("detail") else n for n in bad)
            tag = _SENTINEL_STATUS_TAG.get(sentinel_status["status"], sentinel_status["status"].upper())
            print(f"⚠️ {tag}: {sentinel_status['status_ko']} — 검사 미확인 {bad_txt} — Healthy 아님 (scanned {lines_scanned} new lines).")
            return 2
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
                _fp = item.get("fingerprint")
                if _fp:
                    _pc = item.get("pattern_count", 1)
                    alert_lines.append(f"  - ({item['count']}회 · 같은 원인 {_pc}패턴 · {_fp}) {snip}")
                else:
                    alert_lines.append(f"  - ({item['count']}회) {snip}")
        if backup_p0.get("failed") or backup_p0.get("stale"):
            alert_lines.append(f"• <b>백업 복원/지연:</b> <code>failed={backup_p0.get('failed')} stale={backup_p0.get('stale')}</code>")
        if sentinel_status["unknown_checks"] or sentinel_status["unverified_checks"] or sentinel_status["resource_wait_checks"]:
            _bad = (sentinel_status["unknown_checks"] + sentinel_status["unverified_checks"]
                    + sentinel_status["resource_wait_checks"])
            _bad_txt = ", ".join(
                "%s(%s)" % (n, sentinel_status["checks"][n]["detail"])
                if sentinel_status["checks"].get(n, {}).get("detail") else n for n in _bad)
            alert_lines.append(f"• <b>검사 미확인:</b> <code>{_bad_txt}</code>")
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
        # 261227-456: 원문 패턴이 아니라 지문으로 쿨다운 → 같은 원인 알림 폭탄 차단
        # (ERROR_FINGERPRINT_V1=0 이면 지문 없이 기존 원문 패턴 키 그대로)
        alert_dimensions.extend(error_alert_dimensions(actionable_issues))
    if journal_new:
        alert_dimensions.extend("journal:" + str(a.get("fingerprint")) for a in journal_new[:3])
    if backup_p0.get("failed") or backup_p0.get("stale"):
        alert_dimensions.append("backup:" + ",".join(sorted((backup_p0.get("failed") or []) + (backup_p0.get("stale") or []))))
    if sentinel_status["unknown_checks"] or sentinel_status["unverified_checks"] or sentinel_status["resource_wait_checks"]:
        alert_dimensions.append("unknown:" + ",".join(sorted(sentinel_status["unknown_checks"] + sentinel_status["unverified_checks"] + sentinel_status["resource_wait_checks"])))
    alert_key = "|".join(alert_dimensions)
    if alert_key and not should_alert(alert_key, 1):
        print(f"Alert suppressed (cooldown): {alert_key[:160]}")
        return 1
    # Unit-level dedup: 동일 failed unit의 반복 알람을 2시간 간격으로 억제.
    # composite key가 변해도(다른 unit이 동시 실패/복구) 개별 unit 기준으로 폭주 방지.
    if all_unhealed and not actionable_issues and not storage_anomalies:
        if all_units_in_cooldown(all_unhealed):
            print(f"Alert suppressed (unit cooldown): {','.join(all_unhealed)}")
            return 1

    sent = send_alert(alert_msg)
    print(f"Alert dispatched: {sent}")
    return 1


if __name__ == "__main__":
    if "--selftest" in sys.argv:
        sys.exit(_journal_selftest() or _fingerprint_selftest() or _sentinel_status_selftest())
    sys.exit(main())
