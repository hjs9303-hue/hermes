#!/usr/bin/env python3
"""261227-ABSORB-TIMER-HUB-OPS — timer-hub 5대 운영 점검 헬퍼 (순수 stdlib · 읽기 전용 · 0토큰).

흡수 원본: IDEA_GOLDMINE_261227.md #13(일부) · #14 · #17 · #26 · #27
  1) disk_nvme  — NVMe SMART(온도·wear·TBW·미디어오류) + 루트 디스크 여유.
                  smartctl 불가(명령 없음·권한 없음)면 df(shutil.disk_usage)+/sys/block·hwmon 온도만
                  읽고 SMART/TBW 는 정식 verdict "unknown" (graceful fallback).
  2) expiry     — GCP 프로젝트 복구 마감(2027-01-19 14:53 UTC) · Codex 한시 일꾼(2027-01-26) ·
                  rclone OAuth 만료(2027-04-01) D-Day 경보.
  3) freshness  — 앱 HTTP 200 건강 ≠ 자료 최신성. 공부 자료실 색인 등의 실제 mtime 이
                  기준(기본 14h)보다 낡았으면 경보.
  4) working    — queue.db '진행중' 표시 ↔ 티켓 머리말 lease_token(PID+세대) ↔ queue.db 전이
                  generation(lease_token:… / claim:owner@claimed_at) ↔ /proc/PID 생존 1:1 대조.
                  임대 만료·프로세스 없음 = '가짜 working' 건수 실측.
  5) weekly     — 주간 3줄 성적표 생성 함수.
     gzip_count — 30일 이상 로그 gzip 대상 건수 (dry-run, delete=0 · 아무것도 지우지 않는다).
  6) rail_law  — 261227-460: 철도 법령(철도안전법·도시철도법·지방공기업법) 원문 정규화 텍스트
                  sha256 해시 변경 0토큰 감지(2027-05-15 시험 대비). 국가법령정보센터 공개 페이지
                  (무키)만 사용, 원문 내용은 저장하지 않고 해시·시행일·공포번호만 state/rail_law_hash.json 에
                  남긴다. 실제 조회는 기본 20시간 간격(하루 1회꼴), 롤백 TIMER_RAIL_LAW_HASH=0.

롤백: 호출부(timer_hub_core038.py `_hook_timer_hub_ops`)가 TIMER_HUB_OPS_V1=0 이면 즉시 건너뛴다.
      NVMe SMART 점검만 끄려면 TIMER_NVME_SMART=0 (261227-489) · smartctl 만 끄려면 TIMER_HUB_OPS_SMARTCTL=0.
      이 모듈은 파일을 쓰지 않는다(읽기 전용). 상태 저장·알림은 호출부(timer-hub 훅)만 한다.
      예외 1곳: 6) rail_law 해시 스냅샷만 state/rail_law_hash.json 에 원자적 저장(원문 0·해시/날짜만).
  7) scorecard — 261228: '코덱스 없이 7일 자연운영(2026-12-28 00:00 KST Day 1 ~ 2027-01-04)' 자동 성적표.
                  일관성(work_core_runs strict rc==0 비율·queue.db 재선점/반송) · 실사용 복리(완료·부품로그 vs 교훈) ·
                  자율 유지보수(board.lock 대기·ops 경고·숨은 고아 데몬·load1·day_n/7) · 단계별 시간/실패 사유(중앙·p95).
                  숨은 고아 데몬은 정식 systemd 서비스(.service) 소속이면 제외(/proc/<pid>/cgroup 우선,
                  실패 시 systemctl show) — 롤백 TIMER_ORPHAN_SYSTEMD_FILTER_V1=0.
                  읽기 전용 집계(입력) + state/autonomy_7day_scorecard.json 1곳만 원자적 저장(기본 1h 캐시),
                  롤백 TIMER_7DAY_SCORECARD_V1=0.

롤백: 호출부(timer_hub_core038.py `_hook_timer_hub_ops`)가 TIMER_HUB_OPS_V1=0 이면 즉시 건너뛴다.
      이 모듈은 파일을 쓰지 않는다(읽기 전용). 상태 저장·알림은 호출부(timer-hub 훅)만 한다.
      예외 3곳: 6) rail_law 해시 스냅샷(state/rail_law_hash.json) · 7) 7일 성적표(state/autonomy_7day_scorecard.json)
      · 9) 30줄 수요표(state/CODEPACK_NEEDED_NOW.json) 만 원자적 저장(원문 0·해시/날짜/집계·수요표 숫자만).
  9) needed_now — 261228 구조개선-48: 15m 허브에서 codepack_needed_now_30l.py 관리자로 state/CODEPACK_NEEDED_NOW.json
                  30줄 수요표를 0토큰으로 주기 최신화한다(live_sha·verify_cmd·updated_at, 비면 면역 Top-3 에서 시드).
                  이후 drive_box_0token_sync.sh §5.7 이 mtime 변화를 감지해 5분 내 코덱스함으로 자동 업로드.
                  롤백(1초): NEEDED_NOW_PERIODIC_V1=0 → 쓰기 0.
 10) alert_policy — 261228 구조개선-5: watchover 'for 지속조건'(연속 N회 관측돼야 경보) · pulse 히스테리시스(연속 N회
                  사라져야 해제) · 디스크 24h 만료 예측 · 조용한 시간대(23~07시 warn 보류, critical 통과).
                  롤백 TIMER_ALERT_POLICY_V1=0.
 11) cycle_cache — 261229 Day1(역엔트로피): 한 실행 주기(run_checks 1회) 안에서 같은 파일(agent_state.json ·
                  work_core.py · 진행중 티켓 · queue.db 상태조회)을 여러 함수가 반복 읽던 것을 메모리 캐시 1개로 공유.
                  파일·데몬·DB 0개 추가 · 기존 함수 시그니처 불변 · 롤백 TIMER_OPS_CYCLE_CACHE_V1=0.
CLI:  python3 ~/.hermes/scripts/timer_hub_ops_checks.py [--json]
      python3 ~/.hermes/scripts/timer_hub_ops_checks.py --rail-law [--dry-run] [--force] [--json]
      python3 ~/.hermes/scripts/timer_hub_ops_checks.py --scorecard [--dry-run] [--force] [--json]
      python3 ~/.hermes/scripts/timer_hub_ops_checks.py --selftest-rail-law
      python3 ~/.hermes/scripts/timer_hub_ops_checks.py --selftest-scorecard
      python3 ~/.hermes/scripts/timer_hub_ops_checks.py --needed-now [--dry-run] [--json]
      python3 ~/.hermes/scripts/timer_hub_ops_checks.py --selftest-needed-now
      (261229 분리: --selftest-* 6함수 602줄은 timer_hub_ops_selftest.py — main() 의 해당 분기에서만 import)
"""
from __future__ import annotations

import argparse
import glob
import hashlib
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

SCHEMA = "timer_hub_ops.v1"
KST = timezone(timedelta(hours=9))
DEFAULT_HOME = "/home/fred9303"

# ── D-Day 원천 (바뀌면 여기 또는 env 로) ─────────────────────────────────────
# GCP: Google Cloud 프로젝트 gen-lang-client-0334366355, 2026-12-20 23:53 KST 종료,
#      2027-01-19 14:53 UTC(= 23:53 KST)까지 복구 가능(Google Cloud 종료 안내 메일).
GCP_PROJECT_RESTORE_UNTIL = "2027-01-19T14:53:00+00:00"
CODEX_EXPIRES_FALLBACK = "2027-01-26"
RCLONE_EXPIRES_FALLBACK = "2027-04-01"
# 261228 슬롯4: extra5 만료·보안 D-Day 계약(expiry_plan·capacity_state) 얇은 훅 — 슬롯2 기본 ON 승격.
#   미설정=ON · EXTRA5_EXPIRY_V1=1 일 때 계약 판정(contract)을 곁들인다(관측 전용).
#   기존 days_left/level/verdict/알림은 그대로. 1초 롤백: EXTRA5_EXPIRY_V1=0(또는 빈값).
EXTRA5_EXPIRY_ENV = "EXTRA5_EXPIRY_V1"
EXTRA5_EXPIRY_MAX_AGE_HOURS = 720.0

FRESH_HOURS_DEFAULT = 14.0
# 261230-04: 대상별 신선도 임계. nas_index 는 하루 1회(02:38) 갱신이라 26h, 나머지는 14h.
FRESH_HOURS_BY_KEY = {"nas_index": 26.0}
DDAY_WARN_DAYS = 14
DDAY_CRIT_DAYS = 3
DISK_WARN_PCT = 90.0
DISK_CRIT_PCT = 95.0
NVME_TEMP_WARN_C = 70.0
NVME_TEMP_CRIT_C = 80.0
NVME_WEAR_WARN_PCT = 80.0
NVME_WEAR_CRIT_PCT = 90.0
GZIP_MIN_AGE_DAYS = 30
GZIP_SUFFIXES = (".log", ".jsonl")

_VRANK = {"unknown": 1, "ok": 1, "warn": 2, "critical": 3}


def _verdict_worst(*vs: str) -> str:
    """critical > warn > unknown > ok. ok+unknown 은 ok 로 뭉개지 않는다(261230-04)."""
    vals = [v for v in vs if v]
    if not vals:
        return "unknown"
    if "critical" in vals:
        return "critical"
    if "warn" in vals:
        return "warn"
    if any(v != "ok" for v in vals):
        return "unknown"
    return "ok"


def _env_float(name: str, default: float) -> float:
    try:
        return float(os.environ.get(name, "") or default)
    except Exception:
        return default


def _now(now=None) -> float:
    return time.time() if now is None else float(now)


def _iso(ts: float) -> str:
    return datetime.fromtimestamp(ts, KST).isoformat(timespec="seconds")


def _home(home=None) -> Path:
    return Path(home or os.environ.get("TIMER_HUB_OPS_HOME") or DEFAULT_HOME)


def _hermes(home=None) -> Path:
    return _home(home) / ".hermes"


def _gb(n) -> float | None:
    return round(float(n) / 1e9, 1) if isinstance(n, (int, float)) else None


# ── 261229 역엔트로피 Day1: 한 실행 주기(1 run_checks) 안에서 같은 파일 반복 읽기를 1회로 공유 ──
#    메모리 dict 1개(_CYCLE_CACHE) · run_checks 진입~종료 사이에만 존재 · 파일/데몬/DB 0개 추가.
#    1초 롤백: TIMER_OPS_CYCLE_CACHE_V1=0 → 캐시 미사용(예전처럼 매번 읽음).
CYCLE_CACHE_ENV = "TIMER_OPS_CYCLE_CACHE_V1"
_CYCLE_CACHE_DEPTH = 0
_CYCLE_CACHE: dict = {}
_CYCLE_STATS = {"hits": 0, "misses": 0}


def _cycle_cache_on() -> bool:
    return os.environ.get(CYCLE_CACHE_ENV, "1").strip() != "0"


def _cycle_begin() -> bool:
    global _CYCLE_CACHE_DEPTH
    if not _cycle_cache_on():
        return False
    if _CYCLE_CACHE_DEPTH == 0:
        _CYCLE_CACHE.clear()
    _CYCLE_CACHE_DEPTH += 1
    return True


def _cycle_end(tok: bool):
    global _CYCLE_CACHE_DEPTH
    if not tok:
        return
    _CYCLE_CACHE_DEPTH = max(0, _CYCLE_CACHE_DEPTH - 1)
    if _CYCLE_CACHE_DEPTH == 0:
        _CYCLE_CACHE.clear()


def _read_head(path: Path, n: int = 4000) -> str:
    if _CYCLE_CACHE_DEPTH > 0:
        key = ("head", str(path), n)
        if key in _CYCLE_CACHE:
            _CYCLE_STATS["hits"] += 1
            return _CYCLE_CACHE[key]
        _CYCLE_STATS["misses"] += 1
        try:
            with open(path, encoding="utf-8", errors="ignore") as fh:
                val = fh.read(n)
        except Exception:
            val = ""
        _CYCLE_CACHE[key] = val
        return val
    try:
        with open(path, encoding="utf-8", errors="ignore") as fh:
            return fh.read(n)
    except Exception:
        return ""


def _read_json_cached(path: Path):
    """한 주기 안 JSON 파일 1회 읽기 공유(파싱 결과까지 캐시 · 실패는 None · 읽기 전용)."""
    key = ("json", str(path))
    if _CYCLE_CACHE_DEPTH > 0:
        if key in _CYCLE_CACHE:
            _CYCLE_STATS["hits"] += 1
            return _CYCLE_CACHE[key]
        _CYCLE_STATS["misses"] += 1
    try:
        val = json.loads(Path(path).read_text(encoding="utf-8"))
    except Exception:
        val = None
    if _CYCLE_CACHE_DEPTH > 0:
        _CYCLE_CACHE[key] = val
    return val


def _disk_usage_cycle(root_path: str, disk_usage_fn=None):
    """df 1회 공유(테스트 주입 disk_usage_fn 은 그대로 직접 호출)."""
    if disk_usage_fn is not None:
        return disk_usage_fn(root_path)
    key = ("disk_usage", str(root_path))
    if _CYCLE_CACHE_DEPTH > 0:
        if key in _CYCLE_CACHE:
            _CYCLE_STATS["hits"] += 1
            return _CYCLE_CACHE[key]
        _CYCLE_STATS["misses"] += 1
        val = shutil.disk_usage(root_path)
        _CYCLE_CACHE[key] = val
        return val
    return shutil.disk_usage(root_path)


# ───────────────────────────── 1) NVMe SMART · 디스크 ─────────────────────────────
def _nvme_temp_sysfs(hwmon_root="/sys/class/hwmon", block_root="/sys/block"):
    """hwmon·sysfs 에서 NVMe 온도(°C)만 읽는다(read-only). 없으면 (None, "")."""
    cands = []
    try:
        for hp in sorted(glob.glob(os.path.join(str(hwmon_root), "hwmon*"))):
            nm = _read_head(Path(hp) / "name", 64).strip()
            if nm == "nvme":
                cands.append(os.path.join(hp, "temp1_input"))
    except Exception:
        pass
    try:
        for tp in sorted(glob.glob(os.path.join(str(block_root), "nvme*/device/hwmon*/temp1_input"))):
            cands.append(tp)
    except Exception:
        pass
    for p in cands:
        try:
            raw = _read_head(Path(p), 32).strip()
            v = float(raw)
            if v > 1000:  # millidegree
                v /= 1000.0
            if -40 <= v <= 150:
                return round(v, 1), p
        except Exception:
            continue
    return None, ""


def _nvme_dev(block_root="/sys/block") -> str:
    try:
        names = sorted(os.path.basename(p) for p in glob.glob(os.path.join(str(block_root), "nvme*")))
        names = [n for n in names if re.fullmatch(r"nvme\d+n\d+", n)]
        if names:
            return "/dev/" + names[0]
    except Exception:
        pass
    return ""


def _parse_smart_json(txt: str) -> dict | None:
    try:
        j = json.loads(txt)
    except Exception:
        return None
    if not isinstance(j, dict):
        return None
    log = j.get("nvme_smart_health_information_log")
    if not isinstance(log, dict):
        log = {}
    duw = log.get("data_units_written")
    tbw = round(duw * 512000 / 1e12, 1) if isinstance(duw, (int, float)) else None
    temp = log.get("temperature")
    if temp is None and isinstance(j.get("temperature"), dict):
        temp = j["temperature"].get("current")
    return {
        "model": j.get("model_name") or "",
        "critical_warning": log.get("critical_warning"),
        "temperature": temp,
        "percentage_used": log.get("percentage_used"),
        "data_units_written": duw,
        "tbw_written_tb": tbw,
        "power_on_hours": log.get("power_on_hours"),
        "media_errors": log.get("media_errors"),
        "available_spare": log.get("available_spare"),
    }


def _smartctl_read(dev: str, runner=None):
    """(smart_dict|None, source, why). runner(cmd)->dict|None 를 주입하면 실명령 대신(단위 테스트)."""
    if runner is not None:
        try:
            d = runner(dev)
            return (d, "injected", "") if d else (None, "", "runner_none")
        except Exception as exc:  # noqa: BLE001
            return None, "", "runner_err:" + type(exc).__name__
    sc = shutil.which("smartctl") or ("/usr/sbin/smartctl" if os.path.exists("/usr/sbin/smartctl") else "")
    if not sc:
        return None, "", "smartctl_missing"
    if not dev or not os.path.exists(dev):
        return None, "", "device_missing"
    env = {"LC_ALL": "C", "PATH": os.environ.get("PATH", "/usr/bin:/bin:/usr/sbin:/sbin")}
    why = ""
    for prefix, src in (([], "smartctl"), (["sudo", "-n"], "smartctl:sudo")):
        try:
            p = subprocess.run([*prefix, sc, "-j", "-a", dev], capture_output=True, text=True,
                               timeout=8, env=env)
            d = _parse_smart_json(p.stdout or "")
            if d is not None and (d.get("temperature") is not None or d.get("percentage_used") is not None
                                  or d.get("data_units_written") is not None):
                return d, src, ""
            low = ((p.stderr or "") + (p.stdout or "")).lower()
            why = "permission_denied" if "permission denied" in low else ("no_json:%s" % p.returncode)
        except Exception as exc:  # noqa: BLE001
            why = "exec_err:" + type(exc).__name__
    return None, "", why


def check_disk_nvme(
    now=None,
    *,
    root_path: str = "/",
    hwmon_root: str = "/sys/class/hwmon",
    block_root: str = "/sys/block",
    smartctl_enabled: bool = True,
    smart_runner=None,
    disk_usage_fn=None,
) -> dict:
    """1) NVMe SMART·온도·TBW + 디스크 여유. 명령/권한 없으면 graceful fallback + unknown verdict."""
    now = _now(now)
    # 디스크 여유
    try:
        usage = _disk_usage_cycle(root_path, disk_usage_fn)
        total, used, free = usage.total, usage.used, usage.free
        pct = round(100.0 * used / total, 1) if total else None
        warn_pct = _env_float("TIMER_HUB_OPS_DISK_WARN", DISK_WARN_PCT)
        crit_pct = _env_float("TIMER_HUB_OPS_DISK_CRIT", DISK_CRIT_PCT)
        dv = "unknown" if pct is None else ("critical" if pct >= crit_pct else ("warn" if pct >= warn_pct else "ok"))
        disk = {"verdict": dv, "used_pct": pct, "total_gb": _gb(total), "used_gb": _gb(used),
                "free_gb": _gb(free), "path": root_path}
    except Exception as exc:  # noqa: BLE001
        disk = {"verdict": "unknown", "error": type(exc).__name__, "path": root_path}

    # 온도(hwmon/sysfs read-only)
    temp_c, temp_src = _nvme_temp_sysfs(hwmon_root, block_root)

    # SMART
    smart = {"verdict": "unknown", "source": "", "why": ""}
    smart_off = os.environ.get("TIMER_NVME_SMART", "1").strip() == "0"
    if smart_off:
        smart = {"verdict": "unknown", "source": "rollback", "why": "TIMER_NVME_SMART=0"}
    elif smartctl_enabled and (
        smart_runner is not None or os.environ.get("TIMER_HUB_OPS_SMARTCTL", "1").strip() != "0"
    ):
        dev = _nvme_dev(block_root)
        sd, src, why = _smartctl_read(dev, runner=smart_runner)
        if sd is not None:
            sd = dict(sd)
            if "tbw_written_tb" not in sd and isinstance(sd.get("data_units_written"), (int, float)):
                sd["tbw_written_tb"] = round(sd["data_units_written"] * 512000 / 1e12, 1)
            tw = _env_float("TIMER_HUB_OPS_TEMP_WARN", NVME_TEMP_WARN_C)
            tc = _env_float("TIMER_HUB_OPS_TEMP_CRIT", NVME_TEMP_CRIT_C)
            ww = _env_float("TIMER_HUB_OPS_WEAR_WARN", NVME_WEAR_WARN_PCT)
            wc = _env_float("TIMER_HUB_OPS_WEAR_CRIT", NVME_WEAR_CRIT_PCT)
            cw = sd.get("critical_warning")
            me = sd.get("media_errors")
            pu = sd.get("percentage_used")
            st = sd.get("temperature") if sd.get("temperature") is not None else temp_c
            sv = "ok"
            if (isinstance(cw, (int, float)) and cw) or (isinstance(me, (int, float)) and me > 0):
                sv = "critical"
            if isinstance(pu, (int, float)) and pu >= wc:
                sv = "critical"
            elif isinstance(pu, (int, float)) and pu >= ww and sv != "critical":
                sv = "warn"
            if isinstance(st, (int, float)) and st >= tc:
                sv = "critical"
            elif isinstance(st, (int, float)) and st >= tw and sv != "critical":
                sv = "warn"
            smart = dict(sd)
            smart.update({"verdict": sv, "source": src, "why": ""})
            if st is not None and temp_c is None:
                temp_c, temp_src = float(st), "smartctl"
            elif isinstance(st, (int, float)) and temp_c is not None:
                temp_c = max(float(temp_c), float(st))
        else:
            smart = {"verdict": "unknown", "source": "fallback", "why": why}

    tw = _env_float("TIMER_HUB_OPS_TEMP_WARN", NVME_TEMP_WARN_C)
    tc = _env_float("TIMER_HUB_OPS_TEMP_CRIT", NVME_TEMP_CRIT_C)
    if temp_c is None:
        tverdict = "unknown"
    else:
        tverdict = "critical" if temp_c >= tc else ("warn" if temp_c >= tw else "ok")

    overall = _verdict_worst(disk.get("verdict"), tverdict, smart.get("verdict"))
    fallback = None
    if smart.get("verdict") == "unknown":
        fallback = "df+sysfs(read-only): SMART/TBW=unknown(%s)" % (smart.get("why") or "unavailable")
    return {
        "name": "disk_nvme",
        "verdict": overall,
        "disk": disk,
        "temperature_c": temp_c,
        "temperature_source": temp_src,
        "temperature_verdict": tverdict,
        "smart": smart,
        "fallback": fallback,
        "checked_at": _iso(now),
    }


# ───────────────────────────── 2) 만료 D-Day 경보 ─────────────────────────────
def _parse_date(s: str) -> datetime | None:
    s = str(s or "").strip()
    if not s:
        return None
    try:
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", s):
            return datetime.fromisoformat(s + "T23:59:59+09:00")
        dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=KST)
        return dt.astimezone(KST)
    except Exception:
        return None


def _read_assigned_date(path: Path, var: str) -> str:
    txt = _read_head(path, 400000)
    if not txt:
        return ""
    m = re.search(r"""^\s*%s\s*=\s*["']([0-9]{4}-[0-9]{2}-[0-9]{2})["']""" % re.escape(var), txt, re.M)
    return m.group(1) if m else ""


def _default_expiries(home=None):
    h = _hermes(home)
    scripts = h / "scripts"
    codex = (os.environ.get("CODEX_EXPIRES_AT", "").strip()
             or _read_assigned_date(scripts / "work_core.py", "CODEX_EXPIRY_DATE")
             or CODEX_EXPIRES_FALLBACK)
    rclone = _read_assigned_date(scripts / "zr_modules" / "zr_core.py", "L21_RCLONE_EXPIRE") or RCLONE_EXPIRES_FALLBACK
    gcp = os.environ.get("TIMER_HUB_OPS_GCP_RESTORE_UNTIL", "").strip() or GCP_PROJECT_RESTORE_UNTIL
    return [
        {"key": "gcp_project_restore", "label": "GCP 프로젝트 복구 마감", "deadline": gcp,
         "source": "Google Cloud 종료 메일(2026-12-20 23:53 KST)"},
        {"key": "codex_workers", "label": "Codex 한시 일꾼 만료", "deadline": codex,
         "source": "CODEX_EXPIRES_AT / work_core.CODEX_EXPIRY_DATE"},
        {"key": "rclone_oauth", "label": "rclone OAuth 만료", "deadline": rclone,
         "source": "zr_core.L21_RCLONE_EXPIRE"},
    ]


# 261228 슬롯4: extra5 계약 얇은 훅 — 261228 슬롯2 기본 ON 승격(EXTRA5_EXPIRY_V1=0 이면 1초 롤백). 관측 전용.
_EXTRA5_EXPIRY_FILE_SOURCES = {
    "codex_workers": ("work_core.py", "CODEX_EXPIRY_DATE"),
    "rclone_oauth": ("zr_modules/zr_core.py", "L21_RCLONE_EXPIRE"),
}


def _extra5_expiry_on() -> bool:
    """기본 ON(261228 슬롯2 승격). 미설정=ON, 명시 '1' 만 ON, '0'/빈값=1초 롤백."""
    v = os.environ.get(EXTRA5_EXPIRY_ENV)
    if v is None:
        return True
    return v.strip() == "1"


def _extra5_expiry_contract():
    """zr_modules/extra5_contracts 지연 import. 없거나 오류면 None(기존 동작 유지)."""
    try:
        here = str(Path(__file__).resolve().parent)
        if here not in sys.path:
            sys.path.insert(0, here)
        from zr_modules import extra5_contracts as _ec
        return _ec
    except Exception:
        return None


def _extra5_expiry_record(it, date_str, *, home=None):
    """check_expiry 항목 → expiry_plan record. 파일에서 읽은 원천과 일치할 때만 verified=True.

    codex_workers ← scripts/work_core.py CODEX_EXPIRY_DATE, rclone_oauth ← scripts/zr_modules/zr_core.py L21_RCLONE_EXPIRE.
    verified_at = 그 원천 파일 mtime. GCP 복구 마감 상수처럼 권위 원천 파일이 없는 항목은 verified=False → UNKNOWN.
    """
    key = str(it.get("key") or "")
    rec = {"id": key or "unknown", "deadline": date_str, "verified": False,
           "source_id": "unverified:%s" % (key or "unknown"), "verified_at": None}
    src = _EXTRA5_EXPIRY_FILE_SOURCES.get(key)
    if not src or not date_str:
        return rec
    rel, var = src
    p = _hermes(home) / "scripts" / rel
    if _read_assigned_date(p, var) != date_str:
        return rec
    try:
        rec["verified"] = True
        rec["source_id"] = "%s#%s" % (rel, var)
        rec["verified_at"] = datetime.fromtimestamp(p.stat().st_mtime, KST)
    except Exception:
        rec["verified"] = False
    return rec


def _extra5_expiry_contract_view(out, now, *, home=None, disk_usage_fn=None):
    """expiry_plan(항목별) + capacity_state(디스크 사용률) 관측값. 기존 verdict/알림은 건드리지 않는다."""
    now_dt = datetime.fromtimestamp(now, KST)
    max_age = _env_float("EXTRA5_EXPIRY_MAX_AGE_HOURS", EXTRA5_EXPIRY_MAX_AGE_HOURS)
    view = {"flag": EXTRA5_EXPIRY_ENV, "enabled": True, "mode": "observe_only",
            "max_age_hours": max_age, "items": [], "capacity": {"state": "UNKNOWN"},
            "note": "observational only — expiry verdict/alerts unchanged"}
    ec = _extra5_expiry_contract()
    if ec is None:
        view["error"] = "extra5_contracts_unavailable"
        return view
    for it in out:
        rec = _extra5_expiry_record(it, str(it.get("date") or ""), home=home)
        try:
            plan = ec.expiry_plan(rec, now_dt, [], max_age_hours=max_age)
        except Exception as exc:  # noqa: BLE001 — 관측 훅 실패가 기존 D-Day 를 막지 않는다
            plan = {"state": "UNKNOWN", "reason": type(exc).__name__, "keys": []}
        view["items"].append({"key": it.get("key"), "state": plan.get("state"), "days": plan.get("days"),
                              "keys": plan.get("keys", []), "batch": plan.get("batch"),
                              "source_id": plan.get("source_id"), "reason": plan.get("reason"),
                              "verified": rec.get("verified")})
    try:
        try:
            u = _disk_usage_cycle("/", disk_usage_fn)
            pct = round(100.0 * u.used / u.total, 1) if getattr(u, "total", 0) else None
        except Exception:
            pct = None
        warn_pct = _env_float("TIMER_HUB_OPS_DISK_WARN", DISK_WARN_PCT)
        crit_pct = _env_float("TIMER_HUB_OPS_DISK_CRIT", DISK_CRIT_PCT)
        cap_ttl = _env_float("EXTRA5_EXPIRY_CAP_MAX_AGE_HOURS", 1.0)
        sample = {"at": now_dt, "value": pct, "unit": "percent"}
        state = ec.capacity_state(sample, now_dt, warn=warn_pct, critical=crit_pct,
                                  unit="percent", max_age_hours=cap_ttl)
        view["capacity"] = {"state": state, "value_pct": pct, "warn": warn_pct, "critical": crit_pct,
                            "unit": "percent", "max_age_hours": cap_ttl, "at": now_dt.isoformat()}
    except Exception as exc:  # noqa: BLE001
        view["capacity"] = {"state": "UNKNOWN", "reason": type(exc).__name__}
    return view


def check_expiry(now=None, *, home=None, items=None, disk_usage_fn=None) -> dict:
    """2) GCP·Codex·OAuth 만료 D-Day. warn<=14일, critical<=3일(또는 지남)."""
    now = _now(now)
    now_dt = datetime.fromtimestamp(now, KST)
    warn_d = int(_env_float("TIMER_HUB_OPS_DDAY_WARN_DAYS", DDAY_WARN_DAYS))
    crit_d = int(_env_float("TIMER_HUB_OPS_DDAY_CRIT_DAYS", DDAY_CRIT_DAYS))
    src = items if items is not None else _default_expiries(home)
    out = []
    for it in src:
        dl = _parse_date(it.get("deadline", ""))
        if dl is None:
            out.append({"key": it.get("key"), "label": it.get("label"), "deadline": it.get("deadline"),
                        "days_left": None, "level": "unknown", "source": it.get("source", "")})
            continue
        days = (dl.date() - now_dt.date()).days
        if now_dt > dl or days < 0:
            level = "critical"
        elif days <= crit_d:
            level = "critical"
        elif days <= warn_d:
            level = "warn"
        else:
            level = "ok"
        out.append({"key": it.get("key"), "label": it.get("label"), "deadline": dl.isoformat(timespec="seconds"),
                    "date": dl.date().isoformat(), "days_left": days, "level": level,
                    "source": it.get("source", "")})
    known = [x for x in out if x["days_left"] is not None]
    nearest = min(known, key=lambda x: x["days_left"]) if known else None
    verdict = _verdict_worst(*[x["level"] for x in out])
    result = {"name": "expiry", "verdict": verdict, "items": out, "nearest": nearest,
              "thresholds": {"warn_days": warn_d, "crit_days": crit_d}}
    if _extra5_expiry_on():
        result["contract"] = _extra5_expiry_contract_view(out, now, home=home, disk_usage_fn=disk_usage_fn)
    return result


# ───────────────────────────── 3) 자료 최신성(HTTP 200 ≠ 신선) ─────────────────────────────
def _http_status(url: str, timeout: float = 2.0) -> int:
    try:
        op = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with op.open(url, timeout=timeout) as r:
            return int(getattr(r, "status", 0) or 0)
    except urllib.error.HTTPError as e:  # noqa: PERF203
        return int(e.code or 0)
    except Exception:
        return 0


def _app_core_route(home=None, app: str = "study") -> str:
    p = _hermes(home) / "services/runtime/dashboard/app_core.json"
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
        route = (d.get("apps") or {}).get(app, {}).get("path")
        if isinstance(route, str) and route.startswith("/"):
            return route
    except Exception:
        pass
    return ""


def check_freshness(now=None, *, home=None, targets=None, fresh_hours=None,
                    http_url="auto", http_status_fn=None, timeout=2.0) -> dict:
    """3) HTTP 200 건강과 별개로 자료 색인 실제 mtime 나이(age > 14h)를 본다."""
    now = _now(now)
    fh_arg = float(fresh_hours) if fresh_hours is not None else None
    env_fh = None
    if fh_arg is None and (os.environ.get("TIMER_HUB_OPS_FRESH_HOURS") or "").strip():
        env_fh = _env_float("TIMER_HUB_OPS_FRESH_HOURS", FRESH_HOURS_DEFAULT)
    fh = fh_arg if fh_arg is not None else (env_fh if env_fh is not None else FRESH_HOURS_DEFAULT)
    if targets is None:
        hc = _home(home) / "hot_cache"
        targets = [
            {"key": "study_index", "label": "공부 자료실 색인", "path": hc / "study_index.db"},
            {"key": "nas_index", "label": "NAS 색인", "path": hc / "nas_index.db"},
            {"key": "knowledge_index", "label": "지식 색인", "path": hc / "knowledge.db"},
        ]
    items = []
    thresholds = {}
    for t in targets:
        p = Path(t["path"]) if not isinstance(t["path"], Path) else t["path"]
        key = t.get("key")
        if fh_arg is not None:
            th = fh_arg
        elif env_fh is not None:
            th = env_fh
        elif t.get("fresh_hours") is not None:
            th = float(t.get("fresh_hours"))
        else:
            th = float(FRESH_HOURS_BY_KEY.get(key, FRESH_HOURS_DEFAULT))
        thresholds[key] = th
        try:
            st = p.stat()
            age_h = round((now - st.st_mtime) / 3600.0, 2)
            if age_h < 0:
                v = "warn"  # 미래 mtime(음수 age)은 시계오차·이상값 — ok 로 뭉개지 않는다
            else:
                v = "warn" if age_h > th else "ok"
            items.append({"key": key, "label": t.get("label"), "path": str(p),
                          "age_h": age_h, "mtime": _iso(st.st_mtime),
                          "size": st.st_size, "verdict": v, "fresh_hours": th})
        except Exception as exc:  # noqa: BLE001
            items.append({"key": key, "label": t.get("label"), "path": str(p),
                          "age_h": None, "mtime": None, "size": None, "verdict": "unknown",
                          "fresh_hours": th, "error": type(exc).__name__})
    # 앱 HTTP 상태(참고용): 200 이어도 위 mtime 이 낡았으면 신선도 경보.
    http_st = None
    url = ""
    if http_url == "auto":
        route = _app_core_route(home)
        if route:
            url = "http://127.0.0.1:8082" + route
    elif http_url:
        url = str(http_url)
    if url:
        http_st = int(http_status_fn(url, timeout) if http_status_fn else _http_status(url, timeout))
    verdict = _verdict_worst(*[x["verdict"] for x in items])
    stale = [("%s %.1fh" % (x["key"], x["age_h"])) for x in items
             if x["verdict"] == "warn" and x.get("age_h") is not None]
    return {"name": "freshness", "verdict": verdict, "fresh_hours": fh,
            "thresholds": thresholds,
            "http_url": url, "http_status": http_st, "items": items, "stale": stale,
            "checked_at": _iso(now)}


# ───────────────────────────── 4) 진행중 ↔ 실제 프로세스·임대 1:1 ─────────────────────────────
def _parse_frontmatter(text: str) -> dict:
    if not text:
        return {}
    m = re.match(r"^\ufeff?---\s*\n(.*?)\n---", text, re.S)
    if not m:
        return {}
    fm = {}
    for line in m.group(1).splitlines():
        if not line or line[0] in " \t#" or ":" not in line:
            continue
        k, v = line.split(":", 1)
        fm[k.strip()] = v.strip().strip('"').strip("'")
    return fm


def _parse_iso_ts(v) -> float | None:
    s = str(v or "").strip()
    if not s:
        return None
    try:
        if s.replace(".", "", 1).isdigit():
            x = float(s)
            return x / 1000.0 if x > 1e12 else x
        dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=KST)
        return dt.timestamp()
    except Exception:
        return None


def _working_grace_cfg():
    """261228 WORKING_GRACE_V1: 회수 정본(queue_gate_helpers.reclaim_decision)과 같은 유예 설정을 읽는다."""
    try:
        ttl = int(os.environ.get("QUEUE_REAP_TTL_SEC") or 1800)
    except Exception:
        ttl = 1800
    try:
        grace = int(os.environ.get("QUEUE_RECLAIM_ASK_GRACE_SEC") or 600)
    except Exception:
        grace = 600
    return max(0, ttl), max(0, grace)


def _own_signal_ts(h: Path, fm: dict, who: str, tid: str) -> float:
    """회수 정본 own_signal_ts(담당 본인 신호)의 가벼운 읽기 전용 재현.

    frontmatter 본인 시각 키 + worker_status/<who>.json(working/busy·같은 티켓) +
    state/agent_state.json(working·같은 티켓) 만 본다. 파일 mtime·남의 댓글은 세지 않는다.
    """
    names = {str(who or "").strip().lower(), str(fm.get("owner") or "").strip().lower()} - {""}
    ts = 0.0
    for k in ("last_progress_at", "progress_at", "heartbeat_at", "last_heartbeat_at", "claimed_at"):
        by = str(fm.get(k[:-3] + "_by") or "").strip().lower()
        if by and by not in names:
            continue
        ts = max(ts, _parse_iso_ts(fm.get(k)) or 0.0)
    w = str(who or "").strip()
    if w and "/" not in w and "\\" not in w and ".." not in w:
        try:
            ws = _read_json_cached(h / "worker_status" / (w + ".json"))
            if isinstance(ws, dict) and str(ws.get("status") or "").strip().lower() in ("working", "busy"):
                rt = str(ws.get("ticket") or "").strip()
                if not (tid and rt and rt != tid):
                    ts = max(ts, _parse_iso_ts(ws.get("updated_at")) or 0.0,
                             _parse_iso_ts(ws.get("last_seen")) or 0.0)
        except Exception:
            pass
        try:
            st = _read_json_cached(h / "state" / "agent_state.json")
            rec = ((st.get("agents") if isinstance(st, dict) else None) or {}).get(w) or {}
            if str(rec.get("state") or "").strip().lower() == "working":
                rt = str(rec.get("ticket") or "").strip()
                if not (tid and rt and rt != tid):
                    ts = max(ts, _parse_iso_ts(rec.get("last_seen")) or 0.0,
                             _parse_iso_ts(rec.get("updated_at")) or 0.0)
        except Exception:
            pass
    return ts


def _gen_match_claim(ev_gen: str, expected_gen: str) -> bool:
    """세대 일치. claim:<who>@<ts> 에서 who 만 빈 레거시 전이(claim:@<ts>)는 ts 가 같으면 일치로 본다."""
    if not ev_gen or not expected_gen:
        return False
    if ev_gen == expected_gen:
        return True
    if (ev_gen.startswith("claim:") and expected_gen.startswith("claim:")
            and "@" in ev_gen and "@" in expected_gen):
        who_ev, ts_ev = ev_gen[len("claim:"):].split("@", 1)
        who_ex, ts_ex = expected_gen[len("claim:"):].split("@", 1)
        if ts_ev == ts_ex and (not who_ev or who_ev == who_ex):
            return True
    return False


def check_working(now=None, *, home=None, queue_db=None, queue_root=None, proc_root="/proc") -> dict:
    """4) '진행중' 표시 ↔ 티켓 lease_token(PID+세대) ↔ queue.db 전이 generation ↔ /proc/PID 대조.

    261228 TIMER_HUB_OPS_WORKING_GRACE_V1(기본 1): 임대 만료만으로는 가짜 working 이 아니다.
      회수 정본(reclaim_decision)처럼 '임대만료 + 본인신호 TTL(30분) + 회수 유예(10분)' 까지
      지나도록 방치된 티켓만 fake 로 세고, 그 전은 reclaim_pending 으로 분리한다.
      롤백: TIMER_HUB_OPS_WORKING_GRACE_V1=0 → 예전처럼 임대 만료 즉시 fake.
    """
    now = _now(now)
    h = _hermes(home)
    qdb = Path(queue_db) if queue_db else h / "state/queue.db"
    qroot = Path(queue_root) if queue_root else h / "local_queue/백로그_큐"
    base_out = {"name": "working", "verdict": "unknown", "board_working_n": None,
                "folder_working_n": None, "token_n": 0, "pid_alive_n": 0, "real_lease_n": 0,
                "weak_lease_n": 0, "fake_working_n": 0, "gen_match_n": 0,
                "reclaim_pending_n": 0, "reclaim_pending_ids": [],
                "fake_ids": [], "mismatches": [], "items": [], "checked_at": _iso(now)}
    _grace_v1 = os.environ.get("TIMER_HUB_OPS_WORKING_GRACE_V1", "1").strip() != "0"
    _ttl_s, _ask_grace_s = _working_grace_cfg()
    if not qdb.exists():
        base_out["error"] = "queue_db_missing"
        return base_out
    try:
        con = sqlite3.connect("file:%s?mode=ro" % qdb, uri=True, timeout=2)
        con.row_factory = None
    except Exception as exc:  # noqa: BLE001
        base_out["error"] = "queue_db_open:" + type(exc).__name__
        return base_out
    try:
        try:
            rows = con.execute(
                "SELECT filename, id, folder, status, claimed_by, lease_until, updated_at, stage "
                "FROM tickets WHERE status='진행중' OR folder='진행중'").fetchall()
        except Exception as exc:  # noqa: BLE001
            base_out["error"] = "queue_db_query:" + type(exc).__name__
            return base_out
        db_ids = set()
        items = []
        # 261229 Day1: 티켓별 events 세대 조회(N+1) → 이 주기 1회 일괄 조회(N→1, seq 최댓값).
        #   TIMER_OPS_CYCLE_CACHE_V1=0 이면 예전 티켓별 조회 그대로.
        _batch_gen, _batch_ok = {}, False
        if _cycle_cache_on() and rows:
            try:
                _tids = list({str(t[1] or Path(str(t[0] or "")).stem) for t in rows})
                if 0 < len(_tids) <= 400:
                    _sel = ("SELECT e.ticket_id, e.generation FROM events e JOIN (SELECT ticket_id, "
                            "MAX(seq) AS mseq FROM events WHERE kind='transition' AND ticket_id IN (%s) "
                            "GROUP BY ticket_id) m ON e.seq=m.mseq" % ",".join("?" * len(_tids)))
                    for _gtid, _ggen in con.execute(_sel, _tids).fetchall():
                        _batch_gen[str(_gtid)] = str(_ggen or "")
                    _batch_ok = True
            except Exception:  # noqa: BLE001
                _batch_gen, _batch_ok = {}, False
        for filename, tid, folder, status, claimed_by, lease_until, updated_at, stage in rows:
            tid = str(tid or Path(str(filename or "")).stem)
            db_ids.add(tid)
            p = qroot / str(filename or "")
            head = _read_head(p, 8000) if p.is_file() else ""
            fm = _parse_frontmatter(head)
            token = str(fm.get("lease_token") or "").strip()
            lu = str(fm.get("lease_until") or lease_until or "").strip()
            cb = str(fm.get("claimed_by") or claimed_by or "").strip()
            ca = str(fm.get("claimed_at") or "").strip()
            pid, gen = None, ""
            if token.count(":") >= 2:
                parts = token.split(":")
                try:
                    pid = int(parts[1])
                except Exception:
                    pid = None
                gen = parts[2]
            pid_alive = bool(pid and os.path.exists(os.path.join(str(proc_root), str(pid))))
            lts = _parse_iso_ts(lu)
            lease_active = bool(lts is not None and lts > now)
            ev_gen = ""
            if _batch_ok:
                ev_gen = _batch_gen.get(tid, "")
            else:
                try:
                    r = con.execute(
                        "SELECT generation FROM events WHERE ticket_id=? AND kind='transition' "
                        "ORDER BY seq DESC LIMIT 1", (tid,)).fetchone()
                    ev_gen = str(r[0] or "") if r else ""
                except Exception:
                    ev_gen = ""
            expected_gen = ("lease_token:" + token) if token else (
                ("claim:%s@%s" % (cb, ca)) if (cb or ca) else "")
            gen_match = _gen_match_claim(ev_gen, expected_gen)
            if pid_alive:
                cat = "live_process"
            elif lease_active and token and gen_match:
                cat = "real_lease"
            elif lease_active:
                cat = "weak_lease"
            else:
                cat = "fake"
            reclaim_deadline = None
            if cat == "fake" and _grace_v1:
                # 261228 WORKING_GRACE_V1: 회수 정본과 같은 기준 — 임대만료 + 본인신호 TTL + 회수 유예까지
                #   지나야 방치(fake). 그 전은 회수 진행 중(reclaim_pending)이라 경고로 세지 않는다.
                _sig = _own_signal_ts(h, fm, cb, tid)
                _asked = _parse_iso_ts(fm.get("reclaim_asked_at")) or 0.0
                if _asked and _sig and _sig > _asked:
                    _asked = 0.0
                _stale_from = max(lts or 0.0, (_sig + _ttl_s) if _sig else 0.0)
                reclaim_deadline = (_asked + _ask_grace_s) if _asked else (_stale_from + _ask_grace_s)
                if now <= reclaim_deadline:
                    cat = "reclaim_pending"
            if not p.is_file():
                base_out["mismatches"].append({"id": tid, "why": "file_missing", "filename": filename})
            elif str(fm.get("status") or "").strip() and str(fm.get("status")).strip() != "진행중":
                base_out["mismatches"].append({"id": tid, "why": "fm_status=" + str(fm.get("status")).strip(),
                                               "filename": filename})
            if folder != "진행중" and status != "진행중":
                base_out["mismatches"].append({"id": tid, "why": "db_status=%s" % status, "filename": filename})
            items.append({"id": tid, "filename": filename, "claimed_by": cb, "stage": stage,
                          "lease_token": token, "lease_pid": pid, "lease_gen": gen,
                          "pid_alive": pid_alive, "lease_active": lease_active,
                          "lease_until": lu, "db_generation": ev_gen, "expected_generation": expected_gen,
                          "gen_match": gen_match, "reclaim_deadline": _iso(reclaim_deadline) if reclaim_deadline else "",
                          "class": cat})
        # 폴더 진행중/**.md 와 db 대조
        folder_ids = set()
        fbase = qroot / "진행중"
        if fbase.is_dir():
            for dp, _dn, fn in os.walk(fbase):
                for f in fn:
                    if not f.endswith(".md") or ".bak" in f or f.startswith("."):
                        continue
                    fp = Path(dp) / f
                    fm = _parse_frontmatter(_read_head(fp, 8000))
                    folder_ids.add(str(fm.get("id") or fp.stem))
        folder_only = sorted(folder_ids - db_ids)
        db_only = sorted(db_ids - folder_ids)
        for x in folder_only:
            base_out["mismatches"].append({"id": x, "why": "folder_only"})
        for x in db_only:
            base_out["mismatches"].append({"id": x, "why": "db_only"})
        fake = [x for x in items if x["class"] == "fake"]
        pending = [x for x in items if x["class"] == "reclaim_pending"]
        # 261228: 레거시 약한임대(토큰 없음 + 세대 claim:일치)는 정상 진행중이다 — 경고 대상에서 뺐다.
        #   세대가 어긋난 약한임대(시각까지 다름)만 경고로 남긴다.
        weak_mismatch = [x for x in items if x["class"] == "weak_lease" and not x.get("gen_match")]
        base_out.update({
            "board_working_n": len(rows),
            "folder_working_n": len(folder_ids),
            "token_n": sum(1 for x in items if x["lease_token"]),
            "pid_alive_n": sum(1 for x in items if x["pid_alive"]),
            "real_lease_n": sum(1 for x in items if x["class"] == "real_lease"),
            "weak_lease_n": sum(1 for x in items if x["class"] in ("weak_lease", "live_process")),
            "weak_mismatch_n": len(weak_mismatch),
            "fake_working_n": len(fake),
            "reclaim_pending_n": len(pending),
            "reclaim_pending_ids": [x["id"] for x in pending],
            "gen_match_n": sum(1 for x in items if x["gen_match"]),
            "fake_ids": [x["id"] for x in fake],
            "items": items,
        })
        if base_out["mismatches"]:
            base_out["verdict"] = "critical"
        elif fake or weak_mismatch or (base_out["weak_lease_n"] and os.environ.get("TIMER_HUB_OPS_WEAK_NOWARN_V1", "1").strip() == "0"):
            base_out["verdict"] = "warn"
        else:
            base_out["verdict"] = "ok"
        return base_out
    finally:
        try:
            con.close()
        except Exception:
            pass


# ───────────────────────────── 5a) 주간 3줄 성적표 ─────────────────────────────
def _count_done(queue_db: Path, d0: float, d1: float):
    try:
        con = sqlite3.connect("file:%s?mode=ro" % queue_db, uri=True, timeout=2)
        try:
            r = con.execute(
                "SELECT COUNT(DISTINCT ticket_id) FROM events WHERE kind='transition' "
                "AND detail LIKE '완료 %' AND ts>=? AND ts<?", (d0, d1)).fetchone()
            return int(r[0]) if r and r[0] is not None else None
        finally:
            con.close()
    except Exception:
        return None


def _receipt_brief(receipts_dir: Path, group: str) -> dict:
    p = receipts_dir / ("hub_core038_%s.json" % group)
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
        # 261228: 허브 규약(run_group)과 같은 해석 — rc=2 는 소프트 경고(부분 실패),
        #   하드 실패로 세지 않고 warn으로 따로 센다. rc=1(또는 그 외)만 실패다.
        #   롤백: TIMER_HUB_OPS_SCORECARD_SOFT_V1=0 → 예전처럼 rc!=0 전부 실패로 셈.
        _soft_v1 = os.environ.get("TIMER_HUB_OPS_SCORECARD_SOFT_V1", "1").strip() != "0"
        if _soft_v1:
            bad = [str(r.get("name")) for r in (d.get("results") or [])
                   if r.get("rc") not in (0, None, 2)]
            warn = [str(r.get("name")) for r in (d.get("results") or []) if r.get("rc") == 2]
        else:
            bad = [str(r.get("name")) for r in (d.get("results") or []) if r.get("rc") not in (0, None)]
            warn = []
        return {"rc": d.get("rc"), "ts": d.get("ts"), "bad": bad, "warn": warn}
    except Exception:
        return {"rc": None, "ts": None, "bad": [], "warn": []}


def weekly_scorecard(now=None, *, home=None, queue_db=None, receipts_dir=None,
                     disk_nvme=None, freshness=None, expiry=None, working=None,
                     gzip_count=None) -> dict:
    """5a) 주간 3줄 성적표 생성 함수 — 완료/허브/자원 3줄. 반환 dict.lines 가 정확히 3줄."""
    now = _now(now)
    h = _hermes(home)
    qdb = Path(queue_db) if queue_db else h / "state/queue.db"
    rdir = Path(receipts_dir) if receipts_dir else h / "state/receipts"
    done_this = _count_done(qdb, now - 7 * 86400, now)
    done_prev = _count_done(qdb, now - 14 * 86400, now - 7 * 86400)
    if working is None:
        working = check_working(now, home=home, queue_db=qdb)
    if disk_nvme is None:
        disk_nvme = check_disk_nvme(now)
    if freshness is None:
        freshness = check_freshness(now, home=home)
    if expiry is None:
        expiry = check_expiry(now, home=home)
    if gzip_count is None:
        gzip_count = count_gzip_candidates(now, home=home)
    if done_this is None:
        d1 = "완료 미확인"
    else:
        delta = (done_this - (done_prev or 0)) if done_prev is not None else None
        d1 = "주간 완료 %d건(전주 %s, %s)" % (
            done_this, ("%d건" % done_prev) if done_prev is not None else "미확인",
            ("%+d" % delta) if delta is not None else "Δ미확인")
    w_n = working.get("board_working_n")
    f_n = working.get("fake_working_n")
    line1 = "%s · 진행중 %s건 · 가짜 working %s건" % (
        d1, w_n if w_n is not None else "미확인", f_n if f_n is not None else "미확인")
    rcs = {g: _receipt_brief(rdir, g) for g in ("3m", "15m", "1h", "daily")}
    rc_txt = " · ".join("%s %s" % (g, ("rc=%s" % rcs[g]["rc"]) if rcs[g]["rc"] is not None else "미확인")
                        for g in ("3m", "15m", "1h", "daily"))
    bad_names = sorted({b for g in rcs for b in rcs[g]["bad"]})
    warn_names = sorted({b for g in rcs for b in (rcs[g].get("warn") or [])})
    line2 = "허브 최근 %s · 실패 항목 %d개%s%s" % (
        rc_txt, len(bad_names), ("(" + ", ".join(bad_names[:4]) + ")") if bad_names else "",
        (" · 경고 %d개(%s)" % (len(warn_names), ", ".join(warn_names[:4]))) if warn_names else "")
    disk = disk_nvme.get("disk") or {}
    temp = disk_nvme.get("temperature_c")
    ages = [x["age_h"] for x in (freshness.get("items") or []) if x.get("age_h") is not None]
    max_age = max(ages) if ages else None
    fh = freshness.get("fresh_hours")
    near = expiry.get("nearest") or {}
    near_txt = ("%s D-%s" % (near.get("key"), near.get("days_left"))) if near else "미확인"
    g_n = gzip_count.get("count")
    g_mb = gzip_count.get("mb")
    line3 = "디스크 %s%% 사용(%sGB 여유) · NVMe %s°C · 자료 신선도 최대 %sh(기준 %sh) · 최근접 만료 %s · gzip 대상 %s건(%sMB, dry-run)" % (
        disk.get("used_pct") if disk.get("used_pct") is not None else "?",
        disk.get("free_gb") if disk.get("free_gb") is not None else "?",
        temp if temp is not None else "?", max_age if max_age is not None else "?",
        int(fh) if isinstance(fh, (int, float)) else "?", near_txt,
        g_n if g_n is not None else "?", g_mb if g_mb is not None else "?")
    lines = [line1, line2, line3]
    return {"name": "weekly", "lines": lines, "done_this_week": done_this, "done_prev_week": done_prev,
            "working": w_n, "fake_working": f_n, "receipts": rcs, "max_age_h": max_age,
            "warn_items": warn_names, "nearest_expiry": near, "gzip_count": g_n, "gzip_mb": g_mb}


# ───────────────────────────── 5b) 30일+ 로그 gzip 대상 건수(dry-run) ─────────────────────────────
def count_gzip_candidates(now=None, *, home=None, dirs=None, min_age_days=None,
                          suffixes=GZIP_SUFFIXES, scan_limit=20000) -> dict:
    """5b) 30일 이상 로그 gzip 대상 건수 — dry-run, delete=0(아무 파일도 건드리지 않는다)."""
    now = _now(now)
    h = _hermes(home)
    min_days = int(min_age_days) if min_age_days is not None else int(
        _env_float("TIMER_HUB_OPS_GZIP_DAYS", GZIP_MIN_AGE_DAYS))
    cut = now - min_days * 86400
    roots = [Path(d) for d in dirs] if dirs is not None else [h / "logs", h / "state"]
    skip_dirs = {"__pycache__", ".git", "node_modules", ".venv", "venv"}
    count, total, scanned = 0, 0, 0
    samples = []
    for root in roots:
        if not root.is_dir():
            continue
        for dp, dn, fn in os.walk(root):
            dn[:] = [d for d in dn if d not in skip_dirs and not d.lower().startswith(("archive", "_archive"))]
            for f in fn:
                scanned += 1
                if scanned > scan_limit:
                    break
                if not f.endswith(suffixes) or f.endswith(".gz"):
                    continue
                p = os.path.join(dp, f)
                try:
                    st = os.stat(p)
                except Exception:
                    continue
                if st.st_mtime < cut:
                    count += 1
                    total += int(st.st_size)
                    if len(samples) < 5:
                        samples.append({"path": os.path.relpath(p, str(_home(home))),
                                        "age_days": int((now - st.st_mtime) // 86400),
                                        "bytes": int(st.st_size)})
            if scanned > scan_limit:
                break
    return {"name": "gzip_candidates", "count": count, "bytes": total,
            "mb": round(total / 1e6, 2), "min_age_days": min_days, "dry_run": True,
            "delete": 0, "scanned": scanned, "samples": samples}


# ───────────────────────────── 6) 철도 법령 개정 해시 감지 (261227-460 · 0토큰) ─────────────────────────────
#   2027-05-15 시험 대비: 국가법령정보센터 공개 페이지(무키)에서 법령 원문을 받아 정규화 텍스트의
#   sha256 만 저장(state/rail_law_hash.json)하고 이전 해시와 비교한다. 원문 내용은 저장하지 않는다.
#   롤백: TIMER_RAIL_LAW_HASH=0 → 즉시 비활성(네트워크 0).
#   호출부: 기존 15분 훅 _hook_timer_hub_ops(timer_hub_core038.py) → run_checks() 안에서 자동 실행.
#           실제 외부 조회는 기본 20시간 간격(하루 1회꼴)로 제한하고, 그 사이에는 저장된 해시를 그대로 쓴다.
#   격리 홈(home 인자 또는 TIMER_HUB_OPS_HOME)에서는 네트워크 조회·파일 쓰기를 하지 않는다.
#   261230-05(C2_RULE_AUDIT_20261230_0153): last_attempt_at / last_success_at 분리 — 실패가
#   다음 20h 캐시에서 ok 로 바뀌지 않는다. 실패 항목만 1h 간격 재시도(성공 항목 20h 유지).
#   1초 롤백: TIMER_RAIL_LAW_SPLIT_V1=0 → 예전 동작(한 시각 checked_at_epoch).
RAIL_LAW_DEFAULT_NAMES = ("철도안전법", "도시철도법", "지방공기업법")
RAIL_LAW_MIN_INTERVAL_H = 20.0
# 261230-05: 마지막 시도와 마지막 유효 성공 분리. 실패 항목만 이 간격으로 자연 재시도한다.
RAIL_LAW_FAIL_RETRY_H = 1.0
RAIL_LAW_STATE_NAME = "rail_law_hash.json"
RAIL_LAW_SCHEMA = "rail_law_hash.v1"


def _rail_law_names(laws=None):
    if laws:
        return [str(x).strip() for x in laws if str(x).strip()]
    env = os.environ.get("TIMER_RAIL_LAW_NAMES", "").strip()
    if env:
        return [x.strip() for x in env.split(",") if x.strip()]
    return list(RAIL_LAW_DEFAULT_NAMES)


def _rail_law_fetch(name: str, timeout: float = 12.0) -> dict:
    """국가법령정보센터 공개 페이지(무키)에서 현행 법령 원문을 받아 정규화 텍스트 sha256 반환."""
    import hashlib
    import http.cookiejar
    import urllib.parse
    cj = http.cookiejar.CookieJar()
    op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj),
                                     urllib.request.ProxyHandler({}))
    op.addheaders = [("User-Agent", "Mozilla/5.0 (hermes-rail-law-hash)")]
    page_url = ("https://www.law.go.kr/" + urllib.parse.quote("법령", safe="") + "/"
                + urllib.parse.quote(name, safe=""))
    with op.open(page_url, timeout=timeout) as r:
        page = r.read().decode("utf-8", "ignore")
    vals = dict(re.findall(r'<input[^>]*id="([A-Za-z0-9_]+)"[^>]*value="([^"]*)"', page))
    if not vals.get("lsiSeq"):
        raise ValueError("lsiSeq_missing")
    m = re.search(r"efYd\s*\?\s*efYd\s*:\s*['\"]([^'\"]+)['\"]", page)
    ef = m.group(1) if m else str(vals.get("efYd") or "")
    data = {"lsiSeq": vals.get("lsiSeq", ""), "lsId": vals.get("lsId", ""),
            "ancYd": vals.get("ancYd", ""), "ancNo": vals.get("ancNo", ""), "efYd": ef,
            "nwJoYnInfo": "Y", "efGubun": "", "chrClsCd": "010202", "ancYnChk": "0",
            "joNo": "", "joBrNo": "", "bylSeq": "", "arSeq": "", "detlYn": ""}
    req = urllib.request.Request(
        "https://www.law.go.kr/LSW/lsInfoR.do",
        data=urllib.parse.urlencode(data).encode("utf-8"),
        headers={"X-Requested-With": "XMLHttpRequest", "Referer": page_url,
                 "Content-Type": "application/x-www-form-urlencoded; charset=UTF-8"})
    with op.open(req, timeout=timeout) as r:
        body = r.read().decode("utf-8", "ignore")
    txt = re.sub(r"<script.*?</script>|<style.*?</style>", " ", body, flags=re.S)
    txt = re.sub(r"<[^>]+>", " ", txt)
    txt = re.sub(r"\s+", " ", txt).strip()
    if len(txt) < 500:
        raise ValueError("body_too_short:%d" % len(txt))
    return {"hash": hashlib.sha256(txt.encode("utf-8")).hexdigest(),
            "lsiSeq": str(vals.get("lsiSeq", "")), "lsId": str(vals.get("lsId", "")),
            "ancYd": str(vals.get("ancYd", "")), "ancNo": str(vals.get("ancNo", "")),
            "efYd": ef, "chars": len(txt)}


def _ymd(s) -> str:
    s = str(s or "")
    return ("%s-%s-%s" % (s[:4], s[4:6], s[6:8])) if re.fullmatch(r"\d{8}", s) else s


def check_rail_law_hash(now=None, *, home=None, state_path=None, laws=None, fetch_fn=None,
                        force=False, dry_run=False, min_interval_h=None) -> dict:
    """6) 철도 법령 원문 해시 비교 — 바뀐 법령만 warn(1회 알림), 같으면 ok, 조회 실패는 기존 해시 보존."""
    now = _now(now)
    out = {"name": "rail_law_hash", "verdict": "ok", "enabled": True, "laws": {},
           "changed": [], "baseline": [], "errors": [], "cached": False,
           "checked_at": _iso(now), "checked_at_epoch": now, "content_stored": False}
    if os.environ.get("TIMER_RAIL_LAW_HASH", "1").strip() == "0":
        out.update({"enabled": False, "skipped": "TIMER_RAIL_LAW_HASH=0"})
        return out
    isolated = (home is not None) or bool(os.environ.get("TIMER_HUB_OPS_HOME", "").strip())
    sp = Path(state_path) if state_path else (_hermes(home) / "state" / RAIL_LAW_STATE_NAME)
    prev = {}
    try:
        if sp.is_file():
            prev = json.loads(sp.read_text(encoding="utf-8"))
            if not isinstance(prev, dict):
                prev = {}
    except Exception:
        prev = {}
    prev_laws = prev.get("laws") if isinstance(prev.get("laws"), dict) else {}
    out["laws"] = dict(prev_laws)
    if fetch_fn is None and isolated and os.environ.get("TIMER_RAIL_LAW_FETCH", "") != "1":
        out["skipped"] = "isolated_home"
        return out
    names = _rail_law_names(laws)
    interval = float(min_interval_h if min_interval_h is not None else
                     _env_float("TIMER_RAIL_LAW_INTERVAL_H", RAIL_LAW_MIN_INTERVAL_H))
    # 261230-05: 마지막 시도와 마지막 유효 성공을 분리한다. 실패는 20h 캐시로 ok 가 되지 않는다.
    split_v1 = os.environ.get("TIMER_RAIL_LAW_SPLIT_V1", "1").strip() != "0"
    last_success_epoch = float(prev.get("last_success_epoch") or prev.get("checked_at_epoch") or 0)
    last_attempt_epoch = float(prev.get("last_attempt_epoch") or prev.get("checked_at_epoch") or 0)
    prev_errors = [e for e in (prev.get("errors") or []) if isinstance(e, dict)]
    prev_failed = {str(e.get("law")) for e in prev_errors if e.get("law") and e.get("law") != "*"}
    if split_v1:
        retry_h = _env_float("TIMER_RAIL_LAW_RETRY_H", RAIL_LAW_FAIL_RETRY_H)
        due = []
        if force:
            due = list(names)
        else:
            for nm in names:
                rec0 = prev_laws.get(nm) if isinstance(prev_laws.get(nm), dict) else None
                if not rec0 or not rec0.get("hash"):
                    due.append(nm)  # 기준선이 없는 법령은 바로 조회
                elif nm in prev_failed:
                    if now - last_attempt_epoch >= retry_h * 3600:
                        due.append(nm)  # 실패 항목만 짧은 간격으로 재시도
                else:
                    se = rec0.get("checked_at_epoch")
                    if se is None:
                        se = _parse_iso_ts(rec0.get("checked_at")) or last_success_epoch
                    if not se or (now - float(se)) >= interval * 3600:
                        due.append(nm)  # 성공 항목은 기존 20h 간격 유지
        if not due:
            # 아직 다음 조회 시각 전 — 저장된 해시만 돌려준다(네트워크 0).
            # 마지막 시도에 실패가 남아 있으면 ok 가 아니라 unknown + stale 로 돌려준다.
            stale_n = sorted(prev_failed | {nm for nm in names if nm not in prev_laws})
            out["verdict"] = "unknown" if stale_n else "ok"
            out["cached"] = True
            out["skipped"] = "interval"
            out["stale"] = stale_n
            out["errors"] = prev_errors
            if stale_n:
                out["degraded"] = True
            out["last_attempt_at"] = prev.get("last_attempt_at") or prev.get("checked_at") or _iso(now)
            out["last_attempt_epoch"] = last_attempt_epoch
            out["last_success_at"] = prev.get("last_success_at") or prev.get("checked_at") or ""
            out["last_success_epoch"] = last_success_epoch
            out["checked_at_epoch"] = last_success_epoch if last_success_epoch else out["checked_at_epoch"]
            out["checked_at"] = prev.get("last_success_at") or prev.get("checked_at") or out["checked_at"]
            return out
        fetch_names = due
    else:
        last_epoch = float(prev.get("checked_at_epoch") or 0)
        if not force and last_epoch and (now - last_epoch) < interval * 3600 \
                and all(n in prev_laws for n in names):
            # 아직 다음 조회 시각 전 — 저장된 해시만 돌려준다(네트워크 0, 경보 0).
            out["verdict"] = "ok"
            out["cached"] = True
            out["skipped"] = "interval"
            out["checked_at_epoch"] = last_epoch
            out["checked_at"] = prev.get("checked_at") or out["checked_at"]
            return out
        fetch_names = list(names)
    fn = fetch_fn or _rail_law_fetch
    new_laws = dict(prev_laws)
    changed, baseline, errors = [], [], []
    fetched = 0
    for nm in fetch_names:
        try:
            d = fn(nm)
            if not isinstance(d, dict) or not d.get("hash"):
                raise ValueError("bad_fetch_result")
            fetched += 1
        except Exception as exc:  # noqa: BLE001
            errors.append({"law": nm, "error": (type(exc).__name__ + ": " + str(exc))[:120]})
            continue
        old = prev_laws.get(nm) if isinstance(prev_laws.get(nm), dict) else {}
        rec = {"hash": str(d.get("hash")), "lsiSeq": str(d.get("lsiSeq") or ""),
               "lsId": str(d.get("lsId") or ""), "ancYd": str(d.get("ancYd") or ""),
               "ancNo": str(d.get("ancNo") or ""), "efYd": str(d.get("efYd") or ""),
               "chars": d.get("chars"), "checked_at": _iso(now), "checked_at_epoch": now}
        if old.get("hash") and old["hash"] != rec["hash"]:
            changed.append({"law": nm, "old_hash": str(old.get("hash"))[:16],
                            "new_hash": rec["hash"][:16],
                            "old_efYd": _ymd(old.get("efYd")), "new_efYd": _ymd(rec["efYd"]),
                            "old_ancYd": _ymd(old.get("ancYd")), "new_ancYd": _ymd(rec["ancYd"]),
                            "old_ancNo": str(old.get("ancNo") or ""), "new_ancNo": rec["ancNo"]})
        elif not old.get("hash"):
            baseline.append(nm)
        new_laws[nm] = rec
    out["laws"] = new_laws
    out["changed"] = changed
    out["baseline"] = baseline
    out["errors"] = errors
    state_doc = {
        "schema": RAIL_LAW_SCHEMA, "checked_at": _iso(now), "checked_at_epoch": now,
        "laws": new_laws, "last_changed": changed, "last_baseline": baseline,
        "errors": errors, "content_stored": False}
    if split_v1:
        failed_now = [str(e.get("law")) for e in errors if e.get("law") and e.get("law") != "*"]
        stale_now = sorted(set(failed_now) | {nm for nm in names if nm not in new_laws})
        ok_now = (not errors) and fetched == len(fetch_names) and fetched > 0
        if changed:
            out["verdict"] = "warn"
        elif errors or fetched == 0:
            out["verdict"] = "unknown"
            out["degraded"] = bool(fetched > 0)
        else:
            out["verdict"] = "ok"
        out["stale"] = stale_now
        out["last_attempt_at"] = _iso(now)
        out["last_attempt_epoch"] = now
        if ok_now:
            out["last_success_at"] = _iso(now)
            out["last_success_epoch"] = now
            out["checked_at"] = _iso(now)
            out["checked_at_epoch"] = now
        else:
            out["last_success_at"] = prev.get("last_success_at") or prev.get("checked_at") or ""
            out["last_success_epoch"] = last_success_epoch
            out["checked_at"] = prev.get("checked_at") or out["checked_at"]
            out["checked_at_epoch"] = last_success_epoch or out["checked_at_epoch"]
        state_doc = {
            "schema": RAIL_LAW_SCHEMA,
            "checked_at": out["checked_at"], "checked_at_epoch": out["checked_at_epoch"],
            "last_attempt_at": out["last_attempt_at"], "last_attempt_epoch": out["last_attempt_epoch"],
            "last_success_at": out["last_success_at"], "last_success_epoch": out["last_success_epoch"],
            "last_attempt_ok": ok_now, "stale": stale_now,
            "laws": new_laws, "last_changed": changed, "last_baseline": baseline,
            "errors": errors, "content_stored": False}
    else:
        if changed:
            out["verdict"] = "warn"
        elif fetched == 0:
            out["verdict"] = "unknown"
        else:
            out["verdict"] = "ok"
    if not dry_run:
        try:
            sp.parent.mkdir(parents=True, exist_ok=True)
            tmp = sp.with_suffix(".json.tmp")
            tmp.write_text(json.dumps(state_doc, ensure_ascii=False, indent=1), encoding="utf-8")
            tmp.replace(sp)
        except OSError as exc:
            out["errors"].append({"law": "*", "error": "state_write:" + type(exc).__name__})
    return out


def rail_law_alerts(rl) -> list:
    """법령 해시 변경 → 1회 경보(해시·시행일·공포 정보만, 원문 내용 0)."""
    alerts = []
    for c in (rl or {}).get("changed") or []:
        nm = c.get("law") or "?"
        alerts.append({
            "key": "timer_hub_ops:rail_law:%s:%s" % (nm, c.get("new_hash") or ""),
            "level": "warn",
            "title": "철도 법령 개정 감지 — %s" % nm,
            "body": "%s 원문 해시 변경 %s→%s · 시행일 %s→%s · 공포 %s(제%s호)→%s(제%s호) · %s" % (
                nm, c.get("old_hash"), c.get("new_hash"), c.get("old_efYd") or "?",
                c.get("new_efYd") or "?", c.get("old_ancYd") or "?", c.get("old_ancNo") or "?",
                c.get("new_ancYd") or "?", c.get("new_ancNo") or "?", (rl or {}).get("checked_at") or "")})
    return alerts


# ───────────────────────────── 7) 7일 자연운영 자동 성적표 (261228 · 0토큰 · 읽기 전용 집계) ─────────────────────────────
#   코덱스 최종 합격 기준: 2026-12-28 00:00 KST(Day 1) ~ 2027-01-04 00:00 KST(7일) 자연 운영 검증을 사람 눈 대신 0원으로 측정.
#   입력(모두 읽기 전용): state/work_core_runs/*.json · state/queue.db(ro) · state/parts_usage_log.jsonl ·
#     state/lessons_work_core.md · state/timer_hub_ops_state.json · state/board_lock_events.jsonl ·
#     state/wave3_e2e_stage_times.jsonl · /proc(고아 프로세스) · load_gate.raw_loads().
#   출력: state/autonomy_7day_scorecard.json (기본 1h 캐시, --dry-run·격리 홈은 쓰기 0).
#   롤백: TIMER_7DAY_SCORECARD_V1=0 → 즉시 비활성(집계·쓰기 0).
SCORECARD_SCHEMA = "autonomy_7day_scorecard.v1"
SCORECARD_START = "2026-12-28T00:00:00+09:00"
SCORECARD_DAYS = 7
SCORECARD_STATE_NAME = "autonomy_7day_scorecard.json"
SCORECARD_INTERVAL_S = 3600.0
SCORECARD_WINDOW_S = 86400
SCORECARD_STATES = ("대기", "진행중", "완료", "제외", "취소", "보류", "보류_중복정리", "제안함")
# 261228 히스토리·합격기준(최소 델타 — 같은 상태 파일 안에만 저장, 롤백 TIMER_7DAY_HISTORY_V1=0)
SCORECARD_HISTORY_FLAG = "TIMER_7DAY_HISTORY_V1"
SCORECARD_HISTORY_MAX = 14
# 261228 복합3: ops_state 신선도 가드 — state ts 가 16분 넘게 늙었거나 경고가 1건 이상이면
#   낡은 스냅샷을 믿지 않고 run_checks(now) 를 1회 직접 돌려 최신값을 쓴다. 롤백 SCORECARD_OPS_FRESH_V1=0.
SCORECARD_OPS_FRESH_FLAG = "SCORECARD_OPS_FRESH_V1"
SCORECARD_OPS_FRESH_MAX_AGE_S = 16 * 60.0
_SCORECARD_OPS_REFRESH_DEPTH = 0
SCORECARD_PASS_DEFS = (
    ("strict_pct", "일관성 strict", "≥95%", ">=", 95.0, "%"),
    ("ops_alerts", "ops 경고", "0건", "==", 0, "건"),
    ("orphans", "숨은 고아 프로세스", "0건", "==", 0, "건"),
    ("load1", "load1", "<15", "<", 15.0, ""),
    ("lock_max_s", "board.lock 최대 대기", "≤30s", "<=", 30.0, "s"),
    ("done_24h", "24h 완료", "≥70건", ">=", 70, "건"),
)


def _scorecard_stats(vals, digits: int = 1) -> dict:
    """숫자 목록 → n·중앙값·p95(최근접 순위). 값 없으면 null(추정 0 금지)."""
    xs = sorted(float(v) for v in vals if isinstance(v, (int, float)) and not isinstance(v, bool))
    n = len(xs)
    if not n:
        return {"n": 0, "median": None, "p95": None}
    med = xs[n // 2] if n % 2 else (xs[n // 2 - 1] + xs[n // 2]) / 2.0
    idx = max(0, min(n - 1, ((95 * n + 99) // 100) - 1))
    return {"n": n, "median": round(med, digits), "p95": round(xs[idx], digits)}


def _fmt_dur_s(sec) -> str:
    if sec is None or not isinstance(sec, (int, float)):
        return "미측정"
    s = float(sec)
    if s >= 3600:
        return "%.1fh" % (s / 3600.0)
    if s >= 60:
        return "%.1fm" % (s / 60.0)
    return "%.1fs" % s


def _fmt_dur_ms(ms) -> str:
    if ms is None or not isinstance(ms, (int, float)):
        return "미측정"
    return _fmt_dur_s(float(ms) / 1000.0)


def scorecard_strict_verify(report) -> bool:
    """strict 검증 통과: verify.ok is True(skipped 제외) · checks 비어있지 않고 전부 ok True · rc 있으면 정확히 int 0."""
    r = report if isinstance(report, dict) else {}
    v = r.get("verify") if isinstance(r.get("verify"), dict) else {}
    if v.get("ok") is not True or v.get("skipped"):
        return False
    checks = v.get("checks") or []
    if not checks:
        return False
    for c in checks:
        if not isinstance(c, dict) or c.get("ok") is not True:
            return False
        if c.get("rc") is not None and not (type(c.get("rc")) is int and c.get("rc") == 0):
            return False
    for holder in (r, v):
        if holder.get("rc") is not None and not (type(holder.get("rc")) is int and holder.get("rc") == 0):
            return False
    return True


def _scorecard_window(now: float) -> dict:
    start = _parse_iso_ts(SCORECARD_START)
    start = float(start if start is not None else 1798383600.0)
    end = start + SCORECARD_DAYS * 86400.0
    elapsed = now - start
    raw_day = int(elapsed // 86400.0) + 1 if elapsed >= 0 else 0
    day_n = max(0, min(SCORECARD_DAYS, raw_day))
    complete = elapsed >= SCORECARD_DAYS * 86400.0
    return {"start": SCORECARD_START, "start_epoch": start, "end": _iso(end), "end_epoch": end,
            "day_n": day_n, "days_total": SCORECARD_DAYS,
            "days_left": max(0, SCORECARD_DAYS - day_n), "complete": complete,
            "recent_window_hours": SCORECARD_WINDOW_S // 3600}


def _scorecard_runs(now: float, runs_dir: Path, d0: float) -> dict:
    out = {"available": False, "runs": 0, "strict_pass": 0, "strict_pass_pct": None,
           "verify_ok": 0, "skipped": 0, "failed": 0, "fail_reasons": [], "outcomes": {},
           "strict_rule": "verify.ok is True(skipped 제외) + 모든 check.ok True + rc 가 있으면 정확히 int 0"}
    try:
        if not runs_dir.is_dir():
            out["error"] = "runs_dir_missing"
            return out
        files = glob.glob(str(runs_dir / "*.json"))
    except Exception as exc:  # noqa: BLE001
        out["error"] = type(exc).__name__
        return out
    out["available"] = True
    reasons = {}
    outcomes = {}
    for f in files:
        try:
            mt = os.path.getmtime(f)
            if mt < d0 or mt > now + 300:
                continue
            with open(f, encoding="utf-8", errors="ignore") as fh:
                d = json.load(fh)
        except Exception:
            continue
        if not isinstance(d, dict):
            continue
        out["runs"] += 1
        v = d.get("verify") if isinstance(d.get("verify"), dict) else {}
        if v.get("ok") is True:
            out["verify_ok"] += 1
        if v.get("ok") is True and v.get("skipped"):
            out["skipped"] += 1
            reasons["skipped"] = reasons.get("skipped", 0) + 1
        elif scorecard_strict_verify(d):
            out["strict_pass"] += 1
        else:
            out["failed"] += 1
            bad = sorted({str(c.get("tool") or "?") for c in (v.get("checks") or [])
                          if isinstance(c, dict) and c.get("ok") is not True})
            if bad:
                key = "fail:" + ",".join(bad)
            elif v.get("reason"):
                key = str(v.get("reason"))
            else:
                key = "verify_not_ok"
            reasons[key] = reasons.get(key, 0) + 1
        oc = str(d.get("outcome"))
        outcomes[oc] = outcomes.get(oc, 0) + 1
    if out["runs"]:
        out["strict_pass_pct"] = round(100.0 * out["strict_pass"] / out["runs"], 1)
    out["fail_reasons"] = [{"reason": k, "count": c} for k, c in sorted(reasons.items(), key=lambda kv: (-kv[1], kv[0]))[:8]]
    out["outcomes"] = outcomes
    return out


def _scorecard_queue(now: float, qdb: Path, d0: float) -> dict:
    out = {"available": False, "done_24h": None, "lead_time_s": {"n": 0, "median": None, "p95": None},
           "tickets_24h": None, "reclaim_extra_24h": None, "reclaim_tickets_24h": None,
           "bounce_24h": None, "reclaim_bounce_24h": None, "top_reclaim": [],
           "ownership_move_24h": None, "reclaim_extra_real_24h": None, "reclaim_bounce_real_24h": None}
    if not qdb.exists():
        out["error"] = "queue_db_missing"
        return out
    try:
        con = sqlite3.connect("file:%s?mode=ro" % qdb, uri=True, timeout=2)
    except Exception as exc:  # noqa: BLE001
        out["error"] = "queue_db_open:" + type(exc).__name__
        return out
    try:
        done_rows = con.execute(
            "SELECT ticket_id, MIN(ts), MAX(CASE WHEN kind='transition' AND detail LIKE '완료 %' THEN ts END) "
            "FROM events WHERE ticket_id IN (SELECT DISTINCT ticket_id FROM events WHERE kind='transition' "
            "AND detail LIKE '완료 %' AND ts>=? AND ts<?) GROUP BY ticket_id", (d0, now)).fetchall()
        done_ids = [r[0] for r in done_rows if r and r[0] is not None]
        leads = [(float(r[2]) - float(r[1])) for r in done_rows
                 if r and isinstance(r[1], (int, float)) and isinstance(r[2], (int, float)) and r[2] >= r[1]]
        rows = con.execute(
            "SELECT ticket_id, detail FROM events WHERE kind='transition' AND ts>=? AND ts<? "
            "ORDER BY ticket_id, seq", (d0, now)).fetchall()
        by = {}
        for tid, detail in rows:
            tok = str(detail or "").split(" ", 1)[0]
            by.setdefault(str(tid), []).append(tok)
        claims = {}
        bounce = 0
        ownership_move = 0
        for tid, toks in by.items():
            c = sum(1 for t in toks if t == "진행중")
            claims[tid] = c
            prev = ""
            for t in toks:
                # 261228 SLOT4: 같은 진행중 안에서 담당자 폴더만 바뀐 소유권 이동(허수 재선점)을 분리 집계한다.
                #   기존 숫자(reclaim_extra_24h·reclaim_bounce_24h)는 그대로 두고 별도 필드로 병기한다.
                if prev == "진행중" and t == "진행중":
                    ownership_move += 1
                if prev == "진행중" and t in ("대기", "제외", "보류", "보류_중복정리"):
                    bounce += 1
                if t in SCORECARD_STATES:
                    prev = t
        reclaim_extra = sum(max(0, c - 1) for c in claims.values())
        ownership_move_val = None
        reclaim_extra_real = None
        reclaim_bounce_real = None
        if os.environ.get("SCORECARD_OWNERSHIP_SPLIT_V1", "1").strip() != "0":
            ownership_move_val = min(ownership_move, reclaim_extra)
            reclaim_extra_real = max(0, reclaim_extra - ownership_move_val)
            reclaim_bounce_real = reclaim_extra_real + bounce
        reclaim_tickets = sum(1 for c in claims.values() if c >= 2)
        top = sorted(((t, c) for t, c in claims.items() if c >= 2), key=lambda kv: (-kv[1], kv[0]))[:5]
        out.update({"available": True, "done_24h": len(done_ids),
                    "lead_time_s": _scorecard_stats(leads),
                    "tickets_24h": len(by), "reclaim_extra_24h": reclaim_extra,
                    "reclaim_tickets_24h": reclaim_tickets, "bounce_24h": bounce,
                    "reclaim_bounce_24h": reclaim_extra + bounce,
                    "ownership_move_24h": ownership_move_val,
                    "reclaim_extra_real_24h": reclaim_extra_real,
                    "reclaim_bounce_real_24h": reclaim_bounce_real,
                    "top_reclaim": [{"ticket": t, "claims": c} for t, c in top]})
        return out
    except Exception as exc:  # noqa: BLE001
        out["error"] = "queue_db_query:" + type(exc).__name__
        return out
    finally:
        try:
            con.close()
        except Exception:
            pass


def _scorecard_e2e(now: float, e2e_log: Path, d0: float) -> dict:
    out = {"available": False, "records_24h": 0, "total_ms": {"n": 0, "median": None, "p95": None},
           "stages_ms": {}}
    if not e2e_log.exists():
        out["error"] = "e2e_log_missing"
        return out
    totals, stages = [], {}
    try:
        with open(e2e_log, encoding="utf-8", errors="ignore") as fh:
            for ln in fh:
                ln = ln.strip()
                if not ln:
                    continue
                try:
                    d = json.loads(ln)
                except Exception:
                    continue
                ts = _parse_iso_ts(d.get("ts"))
                if ts is None or ts < d0 or ts > now + 300:
                    continue
                out["records_24h"] += 1
                if isinstance(d.get("total_ms"), (int, float)) and not isinstance(d.get("total_ms"), bool):
                    totals.append(d["total_ms"])
                for k, v in (d.get("stages_ms") or {}).items():
                    if isinstance(v, (int, float)) and not isinstance(v, bool):
                        stages.setdefault(str(k), []).append(v)
    except Exception as exc:  # noqa: BLE001
        out["error"] = type(exc).__name__
        return out
    out["available"] = True
    out["total_ms"] = _scorecard_stats(totals)
    out["stages_ms"] = {k: _scorecard_stats(v) for k, v in sorted(stages.items())}
    return out


def _scorecard_ops_state_from(overall, ts, alerts) -> dict:
    """overall·ts·alerts 목록 → 성적표 ops_state 요약(파일 스냅샷·직접 실행 공용)."""
    alerts = alerts if isinstance(alerts, list) else []
    warn = sum(1 for a in alerts if isinstance(a, dict) and a.get("level") == "warn")
    crit = sum(1 for a in alerts if isinstance(a, dict) and a.get("level") == "critical")
    return {"available": True, "overall": overall, "ts": ts,
            "alerts_total": len(alerts), "warn": warn, "critical": crit,
            "alert_keys": [str(a.get("key")) for a in alerts[:8] if isinstance(a, dict)]}


def _scorecard_ops_state(state_path: Path, now: float | None = None, home=None,
                         fresh_ops: dict | None = None) -> dict:
    """state/timer_hub_ops_state.json 요약 + 261228 복합3 신선도 가드.
    - run_checks 안에서는 이미 계산한 최신 overall/alerts 를 fresh_ops 로 받아 그대로 쓴다(중복 실행 0).
    - 단독 --scorecard 처럼 fresh_ops 가 없을 때는 state ts 가 16분 초과로 늙었거나
      alerts_total>0 이면 run_checks(now) 를 1회 직접 돌려 최신값을 쓴다(읽기 전용·0토큰).
    - 롤백 SCORECARD_OPS_FRESH_V1=0 → 예전처럼 state 파일만 읽는다."""
    global _SCORECARD_OPS_REFRESH_DEPTH
    fresh_on = os.environ.get(SCORECARD_OPS_FRESH_FLAG, "1").strip() != "0"
    if fresh_on and isinstance(fresh_ops, dict):
        out = _scorecard_ops_state_from(fresh_ops.get("overall"), fresh_ops.get("ts"),
                                        fresh_ops.get("alerts"))
        out["fresh_source"] = "run_checks"
        return out
    out = {"available": False, "overall": None, "ts": None, "alerts_total": None,
           "warn": None, "critical": None, "alert_keys": []}
    d = None
    read_ok = False
    try:
        d = json.loads(Path(state_path).read_text(encoding="utf-8"))
        read_ok = True
    except Exception as exc:  # noqa: BLE001
        out["error"] = type(exc).__name__
    if read_ok and isinstance(d, dict):
        out = _scorecard_ops_state_from(d.get("overall"), d.get("ts"), d.get("alerts"))
    elif read_ok:
        out["error"] = "bad_state"
    if fresh_on and now is not None and _SCORECARD_OPS_REFRESH_DEPTH == 0:
        ts_e = _parse_iso_ts(d.get("ts")) if isinstance(d, dict) else None
        stale = ts_e is None or (float(now) - ts_e) > SCORECARD_OPS_FRESH_MAX_AGE_S
        has_alert = bool(out.get("available")) and (out.get("alerts_total") or 0) > 0
        if stale or has_alert:
            _SCORECARD_OPS_REFRESH_DEPTH += 1
            try:
                res = run_checks(now, home=home)
                fresh = _scorecard_ops_state_from(res.get("overall"), res.get("ts"), res.get("alerts"))
                fresh["fresh_source"] = "run_checks"
                return fresh
            except Exception as exc:  # noqa: BLE001
                out["fresh_error"] = type(exc).__name__
            finally:
                _SCORECARD_OPS_REFRESH_DEPTH -= 1
    return out


def _scorecard_board_lock(now: float, state_dir: Path, d0: float, proc_root: str = "/proc") -> dict:
    out = {"available": False, "events_24h": 0, "busy_24h": 0, "waited_24h": 0,
           "stale_takeover_24h": 0, "wait_ms": {"n": 0, "median": None, "p95": None}, "wait_ms_max": None,
           "lock_exists": False, "lock_age_s": None, "lock_content": "", "holder_pid_alive": None}
    lp = Path(state_dir).parent / "locks" / "board.lock"
    try:
        st = lp.stat()
        out["lock_exists"] = True
        out["lock_age_s"] = round(max(0.0, now - st.st_mtime), 1)
        out["lock_content"] = _read_head(lp, 120).strip()
        try:
            pid = int(out["lock_content"].split()[0])
            out["holder_pid_alive"] = os.path.exists(os.path.join(str(proc_root), str(pid)))
        except Exception:
            out["holder_pid_alive"] = None
    except Exception:
        pass
    ev = Path(state_dir) / "board_lock_events.jsonl"
    waits = []
    try:
        with open(ev, encoding="utf-8", errors="ignore") as fh:
            for ln in fh:
                ln = ln.strip()
                if not ln:
                    continue
                try:
                    d = json.loads(ln)
                except Exception:
                    continue
                ts = _parse_iso_ts(d.get("ts"))
                if ts is None or ts < d0 or ts > now + 300:
                    continue
                out["available"] = True
                out["events_24h"] += 1
                act = str(d.get("action") or "")
                if act == "board_busy":
                    out["busy_24h"] += 1
                if act in ("stale_takeover", "stale_takeover_retry"):
                    out["stale_takeover_24h"] += 1
                wm = d.get("wait_ms")
                if isinstance(wm, (int, float)) and not isinstance(wm, bool) and wm > 0:
                    waits.append(wm)
                    out["waited_24h"] += 1
    except Exception:
        pass
    if out["lock_exists"]:
        out["available"] = True
    if waits:
        out["wait_ms"] = _scorecard_stats(waits)
        out["wait_ms_max"] = round(max(waits), 1)
    return out


def _scorecard_systemd_unit_for_pid(pid: str, proc_root: str = "/proc") -> str:
    """정식 systemd 서비스(.service) 소속이면 유닛 경로 반환, 아니면 ''.
    /proc/<pid>/cgroup 우선, 비어 읽히면 systemctl show 로 폴백(읽기 전용)."""
    try:
        txt = (Path(proc_root) / pid / "cgroup").read_text(encoding="utf-8", errors="ignore")
    except Exception:
        txt = ""
    for ln in txt.splitlines():
        part = ln.rsplit(":", 1)[-1].strip()
        if part.endswith(".service"):
            return part
    if not txt.strip() and str(proc_root) == "/proc":
        try:
            r = subprocess.run(["systemctl", "show", "-p", "Id", "--value", str(pid)],
                               capture_output=True, text=True, timeout=2)
            unit = (r.stdout or "").strip()
            if r.returncode == 0 and unit.endswith(".service"):
                return unit
        except Exception:
            pass
    return ""


def _scorecard_hidden_daemons(proc_root: str = "/proc") -> dict:
    """내 uid 고아(PPid==1) 프로세스 중 ~/.hermes 스크립트(숨은 데몬)만 센다. 있을 때만 samples.
    261228: 정식 systemd 서비스(.service) 소속(PID 677636 오탐)은 제외. 롤백 TIMER_ORPHAN_SYSTEMD_FILTER_V1=0."""
    filter_on = os.environ.get("TIMER_ORPHAN_SYSTEMD_FILTER_V1", "1").strip() != "0"
    rule = "내 uid · PPid==1 · cmdline 에 .hermes 포함" + (" · systemd .service 제외" if filter_on else "")
    out = {"available": False, "rule": rule, "count": None, "other_orphans": None}
    try:
        names = [x for x in os.listdir(str(proc_root)) if x.isdigit()]
    except Exception as exc:  # noqa: BLE001
        out["error"] = type(exc).__name__
        return out
    uid, me = os.getuid(), os.getpid()
    hits, other = [], 0
    for p in names:
        try:
            if int(p) == me:
                continue
            st_txt = _read_head(Path(proc_root) / p / "status", 4000)
            mu = re.search(r"^Uid:\s+(\d+)", st_txt, re.M)
            mp = re.search(r"^PPid:\s+(\d+)", st_txt, re.M)
            if not mu or int(mu.group(1)) != uid or not mp or int(mp.group(1)) != 1:
                continue
            raw = (Path(proc_root) / p / "cmdline").read_bytes() if os.path.exists(os.path.join(str(proc_root), p, "cmdline")) else b""
            cmd = raw.replace(b"\0", b" ").decode("utf-8", "ignore").strip()
            if not cmd or "systemd --user" in cmd:
                continue
            if ".hermes/" in cmd:
                hits.append({"pid": int(p), "cmd": cmd[:160]})
            else:
                other += 1
        except Exception:
            continue
    filtered = []
    if filter_on and hits:
        kept = []
        for h in hits:
            unit = _scorecard_systemd_unit_for_pid(str(h["pid"]), proc_root)
            if unit:
                filtered.append(dict(h, unit=unit))
            else:
                kept.append(h)
        hits = kept
    out.update({"available": True, "count": len(hits), "other_orphans": other,
                "systemd_filter": "on" if filter_on else "off", "systemd_filtered": len(filtered)})
    if filtered:
        out["systemd_filtered_samples"] = filtered[:5]
    if hits:
        out["samples"] = hits[:5]
    return out


def _scorecard_learning(now: float, state_dir: Path, d0: float) -> dict:
    out = {"parts_usage_available": False, "lessons_available": False,
           "parts_usage_24h": None, "parts_usage_total": None, "parts_usage_ok_24h": None,
           "parts_usage_verified_24h": None, "lessons_registered": None, "lessons_success": None,
           "lessons_failure": None, "lessons_better_way": None, "candidates_registered": None}
    ul = state_dir / "parts_usage_log.jsonl"
    if ul.exists():
        total = ok24 = v24 = n24 = 0
        try:
            with open(ul, encoding="utf-8", errors="ignore") as fh:
                for ln in fh:
                    ln = ln.strip()
                    if not ln:
                        continue
                    try:
                        d = json.loads(ln)
                    except Exception:
                        continue
                    total += 1
                    ts = _parse_iso_ts(d.get("ts"))
                    if ts is not None and d0 <= ts <= now + 300:
                        n24 += 1
                        if d.get("ok") is True:
                            ok24 += 1
                        if d.get("verified") is True or ("verified" not in d and d.get("ok") is True):
                            v24 += 1
            out.update({"parts_usage_available": True, "parts_usage_total": total,
                        "parts_usage_24h": n24, "parts_usage_ok_24h": ok24, "parts_usage_verified_24h": v24})
        except Exception:
            pass
    lp = state_dir / "lessons_work_core.md"
    if lp.exists():
        try:
            lines = lp.read_text(encoding="utf-8", errors="ignore").splitlines()
            succ = sum(1 for x in lines if x.startswith("+ "))
            fail = sum(1 for x in lines if x.startswith("- "))
            better = sum(1 for x in lines if "[BETTER_WAY" in x)
            out.update({"lessons_available": True, "lessons_success": succ, "lessons_failure": fail,
                        "lessons_better_way": better, "lessons_registered": succ + fail})
        except Exception:
            pass
    cp = state_dir / "lessons_work_core_candidates.md"
    if cp.exists():
        try:
            out["candidates_registered"] = sum(1 for x in cp.read_text(encoding="utf-8", errors="ignore").splitlines()
                                               if x.strip())
        except Exception:
            pass
    return out


def _scorecard_one_line(sc: dict) -> str:
    m = sc.get("metrics") or {}
    w = sc.get("window") or {}
    c1 = m.get("consistency") or {}
    c2 = m.get("compounding") or {}
    c3 = m.get("autonomy_maintenance") or {}
    c4 = m.get("stage_times") or {}
    pct = c1.get("strict_pass_pct")
    rate = ("%s%%(%s/%s)" % (pct, c1.get("strict_pass"), c1.get("runs"))) if pct is not None else "미측정"
    rb = c1.get("reclaim_bounce_24h")
    rb_own = c1.get("ownership_move_24h")
    rb_real = c1.get("reclaim_bounce_real_24h")
    if rb is None:
        rb_txt = "미측정"
    elif isinstance(rb_own, int) and isinstance(rb_real, int):
        # 261228 SLOT4: 진행중→진행중 소유권 이동(허수)을 분리 표기 — 기존 숫자 병기
        rb_txt = "%s(24h · 진행중→진행중 허수 %s 분리 → 실제 %s)" % (rb, rb_own, rb_real)
    else:
        rb_txt = "%s(24h)" % rb
    done = c2.get("done_24h")
    ops = c3.get("ops_state") or {}
    ops_txt = (("%s(warn %s·crit %s)" % (ops.get("alerts_total"), ops.get("warn"), ops.get("critical")))
               if ops.get("available") else "미측정")
    load1 = c3.get("load1")
    lead = ((c4.get("queue_lead_time_s") or {}).get("median"))
    lead_p95 = ((c4.get("queue_lead_time_s") or {}).get("p95"))
    parts = c2.get("parts_usage_24h")
    lessons = c2.get("lessons_registered")
    return ("7일 자율 D%s/%s(남은 %s일) · 일관성 strict %s · 재선점+반송 %s · 완료 %s건 · "
            "부품로그 %s vs 교훈 %s · 경고 %s · load1 %s · 접수→완료 중앙 %s(p95 %s)") % (
        w.get("day_n"), w.get("days_total"), w.get("days_left"), rate,
        rb_txt, done if done is not None else "미측정",
        parts if parts is not None else "미측정", lessons if lessons is not None else "미측정",
        ops_txt, ("%.2f" % load1) if isinstance(load1, (int, float)) else "미측정",
        _fmt_dur_s(lead), _fmt_dur_s(lead_p95))


def _scorecard_crit_current_txt(key: str, val) -> str:
    if val is None or isinstance(val, bool) or not isinstance(val, (int, float)):
        return "미측정"
    if key == "strict_pct":
        return "%.1f%%" % float(val)
    if key == "lock_max_s":
        return "%.1fs" % float(val)
    if key == "load1":
        return "%.2f" % float(val)
    return "%s건" % val


def _scorecard_pass_criteria(metrics: dict) -> dict:
    """핵심 합격선 6줄: strict≥95% · ops경고 0 · 고아 0 · load1<15 · lock_max≤30s · 완료≥70건 (+ pass_count/total)."""
    m = metrics if isinstance(metrics, dict) else {}
    c1 = m.get("consistency") or {}
    c2 = m.get("compounding") or {}
    c3 = m.get("autonomy_maintenance") or {}
    ops = c3.get("ops_state") or {}
    daemons = c3.get("hidden_daemons") or {}
    lock = c3.get("board_lock") or {}
    lock_max = lock.get("wait_ms_max")
    if isinstance(lock_max, (int, float)) and not isinstance(lock_max, bool):
        lock_max_s = round(float(lock_max) / 1000.0, 1)
    elif lock.get("available"):
        lock_max_s = 0.0  # 24h 대기 이벤트 없음 = 최대 0s
    else:
        lock_max_s = None
    currents = {
        "strict_pct": c1.get("strict_pass_pct"),
        "ops_alerts": ops.get("alerts_total") if ops.get("available") else None,
        "orphans": daemons.get("count") if daemons.get("available") else None,
        "load1": c3.get("load1"),
        "lock_max_s": lock_max_s,
        "done_24h": c2.get("done_24h"),
    }
    criteria, lines = [], []
    pass_count = 0
    unmeasured = 0
    for key, label, target, op, target_value, unit in SCORECARD_PASS_DEFS:
        cur = currents.get(key)
        if cur is None or isinstance(cur, bool) or not isinstance(cur, (int, float)):
            ok = None
            unmeasured += 1
        else:
            if op == ">=":
                ok = cur >= target_value
            elif op == "<=":
                ok = cur <= target_value
            elif op == "<":
                ok = cur < target_value
            else:
                ok = cur == target_value
            if ok:
                pass_count += 1
        status = "통과" if ok is True else ("미달" if ok is False else "미측정")
        ln = "%s %s (목표 %s) — %s" % (label, _scorecard_crit_current_txt(key, cur), target, status)
        lines.append(ln)
        criteria.append({"key": key, "label": label, "target": target, "target_value": target_value,
                         "op": op, "current": cur, "unit": unit, "pass": ok, "line": ln})
    total = len(criteria)
    summary = "합격 %d/%d%s" % (pass_count, total, (" (미측정 %d)" % unmeasured) if unmeasured else "")
    return {"schema": "autonomy_7day_pass_criteria.v1", "total": total, "pass_count": pass_count,
            "unmeasured": unmeasured, "all_pass": pass_count == total, "summary": summary,
            "criteria": criteria, "lines": lines}


def _scorecard_daily_entry(now: float, win: dict, one_line: str, pass_criteria: dict) -> dict:
    """그날 1줄 요약 엔트리(날짜 키 = KST YYYY-MM-DD)."""
    pc = pass_criteria if isinstance(pass_criteria, dict) else {}
    crit = {c.get("key"): c.get("current") for c in (pc.get("criteria") or []) if isinstance(c, dict)}
    pc_txt = "%s/%s" % (pc.get("pass_count"), pc.get("total"))
    return {
        "date": datetime.fromtimestamp(now, KST).strftime("%Y-%m-%d"),
        "day_n": win.get("day_n"),
        "generated_at": _iso(now),
        "line": "%s · 합격 %s" % (one_line, pc_txt),
        "pass": pc_txt,
        "strict_pass_pct": crit.get("strict_pct"),
        "ops_alerts": crit.get("ops_alerts"),
        "orphans": crit.get("orphans"),
        "load1": crit.get("load1"),
        "lock_max_s": crit.get("lock_max_s"),
        "done_24h": crit.get("done_24h"),
    }


def _scorecard_merge_history(prev_history, entry: dict, max_n: int = SCORECARD_HISTORY_MAX) -> list:
    """날짜별 1줄 누적: 같은 날 덮어쓰기, 새 날 추가, 날짜 오름차순 최근 max_n줄만 유지."""
    by = {}
    if isinstance(prev_history, list):
        for e in prev_history:
            if isinstance(e, dict) and isinstance(e.get("date"), str) and e["date"]:
                by[e["date"]] = e
    if isinstance(entry, dict) and isinstance(entry.get("date"), str) and entry["date"]:
        by[entry["date"]] = entry
    dates = sorted(by.keys())
    if max_n and len(dates) > max_n:
        dates = dates[-max_n:]
    return [by[d] for d in dates]


def check_7day_autonomy_scorecard(now=None, *, home=None, state_path=None, dry_run=False, force=False,
                                  interval_s=None, proc_root: str = "/proc", ops_fresh=None) -> dict:
    """7) 7일 자연운영 자동 성적표 — 읽기 전용 집계 + state/autonomy_7day_scorecard.json 1곳 원자적 저장(1h 캐시).
    261228 최소 델타: 같은 파일 안에 daily_history(날짜별 1줄·최대 14줄) + pass_criteria(합격선 6). 롤백 TIMER_7DAY_HISTORY_V1=0."""
    now = _now(now)
    if _SCORECARD_OPS_REFRESH_DEPTH > 0:
        # 261228 복합3: _scorecard_ops_state 가 신선도 갱신으로 run_checks 를 다시 부른 경우의 재귀 차단
        return {"name": "autonomy_7day_scorecard", "enabled": False, "verdict": "ok",
                "skipped": "nested_ops_refresh"}
    if os.environ.get("TIMER_7DAY_SCORECARD_V1", "1").strip() == "0":
        return {"name": "autonomy_7day_scorecard", "enabled": False, "verdict": "ok",
                "skipped": "TIMER_7DAY_SCORECARD_V1=0",
                "one_line": "7일 자연운영 성적표 꺼짐(TIMER_7DAY_SCORECARD_V1=0)"}
    sd = _hermes(home) / "state"
    isolated = (home is not None) or bool(os.environ.get("TIMER_HUB_OPS_HOME", "").strip())
    sp = Path(state_path) if state_path else (sd / SCORECARD_STATE_NAME)
    interval = float(interval_s if interval_s is not None else
                     _env_float("TIMER_7DAY_SCORECARD_INTERVAL_S", SCORECARD_INTERVAL_S))
    history_on = os.environ.get(SCORECARD_HISTORY_FLAG, "1").strip() != "0"
    prev_doc = None
    if sp.is_file():
        try:
            prev_doc = json.loads(sp.read_text(encoding="utf-8"))
        except Exception:
            prev_doc = None
    if not dry_run and not force and isinstance(prev_doc, dict):
        try:
            pe = prev_doc.get("generated_at_epoch")
            if prev_doc.get("schema") == SCORECARD_SCHEMA \
                    and isinstance(pe, (int, float)) and 0 <= (now - pe) < interval:
                out = dict(prev_doc)
                out["name"] = "autonomy_7day_scorecard"
                out["cached"] = True
                return out
        except Exception:
            pass
    d0 = now - SCORECARD_WINDOW_S
    win = _scorecard_window(now)
    runs = _scorecard_runs(now, sd / "work_core_runs", d0)
    q = _scorecard_queue(now, sd / "queue.db", d0)
    e2e = _scorecard_e2e(now, sd / "wave3_e2e_stage_times.jsonl", d0)
    ops = _scorecard_ops_state(sd / "timer_hub_ops_state.json", now=now, home=home, fresh_ops=ops_fresh)
    lock = _scorecard_board_lock(now, sd, d0, proc_root=proc_root)
    daemons = _scorecard_hidden_daemons(proc_root)
    learn = _scorecard_learning(now, sd, d0)
    try:
        # 261228 L9: 부하 직접 읽기는 코어 우회 — load_gate.raw_loads() 정본을 쓴다. (금지 리터럴은 주석에도 쓰지 않는다)
        _sp_lg = str(Path(__file__).resolve().parent)
        if _sp_lg not in sys.path:
            sys.path.insert(0, _sp_lg)
        import load_gate as _lg
        la = _lg.raw_loads()
        load = {"load1": round(la[0], 2), "load5": round(la[1], 2), "load15": round(la[2], 2)}
    except Exception:
        load = {"load1": None, "load5": None, "load15": None}
    consistency = {
        "window_hours": SCORECARD_WINDOW_S // 3600,
        "runs": runs.get("runs") if runs.get("available") else None,
        "strict_pass": runs.get("strict_pass") if runs.get("available") else None,
        "strict_pass_pct": runs.get("strict_pass_pct"),
        "verify_ok": runs.get("verify_ok") if runs.get("available") else None,
        "skipped": runs.get("skipped") if runs.get("available") else None,
        "failed": runs.get("failed") if runs.get("available") else None,
        "strict_rule": runs.get("strict_rule"),
        "fail_reasons": runs.get("fail_reasons") if runs.get("available") else None,
        "outcomes": runs.get("outcomes") if runs.get("available") else None,
        "queue_available": q.get("available"),
        "tickets_24h": q.get("tickets_24h"),
        "reclaim_extra_24h": q.get("reclaim_extra_24h"),
        "reclaim_tickets_24h": q.get("reclaim_tickets_24h"),
        "bounce_24h": q.get("bounce_24h"),
        "reclaim_bounce_24h": q.get("reclaim_bounce_24h"),
        "ownership_move_24h": q.get("ownership_move_24h"),
        "reclaim_extra_real_24h": q.get("reclaim_extra_real_24h"),
        "reclaim_bounce_real_24h": q.get("reclaim_bounce_real_24h"),
        "top_reclaim": q.get("top_reclaim"),
    }
    compounding = {
        "done_24h": q.get("done_24h") if q.get("available") else None,
        **learn,
    }
    maintenance = {
        "board_lock": lock,
        "ops_state": ops,
        "hidden_daemons": daemons,
        "load1": load.get("load1"), "load5": load.get("load5"), "load15": load.get("load15"),
        "day_n": win["day_n"], "days_total": win["days_total"], "days_left": win["days_left"],
        "window_complete": win["complete"],
    }
    stage_times = {
        "e2e_available": e2e.get("available"),
        "e2e_records_24h": e2e.get("records_24h"),
        "e2e_total_ms": e2e.get("total_ms"),
        "e2e_stages_ms": e2e.get("stages_ms"),
        "queue_lead_time_s": q.get("lead_time_s") if q.get("available") else None,
        "failure_reasons_24h": runs.get("fail_reasons") if runs.get("available") else None,
    }
    measured = [bool(runs.get("available") or q.get("available")),
                bool(learn.get("parts_usage_available") or learn.get("lessons_available") or q.get("available")),
                bool(ops.get("available") or lock.get("available") or load.get("load1") is not None),
                bool(e2e.get("records_24h") or (q.get("lead_time_s") or {}).get("n"))]
    n_meas = sum(1 for x in measured if x)
    verdict = "ok" if n_meas == 4 else ("partial" if n_meas else "unknown")
    out = {"name": "autonomy_7day_scorecard", "schema": SCORECARD_SCHEMA, "enabled": True,
           "verdict": verdict, "measurable_sections": n_meas,
           "generated_at": _iso(now), "generated_at_epoch": now, "cached": False,
           "dry_run": bool(dry_run), "window": win, "content_stored": False,
           "metrics": {"consistency": consistency, "compounding": compounding,
                       "autonomy_maintenance": maintenance, "stage_times": stage_times}}
    out["one_line"] = _scorecard_one_line(out)
    if history_on:
        pc = _scorecard_pass_criteria(out["metrics"])
        out["pass_criteria"] = pc
        prev_hist = prev_doc.get("daily_history") if isinstance(prev_doc, dict) else None
        out["daily_history"] = _scorecard_merge_history(
            prev_hist, _scorecard_daily_entry(now, win, out["one_line"], pc))
    if not dry_run and (state_path is not None or not isolated):
        try:
            sp.parent.mkdir(parents=True, exist_ok=True)
            tmp = sp.with_suffix(".json.tmp")
            tmp.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
            tmp.replace(sp)
            out["state_file"] = str(sp)
        except OSError as exc:
            out["write_error"] = type(exc).__name__
    else:
        out["write_skipped"] = "dry_run" if dry_run else "isolated_home"
    return out


# ───────────────────────────── 묶음 실행 ─────────────────────────────
# ───────────────────────────── 8) 단일 스크립트 자동 제동(261228 기가팩토리-3 어댑터) ─────────────────────────────
def check_script_brake(now=None, *, home=None) -> dict:
    """비점유 어댑터: single_script_brake.hub_cycle() — 허브 실행 영수증·llm 토큰을 관찰해
    문제가 난 스크립트 1개만 hub_cb 로 동적 서행시키고(백오프), 성공 1회·프로브로 자동 해제한다.
    다른 항목·전체 큐는 그대로 돈다. 쓰기: state/single_script_brake.json · state/hub_cb/<item>.json
    · (제동 시) regression_cases.json 1줄. 롤백: SINGLE_SCRIPT_BRAKE_V1=0. 예외 시 fail-open."""
    now = _now(now)
    try:
        hermes = _hermes(home)
        scripts = hermes / "scripts"
        if str(scripts) not in sys.path:
            sys.path.insert(0, str(scripts))
        from zr_modules import single_script_brake as _ssb
        cyc = _ssb.hub_cycle(now=now, home=str(_home(home)))
    except Exception as exc:  # noqa: BLE001
        return {"name": "script_brake", "verdict": "unknown", "enabled": None,
                "error": type(exc).__name__, "slowed": [],
                "summary": "제동 어댑터 미확인(%s)" % type(exc).__name__}
    slowed = cyc.get("slowed") or []
    verdict = "warn" if (slowed and cyc.get("enabled") is not False) else "ok"
    s = ", ".join("%s(%s/%ss)" % (x.get("script"), x.get("cause"), x.get("backoff_sec")) for x in slowed[:3]) or "없음"
    return {"name": "script_brake", "verdict": verdict, "enabled": cyc.get("enabled"),
            "slowed": slowed, "tripped": cyc.get("tripped") or [], "released": cyc.get("released") or [],
            "opened_cb": cyc.get("opened_cb") or [], "closed_cb": cyc.get("closed_cb") or [],
            "errors": cyc.get("errors") or [],
            "summary": "제동 %d개: %s" % (len(slowed), s)}


# ───────────────────────────── 9) 30줄 수요표 주기 자동갱신 (261228 구조개선-48) ─────────────────────────────
NEEDED_NOW_PERIODIC_ENV = "NEEDED_NOW_PERIODIC_V1"


def _load_immune_top3(immune_table, nn) -> list:
    """state/CODEPACK_NEEDED_NOW_IMMUNE.json(면역 Top-3)을 관리자 정규화 형식으로 읽는다(읽기 전용)."""
    try:
        d = json.loads(Path(immune_table).read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return []
    if not isinstance(d, dict):
        return []
    items = [x for x in (d.get("top3") or []) if isinstance(x, dict)][:3]
    if not items:
        return []
    try:
        return nn._normalize_payload({"top3": items}).get("top3") or []
    except Exception:  # noqa: BLE001
        return []


def check_needed_now_periodic(now=None, *, home=None, dry_run=False) -> dict:
    """비점유 어댑터(15m 허브 · 0토큰): codepack_needed_now_30l.py 관리자로 state/CODEPACK_NEEDED_NOW.json 최신화.

    - top3 각 항목의 live_sha 를 현재 대상 파일 sha 로 갱신(기준 base_sha 는 [미확인]일 때만 채움)
      · 옛 base_sha(실파일 sha 와 불일치)는 관리자 _mutate 의 NEEDED_SHA_SYNC_V1 이
      stale_base_sha=True·prev_base_sha 로 표기하고 실파일 현재 sha 로 자동 동기화(롤백 NEEDED_SHA_SYNC_V1=0)
    - verify_cmd·rollback_env 가 [미확인] 이면 기본값 보정, updated_at 갱신(관리자 _mutate 가 lock·원자적 쓰기)
    - 표가 비었거나 전부 already_live(완료)면 CODEPACK_NEEDED_NOW_IMMUNE.json(면역 Top-3)에서 시드
    - 쓰기 후 drive_box_0token_sync.sh §5.7 이 mtime 변화를 감지해 5분 내 코덱스함으로 자동 업로드
    롤백(1초): NEEDED_NOW_PERIODIC_V1=0 → 쓰기 0(verdict off). 표가 없으면 만들지 않는다(읽기 전용 시험 보호).
    """
    now = _now(now)
    enabled_flag = str(os.environ.get(NEEDED_NOW_PERIODIC_ENV, "1")).strip().lower() not in ("0", "false", "off", "no", "")
    out = {"name": "needed_now_periodic", "enabled": enabled_flag, "writes": 0, "items": 0,
           "sha_refreshed": 0, "fields_patched": 0, "seeded_from_immune": 0, "rotated_done_items": 0,
           "lines": None, "updated": False, "path": None}
    if not enabled_flag:
        out.update({"verdict": "off", "skipped": "rollback", "summary": "NEEDED_NOW_PERIODIC_V1=0 (롤백)"})
        return out
    hermes = _hermes(home)
    table = hermes / "state" / "CODEPACK_NEEDED_NOW.json"
    immune_table = hermes / "state" / "CODEPACK_NEEDED_NOW_IMMUNE.json"
    out["path"] = str(table)
    if not table.is_file():
        out.update({"verdict": "unknown", "skipped": "no_table", "summary": "수요표 없음(생성 안 함)"})
        return out
    scripts = hermes / "scripts"
    try:
        if str(scripts) not in sys.path:
            sys.path.insert(0, str(scripts))
        try:
            import codepack_needed_now_30l as nn
        except ImportError:
            here = str(Path(__file__).resolve().parent)
            if here not in sys.path:
                sys.path.insert(0, here)
            import codepack_needed_now_30l as nn
    except Exception as exc:  # noqa: BLE001
        out.update({"verdict": "unknown", "skipped": "import_error", "error": type(exc).__name__,
                    "summary": "codepack_needed_now_30l import 실패(%s)" % type(exc).__name__})
        return out
    UNKNOWN = getattr(nn, "UNKNOWN", "[미확인]")

    def _apply(data: dict) -> dict:
        res = {"items": 0, "sha_refreshed": 0, "fields_patched": 0, "seeded_from_immune": 0,
               "rotated_done_items": 0}
        items = [x for x in (data.get("top3") or []) if isinstance(x, dict)]
        if (not items) or all(bool(x.get("already_live")) for x in items):
            imm = _load_immune_top3(immune_table, nn)
            have = {str((x.get("patch") or {}).get("target_path") or "") for x in items}
            picks = [x for x in imm if not x.get("already_live")
                     and str((x.get("patch") or {}).get("target_path") or "") not in have]
            if picks:
                if items:
                    res["rotated_done_items"] = len(items)
                data["top3"] = []
                for x in picks[:3]:
                    x = dict(x)
                    x["id"] = "P%d" % (len(data["top3"]) + 1)
                    x["status"] = "READY"
                    x["claimed_by"] = ""
                    data["top3"].append(x)
                    res["seeded_from_immune"] += 1
        for it in data.get("top3") or []:
            if not isinstance(it, dict):
                continue
            res["items"] += 1
            patch = it.get("patch") if isinstance(it.get("patch"), dict) else {}
            it["patch"] = patch
            tp = str(patch.get("target_path") or "")
            if tp and tp != UNKNOWN:
                try:
                    isf = Path(tp).is_file()
                except OSError:
                    isf = False
                if isf:
                    try:
                        cur = nn._file_sha256(Path(tp))
                    except Exception:  # noqa: BLE001
                        cur = UNKNOWN
                    if cur and cur != UNKNOWN:
                        if str(it.get("live_sha") or "") != cur:
                            it["live_sha"] = cur
                            res["sha_refreshed"] += 1
                        if str(patch.get("base_sha") or "") in ("", UNKNOWN):
                            patch["base_sha"] = cur
                            res["fields_patched"] += 1
                    if str(patch.get("verify_cmd") or "") in ("", UNKNOWN):
                        patch["verify_cmd"] = "python3 -m py_compile %s" % tp
                        res["fields_patched"] += 1
            if str(patch.get("rollback_env") or "") in ("", UNKNOWN):
                patch["rollback_env"] = "NEEDED_NOW_V1=0"
                res["fields_patched"] += 1
        return res

    if dry_run:
        try:
            data = nn._normalize_payload(json.loads(table.read_text(encoding="utf-8")))
            r = _apply(data)
            data["updated_at"] = nn._now_kst()
            text = nn._render_compact_le30(data)
        except Exception as exc:  # noqa: BLE001
            out.update({"verdict": "unknown", "skipped": "bad_json", "error": type(exc).__name__,
                        "summary": "수요표 파싱 실패(%s)" % type(exc).__name__})
            return out
        out.update(r)
        out.update({"verdict": "ok", "dry_run": True, "lines": len(text.splitlines()),
                    "summary": "DRY-RUN 수요표 갱신 예정: 항목 %d · sha갱신 %d · 필드보정 %d · 면역시드 %d · %d줄"
                               % (r["items"], r["sha_refreshed"], r["fields_patched"],
                                  r["seeded_from_immune"], len(text.splitlines()))})
        return out
    try:
        r = nn._mutate(table, _apply)
    except Exception as exc:  # noqa: BLE001
        out.update({"verdict": "unknown", "skipped": "write_error", "error": type(exc).__name__,
                    "summary": "수요표 갱신 실패(%s)" % type(exc).__name__})
        return out
    if isinstance(r, dict) and r.get("skipped"):
        out.update({"verdict": "off", "skipped": "NEEDED_NOW_V1=0", "summary": "NEEDED_NOW_V1=0 (관리자 쓰기 생략)"})
        return out
    out.update(r or {})
    out["writes"] = 1
    out["updated"] = True
    try:
        raw = table.read_text(encoding="utf-8")
        out["lines"] = len(raw.splitlines())
        out["updated_at"] = json.loads(raw).get("updated_at")
    except Exception:  # noqa: BLE001
        pass
    out["verdict"] = "ok"
    out["summary"] = "수요표 최신화: 항목 %d · sha갱신 %d · 필드보정 %d · 면역시드 %d · 회전 %d · %s줄" % (
        out.get("items", 0), out.get("sha_refreshed", 0), out.get("fields_patched", 0),
        out.get("seeded_from_immune", 0), out.get("rotated_done_items", 0), out.get("lines"))
    return out


# ── 261228 PROJ2: 5지도 빈틈 관측기 일 1회 정기 호출 (READY_DIFF_STRUCT_T A) ──────────────
#   기존 15m 훅(_hook_timer_hub_ops → run_checks)이 map5_real_gap_scanner.py 를 하루 1회 subprocess 로 실행.
#   스탬프 state/map5_gap_scan.last · 실패는 warn 상태만 남기고 계속(fail-open) · 0토큰.
#   롤백(1초): MAP5_GAP_PERIODIC_V1=0 → 실행 0.
MAP5_GAP_PERIODIC_ENV = "MAP5_GAP_PERIODIC_V1"
MAP5_GAP_PERIODIC_INTERVAL_S = 86400
MAP5_GAP_PERIODIC_TIMEOUT_S = 120


def check_map5_gap_periodic(now=None, *, home=None, dry_run=False, runner=None) -> dict:
    """비점유 어댑터(15m 허브·0토큰): 5지도 빈틈 스캐너를 하루 1회만 실행(스탬프 86400s).

    - 스탬프 state/map5_gap_scan.last mtime 기준 now - mtime < 86400 이면 skipped=fresh
    - subprocess.run([sys.executable, scripts/map5_real_gap_scanner.py], timeout=120) → state/map5_gaps_current.md 원자 갱신
    - 성공 rc==0 이면 스탬프 갱신(utime=now) · 실패/타임아웃은 verdict=warn(스탬프 미갱신 → 다음 회차 재시도)
    롤백: MAP5_GAP_PERIODIC_V1=0 → verdict off.
    """
    now = _now(now)
    enabled_flag = str(os.environ.get(MAP5_GAP_PERIODIC_ENV, "1")).strip().lower() not in ("0", "false", "off", "no", "")
    out = {"name": "map5_gap_periodic", "enabled": enabled_flag, "ran": 0, "rc": None, "skipped": None,
           "stamp": None, "age_s": None, "total": None, "verified": None, "gap": None}
    if not enabled_flag:
        out.update({"verdict": "off", "skipped": "rollback", "summary": "MAP5_GAP_PERIODIC_V1=0 (롤백)"})
        return out
    hermes = _hermes(home)
    stamp = hermes / "state" / "map5_gap_scan.last"
    out["stamp"] = str(stamp)
    try:
        if stamp.exists():
            age = now - stamp.stat().st_mtime
            out["age_s"] = int(age)
            if age < MAP5_GAP_PERIODIC_INTERVAL_S:
                out.update({"verdict": "ok", "skipped": "fresh",
                            "summary": "5지도 빈틈 스캔 최신(%dh 전) — 하루 1회 간격 유지" % int(max(age, 0) // 3600)})
                return out
    except OSError:
        pass
    scanner = hermes / "scripts" / "map5_real_gap_scanner.py"
    if not scanner.is_file():
        out.update({"verdict": "unknown", "skipped": "no_scanner", "summary": "map5_real_gap_scanner.py 없음"})
        return out
    cmd = [sys.executable, str(scanner)]
    if dry_run:
        out.update({"verdict": "ok", "dry_run": True, "skipped": "dry_run", "summary": "DRY-RUN 5지도 빈틈 스캔 실행 예정"})
        return out
    try:
        if runner is not None:
            rc, so, se = runner(cmd)
        else:
            r = subprocess.run(cmd, capture_output=True, text=True, timeout=MAP5_GAP_PERIODIC_TIMEOUT_S)
            rc, so, se = r.returncode, r.stdout or "", r.stderr or ""
    except subprocess.TimeoutExpired:
        out.update({"verdict": "warn", "skipped": "timeout", "ran": 1,
                    "summary": "5지도 빈틈 스캔 타임아웃(%ss) — 스탬프 미갱신" % MAP5_GAP_PERIODIC_TIMEOUT_S})
        return out
    except Exception as exc:  # noqa: BLE001
        out.update({"verdict": "warn", "skipped": "exec_error", "ran": 1, "error": type(exc).__name__,
                    "summary": "5지도 빈틈 스캔 실행 실패(%s)" % type(exc).__name__})
        return out
    out["ran"] = 1
    out["rc"] = rc
    try:
        lines = [ln for ln in str(so or "").strip().splitlines() if ln.strip()]
        if lines:
            j = json.loads(lines[-1])
            if isinstance(j, dict):
                out["total"] = j.get("total")
                out["verified"] = j.get("verified")
                out["gap"] = j.get("gap")
    except Exception:  # noqa: BLE001
        pass
    if rc != 0:
        out.update({"verdict": "warn",
                    "summary": "5지도 빈틈 스캔 실패 rc=%s(%s) — 스탬프 미갱신" % (
                        rc, (str(se or "").strip().splitlines()[-1] if str(se or "").strip() else "no stderr")[:80])})
        return out
    try:
        stamp.parent.mkdir(parents=True, exist_ok=True)
        stamp.write_text(str(int(now)) + "\n", encoding="utf-8")
        try:
            os.utime(stamp, (now, now))
        except OSError:
            pass
        out["mtime"] = int(now)
    except OSError as exc:
        out.update({"verdict": "warn", "skipped": "stamp_write_error", "error": type(exc).__name__,
                    "summary": "5지도 빈틈 스캔은 됐지만 스탬프 쓰기 실패(%s)" % type(exc).__name__})
        return out
    out.update({"verdict": "ok",
                "summary": "5지도 빈틈 스캔 실행: 검증 %s/%s · 빈칸 %s" % (
                    out.get("verified"), out.get("total"), out.get("gap"))})
    return out


# ── 261228 PROJ2: load_watch 15m 배선 복구 (관측 공백 해소) ───────────────────────────────
#   지금까지 load_watch 는 hq_check_all(1h hq-checks 버킷) 안에서만 불려 17:20 스파이크 때
#   top 프로세스 기록이 비었다(체감L). 기존 15m 훅 run_checks 가 15분마다 load_watch --threshold 15 실행.
#   롤백(1초): LOAD_WATCH_15M_V1=0 → 실행 0.
LOAD_WATCH_15M_ENV = "LOAD_WATCH_15M_V1"
LOAD_WATCH_15M_TIMEOUT_S = 30


def check_load_watch_periodic(now=None, *, home=None, dry_run=False, runner=None) -> dict:
    """비점유 어댑터(15m 허브·0토큰): load_watch.py --threshold 15 실행 → state/load_watch.json·logs/load_spikes.log.

    load_watch 자체는 load5>=15 일 때만 상위 5프로세스를 남기고, 아니면 last_checked 만 갱신한다.
    실패/타임아웃은 warn 상태만 남기고 계속(fail-open). 롤백: LOAD_WATCH_15M_V1=0.
    """
    now = _now(now)
    enabled_flag = str(os.environ.get(LOAD_WATCH_15M_ENV, "1")).strip().lower() not in ("0", "false", "off", "no", "")
    out = {"name": "load_watch_15m", "enabled": enabled_flag, "ran": 0, "rc": None, "skipped": None}
    if not enabled_flag:
        out.update({"verdict": "off", "skipped": "rollback", "summary": "LOAD_WATCH_15M_V1=0 (롤백)"})
        return out
    hermes = _hermes(home)
    script = hermes / "scripts" / "load_watch.py"
    if not script.is_file():
        out.update({"verdict": "unknown", "skipped": "no_script", "summary": "load_watch.py 없음"})
        return out
    if dry_run:
        out.update({"verdict": "ok", "dry_run": True, "skipped": "dry_run", "summary": "DRY-RUN load_watch 실행 예정"})
        return out
    cmd = [sys.executable, str(script), "--threshold", "15"]
    try:
        if runner is not None:
            rc, so, se = runner(cmd)
        else:
            r = subprocess.run(cmd, capture_output=True, text=True, timeout=LOAD_WATCH_15M_TIMEOUT_S)
            rc, so, se = r.returncode, r.stdout or "", r.stderr or ""
    except subprocess.TimeoutExpired:
        out.update({"verdict": "warn", "ran": 1, "skipped": "timeout",
                    "summary": "load_watch 타임아웃(%ss)" % LOAD_WATCH_15M_TIMEOUT_S})
        return out
    except Exception as exc:  # noqa: BLE001
        out.update({"verdict": "warn", "ran": 1, "skipped": "exec_error", "error": type(exc).__name__,
                    "summary": "load_watch 실행 실패(%s)" % type(exc).__name__})
        return out
    out["ran"] = 1
    out["rc"] = rc
    if rc != 0:
        out.update({"verdict": "warn", "summary": "load_watch 실패 rc=%s(%s)" % (
            rc, (str(se or "").strip().splitlines()[-1] if str(se or "").strip() else "no stderr")[:80])})
        return out
    try:
        stt = json.loads((hermes / "state" / "load_watch.json").read_text(encoding="utf-8"))
        if isinstance(stt, dict):
            out["last_checked"] = stt.get("last_checked")
            out["spikes"] = stt.get("spikes")
            out["last_load1"] = stt.get("last_load1")
    except Exception:  # noqa: BLE001
        pass
    out.update({"verdict": "ok",
                "summary": "load_watch 15m 확인: last_load1=%s · 누적 스파이크 %s" % (
                    out.get("last_load1"), out.get("spikes"))})
    return out


# ── 261228 구조개선-5: 홈서버 무인감시 3선 흡수 ─────────────────────────────
#   watchover: 'for 지속조건' — 같은 경보가 연속 N회 관측돼야 실제로 낸다(오탐 방지).
#   pulse    : 히스테리시스(연속 N회 사라져야 해제) · 디스크 24h 만료 예측 · 조용한 시간대(quiet hours).
#   롤백: TIMER_ALERT_POLICY_V1=0 → 원본 alerts 그대로(상태 쓰기 0).
ALERT_POLICY_ENV = "TIMER_ALERT_POLICY_V1"
ALERT_POLICY_SCHEMA = "timer_hub_ops_alert_policy.v1"
ALERT_FOR_N = 2
ALERT_CLEAR_N = 2
DISK_FORECAST_HOURS = 24.0
QUIET_START_HOUR = 23
QUIET_END_HOUR = 7


def _alert_policy_on() -> bool:
    return str(os.environ.get(ALERT_POLICY_ENV, "1")).strip().lower() not in ("0", "false", "off", "no", "")


def _alert_policy_state_path(home=None) -> Path:
    return _hermes(home) / "state" / "timer_hub_ops_alert_policy.json"


def check_alert_policy(alerts, now=None, *, home=None, disk_pct=None, state_path=None,
                       dry_run=False, for_n=None, clear_n=None) -> dict:
    """경보 정책 한 겹: 지속조건(for) · 히스테리시스 · 디스크 24h 예측 · 조용한 시간대.

    - 지속조건: 같은 key 경보가 for_n(기본 2)회 연속 관측돼야 낸다. critical 은 즉시.
    - 히스테리시스: 한 번 낸 경보는 clear_n(기본 2)회 연속 사라져야 해제(1회 사라짐은 유지).
    - 디스크 예측: 최근 24h 표본 기울기로 100% 도달 시각을 예측, 24h 안이면 warn 경보 추가.
    - 조용한 시간대: KST 23~07시에는 warn 을 보류(목록에 남김), critical 은 통과.
    """
    now = _now(now)
    orig = [dict(a) for a in (alerts or [])]
    if not _alert_policy_on():
        return {"schema": ALERT_POLICY_SCHEMA, "enabled": False, "alerts": orig, "held": [],
                "suppressed": [], "cleared": [], "quiet": False, "disk_forecast": None,
                "state_file": None, "writes": 0}
    fn = int(for_n if for_n is not None else _env_float("TIMER_ALERT_FOR_N", ALERT_FOR_N))
    cn = int(clear_n if clear_n is not None else _env_float("TIMER_ALERT_CLEAR_N", ALERT_CLEAR_N))
    sp = Path(state_path) if state_path else _alert_policy_state_path(home)
    try:
        st = json.loads(sp.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        st = {}
    if not isinstance(st, dict):
        st = {}
    keys = st.get("keys") if isinstance(st.get("keys"), dict) else {}
    samples = st.get("disk_samples") if isinstance(st.get("disk_samples"), list) else []
    cur = {}
    for a in orig:
        cur[str(a.get("key") or a.get("title") or "")] = a
    out, held, cleared, new_keys = [], [], [], {}
    for k, a in cur.items():
        rec = keys.get(k) or {}
        streak = int(rec.get("streak") or 0) + 1
        lvl = str(a.get("level") or "warn").lower()
        new_keys[k] = {"streak": streak, "clear_streak": 0, "level": lvl,
                       "first_ts": rec.get("first_ts") or _iso(now), "last_ts": _iso(now),
                       "last_alert": a}
        if streak >= fn or lvl == "critical":
            out.append(a)
        else:
            held.append({"key": k, "streak": streak, "need": fn, "level": lvl})
    for k, rec in keys.items():
        if k in cur:
            continue
        cs = int(rec.get("clear_streak") or 0) + 1
        if cs < cn and rec.get("last_alert"):
            new_keys[k] = {"streak": 0, "clear_streak": cs, "level": rec.get("level"),
                           "first_ts": rec.get("first_ts"), "last_ts": rec.get("last_ts"),
                           "last_alert": rec.get("last_alert")}
            out.append(dict(rec.get("last_alert")))
        else:
            cleared.append(k)
    forecast = None
    try:
        if disk_pct is not None:
            pct = float(disk_pct)
            samples = [s for s in samples if isinstance(s, (list, tuple)) and len(s) == 2
                       and float(s[0]) <= now and now - float(s[0]) <= 86400.0]
            samples.append([now, pct])
            samples = samples[-96:]
            if len(samples) >= 2 and float(samples[-1][0]) > float(samples[0][0]):
                dt_h = (float(samples[-1][0]) - float(samples[0][0])) / 3600.0
                rate = (float(samples[-1][1]) - float(samples[0][1])) / dt_h if dt_h > 0 else 0.0
                if rate > 0:
                    hours = (100.0 - pct) / rate
                    forecast = {"pct": pct, "rate_pct_per_h": round(rate, 3),
                                "hours_to_full": round(hours, 1), "samples": len(samples),
                                "window_h": round(dt_h, 2)}
                    if hours <= DISK_FORECAST_HOURS:
                        out.append({"key": "timer_hub_ops:disk_forecast:24h", "level": "warn",
                                    "title": "디스크 24시간 내 가득 참 예측",
                                    "body": "%.1f%% · 시간당 %.2f%%p 상승 → 약 %.1f시간 뒤 100%%" % (
                                        pct, rate, hours)})
    except Exception:  # noqa: BLE001
        forecast = None
    hour = datetime.fromtimestamp(now, KST).hour
    if os.getenv("QUIET_HOURS_00_06_V1", "0") == "1":
        from notify_dedup import quiet_hours_active
        quiet = quiet_hours_active(now)
    else:
        quiet = hour >= QUIET_START_HOUR or hour < QUIET_END_HOUR
    suppressed = []
    if quiet:
        kept = []
        for a in out:
            if str(a.get("level") or "").lower() == "critical":
                kept.append(a)
            else:
                suppressed.append({"key": a.get("key"), "level": a.get("level"),
                                   "title": a.get("title")})
        out = kept
    writes = 0
    if not dry_run:
        try:
            sp.parent.mkdir(parents=True, exist_ok=True)
            tmp = sp.with_suffix(".json.tmp")
            tmp.write_text(json.dumps({"schema": ALERT_POLICY_SCHEMA, "updated_at": _iso(now),
                                       "keys": new_keys, "disk_samples": samples},
                                      ensure_ascii=False, indent=1), encoding="utf-8")
            tmp.replace(sp)
            writes = 1
        except OSError:
            writes = 0
    return {"schema": ALERT_POLICY_SCHEMA, "enabled": True, "alerts": out, "held": held,
            "suppressed": suppressed, "cleared": cleared, "quiet": quiet,
            "for_n": fn, "clear_n": cn, "disk_forecast": forecast,
            "state_file": str(sp), "writes": writes}


def run_checks(now=None, *, home=None, smartctl_enabled=True, smart_runner=None,
               http_status_fn=None, expiry_overrides=None,
               freshness_targets=None, working_kwargs=None, weekly_kwargs=None,
               rail_law_kwargs=None, scorecard_kwargs=None) -> dict:
    """5대 점검+법령 해시 전부 실행 → 결과 dict + 경보 목록(alerts). 파일 쓰기 0(법령 해시 스냅샷 1곳 제외)."""
    _ctok = _cycle_begin()  # 261229 Day1: 이 실행 주기 반복 읽기 공유(_CYCLE_CACHE). TIMER_OPS_CYCLE_CACHE_V1=0 롤백.
    try:
        now = _now(now)
        dn = check_disk_nvme(now, smartctl_enabled=smartctl_enabled, smart_runner=smart_runner)
        ex = check_expiry(now, home=home, items=expiry_overrides)
        fr = check_freshness(now, home=home, targets=freshness_targets, http_status_fn=http_status_fn)
        wk = check_working(now, home=home, **(working_kwargs or {}))
        gz = count_gzip_candidates(now, home=home)
        rl = check_rail_law_hash(now, home=home, **(rail_law_kwargs or {}))
        # 261228 기가팩토리-3: 제동 어댑터 — 15분 자가치유 훅에서 영수증·토큰 관찰 + hub_cb 반영(항목 루프 전에 실행됨).
        try:
            br = check_script_brake(now, home=home)
        except Exception as exc:  # noqa: BLE001
            br = {"name": "script_brake", "verdict": "unknown", "slowed": [], "error": type(exc).__name__}
        # 261228 구조개선-48: 30줄 수요표 주기 자동갱신(비점유 어댑터 · 0토큰) — CODEPACK_NEEDED_NOW.json 최신화.
        try:
            nnp = check_needed_now_periodic(now, home=home)
        except Exception as exc:  # noqa: BLE001
            nnp = {"name": "needed_now_periodic", "verdict": "unknown", "enabled": None, "writes": 0,
                   "error": type(exc).__name__, "summary": "수요표 주기갱신 미확인(%s)" % type(exc).__name__}
        # 261228 PROJ2: 5지도 빈틈 관측기 일 1회 정기 호출(비점유 어댑터·0토큰) — MAP5_GAP_PERIODIC_V1=0 롤백.
        try:
            mgp = check_map5_gap_periodic(now, home=home)
        except Exception as exc:  # noqa: BLE001
            mgp = {"name": "map5_gap_periodic", "verdict": "unknown", "enabled": None, "ran": 0,
                   "error": type(exc).__name__, "summary": "5지도 빈틈 주기스캔 미확인(%s)" % type(exc).__name__}
        # 261228 PROJ2: load_watch 15m 배선 복구(관측 공백) — LOAD_WATCH_15M_V1=0 롤백.
        try:
            lw15 = check_load_watch_periodic(now, home=home)
        except Exception as exc:  # noqa: BLE001
            lw15 = {"name": "load_watch_15m", "verdict": "unknown", "enabled": None, "ran": 0,
                    "error": type(exc).__name__, "summary": "load_watch 15m 미확인(%s)" % type(exc).__name__}
        week = weekly_scorecard(now, home=home, disk_nvme=dn, freshness=fr, expiry=ex, working=wk,
                                gzip_count=gz, **(weekly_kwargs or {}))
        alerts = []
        if dn["verdict"] in ("warn", "critical"):
            alerts.append({"key": "timer_hub_ops:disk_nvme:%s" % dn["verdict"], "level": dn["verdict"],
                           "title": "N100 NVMe·디스크 %s" % dn["verdict"],
                           "body": "disk %s%% · temp %s°C · smart %s" % (
                               (dn.get("disk") or {}).get("used_pct"), dn.get("temperature_c"),
                               (dn.get("smart") or {}).get("verdict"))})
        if fr["verdict"] == "warn":
            alerts.append({"key": "timer_hub_ops:freshness:warn", "level": "warn",
                           "title": "자료 색인 신선도 경보(age>%sh)" % fr.get("fresh_hours"),
                           "body": "stale: %s (HTTP %s)" % (", ".join(fr.get("stale") or [])[:120],
                                                            fr.get("http_status"))})
        for it in (ex.get("items") or []):
            if it.get("level") in ("warn", "critical"):
                alerts.append({"key": "timer_hub_ops:expiry:%s:%s:%s" % (it.get("key"), it.get("date"), it.get("level")),
                               "level": it.get("level"),
                               "title": "만료 임박 %s D-%s" % (it.get("label"), it.get("days_left")),
                               "body": "%s (%s) — %s" % (it.get("label"), it.get("date"), it.get("source"))})
        if wk["verdict"] in ("warn", "critical"):
            _wtitle = ("가짜 working %d건" % (wk.get("fake_working_n") or 0)
                       if (wk.get("fake_working_n") or 0) > 0
                       else "working 임대 불일치 %d건" % (wk.get("weak_mismatch_n") or 0))
            alerts.append({"key": "timer_hub_ops:working:%s" % wk["verdict"], "level": wk["verdict"],
                           "title": _wtitle,
                           "body": "진행중 %s건 · 임대유효 %s건 · PID생존 %s · 가짜 %s · 불일치 %s" % (
                               wk.get("board_working_n"), wk.get("real_lease_n"), wk.get("pid_alive_n"),
                               wk.get("fake_working_n"), len(wk.get("mismatches") or []))})
        alerts.extend(rail_law_alerts(rl))
        # 261228 구조개선-5: 경보 정책 한 겹(지속조건·히스테리시스·디스크 24h 예측·조용한 시간대) — 롤백 TIMER_ALERT_POLICY_V1=0
        try:
            ap = check_alert_policy(alerts, now, home=home, disk_pct=(dn.get("disk") or {}).get("used_pct"))
            alerts = ap.get("alerts", alerts)
        except Exception as exc:  # noqa: BLE001
            ap = {"enabled": None, "error": type(exc).__name__, "alerts": alerts}
        overall = _verdict_worst(dn["verdict"], ex["verdict"], fr["verdict"], wk["verdict"], rl["verdict"])
        # 261228 복합3: 이번 실행에서 막 계산한 최신 overall/alerts 를 성적표 ops_state 에 그대로 넘긴다.
        #   (성적표가 state 파일의 낡은 스냅샷을 읽거나, 신선도 갱신으로 같은 점검을 두 번 돌리지 않게)
        sc = check_7day_autonomy_scorecard(now, home=home,
                                            ops_fresh={"overall": overall, "ts": _iso(now), "alerts": alerts},
                                            **(scorecard_kwargs or {}))
        near = ex.get("nearest") or {}
        summary = ("ops verdict=%s · disk %s%%/%s°C/SMART %s · D-day 지근접 %s D-%s · fresh %s · "
                   "working %s(fake %s) · gzip %s건 %sMB(dry-run) · 법령해시 %s · 제동 %s") % (
            overall, (dn.get("disk") or {}).get("used_pct"), dn.get("temperature_c"),
            (dn.get("smart") or {}).get("verdict"), near.get("key"), near.get("days_left"),
            "ok" if fr["verdict"] == "ok" else ("stale:" + ",".join(fr.get("stale") or []) if fr["verdict"] == "warn" else fr["verdict"]),
            wk.get("board_working_n"), wk.get("fake_working_n"), gz.get("count"), gz.get("mb"),
            rl.get("verdict") if rl.get("enabled") else "off", len(br.get("slowed") or []))
        return {"schema": SCHEMA, "ts": _iso(now), "ts_epoch": now, "overall": overall,
                "summary": summary, "alerts": alerts,
                "checks": {"disk_nvme": dn, "expiry": ex, "freshness": fr, "working": wk,
                           "rail_law_hash": rl, "autonomy_7day_scorecard": sc,
                           "weekly": week, "gzip_candidates": gz, "script_brake": br,
                           "needed_now_periodic": nnp, "map5_gap_periodic": mgp, "load_watch_15m": lw15,
                           "alert_policy": ap}}

    finally:
        _cycle_end(_ctok)

def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="timer-hub 5대 운영 점검 (읽기 전용·0토큰)")
    ap.add_argument("--now", type=float, default=None, help="기준 epoch(테스트용)")
    ap.add_argument("--home", default=None, help="HOME 오버라이드(격리 테스트용)")
    ap.add_argument("--no-smartctl", action="store_true")
    ap.add_argument("--json", action="store_true", help="전체 JSON 출력")
    ap.add_argument("--rail-law", action="store_true", help="철도 법령 해시 감지만 실행(261227-460)")
    ap.add_argument("--dry-run", action="store_true", help="--rail-law/--scorecard 와 함께: 상태 파일 쓰지 않음")
    ap.add_argument("--force", action="store_true", help="--rail-law/--scorecard 와 함께: 간격 무시하고 지금 조회")
    ap.add_argument("--selftest-rail-law", action="store_true", help="법령 해시 감지 합성 시험")
    ap.add_argument("--scorecard", action="store_true", help="7일 자연운영 자동 성적표만 실행(261228)")
    ap.add_argument("--selftest-scorecard", action="store_true", help="7일 성적표 합성 시험")
    ap.add_argument("--needed-now", action="store_true",
                    help="30줄 수요표(CODEPACK_NEEDED_NOW) 주기 갱신만 실행(261228 구조개선-48)")
    ap.add_argument("--selftest-needed-now", action="store_true", help="수요표 주기 갱신 합성 시험")
    ap.add_argument("--selftest-alert-policy", action="store_true", help="경보 정책(지속조건·히스테리시스·디스크 예측·quiet) 합성 시험")
    ap.add_argument("--map5-gap", action="store_true", help="5지도 빈틈 스캐너 하루 1회 실행만(실제 스캔)")
    ap.add_argument("--selftest-map5-gap", action="store_true", help="5지도 빈틈 주기 실행 합성 시험")
    ap.add_argument("--load-watch", action="store_true", help="load_watch 15m 어댑터만 실행(261228 PROJ2)")
    ap.add_argument("--selftest-load-watch", action="store_true", help="load_watch 15m 어댑터 합성 시험")
    a = ap.parse_args(argv)
    if a.selftest_rail_law:
        from timer_hub_ops_selftest import selftest_rail_law_hash
        return selftest_rail_law_hash()
    if a.selftest_scorecard:
        from timer_hub_ops_selftest import selftest_scorecard
        return selftest_scorecard()
    if a.selftest_needed_now:
        from timer_hub_ops_selftest import selftest_needed_now_periodic
        return selftest_needed_now_periodic()
    if a.selftest_alert_policy:
        from timer_hub_ops_selftest import selftest_alert_policy
        return selftest_alert_policy()
    if a.selftest_map5_gap:
        from timer_hub_ops_selftest import selftest_map5_gap_periodic
        return selftest_map5_gap_periodic()
    if a.selftest_load_watch:
        from timer_hub_ops_selftest import selftest_load_watch_15m
        return selftest_load_watch_15m()
    if a.scorecard:
        res = check_7day_autonomy_scorecard(a.now, home=a.home, dry_run=a.dry_run, force=a.force)
        if a.json:
            print(json.dumps(res, ensure_ascii=False, indent=1))
        else:
            w = res.get("window") or {}
            print("7DAY_SCORECARD verdict=%s day=%s/%s cached=%s dry_run=%s enabled=%s" % (
                res.get("verdict"), w.get("day_n"), w.get("days_total"), res.get("cached"),
                res.get("dry_run"), res.get("enabled")))
            print("  " + str(res.get("one_line") or ""))
            pc = res.get("pass_criteria") or {}
            if pc:
                print("  " + str(pc.get("summary") or ""))
                for _ln in (pc.get("lines") or []):
                    print("    " + str(_ln))
            _hist = res.get("daily_history") or []
            if _hist:
                print("  daily_history %d일 · 최근: %s" % (len(_hist), str(_hist[-1].get("line") or "")))
            for k in ("state_file", "write_skipped", "write_error", "skipped"):
                if res.get(k):
                    print("  %s: %s" % (k, res.get(k)))
        if res.get("enabled") is False:
            return 0
        return 0
    if a.needed_now:
        res = check_needed_now_periodic(a.now, home=a.home, dry_run=a.dry_run)
        if a.json:
            print(json.dumps(res, ensure_ascii=False, indent=1))
        else:
            print("NEEDED_NOW_PERIODIC verdict=%s writes=%s items=%s sha_refreshed=%s fields_patched=%s seeded=%s lines=%s" % (
                res.get("verdict"), res.get("writes"), res.get("items"), res.get("sha_refreshed"),
                res.get("fields_patched"), res.get("seeded_from_immune"), res.get("lines")))
            print("  " + str(res.get("summary") or ""))
        return 0
    if a.load_watch:
        res = check_load_watch_periodic(a.now, home=a.home, dry_run=a.dry_run)
        if a.json:
            print(json.dumps(res, ensure_ascii=False, indent=1))
        else:
            print("LOAD_WATCH_15M verdict=%s ran=%s rc=%s skipped=%s" % (
                res.get("verdict"), res.get("ran"), res.get("rc"), res.get("skipped")))
            print("  " + str(res.get("summary") or ""))
        return 0
    if a.map5_gap:
        res = check_map5_gap_periodic(a.now, home=a.home, dry_run=a.dry_run)
        if a.json:
            print(json.dumps(res, ensure_ascii=False, indent=1))
        else:
            print("MAP5_GAP_PERIODIC verdict=%s ran=%s rc=%s skipped=%s" % (
                res.get("verdict"), res.get("ran"), res.get("rc"), res.get("skipped")))
            print("  " + str(res.get("summary") or ""))
        return 0
    if a.rail_law:
        res = check_rail_law_hash(a.now, home=a.home, force=a.force, dry_run=a.dry_run)
        if a.json:
            print(json.dumps(res, ensure_ascii=False, indent=1))
        else:
            print("RAIL_LAW_HASH verdict=%s enabled=%s cached=%s changed=%d baseline=%d errors=%d" % (
                res.get("verdict"), res.get("enabled"), res.get("cached"),
                len(res.get("changed") or []), len(res.get("baseline") or []),
                len(res.get("errors") or [])))
            for nm, rec in (res.get("laws") or {}).items():
                print("  %s hash=%s efYd=%s ancYd=%s ancNo=%s seq=%s" % (
                    nm, str(rec.get("hash"))[:16], rec.get("efYd"), rec.get("ancYd"),
                    rec.get("ancNo"), rec.get("lsiSeq")))
            for c in res.get("changed") or []:
                print("  CHANGED %s %s→%s efYd %s→%s" % (
                    c.get("law"), c.get("old_hash"), c.get("new_hash"),
                    c.get("old_efYd"), c.get("new_efYd")))
            for e in res.get("errors") or []:
                print("  ERROR %s %s" % (e.get("law"), e.get("error")))
        return 0 if res.get("verdict") in ("ok", "unknown") else 2
    res = run_checks(a.now, home=a.home, smartctl_enabled=not a.no_smartctl)
    if a.json:
        print(json.dumps(res, ensure_ascii=False, indent=1))
    else:
        print(res["summary"])
        for ln in res["checks"]["weekly"]["lines"]:
            print("  " + ln)
        for al in res["alerts"]:
            print("  ALERT[%s] %s — %s" % (al["level"], al["title"], al["body"]))
    return 0


_SELFTEST_FUNCS = (
    "selftest_rail_law_hash", "selftest_scorecard", "selftest_needed_now_periodic",
    "selftest_map5_gap_periodic", "selftest_load_watch_15m", "selftest_alert_policy",
)


def __getattr__(name):
    """261229 분리: selftest 6함수는 timer_hub_ops_selftest.py — 기존 속성 접근(테스트)만 그때 불러 재노출."""
    if name in _SELFTEST_FUNCS:
        import timer_hub_ops_selftest
        return getattr(timer_hub_ops_selftest, name)
    raise AttributeError("module %r has no attribute %r" % (__name__, name))


if __name__ == "__main__":
    sys.exit(main())

