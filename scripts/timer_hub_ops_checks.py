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

롤백: 호출부(timer_hub_core038.py `_hook_timer_hub_ops`)가 TIMER_HUB_OPS_V1=0 이면 즉시 건너뛴다.
      이 모듈은 파일을 쓰지 않는다(읽기 전용). 상태 저장·알림은 호출부(timer-hub 훅)만 한다.
CLI:  python3 ~/.hermes/scripts/timer_hub_ops_checks.py [--json]
"""
from __future__ import annotations

import argparse
import glob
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

FRESH_HOURS_DEFAULT = 14.0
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
    """ok+unknown→ok, 전부 unknown→unknown, warn/critical 우선."""
    vals = [v for v in vs if v]
    if not vals:
        return "unknown"
    if "critical" in vals:
        return "critical"
    if "warn" in vals:
        return "warn"
    if all(v == "unknown" for v in vals):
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


def _read_head(path: Path, n: int = 4000) -> str:
    try:
        with open(path, encoding="utf-8", errors="ignore") as fh:
            return fh.read(n)
    except Exception:
        return ""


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
        usage = disk_usage_fn(root_path) if disk_usage_fn else shutil.disk_usage(root_path)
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
    if smartctl_enabled and (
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


def check_expiry(now=None, *, home=None, items=None) -> dict:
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
    return {"name": "expiry", "verdict": verdict, "items": out, "nearest": nearest,
            "thresholds": {"warn_days": warn_d, "crit_days": crit_d}}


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
    fh = float(fresh_hours) if fresh_hours is not None else _env_float("TIMER_HUB_OPS_FRESH_HOURS", FRESH_HOURS_DEFAULT)
    if targets is None:
        hc = _home(home) / "hot_cache"
        targets = [
            {"key": "study_index", "label": "공부 자료실 색인", "path": hc / "study_index.db"},
            {"key": "nas_index", "label": "NAS 색인", "path": hc / "nas_index.db"},
            {"key": "knowledge_index", "label": "지식 색인", "path": hc / "knowledge.db"},
        ]
    items = []
    for t in targets:
        p = Path(t["path"]) if not isinstance(t["path"], Path) else t["path"]
        try:
            st = p.stat()
            age_h = round((now - st.st_mtime) / 3600.0, 2)
            v = "warn" if age_h > fh else "ok"
            items.append({"key": t.get("key"), "label": t.get("label"), "path": str(p),
                          "age_h": age_h, "mtime": _iso(st.st_mtime),
                          "size": st.st_size, "verdict": v})
        except Exception as exc:  # noqa: BLE001
            items.append({"key": t.get("key"), "label": t.get("label"), "path": str(p),
                          "age_h": None, "mtime": None, "size": None, "verdict": "unknown",
                          "error": type(exc).__name__})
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


def check_working(now=None, *, home=None, queue_db=None, queue_root=None, proc_root="/proc") -> dict:
    """4) '진행중' 표시 ↔ 티켓 lease_token(PID+세대) ↔ queue.db 전이 generation ↔ /proc/PID 대조."""
    now = _now(now)
    h = _hermes(home)
    qdb = Path(queue_db) if queue_db else h / "state/queue.db"
    qroot = Path(queue_root) if queue_root else h / "local_queue/백로그_큐"
    base_out = {"name": "working", "verdict": "unknown", "board_working_n": None,
                "folder_working_n": None, "token_n": 0, "pid_alive_n": 0, "real_lease_n": 0,
                "weak_lease_n": 0, "fake_working_n": 0, "gen_match_n": 0,
                "fake_ids": [], "mismatches": [], "items": [], "checked_at": _iso(now)}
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
            try:
                r = con.execute(
                    "SELECT generation FROM events WHERE ticket_id=? AND kind='transition' "
                    "ORDER BY seq DESC LIMIT 1", (tid,)).fetchone()
                ev_gen = str(r[0] or "") if r else ""
            except Exception:
                ev_gen = ""
            expected_gen = ("lease_token:" + token) if token else (
                ("claim:%s@%s" % (cb, ca)) if (cb or ca) else "")
            gen_match = bool(ev_gen and expected_gen and ev_gen == expected_gen)
            if pid_alive:
                cat = "live_process"
            elif lease_active and token and gen_match:
                cat = "real_lease"
            elif lease_active:
                cat = "weak_lease"
            else:
                cat = "fake"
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
                          "gen_match": gen_match, "class": cat})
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
        base_out.update({
            "board_working_n": len(rows),
            "folder_working_n": len(folder_ids),
            "token_n": sum(1 for x in items if x["lease_token"]),
            "pid_alive_n": sum(1 for x in items if x["pid_alive"]),
            "real_lease_n": sum(1 for x in items if x["class"] == "real_lease"),
            "weak_lease_n": sum(1 for x in items if x["class"] in ("weak_lease", "live_process")),
            "fake_working_n": len(fake),
            "gen_match_n": sum(1 for x in items if x["gen_match"]),
            "fake_ids": [x["id"] for x in fake],
            "items": items,
        })
        if base_out["mismatches"]:
            base_out["verdict"] = "critical"
        elif fake or base_out["weak_lease_n"]:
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
        bad = [str(r.get("name")) for r in (d.get("results") or []) if r.get("rc") not in (0, None)]
        return {"rc": d.get("rc"), "ts": d.get("ts"), "bad": bad}
    except Exception:
        return {"rc": None, "ts": None, "bad": []}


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
    line2 = "허브 최근 %s · 실패 항목 %d개%s" % (
        rc_txt, len(bad_names), ("(" + ", ".join(bad_names[:4]) + ")") if bad_names else "")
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
            "nearest_expiry": near, "gzip_count": g_n, "gzip_mb": g_mb}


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


# ───────────────────────────── 묶음 실행 ─────────────────────────────
def run_checks(now=None, *, home=None, smartctl_enabled=True, smart_runner=None,
               http_status_fn=None, expiry_overrides=None,
               freshness_targets=None, working_kwargs=None, weekly_kwargs=None) -> dict:
    """5대 점검 전부 실행 → 결과 dict + 경보 목록(alerts). 파일 쓰기 0."""
    now = _now(now)
    dn = check_disk_nvme(now, smartctl_enabled=smartctl_enabled, smart_runner=smart_runner)
    ex = check_expiry(now, home=home, items=expiry_overrides)
    fr = check_freshness(now, home=home, targets=freshness_targets, http_status_fn=http_status_fn)
    wk = check_working(now, home=home, **(working_kwargs or {}))
    gz = count_gzip_candidates(now, home=home)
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
        alerts.append({"key": "timer_hub_ops:working:%s" % wk["verdict"], "level": wk["verdict"],
                       "title": "가짜 working %d건" % (wk.get("fake_working_n") or 0),
                       "body": "진행중 %s건 · 임대유효 %s건 · PID생존 %s · 가짜 %s · 불일치 %s" % (
                           wk.get("board_working_n"), wk.get("real_lease_n"), wk.get("pid_alive_n"),
                           wk.get("fake_working_n"), len(wk.get("mismatches") or []))})
    overall = _verdict_worst(dn["verdict"], ex["verdict"], fr["verdict"], wk["verdict"])
    near = ex.get("nearest") or {}
    summary = ("ops verdict=%s · disk %s%%/%s°C/SMART %s · D-day 지근접 %s D-%s · fresh %s · "
               "working %s(fake %s) · gzip %s건 %sMB(dry-run)") % (
        overall, (dn.get("disk") or {}).get("used_pct"), dn.get("temperature_c"),
        (dn.get("smart") or {}).get("verdict"), near.get("key"), near.get("days_left"),
        "ok" if fr["verdict"] == "ok" else ("stale:" + ",".join(fr.get("stale") or []) if fr["verdict"] == "warn" else fr["verdict"]),
        wk.get("board_working_n"), wk.get("fake_working_n"), gz.get("count"), gz.get("mb"))
    return {"schema": SCHEMA, "ts": _iso(now), "ts_epoch": now, "overall": overall,
            "summary": summary, "alerts": alerts,
            "checks": {"disk_nvme": dn, "expiry": ex, "freshness": fr, "working": wk,
                       "weekly": week, "gzip_candidates": gz}}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="timer-hub 5대 운영 점검 (읽기 전용·0토큰)")
    ap.add_argument("--now", type=float, default=None, help="기준 epoch(테스트용)")
    ap.add_argument("--home", default=None, help="HOME 오버라이드(격리 테스트용)")
    ap.add_argument("--no-smartctl", action="store_true")
    ap.add_argument("--json", action="store_true", help="전체 JSON 출력")
    a = ap.parse_args(argv)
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


if __name__ == "__main__":
    sys.exit(main())
