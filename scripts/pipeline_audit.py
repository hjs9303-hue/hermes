#!/usr/bin/env python3
"""
pipeline_audit.py — 파이프라인 3중 닫힘 검증 (프로세스/로그/DB)

실행: 6시간마다 systemd 타이머로 자동 실행
실패 시: 텔레그램 알림 전송
"""

from __future__ import annotations

import os
import sys
import json
import re
import subprocess
import time
from datetime import datetime, timezone, timedelta
from pathlib import Path
from typing import Dict, Any, List

_HERMES_HOME = Path(__file__).resolve().parents[1]
if str(_HERMES_HOME) not in sys.path:
    sys.path.insert(0, str(_HERMES_HOME))

from libs.core.db_config import get_knowledge_db_config, get_operational_db_config
import psycopg2


# === 알림 전송 ===
def send_telegram_alert(message: str) -> bool:
    """텔레그램 봇으로 알림 전송"""
    try:
        # hermes-telegram-gateway가 떠있으면 로컬 API 사용
        # 261225 LEGACY-RELIC: 폐기된 8080 포트 게이트웨이 → 정본 알림 8093(jiwoo-alert, ntfy)
        _sd = str(Path(__file__).resolve().parent)
        if _sd not in sys.path:
            sys.path.insert(0, _sd)
        import ntfy_core_push
        res = ntfy_core_push.push_notice("pipeline_audit", "pipeline-audit", message, gap_min=0, again_hours=0)
        return bool(res.get("ok") and (res.get("sent") or res.get("feed_only")))
    except Exception:
        # 폴백: journal에 기록
        subprocess.run(["logger", "-t", "pipeline-audit", message], capture_output=True, timeout=60)
        return False


# === 1. 프로세스 검증 ===
def check_processes() -> Dict[str, Any]:
    """systemd 서비스 상태 확인 (oneshot은 inactive 정상이므로 타이머 연동 확인)"""
    # 상시 실행 서비스 (항상 active여야 함)
    always_active = []
    
    # 주기적 oneshot 서비스 (타이머가 enabled면 OK, inactive 정상이므로 is-enabled 확인)
    timer_services = [
        "newspipe-tick.service",  # 261220: 구형 4단(news-consumer) -> newspipe-tick 단일 3단 이주(261220-905)
        "paperless-sync.service",  # 261221-535: hermes-nas-ocr.service 는 not-found(없는 유닛). 실제 OCR 적재는 paperless-sync(30분 타이머)
        "hermes-telegram-bridge.service",
        "hermes-book-pipeline.service",
        "hermes-compound-learning.service",
        "hermes-investment-watchdog.service",
    ]
    
    results = {}
    failed = []
    
    # 상시 서비스 확인
    for svc in always_active:
        try:
            out = subprocess.run(
                ["systemctl", "--user", "is-active", svc],
                capture_output=True, text=True, timeout=5
            )
            status = out.stdout.strip()
            results[svc] = status
            if status != "active":
                failed.append(f"{svc}={status}")
        except Exception as e:
            results[svc] = f"error: {e}"
            failed.append(f"{svc}=error")
    
    # 타이머 서비스 확인 (enabled/static면 OK, disabled면 타이머 확인)
    for svc in timer_services:
        try:
            out = subprocess.run(
                ["systemctl", "--user", "is-enabled", svc],
                capture_output=True, text=True, timeout=5
            )
            enabled = out.stdout.strip()
            # static/enabled 모두 정상 (타이머로 트리거됨)
            # disabled면 타이머가 enabled인지 확인
            if enabled in ("enabled", "static"):
                results[svc] = f"enabled={enabled}"
            elif enabled in ("not-found", ""):
                # 261221-535: 검사 목록의 유닛이 사라지면 그건 '검사가 낡았다'는 신호다.
                #   조용히 통과시키면 감사가 무뎌지므로 실패로 잡아 목록 갱신을 강제한다.
                results[svc] = f"unit-missing({enabled or 'empty'})"
                failed.append(f"{svc} unit-missing(검사 목록 갱신 필요)")
            elif enabled == "disabled":
                # 타이머가 enabled인지 확인
                timer_name = svc.replace(".service", ".timer")
                try:
                    timer_out = subprocess.run(
                        ["systemctl", "--user", "is-enabled", timer_name],
                        capture_output=True, text=True, timeout=5
                    )
                    timer_enabled = timer_out.stdout.strip()
                    if timer_enabled == "enabled":
                        results[svc] = f"service={enabled}, timer=enabled (OK)"
                    else:
                        # 261222: 타이머 통합 허브로 흡수된 유닛은 개별 타이머 disabled 가 정상.
                        _hub = _hub_absorbed(svc)
                        if _hub:
                            results[svc] = f"service={enabled}, timer={timer_enabled}, hub=({_hub}) (OK)"
                        else:
                            results[svc] = f"service={enabled}, timer={timer_enabled}"
                            failed.append(f"{svc} timer not enabled")
                except Exception:
                    results[svc] = f"enabled={enabled}, timer check failed"
                    failed.append(f"{svc} timer check failed")
            else:
                results[svc] = f"enabled={enabled}"
                failed.append(f"{svc} unknown state")
        except Exception as e:
            results[svc] = f"error: {e}"
            failed.append(f"{svc}=error")
    
    return {
        "ok": len(failed) == 0,
        "details": results,
        "failed": failed
    }


# === 261222 (키링1 공장점검 #81): 타이머 통합(timer_hub_37) 흡수 유닛 판정 ===
HUB_RECEIPT_MAX_AGE_SEC = 6 * 3600
HUB_JOURNAL_MAX_AGE_H = 24
# 261219-Z1567: 허브 그룹마다 주기가 다르다. daily_night(책 파이프라인 등)는
# 6시간 영수증 기준이면 첫 밤 실행 전에도, 실행 뒤 낮에도 오탐이 된다.
HUB_GROUP_MAX_AGE_SEC = {
    "p15m_queue": 3600, "p15m_apps": 3600, "hourly": 3 * 3600,
    "daily_night": 36 * 3600, "daily_day_week": 8 * 24 * 3600,
}
# 261228 PIPE_AUDIT_CORE038_HUB_V1: CORE-038 4버킷 허브(timer_hub_core038) 영수증·GROUPS 도 흡수 판정에 포함한다.
#   (07:01 HUB_DEDUP_1228 이후 timer_hub_37 이 hermes-compound-learning 을 건너뛰어 hub37 영수증에 이름이 사라졌고,
#    정본 실행·기록은 hub_core038_1h.json 에만 있어 오탐 "로그: ['compound-learning']" 이 났음)
#   롤백: PIPELINE_AUDIT_HUB_CORE038_V1=0 → 예전처럼 hub37_*.json 만 본다.
HUB_CORE038_GROUP_MAX_AGE_SEC = {"3m": 1800, "15m": 3600, "1h": 3 * 3600, "daily": 36 * 3600}


def _hub_core038_v1_enabled():
    return os.environ.get("PIPELINE_AUDIT_HUB_CORE038_V1", "1").strip() != "0"


def _hub_receipt_globs():
    globs = ["hub37_*.json"]
    if _hub_core038_v1_enabled():
        globs.append("hub_core038_*.json")
    return globs


def _hub_result(name):
    """허브 영수증에서 해당 작업의 가장 최근 결과 {age,rc,tail,file} 또는 None."""
    rcpt_dir = Path.home() / ".hermes/state/receipts"
    best = None
    try:
        for pat in _hub_receipt_globs():
            for f in sorted(rcpt_dir.glob(pat)):
                try:
                    d = json.loads(f.read_text(encoding="utf-8"))
                    age = (datetime.now() - datetime.fromisoformat(str(d.get("ts")))).total_seconds()
                except Exception:
                    continue
                for r in d.get("results", []):
                    if r.get("name") == name and (best is None or age < best["age"]):
                        best = {"age": age, "rc": r.get("rc"), "tail": r.get("tail") or "", "file": f.name}
    except Exception:
        pass
    return best


def _hub_group(name):
    """timer_hub_37 / timer_hub_core038 GROUPS 에서 해당 작업이 속한 그룹 이름 또는 None."""
    try:
        import ast
        src = (Path.home() / ".hermes/scripts/timer_hub_37.py").read_text(encoding="utf-8")
        for node in ast.parse(src).body:
            if isinstance(node, ast.Assign) and getattr(node.targets[0], "id", "") == "GROUPS":
                for group, names in ast.literal_eval(node.value).items():
                    if name in names:
                        return group
    except Exception:
        pass
    if _hub_core038_v1_enabled():
        try:
            import ast
            src = (Path.home() / ".hermes/scripts/timer_hub_core038.py").read_text(encoding="utf-8")
            for node in ast.parse(src).body:
                if isinstance(node, ast.Assign) and getattr(node.targets[0], "id", "") == "GROUPS":
                    for group, names in ast.literal_eval(node.value).items():
                        if name in names:
                            return group
        except Exception:
            pass
    return None


def _hub_alive():
    """허브 자체가 최근 2시간 안에 영수증을 남겼는지."""
    rcpt_dir = Path.home() / ".hermes/state/receipts"
    try:
        now = datetime.now().timestamp()
        return any(now - f.stat().st_mtime <= 2 * 3600
                   for pat in _hub_receipt_globs() for f in rcpt_dir.glob(pat))
    except Exception:
        return False


def _hub_absorbed(svc):
    """개별 타이머가 disabled 인 유닛이 허브(timer_hub_37)로 흡수됐는지 판정.

    허브 영수증에 6시간 안에 이 작업이 기록됐거나, 그 서비스가 24시간 안에
    저널 기록을 남겼으면 흡수된 것으로 본다. 타이머 통합으로 개별 타이머를
    끈 것을 '고장'으로 오탐하지 않기 위한 예외다.
    """
    name = svc.replace(".service", "")
    group = _hub_group(name)
    if group:
        period = (HUB_GROUP_MAX_AGE_SEC.get(group)
                  or HUB_CORE038_GROUP_MAX_AGE_SEC.get(group, HUB_RECEIPT_MAX_AGE_SEC))
        res = _hub_result(name)
        if res is not None and 0 <= res["age"] <= period:
            # 주기 안에 돌았어도 실패(rc!=0)면 흡수 정상으로 덮지 않는다.
            return "%s group=%s age=%ds" % (res["file"], group, int(res["age"])) if res["rc"] == 0 else None
        if res is None:
            # 허브 전환 직후 첫 실행 전: 전환 백업 시각 기준 주기 안이고 허브가 살아 있으면 대기 정상.
            bak = Path.home() / ".hermes/archive/timers_37_backup_2026-12-22.json"
            try:
                age = datetime.now().timestamp() - bak.stat().st_mtime
            except Exception:
                age = None
            if age is not None and 0 <= age <= period and _hub_alive():
                return "hub group=%s first-run-pending age=%ds" % (group, int(age))
        return None
    rcpt_dir = Path.home() / ".hermes/state/receipts"
    try:
        for p in sorted(f for pat in _hub_receipt_globs() for f in rcpt_dir.glob(pat)):
            try:
                d = json.loads(p.read_text(encoding="utf-8"))
            except Exception:
                continue
            names = [r.get("name") for r in d.get("results", [])]
            if name not in names:
                continue
            try:
                ts = datetime.fromisoformat(str(d.get("ts")))
            except Exception:
                continue
            age = (datetime.now() - ts).total_seconds()
            if 0 <= age <= HUB_RECEIPT_MAX_AGE_SEC:
                return "%s age=%ds" % (p.name, int(age))
    except Exception:
        pass
    try:
        out = subprocess.run(
            ["journalctl", "--user", "-u", svc, "--since", "%d hours ago" % HUB_JOURNAL_MAX_AGE_H,
             "--no-pager", "-o", "cat"],
            capture_output=True, text=True, timeout=10,
        ).stdout.strip()
        if out and "-- No entries --" not in out:
            return "journal %dh" % HUB_JOURNAL_MAX_AGE_H
    except Exception:
        pass
    return None



# === 2. 로그 검증 ===
def check_logs() -> Dict[str, Any]:
    """최근 6시간 내 실행 로그 존재 확인"""
    pipelines = {
        "paperless-sync": "paperless-sync.service",  # 261221-535: 위와 같은 이유로 교체
        "telegram-bridge": "hermes-telegram-bridge.service",
        "book-pipeline": "hermes-book-pipeline.service",
        "compound-learning": "hermes-compound-learning.service",
        "investment-watchdog": "hermes-investment-watchdog.service",
    }
    
    since = (datetime.now(timezone.utc) - timedelta(hours=6)).isoformat()
    results = {}
    
    for name, svc in pipelines.items():
        # 261221-535: 유닛이 없으면 건너뛰지 않고 실패로 잡는다(감사를 약하게 만들지 않는다).
        try:
            _ex = subprocess.run(["systemctl", "--user", "is-enabled", svc],
                                 capture_output=True, text=True, timeout=5).stdout.strip()
            if _ex in ("not-found", ""):
                results[name] = {"has_recent_log": False, "skipped": "unit-missing"}
                continue
        except Exception:
            pass
        try:
            out = subprocess.run(
                ["journalctl", "--user", "-u", svc, "--since", since, "--no-pager"],
                capture_output=True, text=True, timeout=10
            )
            lines = [l for l in out.stdout.splitlines() if l.strip() and "-- No entries --" not in l]
            has_log = len(lines) > 0
            entry = {"has_recent_log": has_log, "lines": len(lines)}
            if not has_log:
                hub = _hub_absorbed(svc)
                if hub:
                    entry = {"has_recent_log": True, "lines": 0, "hub": hub}
            results[name] = entry
        except Exception as e:
            results[name] = {"has_recent_log": False, "error": str(e)}
    
    failed = [name for name, r in results.items() if not r.get("has_recent_log")]
    return {
        "ok": len(failed) == 0,
        "details": results,
        "failed": failed
    }


# === 2.5 텔레그램 다리 '조용함' 판정 (261221-1831) ===
TELEGRAM_BRIDGE_TIMER = "hermes-telegram-bridge.timer"
TELEGRAM_BRIDGE_SERVICE = "hermes-telegram-bridge.service"
TELEGRAM_BRIDGE_QUIET_MAX_AGE_SEC = 3 * 3600  # 타이머 주기 2h + 여유 1h


def _systemctl_show(unit: str, props: List[str]) -> Dict[str, str]:
    out = subprocess.run(
        ["systemctl", "--user", "show", unit] + [f"-p{p}" for p in props],
        capture_output=True, text=True, timeout=5
    ).stdout
    d: Dict[str, str] = {}
    for line in out.splitlines():
        if "=" in line:
            k, v = line.split("=", 1)
            d[k.strip()] = v.strip()
    return d


def telegram_bridge_quiet_ok() -> tuple:
    """텔레그램 다리가 '새 메시지 없음'으로 조용한 정상 상태인지 판정.

    (ok, note) 반환. ok=True 면 적재 0건이 정상이다:
      - 다리 타이머가 active
      - 마지막 서비스 실행이 실패가 아니고(Result=success) 주기 안(3h)에 끝났고
      - 그 실행이 "처리할 메시지 없음"이었다
    다리가 오래 안 돌았거나 실패했으면 ok=False → 기존처럼 실패로 잡는다.
    """
    try:
        t = _systemctl_show(TELEGRAM_BRIDGE_TIMER, ["ActiveState"])
        if t.get("ActiveState") != "active":
            # 261219-Z1567: 개별 타이머가 허브로 흡수된 경우 허브 영수증이 정본이다.
            res = _hub_result("hermes-telegram-bridge")
            if res and 0 <= res["age"] <= TELEGRAM_BRIDGE_QUIET_MAX_AGE_SEC and res["rc"] == 0 and "처리할 메시지 없음" in res["tail"]:
                return True, f"hub age={int(res['age'])}s,quiet=True"
            return False, f"timer={t.get('ActiveState') or 'unknown'}"
        s = _systemctl_show(
            TELEGRAM_BRIDGE_SERVICE,
            ["Result", "ExecMainStatus", "InactiveExitTimestampMonotonic"],
        )
        if s.get("Result") not in ("success", ""):
            return False, f"last_result={s.get('Result')}"
        try:
            exit_mono = int(s.get("InactiveExitTimestampMonotonic") or 0) / 1_000_000
        except ValueError:
            exit_mono = 0.0
        if exit_mono <= 0:
            return False, "never-ran"
        uptime = float(Path("/proc/uptime").read_text().split()[0])
        age = max(0.0, uptime - exit_mono)
        if age > TELEGRAM_BRIDGE_QUIET_MAX_AGE_SEC:
            return False, f"stale={int(age)}s"
        lg = subprocess.run(
            ["journalctl", "--user", "-u", TELEGRAM_BRIDGE_SERVICE,
             "-n", "20", "--no-pager", "-o", "cat"],
            capture_output=True, text=True, timeout=8
        ).stdout
        quiet = "처리할 메시지 없음" in lg
        return quiet, f"age={int(age)}s,quiet={quiet}"
    except Exception as e:
        return False, f"error={e}"


def telegram_missing(telegram_active: bool, active_sources_6h, bridge_quiet: bool) -> bool:
    """텔레그램을 missing_active 에 넣을지 판정.

    적재가 없어도 다리가 조용히 정상이면(bridge_quiet) 실패로 잡지 않는다.
    """
    return (not telegram_active) and ("telegram" not in active_sources_6h) and (not bridge_quiet)


# === 2.6 261228 구조개선-34: 1h 허브 최근 실행 결과 기반 실패 Top-3 자동 진단 ===
#   정본 영수증: state/receipts/hub_core038_1h.json (CORE-038 1h 버킷) · hub37_hourly.json (hourly 버킷)
#   반복 이력: state/hub_job_outcomes.jsonl (ts·name·status·rc — 최근 24h)
#   롤백: PIPELINE_AUDIT_HUB_DIAG_V1=0 → 진단 계산·출력·저장 모두 건너뛴다(옛 출력 그대로).
HUB_DIAG_ENV = "PIPELINE_AUDIT_HUB_DIAG_V1"
HUB_DIAG_1H_FILES = ("hub_core038_1h.json", "hub37_hourly.json")
HUB_DIAG_WINDOW_H = 24
HUB_DIAG_TOP_N = 3
HUB_DIAG_STATE = Path.home() / ".hermes/state/pipeline_audit_hub_diag.json"
# 허브 자기시험(ut_cb·ut_to·ut_75 …) 잔여 기록은 실제 작업이 아니라 시험이다 — 24h 실패 집계에서 뺀다(오탐 방지)
HUB_DIAG_IGNORE_PREFIXES = ("ut_", "test_")


def _hub_diag_on() -> bool:
    return os.environ.get(HUB_DIAG_ENV, "1").strip().lower() not in ("0", "false", "off", "no")


def _hub_diag_ts(v):
    """'2026-12-28T16:02:24+0900' / ISO 문자열 → epoch. 실패하면 None."""
    try:
        s = str(v or "").strip()
        if not s:
            return None
        if s.endswith("Z"):
            s = s[:-1] + "+00:00"
        dt = datetime.fromisoformat(s)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone(timedelta(hours=9)))
        return dt.timestamp()
    except Exception:
        return None


def _hub_diag_classify(name: str, rc, tail: str) -> dict:
    """실패 1건의 원인 분류·한 줄 진단(detail)·첫 조치 힌트."""
    t = str(tail or "")
    low = t.lower()
    lines = [ln.strip() for ln in t.splitlines() if ln.strip()]
    cause, hint = "", ""
    detail = ""
    ng = [ln for ln in lines if "[NG]" in ln or ln.startswith("FAIL") or "FAILED" in ln]
    exc = [ln for ln in lines if re.search(r"(^|\s)([A-Za-z_.]+(Error|Exception)|Traceback \(most recent call last\)):", ln)]
    if exc:
        cause = "예외"
        detail = exc[-1]
        hint = "마지막 예외 줄의 파일·함수 확인 → 해당 스크립트 단독 재실행"
    elif "timeout" in low or rc == 124:
        cause = "타임아웃"
        detail = next((ln for ln in lines if "timeout" in ln.lower()), "") or ("rc=124" if rc == 124 else "")
        hint = "해당 항목 실행시간·부하 확인 → 후보 시간 초과면 다음 회차 재시도"
    elif "circuit" in low or "cb_open" in low:
        cause = "서킷 차단"
        detail = next((ln for ln in lines if "circuit" in ln.lower() or "cb_open" in ln.lower()), "")
        hint = "연속 실패 서킷 — 쿨다운 뒤 반자동 재시도"
    elif ng:
        cause = "부분 실패(rc=%s)" % rc
        detail = ng[0]
        hint = "[NG] 항목 원인 확인 후 단독 재실행"
    elif rc == 2:
        cause = "부분 실패(rc=2)"
        # [OK] 줄은 실패 근거가 아니다 — 비-OK 줄만 detail 로 쓴다(오탐 방지)
        non_ok = [ln for ln in lines if "[OK]" not in ln]
        detail = non_ok[-1] if non_ok else ""
        hint = "일부 항목 실패 — 영수증 tail 이 잘려 있으면 해당 스크립트 단독 실행으로 확인"
    elif rc == 1:
        cause = "검증 실패(rc=1)"
        detail = lines[-1] if lines else ""
        hint = "실패 카테고리 확인 — 해당 파이프라인 단독 실행으로 재확인"
    else:
        cause = "비정상 종료(rc=%s)" % rc
        detail = lines[-1] if lines else ""
        hint = "종료코드 확인 — stdout/stderr 요약으로 원인 분류"
    detail = (detail or (lines[-1] if lines else "") or "(tail 없음)")[:160]
    return {"cause": cause, "detail": detail, "hint": hint}


def _hub_diag_latest_receipts(receipt_dir: Path | None = None) -> list:
    """1h 허브 최근 영수증(1h 버킷 + hourly 버킷)에서 지금 실패한 항목만."""
    rd = Path(receipt_dir) if receipt_dir else (Path.home() / ".hermes/state/receipts")
    out = []
    for fn in HUB_DIAG_1H_FILES:
        p = rd / fn
        if not p.is_file():
            continue
        try:
            d = json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            continue
        if not isinstance(d, dict):
            continue
        for r in (d.get("results") or []):
            if not isinstance(r, dict):
                continue
            try:
                rc = int(r.get("rc"))
            except (TypeError, ValueError):
                rc = None
            if rc == 0:
                continue
            out.append({"name": str(r.get("name") or "?"), "rc": rc, "tail": str(r.get("tail") or ""),
                        "file": fn, "ts": str(d.get("ts") or ""), "group": str(d.get("group") or ""),
                        "ms": r.get("ms")})
    return out


def _hub_diag_outcome_failures(now_ts: float | None = None, outcomes_path: Path | None = None) -> dict:
    """hub_job_outcomes.jsonl 최근 24h 실패 집계 — name 별 횟수·마지막 시각·마지막 status/rc/reason."""
    now_ts = time.time() if now_ts is None else float(now_ts)
    p = Path(outcomes_path) if outcomes_path else (Path.home() / ".hermes/state/hub_job_outcomes.jsonl")
    cut = now_ts - HUB_DIAG_WINDOW_H * 3600
    agg: dict = {}
    try:
        with open(p, "r", encoding="utf-8", errors="replace") as fh:
            for ln in fh:
                ln = ln.strip()
                if not ln:
                    continue
                try:
                    d = json.loads(ln)
                except Exception:
                    continue
                if not isinstance(d, dict):
                    continue
                ts = _hub_diag_ts(d.get("ts"))
                if ts is None or ts < cut or ts > now_ts + 300:
                    continue
                st = str(d.get("status") or d.get("execution_outcome") or "")
                rc = d.get("rc")
                failed = (st not in ("EXECUTED_OK", "")) or (isinstance(rc, int) and rc != 0)
                if not failed:
                    continue
                nm = str(d.get("name") or "?")
                if nm.startswith(HUB_DIAG_IGNORE_PREFIXES):
                    continue  # 허브 자기시험(ut_*) 잔여 기록 — 오탐 제외
                a = agg.setdefault(nm, {"name": nm, "failures_24h": 0, "last_fail_ts": 0.0,
                                        "last_status": "", "last_rc": None, "last_reason": ""})
                a["failures_24h"] += 1
                if ts >= a["last_fail_ts"]:
                    a.update(last_fail_ts=ts, last_status=st, last_rc=rc,
                             last_reason=str(d.get("reason") or "")[:120])
    except OSError:
        pass
    return agg


def build_hub_failure_top3(now: float | None = None, receipt_dir=None, outcomes_path=None) -> dict:
    """1h 허브 최근 실행 결과(영수증) + 최근 24h 반복 실패 이력으로 실패 Top-3 자동 진단 요약."""
    now_ts = time.time() if now is None else float(now)
    cur = _hub_diag_latest_receipts(receipt_dir)
    agg = _hub_diag_outcome_failures(now_ts, outcomes_path)
    cur_by_name = {}
    for f in cur:
        cur_by_name.setdefault(f["name"], f)
    names = list(cur_by_name.keys()) + [n for n in agg if n not in cur_by_name]
    rows = []
    for nm in names:
        f = cur_by_name.get(nm) or {}
        a = agg.get(nm) or {}
        rc = f.get("rc") if f else a.get("last_rc")
        tail = f.get("tail") or a.get("last_reason") or ""
        cls = _hub_diag_classify(nm, rc, tail)
        rows.append({"name": nm, "rc": rc, "in_latest_1h": bool(f), "failures_24h": int(a.get("failures_24h") or 0),
                     "last_fail_ts": a.get("last_fail_ts") or 0.0, "last_status": a.get("last_status") or "",
                     "cause": cls["cause"], "detail": cls["detail"], "hint": cls["hint"],
                     "receipt_file": f.get("file") or "", "receipt_ts": f.get("ts") or ""})
    rows.sort(key=lambda x: (0 if x["in_latest_1h"] else 1, -x["failures_24h"], -x["last_fail_ts"], x["name"]))
    top = rows[:HUB_DIAG_TOP_N]
    for i, x in enumerate(top, 1):
        x["rank"] = i
        try:
            x["last_fail_at"] = datetime.fromtimestamp(x["last_fail_ts"]).strftime("%m-%d %H:%M") if x["last_fail_ts"] else ""
        except Exception:
            x["last_fail_at"] = ""
        x.pop("last_fail_ts", None)
    if top:
        parts = []
        for x in top:
            parts.append("%d) %s rc=%s %s — %s (24h %d회%s)" % (
                x["rank"], x["name"], x["rc"], x["cause"], x["detail"][:80], x["failures_24h"],
                "" if x["in_latest_1h"] else ", 최근1h 영수증엔 없음"))
        summary = "1h 허브 실패 Top%d: %s" % (len(top), " | ".join(parts))
    else:
        summary = "1h 허브 실패 0건 — 최근 1h 영수증 rc!=0 0 · 최근 24h 이력 실패 0"
    return {"ok": True, "version": "PIPELINE_AUDIT_HUB_DIAG_V1", "generated_at": datetime.now().isoformat(timespec="seconds"),
            "latest_failures": len(cur), "outcome_failed_names_24h": len(agg), "top3": top, "summary": summary}


# === 3. DB 검증 ===
def check_database() -> Dict[str, Any]:
    """최근 6시간 내 concepts 적재 확인"""
    cfg = get_knowledge_db_config()
    conn = psycopg2.connect(**cfg)
    cur = conn.cursor()
    
    since_6h = datetime.now(timezone.utc) - timedelta(hours=6)
    since_24h = datetime.now(timezone.utc) - timedelta(hours=24)
    
    # 소스별 최근 6시간 적재 수
    cur.execute("""
        SELECT source_type, COUNT(*) as cnt, MAX(created_at) as latest
        FROM concepts
        WHERE created_at > %s
        GROUP BY source_type
        ORDER BY latest DESC
    """, (since_6h,))
    recent_6h = cur.fetchall()
    
    # 전체 파이프라인별 총계
    cur.execute("""
        SELECT source_type, COUNT(*) as total, MAX(created_at) as latest
        FROM concepts
        WHERE source_type IN ('youtube', 'telegram', 'news', 'book', 'pdf', 'investment_decision_replay')
        GROUP BY source_type
    """)
    total = cur.fetchall()
    
    cur.close()
    conn.close()
    
    # 핵심 파이프라인 최근 적재 확인
    # youtube는 대기열(미처리 영상)이 남아있을 때만 concepts 적재를 점검하고, 대기열이 비어있으면 정상으로 판정
    active_sources_6h = {r[0] for r in recent_6h}
    missing = set()
    if "youtube" not in active_sources_6h:
        # 미연동된 대기 영상이 있는지 확인 (대기 영상이 없으면 신규 유입 없는 정상이므로 결측 처리 제외)
        try:
            conn_yt = psycopg2.connect(**cfg)
            cur_yt = conn_yt.cursor()
            cur_yt.execute("""
                SELECT 1 FROM youtube_assets 
                WHERE (concept_ids IS NULL OR jsonb_array_length(concept_ids) = 0)
                  AND transcript_status = 'ok' AND video_status = 'ok'
                  AND created_at > NOW() - INTERVAL '24 hours'
                LIMIT 1
            """)
            has_pending_youtube = cur_yt.fetchone() is not None
            cur_yt.close()
            conn_yt.close()
            if has_pending_youtube:
                missing.add("youtube")
        except Exception:
            pass

    # telegram 적재 여부 확인
    # 261221 공장점검: 텔레그램 정본이 news-pipe tg_ingest -> news_pipe_items 로 이주(261220-905).
    #   raw_messages 는 12-20 수집기 중단 이후 비어 24시간 무적재가 정상이다.
    #   news_pipe_items 에 24시간 내 수집분이 있으면 텔레그램 수집은 살아 있는 것으로 본다.
    telegram_active = False
    try:
        conn_op = psycopg2.connect(**get_operational_db_config())
        cur_op = conn_op.cursor()
        cur_op.execute("SELECT 1 FROM raw_messages WHERE ingested_at > NOW() - INTERVAL '24 hours' LIMIT 1")
        telegram_active = cur_op.fetchone() is not None
        if not telegram_active:
            try:
                cur_op.execute("SELECT 1 FROM news_pipe_items WHERE created_at > NOW() - INTERVAL '24 hours' LIMIT 1")
                telegram_active = cur_op.fetchone() is not None
            except Exception:
                conn_op.rollback()
        cur_op.close()
        conn_op.close()
    except Exception:
        telegram_active = False
    # 261221-1831: 적재가 없어도 텔레그램 다리가 '처리할 메시지 없음'으로 조용히 정상이면 실패로 잡지 않는다.
    bridge_quiet, bridge_note = telegram_bridge_quiet_ok()
    if telegram_missing(telegram_active, active_sources_6h, bridge_quiet):
        missing.add("telegram")
    
    # news는 품질 게이트로 간헐적 → 24시간 내 있으면 OK
    # 261221: 뉴스 정본이 newspipe-tick(news_pipe_items, 운영DB)으로 이주(261220-905).
    #         concepts 적재가 없어도 news_pipe_items에 24시간 내 기사가 있으면 정상으로 본다.
    news_recent_6h = any(r[0] == "news" for r in recent_6h)
    if not news_recent_6h:
        news_24h = False
        try:
            conn2 = psycopg2.connect(**cfg)
            cur2 = conn2.cursor()
            cur2.execute("SELECT 1 FROM concepts WHERE source_type = 'news' AND created_at > %s LIMIT 1", (since_24h,))
            news_24h = cur2.fetchone() is not None
            cur2.close()
            conn2.close()
        except Exception:
            news_24h = False
        if not news_24h:
            try:
                op_cfg2 = get_operational_db_config()
                conn_np = psycopg2.connect(**op_cfg2)
                cur_np = conn_np.cursor()
                cur_np.execute("SELECT 1 FROM news_pipe_items WHERE created_at > NOW() - INTERVAL '24 hours' LIMIT 1")
                news_24h = cur_np.fetchone() is not None
                cur_np.close()
                conn_np.close()
            except Exception:
                pass
        if not news_24h:
            missing.add("news")
    
    return {
        "ok": len(missing) == 0,
        "recent_6h": [{"source": r[0], "count": r[1], "latest": str(r[2])} for r in recent_6h],
        "total_by_source": [{"source": r[0], "total": r[1], "latest": str(r[2])} for r in total],
        "missing_active": list(missing),
        "telegram_bridge": {"quiet_ok": bridge_quiet, "note": bridge_note},
    }


# === 메인 ===
def main():
    _args = sys.argv[1:]
    _usage = "사용법: pipeline_audit.py  (무인자만 파이프라인 검사 시작) | --hub-diag (1h 허브 실패 Top3 진단만 출력)"
    if _args in (["-h"], ["--help"]):
        print(_usage); return 0
    if _args == ["--hub-diag"]:
        # 261228 구조개선-34: 1h 허브 최근 실행 결과 기반 실패 Top-3 자동 진단 요약만 JSON으로 출력
        print(json.dumps(build_hub_failure_top3(), ensure_ascii=False, indent=2))
        return 0
    if _args:
        print(_usage, file=sys.stderr); raise SystemExit(2)
    print(f"[{datetime.now().isoformat()}] 파이프라인 닫힘 검증 시작")
    
    all_results = {}
    all_failed = []
    
    # 1. 프로세스
    proc = check_processes()
    all_results["process"] = proc
    if not proc["ok"]:
        all_failed.append(f"프로세스: {proc['failed']}")
    
    # 2. 로그
    log = check_logs()
    all_results["log"] = log
    if not log["ok"]:
        all_failed.append(f"로그: {log['failed']}")
    
    # 3. DB
    db = check_database()
    all_results["database"] = db
    if not db["ok"]:
        all_failed.append(f"DB: {db['missing_active']} 24시간 무적재")
    
    # 4. 261228 구조개선-34: 1h 허브 최근 실행 결과 기반 실패 Top-3 자동 진단 요약 (판정은 진단만, overall_ok 불변)
    hub_diag = None
    if _hub_diag_on():
        try:
            hub_diag = build_hub_failure_top3()
        except Exception as e:  # noqa: BLE001
            hub_diag = {"ok": False, "error": str(e)[:120]}
        try:
            HUB_DIAG_STATE.write_text(json.dumps(hub_diag, ensure_ascii=False, indent=1), encoding="utf-8")
        except Exception:
            pass
        print("[HUB_DIAG] " + str(hub_diag.get("summary") or hub_diag.get("error") or ""))
    
    # 종합 결과
    overall_ok = len(all_failed) == 0
    summary = {
        "timestamp": datetime.now().isoformat(),
        "overall_ok": overall_ok,
        "failed_categories": all_failed,
        "details": all_results
    }
    if hub_diag is not None:
        summary["hub_failure_top3"] = hub_diag
    
    # 실패 시 알림
    if not overall_ok:
        msg = f"🚨 파이프라인 닫힘 검증 실패\n\n"
        msg += f"시간: {summary['timestamp']}\n"
        msg += f"실패: {', '.join(all_failed)}\n"
        for cat, detail in all_results.items():
            if not detail.get("ok", True):
                msg += f"\n{cat}: {detail.get('failed', detail.get('missing_active', []))}"
        send_telegram_alert(msg)
    
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    sys.exit(0 if overall_ok else 1)


if __name__ == "__main__":
    main()